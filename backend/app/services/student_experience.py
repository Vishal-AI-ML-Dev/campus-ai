"""CA-06 Student Experience & Lifecycle - read models and student-owned edits.

Everything here serves ONE authenticated student: every query is filtered by
the caller's ``tenant_id`` and ``id`` taken from the token (never from the
request), so another student's or another institute's rows are unreachable;
an id that is not the caller's own is a 404 with the same body as a missing
row. The feature is active only while ``enabled_for`` (flag on AND institute
listed); otherwise every /student route is a 404 and nothing else changes.

Data rules (CA-05 decisions kept):
* Assignment grades/feedback are visible as soon as they are graded.
* Subject results are visible only once ``published`` (drafts never leave).
* Nothing here recalculates or writes academic history; the only writes are
  the student's own profile fields and own, not-yet-verified portfolio rows.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.models import (
    AcademicTerm,
    AcademicYear,
    Application,
    Assignment,
    AttendanceRecord,
    AttendanceStatus,
    AuditLog,
    Batch,
    Department,
    Drive,
    ExtraCurricular,
    GradeEvent,
    InstituteProfile,
    Internship,
    LeaveRequest,
    LeaveStatus,
    Material,
    MaterialCategory,
    Notification,
    NotificationType,
    Offer,
    OfferStatus,
    PlacementApplicationEvent,
    Project,
    ProjectMember,
    Result,
    Section,
    Skill,
    SkillStatus,
    StudentEnrollment,
    StudentPlacementProfile,
    StudentProfile,
    Subject,
    Submission,
    SubmissionRevision,
    SubmissionStatus,
    Tenant,
    User,
    UserRole,
)
from app.models.student_experience import STUDENT_PROFILE_FIELDS
from app.routers.audit import record_audit
from app.services import classroom
from app.services.notifications import notify, notify_many

ATTENDANCE_THRESHOLD = 75.0  # same flag point as analytics.ATTENDANCE_FLAG_PCT
REMINDER_DUE_SOON_DAYS = 7
REMINDER_URGENT_HOURS = 72
NEW_FEEDBACK_DAYS = 7
OFFER_EXPIRY_WARN_DAYS = 7

ACADEMIC_TYPES = {
    NotificationType.submission_graded.value,
    NotificationType.results_published.value,
    NotificationType.announcement.value,
    NotificationType.leave_decision.value,
    NotificationType.doubt_answer.value,
    NotificationType.assignment_published.value,
    # CA-10 (only emitted while CA-10 is on).
    NotificationType.verification_decision.value,
    NotificationType.leave_cancelled.value,
}
PLACEMENT_TYPES = {
    NotificationType.application_status.value,
    NotificationType.drive_published.value,
    NotificationType.campaign_assigned.value,
    NotificationType.offer_extended.value,
    # CA-07 placement events (only emitted while CA-07 is on).
    NotificationType.interview_scheduled.value,
    NotificationType.interview_rescheduled.value,
    NotificationType.interview_cancelled.value,
    NotificationType.round_result.value,
    NotificationType.offer_expiring.value,
    NotificationType.offer_expired.value,
    NotificationType.offer_response.value,
    NotificationType.offer_revoked.value,
    NotificationType.offer_revocation_requested.value,
    NotificationType.offer_upgrade_approved.value,
    NotificationType.placement_confirmed.value,
}
NOTIFICATION_CATEGORIES = ("academic", "placement", "general")

INTERVIEW_SCHEDULE_NOTE = (
    "Interview rounds and schedules are not recorded in CampusAI yet "
    "(planned for CA-07 Placement & Recruitment Management)."
)
SUBJECT_ATTENDANCE_NOTE = (
    "Attendance is recorded once per day for your section, not per subject, "
    "so a subject-wise breakdown is not available."
)


# --- feature gate ---------------------------------------------------------------
def enabled_for_tenant(tenant_id: int | None) -> bool:
    """Fail closed: master switch on AND the institute explicitly listed."""
    if tenant_id is None or not settings.STUDENT_EXPERIENCE_ENABLED:
        return False
    return tenant_id in classroom._allowed_tenant_ids(settings.STUDENT_EXPERIENCE_TENANT_IDS)


def enabled_for(user: User | None) -> bool:
    return user is not None and enabled_for_tenant(user.tenant_id)


def require_student_experience(current_user: User = Depends(get_current_user)) -> User:
    """Router gate: 404 while the feature is off; students only while on."""
    if not enabled_for(current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    if current_user.role != UserRole.student:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action",
        )
    return current_user


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail=message)


now_utc = classroom.now_utc
aware = classroom.aware


def _status_value(s) -> str:
    return s.value if hasattr(s, "value") else str(s)


def _names(db: Session, tenant_id: int, ids) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.tenant_id == tenant_id, User.id.in_(ids))).all())


# --- CA-06.14/.15 notification emitters (flag-gated) ------------------------------
def notify_assignment_published(db: Session, actor: User, a: Assignment) -> None:
    """Tell the section's students about a newly visible assignment.

    Only while CA-06 is on for the institute; added to the caller's transaction.
    """
    if not enabled_for_tenant(a.tenant_id) or a.status != "published":
        return
    ids = list(db.scalars(classroom.section_students(db, a.tenant_id, a.section_id).with_only_columns(User.id)))
    if not ids:
        return
    due = aware(a.due_date)
    notify_many(
        db,
        tenant_id=a.tenant_id,
        user_ids=ids,
        type=NotificationType.assignment_published.value,
        title=f"New assignment: {a.title}",
        body=f"Due {due.strftime('%d %b %Y %H:%M UTC')}" if due else None,
        link="/dashboard/student?tab=assignments",
        actor_id=actor.id,
    )


def notify_offer_extended(db: Session, actor: User, offer: Offer, company_name: str | None) -> None:
    """Tell the student an offer was extended (CA-06.15). Flag-gated."""
    if not enabled_for_tenant(offer.tenant_id):
        return
    expiry = f" Respond by {offer.expires_on.isoformat()}." if offer.expires_on else ""
    notify(
        db,
        tenant_id=offer.tenant_id,
        user_id=offer.student_id,
        type=NotificationType.offer_extended.value,
        title=f"Offer received: {offer.role_title}" + (f" at {company_name}" if company_name else ""),
        body=("You have a new offer." + expiry),
        link="/dashboard/offers",
        actor_id=actor.id,
    )


# --- CA-06.1 profile ------------------------------------------------------------------
def get_editable_profile(db: Session, student: User) -> StudentProfile | None:
    return db.scalar(
        select(StudentProfile).where(
            StudentProfile.tenant_id == student.tenant_id, StudentProfile.student_id == student.id
        )
    )


def get_placement_record(db: Session, student: User) -> StudentPlacementProfile | None:
    return db.scalar(
        select(StudentPlacementProfile).where(
            StudentPlacementProfile.tenant_id == student.tenant_id,
            StudentPlacementProfile.student_id == student.id,
        )
    )


def update_profile(db: Session, student: User, data: dict) -> StudentProfile:
    """Upsert the caller's own editable fields; audit the changed field NAMES.

    Values (phone etc.) are personal data and are not copied into the audit log.
    """
    row = get_editable_profile(db, student)
    if row is None:
        row = StudentProfile(tenant_id=student.tenant_id, student_id=student.id)
        db.add(row)
    changed = []
    for field in STUDENT_PROFILE_FIELDS:
        if field in data and getattr(row, field) != data[field]:
            setattr(row, field, data[field])
            changed.append(field)
    if changed:
        row.updated_at = now_utc()
        record_audit(
            db,
            student,
            "student.profile_update",
            f"Student #{student.id} updated profile fields: {', '.join(changed)}",
            target_type="student_profile",
            target_id=student.id,
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Your profile was changed at the same time; reload and try again")
    db.refresh(row)
    return row


# --- CA-06.2 academic profile ------------------------------------------------------------
def current_enrollment(db: Session, student: User) -> StudentEnrollment | None:
    rows = list(
        db.scalars(
            select(StudentEnrollment)
            .where(StudentEnrollment.tenant_id == student.tenant_id, StudentEnrollment.student_id == student.id)
            .order_by(StudentEnrollment.id.desc())
        )
    )
    for r in rows:
        if r.status == "active":
            return r
    return rows[0] if rows else None


def academic_profile(db: Session, student: User) -> dict:
    tenant = db.get(Tenant, student.tenant_id)
    inst = db.scalar(select(InstituteProfile).where(InstituteProfile.tenant_id == student.tenant_id))
    unavailable: list[str] = []
    section = None
    if student.section_id is not None:
        section = db.scalar(
            select(Section).where(Section.id == student.section_id, Section.tenant_id == student.tenant_id)
        )
    department = None
    if section is not None:
        department = db.scalar(
            select(Department).where(Department.id == section.department_id, Department.tenant_id == student.tenant_id)
        )
    else:
        unavailable.append("section")
    if department is None:
        unavailable.append("department")
    batch = None
    if section is not None and section.batch_id is not None:
        batch = db.scalar(select(Batch).where(Batch.id == section.batch_id, Batch.tenant_id == student.tenant_id))
    enrollment = current_enrollment(db, student)
    if batch is None and enrollment is not None:
        batch = db.scalar(select(Batch).where(Batch.id == enrollment.batch_id, Batch.tenant_id == student.tenant_id))
    if batch is None:
        unavailable.append("batch")
    current_year = db.scalar(
        select(AcademicYear).where(AcademicYear.tenant_id == student.tenant_id, AcademicYear.is_current.is_(True))
    )
    if current_year is None:
        unavailable.append("current_academic_year")
    enrollment_out = None
    if enrollment is not None:
        year = db.scalar(
            select(AcademicYear).where(
                AcademicYear.id == enrollment.academic_year_id, AcademicYear.tenant_id == student.tenant_id
            )
        )
        term = None
        if enrollment.academic_term_id is not None:
            term = db.scalar(
                select(AcademicTerm).where(
                    AcademicTerm.id == enrollment.academic_term_id, AcademicTerm.tenant_id == student.tenant_id
                )
            )
        enrollment_out = {
            "academic_year": year.name if year else None,
            "academic_term": term.name if term else None,
            "year_of_study": enrollment.year_of_study,
            "semester_number": enrollment.semester_number,
            "status": enrollment.status,
            "started_on": enrollment.started_on,
        }
    else:
        unavailable.append("enrollment")

    subjects: list[Subject] = []
    basis = None
    semester = enrollment.semester_number if enrollment is not None else None
    if department is not None and semester is not None:
        subjects = list(
            db.scalars(
                select(Subject)
                .where(
                    Subject.tenant_id == student.tenant_id,
                    Subject.department_id == department.id,
                    Subject.semester == semester,
                    Subject.archived_at.is_(None),
                )
                .order_by(Subject.code)
            )
        )
        basis = f"Semester {semester} subjects of {department.name}"
    else:
        unavailable.append("subjects")

    if not student.is_active:
        academic_status = "inactive"
    elif enrollment is not None:
        academic_status = enrollment.status
    else:
        academic_status = "not_enrolled"

    return {
        "institute": tenant.name if tenant else "",
        "institute_code": inst.institute_code if inst else None,
        "department": {"id": department.id, "name": department.name} if department else None,
        "section": {"id": section.id, "name": section.name} if section else None,
        "section_year": section.year if section else None,
        "batch": (
            {
                "id": batch.id,
                "name": batch.name,
                "program": batch.program,
                "admission_year": batch.admission_year,
                "program_years": batch.program_years,
                "status": batch.status,
            }
            if batch
            else None
        ),
        "current_academic_year": current_year.name if current_year else None,
        "enrollment": enrollment_out,
        "academic_status": academic_status,
        "subjects": [
            {"id": s.id, "name": s.name, "code": s.code, "credits": s.credits, "semester": s.semester}
            for s in subjects
        ],
        "subjects_basis": basis,
        "unavailable": unavailable,
    }


# --- CA-06.4 progress (published results only) -------------------------------------------
def progress(db: Session, student: User) -> dict:
    rows = db.execute(
        select(Result, Subject)
        .join(Subject, Result.subject_id == Subject.id)
        .where(
            Result.tenant_id == student.tenant_id,
            Result.student_id == student.id,
            Result.status == "published",
        )
        .order_by(Subject.semester, Subject.code)
    ).all()
    by_sem: dict[int, list] = defaultdict(list)
    for r, s in rows:
        by_sem[s.semester].append((r, s))
    semesters = []
    total_points = 0.0
    total_credits = 0
    for sem in sorted(by_sem):
        points = credits = 0
        items = []
        for r, s in by_sem[sem]:
            points += r.grade_point * s.credits
            credits += s.credits
            items.append(
                {
                    "subject_id": s.id,
                    "subject_name": s.name,
                    "subject_code": s.code,
                    "credits": s.credits,
                    "marks_obtained": r.marks_obtained,
                    "max_marks": r.max_marks,
                    "percentage": round(r.marks_obtained / r.max_marks * 100, 2) if r.max_marks else 0.0,
                    "grade_point": r.grade_point,
                    "published_at": r.published_at,
                }
            )
        total_points += points
        total_credits += credits
        semesters.append(
            {"semester": sem, "sgpa": round(points / credits, 2) if credits else 0.0, "credits": credits, "results": items}
        )
    return {
        "cgpa": round(total_points / total_credits, 2) if total_credits else None,
        "total_credits": total_credits,
        "published_subjects": len(rows),
        "semesters": semesters,
        "note": "Only results published by your teachers are shown; drafts stay hidden until publication.",
    }


# --- CA-06.5 attendance ----------------------------------------------------------------------
def _condoning_ranges(db: Session, student: User) -> list[LeaveRequest]:
    from app.routers.attendance import _approved_ranges_for

    return _approved_ranges_for(db, [student.id]).get(student.id, [])


def _covered(ranges: list[LeaveRequest], day: date) -> bool:
    return any(r.start_date <= day <= r.end_date for r in ranges)


def attendance_stmt(student: User, date_from: date | None, date_to: date | None, status_filter: str | None):
    stmt = select(AttendanceRecord).where(
        AttendanceRecord.tenant_id == student.tenant_id, AttendanceRecord.student_id == student.id
    )
    if date_from is not None:
        stmt = stmt.where(AttendanceRecord.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(AttendanceRecord.date <= date_to)
    if status_filter:
        stmt = stmt.where(AttendanceRecord.status == AttendanceStatus(status_filter))
    return stmt.order_by(AttendanceRecord.date.desc(), AttendanceRecord.id.desc())


def attendance_days(db: Session, student: User, records: list[AttendanceRecord]) -> list[dict]:
    ranges = _condoning_ranges(db, student)
    sec_ids = {r.section_id for r in records}
    sections = (
        dict(db.execute(select(Section.id, Section.name).where(Section.tenant_id == student.tenant_id, Section.id.in_(sec_ids))).all())
        if sec_ids
        else {}
    )
    return [
        {
            "id": r.id,
            "date": r.date,
            "status": _status_value(r.status),
            "condoned": r.status == AttendanceStatus.absent and _covered(ranges, r.date),
            "section_name": sections.get(r.section_id),
        }
        for r in records
    ]


def attendance_overview(db: Session, student: User, date_from: date | None = None, date_to: date | None = None) -> dict:
    """Counts + percentage from actual records only (same condonation rule as
    GET /attendance/me/summary). ``percentage`` is None when nothing is recorded."""
    records = list(db.scalars(attendance_stmt(student, date_from, date_to, None)))
    ranges = _condoning_ranges(db, student)
    c = Counter()
    monthly: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        key = r.date.strftime("%Y-%m")
        if r.status == AttendanceStatus.absent and _covered(ranges, r.date):
            c["excused"] += 1
            monthly[key]["excused"] += 1
            continue
        s = _status_value(r.status)
        c[s] += 1
        monthly[key][s] += 1
    total = len(records)
    attended = c["present"] + c["late"]
    effective = total - c["excused"]
    months = []
    for key in sorted(monthly, reverse=True):
        m = monthly[key]
        eff = m["present"] + m["late"] + m["absent"]
        months.append(
            {
                "month": key,
                "present": m["present"],
                "late": m["late"],
                "absent": m["absent"],
                "excused": m["excused"],
                "percentage": round((m["present"] + m["late"]) / eff * 100, 2) if eff else None,
            }
        )
    return {
        "total": total,
        "present": c["present"],
        "late": c["late"],
        "absent": c["absent"],
        "excused": c["excused"],
        "percentage": round(attended / effective * 100, 2) if effective else None,
        "raw_percentage": round(attended / total * 100, 2) if total else None,
        "threshold": ATTENDANCE_THRESHOLD,
        "subject_wise_available": False,
        "subject_wise_note": SUBJECT_ATTENDANCE_NOTE,
        "monthly": months,
    }


# --- CA-06.6-.9 assignments ----------------------------------------------------------------
STATE_LABELS = {
    "upcoming": "Not submitted",
    "overdue": "Overdue - late submission still accepted",
    "missed": "Not submitted - closed",
    "submitted": "Submitted - awaiting review",
    "resubmission_open": "Resubmission allowed",
    "graded": "Graded",
    "closed": "Closed",
}
BUCKETS = ("all", "pending", "upcoming", "overdue", "submitted", "late", "graded", "closed")


@dataclass
class AssignmentRow:
    a: Assignment
    sub: Submission | None
    subject_name: str | None
    state: str
    accepting: bool


def _state(a: Assignment, sub: Submission | None, now: datetime) -> tuple[str, bool]:
    accepting, late, _reason = classroom.submission_window(a, now)
    if sub is not None:
        if sub.status == SubmissionStatus.graded:
            if sub.resubmission_allowed and accepting:
                return "resubmission_open", True
            return "graded", False
        return "submitted", False
    if a.status in ("closed", "archived"):
        return "closed", False
    if accepting:
        return ("overdue" if late else "upcoming"), True
    return "missed", False


def student_assignments(db: Session, student: User) -> list[AssignmentRow]:
    """Every non-draft assignment of the student's CURRENT section (as /assignments/me)."""
    if student.section_id is None:
        return []
    assignments = list(
        db.scalars(
            select(Assignment)
            .where(
                Assignment.tenant_id == student.tenant_id,
                Assignment.section_id == student.section_id,
                Assignment.status != "draft",
            )
            .order_by(Assignment.due_date.desc(), Assignment.id.desc())
        )
    )
    if not assignments:
        return []
    ids = [a.id for a in assignments]
    subs = {
        s.assignment_id: s
        for s in db.scalars(
            select(Submission).where(
                Submission.tenant_id == student.tenant_id,
                Submission.student_id == student.id,
                Submission.assignment_id.in_(ids),
            )
        )
    }
    subj_ids = {a.subject_id for a in assignments if a.subject_id}
    subjects = (
        dict(db.execute(select(Subject.id, Subject.name).where(Subject.tenant_id == student.tenant_id, Subject.id.in_(subj_ids))).all())
        if subj_ids
        else {}
    )
    now = now_utc()
    rows = []
    for a in assignments:
        sub = subs.get(a.id)
        state, accepting = _state(a, sub, now)
        rows.append(AssignmentRow(a, sub, subjects.get(a.subject_id), state, accepting))
    return rows


def in_bucket(row: AssignmentRow, bucket: str) -> bool:
    s = row.state
    if bucket == "all":
        return True
    if bucket == "pending":
        return s in ("upcoming", "overdue", "resubmission_open")
    if bucket == "upcoming":
        return s == "upcoming"
    if bucket == "overdue":
        return s == "overdue"
    if bucket == "submitted":
        return s == "submitted"
    if bucket == "late":
        return row.sub is not None and bool(row.sub.is_late)
    if bucket == "graded":
        return s in ("graded", "resubmission_open")
    if bucket == "closed":
        return s in ("closed", "missed")
    return False


def assignment_out(row: AssignmentRow) -> dict:
    a, sub = row.a, row.sub
    return {
        "id": a.id,
        "title": a.title,
        "description": a.description,
        "subject_id": a.subject_id,
        "subject_name": row.subject_name,
        "due_date": aware(a.due_date),
        "max_marks": a.max_marks,
        "assignment_status": a.status,
        "late_policy": a.late_policy,
        "late_until": aware(a.late_until),
        "state": row.state,
        "state_label": STATE_LABELS[row.state],
        "accepting": row.accepting,
        "submitted_at": aware(sub.submitted_at) if sub else None,
        "is_late": sub.is_late if sub else None,
        "revision_no": sub.revision_no if sub else None,
        "marks": sub.marks if sub and sub.status == SubmissionStatus.graded else None,
        "feedback": sub.feedback if sub and sub.status == SubmissionStatus.graded else None,
        "graded_at": aware(sub.graded_at) if sub else None,
        "resubmission_allowed": bool(sub.resubmission_allowed) if sub else False,
    }


def bucket_counts(rows: list[AssignmentRow]) -> dict[str, int]:
    return {b: sum(1 for r in rows if in_bucket(r, b)) for b in BUCKETS}


def grades_stmt(student: User):
    return (
        select(Submission, Assignment)
        .join(Assignment, Submission.assignment_id == Assignment.id)
        .where(
            Submission.tenant_id == student.tenant_id,
            Assignment.tenant_id == student.tenant_id,
            Submission.student_id == student.id,
            Submission.status == SubmissionStatus.graded,
        )
        .order_by(Submission.graded_at.desc(), Submission.id.desc())
    )


def grades_out(db: Session, student: User, rows) -> list[dict]:
    sub_ids = [s.id for s, _a in rows]
    if not sub_ids:
        return []
    events: dict[int, list[GradeEvent]] = defaultdict(list)
    for e in db.scalars(
        select(GradeEvent)
        .where(GradeEvent.tenant_id == student.tenant_id, GradeEvent.submission_id.in_(sub_ids))
        .order_by(GradeEvent.created_at, GradeEvent.id)
    ):
        events[e.submission_id].append(e)
    revisions: dict[int, list[SubmissionRevision]] = defaultdict(list)
    for r in db.scalars(
        select(SubmissionRevision)
        .where(SubmissionRevision.tenant_id == student.tenant_id, SubmissionRevision.submission_id.in_(sub_ids))
        .order_by(SubmissionRevision.revision_no)
    ):
        revisions[r.submission_id].append(r)
    subj_ids = {a.subject_id for _s, a in rows if a.subject_id}
    subjects = (
        dict(db.execute(select(Subject.id, Subject.name).where(Subject.tenant_id == student.tenant_id, Subject.id.in_(subj_ids))).all())
        if subj_ids
        else {}
    )
    out = []
    for s, a in rows:
        evs = events.get(s.id, [])
        out.append(
            {
                "submission_id": s.id,
                "assignment_id": a.id,
                "assignment_title": a.title,
                "subject_name": subjects.get(a.subject_id),
                "marks": s.marks,
                "max_marks": a.max_marks,
                "percentage": round((s.marks or 0) / a.max_marks * 100, 2) if a.max_marks else 0.0,
                "feedback": s.feedback,
                "graded_at": aware(s.graded_at),
                "submitted_at": aware(s.submitted_at),
                "is_late": s.is_late,
                "revision_no": s.revision_no,
                "corrected": any(e.kind == "correction" for e in evs),
                "history": [
                    {
                        "kind": e.kind,
                        "revision_no": e.revision_no,
                        "old_marks": e.old_marks,
                        "new_marks": e.new_marks,
                        "reason": e.reason,
                        "at": aware(e.created_at),
                    }
                    for e in evs
                ],
                "earlier_versions": [
                    {
                        "revision_no": r.revision_no,
                        "submitted_at": aware(r.submitted_at),
                        "is_late": r.is_late,
                        "marks": r.marks,
                        "feedback": r.feedback,
                        "graded_at": aware(r.graded_at),
                    }
                    for r in revisions.get(s.id, [])
                ],
            }
        )
    return out


# --- CA-06.10 reminders (computed on read; nothing is sent or stored) ----------------
def reminders(db: Session, student: User, rows: list[AssignmentRow] | None = None) -> list[dict]:
    """Deterministic in-app reminders from real deadlines (server clock, UTC).

    Nothing is scheduled or delivered (no scheduler / email provider exists), so
    there is nothing to duplicate: the same state always yields the same keys.
    """
    now = now_utc()
    rows = student_assignments(db, student) if rows is None else rows
    out: list[dict] = []
    for r in rows:
        due = aware(r.a.due_date)
        if r.state == "upcoming" and due - now <= timedelta(days=REMINDER_DUE_SOON_DAYS):
            urgent = due - now <= timedelta(hours=REMINDER_URGENT_HOURS)
            out.append(
                {
                    "key": f"assignment-due-{r.a.id}",
                    "kind": "assignment_due",
                    "severity": "warning" if urgent else "info",
                    "title": f"Due soon: {r.a.title}",
                    "detail": r.subject_name,
                    "due_at": due,
                    "link": "/dashboard/student?tab=assignments",
                }
            )
        elif r.state == "overdue":
            out.append(
                {
                    "key": f"assignment-overdue-{r.a.id}",
                    "kind": "assignment_overdue",
                    "severity": "danger",
                    "title": f"Overdue: {r.a.title}",
                    "detail": "The deadline has passed; a late submission is still accepted.",
                    "due_at": aware(r.a.late_until) or due,
                    "link": "/dashboard/student?tab=assignments",
                }
            )
        elif r.state == "resubmission_open":
            out.append(
                {
                    "key": f"assignment-resubmit-{r.a.id}",
                    "kind": "resubmission_allowed",
                    "severity": "info",
                    "title": f"Resubmission allowed: {r.a.title}",
                    "detail": "Your teacher allowed one resubmission.",
                    "due_at": due,
                    "link": "/dashboard/student?tab=assignments",
                }
            )
        if (
            r.sub is not None
            and r.sub.status == SubmissionStatus.graded
            and r.sub.graded_at is not None
            and now - aware(r.sub.graded_at) <= timedelta(days=NEW_FEEDBACK_DAYS)
        ):
            out.append(
                {
                    "key": f"feedback-{r.sub.id}-{r.sub.revision_no}",
                    "kind": "new_feedback",
                    "severity": "success",
                    "title": f"Graded: {r.a.title}",
                    "detail": f"{r.sub.marks:g} / {r.a.max_marks:g}",
                    "due_at": None,
                    "link": "/dashboard/student?tab=grades",
                }
            )
    today = now.date()
    for o in db.scalars(
        select(Offer).where(
            Offer.tenant_id == student.tenant_id,
            Offer.student_id == student.id,
            Offer.status == OfferStatus.extended,
            Offer.expires_on.is_not(None),
        )
    ):
        days = (o.expires_on - today).days
        if 0 <= days <= OFFER_EXPIRY_WARN_DAYS:
            out.append(
                {
                    "key": f"offer-expiry-{o.id}",
                    "kind": "offer_expiring",
                    "severity": "warning",
                    "title": f"Offer response due: {o.role_title}",
                    "detail": f"Respond by {o.expires_on.isoformat()}",
                    "due_at": datetime(o.expires_on.year, o.expires_on.month, o.expires_on.day, 23, 59, tzinfo=timezone.utc),
                    "link": "/dashboard/offers",
                }
            )
    att = attendance_overview(db, student)
    if att["percentage"] is not None and att["percentage"] < ATTENDANCE_THRESHOLD:
        out.append(
            {
                "key": "attendance-low",
                "kind": "attendance_low",
                "severity": "danger",
                "title": f"Attendance {att['percentage']:g}% is below {ATTENDANCE_THRESHOLD:g}%",
                "detail": "Based on the attendance recorded so far.",
                "due_at": None,
                "link": "/dashboard/student?tab=attendance",
            }
        )
    rank = {"danger": 0, "warning": 1, "info": 2, "success": 3}
    far = datetime.max.replace(tzinfo=timezone.utc)
    out.sort(key=lambda x: (rank.get(x["severity"], 9), x["due_at"] or far))
    return out


# --- CA-06.11 study materials (same rule as GET /materials/me: own current section) ---
def materials_stmt(student: User, q: str | None, category: str | None, subject_id: int | None):
    if student.section_id is None:
        return None
    stmt = select(Material).where(Material.tenant_id == student.tenant_id, Material.section_id == student.section_id)
    if subject_id is not None:
        stmt = stmt.where(Material.subject_id == subject_id)
    if category:
        stmt = stmt.where(Material.category == MaterialCategory(category))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Material.title).like(like) | func.lower(func.coalesce(Material.description, "")).like(like)
        )
    return stmt.order_by(Material.created_at.desc(), Material.id.desc())


def materials_out(db: Session, student: User, rows: list[Material]) -> list[dict]:
    subj_ids = {m.subject_id for m in rows if m.subject_id}
    subjects = (
        dict(db.execute(select(Subject.id, Subject.name).where(Subject.tenant_id == student.tenant_id, Subject.id.in_(subj_ids))).all())
        if subj_ids
        else {}
    )
    names = _names(db, student.tenant_id, [m.uploaded_by_id for m in rows])
    out = []
    for m in rows:
        link = m.link or None
        kind = None
        if link:
            kind = "url" if link.lower().startswith(("https://", "http://")) else "file"
        out.append(
            {
                "id": m.id,
                "title": m.title,
                "description": m.description,
                "content": m.content,
                "category": _status_value(m.category),
                "subject_id": m.subject_id,
                "subject_name": subjects.get(m.subject_id),
                "link": link,
                "link_kind": kind,
                "uploaded_by": names.get(m.uploaded_by_id),
                "created_at": m.created_at,
            }
        )
    return out


# --- CA-06.13 notifications ------------------------------------------------------------------
def notification_category(type_: str) -> str:
    if type_ in ACADEMIC_TYPES:
        return "academic"
    if type_ in PLACEMENT_TYPES:
        return "placement"
    return "general"


def notifications_stmt(student: User, category: str | None, unread_only: bool):
    stmt = select(Notification).where(Notification.tenant_id == student.tenant_id, Notification.user_id == student.id)
    if category == "academic":
        stmt = stmt.where(Notification.type.in_(sorted(ACADEMIC_TYPES)))
    elif category == "placement":
        stmt = stmt.where(Notification.type.in_(sorted(PLACEMENT_TYPES)))
    elif category == "general":
        stmt = stmt.where(Notification.type.not_in(sorted(ACADEMIC_TYPES | PLACEMENT_TYPES)))
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    return stmt.order_by(Notification.created_at.desc(), Notification.id.desc())


def notification_out(n: Notification) -> dict:
    return {
        "id": n.id,
        "type": n.type,
        "category": notification_category(n.type),
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "is_read": n.is_read,
        "created_at": n.created_at,
    }


# --- CA-06.17 leave history ------------------------------------------------------------------
def leave_history(db: Session, student: User, request_id: int) -> list[dict]:
    req = db.scalar(
        select(LeaveRequest).where(
            LeaveRequest.id == request_id,
            LeaveRequest.tenant_id == student.tenant_id,
            LeaveRequest.student_id == student.id,
        )
    )
    if req is None:
        raise not_found("Request")
    names = _names(db, student.tenant_id, [req.applied_by_id, req.reviewed_by_id])
    by_self = req.applied_by_id in (None, student.id)
    events = [
        {
            "kind": "submitted",
            "at": req.created_at,
            "by": "You" if by_self else (names.get(req.applied_by_id) or "Staff"),
            "note": req.reason,
        }
    ]
    audits = list(
        db.scalars(
            select(AuditLog)
            .where(
                AuditLog.tenant_id == student.tenant_id,
                AuditLog.target_type == "leave_request",
                AuditLog.target_id == str(req.id),
                AuditLog.action.in_(["leave.approved", "leave.rejected"]),
            )
            .order_by(AuditLog.created_at, AuditLog.id)
        )
    )
    if audits:
        anames = _names(db, student.tenant_id, [a.actor_id for a in audits])
        for i, a in enumerate(audits):
            last = i == len(audits) - 1
            events.append(
                {
                    "kind": a.action.split(".", 1)[1],
                    "at": a.created_at,
                    "by": anames.get(a.actor_id) or "Staff",
                    # Only the latest decision's note is stored on the request.
                    "note": req.review_note if last else None,
                }
            )
    elif req.status in (LeaveStatus.approved, LeaveStatus.rejected):
        events.append(
            {
                "kind": req.status.value,
                "at": req.reviewed_at,
                "by": names.get(req.reviewed_by_id) or "Staff",
                "note": req.review_note,
            }
        )
    if req.status == LeaveStatus.cancelled:
        events.append({"kind": "cancelled", "at": req.updated_at, "by": "You", "note": None})
    return events


# --- CA-06.18-.21 portfolio edits --------------------------------------------------------
def _decided(row) -> bool:
    return row.status != SkillStatus.pending or row.reviewed_at is not None


def _reopen_for_review(db: Session, student: User, row, kind: str, label: str) -> None:
    """Edit of a flagged (or reviewed) record: back to pending, previous review kept in audit."""
    record_audit(
        db,
        student,
        f"portfolio.{kind}_resubmit",
        (
            f"Student #{student.id} edited {kind} #{row.id} '{label}' after review; "
            f"previous status {_status_value(row.status)}, reviewer #{row.reviewed_by_id}, "
            f"reviewed {aware(row.reviewed_at).isoformat() if row.reviewed_at else '-'}, "
            f"note: {row.review_note or '-'}; returned to pending"
        ),
        target_type=kind,
        target_id=row.id,
    )
    row.status = SkillStatus.pending
    row.reviewed_by_id = None
    row.review_note = None
    row.reviewed_at = None


def _apply(row, data: dict) -> list[str]:
    changed = []
    for k, v in data.items():
        if getattr(row, k) != v:
            setattr(row, k, v)
            changed.append(k)
    return changed


def _commit_edit(db: Session, duplicate_message: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(duplicate_message)


def _locked_row(db: Session, model, owner_col, student: User, row_id: int):
    return db.scalar(
        select(model)
        .where(model.id == row_id, model.tenant_id == student.tenant_id, owner_col == student.id)
        .with_for_update()
    )


def edit_owned(db: Session, student: User, kind: str, model, owner_col, row_id: int, data: dict, label_attr: str, dup_msg: str):
    row = _locked_row(db, model, owner_col, student, row_id)
    if row is None:
        raise not_found(kind.capitalize())
    if row.status == SkillStatus.verified:
        raise conflict("A verified record is locked; ask your teacher if it needs a change")
    if not data:
        return row
    if kind == "internship":
        start = data.get("start_date", row.start_date)
        end = data.get("end_date", row.end_date)
        if start is not None and end is not None and end < start:
            raise unprocessable("end_date cannot be before start_date")
        if data.get("is_ongoing"):
            data["end_date"] = None
    reopen = _decided(row)
    changed = _apply(row, data)
    if not changed:
        return row
    if hasattr(row, "ai_score"):
        row.ai_score = None  # the evidence changed: an old automatic score no longer applies
    if reopen:
        _reopen_for_review(db, student, row, kind, getattr(row, label_attr))
    else:
        record_audit(
            db, student, f"portfolio.{kind}_edit",
            f"Student #{student.id} edited {kind} #{row.id} ({', '.join(changed)})", target_type=kind, target_id=row.id,
        )
    _commit_edit(db, dup_msg)
    db.refresh(row)
    return row


def edit_project(db: Session, student: User, project_id: int, data: dict) -> Project:
    project = db.scalar(
        select(Project)
        .where(Project.id == project_id, Project.tenant_id == student.tenant_id)
        .with_for_update()
    )
    if project is None:
        raise not_found("Project")
    members = list(
        db.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id, ProjectMember.tenant_id == student.tenant_id
            )
        )
    )
    if project.owner_id != student.id:
        if any(m.student_id == student.id for m in members):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the project owner can edit it")
        raise not_found("Project")
    if any(m.status == SkillStatus.verified for m in members):
        raise conflict("A project with a verified contribution is locked; ask your teacher if it needs a change")
    if not data:
        return project
    changed = _apply(project, data)
    if not changed:
        return project
    for m in members:
        if _decided(m):
            _reopen_for_review(db, student, m, "project_member", project.title)
        m.ai_score = None
    record_audit(
        db, student, "portfolio.project_edit",
        f"Student #{student.id} edited project #{project.id} ({', '.join(changed)})", target_type="project", target_id=project.id,
    )
    _commit_edit(db, "Could not save the project")
    db.refresh(project)
    return project


# --- CA-06.22 portfolio view ----------------------------------------------------------------
def _item(kind, row, title, subtitle, description, evidence, names, **extra) -> dict:
    st = _status_value(row.status)
    return {
        "kind": kind,
        "id": row.id,
        "title": title,
        "subtitle": subtitle,
        "description": description,
        "evidence_url": evidence,
        "status": st,
        "verified": st == SkillStatus.verified.value,
        "reviewed_at": aware(row.reviewed_at),
        "reviewer_name": names.get(row.reviewed_by_id),
        "review_note": row.review_note,
        "editable": st != SkillStatus.verified.value,
        "created_at": getattr(row, "created_at", None),
        **extra,
    }


def portfolio(db: Session, student: User) -> dict:
    t, sid = student.tenant_id, student.id
    skills = list(db.scalars(select(Skill).where(Skill.tenant_id == t, Skill.student_id == sid).order_by(Skill.name)))
    ecas = list(
        db.scalars(select(ExtraCurricular).where(ExtraCurricular.tenant_id == t, ExtraCurricular.student_id == sid).order_by(ExtraCurricular.created_at.desc()))
    )
    interns = list(
        db.scalars(select(Internship).where(Internship.tenant_id == t, Internship.student_id == sid).order_by(Internship.start_date.desc().nulls_last(), Internship.id.desc()))
    )
    proj_rows = db.execute(
        select(ProjectMember, Project)
        .join(Project, ProjectMember.project_id == Project.id)
        .where(ProjectMember.tenant_id == t, Project.tenant_id == t, ProjectMember.student_id == sid)
        .order_by(Project.created_at.desc())
    ).all()
    project_ids = [p.id for _m, p in proj_rows]
    locked_projects = set()
    if project_ids:
        locked_projects = set(
            db.scalars(
                select(ProjectMember.project_id).where(
                    ProjectMember.tenant_id == t,
                    ProjectMember.project_id.in_(project_ids),
                    ProjectMember.status == SkillStatus.verified,
                )
            )
        )
    reviewer_ids = [r.reviewed_by_id for r in [*skills, *ecas, *interns]] + [m.reviewed_by_id for m, _p in proj_rows]
    names = _names(db, t, reviewer_ids)
    out = {
        "skills": [
            _item("skill", s, s.name, None, s.evidence_note, s.evidence_url, names,
                  fields={"name": s.name, "evidence_url": s.evidence_url, "evidence_note": s.evidence_note})
            for s in skills
        ],
        "activities": [
            _item("activity", e, e.title, " · ".join(x for x in [_status_value(e.category).replace("_", " ").title(), e.organization] if x), e.description, e.evidence_url, names,
                  fields={"title": e.title, "category": _status_value(e.category), "organization": e.organization,
                          "description": e.description, "evidence_url": e.evidence_url})
            for e in ecas
        ],
        "internships": [
            _item(
                "internship", i, f"{i.role_title} - {i.organization}",
                " · ".join(x for x in [_status_value(i.internship_type).replace("_", " ").title(), i.mode, i.location] if x),
                i.description, i.certificate_url, names, start_date=i.start_date, end_date=i.end_date,
                fields={"organization": i.organization, "role_title": i.role_title, "location": i.location,
                        "description": i.description, "certificate_url": i.certificate_url,
                        "start_date": i.start_date.isoformat() if i.start_date else None,
                        "end_date": i.end_date.isoformat() if i.end_date else None, "is_ongoing": bool(i.is_ongoing)},
            )
            for i in interns
        ],
        "projects": [],
    }
    for m, p in proj_rows:
        item = _item(
            "project", m, p.title, p.tech_stack, p.description, p.repo_url or p.demo_url, names,
            fields={"title": p.title, "tech_stack": p.tech_stack, "description": p.description,
                    "repo_url": p.repo_url, "demo_url": p.demo_url},
        )
        item["id"] = p.id
        item["editable"] = p.owner_id == sid and p.id not in locked_projects
        if m.contribution:
            item["subtitle"] = " · ".join(x for x in [p.tech_stack, f"Contribution: {m.contribution}"] if x)
        out["projects"].append(item)
    counts = {}
    for key in ("skills", "projects", "activities", "internships"):
        c = Counter(i["status"] for i in out[key])
        counts[key] = {"verified": c["verified"], "pending": c["pending"], "flagged": c["flagged"]}
    prog = progress(db, student)
    att = attendance_overview(db, student)
    out["counts"] = counts
    out["academic"] = {
        "cgpa": prog["cgpa"],
        "published_subjects": prog["published_subjects"],
        "total_credits": prog["total_credits"],
        "attendance_percentage": att["percentage"],
    }
    profile = get_editable_profile(db, student)
    checks = {
        "contact_details": bool(profile and profile.phone),
        "headline_or_bio": bool(profile and (profile.headline or profile.bio)),
        "verified_skill": counts["skills"]["verified"] > 0,
        "verified_project": counts["projects"]["verified"] > 0,
        "activity_or_internship": (counts["activities"]["verified"] + counts["internships"]["verified"]) > 0,
        "published_results": prog["published_subjects"] > 0,
    }
    out["completion"] = {
        "checks": checks,
        "done": sum(1 for v in checks.values() if v),
        "total": len(checks),
    }
    return out


# --- CA-06.23 / .24 placement tracker -------------------------------------------------------
def _offer_brief(o: Offer, company: str, today: date) -> dict:
    return {
        "id": o.id,
        "role_title": o.role_title,
        "company_name": company,
        "package_lpa": o.package_lpa,
        "location": o.location,
        "joining_date": o.joining_date,
        "expires_on": o.expires_on,
        "status": _status_value(o.status),
        # Display only: expiry is not enforced (CA-07), the offer stays as recorded.
        "expired": o.status == OfferStatus.extended and o.expires_on is not None and o.expires_on < today,
        "responded_at": o.responded_at,
        "student_response_note": o.student_response_note,
        "created_at": o.created_at,
    }


def placement_tracker(db: Session, student: User) -> dict:
    t = student.tenant_id
    rows = db.execute(
        select(Application, Drive)
        .join(Drive, Application.drive_id == Drive.id)
        .where(Application.tenant_id == t, Drive.tenant_id == t, Application.student_id == student.id)
        .order_by(Application.created_at.desc(), Application.id.desc())
    ).all()
    app_ids = [a.id for a, _d in rows]
    events: dict[int, list] = defaultdict(list)
    offers_by_app: dict[int, Offer] = {}
    if app_ids:
        for e in db.scalars(
            select(PlacementApplicationEvent)
            .where(PlacementApplicationEvent.tenant_id == t, PlacementApplicationEvent.application_id.in_(app_ids))
            .order_by(PlacementApplicationEvent.created_at, PlacementApplicationEvent.id)
        ):
            events[e.application_id].append(e)
    offers = list(
        db.scalars(
            select(Offer).where(Offer.tenant_id == t, Offer.student_id == student.id).order_by(Offer.created_at.desc())
        )
    )
    for o in offers:
        offers_by_app[o.application_id] = o
    drive_names = {d.id: d.company_name for _a, d in rows}
    missing = {o.drive_id for o in offers} - set(drive_names)
    if missing:
        drive_names.update(dict(db.execute(select(Drive.id, Drive.company_name).where(Drive.tenant_id == t, Drive.id.in_(missing))).all()))
    today = now_utc().date()
    applications = []
    for a, d in rows:
        offer = offers_by_app.get(a.id)
        applications.append(
            {
                "id": a.id,
                "drive_id": d.id,
                "company_name": d.company_name,
                "role_title": d.role_title,
                "package_lpa": d.package_lpa,
                "location": d.location,
                "status": _status_value(a.status),
                "note": a.note,
                "applied_at": a.created_at,
                "decided_at": a.decided_at,
                "history": [
                    {"from_status": e.from_status, "to_status": e.to_status, "actor_role": e.actor_role, "note": e.note, "at": e.created_at}
                    for e in events.get(a.id, [])
                ],
                "offer": _offer_brief(offer, d.company_name, today) if offer else None,
            }
        )
    offer_out = [_offer_brief(o, drive_names.get(o.drive_id, ""), today) for o in offers if o.status != OfferStatus.withdrawn]
    accepted = [o for o in offer_out if o["status"] == OfferStatus.accepted.value]
    record = get_placement_record(db, student)
    return {
        "placement_status": record.placement_status if record else None,
        "applications": applications,
        "offers": offer_out,
        "final_placement": accepted[0] if accepted else None,
        "counts": dict(Counter(x["status"] for x in applications)),
        "interview_schedule_available": False,
        "interview_schedule_note": INTERVIEW_SCHEDULE_NOTE,
    }


# --- CA-06.3 dashboard ------------------------------------------------------------------------
def dashboard(db: Session, student: User) -> dict:
    rows = student_assignments(db, student)
    now = now_utc()
    upcoming = sorted(
        (r for r in rows if r.state in ("upcoming", "overdue", "resubmission_open")),
        key=lambda r: aware(r.a.due_date),
    )
    graded = db.execute(grades_stmt(student).limit(5)).all()
    att = attendance_overview(db, student)
    prog = progress(db, student)
    prof = academic_profile(db, student)
    leave = Counter(
        _status_value(s)
        for s in db.scalars(
            select(LeaveRequest.status).where(LeaveRequest.tenant_id == student.tenant_id, LeaveRequest.student_id == student.id)
        )
    )
    latest_leave = db.scalar(
        select(LeaveRequest)
        .where(LeaveRequest.tenant_id == student.tenant_id, LeaveRequest.student_id == student.id)
        .order_by(LeaveRequest.created_at.desc(), LeaveRequest.id.desc())
        .limit(1)
    )
    placement = placement_tracker(db, student)
    port = portfolio(db, student)
    unread = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.tenant_id == student.tenant_id, Notification.user_id == student.id, Notification.is_read.is_(False))
    ) or 0
    important = list(
        db.scalars(
            notifications_stmt(student, None, True).limit(5)
        )
    )
    from app.routers.announcements import visible_announcements_stmt  # local: avoid an import cycle

    announcements = list(db.scalars(visible_announcements_stmt(student).limit(3)))
    return {
        "generated_at": now,
        "academic": {
            "department": (prof["department"] or {}).get("name"),
            "section": (prof["section"] or {}).get("name"),
            "semester": (prof["enrollment"] or {}).get("semester_number"),
            "academic_status": prof["academic_status"],
            "subjects": len(prof["subjects"]),
            "cgpa": prog["cgpa"],
            "published_subjects": prog["published_subjects"],
        },
        "attendance": {k: att[k] for k in ("total", "present", "late", "absent", "excused", "percentage", "threshold")},
        "assignments": {
            "counts": bucket_counts(rows),
            "upcoming": [assignment_out(r) for r in upcoming[:5]],
        },
        "recent_grades": grades_out(db, student, graded),
        "reminders": reminders(db, student, rows)[:6],
        "announcements": [
            {"id": a.id, "title": a.title, "body": a.body, "created_at": a.created_at, "section_only": a.section_id is not None}
            for a in announcements
        ],
        "notifications": {"unread": int(unread), "latest_unread": [notification_out(n) for n in important]},
        "leave": {
            "pending": leave.get("pending", 0),
            "approved": leave.get("approved", 0),
            "rejected": leave.get("rejected", 0),
            "latest": (
                {
                    "id": latest_leave.id,
                    "title": latest_leave.title,
                    "type": _status_value(latest_leave.request_type),
                    "status": _status_value(latest_leave.status),
                    "start_date": latest_leave.start_date,
                    "end_date": latest_leave.end_date,
                }
                if latest_leave
                else None
            ),
        },
        "placement": {
            "status": placement["placement_status"],
            "counts": placement["counts"],
            "applications": len(placement["applications"]),
            "open_offers": sum(1 for o in placement["offers"] if o["status"] == "extended" and not o["expired"]),
            "final_placement": placement["final_placement"],
        },
        "portfolio": {"counts": port["counts"], "completion": port["completion"]},
    }

