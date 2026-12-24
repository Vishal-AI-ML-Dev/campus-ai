"""Reviewed institute onboarding (Milestone 2, owner decision A).

application -> pending review -> approve | reject | request more information.
Only approval creates the tenant and a single-use invitation for its first
admin; until then the applicant has no account, tenant or access of any kind.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.security import get_current_user, hash_invite_token
from app.models import (
    InstituteApplication,
    InstituteApplicationEvent,
    InviteStatus,
    PlatformOperator,
    Tenant,
    TenantInvite,
    User,
    UserRole,
)
from app.routers.audit import record_audit

INVITE_DAYS = 7
OPEN_STATUSES = ("pending_review", "more_info_requested")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def review_enabled() -> None:
    if not settings.INSTITUTE_REVIEW_ENABLED:
        raise not_found()


def platform_operator(
    _: None = Depends(review_enabled),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Everyone else - institute admins included - gets a 404."""
    if db.get(PlatformOperator, user.id) is None:
        raise not_found()
    return user


def open_scope(db: Session) -> None:
    """Let THIS transaction see the application tables (Postgres RLS)."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT set_config('app.platform_onboarding', 'on', true)"))


def _event(db: Session, app: InstituteApplication, action: str, actor: User | None, note: str | None = None) -> None:
    db.add(InstituteApplicationEvent(
        application_id=app.id, action=action, actor_id=actor.id if actor else None, note=note))


def _user_exists(db: Session, email: str) -> bool:
    return db.scalar(select(User.id).where(User.email == email)) is not None


# --- applicant -------------------------------------------------------------------------
def submit(db: Session, data: dict) -> str:
    """Store the application; returns the applicant's private status code."""
    open_scope(db)
    if db.scalar(select(Tenant.id).where(Tenant.slug == data["slug"])) is not None:
        raise _conflict("This institute code is already in use. Please choose another one.")
    token = secrets.token_urlsafe(32)
    app = InstituteApplication(**data, status="pending_review", status_token_hash=hash_invite_token(token))
    db.add(app)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _conflict("An application with this institute code or e-mail is already being reviewed.")
    _event(db, app, "submitted", None)
    db.commit()
    return token


def _by_token(db: Session, token: str, *, lock: bool = False) -> InstituteApplication:
    open_scope(db)
    stmt = select(InstituteApplication).where(InstituteApplication.status_token_hash == hash_invite_token(token))
    app = db.scalar(stmt.with_for_update() if lock else stmt)
    if app is None:
        raise not_found()
    return app


def applicant_view(db: Session, token: str) -> dict:
    """What the applicant may see: the state and the reviewer's last message."""
    app = _by_token(db, token)
    note = None
    if app.status in ("more_info_requested", "rejected"):
        action = "info_requested" if app.status == "more_info_requested" else "rejected"
        note = db.scalar(
            select(InstituteApplicationEvent.note)
            .where(InstituteApplicationEvent.application_id == app.id, InstituteApplicationEvent.action == action)
            .order_by(InstituteApplicationEvent.id.desc())
            .limit(1)
        )
    return {"institution_name": app.institution_name, "status": app.status, "note": note, "created_at": app.created_at}


def provide_info(db: Session, token: str, message: str) -> dict:
    app = _by_token(db, token, lock=True)
    if app.status != "more_info_requested":
        raise _conflict("No information is being requested for this application.")
    app.status = "pending_review"
    _event(db, app, "info_provided", None, message)
    db.commit()
    return applicant_view(db, token)


# --- operator --------------------------------------------------------------------------
def get_application(db: Session, app_id: int, *, lock: bool = False) -> InstituteApplication:
    open_scope(db)
    stmt = select(InstituteApplication).where(InstituteApplication.id == app_id)
    app = db.scalar(stmt.with_for_update() if lock else stmt)
    if app is None:
        raise not_found()
    return app


def detail(db: Session, app_id: int) -> dict:
    app = get_application(db, app_id)
    events = db.scalars(
        select(InstituteApplicationEvent)
        .where(InstituteApplicationEvent.application_id == app.id)
        .order_by(InstituteApplicationEvent.id)
    ).all()
    invite = db.get(TenantInvite, app.invite_id) if app.invite_id else None
    return {"application": app, "events": events, "invite_status": invite.status.value if invite else None}


def _locked_open(db: Session, app_id: int) -> InstituteApplication:
    """Row lock first: two operators deciding at once are serialized."""
    app = get_application(db, app_id, lock=True)
    if app.status not in OPEN_STATUSES:
        raise _conflict(f"This application is already {app.status}.")
    return app


def decide(db: Session, operator: User, app_id: int, action: str, note: str) -> dict:
    """Reject, or ask the applicant for more information."""
    app = _locked_open(db, app_id)
    app.status = {"rejected": "rejected", "info_requested": "more_info_requested"}[action]
    app.reviewed_by_id, app.reviewed_at = operator.id, _now()
    _event(db, app, action, operator, note)
    record_audit(db, operator, f"institute.application.{action}", f"{app.institution_name} ({app.slug}): {action}",
                 target_type="institute_application", target_id=app.id)
    db.commit()
    return detail(db, app_id)


def _new_admin_invite(db: Session, operator: User, app: InstituteApplication, tenant_id: int) -> str:
    token = secrets.token_urlsafe(32)
    invite = TenantInvite(
        tenant_id=tenant_id,
        email=app.contact_email,
        role=UserRole.admin,
        token_hash=hash_invite_token(token),
        status=InviteStatus.pending,
        invited_by_id=operator.id,
        expires_at=_now() + timedelta(days=INVITE_DAYS),
    )
    db.add(invite)
    db.flush()
    app.invite_id = invite.id
    return token


def approve(db: Session, operator: User, app_id: int, slug: str | None = None) -> tuple[dict, str]:
    """Create the active tenant and its first admin's invitation, atomically.

    Returns the raw token once; only its digest is stored.
    """
    app = _locked_open(db, app_id)
    if slug:
        app.slug = slug
    if _user_exists(db, app.contact_email):
        raise _conflict("An account with this e-mail already exists. Ask the applicant for another address.")
    tenant = Tenant(name=app.institution_name, slug=app.slug, is_active=True)
    db.add(tenant)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise _conflict("This institute code is already in use. Approve with a different code.")
    token = _new_admin_invite(db, operator, app, tenant.id)
    app.status, app.approved_institute_id = "approved", tenant.id
    app.reviewed_by_id, app.reviewed_at = operator.id, _now()
    _event(db, app, "approved", operator)
    record_audit(db, operator, "institute.application.approved", f"{app.institution_name} ({app.slug}) approved",
                 target_type="tenant", target_id=tenant.id)
    db.commit()
    return detail(db, app_id), token


def reissue_invite(db: Session, operator: User, app_id: int) -> tuple[dict, str]:
    """Replace a lost or expired first-admin invitation; the old link stops working."""
    app = get_application(db, app_id, lock=True)
    if app.status != "approved" or app.approved_institute_id is None:
        raise _conflict("Only an approved application has an invitation.")
    old = db.get(TenantInvite, app.invite_id) if app.invite_id else None
    if old is not None and old.status == InviteStatus.accepted or _user_exists(db, app.contact_email):
        raise _conflict("The first admin has already joined.")
    if old is not None:
        old.status = InviteStatus.revoked
    token = _new_admin_invite(db, operator, app, app.approved_institute_id)
    _event(db, app, "invite_reissued", operator)
    db.commit()
    return detail(db, app_id), token


def set_institute_active(db: Session, operator: User, tenant_id: int, active: bool, reason: str) -> Tenant:
    """Deactivate (new sign-ins stop now, open sessions in 30 minutes) or reactivate."""
    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise not_found()
    if tenant.id == operator.tenant_id:
        raise _conflict("You cannot deactivate the CampusAI operations account.")
    if tenant.is_active != active:
        tenant.is_active = active
        record_audit(db, operator, "institute.reactivate" if active else "institute.deactivate",
                     f"{tenant.name} ({tenant.slug}): {reason}", target_type="tenant", target_id=tenant.id)
        db.commit()
        db.refresh(tenant)
    return tenant
