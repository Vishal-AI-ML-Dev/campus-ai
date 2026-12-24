"""Readiness checks: is the service actually able to serve traffic?

Liveness vs readiness
---------------------
* ``/health`` (in main.py) is LIVENESS: "the process is up". Dependency-free
  and fast - an orchestrator uses it to decide whether to RESTART the
  container.
* ``/health/ready`` (here) is READINESS: "the process can serve real traffic",
  i.e. its REQUIRED dependencies are reachable. Used to decide whether to SEND
  traffic.

Policy
------
* Postgres is REQUIRED: if the DB is unreachable the service can't do useful
  work, so readiness fails (HTTP 503) and an alert is emitted (alerts.py).
* Migrations are REQUIRED on Postgres: a database behind this code's migrations
  cannot serve sign-in, so readiness fails until they have run.
* Redis is OPTIONAL (cache + rate-limit degrade to an in-process no-op), so it
  is reported for visibility but never fails readiness.

Location:
    E:\\campus-ai\\backend\\health.py
"""

from __future__ import annotations

import logging
import time
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

import app.core.cache as cache
from app.observability.alerts import emit_alert
from app.core.db import engine

_log = logging.getLogger("campus-ai")


def _check_database() -> dict:
    """REQUIRED dependency: open a connection and run SELECT 1."""
    start = time.perf_counter()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "required": True,
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001 - report, don't crash the probe
        # Public endpoint: report only the error CLASS. The message can carry
        # host/port/role names; it goes to the server log instead (Phase 6).
        _log.warning("readiness: database check failed: %s", exc)
        return {"status": "down", "required": True, "error": type(exc).__name__}


@lru_cache(maxsize=1)
def _known_revisions() -> tuple[str, frozenset[str]]:
    """(head, every revision) of the migrations shipped with THIS code."""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory(str(Path(__file__).resolve().parents[2] / "alembic"))
    return script.get_current_head() or "", frozenset(r.revision for r in script.walk_revisions())


def _check_migrations() -> dict:
    """REQUIRED: the database has every migration this code needs.

    Without it, an API deployed before its migrations looks healthy while every
    sign-in fails. A revision this code does not know means the database is
    AHEAD (code rolled back; migrations are additive), which is fine. An
    unreadable ``alembic_version`` is reported but does not fail readiness.
    Postgres only (tests build their SQLite schema from the models).
    """
    if engine.dialect.name != "postgresql":
        return {"status": "ok", "required": True, "state": "not_applicable"}
    try:
        head, known = _known_revisions()
        with engine.connect() as conn:
            if conn.execute(text("SELECT to_regclass('public.alembic_version')")).scalar() is None:
                return {"status": "behind", "required": True, "state": "no_migrations"}
            current = set(conn.execute(text("SELECT version_num FROM public.alembic_version")).scalars())
    except Exception as exc:  # noqa: BLE001 - report, don't crash the probe
        _log.warning("readiness: migration check failed: %s", exc)
        return {"status": "unknown", "required": False, "error": type(exc).__name__}
    if head in current:
        return {"status": "ok", "required": True, "state": "current"}
    if current and not current <= known:
        return {"status": "ok", "required": True, "state": "newer"}
    return {"status": "behind", "required": True, "state": "behind" if current else "no_migrations"}


def _check_redis() -> dict:
    """OPTIONAL dependency: report Redis reachability without failing readiness."""
    if not cache.enabled():
        return {"status": "disabled", "required": False}
    start = time.perf_counter()
    try:
        cache.ping()
        return {
            "status": "ok",
            "required": False,
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001 - optional dep, never fatal
        _log.warning("readiness: redis check failed: %s", exc)
        return {"status": "down", "required": False, "error": type(exc).__name__}


def _check_queue() -> dict:
    """OPTIONAL (Phase 10.5): background job queue depth, never fails readiness.

    ``in_process`` = no Redis: jobs run as in-process BackgroundTasks and are
    lost on restart (documented free-tier limitation, gate G11).
    """
    try:
        import jobs

        queue = jobs.get_queue()
        if queue is None:
            return {"status": "in_process", "required": False}
        return {
            "status": "ok",
            "required": False,
            "queued": int(queue.count),
            "failed": int(queue.failed_job_registry.count),
        }
    except Exception as exc:  # noqa: BLE001 - optional dep, never fatal
        _log.warning("readiness: queue check failed: %s", exc)
        return {"status": "down", "required": False, "error": type(exc).__name__}


def _check_ai() -> dict:
    """OPTIONAL (Phase 10.5): are NEW AI calls currently being refused?

    Reason codes only (kill switch / provider quota cooldown); an uptime
    monitor can alert on ``"status": "degraded"``. Never fails readiness: the
    rest of the platform works without AI (D4).
    """
    try:
        from app.core.config import settings
        from app.services import ai_governance

        reasons = []
        if settings.AI_KILL_SWITCH:
            reasons.append("kill_switch")
        if ai_governance.cooldown_remaining() > 0:
            reasons.append("provider_quota")
        return {"status": "degraded" if reasons else "ok", "required": False, "reasons": reasons}
    except Exception as exc:  # noqa: BLE001
        return {"status": "unknown", "required": False, "error": type(exc).__name__}


def readiness() -> tuple[dict, bool]:
    """Run all checks. Returns (report, ready); ready is False iff a REQUIRED
    dependency is down. Emits an alert on failure."""
    checks = {
        "database": _check_database(),
        "migrations": {"status": "unknown", "required": False},
        "redis": _check_redis(),
        "queue": _check_queue(),
        "ai": _check_ai(),
    }
    # Asking a database that is already down would only wait a second time.
    if checks["database"]["status"] == "ok":
        checks["migrations"] = _check_migrations()
    ready = all(
        c["status"] == "ok"
        for c in checks.values()
        if c.get("required")
    )
    report = {"status": "ready" if ready else "not_ready", "checks": checks}
    if not ready:
        down = [
            name
            for name, c in checks.items()
            if c.get("required") and c["status"] != "ok"
        ]
        emit_alert(
            "readiness_failed",
            f"Readiness check failed: {', '.join(down)}.",
            severity="critical",
            components=down,
        )
    return report, ready
