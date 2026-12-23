"""Authentication routes: register, login (JWT), and current-user lookup.

Mounted under the `/auth` prefix by `main.py`.

CA-03 (PASSWORD_MANAGEMENT_ENABLED, default off): POST /auth/change-password.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Tenant, User, UserRole
from app.routers.audit import record_audit
from app.schemas import (
    ChangePasswordRequest,
    MeOut,
    Token,
    TokenRefreshRequest,
    UserCreate,
    UserOut,
)
from app.core.security import (
    REFRESH_COOKIE_NAME,
    clear_auth_cookies,
    create_access_token,
    enforce_new_password_policy,
    get_authenticated_user,
    hash_password,
    issue_refresh_token,
    lock_user_row,
    new_session_id,
    password_management_enabled,
    password_policy_error,
    revoke_all_refresh_tokens,
    revoke_refresh_token,
    rotate_refresh_session,
    session_id_of,
    set_auth_cookies,
    tenant_access_denied,
    verify_password,
)

from app.core.rate_limit import limiter

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
@limiter.limit("15/minute")
def register(
    request: Request,
    response: Response,
    payload: UserCreate,
    db: Session = Depends(get_db),
) -> User:
    """Create a new account. Fails if the email is already taken.

    SECURITY: public self-registration always creates a STUDENT account. Staff
    and recruiter roles are provisioned by an admin or via the recruiter invite
    flow - the caller cannot choose their own role here.

    Multi-tenancy: the student joins the institute identified by
    `payload.tenant_slug`; the account is scoped to that tenant. An unknown or
    inactive slug is rejected so we never create orphan (tenant-less) users.

    SECURITY (approval): the account is created INACTIVE (pending approval).
    Knowing an institute's slug must not be enough to join it. An inactive
    account cannot log in, refresh, or use an access token (login,
    get_current_user and refresh all require is_active). It is also marked
    ``approval_pending`` so it stays distinct from accounts an admin disabled.
    Only an admin of the SAME institute can approve it, via
    POST /admin/users/{id}/approve (the generic status toggle refuses to
    activate a pending account). No session or cookies are issued here, and
    no email is sent (the app has no email verification).
    """
    enforce_new_password_policy(payload.password)  # CA-03.4 (flag-gated)
    tenant = db.scalar(select(Tenant).where(Tenant.slug == payload.tenant_slug))
    if tenant is None or not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown or inactive institute",
        )

    exists = db.scalar(select(User).where(User.email == payload.email))
    if exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=UserRole.student,
        tenant_id=tenant.id,
        is_active=False,  # pending until an admin of this institute approves
        approval_pending=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
@limiter.limit("30/minute")
def login(
    request: Request,
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> Token:
    """Verify credentials and return a JWT access token.

    Note: the OAuth2 form field is called `username`; we use the email there.

    A deactivated account gets the SAME generic 401 (checked after the
    password, so the response does not reveal account state) and no cookies
    or refresh-token row are created.
    """
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Incorrect email or password",
        headers={"WWW-Authenticate": "Bearer"},
    )
    user = db.scalar(select(User).where(User.email == form.username))
    verified_hash = user.hashed_password if user is not None else None
    if (
        user is None
        or not verify_password(form.password, verified_hash)
        or not user.is_active
        # CA-01 (flag-gated): an inactive institute gets the same generic 401.
        or tenant_access_denied(db, user.tenant_id)
    ):
        raise invalid
    # CA-03.5: bcrypt ran without the lock; now take the users-row lock (same
    # order as refresh / change / reset) and re-check that the hash just
    # verified is still current. A password change or admin reset that
    # committed in between (hash replaced, every session revoked) means these
    # credentials are stale: no session is created. The session version is
    # read under the lock; issue_refresh_token's commit releases it.
    user = lock_user_row(db, user.id)
    if user is None or user.hashed_password != verified_hash or not user.is_active:
        db.rollback()
        raise invalid
    session_id = new_session_id()
    access_token = create_access_token(
        str(user.id), user.token_version or 0, session_id
    )
    # Issue a rotating refresh token and set BOTH tokens as httpOnly cookies.
    # The access token is still returned in the body too, so existing Bearer
    # clients (and the test-suite) keep working unchanged.
    refresh_token = issue_refresh_token(
        db, user, family_id=session_id, user_agent=request.headers.get("user-agent")
    )
    set_auth_cookies(response, access_token, refresh_token)
    return Token(access_token=access_token)


@router.post("/refresh", response_model=Token)
@limiter.limit("60/minute")
def refresh(
    request: Request,
    response: Response,
    payload: TokenRefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> Token:
    """Rotate the refresh token and mint a fresh access token.

    The refresh token is read from the httpOnly cookie (browser) or, for
    non-cookie API clients, from the optional JSON body. Rotation is single-use:
    reusing an already-rotated token revokes the entire session family (theft
    defence). New access + refresh cookies are set on success.
    """
    raw = (payload.refresh_token if payload else None) or request.cookies.get(
        REFRESH_COOKIE_NAME
    )
    user, new_refresh, token_version = rotate_refresh_session(
        db, raw, user_agent=request.headers.get("user-agent")
    )
    # CA-03.5: the session version read under the user-row lock, never a later
    # re-read (a reset committing right after this rotation must not hand the
    # new access token its newer version).
    access_token = create_access_token(
        str(user.id), token_version, session_id_of(db, new_refresh)
    )
    set_auth_cookies(response, access_token, new_refresh)
    return Token(access_token=access_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    payload: TokenRefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> None:
    """Log out: revoke the current refresh-token family and clear the cookies."""
    raw = (payload.refresh_token if payload else None) or request.cookies.get(
        REFRESH_COOKIE_NAME
    )
    revoke_refresh_token(db, raw)
    clear_auth_cookies(response)
    return None


@router.get("/me", response_model=MeOut)
def read_me(current_user: User = Depends(get_authenticated_user)) -> MeOut:
    """Return the currently authenticated user (requires a valid token).

    Reachable while a forced password change is pending (CA-03.3) so the
    frontend can learn about it: ``must_change_password`` is true only while
    PASSWORD_MANAGEMENT_ENABLED is on and the account must change its password
    (always false with the flag off).
    """
    out = MeOut.model_validate(current_user)
    out.must_change_password = bool(
        current_user.must_change_password
        and password_management_enabled(current_user)
    )
    return out


@router.post("/change-password", response_model=Token)
@limiter.limit("10/minute")
def change_password(
    request: Request,
    response: Response,
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> Token:
    """CA-03.1: change the caller's own password (404 while the flag is off).

    * wrong ``current_password`` -> 400 (not 401: the session is still valid,
      so the client must not treat it as a logout);
    * the new password must meet the policy (422) and differ from the current
      one (400);
    * on success: new bcrypt hash, ``must_change_password`` cleared,
      ``password_changed_at`` stamped, ``token_version`` bumped (every earlier
      access token dies), every refresh-token session revoked, and a FRESH
      session (access + refresh cookies, token in the body) is issued to the
      caller, who therefore stays signed in. Audited as
      ``user.password_change`` without any secret.
    Reachable while a forced change is pending (that is its purpose).

    Concurrency (CA-03.5): the caller's users row is locked (``lock_user_row``)
    and the session version, password hash and flags are re-read under the
    lock, so a concurrent refresh rotation or admin reset for this user runs
    strictly before or after this change. Revocation, the new hash, the audit
    row and the caller's fresh refresh token commit in ONE transaction, and the
    new access token carries the version written under the lock.
    """
    if not password_management_enabled(current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    problem = password_policy_error(payload.new_password)
    if problem is not None:
        raise HTTPException(
            status_code=422, detail=problem
        )
    # bcrypt work that needs no database state is done before taking the lock.
    new_hash = hash_password(payload.new_password)
    authenticated_version = current_user.token_version or 0

    user = lock_user_row(db, current_user.id)
    if (
        user is None
        or not user.is_active
        or (user.token_version or 0) != authenticated_version
    ):
        # A reset / change committed after this request authenticated: the
        # access token it presented is no longer valid.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not verify_password(payload.current_password, user.hashed_password):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if payload.new_password == payload.current_password or verify_password(
        payload.new_password, user.hashed_password
    ):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The new password must be different from the current password",
        )

    new_version = (user.token_version or 0) + 1
    user.hashed_password = new_hash
    user.must_change_password = False
    user.password_changed_at = datetime.now(timezone.utc)
    user.token_version = new_version
    revoked = revoke_all_refresh_tokens(db, user.id)
    record_audit(
        db,
        user,
        action="user.password_change",
        summary=(
            f"{user.email} changed their password; "
            f"{revoked} session(s) revoked"
        ),
        target_type="user",
        target_id=user.id,
    )
    # Fresh session for the caller only (new family). issue_refresh_token
    # commits, so the change, the revocations, the audit row and this session
    # land atomically and the lock is released only then.
    session_id = new_session_id()
    refresh_token = issue_refresh_token(
        db, user, family_id=session_id, user_agent=request.headers.get("user-agent")
    )
    access_token = create_access_token(str(user.id), new_version, session_id)
    set_auth_cookies(response, access_token, refresh_token)
    return Token(access_token=access_token)
