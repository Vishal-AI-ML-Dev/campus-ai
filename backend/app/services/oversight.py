"""CA-10 Analytics, Communication & Platform Optimization - service layer.

Read-only academic oversight for administrators, principals and HODs, built on
data the institute already records (no second analytics engine):

* Scope (owner decision Q1): an ``admin`` sees the whole institute; a teacher
  with a principal grant sees the whole institute read-only; a teacher with
  department grants (HOD) sees only those departments. Everyone else: 403.
  A department or section outside the caller's scope is a 404, exactly like an
  unknown id (no existence leak).
* Metrics reuse the existing definitions: condonation-aware attendance
  (``routers/attendance.py``), credit-weighted CGPA over **published** results
  only (CA-05.12), submission rate over the student's current section's
  assignments, and the explainable risk model (``routers/analytics.py``). They
  are computed with a fixed number of grouped SQL queries, whatever the number
  of sections or students (the existing institute dashboard loops per section).
* Every query filters ``tenant_id`` explicitly (defence in depth on top of
  Postgres RLS; SQLite has no RLS). The ``users`` table has no RLS at all.
* Reports and exports call the same builder with the same scope, so an export
  can never contain a row the report would not show. Exports are audited.
* In-app notifications (owner decision Q4) are emitted only while the feature is
  on for the institute, in the same transaction as the event, to recipients of
  that institute only, once per state change.

Feature gate: ``ANALYTICS_COMMUNICATION_ENABLED`` AND the institute listed in
``ANALYTICS_COMMUNICATION_TENANT_IDS`` (empty = no institute).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from fastapi import Depends, HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.models import (
    Application,
    ApplicationStatus,
    Assignment,
    AttendanceRecord,
    AttendanceStatus,
    AuditLog,
    Department,
    Doubt,
    DoubtStatus,
    ExtraCurricular,
    Internship,
    LeaveRequest,
    LeaveStatus,
    NotificationType,
    Offer,
    OfferStatus,
    OversightDepartmentGrant,
    OversightPrincipalGrant,
    ProjectMember,
    Result,
    Section,
    Skill,
    SkillStatus,
    Subject,
    Submission,
    User,
    UserRole,
)
from app.models.institute_admin import FacultySectionAssignment, FacultySubjectAssignment
from app.routers.analytics import ATTENDANCE_FLAG_PCT, assess_values
from app.routers.attendance import CONDONING_TYPES
from app.routers.audit import record_audit
from app.services.classroom import _allowed_tenant_ids
from app.services.notifications import notify, notify_many

MAX_EXPORT_ROWS = 10_000
TOP_AT_RISK = 10
REPORT_KINDS = ("attendance", "performance")
REPORT_GROUPS = ("student", "section", "department")
AUDIT_EXPORT_KIND = "audit"

DEFINITIONS = {
    "students": "Active student accounts of the institute (pending sign-ups and disabled accounts excluded), grouped by their current section and that section's department. Students without a section appear only in institute-wide views ('No section').",
    "attendance_pct": "Per student: (present + late) / (marked days - absences covered by an approved leave/OD) x 100, over all recorded days unless a date range is given; the same rule as the attendance module. Group values are the mean of the students' percentages.",
    "below_threshold": f"Students whose attendance is below {ATTENDANCE_FLAG_PCT:g} %.",
    "cgpa": "Credit-weighted mean grade point over PUBLISHED results only (drafts never count). Group values are the mean over students with at least one published result.",
    "submission_rate": "Per student: submissions / assignments of the student's current section x 100. Group values are the mean over students whose section has assignments.",
    "risk": "The explainable at-risk model used by section analytics: weighted attendance (40 %), CGPA (35 %) and submissions (25 %) over the factors that have data; high >= 60, medium >= 35.",
    "placed_students": "Students in scope with an accepted offer or a selected application (counts only; no packages - placement package reports stay in the placement modules with their own access rules).",
    "queues": "Pending work: leave/OD requests awaiting a decision, portfolio items awaiting verification, open doubts and (institute-wide only) sign-up requests awaiting approval.",
}


# =============================================================================
# Feature gate
# =============================================================================
def enabled_for_tenant(tenant_id: int | None) -> bool:
    """Fail closed: master switch on AND the institute explicitly listed."""
    if tenant_id is None or not settings.ANALYTICS_COMMUNICATION_ENABLED:
        return False
    return tenant_id in _allowed_tenant_ids(settings.ANALYTICS_COMMUNICATION_TENANT_IDS)


def enabled_for(user: User | None) -> bool:
    return user is not None and enabled_for_tenant(user.tenant_id)


def require_oversight(current_user: User = Depends(get_current_user)) -> User:
    """Router gate: every /oversight route is a 404 while the feature is off."""
    if not enabled_for(current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return current_user


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def forbidden(message: str = "You do not have access to oversight reports.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)


def conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail=message)


# =============================================================================
# Scope
# =============================================================================
@dataclass(frozen=True)
class Scope:
    role: str  # admin | principal | hod
    department_ids: frozenset[int] | None  # None = the whole institute

    @property
    def institute_wide(self) -> bool:
        return self.department_ids is None


def _principal_grant(db: Session, user: User) -> bool:
    return (
        db.scalar(
            select(OversightPrincipalGrant.id).where(
                OversightPrincipalGrant.tenant_id == user.tenant_id,
                OversightPrincipalGrant.user_id == user.id,
            )
        )
        is not None
    )


def _granted_departments(db: Session, user: User) -> frozenset[int]:
    return frozenset(
        db.scalars(
            select(OversightDepartmentGrant.department_id)
            .join(
                Department,
                and_(
                    Department.id == OversightDepartmentGrant.department_id,
                    Department.tenant_id == user.tenant_id,
                ),
            )
            .where(
                OversightDepartmentGrant.tenant_id == user.tenant_id,
                OversightDepartmentGrant.user_id == user.id,
            )
        )
    )


def resolve_scope(db: Session, user: User) -> Scope | None:
    """admin -> institute; active teacher + principal grant -> institute
    (read-only); active teacher + department grants -> those departments."""
    if not user.is_active:
        return None
    if user.role == UserRole.admin:
        return Scope("admin", None)
    if user.role != UserRole.teacher:
        return None
    if _principal_grant(db, user):
        return Scope("principal", None)
    depts = _granted_departments(db, user)
    if depts:
        return Scope("hod", depts)
    return None


def require_scope(db: Session, user: User) -> Scope:
    scope = resolve_scope(db, user)
    if scope is None:
        raise forbidden()
    return scope


def require_institute_wide(scope: Scope) -> None:
    if not scope.institute_wide:
        raise forbidden("The institute-wide dashboard is for the principal and administrators.")


def check_department(db: Session, tenant_id: int, scope: Scope, department_id: int) -> Department:
    dept = db.get(Department, department_id)
    if dept is None or dept.tenant_id != tenant_id:
        raise not_found("Department")
    if scope.department_ids is not None and dept.id not in scope.department_ids:
        raise not_found("Department")
    return dept


def check_section(db: Session, tenant_id: int, scope: Scope, section_id: int) -> Section:
    sec = db.get(Section, section_id)
    if sec is None or sec.tenant_id != tenant_id:
        raise not_found("Section")
    if scope.department_ids is not None and sec.department_id not in scope.department_ids:
        raise not_found("Section")
    return sec


def access_out(db: Session, user: User) -> dict:
    scope = resolve_scope(db, user)
    depts: list[dict] = []
    if scope is not None:
        stmt = select(Department.id, Department.name, Department.code).where(Department.tenant_id == user.tenant_id)
        if scope.department_ids is not None:
            stmt = stmt.where(Department.id.in_(scope.department_ids))
        depts = [dict(id=i, name=n, code=c) for i, n, c in db.execute(stmt.order_by(Department.name))]
    return dict(
        role=scope.role if scope else "none",
        institute_wide=bool(scope and scope.institute_wide),
        departments=depts,
        can_manage_grants=user.role == UserRole.admin and user.is_active,
        can_view_audit=user.role == UserRole.admin and user.is_active,
    )


def sections_in_scope(db: Session, user: User, scope: Scope, department_id: int | None) -> list[dict]:
    """Sections the caller may filter reports by (HOD: own departments only)."""
    stmt = select(Section).where(Section.tenant_id == user.tenant_id)
    if department_id is not None:
        check_department(db, user.tenant_id, scope, department_id)
        stmt = stmt.where(Section.department_id == department_id)
    elif scope.department_ids is not None:
        stmt = stmt.where(Section.department_id.in_(list(scope.department_ids)))
    return [
        dict(id=s.id, name=s.name, year=s.year, department_id=s.department_id)
        for s in db.scalars(stmt.order_by(Section.name, Section.id))
    ]


# =============================================================================
# Grants (admin only; audited)
# =============================================================================
def grants_out(db: Session, tenant_id: int) -> dict:
    principals = [
        dict(id=g.id, user_id=g.user_id, user_name=name, user_email=email, created_at=g.created_at)
        for g, name, email in db.execute(
            select(OversightPrincipalGrant, User.full_name, User.email)
            .join(User, and_(User.id == OversightPrincipalGrant.user_id, User.tenant_id == tenant_id))
            .where(OversightPrincipalGrant.tenant_id == tenant_id)
            .order_by(User.full_name)
        )
    ]
    departments = [
        dict(
            id=g.id, user_id=g.user_id, user_name=name, user_email=email, department_id=g.department_id,
            department_name=dname, created_at=g.created_at,
        )
        for g, name, email, dname in db.execute(
            select(OversightDepartmentGrant, User.full_name, User.email, Department.name)
            .join(User, and_(User.id == OversightDepartmentGrant.user_id, User.tenant_id == tenant_id))
            .join(
                Department,
                and_(Department.id == OversightDepartmentGrant.department_id, Department.tenant_id == tenant_id),
            )
            .where(OversightDepartmentGrant.tenant_id == tenant_id)
            .order_by(Department.name, User.full_name)
        )
    ]
    return dict(principals=principals, departments=departments)


def _grantee(db: Session, tenant_id: int, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise not_found("User")
    if user.role != UserRole.teacher:
        raise unprocessable("Oversight access can only be granted to a teacher account.")
    if not user.is_active:
        raise unprocessable("This account is not active.")
    return user


def _save_grant(db: Session, row, message: str) -> None:
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict(message) from None


def grant_principal(db: Session, actor: User, user_id: int) -> OversightPrincipalGrant:
    user = _grantee(db, actor.tenant_id, user_id)
    row = OversightPrincipalGrant(tenant_id=actor.tenant_id, user_id=user.id, granted_by_id=actor.id)
    _save_grant(db, row, "This teacher already has principal oversight access.")
    record_audit(
        db, actor, "oversight.principal_grant", f"User {user.id} granted read-only principal oversight",
        target_type="user", target_id=user.id,
    )
    db.commit()
    db.refresh(row)
    return row


def grant_department(db: Session, actor: User, user_id: int, department_id: int) -> OversightDepartmentGrant:
    user = _grantee(db, actor.tenant_id, user_id)
    dept = db.get(Department, department_id)
    if dept is None or dept.tenant_id != actor.tenant_id:
        raise not_found("Department")
    if dept.archived_at is not None:
        raise conflict("This department is archived.")
    row = OversightDepartmentGrant(
        tenant_id=actor.tenant_id, user_id=user.id, department_id=dept.id, granted_by_id=actor.id
    )
    _save_grant(db, row, "This teacher already has HOD access to this department.")
    record_audit(
        db, actor, "oversight.department_grant",
        f"User {user.id} granted read-only HOD oversight of department {dept.id}",
        target_type="user", target_id=user.id,
    )
    db.commit()
    db.refresh(row)
    return row


def revoke_principal(db: Session, actor: User, grant_id: int) -> None:
    row = db.get(OversightPrincipalGrant, grant_id)
    if row is None or row.tenant_id != actor.tenant_id:
        raise not_found("Grant")
    record_audit(
        db, actor, "oversight.principal_revoke", f"User {row.user_id} principal oversight revoked",
        target_type="user", target_id=row.user_id,
    )
    db.delete(row)
    db.commit()


def revoke_department(db: Session, actor: User, grant_id: int) -> None:
    row = db.get(OversightDepartmentGrant, grant_id)
    if row is None or row.tenant_id != actor.tenant_id:
        raise not_found("Grant")
    record_audit(
        db, actor, "oversight.department_revoke",
        f"User {row.user_id} HOD oversight of department {row.department_id} revoked",
        target_type="user", target_id=row.user_id,
    )
    db.delete(row)
    db.commit()


# =============================================================================
# Bulk student metrics (fixed number of grouped queries)
# =============================================================================
@dataclass
class StudentMetrics:
    student_id: int
    student_name: str
    section_id: int | None
    section_name: str | None
    department_id: int | None
    department_name: str | None
    present: int = 0
    late: int = 0
    absent: int = 0
    excused: int = 0
    marked: int = 0
    attendance_pct: float | None = None
    cgpa: float | None = None
    total_assignments: int = 0
    submitted: int = 0
    submission_rate: float | None = None
    risk_score: float = 0.0
    band: str = "low"
    reasons: list[str] = field(default_factory=list)


def _like(q: str) -> str:
    """Case-insensitive contains pattern with literal % and _."""
    esc = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def _student_filters(
    tenant_id: int, department_ids, section_id: int | None, q: str | None
) -> list:
    where = [
        User.tenant_id == tenant_id,
        User.role == UserRole.student,
        User.is_active.is_(True),
    ]
    if department_ids is not None:
        where.append(Section.department_id.in_(list(department_ids)))
    if section_id is not None:
        where.append(User.section_id == section_id)
    if q and q.strip():
        pat = _like(q)
        where.append(
            or_(func.lower(User.full_name).like(pat, escape="\\"), func.lower(User.email).like(pat, escape="\\"))
        )
    return where


def _student_base(tenant_id: int):
    return (
        select(User.id)
        .select_from(User)
        .outerjoin(Section, and_(Section.id == User.section_id, Section.tenant_id == tenant_id))
    )


def student_metrics(
    db: Session,
    tenant_id: int,
    *,
    department_ids=None,
    section_id: int | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[StudentMetrics]:
    """Per-student attendance, CGPA, submission and risk for the students in
    scope. ``department_ids`` None = whole institute (incl. students without a
    section); otherwise only students of sections in those departments."""
    where = _student_filters(tenant_id, department_ids, section_id, q)
    rows = db.execute(
        select(User.id, User.full_name, User.section_id, Section.name, Section.department_id, Department.name)
        .select_from(User)
        .outerjoin(Section, and_(Section.id == User.section_id, Section.tenant_id == tenant_id))
        .outerjoin(Department, and_(Department.id == Section.department_id, Department.tenant_id == tenant_id))
        .where(*where)
        .order_by(User.full_name, User.id)
    ).all()
    if not rows:
        return []
    out = {
        sid: StudentMetrics(sid, name, sec_id, sec_name, dept_id, dept_name)
        for sid, name, sec_id, sec_name, dept_id, dept_name in rows
    }
    # Never correlated with an outer ``users`` (the submissions query joins it).
    ids_sel = _student_base(tenant_id).where(*where).correlate(None)

    # --- attendance (status counts + condoned absences) -------------------------
    att_where = [AttendanceRecord.tenant_id == tenant_id, AttendanceRecord.student_id.in_(ids_sel)]
    if date_from is not None:
        att_where.append(AttendanceRecord.date >= date_from)
    if date_to is not None:
        att_where.append(AttendanceRecord.date <= date_to)
    for sid, st, n in db.execute(
        select(AttendanceRecord.student_id, AttendanceRecord.status, func.count(AttendanceRecord.id))
        .where(*att_where)
        .group_by(AttendanceRecord.student_id, AttendanceRecord.status)
    ):
        m = out.get(sid)
        if m is None:
            continue
        st = st.value if hasattr(st, "value") else st
        if st == AttendanceStatus.present.value:
            m.present += n
        elif st == AttendanceStatus.late.value:
            m.late += n
        elif st == AttendanceStatus.absent.value:
            m.absent += n
        m.marked += n
    lr = LeaveRequest
    for sid, n in db.execute(
        select(AttendanceRecord.student_id, func.count(func.distinct(AttendanceRecord.id)))
        .join(
            lr,
            and_(
                lr.student_id == AttendanceRecord.student_id,
                lr.tenant_id == tenant_id,
                lr.status == LeaveStatus.approved,
                lr.request_type.in_(list(CONDONING_TYPES)),
                AttendanceRecord.date >= lr.start_date,
                AttendanceRecord.date <= lr.end_date,
            ),
        )
        .where(*att_where, AttendanceRecord.status == AttendanceStatus.absent)
        .group_by(AttendanceRecord.student_id)
    ):
        if sid in out:
            out[sid].excused = n

    # --- CGPA over published results -------------------------------------------
    cgpa: dict[int, float] = {}
    for sid, points, credits in db.execute(
        select(Result.student_id, func.sum(Result.grade_point * Subject.credits), func.sum(Subject.credits))
        .join(Subject, Subject.id == Result.subject_id)
        .where(Result.tenant_id == tenant_id, Result.status == "published", Result.student_id.in_(ids_sel))
        .group_by(Result.student_id)
    ):
        if credits:
            cgpa[sid] = round(float(points) / credits, 2)

    # --- assignments of each section + each student's submissions to them --------
    per_section = dict(
        db.execute(
            select(Assignment.section_id, func.count(Assignment.id))
            .where(Assignment.tenant_id == tenant_id)
            .group_by(Assignment.section_id)
        ).all()
    )
    submitted = dict(
        db.execute(
            select(Submission.student_id, func.count(Submission.id))
            .join(Assignment, Assignment.id == Submission.assignment_id)
            .join(User, and_(User.id == Submission.student_id, User.tenant_id == tenant_id))
            .where(
                Submission.tenant_id == tenant_id,
                Submission.student_id.in_(ids_sel),
                Assignment.section_id == User.section_id,
            )
            .group_by(Submission.student_id)
        ).all()
    )

    for m in out.values():
        effective = m.marked - m.excused
        attended = m.present + m.late
        m.attendance_pct = round(attended / effective * 100, 1) if m.marked and effective > 0 else None
        m.cgpa = cgpa.get(m.student_id)
        m.total_assignments = per_section.get(m.section_id, 0) if m.section_id is not None else 0
        m.submitted = submitted.get(m.student_id, 0)
        risk = assess_values(
            student_id=m.student_id,
            student_name=m.student_name,
            attendance_pct=m.attendance_pct,
            cgpa=m.cgpa,
            total_assignments=m.total_assignments,
            submitted_count=m.submitted,
        )
        m.submission_rate = risk.submission_rate
        m.risk_score = risk.risk_score
        m.band = risk.band
        m.reasons = list(risk.reasons)
    return list(out.values())


def _mean(values: list[float], digits: int) -> float | None:
    return round(sum(values) / len(values), digits) if values else None


def summarise(rows: list[StudentMetrics]) -> dict:
    att = [r.attendance_pct for r in rows if r.attendance_pct is not None]
    cg = [r.cgpa for r in rows if r.cgpa is not None]
    sub = [r.submission_rate for r in rows if r.submission_rate is not None]
    high = sum(1 for r in rows if r.band == "high")
    medium = sum(1 for r in rows if r.band == "medium")
    return dict(
        students=len(rows),
        avg_attendance_pct=_mean(att, 1),
        students_with_attendance=len(att),
        below_threshold=sum(1 for v in att if v < ATTENDANCE_FLAG_PCT),
        avg_cgpa=_mean(cg, 2),
        students_with_results=len(cg),
        avg_submission_rate=_mean(sub, 1),
        risk_high=high,
        risk_medium=medium,
        risk_low=len(rows) - high - medium,
        at_risk=high + medium,
    )


def _placed_by_student(db: Session, tenant_id: int, student_ids: list[int]) -> set[int]:
    if not student_ids:
        return set()
    placed: set[int] = set()
    for chunk_start in range(0, len(student_ids), 900):
        chunk = student_ids[chunk_start : chunk_start + 900]
        placed |= set(
            db.scalars(
                select(Offer.student_id).where(
                    Offer.tenant_id == tenant_id, Offer.status == OfferStatus.accepted, Offer.student_id.in_(chunk)
                )
            )
        )
        placed |= set(
            db.scalars(
                select(Application.student_id).where(
                    Application.tenant_id == tenant_id,
                    Application.status == ApplicationStatus.selected,
                    Application.student_id.in_(chunk),
                )
            )
        )
    return placed


def _placement_block(rows: list[StudentMetrics], placed: set[int]) -> dict:
    n = sum(1 for r in rows if r.student_id in placed)
    return dict(placed_students=n, placement_rate=round(n / len(rows) * 100, 1) if rows else None)


# =============================================================================
# Pending-work queues
# =============================================================================
def queues(db: Session, tenant_id: int, scope: Scope, department_id: int | None = None) -> dict:
    dept_ids = [department_id] if department_id is not None else (
        list(scope.department_ids) if scope.department_ids is not None else None
    )
    section_ids_sel = (
        select(Section.id).where(Section.tenant_id == tenant_id, Section.department_id.in_(dept_ids))
        if dept_ids is not None
        else None
    )
    students_sel = (
        select(User.id).where(
            User.tenant_id == tenant_id, User.role == UserRole.student, User.section_id.in_(section_ids_sel)
        )
        if section_ids_sel is not None
        else None
    )

    def count(model, *where) -> int:
        return db.scalar(select(func.count(model.id)).where(model.tenant_id == tenant_id, *where)) or 0

    def by_student(model) -> list:
        return [model.student_id.in_(students_sel)] if students_sel is not None else []

    leave_where = [LeaveRequest.status == LeaveStatus.pending]
    doubt_where = [Doubt.status == DoubtStatus.open]
    if section_ids_sel is not None:
        leave_where.append(LeaveRequest.section_id.in_(section_ids_sel))
        doubt_where.append(Doubt.section_id.in_(section_ids_sel))
    pending = SkillStatus.pending
    out = dict(
        leave_pending=count(LeaveRequest, *leave_where),
        verifications_pending=(
            count(Skill, Skill.status == pending, *by_student(Skill))
            + count(ProjectMember, ProjectMember.status == pending, *by_student(ProjectMember))
            + count(ExtraCurricular, ExtraCurricular.status == pending, *by_student(ExtraCurricular))
            + count(Internship, Internship.status == pending, *by_student(Internship))
        ),
        doubts_open=count(Doubt, *doubt_where),
        signups_pending=None,
    )
    if dept_ids is None:
        out["signups_pending"] = (
            db.scalar(
                select(func.count(User.id)).where(User.tenant_id == tenant_id, User.approval_pending.is_(True))
            )
            or 0
        )
    return out


# =============================================================================
# Dashboards
# =============================================================================
def _department_rows(db: Session, tenant_id: int, dept_ids, rows: list[StudentMetrics], placed: set[int]) -> list[dict]:
    stmt = select(Department).where(Department.tenant_id == tenant_id)
    if dept_ids is not None:
        stmt = stmt.where(Department.id.in_(list(dept_ids)))
    depts = list(db.scalars(stmt.order_by(Department.name)))
    section_counts = dict(
        db.execute(
            select(Section.department_id, func.count(Section.id))
            .where(Section.tenant_id == tenant_id)
            .group_by(Section.department_id)
        ).all()
    )
    by_dept: dict[int | None, list[StudentMetrics]] = defaultdict(list)
    for r in rows:
        by_dept[r.department_id].append(r)
    out = []
    for d in depts:
        members = by_dept.get(d.id, [])
        out.append(
            dict(
                department_id=d.id,
                name=d.name,
                code=d.code,
                archived=d.archived_at is not None,
                sections=section_counts.get(d.id, 0),
                **summarise(members),
                **_placement_block(members, placed),
            )
        )
    return out


def principal_dashboard(db: Session, user: User, scope: Scope) -> dict:
    require_institute_wide(scope)
    t = user.tenant_id
    rows = student_metrics(db, t)
    placed = _placed_by_student(db, t, [r.student_id for r in rows])
    no_section = [r for r in rows if r.section_id is None]
    role_counts = dict(
        db.execute(
            select(User.role, func.count(User.id))
            .where(User.tenant_id == t, User.is_active.is_(True))
            .group_by(User.role)
        ).all()
    )
    return dict(
        generated_at=datetime.now(timezone.utc),
        scope=dict(role=scope.role, institute_wide=True),
        totals=dict(
            students=len(rows),
            teachers=role_counts.get(UserRole.teacher, 0),
            departments=db.scalar(select(func.count(Department.id)).where(Department.tenant_id == t)) or 0,
            sections=db.scalar(select(func.count(Section.id)).where(Section.tenant_id == t)) or 0,
        ),
        academics=summarise(rows),
        placement=_placement_block(rows, placed),
        departments=_department_rows(db, t, None, rows, placed),
        no_section=summarise(no_section),
        queues=queues(db, t, scope),
        definitions=DEFINITIONS,
    )


def departments_overview(db: Session, user: User, scope: Scope) -> list[dict]:
    t = user.tenant_id
    rows = student_metrics(db, t, department_ids=scope.department_ids)
    placed = _placed_by_student(db, t, [r.student_id for r in rows])
    return _department_rows(db, t, scope.department_ids, rows, placed)


def department_dashboard(db: Session, user: User, scope: Scope, department_id: int) -> dict:
    t = user.tenant_id
    dept = check_department(db, t, scope, department_id)
    rows = student_metrics(db, t, department_ids=[dept.id])
    placed = _placed_by_student(db, t, [r.student_id for r in rows])
    by_section: dict[int, list[StudentMetrics]] = defaultdict(list)
    for r in rows:
        by_section[r.section_id].append(r)
    sections = [
        dict(section_id=s.id, name=s.name, year=s.year, **summarise(by_section.get(s.id, [])))
        for s in db.scalars(
            select(Section).where(Section.tenant_id == t, Section.department_id == dept.id).order_by(Section.name)
        )
    ]
    at_risk = sorted((r for r in rows if r.band in ("high", "medium")), key=lambda r: -r.risk_score)[:TOP_AT_RISK]
    return dict(
        generated_at=datetime.now(timezone.utc),
        scope=dict(role=scope.role, institute_wide=scope.institute_wide),
        department=dict(id=dept.id, name=dept.name, code=dept.code, archived=dept.archived_at is not None),
        academics=summarise(rows),
        placement=_placement_block(rows, placed),
        sections=sections,
        top_at_risk=[_student_row_brief(r) for r in at_risk],
        queues=queues(db, t, scope, department_id=dept.id),
        definitions=DEFINITIONS,
    )


def _student_row_brief(r: StudentMetrics) -> dict:
    return dict(
        student_id=r.student_id,
        student_name=r.student_name,
        section_name=r.section_name,
        risk_score=r.risk_score,
        band=r.band,
        reasons=r.reasons,
    )


# =============================================================================
# Reports (one builder for the JSON report and its export)
# =============================================================================
@dataclass
class ReportFilters:
    department_id: int | None = None
    section_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None
    group: str = "student"
    band: str | None = None
    below_threshold: bool = False
    q: str | None = None

    def names(self) -> list[str]:
        out = []
        for k in ("department_id", "section_id", "date_from", "date_to", "band", "q"):
            v = getattr(self, k)
            if v not in (None, ""):
                out.append(f"{k}={v}")
        if self.below_threshold:
            out.append("below_threshold")
        out.append(f"group={self.group}")
        return out


_ATT_STUDENT = ["Student", "Section", "Department", "Present", "Late", "Absent", "Excused absences",
                "Marked days", "Attendance %", "Below threshold"]
_PERF_STUDENT = ["Student", "Section", "Department", "CGPA (published)", "Assignments", "Submitted",
                 "Submission rate %", "Risk score", "Risk band", "Reasons"]
_GROUP_HEAD = {
    "section": ["Section", "Department"],
    "department": ["Department", "Code"],
}
_ATT_GROUP = ["Students", "With attendance", "Average attendance %", "Below threshold"]
_PERF_GROUP = ["Students", "Average CGPA", "With results", "Average submission rate %", "High risk",
               "Medium risk", "Low risk"]


def report(db: Session, user: User, scope: Scope, kind: str, f: ReportFilters) -> tuple[list[str], list[list], dict]:
    """Returns (header, rows, meta). Scope is enforced before any data is read:
    an out-of-scope department/section is a 404."""
    if kind not in REPORT_KINDS:
        raise not_found("Report")
    if f.group not in REPORT_GROUPS:
        raise unprocessable("group must be student, section or department")
    if f.date_from and f.date_to and f.date_from > f.date_to:
        raise unprocessable("date_from must not be after date_to")
    if f.band is not None and f.band not in ("high", "medium", "low"):
        raise unprocessable("band must be high, medium or low")
    t = user.tenant_id
    dept_ids = scope.department_ids
    if f.department_id is not None:
        check_department(db, t, scope, f.department_id)
        dept_ids = frozenset({f.department_id})
    if f.section_id is not None:
        sec = check_section(db, t, scope, f.section_id)
        if f.department_id is not None and sec.department_id != f.department_id:
            raise unprocessable("This section does not belong to the selected department.")
    rows = student_metrics(
        db, t, department_ids=dept_ids, section_id=f.section_id, q=f.q,
        date_from=f.date_from if kind == "attendance" else None,
        date_to=f.date_to if kind == "attendance" else None,
    )
    if f.band:
        rows = [r for r in rows if r.band == f.band]
    if f.below_threshold:
        rows = [r for r in rows if r.attendance_pct is not None and r.attendance_pct < ATTENDANCE_FLAG_PCT]
    meta = dict(kind=kind, group=f.group, filters=f.names(), definitions=DEFINITIONS)

    if f.group == "student":
        if kind == "attendance":
            body = [
                [r.student_name, r.section_name, r.department_name, r.present, r.late, r.absent, r.excused,
                 r.marked, r.attendance_pct,
                 r.attendance_pct is not None and r.attendance_pct < ATTENDANCE_FLAG_PCT]
                for r in rows
            ]
            return _ATT_STUDENT, body, meta
        body = [
            [r.student_name, r.section_name, r.department_name, r.cgpa, r.total_assignments, r.submitted,
             r.submission_rate, r.risk_score, r.band, "; ".join(r.reasons)]
            for r in rows
        ]
        return _PERF_STUDENT, body, meta

    groups: dict[tuple, list[StudentMetrics]] = defaultdict(list)
    if f.group == "section":
        for r in rows:
            groups[(r.section_name or "No section", r.department_name or "")].append(r)
    else:
        codes = dict(db.execute(select(Department.id, Department.code).where(Department.tenant_id == t)).all())
        for r in rows:
            groups[(r.department_name or "No section", codes.get(r.department_id, ""))].append(r)
    body = []
    for key in sorted(groups):
        s = summarise(groups[key])
        if kind == "attendance":
            body.append([*key, s["students"], s["students_with_attendance"], s["avg_attendance_pct"],
                         s["below_threshold"]])
        else:
            body.append([*key, s["students"], s["avg_cgpa"], s["students_with_results"], s["avg_submission_rate"],
                         s["risk_high"], s["risk_medium"], s["risk_low"]])
    return _GROUP_HEAD[f.group] + (_ATT_GROUP if kind == "attendance" else _PERF_GROUP), body, meta


def check_export_size(rows: list) -> None:
    if len(rows) > MAX_EXPORT_ROWS:
        raise unprocessable(
            f"The export has {len(rows)} rows (limit {MAX_EXPORT_ROWS}). Narrow the filters and try again."
        )


# =============================================================================
# Audit history (admin only)
# =============================================================================
@dataclass
class AuditFilters:
    action: str | None = None
    action_prefix: str | None = None
    actor_id: int | None = None
    target_type: str | None = None
    target_id: str | None = None
    q: str | None = None
    since: datetime | None = None
    until: datetime | None = None

    def names(self) -> list[str]:
        return [f"{k}={v}" for k, v in self.__dict__.items() if v not in (None, "")]


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def audit_query(tenant_id: int, f: AuditFilters):
    since, until = _utc(f.since), _utc(f.until)
    if since is not None and until is not None and since > until:
        raise unprocessable("'since' must not be after 'until'")
    stmt = select(AuditLog).where(AuditLog.tenant_id == tenant_id)
    if f.action:
        stmt = stmt.where(AuditLog.action == f.action)
    if f.action_prefix:
        prefix = f.action_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(AuditLog.action.like(f"{prefix}%", escape="\\"))
    if f.actor_id is not None:
        stmt = stmt.where(AuditLog.actor_id == f.actor_id)
    if f.target_type:
        stmt = stmt.where(AuditLog.target_type == f.target_type)
    if f.target_id:
        stmt = stmt.where(AuditLog.target_id == f.target_id)
    if f.q and f.q.strip():
        pat = _like(f.q)
        stmt = stmt.where(
            or_(
                func.lower(AuditLog.summary).like(pat, escape="\\"),
                func.lower(AuditLog.actor_email).like(pat, escape="\\"),
                func.lower(AuditLog.action).like(pat, escape="\\"),
            )
        )
    if since is not None:
        stmt = stmt.where(AuditLog.created_at >= since)
    if until is not None:
        stmt = stmt.where(AuditLog.created_at < until)
    return stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())


AUDIT_HEADER = ["Time (UTC)", "Actor", "Action", "Target type", "Target id", "Summary"]


def audit_rows(db: Session, tenant_id: int, f: AuditFilters) -> list[list]:
    rows = list(db.scalars(audit_query(tenant_id, f).limit(MAX_EXPORT_ROWS + 1)))
    check_export_size(rows)
    return [[r.created_at, r.actor_email, r.action, r.target_type, r.target_id, r.summary] for r in rows]


# =============================================================================
# Notifications (owner decision Q4) - emitted only while CA-10 is on
# =============================================================================
def load_for_decision(db: Session, model, row_id: int, actor: User):
    """Load a row that a decision will change. With CA-10 on, the row is
    locked (``SELECT ... FOR UPDATE``; no-op on SQLite) and re-read, so two
    concurrent identical decisions see each other and only the first one is a
    status change (one notification). With CA-10 off: the existing ``db.get``."""
    if not enabled_for(actor):
        return db.get(model, row_id)
    return db.scalar(
        select(model).where(model.id == row_id).with_for_update().execution_options(populate_existing=True)
    )


VERIFICATION_LINKS = {
    "skill": "/skills",
    "project": "/projects",
    "activity": "/eca",
    "internship": "/internships",
}


def notify_verification_decision(
    db: Session,
    reviewer: User,
    *,
    student_id: int,
    kind: str,
    item: str,
    previous_status,
    new_status,
    note: str | None,
) -> None:
    """Tell the student their portfolio item was verified / flagged. Only on a
    real status change (a repeated identical decision notifies nobody)."""
    if not enabled_for(reviewer):
        return
    prev = getattr(previous_status, "value", previous_status)
    new = getattr(new_status, "value", new_status)
    if prev == new or new not in (SkillStatus.verified.value, SkillStatus.flagged.value):
        return
    student = db.get(User, student_id)
    if student is None or student.tenant_id != reviewer.tenant_id:
        return
    word = "verified" if new == SkillStatus.verified.value else "flagged for review"
    notify(
        db,
        tenant_id=reviewer.tenant_id,
        user_id=student.id,
        type=NotificationType.verification_decision.value,
        title=f"Your {kind} '{item}' was {word}"[:200],
        body=(note or None),
        link=VERIFICATION_LINKS.get(kind),
        actor_id=reviewer.id,
    )


def leave_reviewer_ids(db: Session, tenant_id: int, section_id: int | None) -> list[int]:
    """Active teachers mapped to the request's section (CA-04 faculty mappings:
    section mapping or a section-specific subject). If nobody is mapped, the
    institute's active administrators, so a request is never silent."""
    ids: set[int] = set()
    if section_id is not None:
        ids |= set(
            db.scalars(
                select(FacultySectionAssignment.teacher_id).where(
                    FacultySectionAssignment.tenant_id == tenant_id,
                    FacultySectionAssignment.section_id == section_id,
                )
            )
        )
        ids |= set(
            db.scalars(
                select(FacultySubjectAssignment.teacher_id).where(
                    FacultySubjectAssignment.tenant_id == tenant_id,
                    FacultySubjectAssignment.section_id == section_id,
                )
            )
        )
    if ids:
        ids = set(
            db.scalars(
                select(User.id).where(
                    User.id.in_(list(ids)),
                    User.tenant_id == tenant_id,
                    User.role == UserRole.teacher,
                    User.is_active.is_(True),
                )
            )
        )
    if not ids:
        ids = set(
            db.scalars(
                select(User.id).where(
                    User.tenant_id == tenant_id, User.role == UserRole.admin, User.is_active.is_(True)
                )
            )
        )
    return sorted(ids)


def notify_leave_submitted(db: Session, student: User, req: LeaveRequest) -> None:
    if not enabled_for(student):
        return
    kind = "OD" if getattr(req.request_type, "value", req.request_type) == "od" else "leave"
    notify_many(
        db,
        tenant_id=student.tenant_id,
        user_ids=leave_reviewer_ids(db, student.tenant_id, req.section_id),
        type=NotificationType.leave_submitted.value,
        title=f"New {kind} request from {student.full_name}"[:200],
        body=f"{req.start_date} to {req.end_date}: {req.title}"[:500] if req.title else f"{req.start_date} to {req.end_date}",
        link="/leave",
        actor_id=student.id,
    )


def notify_leave_cancelled(db: Session, actor: User, req: LeaveRequest) -> None:
    """Staff (an admin or the staff member who raised a bulk OD) cancelled a
    student's request: tell the student. A student's own cancellation notifies
    nobody."""
    if not enabled_for(actor) or actor.id == req.student_id:
        return
    kind = "OD" if getattr(req.request_type, "value", req.request_type) == "od" else "leave"
    notify(
        db,
        tenant_id=actor.tenant_id,
        user_id=req.student_id,
        type=NotificationType.leave_cancelled.value,
        title=f"Your {kind} request ({req.start_date} to {req.end_date}) was cancelled by staff"[:200],
        link="/leave",
        actor_id=actor.id,
    )


def notify_registration_approved(db: Session, admin: User, user: User) -> None:
    if not enabled_for(admin) or user.tenant_id != admin.tenant_id:
        return
    notify(
        db,
        tenant_id=admin.tenant_id,
        user_id=user.id,
        type=NotificationType.registration_approved.value,
        title="Welcome! Your sign-up request was approved",
        body="Your account is active. Complete your profile to get started.",
        link="/dashboard",
        actor_id=admin.id,
    )
