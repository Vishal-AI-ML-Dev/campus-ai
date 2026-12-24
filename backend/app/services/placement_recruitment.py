"""CA-07 Placement & Recruitment Management - service layer (/recruitment).

Builds on Placement Hub v2 (``services/placement_management.py``): drives,
lifecycle, eligibility, applications, status history and withdrawal are reused,
not duplicated. Decisions D1-D12 and the correction-round policies A-G:
``docs/SESSION_HANDOFF_CA-07.md`` §3 and §17.

* Gate (D1): PLACEMENT_RECRUITMENT_ENABLED + institute in
  PLACEMENT_RECRUITMENT_TENANT_IDS (empty = nobody) + Placement Hub v2 on for
  the institute. Off = every /recruitment route 404s and every hook in the
  existing code returns immediately (existing behaviour unchanged).
* Tenant isolation: every lookup filters by the caller's ``tenant_id``; a
  foreign or missing id is the same 404. Postgres RLS (FORCE) backs it up.
* Concurrency: compare-and-set UPDATEs (offer status, round-candidate
  ``version``), the shared per-student lock for offer responses, unique
  constraints (one record per offer, one notification per event key, one
  candidate row per round+application) - a losing writer gets 409, never a
  silent overwrite.
* History: append-only ``placement_activity_events`` + ``audit_logs``. Audit
  summaries carry ids and statuses only (no names, feedback or salaries).
* Time (Policy E): timestamps are UTC; date-only deadlines are calendar
  dates in the institute's IANA time zone (``institute_profiles.timezone``,
  default Asia/Kolkata). An offer stays acceptable through the end of
  ``expires_on`` locally and is expired from the next local midnight. No
  scheduler exists: ``sweep_expiry`` runs on every offer read/response and on
  demand.
* Offers (Policies A-D): one active accepted offer per student; a second one
  only through a TPO/admin-approved upgrade (atomic, under the per-student
  lock); accepted offers are revoked only by TPO/admin with a reason; the
  placement record is then cancelled, never deleted.
* Read-only oversight (Policies F/G): HOD = teacher with department grants,
  principal = teacher with an institute-wide oversight grant; neither sees
  individual packages.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from fastapi import Depends, HTTPException, status
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user, hash_invite_token
from app.models import (
    Application,
    ApplicationStatus,
    Department,
    Drive,
    InstituteProfile,
    InviteStatus,
    NotificationType,
    Offer,
    OfferStatus,
    PlacementActivityEvent,
    PlacementApplicationSnapshot,
    PlacementCompanyProfile,
    PlacementDepartmentViewer,
    PlacementDriveDepartment,
    PlacementDriveDetails,
    PlacementDriveSettings,
    PlacementNotificationLog,
    PlacementOfferUpgrade,
    PlacementPrincipalViewer,
    PlacementRecord,
    PlacementRecruiterContact,
    PlacementRound,
    PlacementRoundCandidate,
    Recruiter,
    RecruiterInvite,
    RecruiterStatus,
    RecruiterUser,
    Section,
    StudentEnrollment,
    StudentPlacementProfile,
    User,
    UserRole,
)
from app.routers.audit import record_audit
from app.services import classroom
from app.services import placement_management as pm
from app.services.notifications import notify

logger = logging.getLogger(__name__)

MANAGERS = (UserRole.tpo, UserRole.admin)
DEFAULT_TIMEZONE = "Asia/Kolkata"
# India has had no DST since 1945: an exact fallback if the server has no tz database.
_IST_FIXED = timezone(timedelta(hours=5, minutes=30), DEFAULT_TIMEZONE)
# Package aggregates shown to read-only viewers need at least this many students.
PACKAGE_MIN_GROUP = 5
VISIBLE_TO_RECRUITER = (ApplicationStatus.shortlisted, ApplicationStatus.selected)
EXPIRY_WARNING_DAYS = 2
SWEEP_LIMIT = 500
STUDENT_LINK = "/dashboard/placement-recruitment?tab=journey"
STAFF_OFFERS_LINK = "/dashboard/placement-recruitment?tab=offers"
MSG_CHANGED = "This record was changed by someone else. Reload and try again."

ROUND_TRANSITIONS = {
    "planned": frozenset({"in_progress", "cancelled"}),
    "in_progress": frozenset({"completed", "cancelled"}),
}
CRITERIA_FIELDS = ("min_cgpa", "min_attendance", "min_verified_projects", "required_skills")
SETTINGS_CRITERIA = (
    "graduation_years",
    "department_ids",
    "min_tenth_percent",
    "min_twelfth_percent",
    "max_active_backlogs",
    "exclude_placed",
)


# =============================================================================
# Gate, roles, small helpers
# =============================================================================
def enabled_for_tenant(tenant_id: int | None) -> bool:
    """Fail closed (D1): CA-07 switch + listed institute + Placement Hub v2 on."""
    if tenant_id is None or not settings.PLACEMENT_RECRUITMENT_ENABLED:
        return False
    if tenant_id not in classroom._allowed_tenant_ids(settings.PLACEMENT_RECRUITMENT_TENANT_IDS):
        return False
    if not settings.PLACEMENT_MANAGEMENT_ENABLED:
        return False
    return tenant_id in classroom._allowed_tenant_ids(settings.PLACEMENT_MANAGEMENT_TENANT_IDS)


def enabled_for(user: User | None) -> bool:
    return user is not None and enabled_for_tenant(user.tenant_id)


def require_recruitment(current_user: User = Depends(get_current_user)) -> User:
    """Router gate: 404 while CA-07 is off for the caller's institute."""
    if not enabled_for(current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return current_user


def _http(code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


def forbidden() -> HTTPException:
    return _http(status.HTTP_403_FORBIDDEN, "You do not have permission to perform this action")


def not_found(what: str) -> HTTPException:
    return _http(status.HTTP_404_NOT_FOUND, f"{what} not found")


def conflict(message: str) -> HTTPException:
    return _http(status.HTTP_409_CONFLICT, message)


def require_manager(user: User) -> None:
    if user.role not in MANAGERS:
        raise forbidden()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> date:
    """UTC calendar date. Only for non-deadline bookkeeping; offer deadlines use
    ``local_today`` (institute time zone, Policy E)."""
    return _now().date()


def _aware(dt: datetime | None) -> datetime | None:
    return pm._aware(dt)


# --- Institute time zone (Policy E) -------------------------------------------------
def zone_for(name: str | None) -> tzinfo | None:
    """The tzinfo for an IANA name, or None when it cannot be resolved here."""
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError, KeyError):
        return _IST_FIXED if name == DEFAULT_TIMEZONE else None


def valid_timezone_name(name: str) -> bool:
    if zone_for(name) is None:
        return False
    known = available_timezones()
    return name in known if known else name == DEFAULT_TIMEZONE


def institute_timezone(db: Session, tenant_id: int) -> tuple[str, tzinfo]:
    """(name, tzinfo) of the institute; an unset or unusable value falls back to
    the default (logged, never guessed from the client)."""
    stored = db.scalar(select(InstituteProfile.timezone).where(InstituteProfile.tenant_id == tenant_id))
    zone = zone_for(stored)
    if zone is None:
        if stored:
            logger.warning("CA-07: institute %s has an unusable time zone; using %s", tenant_id, DEFAULT_TIMEZONE)
        return DEFAULT_TIMEZONE, zone_for(DEFAULT_TIMEZONE)
    return stored, zone


def local_date(moment: datetime, zone: tzinfo) -> date:
    return _aware(moment).astimezone(zone).date()


def local_today(db: Session, tenant_id: int) -> date:
    return local_date(_now(), institute_timezone(db, tenant_id)[1])


def deadline_utc(expires_on: date, zone: tzinfo) -> datetime:
    """First instant AFTER the deadline: the next local midnight, in UTC."""
    nxt = datetime.combine(expires_on + timedelta(days=1), time.min).replace(tzinfo=zone)
    return nxt.astimezone(timezone.utc)


def offer_expired(offer: Offer, zone: tzinfo, now: datetime | None = None) -> bool:
    return offer.expires_on is not None and (now or _now()) >= deadline_utc(offer.expires_on, zone)


def set_timezone(db: Session, actor: User, name: str) -> str:
    if actor.role != UserRole.admin:
        raise forbidden()
    if not valid_timezone_name(name):
        raise _http(422, f"Unknown or unsupported time zone '{name}'. Use an IANA name such as Asia/Kolkata.")
    profile = db.scalar(select(InstituteProfile).where(InstituteProfile.tenant_id == actor.tenant_id))
    old = profile.timezone if profile is not None else None
    if profile is None:
        profile = InstituteProfile(tenant_id=actor.tenant_id)
        db.add(profile)
    profile.timezone = name
    profile.updated_by_id = actor.id
    record_audit(db, actor, "recruitment.timezone",
                 f"Placement time zone {old or DEFAULT_TIMEZONE + ' (default)'} -> {name}", "tenant", actor.tenant_id)
    db.commit()
    return name


# --- Read-only oversight scope (Policies F/G) ---------------------------------------
@dataclass(frozen=True)
class ReadScope:
    """Who reads reports/records: ``manager`` (TPO/admin, full detail),
    ``principal`` (institute-wide, read-only) or ``hod`` (granted departments,
    read-only). Only managers see individual packages."""

    kind: str
    department_ids: tuple[int, ...] | None

    @property
    def can_see_packages(self) -> bool:
        return self.kind == "manager"

    @property
    def departments(self) -> list[int] | None:
        return list(self.department_ids) if self.department_ids is not None else None


def viewer_department_ids(db: Session, user: User) -> list[int]:
    return sorted(
        db.scalars(
            select(PlacementDepartmentViewer.department_id).where(
                PlacementDepartmentViewer.tenant_id == user.tenant_id,
                PlacementDepartmentViewer.user_id == user.id,
            )
        )
    )


def is_principal_viewer(db: Session, user: User) -> bool:
    if user.role != UserRole.teacher:
        return False
    return db.scalar(
        select(PlacementPrincipalViewer.id).where(
            PlacementPrincipalViewer.tenant_id == user.tenant_id, PlacementPrincipalViewer.user_id == user.id
        )
    ) is not None


def report_scope(db: Session, user: User) -> ReadScope:
    """TPO/admin = manager; a teacher with the principal grant = institute-wide
    read-only; a teacher with department grants = HOD; anyone else 403. Only an
    explicit grant makes a teacher a reader (never the role alone)."""
    if user.role in MANAGERS:
        return ReadScope("manager", None)
    if user.role == UserRole.teacher:
        if is_principal_viewer(db, user):
            return ReadScope("principal", None)
        depts = viewer_department_ids(db, user)
        if depts:
            return ReadScope("hod", tuple(depts))
    raise forbidden()


def access(db: Session, user: User) -> dict:
    teacher = user.role == UserRole.teacher
    principal = teacher and is_principal_viewer(db, user)
    depts = viewer_department_ids(db, user) if teacher and not principal else []
    return dict(
        role=user.role.value,
        can_manage=user.role in MANAGERS,
        is_principal=principal,
        is_admin=user.role == UserRole.admin,
        department_ids=depts,
        can_see_packages=user.role in MANAGERS,
        is_recruiter=user.role == UserRole.recruiter,
        is_student=user.role == UserRole.student,
        timezone=institute_timezone(db, user.tenant_id)[0],
    )


def _names(db: Session, tenant_id: int, user_ids) -> dict[int, str]:
    ids = {i for i in user_ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.tenant_id == tenant_id, User.id.in_(ids))).all())


# =============================================================================
# History + notifications
# =============================================================================
def add_event(
    db: Session,
    actor: User | None,
    entity_type: str,
    entity_id: int,
    action: str,
    *,
    tenant_id: int | None = None,
    from_value: str | None = None,
    to_value: str | None = None,
    details: dict | None = None,
    note: str | None = None,
) -> PlacementActivityEvent:
    event = PlacementActivityEvent(
        tenant_id=tenant_id if tenant_id is not None else actor.tenant_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        from_value=from_value,
        to_value=to_value,
        details_json=details,
        note=note[:500] if note else note,
        actor_id=actor.id if actor is not None else None,
        actor_role=actor.role.value if actor is not None else "system",
    )
    db.add(event)
    return event


def list_events(db: Session, tenant_id: int, entity_type: str, entity_id: int) -> list[dict]:
    rows = list(
        db.scalars(
            select(PlacementActivityEvent)
            .where(
                PlacementActivityEvent.tenant_id == tenant_id,
                PlacementActivityEvent.entity_type == entity_type,
                PlacementActivityEvent.entity_id == entity_id,
            )
            .order_by(PlacementActivityEvent.created_at, PlacementActivityEvent.id)
        )
    )
    names = _names(db, tenant_id, [r.actor_id for r in rows])
    return [
        dict(
            id=r.id,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            action=r.action,
            from_value=r.from_value,
            to_value=r.to_value,
            details=r.details_json,
            note=r.note,
            actor_name=names.get(r.actor_id) if r.actor_id else None,
            actor_role=r.actor_role,
            created_at=r.created_at,
        )
        for r in rows
    ]


def send(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    key: str,
    event_type: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
    actor_id: int | None = None,
) -> bool:
    """One in-app notification per event key (D10). Returns False when the key
    was already delivered. Same transaction as the caller's change."""
    seen = db.scalar(
        select(PlacementNotificationLog.id).where(
            PlacementNotificationLog.tenant_id == tenant_id, PlacementNotificationLog.dedupe_key == key
        )
    )
    if seen is not None:
        return False
    note = notify(
        db, tenant_id=tenant_id, user_id=user_id, type=event_type, title=title, body=body, link=link, actor_id=actor_id
    )
    db.flush()
    db.add(
        PlacementNotificationLog(
            tenant_id=tenant_id,
            dedupe_key=key[:160],
            user_id=user_id,
            event_type=event_type,
            notification_id=note.id,
            channel="in_app",
            status="delivered",
        )
    )
    return True


def notification_log(db: Session, tenant_id: int, event_type: str | None):
    stmt = (
        select(PlacementNotificationLog, User.full_name)
        .join(User, and_(User.id == PlacementNotificationLog.user_id, User.tenant_id == tenant_id))
        .where(PlacementNotificationLog.tenant_id == tenant_id)
        .order_by(PlacementNotificationLog.created_at.desc(), PlacementNotificationLog.id.desc())
    )
    if event_type:
        stmt = stmt.where(PlacementNotificationLog.event_type == event_type)
    return stmt


# =============================================================================
# Companies (D2)
# =============================================================================
def get_profile(db: Session, company: Recruiter) -> PlacementCompanyProfile | None:
    return db.scalar(
        select(PlacementCompanyProfile).where(
            PlacementCompanyProfile.company_id == company.id, PlacementCompanyProfile.tenant_id == company.tenant_id
        )
    )


def ensure_profile(db: Session, company: Recruiter, actor: User) -> PlacementCompanyProfile:
    """Companies onboarded before CA-07 get their profile row (pending) lazily."""
    profile = get_profile(db, company)
    if profile is None:
        profile = PlacementCompanyProfile(
            tenant_id=company.tenant_id,
            company_id=company.id,
            verification_status="pending",
            is_active=company.status != RecruiterStatus.suspended,
            created_by_id=actor.id,
            updated_by_id=actor.id,
        )
        db.add(profile)
        db.flush()
    return profile


def require_company(db: Session, tenant_id: int, company_id: int) -> Recruiter:
    company = db.get(Recruiter, company_id)
    if company is None or company.tenant_id != tenant_id:
        raise not_found("Company")
    return company


def company_state(profile: PlacementCompanyProfile | None, company: Recruiter) -> tuple[str, bool]:
    """(verification status, active) - no profile = pending, active unless suspended."""
    if profile is None:
        return "pending", company.status != RecruiterStatus.suspended
    return profile.verification_status, bool(profile.is_active) and company.status != RecruiterStatus.suspended


def _company_counts(db: Session, tenant_id: int, ids: list[int]) -> tuple[dict, dict, dict]:
    if not ids:
        return {}, {}, {}
    portal = dict(
        db.execute(
            select(RecruiterUser.recruiter_id, func.count(RecruiterUser.id))
            .where(RecruiterUser.tenant_id == tenant_id, RecruiterUser.recruiter_id.in_(ids))
            .group_by(RecruiterUser.recruiter_id)
        ).all()
    )
    contacts = dict(
        db.execute(
            select(PlacementRecruiterContact.company_id, func.count(PlacementRecruiterContact.id))
            .where(PlacementRecruiterContact.tenant_id == tenant_id, PlacementRecruiterContact.company_id.in_(ids))
            .group_by(PlacementRecruiterContact.company_id)
        ).all()
    )
    drives = dict(
        db.execute(
            select(Drive.recruiter_id, func.count(Drive.id))
            .where(Drive.tenant_id == tenant_id, Drive.recruiter_id.in_(ids))
            .group_by(Drive.recruiter_id)
        ).all()
    )
    return portal, contacts, drives


def _verification_expr():
    return func.coalesce(PlacementCompanyProfile.verification_status, "pending")


def companies_stmt(tenant_id: int, q: str | None, verification: str | None, active: bool | None):
    stmt = (
        select(Recruiter, PlacementCompanyProfile)
        .outerjoin(
            PlacementCompanyProfile,
            and_(
                PlacementCompanyProfile.company_id == Recruiter.id,
                PlacementCompanyProfile.tenant_id == tenant_id,
            ),
        )
        .where(Recruiter.tenant_id == tenant_id)
        .order_by(func.lower(Recruiter.company_name), Recruiter.id)
    )
    if q:
        needle = f"%{pm.escape_like(q.strip().lower())}%"
        stmt = stmt.where(
            or_(
                func.lower(Recruiter.company_name).like(needle, escape="\\"),
                func.lower(func.coalesce(PlacementCompanyProfile.industry, "")).like(needle, escape="\\"),
                func.lower(func.coalesce(PlacementCompanyProfile.headquarters, "")).like(needle, escape="\\"),
            )
        )
    if verification:
        stmt = stmt.where(_verification_expr() == verification)
    if active is not None:
        is_active = and_(
            func.coalesce(PlacementCompanyProfile.is_active, True).is_(True),
            Recruiter.status != RecruiterStatus.suspended,
        )
        stmt = stmt.where(is_active if active else ~is_active)
    return stmt


def company_out_many(db: Session, tenant_id: int, rows: list[tuple[Recruiter, PlacementCompanyProfile | None]]) -> list[dict]:
    ids = [c.id for c, _p in rows]
    portal, contacts, drives = _company_counts(db, tenant_id, ids)
    names = _names(db, tenant_id, [p.verified_by_id for _c, p in rows if p is not None])
    out = []
    for company, profile in rows:
        verification, active = company_state(profile, company)
        out.append(
            dict(
                id=company.id,
                company_name=company.company_name,
                website=company.website,
                about=company.about,
                industry=profile.industry if profile else None,
                headquarters=profile.headquarters if profile else None,
                contact_name=profile.contact_name if profile else None,
                contact_email=profile.contact_email if profile else None,
                contact_phone=profile.contact_phone if profile else None,
                verification_status=verification,
                verification_note=profile.verification_note if profile else None,
                verified_at=profile.verified_at if profile else None,
                verified_by_name=names.get(profile.verified_by_id) if profile and profile.verified_by_id else None,
                is_active=active,
                status_note=profile.status_note if profile else None,
                portal_status=company.status.value,
                portal_accounts=int(portal.get(company.id, 0)),
                recruiter_count=int(contacts.get(company.id, 0)),
                drive_count=int(drives.get(company.id, 0)),
                created_at=company.created_at,
            )
        )
    return out


def company_out(db: Session, company: Recruiter) -> dict:
    return company_out_many(db, company.tenant_id, [(company, get_profile(db, company))])[0]


def _duplicate_company(db: Session, tenant_id: int, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(Recruiter.id).where(Recruiter.tenant_id == tenant_id, func.lower(Recruiter.company_name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(Recruiter.id != exclude_id)
    return db.scalar(stmt) is not None


PROFILE_TEXT_FIELDS = ("industry", "headquarters", "contact_name", "contact_email", "contact_phone")


def create_company(db: Session, actor: User, data) -> Recruiter:
    require_manager(actor)
    if _duplicate_company(db, actor.tenant_id, data.company_name):
        raise conflict("A company with this name already exists in your institute.")
    company = Recruiter(
        tenant_id=actor.tenant_id,
        company_name=data.company_name,
        website=data.website,
        about=data.about,
        status=RecruiterStatus.pending,
        created_by_id=actor.id,
    )
    db.add(company)
    db.flush()
    profile = PlacementCompanyProfile(
        tenant_id=actor.tenant_id,
        company_id=company.id,
        verification_status="pending",
        is_active=True,
        created_by_id=actor.id,
        updated_by_id=actor.id,
        **{f: getattr(data, f) for f in PROFILE_TEXT_FIELDS},
    )
    db.add(profile)
    add_event(db, actor, "company", company.id, "created", to_value="pending")
    record_audit(db, actor, "recruitment.company_create", f"Company {company.id} created (pending verification)",
                 "recruiter", company.id)
    db.commit()
    db.refresh(company)
    return company


def update_company(db: Session, actor: User, company: Recruiter, data) -> Recruiter:
    require_manager(actor)
    if _duplicate_company(db, actor.tenant_id, data.company_name, exclude_id=company.id):
        raise conflict("A company with this name already exists in your institute.")
    profile = ensure_profile(db, company, actor)
    changed = []
    for field in ("company_name", "website", "about"):
        if getattr(company, field) != getattr(data, field):
            changed.append(field)
            setattr(company, field, getattr(data, field))
    for field in PROFILE_TEXT_FIELDS:
        if getattr(profile, field) != getattr(data, field):
            changed.append(field)
            setattr(profile, field, getattr(data, field))
    profile.updated_by_id = actor.id
    if changed:
        add_event(db, actor, "company", company.id, "updated", details={"fields": changed})
        record_audit(db, actor, "recruitment.company_update",
                     f"Company {company.id} fields changed: {', '.join(changed)}", "recruiter", company.id)
    db.commit()
    db.refresh(company)
    return company


def set_verification(db: Session, actor: User, company: Recruiter, data) -> Recruiter:
    require_manager(actor)
    profile = ensure_profile(db, company, actor)
    current = profile.verification_status
    if current == data.status:
        raise conflict(f"The company is already {current}.")
    result = db.execute(
        update(PlacementCompanyProfile)
        .where(
            PlacementCompanyProfile.id == profile.id,
            PlacementCompanyProfile.tenant_id == actor.tenant_id,
            PlacementCompanyProfile.verification_status == current,
        )
        .values(
            verification_status=data.status,
            verification_note=data.note,
            verified_by_id=actor.id if data.status == "verified" else None,
            verified_at=_now() if data.status == "verified" else None,
            updated_by_id=actor.id,
            updated_at=_now(),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise conflict(MSG_CHANGED)
    add_event(db, actor, "company", company.id, "verification", from_value=current, to_value=data.status, note=data.note)
    record_audit(db, actor, "recruitment.company_verification",
                 f"Company {company.id} verification: {current} -> {data.status}", "recruiter", company.id)
    db.commit()
    db.refresh(company)
    return company


def set_company_active(db: Session, actor: User, company: Recruiter, active: bool, reason: str | None) -> Recruiter:
    """Deactivating suspends the company's recruiter-portal access (the
    existing ``suspended`` status, enforced by every recruiter route)."""
    require_manager(actor)
    profile = ensure_profile(db, company, actor)
    _verification, current = company_state(profile, company)
    if current == active:
        raise conflict("The company is already " + ("active." if active else "inactive."))
    profile.is_active = active
    profile.status_note = reason
    profile.updated_by_id = actor.id
    if active:
        has_login = db.scalar(
            select(func.count(RecruiterUser.id)).where(
                RecruiterUser.tenant_id == company.tenant_id, RecruiterUser.recruiter_id == company.id
            )
        )
        company.status = RecruiterStatus.active if has_login else RecruiterStatus.pending
    else:
        company.status = RecruiterStatus.suspended
    add_event(db, actor, "company", company.id, "activated" if active else "deactivated",
              from_value="active" if current else "inactive", to_value="active" if active else "inactive", note=reason)
    record_audit(db, actor, "recruitment.company_active",
                 f"Company {company.id} {'activated' if active else 'deactivated'}", "recruiter", company.id)
    db.commit()
    db.refresh(company)
    return company


def company_detail(db: Session, company: Recruiter) -> dict:
    out = company_out(db, company)
    tenant_id = company.tenant_id
    drives = list(
        db.scalars(
            select(Drive).where(Drive.tenant_id == tenant_id, Drive.recruiter_id == company.id).order_by(Drive.created_at.desc())
        )
    )
    ids = [d.id for d in drives]
    ctxs = pm.drive_contexts(db, drives)
    apps = defaultdict(int)
    selected = defaultdict(int)
    accepted = defaultdict(int)
    if ids:
        for drive_id, st, n in db.execute(
            select(Application.drive_id, Application.status, func.count(Application.id))
            .where(Application.tenant_id == tenant_id, Application.drive_id.in_(ids))
            .group_by(Application.drive_id, Application.status)
        ).all():
            apps[drive_id] += n
            if st == ApplicationStatus.selected:
                selected[drive_id] += n
        for drive_id, n in db.execute(
            select(Offer.drive_id, func.count(Offer.id))
            .where(Offer.tenant_id == tenant_id, Offer.drive_id.in_(ids), Offer.status == OfferStatus.accepted)
            .group_by(Offer.drive_id)
        ).all():
            accepted[drive_id] = n
    out["drives"] = [
        dict(
            drive_id=d.id,
            role_title=d.role_title,
            lifecycle=pm.effective_lifecycle(d, ctxs[d.id].cfg),
            created_at=d.created_at,
            applications=apps[d.id],
            selected=selected[d.id],
            offers_accepted=accepted[d.id],
        )
        for d in drives
    ]
    out["portal_logins"] = [
        dict(user_id=u.id, full_name=u.full_name, email=u.email, title=link.title, is_active=u.is_active)
        for link, u in db.execute(
            select(RecruiterUser, User)
            .join(User, and_(User.id == RecruiterUser.user_id, User.tenant_id == tenant_id))
            .where(RecruiterUser.tenant_id == tenant_id, RecruiterUser.recruiter_id == company.id)
            .order_by(User.full_name)
        ).all()
    ]
    out["placed_students"] = int(
        db.scalar(
            select(func.count(func.distinct(Offer.student_id))).where(
                Offer.tenant_id == tenant_id, Offer.recruiter_id == company.id, Offer.status == OfferStatus.accepted
            )
        )
        or 0
    )
    return out


# =============================================================================
# Recruiter records (D3)
# =============================================================================
def require_contact(db: Session, tenant_id: int, contact_id: int) -> PlacementRecruiterContact:
    contact = db.get(PlacementRecruiterContact, contact_id)
    if contact is None or contact.tenant_id != tenant_id:
        raise not_found("Recruiter")
    return contact


def contacts_out(db: Session, tenant_id: int, contacts: list[PlacementRecruiterContact]) -> list[dict]:
    if not contacts:
        return []
    company_names = dict(
        db.execute(
            select(Recruiter.id, Recruiter.company_name).where(
                Recruiter.tenant_id == tenant_id, Recruiter.id.in_({c.company_id for c in contacts})
            )
        ).all()
    )
    users = {
        u.id: u
        for u in db.scalars(
            select(User).where(User.tenant_id == tenant_id, User.id.in_({c.user_id for c in contacts if c.user_id}))
        )
    } if any(c.user_id for c in contacts) else {}
    pending = set(
        db.scalars(
            select(RecruiterInvite.email).where(
                RecruiterInvite.tenant_id == tenant_id,
                RecruiterInvite.status == InviteStatus.pending,
                RecruiterInvite.email.in_({c.email for c in contacts}),
                RecruiterInvite.expires_at > _now(),
            )
        )
    )
    out = []
    for c in contacts:
        user = users.get(c.user_id) if c.user_id else None
        out.append(
            dict(
                id=c.id,
                company_id=c.company_id,
                company_name=company_names.get(c.company_id, ""),
                full_name=c.full_name,
                email=c.email,
                phone=c.phone,
                designation=c.designation,
                is_active=c.is_active,
                has_login=user is not None,
                login_active=user.is_active if user is not None else None,
                pending_invite=c.email in pending,
                created_at=c.created_at,
            )
        )
    return out


def contacts_stmt(tenant_id: int, company_id: int | None, q: str | None):
    stmt = (
        select(PlacementRecruiterContact)
        .where(PlacementRecruiterContact.tenant_id == tenant_id)
        .order_by(func.lower(PlacementRecruiterContact.full_name), PlacementRecruiterContact.id)
    )
    if company_id is not None:
        stmt = stmt.where(PlacementRecruiterContact.company_id == company_id)
    if q:
        needle = f"%{pm.escape_like(q.strip().lower())}%"
        stmt = stmt.where(
            or_(
                func.lower(PlacementRecruiterContact.full_name).like(needle, escape="\\"),
                func.lower(PlacementRecruiterContact.email).like(needle, escape="\\"),
            )
        )
    return stmt


def _linked_login(db: Session, tenant_id: int, company_id: int, email: str) -> int | None:
    """The existing recruiter login of THIS company with this e-mail, if any."""
    return db.scalar(
        select(User.id)
        .join(RecruiterUser, and_(RecruiterUser.user_id == User.id, RecruiterUser.tenant_id == tenant_id))
        .where(
            User.tenant_id == tenant_id,
            User.email == email,
            User.role == UserRole.recruiter,
            RecruiterUser.recruiter_id == company_id,
        )
    )


def create_contact(db: Session, actor: User, company: Recruiter, data) -> PlacementRecruiterContact:
    require_manager(actor)
    taken = db.scalar(
        select(PlacementRecruiterContact.id).where(
            PlacementRecruiterContact.tenant_id == actor.tenant_id, PlacementRecruiterContact.email == data.email
        )
    )
    if taken is not None:
        raise conflict("A recruiter with this e-mail is already recorded.")
    contact = PlacementRecruiterContact(
        tenant_id=actor.tenant_id,
        company_id=company.id,
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        designation=data.designation,
        is_active=True,
        user_id=_linked_login(db, actor.tenant_id, company.id, data.email),
        created_by_id=actor.id,
    )
    db.add(contact)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("A recruiter with this e-mail is already recorded.")
    add_event(db, actor, "recruiter", contact.id, "created", details={"company_id": company.id})
    record_audit(db, actor, "recruitment.recruiter_create",
                 f"Recruiter record {contact.id} added to company {company.id}", "recruiter_contact", contact.id)
    db.commit()
    db.refresh(contact)
    return contact


def update_contact(db: Session, actor: User, contact: PlacementRecruiterContact, data) -> PlacementRecruiterContact:
    require_manager(actor)
    if data.email != contact.email:
        if contact.user_id is not None:
            raise conflict("This recruiter has a login; its e-mail cannot be changed here.")
        taken = db.scalar(
            select(PlacementRecruiterContact.id).where(
                PlacementRecruiterContact.tenant_id == actor.tenant_id,
                PlacementRecruiterContact.email == data.email,
                PlacementRecruiterContact.id != contact.id,
            )
        )
        if taken is not None:
            raise conflict("A recruiter with this e-mail is already recorded.")
    changed = [f for f in ("full_name", "email", "phone", "designation") if getattr(contact, f) != getattr(data, f)]
    for f in changed:
        setattr(contact, f, getattr(data, f))
    if changed:
        add_event(db, actor, "recruiter", contact.id, "updated", details={"fields": changed})
        record_audit(db, actor, "recruitment.recruiter_update",
                     f"Recruiter record {contact.id} fields changed: {', '.join(changed)}", "recruiter_contact", contact.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("A recruiter with this e-mail is already recorded.")
    db.refresh(contact)
    return contact


def set_contact_active(db: Session, actor: User, contact: PlacementRecruiterContact, active: bool, reason: str | None):
    """Deactivating a record that has a login also deactivates that login (D3)."""
    require_manager(actor)
    if contact.is_active == active:
        raise conflict("The recruiter is already " + ("active." if active else "inactive."))
    contact.is_active = active
    if contact.user_id is not None:
        user = db.get(User, contact.user_id)
        if user is not None and user.tenant_id == actor.tenant_id and user.role == UserRole.recruiter:
            user.is_active = active
    add_event(db, actor, "recruiter", contact.id, "activated" if active else "deactivated", note=reason,
              details={"login_affected": contact.user_id is not None})
    record_audit(db, actor, "recruitment.recruiter_active",
                 f"Recruiter record {contact.id} {'activated' if active else 'deactivated'}"
                 + (" (login too)" if contact.user_id is not None else ""), "recruiter_contact", contact.id)
    db.commit()
    db.refresh(contact)
    return contact


def invite_contact(db: Session, actor: User, contact: PlacementRecruiterContact, days: int) -> dict:
    """Login access only through the existing single-use invite (D3)."""
    require_manager(actor)
    company = require_company(db, actor.tenant_id, contact.company_id)
    verification, active = company_state(get_profile(db, company), company)
    if verification != "verified" or not active:
        raise conflict("Only a verified, active company's recruiters can be given portal access.")
    if not contact.is_active:
        raise conflict("Activate the recruiter record first.")
    if contact.user_id is not None:
        raise conflict("This recruiter already has a login.")
    if db.scalar(select(User.id).where(User.email == contact.email)) is not None:
        raise conflict("An account with this e-mail already exists.")
    pending = db.scalar(
        select(RecruiterInvite.id).where(
            RecruiterInvite.tenant_id == actor.tenant_id,
            RecruiterInvite.email == contact.email,
            RecruiterInvite.status == InviteStatus.pending,
            RecruiterInvite.expires_at > _now(),
        )
    )
    if pending is not None:
        raise conflict("A pending invite already exists for this e-mail.")
    import secrets

    token = secrets.token_urlsafe(32)
    invite = RecruiterInvite(
        tenant_id=actor.tenant_id,
        recruiter_id=company.id,
        email=contact.email,
        token_hash=hash_invite_token(token),
        status=InviteStatus.pending,
        title=contact.designation,
        invited_by_id=actor.id,
        expires_at=_now() + timedelta(days=days),
    )
    db.add(invite)
    add_event(db, actor, "recruiter", contact.id, "invited", details={"expires_in_days": days})
    record_audit(db, actor, "recruiter.invite", f"Invited recruiter record {contact.id} to the portal",
                 "recruiter", company.id)
    db.commit()
    db.refresh(invite)
    return dict(
        contact_id=contact.id,
        email=contact.email,
        expires_at=invite.expires_at,
        accept_path=f"/recruiter/accept-invite?token={token}",
    )


def link_contact_on_accept(db: Session, invite: RecruiterInvite, user: User) -> None:
    """Called by the existing accept-invite route: link the recruiter record
    (if one exists for this company + e-mail) to the new login."""
    contact = db.scalar(
        select(PlacementRecruiterContact).where(
            PlacementRecruiterContact.tenant_id == invite.tenant_id,
            PlacementRecruiterContact.company_id == invite.recruiter_id,
            PlacementRecruiterContact.email == invite.email,
            PlacementRecruiterContact.user_id.is_(None),
        )
    )
    if contact is not None:
        contact.user_id = user.id


# =============================================================================
# Drives (hooks used by Placement Hub v2 + CA-07 drive management)
# =============================================================================
def get_details(db: Session, drive: Drive) -> PlacementDriveDetails | None:
    return db.scalar(
        select(PlacementDriveDetails).where(
            PlacementDriveDetails.drive_id == drive.id, PlacementDriveDetails.tenant_id == drive.tenant_id
        )
    )


def drives_requiring_active_enrollment(db: Session, tenant_id: int, drive_ids: list[int]) -> set[int]:
    if not drive_ids:
        return set()
    return set(
        db.scalars(
            select(PlacementDriveDetails.drive_id).where(
                PlacementDriveDetails.tenant_id == tenant_id,
                PlacementDriveDetails.drive_id.in_(drive_ids),
                PlacementDriveDetails.require_active_enrollment.is_(True),
            )
        )
    )


def actively_enrolled_students(db: Session, tenant_id: int) -> frozenset[int]:
    return frozenset(
        db.scalars(
            select(StudentEnrollment.student_id).where(
                StudentEnrollment.tenant_id == tenant_id, StudentEnrollment.status == "active"
            )
        )
    )


def check_publishable(db: Session, drive: Drive) -> None:
    """Hook (v2 lifecycle): with CA-07 on, only a drive linked to a verified,
    active company can be published (D2)."""
    if not enabled_for_tenant(drive.tenant_id):
        return
    if drive.recruiter_id is None:
        raise conflict("Link this drive to a verified company before publishing it.")
    company = db.get(Recruiter, drive.recruiter_id)
    if company is None or company.tenant_id != drive.tenant_id:
        raise conflict("Link this drive to a verified company before publishing it.")
    verification, active = company_state(get_profile(db, company), company)
    if verification != "verified":
        raise conflict("The company must be verified before its drive can be published.")
    if not active:
        raise conflict("The company is inactive; reactivate it before publishing the drive.")


def check_company_open_for_applications(db: Session, drive: Drive) -> None:
    """Hook (v2 apply): with CA-07 on, a drive whose company was deactivated or
    lost its verification after publishing takes no new applications."""
    if not enabled_for_tenant(drive.tenant_id) or drive.recruiter_id is None:
        return
    company = db.get(Recruiter, drive.recruiter_id)
    if company is None or company.tenant_id != drive.tenant_id:
        return
    verification, active = company_state(get_profile(db, company), company)
    if verification != "verified" or not active:
        raise _http(status.HTTP_400_BAD_REQUEST, "This drive is not accepting applications.")


def record_drive_lifecycle(db: Session, actor: User, drive: Drive, current: str, to: str) -> None:
    """Hook (v2 lifecycle): history + the cancellation reason (CA-07 on only)."""
    if not enabled_for_tenant(drive.tenant_id):
        return
    reason = db.info.pop("ca07_lifecycle_reason", None)
    if to == "cancelled" and reason:
        details = get_details(db, drive)
        if details is None:
            details = PlacementDriveDetails(tenant_id=drive.tenant_id, drive_id=drive.id, employment_type="full_time",
                                            created_by_id=actor.id)
            db.add(details)
        details.cancel_reason = reason
        details.updated_by_id = actor.id
    add_event(db, actor, "drive", drive.id, "lifecycle", from_value=current, to_value=to, note=reason)


def snapshot_application(db: Session, application: Application, eligible: bool, reasons: list[dict], metrics: dict) -> None:
    """Hook (v2 apply): keep the evaluation the application was accepted on."""
    if not enabled_for_tenant(application.tenant_id):
        return
    db.add(
        PlacementApplicationSnapshot(
            tenant_id=application.tenant_id,
            application_id=application.id,
            eligible=bool(eligible),
            reasons_json=[dict(r) for r in reasons],
            metrics_json={
                "cgpa": metrics.get("cgpa"),
                "attendance": metrics.get("attendance"),
                "verified_skills": list(metrics.get("verified_skills") or []),
                "verified_projects": metrics.get("verified_projects"),
            },
        )
    )


def _usable_company(db: Session, tenant_id: int, company_id: int) -> Recruiter:
    company = require_company(db, tenant_id, company_id)
    verification, active = company_state(get_profile(db, company), company)
    if verification == "rejected":
        raise conflict("This company's verification was rejected.")
    if not active:
        raise conflict("This company is inactive.")
    return company


def _drive_fields(data, company: Recruiter) -> dict:
    return dict(
        company_name=company.company_name,
        role_title=data.role_title,
        description=data.description,
        location=data.location,
        package_lpa=data.package_lpa,
        min_cgpa=data.min_cgpa,
        min_attendance=data.min_attendance,
        min_verified_projects=data.min_verified_projects,
        required_skills=data.required_skills,
        deadline=data.settings.applications_close_at.date() if data.settings.applications_close_at else None,
    )


DETAIL_FIELDS = ("employment_type", "drive_date", "vacancies", "selection_process", "ctc_details",
                 "require_active_enrollment")


def create_drive(db: Session, actor: User, data) -> Drive:
    require_manager(actor)
    company = _usable_company(db, actor.tenant_id, data.company_id)
    pm._validate_departments(db, actor.tenant_id, data.settings.department_ids)
    drive = Drive(tenant_id=actor.tenant_id, created_by_id=actor.id, is_open=False, recruiter_id=company.id,
                  **_drive_fields(data, company))
    db.add(drive)
    db.flush()
    cfg = pm._new_settings(drive, actor, "draft")
    pm._apply_settings_fields(cfg, data.settings)
    db.add(cfg)
    for dept_id in data.settings.department_ids:
        db.add(PlacementDriveDepartment(tenant_id=drive.tenant_id, drive_id=drive.id, department_id=dept_id))
    db.add(
        PlacementDriveDetails(
            tenant_id=drive.tenant_id, drive_id=drive.id, created_by_id=actor.id, updated_by_id=actor.id,
            **{f: getattr(data, f) for f in DETAIL_FIELDS},
        )
    )
    add_event(db, actor, "drive", drive.id, "created", to_value="draft", details={"company_id": company.id})
    record_audit(db, actor, "recruitment.drive_create", f"Drive {drive.id} created as draft for company {company.id}",
                 "drive", drive.id)
    db.commit()
    db.refresh(drive)
    return drive


def _application_count(db: Session, drive: Drive) -> int:
    return int(
        db.scalar(
            select(func.count(Application.id)).where(Application.tenant_id == drive.tenant_id, Application.drive_id == drive.id)
        )
        or 0
    )


def _settings_tuple(cfg: PlacementDriveSettings | None, dept_ids: list[int]) -> dict:
    if cfg is None:
        return {k: None for k in SETTINGS_CRITERIA}
    return dict(
        graduation_years=sorted(cfg.graduation_years_json or []),
        department_ids=sorted(dept_ids),
        min_tenth_percent=cfg.min_tenth_percent,
        min_twelfth_percent=cfg.min_twelfth_percent,
        max_active_backlogs=cfg.max_active_backlogs,
        exclude_placed=cfg.exclude_placed,
    )


def update_drive(db: Session, actor: User, drive: Drive, data) -> Drive:
    """Full edit while draft; once applications exist, eligibility criteria and
    the company are locked (no silent rewrite of who could apply)."""
    require_manager(actor)
    cfg = pm.get_settings(db, drive)
    lifecycle = pm.effective_lifecycle(drive, cfg)
    if lifecycle in ("completed", "cancelled"):
        raise conflict(f"A {lifecycle} drive cannot be edited.")
    details = get_details(db, drive)
    company_changed = drive.recruiter_id != data.company_id
    company = _usable_company(db, actor.tenant_id, data.company_id) if company_changed else require_company(
        db, actor.tenant_id, data.company_id
    )
    pm._validate_departments(db, actor.tenant_id, data.settings.department_ids)
    old_criteria = {f: getattr(drive, f) for f in CRITERIA_FIELDS}
    old_criteria["require_active_enrollment"] = details.require_active_enrollment if details else False
    old_criteria.update(_settings_tuple(cfg, pm.drive_department_ids(db, drive) if cfg else []))
    new_criteria = {f: getattr(data, f) for f in CRITERIA_FIELDS}
    new_criteria["require_active_enrollment"] = data.require_active_enrollment
    new_criteria.update(
        dict(
            graduation_years=sorted(data.settings.graduation_years),
            department_ids=sorted(data.settings.department_ids),
            min_tenth_percent=data.settings.min_tenth_percent,
            min_twelfth_percent=data.settings.min_twelfth_percent,
            max_active_backlogs=data.settings.max_active_backlogs,
            exclude_placed=data.settings.exclude_placed,
        )
    )
    if cfg is None:
        # Legacy drive without v2 settings: compare only what exists.
        for key in SETTINGS_CRITERIA:
            old_criteria[key] = new_criteria[key] if new_criteria[key] in (None, [], False) else "__unset__"
    criteria_changed = sorted(k for k in new_criteria if old_criteria.get(k) != new_criteria[k])
    if _application_count(db, drive):
        if company_changed:
            raise conflict("Students have already applied; the company of this drive cannot be changed.")
        if criteria_changed:
            raise conflict(
                "Students have already applied; eligibility criteria cannot be changed ("
                + ", ".join(criteria_changed) + "). Create a new drive instead."
            )
    if company_changed and lifecycle != "draft":
        raise conflict("The company can only be changed while the drive is a draft.")

    fields = _drive_fields(data, company)
    changed = sorted(k for k, v in fields.items() if getattr(drive, k) != v)
    for k, v in fields.items():
        setattr(drive, k, v)
    if company_changed:
        drive.recruiter_id = company.id
        changed.append("company")
    if cfg is None:
        cfg = pm._new_settings(drive, actor, lifecycle)
        db.add(cfg)
    pm._apply_settings_fields(cfg, data.settings)
    cfg.updated_by_id = actor.id
    pm._replace_departments(db, drive, data.settings.department_ids)
    if details is None:
        details = PlacementDriveDetails(tenant_id=drive.tenant_id, drive_id=drive.id, created_by_id=actor.id)
        db.add(details)
    for f in DETAIL_FIELDS:
        if getattr(details, f) != getattr(data, f):
            changed.append(f)
        setattr(details, f, getattr(data, f))
    details.updated_by_id = actor.id
    changed = sorted(set(changed) | set(criteria_changed))
    add_event(db, actor, "drive", drive.id, "updated", details={"fields": changed})
    record_audit(db, actor, "recruitment.drive_update",
                 f"Drive {drive.id} fields changed: {', '.join(changed) or 'none'}", "drive", drive.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("The drive was changed at the same time. Reload and try again.")
    db.refresh(drive)
    return drive


def transition(db: Session, actor: User, drive: Drive, to: str, reason: str | None) -> None:
    require_manager(actor)
    db.info["ca07_lifecycle_reason"] = reason
    try:
        pm.transition_drive(db, actor, drive, to)
    finally:
        db.info.pop("ca07_lifecycle_reason", None)


def _lifecycle_expr(tenant_id: int):
    return func.coalesce(
        PlacementDriveSettings.lifecycle,
        case((Drive.is_open.is_(True), "published"), else_="closed"),
    )


def drives_stmt(tenant_id: int, q: str | None, lifecycle: str | None, company_id: int | None):
    stmt = (
        select(Drive)
        .outerjoin(
            PlacementDriveSettings,
            and_(PlacementDriveSettings.drive_id == Drive.id, PlacementDriveSettings.tenant_id == tenant_id),
        )
        .where(Drive.tenant_id == tenant_id)
        .order_by(Drive.created_at.desc(), Drive.id.desc())
    )
    if q:
        needle = f"%{pm.escape_like(q.strip().lower())}%"
        stmt = stmt.where(
            or_(
                func.lower(Drive.company_name).like(needle, escape="\\"),
                func.lower(Drive.role_title).like(needle, escape="\\"),
            )
        )
    if lifecycle:
        stmt = stmt.where(_lifecycle_expr(tenant_id) == lifecycle)
    if company_id is not None:
        stmt = stmt.where(Drive.recruiter_id == company_id)
    return stmt


def _drive_counts(db: Session, tenant_id: int, ids: list[int]) -> dict[int, dict]:
    keys = ("applications", "applied", "shortlisted", "selected", "rejected", "withdrawn", "in_interview",
            "offers_extended", "offers_accepted")
    out = {i: {k: 0 for k in keys} for i in ids}
    if not ids:
        return out
    for drive_id, st, n in db.execute(
        select(Application.drive_id, Application.status, func.count(Application.id))
        .where(Application.tenant_id == tenant_id, Application.drive_id.in_(ids))
        .group_by(Application.drive_id, Application.status)
    ).all():
        out[drive_id]["applications"] += n
        out[drive_id][st.value] = out[drive_id].get(st.value, 0) + n
    for drive_id, st, n in db.execute(
        select(Offer.drive_id, Offer.status, func.count(Offer.id))
        .where(Offer.tenant_id == tenant_id, Offer.drive_id.in_(ids))
        .group_by(Offer.drive_id, Offer.status)
    ).all():
        if st == OfferStatus.extended:
            out[drive_id]["offers_extended"] = n
        elif st == OfferStatus.accepted:
            out[drive_id]["offers_accepted"] = n
    for drive_id, n in db.execute(
        select(PlacementRound.drive_id, func.count(func.distinct(PlacementRoundCandidate.application_id)))
        .join(
            PlacementRoundCandidate,
            and_(PlacementRoundCandidate.round_id == PlacementRound.id, PlacementRoundCandidate.tenant_id == tenant_id),
        )
        .join(Application, Application.id == PlacementRoundCandidate.application_id)
        .where(
            PlacementRound.tenant_id == tenant_id,
            PlacementRound.drive_id.in_(ids),
            PlacementRoundCandidate.schedule_status == "scheduled",
            PlacementRoundCandidate.result_status == "draft",
            Application.status == ApplicationStatus.shortlisted,
        )
        .group_by(PlacementRound.drive_id)
    ).all():
        out[drive_id]["in_interview"] = n
    return out


def drives_out(db: Session, tenant_id: int, drives: list[Drive]) -> list[dict]:
    if not drives:
        return []
    ids = [d.id for d in drives]
    ctxs = pm.drive_contexts(db, drives)
    details = {
        d.drive_id: d
        for d in db.scalars(
            select(PlacementDriveDetails).where(
                PlacementDriveDetails.tenant_id == tenant_id, PlacementDriveDetails.drive_id.in_(ids)
            )
        )
    }
    company_ids = {d.recruiter_id for d in drives if d.recruiter_id}
    companies = {}
    if company_ids:
        for c, p in db.execute(
            select(Recruiter, PlacementCompanyProfile)
            .outerjoin(
                PlacementCompanyProfile,
                and_(PlacementCompanyProfile.company_id == Recruiter.id, PlacementCompanyProfile.tenant_id == tenant_id),
            )
            .where(Recruiter.tenant_id == tenant_id, Recruiter.id.in_(company_ids))
        ).all():
            companies[c.id] = company_state(p, c)
    counts = _drive_counts(db, tenant_id, ids)
    rounds = dict(
        db.execute(
            select(PlacementRound.drive_id, func.count(PlacementRound.id))
            .where(PlacementRound.tenant_id == tenant_id, PlacementRound.drive_id.in_(ids))
            .group_by(PlacementRound.drive_id)
        ).all()
    )
    dept_map: dict[int, list[int]] = defaultdict(list)
    for drive_id, dept_id in db.execute(
        select(PlacementDriveDepartment.drive_id, PlacementDriveDepartment.department_id).where(
            PlacementDriveDepartment.tenant_id == tenant_id, PlacementDriveDepartment.drive_id.in_(ids)
        )
    ).all():
        dept_map[drive_id].append(dept_id)
    out = []
    for d in drives:
        cfg = ctxs[d.id].cfg
        det = details.get(d.id)
        verification, active = companies.get(d.recruiter_id, ("pending", False)) if d.recruiter_id else ("pending", False)
        settings_out = dict(
            drive_id=d.id,
            configured=cfg is not None,
            lifecycle=pm.effective_lifecycle(d, cfg),
            is_open=d.is_open,
            applications_open_at=_aware(cfg.applications_open_at) if cfg else None,
            applications_close_at=_aware(cfg.applications_close_at) if cfg else None,
            academic_year=cfg.academic_year if cfg else None,
            graduation_years=list(cfg.graduation_years_json or []) if cfg else [],
            department_ids=sorted(dept_map.get(d.id, [])) if cfg else [],
            min_tenth_percent=cfg.min_tenth_percent if cfg else None,
            min_twelfth_percent=cfg.min_twelfth_percent if cfg else None,
            max_active_backlogs=cfg.max_active_backlogs if cfg else None,
            exclude_placed=cfg.exclude_placed if cfg else False,
        )
        out.append(
            dict(
                id=d.id,
                company_id=d.recruiter_id,
                company_name=d.company_name,
                company_verified=verification == "verified",
                company_active=active,
                role_title=d.role_title,
                description=d.description,
                location=d.location,
                package_lpa=d.package_lpa,
                ctc_details=det.ctc_details if det else None,
                employment_type=det.employment_type if det else "full_time",
                drive_date=det.drive_date if det else None,
                vacancies=det.vacancies if det else None,
                selection_process=det.selection_process if det else None,
                min_cgpa=d.min_cgpa,
                min_attendance=d.min_attendance,
                min_verified_projects=d.min_verified_projects,
                required_skills=d.required_skills,
                require_active_enrollment=det.require_active_enrollment if det else False,
                cancel_reason=det.cancel_reason if det else None,
                settings=settings_out,
                has_details=det is not None,
                counts=counts[d.id],
                rounds=int(rounds.get(d.id, 0)),
                created_at=d.created_at,
            )
        )
    return out


# =============================================================================
# Applications: stage + detail
# =============================================================================
def derive_stage(app_status: ApplicationStatus, candidates: list[PlacementRoundCandidate], offer_status: str | None) -> str:
    """Display stage (D5) - never stored."""
    if app_status in (ApplicationStatus.withdrawn, ApplicationStatus.rejected):
        return app_status.value
    if offer_status == OfferStatus.accepted.value:
        return "offer_accepted"
    if offer_status == OfferStatus.extended.value:
        return "offer_received"
    if app_status == ApplicationStatus.selected:
        return "selected"
    if app_status == ApplicationStatus.shortlisted and any(
        c.schedule_status == "scheduled" and c.result_status == "draft" for c in candidates
    ):
        return "in_interview"
    return app_status.value


def require_application(db: Session, tenant_id: int, application_id: int) -> tuple[Application, Drive]:
    application = db.get(Application, application_id)
    if application is None or application.tenant_id != tenant_id:
        raise not_found("Application")
    drive = db.get(Drive, application.drive_id)
    if drive is None or drive.tenant_id != tenant_id:
        raise not_found("Application")
    return application, drive


def application_detail(db: Session, tenant_id: int, application_id: int) -> dict:
    application, drive = require_application(db, tenant_id, application_id)
    student = db.get(User, application.student_id)
    dept = pm.departments_for(db, tenant_id, [student])[student.id] if student else (None, None, None)
    snap = db.scalar(
        select(PlacementApplicationSnapshot).where(
            PlacementApplicationSnapshot.tenant_id == tenant_id,
            PlacementApplicationSnapshot.application_id == application.id,
        )
    )
    cands = _candidates_for_applications(db, tenant_id, [application.id]).get(application.id, [])
    offer = db.scalar(select(Offer).where(Offer.tenant_id == tenant_id, Offer.application_id == application.id))
    history = [
        dict(from_status=e.from_status, to_status=e.to_status, actor_role=e.actor_role, note=e.note, created_at=e.created_at)
        for e in pm.application_history(db, application)
    ]
    return dict(
        application_id=application.id,
        drive_id=drive.id,
        student_id=application.student_id,
        student_name=student.full_name if student else "(unknown)",
        department_name=dept[1],
        status=application.status,
        stage=derive_stage(application.status, [c for c, _r in cands], offer.status.value if offer else None),
        note=application.note,
        created_at=application.created_at,
        decided_at=application.decided_at,
        snapshot=dict(eligible=snap.eligible, reasons=snap.reasons_json, metrics=snap.metrics_json,
                      captured_at=snap.captured_at) if snap else None,
        history=history,
        rounds=[
            dict(round_id=r.id, round_name=r.name, sequence=r.sequence, schedule_status=c.schedule_status,
                 scheduled_start=_aware(c.scheduled_start), attendance=c.attendance, outcome=c.outcome,
                 result_status=c.result_status)
            for c, r in cands
        ],
        offer=offers_out(db, tenant_id, [offer])[0] if offer else None,
    )


# =============================================================================
# Interview rounds (Modules G/H)
# =============================================================================
def require_round(db: Session, tenant_id: int, round_id: int) -> tuple[PlacementRound, Drive]:
    rnd = db.get(PlacementRound, round_id)
    if rnd is None or rnd.tenant_id != tenant_id:
        raise not_found("Round")
    drive = db.get(Drive, rnd.drive_id)
    if drive is None or drive.tenant_id != tenant_id:
        raise not_found("Round")
    return rnd, drive


def require_candidate(db: Session, tenant_id: int, candidate_id: int) -> tuple[PlacementRoundCandidate, PlacementRound, Drive]:
    cand = db.get(PlacementRoundCandidate, candidate_id)
    if cand is None or cand.tenant_id != tenant_id:
        raise not_found("Candidate")
    rnd, drive = require_round(db, tenant_id, cand.round_id)
    return cand, rnd, drive


def _drive_open_for_rounds(db: Session, drive: Drive) -> None:
    lifecycle = pm.effective_lifecycle(drive, pm.get_settings(db, drive))
    if lifecycle in ("cancelled", "completed"):
        raise conflict(f"This drive is {lifecycle}; its rounds can no longer be changed.")


def _round_editable(rnd: PlacementRound) -> None:
    if rnd.status in ("completed", "cancelled"):
        raise conflict(f"This round is {rnd.status} and can no longer be changed.")


def rounds_out(db: Session, tenant_id: int, rounds: list[PlacementRound]) -> list[dict]:
    ids = [r.id for r in rounds]
    stats: dict[int, dict] = {i: dict(candidates=0, scheduled=0, passed=0, failed=0, pending=0) for i in ids}
    if ids:
        for rid, sched, outcome, rstat, n in db.execute(
            select(
                PlacementRoundCandidate.round_id,
                PlacementRoundCandidate.schedule_status,
                PlacementRoundCandidate.outcome,
                PlacementRoundCandidate.result_status,
                func.count(PlacementRoundCandidate.id),
            )
            .where(PlacementRoundCandidate.tenant_id == tenant_id, PlacementRoundCandidate.round_id.in_(ids))
            .group_by(
                PlacementRoundCandidate.round_id,
                PlacementRoundCandidate.schedule_status,
                PlacementRoundCandidate.outcome,
                PlacementRoundCandidate.result_status,
            )
        ).all():
            s = stats[rid]
            s["candidates"] += n
            if sched == "scheduled":
                s["scheduled"] += n
            if rstat == "published" and outcome == "passed":
                s["passed"] += n
            elif rstat == "published" and outcome == "failed":
                s["failed"] += n
            else:
                s["pending"] += n
    return [
        dict(
            id=r.id, drive_id=r.drive_id, sequence=r.sequence, name=r.name, round_type=r.round_type,
            description=r.description, status=r.status, results_published_at=r.results_published_at,
            created_at=r.created_at, **stats[r.id],
        )
        for r in rounds
    ]


def list_rounds(db: Session, drive: Drive) -> list[PlacementRound]:
    return list(
        db.scalars(
            select(PlacementRound)
            .where(PlacementRound.tenant_id == drive.tenant_id, PlacementRound.drive_id == drive.id)
            .order_by(PlacementRound.sequence)
        )
    )


def create_round(db: Session, actor: User, drive: Drive, data) -> PlacementRound:
    require_manager(actor)
    _drive_open_for_rounds(db, drive)
    last = db.scalar(
        select(func.max(PlacementRound.sequence)).where(
            PlacementRound.tenant_id == drive.tenant_id, PlacementRound.drive_id == drive.id
        )
    )
    rnd = PlacementRound(
        tenant_id=drive.tenant_id, drive_id=drive.id, sequence=(last or 0) + 1, name=data.name,
        round_type=data.round_type, description=data.description, status="planned", created_by_id=actor.id,
    )
    db.add(rnd)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("Another round was added at the same time. Reload and try again.")
    add_event(db, actor, "round", rnd.id, "created", to_value="planned", details={"drive_id": drive.id, "sequence": rnd.sequence})
    record_audit(db, actor, "recruitment.round_create", f"Round {rnd.id} added to drive {drive.id}", "drive", drive.id)
    db.commit()
    db.refresh(rnd)
    return rnd


def update_round(db: Session, actor: User, rnd: PlacementRound, drive: Drive, data) -> PlacementRound:
    require_manager(actor)
    _drive_open_for_rounds(db, drive)
    _round_editable(rnd)
    changed = [f for f in ("name", "round_type", "description") if getattr(rnd, f) != getattr(data, f)]
    for f in changed:
        setattr(rnd, f, getattr(data, f))
    if changed:
        add_event(db, actor, "round", rnd.id, "updated", details={"fields": changed})
    db.commit()
    db.refresh(rnd)
    return rnd


def reorder_rounds(db: Session, actor: User, drive: Drive, round_ids: list[int]) -> list[PlacementRound]:
    require_manager(actor)
    _drive_open_for_rounds(db, drive)
    rounds = list_rounds(db, drive)
    if sorted(round_ids) != sorted(r.id for r in rounds) or len(set(round_ids)) != len(round_ids):
        raise _http(422, "Send every round of this drive exactly once.")
    published = db.scalar(
        select(func.count(PlacementRoundCandidate.id)).where(
            PlacementRoundCandidate.tenant_id == drive.tenant_id,
            PlacementRoundCandidate.round_id.in_(round_ids),
            PlacementRoundCandidate.result_status == "published",
        )
    )
    if published:
        raise conflict("Results have already been published; the round order can no longer change.")
    by_id = {r.id: r for r in rounds}
    old = [r.id for r in rounds]
    for i, rid in enumerate(round_ids):  # two passes: never collide on (drive, sequence)
        by_id[rid].sequence = 900 + i
    db.flush()
    for i, rid in enumerate(round_ids):
        by_id[rid].sequence = i + 1
    add_event(db, actor, "drive", drive.id, "rounds_reordered", details={"from": old, "to": round_ids})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("The rounds were changed at the same time. Reload and try again.")
    return list_rounds(db, drive)


def set_round_status(db: Session, actor: User, rnd: PlacementRound, drive: Drive, to: str, reason: str | None) -> PlacementRound:
    require_manager(actor)
    if to not in ROUND_TRANSITIONS.get(rnd.status, frozenset()):
        raise conflict(f"Cannot move a {rnd.status} round to {to}.")
    current = rnd.status
    result = db.execute(
        update(PlacementRound)
        .where(PlacementRound.id == rnd.id, PlacementRound.tenant_id == rnd.tenant_id, PlacementRound.status == current)
        .values(status=to, updated_at=_now())
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise conflict(MSG_CHANGED)
    if to == "cancelled":
        for cand in db.scalars(
            select(PlacementRoundCandidate).where(
                PlacementRoundCandidate.tenant_id == rnd.tenant_id,
                PlacementRoundCandidate.round_id == rnd.id,
                PlacementRoundCandidate.schedule_status == "scheduled",
            )
        ):
            cand.schedule_status = "cancelled"
            cand.version += 1
            add_event(db, actor, "round_candidate", cand.id, "cancelled", from_value="scheduled", to_value="cancelled",
                      note=reason or "Round cancelled")
            send(db, tenant_id=rnd.tenant_id, user_id=cand.student_id, key=f"rc:{cand.id}:v{cand.version}",
                 event_type=NotificationType.interview_cancelled.value,
                 title=f"Interview cancelled: {rnd.name} ({drive.company_name})",
                 body=reason or "The round was cancelled.", link=STUDENT_LINK, actor_id=actor.id)
    add_event(db, actor, "round", rnd.id, "status", from_value=current, to_value=to, note=reason)
    record_audit(db, actor, "recruitment.round_status", f"Round {rnd.id}: {current} -> {to}", "drive", drive.id)
    db.commit()
    db.refresh(rnd)
    return rnd


def _previous_round(db: Session, rnd: PlacementRound) -> PlacementRound | None:
    return db.scalar(
        select(PlacementRound)
        .where(
            PlacementRound.tenant_id == rnd.tenant_id,
            PlacementRound.drive_id == rnd.drive_id,
            PlacementRound.sequence < rnd.sequence,
            PlacementRound.status != "cancelled",
        )
        .order_by(PlacementRound.sequence.desc())
        .limit(1)
    )


def add_candidates(db: Session, actor: User, rnd: PlacementRound, drive: Drive, application_ids: list[int]) -> list[dict]:
    """Round 1: shortlisted/selected applications. Later rounds: candidates
    whose PUBLISHED result in the previous (non-cancelled) round is 'passed'."""
    require_manager(actor)
    _drive_open_for_rounds(db, drive)
    _round_editable(rnd)
    ids = list(dict.fromkeys(application_ids))
    apps = {
        a.id: a
        for a in db.scalars(
            select(Application).where(
                Application.tenant_id == drive.tenant_id, Application.drive_id == drive.id, Application.id.in_(ids)
            )
        )
    }
    already = set(
        db.scalars(
            select(PlacementRoundCandidate.application_id).where(
                PlacementRoundCandidate.tenant_id == drive.tenant_id,
                PlacementRoundCandidate.round_id == rnd.id,
                PlacementRoundCandidate.application_id.in_(ids),
            )
        )
    )
    prev = _previous_round(db, rnd)
    qualified: set[int] | None = None
    if prev is not None:
        qualified = set(
            db.scalars(
                select(PlacementRoundCandidate.application_id).where(
                    PlacementRoundCandidate.tenant_id == drive.tenant_id,
                    PlacementRoundCandidate.round_id == prev.id,
                    PlacementRoundCandidate.result_status == "published",
                    PlacementRoundCandidate.outcome == "passed",
                )
            )
        )
    results = []
    added = 0
    for app_id in ids:
        application = apps.get(app_id)
        if application is None:
            results.append(dict(id=app_id, ok=False, detail="Application not found on this drive."))
        elif app_id in already:
            results.append(dict(id=app_id, ok=False, detail="Already in this round."))
        elif application.status not in VISIBLE_TO_RECRUITER:
            results.append(dict(id=app_id, ok=False,
                                detail=f"The application is '{application.status.value}'; shortlist it first."))
        elif qualified is not None and app_id not in qualified:
            results.append(dict(id=app_id, ok=False, detail=f"Did not pass the previous round ({prev.name})."))
        else:
            cand = PlacementRoundCandidate(
                tenant_id=drive.tenant_id, round_id=rnd.id, application_id=app_id, student_id=application.student_id,
                schedule_status="unscheduled", attendance="unknown", outcome="pending", result_status="draft", version=1,
            )
            db.add(cand)
            db.flush()
            add_event(db, actor, "round_candidate", cand.id, "added", details={"round_id": rnd.id, "application_id": app_id})
            added += 1
            results.append(dict(id=app_id, ok=True))
    if added:
        record_audit(db, actor, "recruitment.round_candidates",
                     f"Round {rnd.id}: {added} candidates added", "drive", drive.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Candidates were added at the same time. Reload and try again.")
    return results


def remove_candidate(db: Session, actor: User, cand: PlacementRoundCandidate, rnd: PlacementRound) -> None:
    """Only a candidate with nothing recorded yet (no schedule, attendance or result)."""
    require_manager(actor)
    _round_editable(rnd)
    if cand.schedule_status != "unscheduled" or cand.attendance != "unknown" or cand.outcome != "pending":
        raise conflict("This candidate already has a schedule, attendance or result; cancel the slot instead.")
    add_event(db, actor, "round_candidate", cand.id, "removed", details={"round_id": rnd.id,
                                                                         "application_id": cand.application_id})
    db.delete(cand)
    db.commit()


def _candidates_for_applications(db: Session, tenant_id: int, app_ids: list[int]) -> dict[int, list[tuple]]:
    out: dict[int, list[tuple]] = defaultdict(list)
    if not app_ids:
        return out
    for cand, rnd in db.execute(
        select(PlacementRoundCandidate, PlacementRound)
        .join(PlacementRound, and_(PlacementRound.id == PlacementRoundCandidate.round_id, PlacementRound.tenant_id == tenant_id))
        .where(PlacementRoundCandidate.tenant_id == tenant_id, PlacementRoundCandidate.application_id.in_(app_ids))
        .order_by(PlacementRound.sequence)
    ).all():
        out[cand.application_id].append((cand, rnd))
    return out


def candidates_stmt(tenant_id: int, round_id: int, application_statuses=None):
    stmt = (
        select(PlacementRoundCandidate, Application.status, User.full_name, User.section_id)
        .join(Application, and_(Application.id == PlacementRoundCandidate.application_id, Application.tenant_id == tenant_id))
        .join(User, and_(User.id == PlacementRoundCandidate.student_id, User.tenant_id == tenant_id))
        .where(PlacementRoundCandidate.tenant_id == tenant_id, PlacementRoundCandidate.round_id == round_id)
        .order_by(PlacementRoundCandidate.scheduled_start.is_(None), PlacementRoundCandidate.scheduled_start,
                  User.full_name, PlacementRoundCandidate.id)
    )
    if application_statuses is not None:
        stmt = stmt.where(Application.status.in_(application_statuses))
    return stmt


def candidates_out(db: Session, tenant_id: int, rows) -> list[dict]:
    section_ids = {r[3] for r in rows if r[3]}
    dept_by_section: dict[int, str] = {}
    if section_ids:
        dept_by_section = dict(
            db.execute(
                select(Section.id, Department.name)
                .join(Department, Department.id == Section.department_id)
                .where(Section.id.in_(section_ids), Section.tenant_id == tenant_id, Department.tenant_id == tenant_id)
            ).all()
        )
    out = []
    for cand, app_status, name, section_id in rows:
        out.append(
            dict(
                id=cand.id, round_id=cand.round_id, application_id=cand.application_id, student_id=cand.student_id,
                student_name=name, department_name=dept_by_section.get(section_id), application_status=app_status,
                schedule_status=cand.schedule_status, scheduled_start=_aware(cand.scheduled_start),
                scheduled_end=_aware(cand.scheduled_end), mode=cand.mode, venue=cand.venue,
                meeting_url=cand.meeting_url, instructions=cand.instructions,
                interviewer_names=cand.interviewer_names, attendance=cand.attendance, outcome=cand.outcome,
                score=cand.score, feedback=cand.feedback, student_remark=cand.student_remark,
                result_status=cand.result_status, published_at=_aware(cand.published_at), version=cand.version,
            )
        )
    return out


def _cas(db: Session, cand: PlacementRoundCandidate, expected_version: int | None, values: dict) -> None:
    """Compare-and-set on ``version`` (the caller's version or the one just read)."""
    seen = cand.version if expected_version is None else expected_version
    result = db.execute(
        update(PlacementRoundCandidate)
        .where(
            PlacementRoundCandidate.id == cand.id,
            PlacementRoundCandidate.tenant_id == cand.tenant_id,
            PlacementRoundCandidate.version == seen,
        )
        .values(version=seen + 1, updated_at=_now(), **values)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise conflict(MSG_CHANGED)
    db.refresh(cand)


def _candidate_application(db: Session, cand: PlacementRoundCandidate) -> Application:
    application = db.get(Application, cand.application_id)
    if application is None or application.tenant_id != cand.tenant_id:
        raise not_found("Candidate")
    return application


def schedule(db: Session, actor: User, cand: PlacementRoundCandidate, rnd: PlacementRound, drive: Drive, data) -> PlacementRoundCandidate:
    require_manager(actor)
    _drive_open_for_rounds(db, drive)
    _round_editable(rnd)
    if cand.result_status == "published":
        raise conflict("The result of this interview is already published.")
    application = _candidate_application(db, cand)
    if application.status not in VISIBLE_TO_RECRUITER:
        raise conflict(f"The application is '{application.status.value}'; it can no longer be scheduled.")
    start, end = data.scheduled_start, data.scheduled_end
    if start <= _now():
        raise _http(422, "The interview must start in the future.")
    clash = db.execute(
        select(PlacementRoundCandidate.id, PlacementRound.name, Drive.company_name, PlacementRoundCandidate.scheduled_start)
        .join(PlacementRound, and_(PlacementRound.id == PlacementRoundCandidate.round_id, PlacementRound.tenant_id == cand.tenant_id))
        .join(Drive, Drive.id == PlacementRound.drive_id)
        .where(
            PlacementRoundCandidate.tenant_id == cand.tenant_id,
            PlacementRoundCandidate.student_id == cand.student_id,
            PlacementRoundCandidate.id != cand.id,
            PlacementRoundCandidate.schedule_status == "scheduled",
            PlacementRoundCandidate.scheduled_start < end,
            PlacementRoundCandidate.scheduled_end > start,
        )
        .limit(1)
    ).first()
    if clash is not None:
        when = _aware(clash[3])
        raise conflict(
            f"This student already has an interview at that time ({clash[1]}, {clash[2]}, "
            f"{when.strftime('%Y-%m-%d %H:%M UTC') if when else ''})."
        )
    was = cand.schedule_status
    old = dict(start=_aware(cand.scheduled_start).isoformat() if cand.scheduled_start else None,
               end=_aware(cand.scheduled_end).isoformat() if cand.scheduled_end else None, mode=cand.mode)
    action = "rescheduled" if was == "scheduled" else "scheduled"
    if action == "rescheduled" and not data.reason:
        raise _http(422, "A reason is required to reschedule an interview.")
    _cas(db, cand, data.expected_version, dict(
        schedule_status="scheduled", scheduled_start=start, scheduled_end=end, mode=data.mode,
        venue=data.venue if data.mode == "offline" else None,
        meeting_url=data.meeting_url if data.mode == "online" else None,
        instructions=data.instructions, interviewer_names=data.interviewer_names,
    ))
    add_event(db, actor, "round_candidate", cand.id, action, from_value=was, to_value="scheduled", note=data.reason,
              details={"old": old, "new": dict(start=start.isoformat(), end=end.isoformat(), mode=data.mode)})
    when = start.astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    send(db, tenant_id=cand.tenant_id, user_id=cand.student_id, key=f"rc:{cand.id}:v{cand.version}",
         event_type=(NotificationType.interview_rescheduled if action == "rescheduled" else NotificationType.interview_scheduled).value,
         title=f"Interview {action}: {rnd.name} ({drive.company_name})",
         body=f"{when} - {'online' if data.mode == 'online' else 'on campus'}." + (f" Reason: {data.reason}" if data.reason else ""),
         link=STUDENT_LINK, actor_id=actor.id)
    record_audit(db, actor, f"recruitment.interview_{action}", f"Round candidate {cand.id} {action}", "drive", drive.id)
    db.commit()
    db.refresh(cand)
    return cand


def cancel_schedule(db: Session, actor: User, cand, rnd, drive, data):
    require_manager(actor)
    if cand.schedule_status != "scheduled":
        raise conflict("Only a scheduled interview can be cancelled.")
    if cand.result_status == "published":
        raise conflict("The result of this interview is already published.")
    _cas(db, cand, data.expected_version, dict(schedule_status="cancelled"))
    add_event(db, actor, "round_candidate", cand.id, "cancelled", from_value="scheduled", to_value="cancelled", note=data.reason)
    send(db, tenant_id=cand.tenant_id, user_id=cand.student_id, key=f"rc:{cand.id}:v{cand.version}",
         event_type=NotificationType.interview_cancelled.value,
         title=f"Interview cancelled: {rnd.name} ({drive.company_name})", body=f"Reason: {data.reason}",
         link=STUDENT_LINK, actor_id=actor.id)
    record_audit(db, actor, "recruitment.interview_cancelled", f"Round candidate {cand.id} cancelled", "drive", drive.id)
    db.commit()
    db.refresh(cand)
    return cand


def set_attendance(db: Session, actor: User, cand, rnd, drive, data):
    require_manager(actor)
    _round_editable(rnd)
    if cand.result_status == "published":
        raise conflict("The result is already published; use a correction.")
    if data.attendance != "unknown" and cand.schedule_status != "scheduled":
        raise conflict("Schedule the interview before recording attendance.")
    if data.attendance == "absent" and cand.outcome == "passed":
        raise conflict("A candidate marked as passed cannot be absent; change the result first.")
    was = cand.attendance
    _cas(db, cand, data.expected_version, dict(attendance=data.attendance))
    add_event(db, actor, "round_candidate", cand.id, "attendance", from_value=was, to_value=data.attendance)
    db.commit()
    db.refresh(cand)
    return cand


def record_result(db: Session, actor: User, cand, rnd, drive, data):
    """Draft result (staff, or a recruiter of the drive's company - route-checked)."""
    if actor.role not in MANAGERS and actor.role != UserRole.recruiter:
        raise forbidden()
    _drive_open_for_rounds(db, drive)
    if rnd.status == "cancelled":
        raise conflict("This round was cancelled.")
    if cand.result_status == "published":
        raise conflict("This result is already published; the placement office can correct it.")
    if data.outcome == "passed" and cand.attendance == "absent":
        raise conflict("An absent candidate cannot pass; correct the attendance first.")
    old = dict(outcome=cand.outcome, score=cand.score)
    _cas(db, cand, data.expected_version, dict(
        outcome=data.outcome, score=data.score, feedback=data.feedback, student_remark=data.student_remark,
        result_recorded_by_id=actor.id, result_recorded_at=_now(),
    ))
    add_event(db, actor, "round_candidate", cand.id, "result_recorded", from_value=old["outcome"], to_value=data.outcome,
              details={"score": [old["score"], data.score], "feedback_recorded": data.feedback is not None})
    db.commit()
    db.refresh(cand)
    return cand


def publish_results(db: Session, actor: User, rnd: PlacementRound, drive: Drive) -> dict:
    """Publish every drafted pass/fail of the round (D8/D9): visible to the
    student, final, one notification each. Pending / on-hold stay drafts."""
    require_manager(actor)
    if rnd.status == "cancelled":
        raise conflict("This round was cancelled.")
    cands = list(
        db.scalars(
            select(PlacementRoundCandidate).where(
                PlacementRoundCandidate.tenant_id == rnd.tenant_id,
                PlacementRoundCandidate.round_id == rnd.id,
                PlacementRoundCandidate.result_status == "draft",
            )
        )
    )
    published = 0
    pending = 0
    now = _now()
    for cand in cands:
        if cand.outcome not in ("passed", "failed"):
            pending += 1
            continue
        result = db.execute(
            update(PlacementRoundCandidate)
            .where(
                PlacementRoundCandidate.id == cand.id,
                PlacementRoundCandidate.tenant_id == rnd.tenant_id,
                PlacementRoundCandidate.version == cand.version,
                PlacementRoundCandidate.result_status == "draft",
            )
            .values(result_status="published", published_at=now, version=cand.version + 1, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            db.rollback()
            raise conflict("A result was changed while publishing. Reload and try again.")
        published += 1
        add_event(db, actor, "round_candidate", cand.id, "result_published", to_value=cand.outcome)
        send(db, tenant_id=rnd.tenant_id, user_id=cand.student_id, key=f"rc:{cand.id}:result",
             event_type=NotificationType.round_result.value,
             title=f"Result published: {rnd.name} ({drive.company_name})",
             body="You cleared this round." if cand.outcome == "passed" else "You did not clear this round.",
             link=STUDENT_LINK, actor_id=actor.id)
    if published:
        rnd.results_published_at = now
        add_event(db, actor, "round", rnd.id, "results_published", details={"published": published, "pending": pending})
        record_audit(db, actor, "recruitment.results_published", f"Round {rnd.id}: {published} results published",
                     "drive", drive.id)
    db.commit()
    return dict(round_id=rnd.id, published=published, still_pending=pending)


def correct_result(db: Session, actor: User, cand, rnd, drive, data):
    """D9: correcting a published result - TPO/admin, reason required, old and
    new values kept, the student is told."""
    require_manager(actor)
    if cand.result_status != "published":
        raise conflict("Only a published result can be corrected; edit the draft instead.")
    if data.outcome == "passed" and cand.attendance == "absent":
        raise conflict("An absent candidate cannot pass; correct the attendance first.")
    old = dict(outcome=cand.outcome, score=cand.score, student_remark=cand.student_remark)
    if (old["outcome"], old["score"], old["student_remark"]) == (data.outcome, data.score, data.student_remark):
        raise conflict("Nothing to correct.")
    _cas(db, cand, data.expected_version, dict(
        outcome=data.outcome, score=data.score, student_remark=data.student_remark,
        result_recorded_by_id=actor.id, result_recorded_at=_now(),
    ))
    add_event(db, actor, "round_candidate", cand.id, "result_corrected", from_value=old["outcome"], to_value=data.outcome,
              note=data.reason, details={"old": old, "new": dict(outcome=data.outcome, score=data.score,
                                                                  student_remark=data.student_remark)})
    send(db, tenant_id=cand.tenant_id, user_id=cand.student_id, key=f"rc:{cand.id}:corrected:v{cand.version}",
         event_type=NotificationType.round_result.value,
         title=f"Result corrected: {rnd.name} ({drive.company_name})",
         body=f"Your result is now: {data.outcome.replace('_', ' ')}.", link=STUDENT_LINK, actor_id=actor.id)
    record_audit(db, actor, "recruitment.result_corrected", f"Round candidate {cand.id}: {old['outcome']} -> {data.outcome}",
                 "drive", drive.id)
    db.commit()
    db.refresh(cand)
    return cand


# =============================================================================
# Offers (Module I) + expiry (D6)
# =============================================================================
def offer_terms(offer: Offer) -> dict:
    """Immutable snapshot of an offer's terms for its history (D11)."""
    return dict(
        company_id=offer.recruiter_id, drive_id=offer.drive_id, role_title=offer.role_title,
        package_lpa=offer.package_lpa, location=offer.location,
        joining_date=offer.joining_date.isoformat() if offer.joining_date else None,
        expires_on=offer.expires_on.isoformat() if offer.expires_on else None, note=offer.note,
    )


def _deadline_text(expires_on: date | None, tz_name: str) -> str:
    return f"{expires_on.isoformat()} (end of day, {tz_name} time)" if expires_on else "no deadline"


def _expire_one(db: Session, offer: Offer, actor: User | None, tz_name: str) -> bool:
    result = db.execute(
        update(Offer)
        .where(Offer.id == offer.id, Offer.tenant_id == offer.tenant_id, Offer.status == OfferStatus.extended)
        .values(status=OfferStatus.expired)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        return False
    add_event(db, actor, "offer", offer.id, "expired", tenant_id=offer.tenant_id, from_value="extended", to_value="expired",
              details={"expires_on": offer.expires_on.isoformat() if offer.expires_on else None, "timezone": tz_name})
    send(db, tenant_id=offer.tenant_id, user_id=offer.student_id,
         key=f"offer:{offer.id}:expired:{offer.expires_on.isoformat() if offer.expires_on else ''}",
         event_type=NotificationType.offer_expired.value, title=f"Offer expired: {offer.role_title}",
         body=f"The response deadline ({_deadline_text(offer.expires_on, tz_name)}) has passed.", link=STUDENT_LINK)
    if offer.created_by_id:
        issuer = db.get(User, offer.created_by_id)
        if issuer is not None and issuer.tenant_id == offer.tenant_id and issuer.is_active:
            send(db, tenant_id=offer.tenant_id, user_id=issuer.id,
                 key=f"offer:{offer.id}:expired-staff:{offer.expires_on.isoformat() if offer.expires_on else ''}",
                 event_type=NotificationType.offer_expired.value, title=f"Offer {offer.id} expired without a response",
                 link=STAFF_OFFERS_LINK if issuer.role in MANAGERS else "/dashboard/recruiter-offers")
    return True


def sweep_expiry(db: Session, tenant_id: int) -> dict:
    """Idempotent: expire overdue offers and warn about offers that expire
    within EXPIRY_WARNING_DAYS (one warning per offer and deadline). "Overdue"
    = the institute-local date is after ``expires_on`` (Policy E)."""
    if not enabled_for_tenant(tenant_id):
        return dict(expired=0, warned=0)
    tz_name, zone = institute_timezone(db, tenant_id)
    today = local_date(_now(), zone)
    expired = warned = 0
    try:
        for offer in db.scalars(
            select(Offer)
            .where(Offer.tenant_id == tenant_id, Offer.status == OfferStatus.extended, Offer.expires_on.is_not(None),
                   Offer.expires_on < today)
            .order_by(Offer.id)
            .limit(SWEEP_LIMIT)
        ).all():
            if _expire_one(db, offer, None, tz_name):
                expired += 1
        for offer in db.scalars(
            select(Offer)
            .where(Offer.tenant_id == tenant_id, Offer.status == OfferStatus.extended,
                   Offer.expires_on >= today, Offer.expires_on <= today + timedelta(days=EXPIRY_WARNING_DAYS))
            .order_by(Offer.id)
            .limit(SWEEP_LIMIT)
        ).all():
            days = (offer.expires_on - today).days
            if send(db, tenant_id=tenant_id, user_id=offer.student_id,
                    key=f"offer:{offer.id}:expiring:{offer.expires_on.isoformat()}",
                    event_type=NotificationType.offer_expiring.value,
                    title=f"Offer expires {'today' if days == 0 else ('tomorrow' if days == 1 else f'in {days} days')}: {offer.role_title}",
                    body=f"Respond by {_deadline_text(offer.expires_on, tz_name)}.", link=STUDENT_LINK):
                warned += 1
        db.commit()
    except IntegrityError:
        # A concurrent sweep delivered the same keys first; its result stands.
        # Deadlines are still enforced by date on every response.
        db.rollback()
    return dict(expired=expired, warned=warned)


def _cancel_approvals_for(db: Session, actor: User | None, offer: Offer, why: str) -> None:
    """An upgrade approval belongs to one set of terms: re-issuing the offer
    cancels it (the TPO approves the new terms again)."""
    for approval in db.scalars(
        select(PlacementOfferUpgrade).where(PlacementOfferUpgrade.tenant_id == offer.tenant_id,
                                            PlacementOfferUpgrade.offer_id == offer.id,
                                            PlacementOfferUpgrade.status == "approved")
    ).all():
        approval.status = "cancelled"
        add_event(db, actor, "offer", offer.id, "upgrade_cancelled", tenant_id=offer.tenant_id, note=why)


def _accepted_offers(db: Session, tenant_id: int, student_id: int, exclude_id: int | None = None) -> list[Offer]:
    stmt = select(Offer).where(Offer.tenant_id == tenant_id, Offer.student_id == student_id,
                               Offer.status == OfferStatus.accepted).order_by(Offer.responded_at.desc(), Offer.id.desc())
    if exclude_id is not None:
        stmt = stmt.where(Offer.id != exclude_id)
    return list(db.scalars(stmt))


def offers_out(db: Session, tenant_id: int, offers: list[Offer]) -> list[dict]:
    offers = [o for o in offers if o is not None]
    if not offers:
        return []
    names = _names(db, tenant_id, [o.student_id for o in offers])
    companies = dict(
        db.execute(
            select(Recruiter.id, Recruiter.company_name).where(
                Recruiter.tenant_id == tenant_id, Recruiter.id.in_({o.recruiter_id for o in offers})
            )
        ).all()
    )
    ids = [o.id for o in offers]
    records = dict(
        db.execute(
            select(PlacementRecord.offer_id, PlacementRecord.id).where(
                PlacementRecord.tenant_id == tenant_id, PlacementRecord.offer_id.in_(ids)
            )
        ).all()
    )
    approved = set(
        db.scalars(
            select(PlacementOfferUpgrade.offer_id).where(
                PlacementOfferUpgrade.tenant_id == tenant_id, PlacementOfferUpgrade.offer_id.in_(ids),
                PlacementOfferUpgrade.status == "approved",
            )
        )
    )
    accepted_by_student: dict[int, set[int]] = defaultdict(set)
    for oid, sid in db.execute(
        select(Offer.id, Offer.student_id).where(
            Offer.tenant_id == tenant_id, Offer.status == OfferStatus.accepted,
            Offer.student_id.in_({o.student_id for o in offers}),
        )
    ).all():
        accepted_by_student[sid].add(oid)
    # A recruiter's request to revoke an accepted offer is pending while it is the
    # newest event of that offer (any later status change supersedes it).
    latest: dict[int, str] = {}
    for oid, action in db.execute(
        select(PlacementActivityEvent.entity_id, PlacementActivityEvent.action)
        .where(PlacementActivityEvent.tenant_id == tenant_id, PlacementActivityEvent.entity_type == "offer",
               PlacementActivityEvent.entity_id.in_(ids))
        .order_by(PlacementActivityEvent.created_at, PlacementActivityEvent.id)
    ).all():
        latest[oid] = action
    tz_name, zone = institute_timezone(db, tenant_id)
    now = _now()
    today = local_date(now, zone)
    out = []
    for o in offers:
        open_ = o.status == OfferStatus.extended and not offer_expired(o, zone, now)
        out.append(
            dict(
                id=o.id, application_id=o.application_id, drive_id=o.drive_id, company_id=o.recruiter_id,
                company_name=companies.get(o.recruiter_id, ""), student_id=o.student_id,
                student_name=names.get(o.student_id, "(unknown)"), role_title=o.role_title, package_lpa=o.package_lpa,
                location=o.location, joining_date=o.joining_date, expires_on=o.expires_on,
                status=OfferStatus.expired if (o.status == OfferStatus.extended and not open_) else o.status,
                days_left=(o.expires_on - today).days if (open_ and o.expires_on) else None,
                can_respond=open_, note=o.note, student_response_note=o.student_response_note,
                issued_at=o.created_at, responded_at=o.responded_at, placement_record_id=records.get(o.id),
                timezone=tz_name, deadline_at=deadline_utc(o.expires_on, zone) if o.expires_on else None,
                has_other_accepted_offer=bool(accepted_by_student[o.student_id] - {o.id}),
                upgrade_approved=o.id in approved,
                revocation_requested=o.status == OfferStatus.accepted and latest.get(o.id) == "revocation_requested",
            )
        )
    return out


def offers_stmt(tenant_id: int, status_filter: str | None, drive_id: int | None, company_id: int | None):
    stmt = select(Offer).where(Offer.tenant_id == tenant_id).order_by(Offer.created_at.desc(), Offer.id.desc())
    if status_filter:
        stmt = stmt.where(Offer.status == OfferStatus(status_filter))
    if drive_id is not None:
        stmt = stmt.where(Offer.drive_id == drive_id)
    if company_id is not None:
        stmt = stmt.where(Offer.recruiter_id == company_id)
    return stmt


def validate_company_for_offer(db: Session, company: Recruiter) -> None:
    verification, active = company_state(get_profile(db, company), company)
    if verification != "verified":
        raise conflict("Offers can only be issued for a verified company.")
    if not active:
        raise conflict("This company is inactive.")


def validate_expiry_date(db: Session, tenant_id: int, expires_on: date | None) -> None:
    """Deadlines are checked against the institute-local date (Policy E)."""
    if expires_on is None:
        raise _http(422, "An offer needs a response deadline (expires_on).")
    tz_name, zone = institute_timezone(db, tenant_id)
    today = local_date(_now(), zone)
    if expires_on < today:
        raise _http(422, f"The response deadline cannot be in the past (today is {today.isoformat()} in {tz_name}).")
    if expires_on > today + timedelta(days=366):
        raise _http(422, "The response deadline must be within a year.")


def issue_offer(db: Session, actor: User, data) -> Offer:
    """D11: the TPO/admin issues an offer on a shortlisted/selected application.
    Re-issuing over an earlier (withdrawn/declined/expired/revoked) offer needs a
    reason; the earlier terms stay in the offer history."""
    require_manager(actor)
    application, drive = require_application(db, actor.tenant_id, data.application_id)
    if drive.recruiter_id is None:
        raise conflict("Link the drive to a company before issuing offers.")
    company = require_company(db, actor.tenant_id, drive.recruiter_id)
    validate_company_for_offer(db, company)
    validate_expiry_date(db, actor.tenant_id, data.expires_on)
    if data.joining_date is not None and data.joining_date < local_today(db, actor.tenant_id):
        raise _http(422, "The joining date cannot be in the past.")
    if pm.effective_lifecycle(drive, pm.get_settings(db, drive)) == "cancelled":
        raise conflict("This drive was cancelled.")
    pm.lock_student_for_placement(db, actor.tenant_id, application.student_id)
    db.refresh(application)
    if application.status not in VISIBLE_TO_RECRUITER:
        raise conflict(f"The application is '{application.status.value}'; only shortlisted or selected candidates can get an offer.")
    existing = db.scalar(select(Offer).where(Offer.tenant_id == actor.tenant_id, Offer.application_id == application.id))
    if existing is not None and existing.status in (OfferStatus.extended, OfferStatus.accepted):
        raise conflict(f"An offer is already {existing.status.value} for this application.")
    reason = getattr(data, "reason", None)
    if existing is not None and not reason:
        raise _http(422, f"This application already had an offer ({existing.status.value}). "
                         "Give a reason to re-issue it; the earlier terms stay in the offer history.")
    terms = dict(
        recruiter_id=company.id, drive_id=drive.id, student_id=application.student_id,
        role_title=data.role_title or drive.role_title,
        package_lpa=data.package_lpa if data.package_lpa is not None else drive.package_lpa,
        location=data.location if data.location is not None else drive.location,
        joining_date=data.joining_date, expires_on=data.expires_on, note=data.note,
        status=OfferStatus.extended, created_by_id=actor.id, student_response_note=None, responded_at=None,
    )
    previous_terms = offer_terms(existing) if existing is not None else None
    if existing is not None:
        offer = existing
        previous = existing.status.value
        for k, v in terms.items():
            setattr(offer, k, v)
    else:
        previous = None
        offer = Offer(tenant_id=actor.tenant_id, application_id=application.id, **terms)
        db.add(offer)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("An offer was issued at the same time. Reload and try again.")
    details = {"terms": offer_terms(offer)}
    if previous_terms is not None:
        details["previous_terms"] = previous_terms
        _cancel_approvals_for(db, actor, offer, "The offer was re-issued with new terms.")
    add_event(db, actor, "offer", offer.id, "reissued" if existing is not None else "issued", from_value=previous,
              to_value="extended", note=reason, details=details)
    tz_name, _zone = institute_timezone(db, actor.tenant_id)
    send(db, tenant_id=actor.tenant_id, user_id=offer.student_id,
         key=f"offer:{offer.id}:issued:{_now().isoformat()}", event_type=NotificationType.offer_extended.value,
         title=f"Offer received: {offer.role_title} at {company.company_name}",
         body=f"Respond by {_deadline_text(data.expires_on, tz_name)}.", link=STUDENT_LINK, actor_id=actor.id)
    record_audit(db, actor, "recruitment.offer_issue", f"Offer {offer.id} issued on application {application.id}",
                 "application", application.id)
    db.commit()
    db.refresh(offer)
    return offer


def withdraw_offer(db: Session, actor: User, offer_id: int, reason: str) -> Offer:
    """Withdraw an OPEN offer (accepted offers are revoked instead, Policy A)."""
    require_manager(actor)
    offer = db.get(Offer, offer_id)
    if offer is None or offer.tenant_id != actor.tenant_id:
        raise not_found("Offer")
    pm.lock_student_for_placement(db, offer.tenant_id, offer.student_id)
    result = db.execute(
        update(Offer)
        .where(Offer.id == offer.id, Offer.tenant_id == actor.tenant_id, Offer.status == OfferStatus.extended)
        .values(status=OfferStatus.withdrawn)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        db.refresh(offer)
        hint = " Use Revoke for an accepted offer." if offer.status == OfferStatus.accepted else ""
        raise conflict(f"Only an open (extended) offer can be withdrawn; this one is {offer.status.value}.{hint}")
    add_event(db, actor, "offer", offer.id, "withdrawn", from_value="extended", to_value="withdrawn", note=reason)
    send(db, tenant_id=offer.tenant_id, user_id=offer.student_id, key=f"offer:{offer.id}:withdrawn:{_now().isoformat()}",
         event_type=NotificationType.offer_response.value, title=f"Offer withdrawn: {offer.role_title}",
         body=f"Reason: {reason}", link=STUDENT_LINK, actor_id=actor.id)
    record_audit(db, actor, "recruitment.offer_withdraw", f"Offer {offer.id} withdrawn", "application", offer.application_id)
    db.commit()
    db.refresh(offer)
    return offer


def _cancel_records(db: Session, actor: User | None, offer: Offer, reason: str, action: str) -> list[int]:
    """Mark the offer's confirmed placement record(s) ``cancelled`` (never deleted)."""
    cancelled = []
    for record in db.scalars(
        select(PlacementRecord).where(PlacementRecord.tenant_id == offer.tenant_id, PlacementRecord.offer_id == offer.id,
                                      PlacementRecord.status == "confirmed")
    ).all():
        res = db.execute(
            update(PlacementRecord)
            .where(PlacementRecord.id == record.id, PlacementRecord.tenant_id == offer.tenant_id,
                   PlacementRecord.status == "confirmed", PlacementRecord.version == record.version)
            .values(status="cancelled", version=PlacementRecord.version + 1,
                    updated_by_id=actor.id if actor else None, updated_at=_now())
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            db.rollback()
            raise conflict(MSG_CHANGED)
        add_event(db, actor, "placement_record", record.id, "cancelled", tenant_id=offer.tenant_id,
                  from_value="confirmed", to_value="cancelled", note=reason, details={"offer_id": offer.id, "cause": action})
        cancelled.append(record.id)
    return cancelled


def _revoke_accepted(db: Session, actor: User | None, offer: Offer, reason: str, action: str,
                     details: dict | None = None) -> list[int]:
    """accepted -> revoked (compare-and-set) + records cancelled + history.
    Caller holds the per-student lock and commits (or rolls back) once."""
    res = db.execute(
        update(Offer)
        .where(Offer.id == offer.id, Offer.tenant_id == offer.tenant_id, Offer.status == OfferStatus.accepted)
        .values(status=OfferStatus.revoked)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        db.rollback()
        db.refresh(offer)
        raise conflict(f"Only an accepted offer can be revoked; this one is {offer.status.value}.")
    records = _cancel_records(db, actor, offer, reason, action)
    add_event(db, actor, "offer", offer.id, action, tenant_id=offer.tenant_id, from_value="accepted",
              to_value="revoked", note=reason,
              details={"application_id": offer.application_id, "student_id": offer.student_id,
                       "cancelled_records": records, **(details or {})})
    # An upgrade approved against this offer has nothing left to replace.
    for approval in db.scalars(
        select(PlacementOfferUpgrade).where(PlacementOfferUpgrade.tenant_id == offer.tenant_id,
                                            PlacementOfferUpgrade.replaces_offer_id == offer.id,
                                            PlacementOfferUpgrade.status == "approved")
    ).all():
        approval.status = "cancelled"
        add_event(db, actor, "offer", approval.offer_id, "upgrade_cancelled", tenant_id=offer.tenant_id,
                  note=f"Offer {offer.id} it would replace is no longer accepted.")
    return records


REVOKE_KINDS = {"revoked": "Revoked by the placement office", "student_reneged": "Recorded as reneged by the student"}


def revoke_offer(db: Session, actor: User, offer_id: int, reason: str, kind: str) -> Offer:
    """Policy A/B: TPO/admin revokes an ACCEPTED offer (company revocation or the
    student reneging). One transaction under the per-student lock: offer ->
    revoked, its placement record -> cancelled, history, audit, notification.
    The application is NOT changed (Policy D); correcting it is a separate action."""
    require_manager(actor)
    if kind not in REVOKE_KINDS:
        raise _http(422, "Unknown revocation kind")
    offer = db.get(Offer, offer_id)
    if offer is None or offer.tenant_id != actor.tenant_id:
        raise not_found("Offer")
    pm.lock_student_for_placement(db, offer.tenant_id, offer.student_id)
    db.refresh(offer)
    records = _revoke_accepted(db, actor, offer, reason, kind)
    still_placed = offer.student_id in pm.placed_student_ids(db, offer.tenant_id, [offer.student_id])
    record_audit(db, actor, "recruitment.offer_revoke",
                 f"Offer {offer.id} accepted -> revoked ({kind}); records cancelled: {len(records)}",
                 "application", offer.application_id)
    send(db, tenant_id=offer.tenant_id, user_id=offer.student_id, key=f"offer:{offer.id}:revoked",
         event_type=NotificationType.offer_revoked.value, title=f"Offer revoked: {offer.role_title}",
         body=f"{REVOKE_KINDS[kind]}. Reason: {reason}", link=STUDENT_LINK, actor_id=actor.id)
    if offer.created_by_id and offer.created_by_id != actor.id:
        issuer = db.get(User, offer.created_by_id)
        if issuer is not None and issuer.tenant_id == offer.tenant_id and issuer.is_active:
            send(db, tenant_id=offer.tenant_id, user_id=issuer.id, key=f"offer:{offer.id}:revoked-issuer",
                 event_type=NotificationType.offer_revoked.value, title=f"Offer {offer.id} revoked",
                 link=STAFF_OFFERS_LINK if issuer.role in MANAGERS else "/dashboard/recruiter-offers", actor_id=actor.id)
    add_event(db, actor, "offer", offer.id, "placement_recalculated", details={"student_still_placed": still_placed})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(MSG_CHANGED)
    db.refresh(offer)
    return offer


def approve_upgrade(db: Session, actor: User, offer_id: int, reason: str) -> Offer:
    """Policy C: allow the student to accept ``offer_id`` although they already
    hold an accepted offer. Nothing changes until the student accepts."""
    require_manager(actor)
    offer = db.get(Offer, offer_id)
    if offer is None or offer.tenant_id != actor.tenant_id:
        raise not_found("Offer")
    pm.lock_student_for_placement(db, offer.tenant_id, offer.student_id)
    db.refresh(offer)
    _name, zone = institute_timezone(db, offer.tenant_id)
    if offer.status != OfferStatus.extended or offer_expired(offer, zone):
        raise conflict("Only an open offer can be approved as an upgrade.")
    current = _accepted_offers(db, offer.tenant_id, offer.student_id, exclude_id=offer.id)
    if not current:
        raise conflict("The student holds no accepted offer, so no upgrade approval is needed.")
    approval = db.scalar(select(PlacementOfferUpgrade).where(PlacementOfferUpgrade.tenant_id == offer.tenant_id,
                                                             PlacementOfferUpgrade.offer_id == offer.id))
    if approval is not None and approval.status == "approved":
        raise conflict("An upgrade is already approved for this offer.")
    if approval is None:
        approval = PlacementOfferUpgrade(tenant_id=offer.tenant_id, student_id=offer.student_id, offer_id=offer.id,
                                         replaces_offer_id=current[0].id, reason=reason, approved_by_id=actor.id)
        db.add(approval)
    else:
        approval.replaces_offer_id, approval.reason, approval.approved_by_id = current[0].id, reason, actor.id
        approval.status, approval.completed_at = "approved", None
    add_event(db, actor, "offer", offer.id, "upgrade_approved", note=reason,
              details={"replaces_offer_id": current[0].id})
    record_audit(db, actor, "recruitment.offer_upgrade_approve",
                 f"Offer {offer.id} approved as an upgrade of offer {current[0].id}", "application", offer.application_id)
    send(db, tenant_id=offer.tenant_id, user_id=offer.student_id, key=f"offer:{offer.id}:upgrade:{_now().isoformat()}",
         event_type=NotificationType.offer_upgrade_approved.value,
         title=f"You may accept: {offer.role_title}",
         body="The placement office approved this offer as an upgrade. If you accept it, your earlier accepted "
              "offer is released.", link=STUDENT_LINK, actor_id=actor.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(MSG_CHANGED)
    db.refresh(offer)
    return offer


MSG_ONE_OFFER = ("You have already accepted an offer. To accept another one, the placement office must first "
                 "approve it as an upgrade.")


def respond_to_offer(db: Session, student: User, offer_id: int, accept: bool, note: str | None,
                     expected_status: OfferStatus | None = None) -> Offer:
    """Student response (one transaction under the per-student lock):
    * expiry by the institute-local date (Policy E);
    * one final decision (compare-and-set, expected status);
    * the application must still be shortlisted/selected to accept (Policy D);
    * one active accepted offer (Policy C): a second acceptance needs an
      approved upgrade; then the earlier offer is revoked (superseded) and its
      record cancelled in the same transaction - if anything fails, nothing
      changes and the earlier offer stays accepted;
    * the placement record of the accepted offer."""
    offer = db.get(Offer, offer_id)
    if offer is None or offer.tenant_id != student.tenant_id or offer.student_id != student.id:
        raise not_found("Offer")
    pm.lock_student_for_placement(db, offer.tenant_id, offer.student_id)
    db.refresh(offer)
    tz_name, zone = institute_timezone(db, offer.tenant_id)
    if offer.status == OfferStatus.extended and offer_expired(offer, zone):
        _expire_one(db, offer, None, tz_name)
        db.commit()
        raise conflict(f"This offer expired: the deadline was {_deadline_text(offer.expires_on, tz_name)}. "
                       "It can no longer be accepted or declined.")
    if expected_status is not None and expected_status != offer.status:
        raise conflict(MSG_CHANGED)
    if offer.status != OfferStatus.extended:
        raise conflict(f"This offer is {offer.status.value} and can no longer be changed.")
    superseded: list[Offer] = []
    approval = None
    if accept:
        application = db.get(Application, offer.application_id)
        if application is None or application.status not in VISIBLE_TO_RECRUITER:
            current = application.status.value if application is not None else "missing"
            raise conflict(f"Your application for this drive is '{current}', so this offer can no longer be accepted. "
                           "Contact your placement office.")
        superseded = _accepted_offers(db, offer.tenant_id, offer.student_id, exclude_id=offer.id)
        if superseded:
            approval = db.scalar(select(PlacementOfferUpgrade).where(
                PlacementOfferUpgrade.tenant_id == offer.tenant_id, PlacementOfferUpgrade.offer_id == offer.id,
                PlacementOfferUpgrade.status == "approved"))
            if approval is None:
                raise conflict(MSG_ONE_OFFER)
            if approval.replaces_offer_id not in {o.id for o in superseded}:
                raise conflict("Your accepted offer changed after the upgrade was approved. "
                               "Ask the placement office to approve the upgrade again.")
    to = OfferStatus.accepted if accept else OfferStatus.declined
    now = _now()
    result = db.execute(
        update(Offer)
        .where(Offer.id == offer.id, Offer.tenant_id == offer.tenant_id, Offer.status == OfferStatus.extended)
        .values(status=to, student_response_note=note, responded_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise conflict(MSG_CHANGED)
    db.refresh(offer)
    add_event(db, student, "offer", offer.id, to.value, from_value="extended", to_value=to.value)
    record_audit(db, student, "recruitment.offer_response", f"Offer {offer.id}: extended -> {to.value}",
                 "application", offer.application_id)
    for old in superseded:
        why = f"Superseded by offer {offer.id} (upgrade approved: {approval.reason})"
        _revoke_accepted(db, student, old, why, "superseded", details={"replaced_by_offer_id": offer.id,
                                                                       "approved_by_id": approval.approved_by_id})
        record_audit(db, student, "recruitment.offer_supersede", f"Offer {old.id} superseded by offer {offer.id}",
                     "application", old.application_id)
    if approval is not None:
        approval.status, approval.completed_at = "completed", now
    if offer.created_by_id:
        issuer = db.get(User, offer.created_by_id)
        if issuer is not None and issuer.tenant_id == offer.tenant_id and issuer.is_active:
            send(db, tenant_id=offer.tenant_id, user_id=issuer.id, key=f"offer:{offer.id}:response:{now.isoformat()}",
                 event_type=NotificationType.offer_response.value,
                 title=f"Offer {to.value}: {offer.role_title}",
                 link=STAFF_OFFERS_LINK if issuer.role in MANAGERS else "/dashboard/recruiter-offers", actor_id=student.id)
    if accept:
        record = create_record(db, student, offer)
        send(db, tenant_id=offer.tenant_id, user_id=offer.student_id, key=f"record:{record.id}:confirmed",
             event_type=NotificationType.placement_confirmed.value, title=f"Placement recorded: {offer.role_title}",
             body="Your accepted offer is now your placement record.", link=STUDENT_LINK)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(MSG_CHANGED)
    db.refresh(offer)
    return offer


def request_revocation(db: Session, user: User, offer_id: int, reason: str) -> Offer:
    """Policy A: a recruiter may ASK the placement office to revoke an accepted
    offer of its company; only TPO/admin can execute it."""
    company = recruiter_company(db, user)
    offer = db.get(Offer, offer_id)
    if offer is None or offer.tenant_id != user.tenant_id or offer.recruiter_id != company.id:
        raise not_found("Offer")
    if offer.status != OfferStatus.accepted:
        raise conflict(f"Only an accepted offer needs a revocation request; this one is {offer.status.value}. "
                       "Withdraw an open offer from your offers page.")
    event = add_event(db, user, "offer", offer.id, "revocation_requested", note=reason)
    db.flush()
    managers = db.scalars(
        select(User).where(User.tenant_id == user.tenant_id, User.role == UserRole.tpo, User.is_active.is_(True))
        .order_by(User.id).limit(20)
    ).all()
    for staff in managers:
        send(db, tenant_id=user.tenant_id, user_id=staff.id, key=f"offer:{offer.id}:revreq:{event.id}:{staff.id}",
             event_type=NotificationType.offer_revocation_requested.value,
             title=f"{company.company_name} asks to revoke offer {offer.id}", body=f"Reason: {reason}",
             link=STAFF_OFFERS_LINK, actor_id=user.id)
    record_audit(db, user, "recruitment.offer_revocation_request", f"Revocation of offer {offer.id} requested",
                 "application", offer.application_id)
    db.commit()
    db.refresh(offer)
    return offer


def on_recruiter_offer(db: Session, recruiter_user: User, company: Recruiter, expires_on: date | None) -> None:
    """Hook (recruiter portal extend, CA-07 on): same company and deadline rules."""
    if not enabled_for_tenant(company.tenant_id):
        return
    validate_company_for_offer(db, company)
    validate_expiry_date(db, company.tenant_id, expires_on)


def record_offer_event(db: Session, actor: User, offer: Offer, action: str, from_value: str | None, note: str | None = None,
                       previous_terms: dict | None = None) -> None:
    """Hook (recruiter portal extend / withdraw, CA-07 on). Issue events keep the
    terms; a re-issue also keeps the previous terms (D11)."""
    if not enabled_for_tenant(offer.tenant_id):
        return
    db.flush()
    details = None
    if action == "issued":
        details = {"terms": offer_terms(offer)}
        if previous_terms is not None:
            details["previous_terms"] = previous_terms
            action = "reissued"
            note = note or "Re-issued from the recruiter portal"
            _cancel_approvals_for(db, actor, offer, "The offer was re-issued with new terms.")
    add_event(db, actor, "offer", offer.id, action, from_value=from_value, to_value=offer.status.value, note=note,
              details=details)


def rejection_blocker(db: Session, application: Application) -> str | None:
    """Policy D (CA-07 on): a selected application with an accepted offer or an
    active placement record cannot be rejected directly; revoke first. The
    caller holds the per-student lock."""
    if not enabled_for_tenant(application.tenant_id):
        return None
    accepted = db.scalar(select(Offer.id).where(Offer.tenant_id == application.tenant_id,
                                                Offer.application_id == application.id,
                                                Offer.status == OfferStatus.accepted))
    confirmed = db.scalar(select(PlacementRecord.id).where(PlacementRecord.tenant_id == application.tenant_id,
                                                           PlacementRecord.application_id == application.id,
                                                           PlacementRecord.status == "confirmed"))
    if accepted is None and confirmed is None:
        return None
    return ("This application has an accepted offer and an active placement record. Revoke the offer first "
            "(Placements & Recruitment > Offers); the application can then be corrected separately.")


# =============================================================================
# Final placement records (Module K, D7)
# =============================================================================
def create_record(db: Session, actor: User | None, offer: Offer) -> PlacementRecord:
    existing = db.scalar(
        select(PlacementRecord).where(PlacementRecord.tenant_id == offer.tenant_id, PlacementRecord.offer_id == offer.id)
    )
    if existing is not None:
        return existing
    student = db.get(User, offer.student_id)
    dept_id, dept_name, _sec = pm.departments_for(db, offer.tenant_id, [student])[student.id]
    profile = pm.get_profile(db, offer.tenant_id, student.id)
    company = db.get(Recruiter, offer.recruiter_id)
    _tz, zone = institute_timezone(db, offer.tenant_id)
    record = PlacementRecord(
        tenant_id=offer.tenant_id, offer_id=offer.id, application_id=offer.application_id, drive_id=offer.drive_id,
        company_id=offer.recruiter_id, student_id=offer.student_id,
        company_name=company.company_name if company else "", role_title=offer.role_title,
        package_lpa=offer.package_lpa, location=offer.location, joining_date=offer.joining_date,
        # Policy E: the institute-local date of the acceptance.
        placed_on=local_date(offer.responded_at or _now(), zone),
        department_id=dept_id, department_name=dept_name,
        graduation_year=profile.graduation_year if profile else None,
        status="confirmed", version=1, created_by_id=actor.id if actor else None,
    )
    db.add(record)
    db.flush()
    add_event(db, actor, "placement_record", record.id, "created", tenant_id=offer.tenant_id, to_value="confirmed",
              details={"offer_id": offer.id})
    return record


def require_record(db: Session, tenant_id: int, record_id: int, scope: "ReadScope | None") -> PlacementRecord:
    record = db.get(PlacementRecord, record_id)
    if record is None or record.tenant_id != tenant_id:
        raise not_found("Placement record")
    if scope is not None and scope.department_ids is not None and record.department_id not in scope.department_ids:
        raise not_found("Placement record")
    return record


def records_stmt(tenant_id: int, scope: list[int] | None, department_id: int | None, graduation_year: int | None,
                 company_id: int | None, q: str | None, status_filter: str | None = None):
    stmt = (
        select(PlacementRecord, User.full_name)
        .join(User, and_(User.id == PlacementRecord.student_id, User.tenant_id == tenant_id))
        .where(PlacementRecord.tenant_id == tenant_id)
        .order_by(PlacementRecord.placed_on.desc(), PlacementRecord.id.desc())
    )
    if scope is not None:
        stmt = stmt.where(PlacementRecord.department_id.in_(scope))
    if department_id is not None:
        stmt = stmt.where(PlacementRecord.department_id == department_id)
    if graduation_year is not None:
        stmt = stmt.where(PlacementRecord.graduation_year == graduation_year)
    if company_id is not None:
        stmt = stmt.where(PlacementRecord.company_id == company_id)
    if status_filter:
        stmt = stmt.where(PlacementRecord.status == status_filter)
    if q:
        needle = f"%{pm.escape_like(q.strip().lower())}%"
        stmt = stmt.where(
            or_(func.lower(User.full_name).like(needle, escape="\\"),
                func.lower(PlacementRecord.company_name).like(needle, escape="\\"))
        )
    return stmt


def record_out(record: PlacementRecord, student_name: str, show_package: bool = True) -> dict:
    """Read-only viewers (HOD / principal) never get an individual package or the
    free-text notes (which may quote one)."""
    out = dict(
        id=record.id, offer_id=record.offer_id, application_id=record.application_id, drive_id=record.drive_id,
        company_id=record.company_id, company_name=record.company_name, student_id=record.student_id,
        student_name=student_name, role_title=record.role_title, location=record.location,
        joining_date=record.joining_date, placed_on=record.placed_on,
        department_id=record.department_id, department_name=record.department_name,
        graduation_year=record.graduation_year, status=record.status, updated_at=record.updated_at,
    )
    if show_package:
        out.update(package_lpa=record.package_lpa, notes=record.notes, version=record.version)
    return out


_SALARY_KEYS = ("package_lpa", "notes")


def redact_history(events: list[dict]) -> list[dict]:
    """Remove package/notes values from correction details for read-only viewers."""
    out = []
    for ev in events:
        details = ev.get("details")
        if isinstance(details, dict):
            details = dict(details)
            for part in ("old", "new"):
                if isinstance(details.get(part), dict):
                    details[part] = {k: ("(hidden)" if k in _SALARY_KEYS else v) for k, v in details[part].items()}
            ev = {**ev, "details": details}
        out.append(ev)
    return out


RECORD_EDIT_FIELDS = ("role_title", "package_lpa", "location", "joining_date", "notes")


def correct_record(db: Session, actor: User, record: PlacementRecord, data) -> PlacementRecord:
    """Audited correction (D9) with optimistic concurrency: the caller sends the
    version it saw; a concurrent correction makes this one fail with 409."""
    require_manager(actor)
    if record.status != "confirmed":
        raise conflict("A cancelled placement record cannot be corrected.")
    if data.expected_version != record.version:
        raise conflict(MSG_CHANGED)
    old = {f: getattr(record, f) for f in RECORD_EDIT_FIELDS}
    new = {f: getattr(data, f) for f in RECORD_EDIT_FIELDS}
    changed = [f for f in RECORD_EDIT_FIELDS if old[f] != new[f]]
    if not changed:
        raise conflict("Nothing to correct.")
    res = db.execute(
        update(PlacementRecord)
        .where(PlacementRecord.id == record.id, PlacementRecord.tenant_id == record.tenant_id,
               PlacementRecord.version == data.expected_version, PlacementRecord.status == "confirmed")
        .values(**{f: new[f] for f in changed}, version=PlacementRecord.version + 1, updated_by_id=actor.id,
                updated_at=_now())
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        db.rollback()
        raise conflict(MSG_CHANGED)

    def _s(v):
        return v.isoformat() if isinstance(v, date) else v

    add_event(db, actor, "placement_record", record.id, "corrected", note=data.reason,
              details={"fields": changed, "old": {f: _s(old[f]) for f in changed}, "new": {f: _s(new[f]) for f in changed},
                       "version": data.expected_version + 1})
    record_audit(db, actor, "recruitment.record_correct",
                 f"Placement record {record.id} corrected: {', '.join(changed)}", "placement_record", record.id)
    db.commit()
    db.refresh(record)
    return record


def sync_records(db: Session, actor: User) -> int:
    """Create the missing records for offers accepted before CA-07 (idempotent)."""
    require_manager(actor)
    missing = list(
        db.scalars(
            select(Offer)
            .outerjoin(PlacementRecord, and_(PlacementRecord.offer_id == Offer.id, PlacementRecord.tenant_id == actor.tenant_id))
            .where(Offer.tenant_id == actor.tenant_id, Offer.status == OfferStatus.accepted, PlacementRecord.id.is_(None))
            .order_by(Offer.id)
            .limit(SWEEP_LIMIT)
        )
    )
    for offer in missing:
        create_record(db, actor, offer)
    if missing:
        record_audit(db, actor, "recruitment.record_sync", f"{len(missing)} placement records created from accepted offers",
                     "placement_record", None)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Records were created at the same time. Reload and try again.")
    return len(missing)


# =============================================================================
# Student journey (students: own data only, never feedback or scores)
# =============================================================================
def student_round_out(cand: PlacementRoundCandidate, rnd: PlacementRound) -> dict:
    published = cand.result_status == "published"
    visible_schedule = cand.schedule_status != "unscheduled"
    return dict(
        candidate_id=cand.id, round_id=rnd.id, round_name=rnd.name, round_type=rnd.round_type, sequence=rnd.sequence,
        round_status=rnd.status, schedule_status=cand.schedule_status,
        scheduled_start=_aware(cand.scheduled_start) if visible_schedule else None,
        scheduled_end=_aware(cand.scheduled_end) if visible_schedule else None,
        mode=cand.mode if cand.schedule_status == "scheduled" else None,
        venue=cand.venue if cand.schedule_status == "scheduled" else None,
        meeting_url=cand.meeting_url if cand.schedule_status == "scheduled" else None,
        instructions=cand.instructions if cand.schedule_status == "scheduled" else None,
        attendance=cand.attendance,
        result=cand.outcome if published else None,
        remark=cand.student_remark if published else None,
    )


def journey(db: Session, student: User) -> dict:
    tenant_id = student.tenant_id
    sweep_expiry(db, tenant_id)
    rows = db.execute(
        select(Application, Drive)
        .join(Drive, and_(Drive.id == Application.drive_id, Drive.tenant_id == tenant_id))
        .where(Application.tenant_id == tenant_id, Application.student_id == student.id)
        .order_by(Application.created_at.desc())
    ).all()
    app_ids = [a.id for a, _d in rows]
    cands = _candidates_for_applications(db, tenant_id, app_ids)
    offers = list(
        db.scalars(
            select(Offer).where(Offer.tenant_id == tenant_id, Offer.student_id == student.id).order_by(Offer.created_at.desc())
        )
    )
    offer_cards = {o["id"]: o for o in offers_out(db, tenant_id, offers)}
    offer_by_app = {o.application_id: offer_cards[o.id] for o in offers}
    apps_out = []
    upcoming = []
    now = _now()
    for application, drive in rows:
        rounds = [student_round_out(c, r) for c, r in cands.get(application.id, []) if r.status != "cancelled" or c.schedule_status != "unscheduled"]
        for c, r in cands.get(application.id, []):
            if c.schedule_status == "scheduled" and c.scheduled_end and _aware(c.scheduled_end) >= now:
                upcoming.append(student_round_out(c, r))
        offer = offer_by_app.get(application.id)
        apps_out.append(
            dict(
                application_id=application.id, drive_id=drive.id, company_name=drive.company_name,
                role_title=drive.role_title, status=application.status,
                stage=derive_stage(application.status, [c for c, _r in cands.get(application.id, [])],
                                   offer["status"].value if offer else None),
                applied_at=application.created_at, rounds=rounds, offer=offer,
            )
        )
    upcoming.sort(key=lambda r: r["scheduled_start"])
    records = [
        record_out(r, student.full_name)
        for r in db.scalars(
            select(PlacementRecord)
            .where(PlacementRecord.tenant_id == tenant_id, PlacementRecord.student_id == student.id)
            .order_by(PlacementRecord.placed_on.desc())
        )
    ]
    return dict(
        applications=apps_out, offers=list(offer_cards.values()), placements=records, upcoming_interviews=upcoming,
        placed=student.id in pm.placed_student_ids(db, tenant_id, [student.id]),
    )


# =============================================================================
# Recruiter scope (own company only)
# =============================================================================
def recruiter_company(db: Session, user: User) -> Recruiter:
    if user.role != UserRole.recruiter:
        raise forbidden()
    link = db.scalar(
        select(RecruiterUser).where(RecruiterUser.user_id == user.id, RecruiterUser.tenant_id == user.tenant_id)
    )
    if link is None:
        raise forbidden()
    company = db.get(Recruiter, link.recruiter_id)
    if company is None or company.tenant_id != user.tenant_id:
        raise forbidden()
    if company.status == RecruiterStatus.suspended:
        raise _http(status.HTTP_403_FORBIDDEN, "Your company's access has been suspended.")
    return company


def recruiter_drive(db: Session, user: User, drive_id: int) -> tuple[Recruiter, Drive]:
    company = recruiter_company(db, user)
    drive = db.get(Drive, drive_id)
    if drive is None or drive.tenant_id != user.tenant_id or drive.recruiter_id != company.id:
        raise not_found("Drive")
    return company, drive


def recruiter_candidate(db: Session, user: User, candidate_id: int):
    company = recruiter_company(db, user)
    cand = db.get(PlacementRoundCandidate, candidate_id)
    if cand is None or cand.tenant_id != user.tenant_id:
        raise not_found("Candidate")
    rnd, drive = require_round(db, user.tenant_id, cand.round_id)
    if drive.recruiter_id != company.id:
        raise not_found("Candidate")
    application = _candidate_application(db, cand)
    if application.status not in VISIBLE_TO_RECRUITER:
        raise not_found("Candidate")
    return cand, rnd, drive


# =============================================================================
# HOD access grants (D4, admin only)
# =============================================================================
def viewers_out(db: Session, tenant_id: int):
    rows = db.execute(
        select(PlacementDepartmentViewer, User, Department)
        .join(User, and_(User.id == PlacementDepartmentViewer.user_id, User.tenant_id == tenant_id))
        .join(Department, and_(Department.id == PlacementDepartmentViewer.department_id, Department.tenant_id == tenant_id))
        .where(PlacementDepartmentViewer.tenant_id == tenant_id)
        .order_by(Department.name, User.full_name)
    ).all()
    return [
        dict(id=v.id, user_id=u.id, user_name=u.full_name, user_email=u.email, department_id=d.id,
             department_name=d.name, created_at=v.created_at)
        for v, u, d in rows
    ]


def _reader_candidate(db: Session, actor: User, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or user.tenant_id != actor.tenant_id:
        raise _http(422, "Unknown user id")
    if user.role != UserRole.teacher or not user.is_active:
        raise _http(422, "Only an active teacher account can be given read-only placement access.")
    return user


def grant_viewer(db: Session, actor: User, data) -> None:
    """HOD grant (Policy F): TPO or admin; a teacher never becomes HOD by role."""
    if actor.role not in MANAGERS:
        raise forbidden()
    user = db.get(User, data.user_id)
    if user is None or user.tenant_id != actor.tenant_id:
        raise _http(422, "Unknown user id")
    if user.role != UserRole.teacher or not user.is_active:
        raise _http(422, "Only an active teacher account can be given department placement access.")
    dept = db.get(Department, data.department_id)
    if dept is None or dept.tenant_id != actor.tenant_id:
        raise _http(422, "Unknown department id")
    db.add(PlacementDepartmentViewer(tenant_id=actor.tenant_id, user_id=user.id, department_id=dept.id,
                                     granted_by_id=actor.id))
    record_audit(db, actor, "recruitment.viewer_grant", f"User {user.id} granted placement view of department {dept.id}",
                 "user", user.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("This teacher already has access to that department.")


def revoke_viewer(db: Session, actor: User, viewer_id: int) -> None:
    if actor.role not in MANAGERS:
        raise forbidden()
    viewer = db.get(PlacementDepartmentViewer, viewer_id)
    if viewer is None or viewer.tenant_id != actor.tenant_id:
        raise not_found("Access grant")
    record_audit(db, actor, "recruitment.viewer_revoke",
                 f"User {viewer.user_id} placement view of department {viewer.department_id} revoked", "user", viewer.user_id)
    db.delete(viewer)
    db.commit()


def principals_out(db: Session, tenant_id: int) -> list[dict]:
    rows = db.execute(
        select(PlacementPrincipalViewer, User.full_name, User.email)
        .join(User, and_(User.id == PlacementPrincipalViewer.user_id, User.tenant_id == tenant_id))
        .where(PlacementPrincipalViewer.tenant_id == tenant_id)
        .order_by(User.full_name)
    ).all()
    return [dict(id=v.id, user_id=v.user_id, user_name=n, user_email=e, created_at=v.created_at) for v, n, e in rows]


def grant_principal(db: Session, actor: User, user_id: int) -> None:
    """Principal oversight grant (Policy G): admin only; read-only institute-wide
    summaries, no admin powers, no individual packages."""
    if actor.role != UserRole.admin:
        raise forbidden()
    user = _reader_candidate(db, actor, user_id)
    db.add(PlacementPrincipalViewer(tenant_id=actor.tenant_id, user_id=user.id, granted_by_id=actor.id))
    record_audit(db, actor, "recruitment.principal_grant", f"User {user.id} granted principal placement oversight",
                 "user", user.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("This teacher already has principal oversight access.")


def revoke_principal(db: Session, actor: User, grant_id: int) -> None:
    if actor.role != UserRole.admin:
        raise forbidden()
    grant = db.get(PlacementPrincipalViewer, grant_id)
    if grant is None or grant.tenant_id != actor.tenant_id:
        raise not_found("Access grant")
    record_audit(db, actor, "recruitment.principal_revoke", f"User {grant.user_id} principal placement oversight revoked",
                 "user", grant.user_id)
    db.delete(grant)
    db.commit()


# =============================================================================
# Reports (Module L)
# =============================================================================
REPORT_DEFINITIONS = {
    "registered_students": "CURRENT: active student accounts in scope (department from the student's current section; batch = graduation year on the placement profile).",
    "applications": "CURRENT: application rows of active students in scope (withdrawn included).",
    "applicants": "CURRENT: distinct active students in scope with at least one application.",
    "eligible_at_apply": "CURRENT: applications whose eligibility snapshot (taken at apply time, CA-07 on) was eligible.",
    "shortlisted": "CURRENT: distinct active students with an application currently shortlisted or selected.",
    "in_interview": "CURRENT: distinct active students with a scheduled interview whose result is not yet published, on a shortlisted application.",
    "selected": "CURRENT: distinct active students with a selected application.",
    "offers_accepted": "HISTORICAL: active (confirmed) placement records in scope - one per accepted offer that is not revoked. Revoked offers and cancelled records never count.",
    "placed": "HISTORICAL: distinct students in scope who are placed - an active (confirmed) placement record, or a selected application without any revoked offer (P9-D4; a revoked offer removes the placement unless another valid one exists). Counted once however many records they hold. Deactivated accounts stay counted.",
    "placement_percent": "placed / (current active students whose placement status is active or who have no profile, plus placed students not in that group) x 100 (P9-D9).",
    "attribution": "Placed students are attributed to the department, batch and company stored on their active placement record at acceptance (snapshot). Students placed without a record (selected application, or an offer accepted before CA-07 without 'Create missing records') use their current section/profile; a record without a department is shown as 'Department not recorded' and is never attributed to a guessed department (HODs do not see it).",
    "packages": "From active (confirmed) placement records, INCLUDING corrections: per placed student the highest package among their active records (normally one). Highest / average / median / lowest are over those per-student values. Read-only viewers (HOD / principal) get package aggregates only for groups of at least 5 students, never individual packages.",
    "companies": "Institute-wide: all companies / verified companies. Department scope (HOD): only companies with applications or active placements of students in scope; drives are not counted.",
    "conversion_percent": "selected applications / applications x 100 for a drive (current).",
}


def _pct(n: int, d: int) -> float | None:
    return round(n / d * 100, 1) if d else None


def _package_stats(values: list[float], reader: bool) -> dict:
    hidden = reader and 0 < len(values) < PACKAGE_MIN_GROUP
    if hidden or not values:
        return dict(students_with_package=len(values), highest=None, lowest=None, average=None, median=None,
                    suppressed=hidden)
    return dict(students_with_package=len(values), highest=max(values), lowest=min(values),
                average=round(sum(values) / len(values), 2), median=round(median(values), 2), suppressed=False)


def report(db: Session, tenant_id: int, scope: ReadScope, department_id: int | None,
           graduation_year: int | None, company_id: int | None) -> dict:
    """CA-07 report. CURRENT pipeline metrics are SQL aggregates over active
    students (current department); HISTORICAL placement outcomes come from the
    authoritative placement records (department/batch/company snapshot,
    corrections included, cancelled/revoked excluded, deactivated accounts kept).
    Only columns are loaded (no ORM rows of every student/application)."""
    sweep_expiry(db, tenant_id)
    reader = not scope.can_see_packages
    allowed = scope.departments
    if allowed is not None and department_id is not None and department_id not in allowed:
        raise forbidden()
    dept_filter = [department_id] if department_id is not None else allowed

    sec = and_(Section.id == User.section_id, Section.tenant_id == tenant_id)
    prof = and_(StudentPlacementProfile.student_id == User.id, StudentPlacementProfile.tenant_id == tenant_id)

    def scoped_students(stmt):
        stmt = (stmt.outerjoin(Section, sec).outerjoin(StudentPlacementProfile, prof)
                .where(User.tenant_id == tenant_id, User.role == UserRole.student, User.is_active.is_(True)))
        if dept_filter is not None:
            stmt = stmt.where(Section.department_id.in_(dept_filter))
        if graduation_year is not None:
            stmt = stmt.where(StudentPlacementProfile.graduation_year == graduation_year)
        return stmt

    in_pool = or_(StudentPlacementProfile.id.is_(None), StudentPlacementProfile.placement_status == "active")

    # --- CURRENT: registered students and the placement pool (SQL aggregates) --------
    registered = int(db.scalar(scoped_students(select(func.count(User.id)).select_from(User))) or 0)
    reg_by_dept = dict(db.execute(scoped_students(select(Section.department_id, func.count(User.id)).select_from(User))
                                  .group_by(Section.department_id)).all())
    reg_by_batch = dict(db.execute(scoped_students(select(StudentPlacementProfile.graduation_year, func.count(User.id))
                                                   .select_from(User)).group_by(StudentPlacementProfile.graduation_year)).all())
    pool_ids = set(db.scalars(scoped_students(select(User.id).select_from(User)).where(in_pool)))

    # --- CURRENT: applications of active students in scope ---------------------------
    def scoped_apps(stmt):
        stmt = scoped_students(stmt.join(Application, and_(Application.student_id == User.id,
                                                           Application.tenant_id == tenant_id))
                               .join(Drive, and_(Drive.id == Application.drive_id, Drive.tenant_id == tenant_id)))
        if company_id is not None:
            stmt = stmt.where(Drive.recruiter_id == company_id)
        return stmt

    statuses_sl = (ApplicationStatus.shortlisted, ApplicationStatus.selected)
    apps_total, applicants, shortlisted, selected = db.execute(scoped_apps(select(
        func.count(Application.id),
        func.count(func.distinct(Application.student_id)),
        func.count(func.distinct(case((Application.status.in_(statuses_sl), Application.student_id)))),
        func.count(func.distinct(case((Application.status == ApplicationStatus.selected, Application.student_id)))),
    ).select_from(User))).one()
    snap_eligible = int(db.scalar(scoped_apps(select(func.count(PlacementApplicationSnapshot.id)).select_from(User))
                                  .join(PlacementApplicationSnapshot,
                                        and_(PlacementApplicationSnapshot.application_id == Application.id,
                                             PlacementApplicationSnapshot.tenant_id == tenant_id))
                                  .where(PlacementApplicationSnapshot.eligible.is_(True))) or 0)
    in_interview = int(db.scalar(scoped_apps(select(func.count(func.distinct(PlacementRoundCandidate.student_id)))
                                             .select_from(User))
                                 .join(PlacementRoundCandidate,
                                       and_(PlacementRoundCandidate.application_id == Application.id,
                                            PlacementRoundCandidate.tenant_id == tenant_id))
                                 .where(PlacementRoundCandidate.schedule_status == "scheduled",
                                        PlacementRoundCandidate.result_status == "draft",
                                        Application.status == ApplicationStatus.shortlisted)) or 0)
    drive_rows = {
        did: dict(drive_id=did, company_name=cname, role_title=title, applications=int(n), shortlisted=int(sl),
                  selected=int(se), offers_accepted=0)
        for did, cname, title, n, sl, se in db.execute(scoped_apps(select(
            Drive.id, Drive.company_name, Drive.role_title, func.count(Application.id),
            func.count(case((Application.status.in_(statuses_sl), Application.id))),
            func.count(case((Application.status == ApplicationStatus.selected, Application.id))),
        ).select_from(User)).group_by(Drive.id, Drive.company_name, Drive.role_title)).all()
    }
    company_rows: dict[int | None, dict] = {}
    for cid, cname, ndrives, n, se in db.execute(scoped_apps(select(
        Drive.recruiter_id, func.min(Drive.company_name), func.count(func.distinct(Drive.id)), func.count(Application.id),
        func.count(func.distinct(case((Application.status == ApplicationStatus.selected, Application.student_id)))),
    ).select_from(User)).group_by(Drive.recruiter_id)).all():
        company_rows[cid] = dict(company_id=cid, company_name=cname, drives=int(ndrives), applications=int(n),
                                 selected=int(se), offers_accepted=0, placed=set())
    offers_by_status: dict[str, int] = {s.value: 0 for s in OfferStatus}
    offer_stmt = scoped_students(select(Offer.status, func.count(Offer.id)).select_from(User)
                                 .join(Offer, and_(Offer.student_id == User.id, Offer.tenant_id == tenant_id)))
    if company_id is not None:
        offer_stmt = offer_stmt.where(Offer.recruiter_id == company_id)
    for st, n in db.execute(offer_stmt.group_by(Offer.status)).all():
        offers_by_status[(st.value if hasattr(st, "value") else str(st))] = int(n)

    # --- HISTORICAL: placed students (authoritative records + P9-D4 fallback) ---------
    placed_all = pm.placed_student_ids(db, tenant_id)
    rec_rows = db.execute(
        select(PlacementRecord.student_id, PlacementRecord.company_id, PlacementRecord.company_name,
               PlacementRecord.drive_id, PlacementRecord.package_lpa, PlacementRecord.department_id,
               PlacementRecord.department_name, PlacementRecord.graduation_year)
        .where(PlacementRecord.tenant_id == tenant_id, PlacementRecord.status == "confirmed")
    ).all()
    by_student: dict[int, list] = defaultdict(list)
    for row in rec_rows:
        by_student[row.student_id].append(row)
    # Students placed WITHOUT an active record: current attribution (documented fallback).
    fallback_ids = [sid for sid in placed_all if sid not in by_student]
    fallback: dict[int, tuple] = {}
    fallback_company: dict[int, set] = defaultdict(set)
    if fallback_ids:
        for sid, dept, year in db.execute(
            select(User.id, Section.department_id, StudentPlacementProfile.graduation_year).select_from(User)
            .outerjoin(Section, sec).outerjoin(StudentPlacementProfile, prof)
            .where(User.tenant_id == tenant_id, User.id.in_(fallback_ids))
        ).all():
            fallback[sid] = (dept, year)
        for sid, cid in db.execute(
            select(Application.student_id, Drive.recruiter_id)
            .join(Drive, and_(Drive.id == Application.drive_id, Drive.tenant_id == tenant_id))
            .where(Application.tenant_id == tenant_id, Application.student_id.in_(fallback_ids),
                   Application.status == ApplicationStatus.selected)
        ).all():
            fallback_company[sid].add(cid)
        for sid, cid in db.execute(
            select(Offer.student_id, Offer.recruiter_id).where(Offer.tenant_id == tenant_id, Offer.student_id.in_(fallback_ids),
                                                              Offer.status == OfferStatus.accepted)
        ).all():
            fallback_company[sid].add(cid)

    dept_names = dict(db.execute(select(Department.id, Department.name).where(Department.tenant_id == tenant_id)).all())
    placed: set[int] = set()
    attributed: dict[int, tuple] = {}  # student -> (dept_id, dept_name, batch)
    best: dict[int, float] = {}
    active_records = 0
    for sid in placed_all:
        rows = by_student.get(sid)
        if rows:
            rows = [r for r in rows if company_id is None or r.company_id == company_id]
            if not rows:
                continue
            top = max(rows, key=lambda r: (r.package_lpa if r.package_lpa is not None else -1.0))
            dept, dname, year = top.department_id, top.department_name, top.graduation_year
            if dept_filter is not None and dept not in dept_filter:
                continue
            if graduation_year is not None and year != graduation_year:
                continue
            placed.add(sid)
            attributed[sid] = (dept, dname or ("Department not recorded" if dept is None else dept_names.get(dept)), year)
            vals = [r.package_lpa for r in rows if r.package_lpa is not None]
            if vals:
                best[sid] = max(vals)
            active_records += len(rows)
            for r in rows:
                if r.drive_id in drive_rows:
                    drive_rows[r.drive_id]["offers_accepted"] += 1
                row = company_rows.setdefault(r.company_id, dict(company_id=r.company_id, company_name=r.company_name,
                                                                 drives=0, applications=0, selected=0,
                                                                 offers_accepted=0, placed=set()))
                row["offers_accepted"] += 1
                row["placed"].add(sid)
        else:
            dept, year = fallback.get(sid, (None, None))
            companies_of = fallback_company.get(sid, set())
            if company_id is not None and company_id not in companies_of:
                continue
            if dept_filter is not None and dept not in dept_filter:
                continue
            if graduation_year is not None and year != graduation_year:
                continue
            placed.add(sid)
            attributed[sid] = (dept, dept_names.get(dept, "Not assigned") if dept else "Not assigned", year)
            for cid in companies_of:
                if cid in company_rows:
                    company_rows[cid]["placed"].add(sid)

    pkg_values = sorted(best.values())
    pool_size = len(pool_ids | placed)

    if scope.departments is None and department_id is None:
        companies = int(db.scalar(select(func.count(Recruiter.id)).where(Recruiter.tenant_id == tenant_id)) or 0)
        verified_companies = int(db.scalar(
            select(func.count(PlacementCompanyProfile.id)).where(
                PlacementCompanyProfile.tenant_id == tenant_id, PlacementCompanyProfile.verification_status == "verified"
            )) or 0)
        active_drives = int(db.scalar(
            select(func.count(Drive.id))
            .outerjoin(PlacementDriveSettings, and_(PlacementDriveSettings.drive_id == Drive.id,
                                                    PlacementDriveSettings.tenant_id == tenant_id))
            .where(Drive.tenant_id == tenant_id, _lifecycle_expr(tenant_id) == "published")) or 0)
    else:
        # Department scope: only companies the scoped students actually engaged with.
        engaged = {cid for cid in company_rows if cid is not None and (company_rows[cid]["applications"]
                                                                        or company_rows[cid]["placed"])}
        companies = len(engaged)
        verified_companies = int(db.scalar(
            select(func.count(PlacementCompanyProfile.id)).where(
                PlacementCompanyProfile.tenant_id == tenant_id, PlacementCompanyProfile.verification_status == "verified",
                PlacementCompanyProfile.company_id.in_(engaged or {0}))) or 0)
        active_drives = None

    totals = dict(
        companies=companies, verified_companies=verified_companies, active_drives=active_drives,
        registered_students=registered, applications=int(apps_total), applicants=int(applicants),
        eligible_at_apply=snap_eligible, shortlisted=int(shortlisted), in_interview=in_interview,
        selected=int(selected), offers_accepted=active_records, placed=len(placed),
        placement_percent=_pct(len(placed), pool_size),
    )

    dept_keys = set(reg_by_dept) | {attributed[s][0] for s in placed}
    by_department = []
    for dept in dept_keys:
        members = {s for s in placed if attributed[s][0] == dept}
        vals = [best[s] for s in members if s in best]
        stats = _package_stats(vals, reader)
        by_department.append(dict(
            department_id=dept,
            department_name=dept_names.get(dept) if dept is not None else "Not assigned / not recorded",
            registered=int(reg_by_dept.get(dept, 0)), placed=len(members),
            placement_percent=_pct(len(members), int(reg_by_dept.get(dept, 0)) + len([s for s in members if s not in pool_ids])),
            highest_package=stats["highest"], average_package=stats["average"], package_suppressed=stats["suppressed"],
        ))
    by_department.sort(key=lambda r: (r["department_id"] is None, (r["department_name"] or "~").lower()))

    batch_keys = set(reg_by_batch) | {attributed[s][2] for s in placed}
    by_batch = []
    for year in sorted(batch_keys, key=lambda y: (y is None, y or 0)):
        members = {s for s in placed if attributed[s][2] == year}
        reg = int(reg_by_batch.get(year, 0))
        by_batch.append(dict(graduation_year=year, registered=reg, placed=len(members),
                             placement_percent=_pct(len(members), reg + len([s for s in members if s not in pool_ids]))))

    by_company = sorted(
        (dict(company_id=r["company_id"], company_name=r["company_name"] or "", drives=r["drives"],
              applications=r["applications"], selected=r["selected"], offers_accepted=r["offers_accepted"],
              placed_students=len(r["placed"])) for r in company_rows.values()),
        key=lambda r: (-r["placed_students"], r["company_name"].lower()),
    )
    by_drive = sorted(
        ({**r, "conversion_percent": _pct(r["selected"], r["applications"])} for r in drive_rows.values()),
        key=lambda r: -r["drive_id"],
    )

    return dict(
        scope=dict(department_ids=dept_filter, graduation_year=graduation_year, company_id=company_id,
                   institute_wide=dept_filter is None, viewer=scope.kind, packages_visible=not reader,
                   package_min_group=PACKAGE_MIN_GROUP if reader else None),
        definitions=REPORT_DEFINITIONS,
        totals=totals,
        packages=_package_stats(pkg_values, reader),
        by_department=by_department,
        by_company=by_company,
        by_batch=by_batch,
        by_drive=by_drive,
        offers_by_status=offers_by_status,
    )


def options(db: Session, user: User) -> dict:
    """Choices for staff forms: departments, companies (with state), teachers."""
    require_manager(user)
    tid = user.tenant_id
    companies = [
        dict(id=c.id, name=c.company_name, verification_status=v, is_active=a)
        for c, p in db.execute(
            select(Recruiter, PlacementCompanyProfile)
            .outerjoin(PlacementCompanyProfile, and_(PlacementCompanyProfile.company_id == Recruiter.id,
                                                     PlacementCompanyProfile.tenant_id == tid))
            .where(Recruiter.tenant_id == tid)
            .order_by(func.lower(Recruiter.company_name))
        ).all()
        for v, a in [company_state(p, c)]
    ]
    return dict(
        departments=[
            dict(id=i, name=n)
            for i, n in db.execute(
                select(Department.id, Department.name)
                .where(Department.tenant_id == tid, Department.archived_at.is_(None))
                .order_by(Department.name)
            ).all()
        ],
        companies=companies,
        teachers=[
            dict(id=i, name=n, email=e)
            for i, n, e in db.execute(
                select(User.id, User.full_name, User.email)
                .where(User.tenant_id == tid, User.role == UserRole.teacher, User.is_active.is_(True))
                .order_by(User.full_name)
                .limit(1000)
            ).all()
        ],
    )
