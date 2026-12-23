"""Security helpers: password hashing (bcrypt), JWT handling, and RBAC deps.

  * hash_password / verify_password - bcrypt
  * create_access_token             - issue a signed JWT
  * get_current_user                - resolve the logged-in user from a token
  * get_current_tenant_id           - the tenant the logged-in user belongs to
  * require_roles(*roles)           - dependency factory for role-gated routes
"""

from datetime import datetime, timedelta, timezone
import hashlib
import secrets

import bcrypt
from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db, set_current_tenant
from app.models import RefreshToken, Section, Tenant, User, UserRole

# auto_error=False so a MISSING Authorization header is not an instant 401 -
# get_current_user then falls back to the httpOnly access-token cookie.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)

# Names of the httpOnly auth cookies (set on login/refresh alongside the JSON
# body). The refresh cookie is path-scoped to the SUPPORTED versioned auth
# routes (/v1/auth/refresh, /v1/auth/logout - what the frontend calls) so it is
# never sent on ordinary API calls.
#
# Phase 5D compatibility change: cookie-based refresh/logout is supported on
# /v1/auth only. The deprecated unversioned /auth/* alias no longer receives
# the refresh cookie (body-token clients are unaffected). Cookies issued under
# the old Path=/auth are expired on every login/refresh/logout response - that
# only removes them from the browser; it does NOT revoke their server-side
# refresh_tokens rows (see clear_legacy_refresh_cookie).
ACCESS_COOKIE_NAME = "access_token"
REFRESH_COOKIE_NAME = "refresh_token"
REFRESH_COOKIE_PATH = f"{settings.API_V1_PREFIX}/auth"
LEGACY_REFRESH_COOKIE_PATH = "/auth"

_BCRYPT_MAX_BYTES = 72  # bcrypt only hashes the first 72 bytes of input

# CA-03.4 new-password policy (PASSWORD_MANAGEMENT_ENABLED). Applies to newly
# chosen passwords only; existing (possibly shorter) passwords keep working.
PASSWORD_MIN_CHARS = 12
PASSWORD_MAX_BYTES = _BCRYPT_MAX_BYTES
PASSWORD_CHANGE_REQUIRED = "password_change_required"


def hash_password(password: str) -> str:
    """Return a salted bcrypt hash of the given plaintext password."""
    pw = password.encode("utf-8")[:_BCRYPT_MAX_BYTES]
    return bcrypt.hashpw(pw, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Check a plaintext password against a stored bcrypt hash."""
    pw = plain.encode("utf-8")[:_BCRYPT_MAX_BYTES]
    return bcrypt.checkpw(pw, hashed.encode("utf-8"))


def password_policy_error(password: str) -> str | None:
    """Return why ``password`` breaks the new-password policy, or None.

    Minimum 12 characters, maximum 72 UTF-8 bytes (bcrypt's input limit:
    longer values are rejected, never truncated). No composition rules; the
    value is never trimmed or altered.
    """
    if len(password) < PASSWORD_MIN_CHARS:
        return f"Password must be at least {PASSWORD_MIN_CHARS} characters"
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:
        return f"Password must be at most {PASSWORD_MAX_BYTES} bytes (UTF-8)"
    return None


def enforce_new_password_policy(password: str) -> None:
    """422 when the flag is on and ``password`` breaks the policy (no-op when off)."""
    if not settings.PASSWORD_MANAGEMENT_ENABLED:
        return
    problem = password_policy_error(password)
    if problem is not None:
        raise HTTPException(
            status_code=422, detail=problem
        )


def generate_temporary_password() -> str:
    """A cryptographically random temporary password that meets the policy.

    16 URL-safe characters (~96 bits), always ASCII, so 12 <= length <= 72 bytes.
    """
    password = secrets.token_urlsafe(12)
    assert password_policy_error(password) is None
    return password


def password_management_enabled(current_user: User | None = None) -> bool:
    """True when CA-03 is switched on (kept as a function for future scoping)."""
    return bool(settings.PASSWORD_MANAGEMENT_ENABLED)


# Owner decision (Milestone 2): sessions that already exist when an institute is
# deactivated keep working for this long, then stop. New sign-ins get no grace.
TENANT_DEACTIVATION_GRACE = timedelta(minutes=30)


def tenant_access_denied(
    db: Session,
    tenant_id: int | None,
    *,
    existing_session: bool = False,
    now: datetime | None = None,
) -> bool:
    """CA-01: True when the institute ``tenant_id`` may not be used right now.

    Only while TENANT_ACTIVE_ENFORCEMENT_ENABLED is on (off = always False).
    Fails closed: a missing tenant id, an unknown tenant or
    ``tenants.is_active = false`` is denied. ``tenants`` has no RLS, so this
    works before the tenant GUC is set (login, refresh, invites).

    ``existing_session`` (access tokens and refresh rotation only): an inactive
    institute is still served until ``deactivated_at`` + 30 minutes. At exactly
    30 minutes access ends. No recorded time = no grace (denied).
    """
    if not settings.TENANT_ACTIVE_ENFORCEMENT_ENABLED:
        return False
    if tenant_id is None:
        return True
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        return True
    if tenant.is_active:
        return False
    if not existing_session or tenant.deactivated_at is None:
        return True
    now = now or datetime.now(timezone.utc)
    return now >= _aware(tenant.deactivated_at) + TENANT_DEACTIVATION_GRACE


def new_session_id() -> str:
    """Id of one login session: the refresh-token family and the ``sid`` claim."""
    return secrets.token_hex(16)


def session_logged_out(db: Session, session_id: str) -> bool:
    """True once the login session was ended by logout (``logged_out_at``).

    Deliberately not "the family has no active token": a harmless refresh race
    between two browser tabs also revokes the family, and must not sign the
    winning tab out.
    """
    return (
        db.scalar(
            select(RefreshToken.id)
            .where(
                RefreshToken.family_id == session_id,
                RefreshToken.logged_out_at.is_not(None),
            )
            .limit(1)
        )
        is not None
    )


def create_access_token(
    subject: str, token_version: int = 0, session_id: str | None = None
) -> str:
    """Create a signed JWT: ``sub`` = user id, ``tv`` = the user's session version,
    ``sid`` = the login session it belongs to (when there is one)."""
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {"sub": subject, "exp": expire, "tv": int(token_version or 0)}
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def access_token_for(user: User, session_id: str | None = None) -> str:
    """Mint an access token for ``user`` carrying its current session version."""
    return create_access_token(str(user.id), user.token_version or 0, session_id)


def get_authenticated_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the logged-in user WITHOUT the forced password-change gate.

    Only the routes a user with a pending forced change must still reach
    (``/auth/me``, ``/auth/change-password``) depend on this directly; every
    other route uses ``get_current_user``. ``/auth/refresh`` and
    ``/auth/logout`` take no access token at all.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    # Bearer header wins; fall back to the httpOnly access-token cookie so a
    # browser client needs no Authorization header at all.
    if not token:
        token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not token:
        raise credentials_exception
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        subject = payload.get("sub")
        if subject is None:
            raise credentials_exception
        # CA-03.5: tokens minted before session versions existed have no
        # ``tv`` claim and count as version 0 (every user's starting version).
        token_version = int(payload.get("tv", 0))
        user_id = int(subject)
        session_id = payload.get("sid")
    except (JWTError, TypeError, ValueError):
        raise credentials_exception

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise credentials_exception
    # A password change or admin reset bumps users.token_version, which makes
    # every access token issued before it invalid at once.
    if token_version != (user.token_version or 0):
        raise credentials_exception
    # Logout ends the whole login session, including a copied access token.
    # Tokens without ``sid`` (minted before this existed) live until expiry.
    if session_id and session_logged_out(db, str(session_id)):
        raise credentials_exception
    # CA-01: a deactivated institute's existing sessions end 30 minutes later.
    if tenant_access_denied(db, user.tenant_id, existing_session=True):
        raise credentials_exception

    # Phase 4 (Postgres RLS): stamp the caller's institute onto THIS request's
    # DB session as early as possible. Almost every authenticated route depends
    # on get_current_user (directly or via require_roles), and FastAPI caches
    # Depends(get_db) per request, so this is the SAME session the route's
    # queries run on. Setting the GUC here - rather than per-router - means
    # every authenticated read/write (including aggregations like the institute
    # dashboard) satisfies FORCE ROW LEVEL SECURITY policies. No-op on
    # non-Postgres backends, and public/unauthenticated routes never reach here.
    set_current_tenant(db, user.tenant_id)
    return user


def get_current_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the logged-in user from the Bearer header OR the access cookie.

    Same signature as before CA-03 (it is also called directly, not only as a
    dependency). CA-03.3: while PASSWORD_MANAGEMENT_ENABLED is on, an account
    that must change its password gets 403 ``password_change_required`` on
    every route that depends on this (i.e. all authenticated application
    APIs). Off = no gate, exactly as before.
    """
    user = get_authenticated_user(request, token=token, db=db)
    if user.must_change_password and password_management_enabled(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=PASSWORD_CHANGE_REQUIRED
        )
    return user


def get_current_tenant_id(current_user: User = Depends(get_current_user)) -> int:
    """Return the tenant id of the logged-in user.

    This is the single source of truth for "which institute is this request
    for?". Routes that read or write tenant-scoped data should depend on this
    and filter every query with ``WHERE tenant_id == <this value>`` so one
    institute can never see or touch another institute's data.

    Usage:
        @router.get("/skills")
        def list_skills(
            tenant_id: int = Depends(get_current_tenant_id),
            db: Session = Depends(get_db),
        ):
            return db.query(Skill).filter(Skill.tenant_id == tenant_id).all()
    """
    return current_user.tenant_id


def require_roles(*allowed_roles: UserRole):
    """Build a dependency that allows only users with one of `allowed_roles`.

    Usage:
        admin_only = require_roles(UserRole.admin)
        @router.post(..., dependencies=[Depends(admin_only)])
    """

    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action",
            )
        return current_user

    return role_checker


def get_scoped_user(
    db: Session,
    user_id: int | None,
    tenant_id: int,
    *,
    role: UserRole | None = None,
) -> User | None:
    """Fetch a user by id ONLY within the caller's tenant (else None).

    Why this exists (security): the ``users`` table deliberately has NO Postgres
    RLS - authentication must read a user by email BEFORE any tenant is known
    (login is a chicken-and-egg: you learn the tenant *from* the user row). The
    side effect is that a plain ``db.get(User, id)`` primary-key lookup happily
    returns a user from ANOTHER institute. Every authenticated, tenant-scoped
    route must therefore funnel user-by-id lookups through here, which enforces
    ``user.tenant_id == <caller's tenant>`` in the application layer so one
    institute can never read or mutate another institute's accounts.

    Returns None when the id is missing, the user does not exist, belongs to a
    different tenant, or (when ``role`` is given) does not have that role - so
    callers keep their existing 404 handling unchanged.
    """
    if user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        return None
    if role is not None and user.role != role:
        return None
    return user


def get_scoped_section(db: Session, section_id: int | None, tenant_id: int) -> Section | None:
    """Fetch a section by id ONLY within the caller's tenant (else None).

    CA-01 (defence in depth): ``sections`` is under FORCE RLS, so on Postgres
    as the restricted runtime role a plain ``db.get(Section, id)`` already
    hides another institute's section. This repeats the check in the
    application layer, like ``get_scoped_user``, so a route stays tenant-safe
    where RLS is not in effect (the SQLite test DB, a misconfigured role).
    Returns None for a missing id, an unknown section or another tenant's
    section, so callers keep their existing 404 "Section not found".
    """
    if section_id is None:
        return None
    section = db.get(Section, section_id)
    if section is None or section.tenant_id != tenant_id:
        return None
    return section


def apply_tenant_guc(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Publish the caller's tenant into the DB session for Postgres RLS (Phase 4).

    Add this as a router-level dependency on tenant-scoped routers
    (``APIRouter(..., dependencies=[Depends(apply_tenant_guc)])``) so every
    authenticated request stamps its institute onto the session via
    ``set_current_tenant`` *before* the route's queries run. FastAPI caches
    ``Depends(get_db)`` per request, so this runs on the SAME session the route
    uses - no contextvars, no threadpool-propagation pitfalls. No-op on
    non-Postgres backends, so it is safe everywhere.
    """
    set_current_tenant(db, current_user.tenant_id)


# ---------------------------------------------------------------------------
# Refresh tokens (httpOnly cookie rotation) - Batch 7
# ---------------------------------------------------------------------------

_refresh_error = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired refresh token",
    headers={"WWW-Authenticate": "Bearer"},
)


def _hash_refresh_token(raw: str) -> str:
    """SHA-256 hex digest used to store/look up a refresh token."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_invite_token(raw: str) -> str:
    """SHA-256 hex digest under which an invite token is stored / looked up.

    Phase 7: tenant and recruiter invite tokens are never stored in plain
    text. The raw token (secrets.token_urlsafe(32), ~256 bits) is returned to
    the inviter exactly once; the DB keeps only this digest, so a leaked DB
    row or backup cannot be redeemed. An unsalted fast hash is sufficient
    because the input is a high-entropy random secret, not a password.
    Migration f0a1b2c3d4e5 converts pre-existing rows with the same digest
    (Postgres sha256() over the UTF-8 bytes), so old pending links keep working.
    """
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _aware(dt: datetime) -> datetime:
    """Treat naive timestamps (SQLite) as UTC so comparisons never crash."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def issue_refresh_token(
    db: Session,
    user: User,
    *,
    family_id: str | None = None,
    user_agent: str | None = None,
) -> str:
    """Create + persist a new refresh-token row; return the RAW token (once)."""
    raw = secrets.token_urlsafe(48)
    row = RefreshToken(
        user_id=user.id,
        tenant_id=user.tenant_id,
        token_hash=_hash_refresh_token(raw),
        family_id=family_id or secrets.token_hex(16),
        user_agent=((user_agent or "")[:255] or None),
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(row)
    db.commit()
    return raw


def _revoke_family(db: Session, family_id: str) -> None:
    """Revoke every still-active token in a rotation family (reuse response)."""
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(RefreshToken).where(
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
        )
    ).all()
    for row in rows:
        row.revoked_at = now
    db.commit()


def lock_user_row(db: Session, user_id: int) -> User | None:
    """Lock one ``users`` row for this transaction and return it freshly loaded.

    CA-03.5: refresh-token rotation, self-service password change and admin
    password reset all take this lock first, so for any ONE user they run one
    at a time (other users are never blocked). ``SELECT ... FOR NO KEY UPDATE``
    (Postgres) conflicts with itself and with ``FOR UPDATE`` / ``UPDATE`` of the
    row, but not with the ``KEY SHARE`` locks taken by inserts that merely
    reference the user (audit rows, notifications, ...). ``populate_existing``
    replaces any stale copy in the session, so callers re-check the CURRENT
    token_version / hash / flags after the lock. The lock is released by the
    caller's commit or rollback. No-op lock on SQLite (single writer).
    """
    return db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )


def rotate_refresh_session(
    db: Session, raw_token: str | None, *, user_agent: str | None = None
) -> tuple[User, str, int]:
    """Validate a refresh token, rotate it; return (user, new_raw_token, token_version).

    Rotation rules (single-use tokens):
      * unknown hash     -> 401
      * already revoked  -> REUSE: revoke the whole family, then 401
      * expired          -> 401
      * inactive user    -> 401
      * otherwise        -> consume this row, mint a successor in-family

    CA-03.5 (race fix): the user's row is locked (``lock_user_row``) BEFORE any
    decision, and the token row is re-read after the lock. A password change or
    admin reset that committed while this request waited has revoked the token,
    so it is refused here (reuse path) instead of minting a successor. The
    returned ``token_version`` is the one read under the lock; the caller must
    mint the access token from it (never from a later re-read of the user).
    """
    if not raw_token:
        raise _refresh_error
    found = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == _hash_refresh_token(raw_token)
        )
    )
    if found is None:
        raise _refresh_error

    # Serialize with password change / admin reset for this user, then re-read
    # the token row: everything below sees the state after any such commit.
    user = lock_user_row(db, found.user_id)
    row = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.id == found.id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        db.rollback()
        raise _refresh_error

    now = datetime.now(timezone.utc)

    # Reuse detection: a previously-rotated (revoked) token was presented again.
    if row.revoked_at is not None:
        _revoke_family(db, row.family_id)
        raise _refresh_error

    if _aware(row.expires_at) <= now:
        db.rollback()
        raise _refresh_error

    if (
        user is None
        or not user.is_active
        or tenant_access_denied(db, user.tenant_id, existing_session=True)
    ):
        db.rollback()
        raise _refresh_error
    token_version = user.token_version or 0

    # Consume this token and mint its successor within the same family.
    new_raw = secrets.token_urlsafe(48)
    successor = RefreshToken(
        user_id=user.id,
        tenant_id=user.tenant_id,
        token_hash=_hash_refresh_token(new_raw),
        family_id=row.family_id,
        user_agent=((user_agent or row.user_agent or "")[:255] or None),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(successor)
    db.flush()
    row.revoked_at = now
    row.replaced_by_id = successor.id
    db.commit()
    return user, new_raw, token_version


def rotate_refresh_token(
    db: Session, raw_token: str | None, *, user_agent: str | None = None
) -> tuple[User, str]:
    """Backward-compatible wrapper: (user, new_raw_token). See rotate_refresh_session."""
    user, new_raw, _version = rotate_refresh_session(db, raw_token, user_agent=user_agent)
    return user, new_raw


def session_id_of(db: Session, raw_token: str) -> str | None:
    """The login session (token family) a raw refresh token belongs to."""
    return db.scalar(
        select(RefreshToken.family_id).where(
            RefreshToken.token_hash == _hash_refresh_token(raw_token)
        )
    )


def revoke_all_refresh_tokens(db: Session, user_id: int) -> int:
    """Revoke every still-active refresh token of a user (all sessions).

    Adds the changes to the caller's transaction (the caller commits). Returns
    how many sessions were revoked.
    """
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
    ).all()
    for row in rows:
        row.revoked_at = now
    return len(rows)


def revoke_refresh_token(db: Session, raw_token: str | None) -> None:
    """Best-effort logout: revoke the presented token's whole family and mark it
    logged out, so the access tokens of that login stop working too."""
    if not raw_token:
        return
    row = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == _hash_refresh_token(raw_token)
        )
    )
    if row is not None:
        db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.family_id == row.family_id,
                RefreshToken.logged_out_at.is_(None),
            )
            .values(logged_out_at=datetime.now(timezone.utc))
        )
        _revoke_family(db, row.family_id)


def set_auth_cookies(
    response: Response, access_token: str, refresh_token: str
) -> None:
    """Set the httpOnly access + refresh cookies (in addition to the JSON body)."""
    secure = settings.cookie_secure
    samesite = settings.cookie_samesite
    domain = settings.COOKIE_DOMAIN or None
    response.set_cookie(
        ACCESS_COOKIE_NAME,
        access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=secure,
        samesite=samesite,
        domain=domain,
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=secure,
        samesite=samesite,
        domain=domain,
        path=REFRESH_COOKIE_PATH,
    )
    clear_legacy_refresh_cookie(response)


def clear_legacy_refresh_cookie(response: Response) -> None:
    """Expire a refresh cookie left over from the old ``Path=/auth`` scope.

    Browser-side cleanup only. A browser never sends that cookie to /v1/auth,
    so the server cannot see (or revoke) its token here: the matching
    refresh_tokens row stays valid until it expires or its family is revoked.
    Skipped if the versioned path ever equals the legacy one.
    """
    if LEGACY_REFRESH_COOKIE_PATH == REFRESH_COOKIE_PATH:
        return
    response.delete_cookie(
        REFRESH_COOKIE_NAME,
        path=LEGACY_REFRESH_COOKIE_PATH,
        domain=settings.COOKIE_DOMAIN or None,
        secure=settings.cookie_secure,
        httponly=True,
        samesite=settings.cookie_samesite,
    )


def clear_auth_cookies(response: Response) -> None:
    """Remove the auth cookies (logout), including any legacy /auth-path one."""
    domain = settings.COOKIE_DOMAIN or None
    secure = settings.cookie_secure
    samesite = settings.cookie_samesite
    response.delete_cookie(
        ACCESS_COOKIE_NAME,
        path="/",
        domain=domain,
        secure=secure,
        httponly=True,
        samesite=samesite,
    )
    response.delete_cookie(
        REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        domain=domain,
        secure=secure,
        httponly=True,
        samesite=samesite,
    )
    clear_legacy_refresh_cookie(response)
