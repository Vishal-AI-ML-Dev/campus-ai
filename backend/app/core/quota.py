"""CA-10 per-user and per-institute quotas for expensive authenticated requests.

``app/core/rate_limit.py`` limits the PUBLIC routes per client IP. Reports,
exports and PDFs are authenticated and expensive, and a whole campus can sit
behind one NAT address, so an IP key would throttle everybody together
(KNOWN_ISSUES S6 / P7). Here every heavy request is counted twice:

* per user      (``HEAVY_REQUEST_USER_LIMIT``)  - one account cannot monopolise
  its institute's share;
* per institute (``HEAVY_REQUEST_TENANT_LIMIT``) - one institute cannot consume
  the shared platform capacity.

Both must pass; the first exhausted one answers 429 with ``Retry-After``. The
window is a moving window, so access recovers by itself. Counters live in Redis
when ``REDIS_URL`` is set (shared by every replica); otherwise, or while Redis
is unreachable, in process memory (still enforced, per process) - the same
fail-closed fallback as the public limiter.

Applied only while CA-10 is enabled for the caller's institute: with the flag
off every existing route behaves exactly as before.
"""

from __future__ import annotations

import logging
import math
import time

from fastapi import Depends, HTTPException, status
from limits import parse
from limits.storage import MemoryStorage, storage_from_string
from limits.strategies import MovingWindowRateLimiter

from app.core.config import settings
from app.core.security import get_current_user
from app.models import User

logger = logging.getLogger("campus_ai.quota")

_memory = MovingWindowRateLimiter(MemoryStorage())
_shared: MovingWindowRateLimiter | None = None
if settings.REDIS_URL:
    try:
        _shared = MovingWindowRateLimiter(storage_from_string(settings.REDIS_URL))
    except Exception:  # pragma: no cover - bad URL / missing driver: stay in memory
        logger.warning("Heavy-request quota: Redis storage unavailable; using in-memory counters.")
        _shared = None


def _hit(limit_text: str, *keys: str) -> tuple[bool, int]:
    """Consume one unit; returns (allowed, retry_after_seconds)."""
    item = parse(limit_text)
    limiter = _shared or _memory
    try:
        allowed = limiter.hit(item, *keys)
        stats = limiter.get_window_stats(item, *keys)
    except Exception:
        logger.warning("Heavy-request quota: shared storage failed; using in-memory counters.")
        limiter = _memory
        allowed = limiter.hit(item, *keys)
        stats = limiter.get_window_stats(item, *keys)
    retry = max(1, math.ceil(stats.reset_time - time.time()))
    return allowed, retry


def _too_many(scope: str, retry: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            "Too many report or export requests from your account. Try again shortly."
            if scope == "user"
            else "Your institute has reached its report and export limit for now. Try again shortly."
        ),
        headers={"Retry-After": str(retry)},
    )


def check(user: User) -> None:
    """Count one heavy request for ``user`` (no-op unless CA-10 is on for the
    user's institute). The user key is checked first so a single account that
    is over its own limit does not use up the institute's quota."""
    from app.services import oversight  # local import: avoid a cycle at start-up

    if not oversight.enabled_for_tenant(user.tenant_id):
        return
    ok, retry = _hit(settings.HEAVY_REQUEST_USER_LIMIT, "heavy", "user", str(user.id))
    if not ok:
        raise _too_many("user", retry)
    ok, retry = _hit(settings.HEAVY_REQUEST_TENANT_LIMIT, "heavy", "tenant", str(user.tenant_id))
    if not ok:
        raise _too_many("tenant", retry)


def heavy_request(current_user: User = Depends(get_current_user)) -> User:
    """FastAPI dependency for expensive routes (reports, exports, PDFs)."""
    check(current_user)
    return current_user


def reset() -> None:
    """Clear the in-memory counters (tests)."""
    _memory.storage.reset()
