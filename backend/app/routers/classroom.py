"""CA-05 Teaching & Classroom Management (/classroom).

Gate: every route is a 404 unless TEACHING_CLASSROOM_ENABLED is on AND the
caller's institute is in TEACHING_CLASSROOM_TENANT_IDS. Router dependencies set
the Postgres tenant GUC (RLS) first.

Staff routes (teacher / institute admin) are restricted to the caller's
classroom scope (``services.classroom``): a teacher reaches only sections and
subjects the CA-04 faculty mappings give them; anything else is a 404 with the
same body as a missing row. Student routes (``/classroom/my/...``) only ever
read or write the caller's own work.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date as date_type
from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

import storage
from app.core.config import settings
from app.core.db import get_db
from app.core.security import apply_tenant_guc, require_roles
from app.models import (
    Announcement,
    Assignment,
    AttendanceCorrection,
    AttendanceRecord,
    AttendanceStatus,
    Department,
    FacultySectionAssignment,
    GradeEvent,
    LeaveRequest,
    LeaveStatus,
    NotificationType,
    Result,
    ResultEvent,
    Section,
    Subject,
    Submission,
    SubmissionAttachment,
    SubmissionRevision,
    SubmissionStatus,
    TimetableEntry,
    User,
    UserRole,
)
from app.routers.audit import record_audit
from app.schemas.classroom import (
    ActivityOut,
    AssignmentReportRow,
    AttachmentOut,
    AttendanceCorrectIn,
    AttendanceCorrectionOut,
    AttendanceCorrectOut,
    AttendanceReportRow,
    AttendanceSheetOut,
    ClassOut,
    ClassroomAssignmentCreate,
    ClassroomAssignmentOut,
    ClassroomAssignmentUpdate,
    ClassroomResultOut,
    DeadlineOut,
    DownloadOut,
    GradeCorrectIn,
    GradeEventOut,
    GradeIn,
    GradingQueueRow,
    MyAssignmentOut,
    MySubmissionOut,
    PublishOut,
    ReopenIn,
    ResubmissionIn,
    ResultCorrectIn,
    ResultDraftIn,
    ResultEventOut,
    ResultPublishIn,
    ResultRowOut,
    ResultsReportOut,
    RevisionOut,
    RosterStudentOut,
    SectionAnnouncementCreate,
    SectionAnnouncementOut,
    SectionAnnouncementUpdate,
    SheetRowOut,
    SubjectRef,
    SubmissionDetailOut,
    SubmissionRowOut,
    TimetableSlotOut,
    WorkspaceOut,
)
from app.services import classroom as svc
from app.services.classroom import conflict, not_found, unprocessable
from app.services.notifications import notify_many
from app.services import student_experience
from pagination import Pagination, count_query, paginate, pagination_params

router = APIRouter(
    prefix="/classroom",
    tags=["classroom"],
    dependencies=[Depends(apply_tenant_guc), Depends(svc.require_classroom_enabled)],
)

staff_only = require_roles(UserRole.teacher, UserRole.admin)
student_only = require_roles(UserRole.student)

# A section sheet / workspace never loads more than this many students at once.
_SHEET_CAP = 1000


# --- helpers ------------------------------------------------------------------------
def _names(db: Session, ids, model=User, attr: str = "full_name") -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    col = getattr(model, attr)
    return {i: n for i, n in db.execute(select(model.id, col).where(model.id.in_(ids)))}


def _roster_counts(db: Session, tenant_id: int, section_ids) -> dict[int, int]:
    ids = set(section_ids)
    if not ids:
        return {}
    return {
        sid: n
        for sid, n in db.execute(
            select(User.section_id, func.count())
            .where(
                User.tenant_id == tenant_id,
                User.role == UserRole.student,
                User.is_active.is_(True),
                User.approval_pending.is_(False),
                User.section_id.in_(ids),
            )
            .group_by(User.section_id)
        )
    }


def _submission_counts(db: Session, assignment_ids) -> dict[int, dict[str, int]]:
    ids = set(assignment_ids)
    out: dict[int, dict[str, int]] = defaultdict(lambda: {"submitted": 0, "late": 0, "graded": 0, "awaiting": 0})
    if not ids:
        return out
    for aid, st, late, n in db.execute(
        select(Submission.assignment_id, Submission.status, Submission.is_late, func.count())
        .where(Submission.assignment_id.in_(ids))
        .group_by(Submission.assignment_id, Submission.status, Submission.is_late)
    ):
        c = out[aid]
        c["submitted"] += n
        if late:
            c["late"] += n
        if st == SubmissionStatus.graded:
            c["graded"] += n
        else:
            c["awaiting"] += n
    return out


def _assignment_out(db: Session, rows: list[Assignment]) -> list[ClassroomAssignmentOut]:
    secs = _names(db, {a.section_id for a in rows}, Section, "name")
    subj = _names(db, {a.subject_id for a in rows}, Subject, "code")
    counts = _submission_counts(db, [a.id for a in rows])
    roster = _roster_counts(db, rows[0].tenant_id, {a.section_id for a in rows}) if rows else {}
    out = []
    for a in rows:
        c = counts[a.id]
        accepting, _, _ = svc.submission_window(a)
        out.append(
            ClassroomAssignmentOut(
                id=a.id,
                section_id=a.section_id,
                section_name=secs.get(a.section_id),
                subject_id=a.subject_id,
                subject_code=subj.get(a.subject_id),
                title=a.title,
                description=a.description,
                due_date=svc.aware(a.due_date),
                max_marks=a.max_marks,
                status=a.status,
                late_policy=a.late_policy,
                late_until=svc.aware(a.late_until),
                published_at=a.published_at,
                closed_at=a.closed_at,
                archived_at=a.archived_at,
                created_by_id=a.created_by_id,
                created_at=a.created_at,
                updated_at=a.updated_at,
                accepting_submissions=accepting,
                roster=roster.get(a.section_id, 0),
                submitted=c["submitted"],
                late=c["late"],
                graded=c["graded"],
                awaiting_grading=c["awaiting"],
            )
        )
    return out


def _audit(db: Session, actor: User, action: str, summary: str, target_type: str, target_id: int) -> None:
    record_audit(db, actor, action=action, summary=summary, target_type=target_type, target_id=target_id)


def _correction_out(c: AttendanceCorrection, names: dict[int, str], rec: AttendanceRecord | None = None) -> AttendanceCorrectionOut:
    return AttendanceCorrectionOut(
        id=c.id,
        attendance_record_id=c.attendance_record_id,
        student_id=rec.student_id if rec else None,
        date=rec.date if rec else None,
        old_status=c.old_status,
        new_status=c.new_status,
        reason=c.reason,
        corrected_by_id=c.corrected_by_id,
        corrected_by_name=names.get(c.corrected_by_id),
        corrected_at=c.corrected_at,
    )


# --- CA-05.2 workspace ------------------------------------------------------------------
def _classes(db: Session, user: User, scope: svc.Scope, cap: int = 200) -> list[ClassOut]:
    stmt = select(Section).where(Section.tenant_id == user.tenant_id, Section.archived_at.is_(None))
    allowed = svc.section_ids_filter(scope)
    if allowed is not None:
        stmt = stmt.where(Section.id.in_(allowed or {0}))
    sections = list(db.scalars(stmt.order_by(Section.department_id, Section.year, Section.name).limit(cap)))
    if not sections:
        return []
    depts = _names(db, {s.department_id for s in sections}, Department, "name")
    counts = _roster_counts(db, user.tenant_id, {s.id for s in sections})
    class_teacher = set(
        db.scalars(
            select(FacultySectionAssignment.section_id).where(
                FacultySectionAssignment.tenant_id == user.tenant_id,
                FacultySectionAssignment.teacher_id == user.id,
                FacultySectionAssignment.is_class_teacher.is_(True),
            )
        )
    )
    subjects: dict[int, Subject] = {}
    if not scope.all_sections and scope.subject_ids:
        subjects = {
            s.id: s
            for s in db.scalars(
                select(Subject).where(Subject.tenant_id == user.tenant_id, Subject.id.in_(scope.subject_ids))
            )
        }
    out = []
    for sec in sections:
        refs = [
            SubjectRef(id=s.id, code=s.code, name=s.name)
            for s in sorted(subjects.values(), key=lambda x: x.code)
            if s.department_id == sec.department_id and scope.has_subject_in_section(s.id, sec.id)
        ]
        out.append(
            ClassOut(
                section_id=sec.id,
                section_name=sec.name,
                year=sec.year,
                department_id=sec.department_id,
                department_name=depts.get(sec.department_id),
                is_class_teacher=sec.id in class_teacher,
                student_count=counts.get(sec.id, 0),
                subjects=refs,
            )
        )
    return out


@router.get("/workspace", response_model=WorkspaceOut)
def workspace(
    day_of_week: int | None = Query(default=None, ge=0, le=6, description="Viewer's local weekday (0=Mon)"),
    on_date: date_type | None = Query(default=None, description="Viewer's local date for 'today'"),
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
) -> WorkspaceOut:
    """The teacher's daily workspace, scoped to their assigned classes."""
    scope = svc.scope_for(db, user)
    classes = _classes(db, user, scope)
    section_ids = {c.section_id for c in classes}
    visible = svc.assignment_visible(scope)
    today = on_date or svc.today()
    weekday = day_of_week if day_of_week is not None else today.weekday()
    now = svc.now_utc()

    active = db.scalar(
        select(func.count()).select_from(Assignment).where(
            Assignment.tenant_id == user.tenant_id, Assignment.status == "published", visible
        )
    ) or 0
    pending = db.scalar(
        select(func.count())
        .select_from(Submission)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(
            Assignment.tenant_id == user.tenant_id,
            Assignment.status != "archived",
            Submission.status == SubmissionStatus.submitted,
            visible,
        )
    ) or 0
    leave_stmt = select(func.count()).select_from(LeaveRequest).where(
        LeaveRequest.tenant_id == user.tenant_id, LeaveRequest.status == LeaveStatus.pending
    )
    if not scope.all_sections:
        leave_stmt = leave_stmt.where(LeaveRequest.section_id.in_(scope.section_ids or {0}))
    pending_leave = db.scalar(leave_stmt) or 0
    marked_sections = set(
        db.scalars(
            select(AttendanceRecord.section_id)
            .where(
                AttendanceRecord.tenant_id == user.tenant_id,
                AttendanceRecord.date == today,
                AttendanceRecord.section_id.in_(section_ids or {0}),
            )
            .distinct()
        )
    )

    slots = list(
        db.scalars(
            select(TimetableEntry)
            .where(
                TimetableEntry.tenant_id == user.tenant_id,
                TimetableEntry.teacher_id == user.id,
                TimetableEntry.day_of_week == weekday,
            )
            .order_by(TimetableEntry.start_time)
            .limit(20)
        )
    )
    sec_names = _names(db, {s.section_id for s in slots}, Section, "name")
    subj_codes = _names(db, {s.subject_id for s in slots}, Subject, "code")
    todays = [
        TimetableSlotOut(
            id=s.id,
            section_id=s.section_id,
            section_name=sec_names.get(s.section_id),
            subject_id=s.subject_id,
            subject_code=subj_codes.get(s.subject_id),
            day_of_week=s.day_of_week,
            start_time=s.start_time.strftime("%H:%M"),
            end_time=s.end_time.strftime("%H:%M"),
            room=s.room,
        )
        for s in slots
    ]

    upcoming = list(
        db.scalars(
            select(Assignment)
            .where(
                Assignment.tenant_id == user.tenant_id,
                Assignment.status == "published",
                Assignment.due_date >= now,
                Assignment.due_date <= now + timedelta(days=7),
                visible,
            )
            .order_by(Assignment.due_date)
            .limit(10)
        )
    )
    counts = _submission_counts(db, [a.id for a in upcoming])
    roster = _roster_counts(db, user.tenant_id, {a.section_id for a in upcoming})
    deadlines = [
        DeadlineOut(
            assignment_id=a.id,
            title=a.title,
            section_id=a.section_id,
            due_date=svc.aware(a.due_date),
            submitted=counts[a.id]["submitted"],
            roster=roster.get(a.section_id, 0),
        )
        for a in upcoming
    ]

    recent = db.execute(
        select(Submission, Assignment.title)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(Assignment.tenant_id == user.tenant_id, visible)
        .order_by(Submission.submitted_at.desc())
        .limit(10)
    ).all()
    who = _names(db, {s.student_id for s, _ in recent})
    activity = [
        ActivityOut(
            kind="graded" if s.status == SubmissionStatus.graded else ("late_submission" if s.is_late else "submission"),
            at=s.graded_at if s.status == SubmissionStatus.graded and s.graded_at else s.submitted_at,
            summary=f"{who.get(s.student_id, 'A student')} - {title}",
            assignment_id=s.assignment_id,
            submission_id=s.id,
        )
        for s, title in recent
    ]

    return WorkspaceOut(
        role=user.role.value,
        class_count=len(classes),
        subject_count=len({r.id for c in classes for r in c.subjects}),
        student_count=sum(c.student_count for c in classes),
        active_assignments=active,
        pending_grading=pending,
        pending_leave=pending_leave,
        attendance_today_marked=len(marked_sections),
        attendance_today_total=len(classes),
        classes=classes,
        todays_classes=todays,
        upcoming_deadlines=deadlines,
        recent_activity=activity,
    )


@router.get("/classes", response_model=list[ClassOut])
def my_classes(db: Session = Depends(get_db), user: User = Depends(staff_only)) -> list[ClassOut]:
    """Assigned sections (with the subjects taught there and roster sizes)."""
    return _classes(db, user, svc.scope_for(db, user), cap=1000)


@router.get("/attendance/sections", response_model=list[ClassOut])
def attendance_sections(db: Session = Depends(get_db), user: User = Depends(staff_only)) -> list[ClassOut]:
    """Every section of the caller's institute: where attendance may be marked."""
    return _classes(db, user, svc.Scope(tenant_id=user.tenant_id, all_sections=True), cap=1000)


@router.get("/sections/{section_id}/roster", response_model=list[RosterStudentOut])
def roster(
    section_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
) -> list[RosterStudentOut]:
    """Paginated roster (X-Total-Count) of an assigned section's active students."""
    svc.require_section(db, user, section_id)
    rows = paginate(db, response, svc.section_students(db, user.tenant_id, section_id), page)
    return [RosterStudentOut(id=u.id, full_name=u.full_name, email=u.email) for u in rows]


# --- CA-05.3 / 05.4 attendance ---------------------------------------------------------------
@router.get("/sections/{section_id}/attendance-sheet", response_model=AttendanceSheetOut)
def attendance_sheet(
    section_id: int,
    on: date_type = Query(alias="date"),
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
) -> AttendanceSheetOut:
    """The full roster for a date with any existing marks (one row per student)."""
    svc.require_attendance_section(db, user, section_id)
    students = list(db.scalars(svc.section_students(db, user.tenant_id, section_id).limit(_SHEET_CAP)))
    records = {
        r.student_id: r
        for r in db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.tenant_id == user.tenant_id,
                AttendanceRecord.section_id == section_id,
                AttendanceRecord.date == on,
            )
        )
    }
    corr = {
        rid: n
        for rid, n in db.execute(
            select(AttendanceCorrection.attendance_record_id, func.count())
            .where(AttendanceCorrection.attendance_record_id.in_([r.id for r in records.values()] or [0]))
            .group_by(AttendanceCorrection.attendance_record_id)
        )
    }
    rows = []
    seen = set()
    for s in students:
        rec = records.get(s.id)
        seen.add(s.id)
        rows.append(
            SheetRowOut(
                student_id=s.id,
                full_name=s.full_name,
                record_id=rec.id if rec else None,
                status=rec.status if rec else None,
                corrections=corr.get(rec.id, 0) if rec else 0,
            )
        )
    # Historical records of students who have since left the section stay visible.
    leftover = [r for sid, r in records.items() if sid not in seen]
    names = _names(db, {r.student_id for r in leftover})
    for r in leftover:
        rows.append(
            SheetRowOut(
                student_id=r.student_id,
                full_name=names.get(r.student_id, f"Student #{r.student_id}"),
                record_id=r.id,
                status=r.status,
                corrections=corr.get(r.id, 0),
            )
        )
    return AttendanceSheetOut(
        section_id=section_id, date=on, marked=len(records), total=len(rows), rows=rows
    )


@router.post("/attendance/{record_id}/correct", response_model=AttendanceCorrectOut)
def correct_attendance(
    record_id: int,
    payload: AttendanceCorrectIn,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
) -> AttendanceCorrectOut:
    """Correct one attendance record; the old value is kept with a reason."""
    rec, corr = svc.correct_attendance(db, user, record_id, payload.status, payload.reason.strip())
    return AttendanceCorrectOut(
        record_id=rec.id,
        student_id=rec.student_id,
        date=rec.date,
        status=rec.status,
        correction=_correction_out(corr, _names(db, {corr.corrected_by_id}), rec),
    )


@router.get("/attendance/{record_id}/history", response_model=list[AttendanceCorrectionOut])
def attendance_history(record_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    rec = db.get(AttendanceRecord, record_id)
    if rec is None or not svc.can_manage_attendance(user, rec):
        raise not_found("Attendance record")
    rows = list(
        db.scalars(
            select(AttendanceCorrection)
            .where(AttendanceCorrection.attendance_record_id == rec.id)
            .order_by(AttendanceCorrection.corrected_at, AttendanceCorrection.id)
        )
    )
    names = _names(db, {c.corrected_by_id for c in rows})
    return [_correction_out(c, names, rec) for c in rows]


@router.get("/sections/{section_id}/attendance/corrections", response_model=list[AttendanceCorrectionOut])
def section_corrections(
    section_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    svc.require_attendance_section(db, user, section_id)
    stmt = (
        select(AttendanceCorrection)
        .join(AttendanceRecord, AttendanceRecord.id == AttendanceCorrection.attendance_record_id)
        .where(AttendanceRecord.tenant_id == user.tenant_id, AttendanceRecord.section_id == section_id)
        .order_by(AttendanceCorrection.corrected_at.desc(), AttendanceCorrection.id.desc())
    )
    rows = list(paginate(db, response, stmt, page))
    recs = {r.id: r for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.id.in_([c.attendance_record_id for c in rows] or [0])))}
    names = _names(db, {c.corrected_by_id for c in rows})
    return [_correction_out(c, names, recs.get(c.attendance_record_id)) for c in rows]


# --- CA-05.5 / 05.6 assignment lifecycle -------------------------------------------------------
@router.get("/assignments", response_model=list[ClassroomAssignmentOut])
def list_assignments(
    response: Response,
    section_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    scope = svc.scope_for(db, user)
    stmt = select(Assignment).where(Assignment.tenant_id == user.tenant_id, svc.assignment_visible(scope))
    if section_id is not None:
        svc.require_section(db, user, section_id, scope)
        stmt = stmt.where(Assignment.section_id == section_id)
    if status_filter is not None:
        if status_filter not in svc.ASSIGNMENT_STATUSES:
            raise unprocessable("Unknown status")
        stmt = stmt.where(Assignment.status == status_filter)
    rows = list(paginate(db, response, stmt.order_by(Assignment.due_date.desc(), Assignment.id.desc()), page))
    return _assignment_out(db, rows)


@router.post("/assignments", response_model=ClassroomAssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: ClassroomAssignmentCreate, db: Session = Depends(get_db), user: User = Depends(staff_only)
):
    scope = svc.scope_for(db, user)
    section = svc.require_section(db, user, payload.section_id, scope)
    if section.archived_at is not None:
        raise conflict("The section is archived")
    if payload.subject_id is not None:
        subject = svc.require_subject_in_section(db, user, section, payload.subject_id, scope)
        if subject.archived_at is not None:
            raise conflict("The subject is archived")
    if not payload.title.strip():
        raise unprocessable("Enter a title")
    svc.validate_deadline(payload.due_date, payload.late_policy, payload.late_until)
    now = svc.now_utc()
    if payload.publish and svc.aware(payload.due_date) <= now:
        raise unprocessable("The due date must be in the future")
    a = Assignment(
        tenant_id=user.tenant_id,
        section_id=section.id,
        subject_id=payload.subject_id,
        title=payload.title.strip(),
        description=payload.description,
        due_date=payload.due_date,
        max_marks=payload.max_marks,
        created_by_id=user.id,
        status="published" if payload.publish else "draft",
        late_policy=payload.late_policy,
        late_until=payload.late_until,
        published_at=now if payload.publish else None,
    )
    db.add(a)
    db.flush()
    _audit(db, user, "assignment.create", f"Created assignment #{a.id} '{a.title}' ({a.status})", "assignment", a.id)
    student_experience.notify_assignment_published(db, user, a)  # CA-06.14; no-op unless CA-06 is on
    db.commit()
    db.refresh(a)
    return _assignment_out(db, [a])[0]


@router.get("/assignments/{assignment_id}", response_model=ClassroomAssignmentOut)
def get_assignment(assignment_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    return _assignment_out(db, [svc.require_assignment(db, user, assignment_id)])[0]


def _locked_assignment(db: Session, user: User, assignment_id: int) -> Assignment:
    svc.require_assignment(db, user, assignment_id)
    return db.scalar(select(Assignment).where(Assignment.id == assignment_id).with_for_update())


@router.patch("/assignments/{assignment_id}", response_model=ClassroomAssignmentOut)
def update_assignment(
    assignment_id: int,
    payload: ClassroomAssignmentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
):
    a = _locked_assignment(db, user, assignment_id)
    if a.status == "archived":
        raise conflict("An archived assignment cannot be edited")
    data = payload.model_dump(exclude_unset=True)
    changes = []
    if "max_marks" in data and data["max_marks"] is not None and data["max_marks"] != a.max_marks:
        if svc.has_graded_work(db, a.id):
            raise conflict("Maximum marks cannot change after grading has started")
        changes.append(f"max {a.max_marks:g}->{data['max_marks']:g}")
        a.max_marks = data["max_marks"]
    if "title" in data and data["title"] is not None:
        if not data["title"].strip():
            raise unprocessable("Enter a title")
        a.title = data["title"].strip()
    if "description" in data:
        a.description = data["description"]
    due = data.get("due_date") or a.due_date
    policy = data.get("late_policy") or a.late_policy
    late_until = None if payload.clear_late_until else (data.get("late_until") or a.late_until)
    if policy == "reject":
        late_until = None
    if data.get("due_date") and svc.aware(data["due_date"]) != svc.aware(a.due_date):
        if a.status in ("draft", "published") and svc.aware(data["due_date"]) <= svc.now_utc():
            raise unprocessable("The due date must be in the future")
        changes.append(f"due {svc.aware(a.due_date).isoformat()}->{svc.aware(data['due_date']).isoformat()}")
    svc.validate_deadline(due, policy, late_until)
    if policy != a.late_policy:
        changes.append(f"late policy {a.late_policy}->{policy}")
    a.due_date, a.late_policy, a.late_until = due, policy, late_until
    a.updated_at = svc.now_utc()
    _audit(
        db, user, "assignment.update",
        f"Edited assignment #{a.id}" + (f" ({'; '.join(changes)})" if changes else ""), "assignment", a.id,
    )
    db.commit()
    db.refresh(a)
    return _assignment_out(db, [a])[0]


def _transition(db: Session, user: User, assignment_id: int, allowed_from: tuple[str, ...], to: str) -> Assignment:
    a = _locked_assignment(db, user, assignment_id)
    if a.status not in allowed_from:
        raise conflict(f"A {a.status} assignment cannot be {to}")
    return a


@router.post("/assignments/{assignment_id}/publish", response_model=ClassroomAssignmentOut)
def publish_assignment(assignment_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    a = _transition(db, user, assignment_id, ("draft",), "published")
    if svc.aware(a.due_date) <= svc.now_utc():
        raise unprocessable("Set a due date in the future before publishing")
    a.status, a.published_at, a.updated_at = "published", svc.now_utc(), svc.now_utc()
    _audit(db, user, "assignment.publish", f"Published assignment #{a.id} '{a.title}'", "assignment", a.id)
    student_experience.notify_assignment_published(db, user, a)  # CA-06.14; no-op unless CA-06 is on
    db.commit()
    db.refresh(a)
    return _assignment_out(db, [a])[0]


@router.post("/assignments/{assignment_id}/close", response_model=ClassroomAssignmentOut)
def close_assignment(assignment_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    a = _transition(db, user, assignment_id, ("published",), "closed")
    a.status, a.closed_at, a.updated_at = "closed", svc.now_utc(), svc.now_utc()
    _audit(db, user, "assignment.close", f"Closed assignment #{a.id} '{a.title}'", "assignment", a.id)
    db.commit()
    db.refresh(a)
    return _assignment_out(db, [a])[0]


@router.post("/assignments/{assignment_id}/reopen", response_model=ClassroomAssignmentOut)
def reopen_assignment(
    assignment_id: int, payload: ReopenIn, db: Session = Depends(get_db), user: User = Depends(staff_only)
):
    """Closed -> published. The resulting window must actually accept work."""
    a = _transition(db, user, assignment_id, ("closed",), "reopened")
    due = payload.due_date or a.due_date
    late_until = payload.late_until if payload.late_until is not None else a.late_until
    if a.late_policy == "reject":
        late_until = None
    svc.validate_deadline(due, a.late_policy, late_until)
    a.due_date, a.late_until = due, late_until
    a.status, a.closed_at, a.updated_at = "published", None, svc.now_utc()
    accepting, _, why = svc.submission_window(a)
    if not accepting:
        raise unprocessable(f"{why}: give a new due date to reopen")
    _audit(db, user, "assignment.reopen", f"Reopened assignment #{a.id} until {svc.aware(due).isoformat()}", "assignment", a.id)
    db.commit()
    db.refresh(a)
    return _assignment_out(db, [a])[0]


@router.post("/assignments/{assignment_id}/archive", response_model=ClassroomAssignmentOut)
def archive_assignment(assignment_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    """Hide from active lists; submissions, grades and feedback are kept."""
    a = _transition(db, user, assignment_id, ("draft", "published", "closed"), "archived")
    a.status, a.archived_at, a.updated_at = "archived", svc.now_utc(), svc.now_utc()
    _audit(db, user, "assignment.archive", f"Archived assignment #{a.id} '{a.title}'", "assignment", a.id)
    db.commit()
    db.refresh(a)
    return _assignment_out(db, [a])[0]


@router.delete("/assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assignment(assignment_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)) -> None:
    """Only an assignment without any submission may be deleted; else archive it."""
    a = _locked_assignment(db, user, assignment_id)
    if svc.has_submissions(db, a.id):
        raise conflict("This assignment has submissions. Archive it instead - history is kept.")
    _audit(db, user, "assignment.delete", f"Deleted assignment #{a.id} '{a.title}' ({a.status}, no submissions)", "assignment", a.id)
    db.delete(a)
    db.commit()


# --- CA-05.8 submissions (teacher) ---------------------------------------------------------------
def _current_attachments(db: Session, subs: list[Submission]) -> dict[int, SubmissionAttachment]:
    if not subs:
        return {}
    by_sub = {s.id: s for s in subs}
    out: dict[int, SubmissionAttachment] = {}
    for att in db.scalars(
        select(SubmissionAttachment)
        .where(SubmissionAttachment.submission_id.in_(list(by_sub)))
        .order_by(SubmissionAttachment.id)
    ):
        if att.revision_no == by_sub[att.submission_id].revision_no:
            out[att.submission_id] = att
    return out


@router.get("/assignments/{assignment_id}/submissions", response_model=list[SubmissionRowOut])
def assignment_submissions(
    assignment_id: int,
    response: Response,
    state: str | None = Query(default=None, description="pending | submitted | late | graded"),
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    """Every student of the section (plus anyone who submitted and later moved),
    with their submission state - paginated over students (X-Total-Count)."""
    a = svc.require_assignment(db, user, assignment_id)
    submitters = select(Submission.student_id).where(Submission.assignment_id == a.id)
    stmt = select(User).where(
        User.tenant_id == user.tenant_id,
        User.role == UserRole.student,
        or_(
            and_(User.section_id == a.section_id, User.is_active.is_(True), User.approval_pending.is_(False)),
            User.id.in_(submitters),
        ),
    )
    if state is not None:
        sub_q = select(Submission.student_id).where(Submission.assignment_id == a.id)
        if state == "pending":
            stmt = stmt.where(User.id.not_in(sub_q))
        elif state == "graded":
            stmt = stmt.where(User.id.in_(sub_q.where(Submission.status == SubmissionStatus.graded)))
        elif state == "late":
            stmt = stmt.where(
                User.id.in_(sub_q.where(Submission.status == SubmissionStatus.submitted, Submission.is_late.is_(True)))
            )
        elif state == "submitted":
            stmt = stmt.where(
                User.id.in_(
                    sub_q.where(
                        Submission.status == SubmissionStatus.submitted,
                        or_(Submission.is_late.is_(None), Submission.is_late.is_(False)),
                    )
                )
            )
        else:
            raise unprocessable("Unknown state")
    students = list(paginate(db, response, stmt.order_by(User.full_name, User.id), page))
    subs = {
        s.student_id: s
        for s in db.scalars(
            select(Submission).where(
                Submission.assignment_id == a.id, Submission.student_id.in_([u.id for u in students] or [0])
            )
        )
    }
    atts = _current_attachments(db, list(subs.values()))
    out = []
    for u in students:
        s = subs.get(u.id)
        if s is None:
            st = "pending"
        elif s.status == SubmissionStatus.graded:
            st = "graded"
        elif s.is_late:
            st = "late"
        else:
            st = "submitted"
        att = atts.get(s.id) if s else None
        out.append(
            SubmissionRowOut(
                student_id=u.id,
                full_name=u.full_name,
                in_section=u.section_id == a.section_id,
                state=st,
                submission_id=s.id if s else None,
                submitted_at=s.submitted_at if s else None,
                is_late=s.is_late if s else None,
                revision_no=s.revision_no if s else None,
                marks=s.marks if s else None,
                feedback=s.feedback if s else None,
                graded_at=s.graded_at if s else None,
                resubmission_allowed=bool(s.resubmission_allowed) if s else False,
                has_text=bool(s and s.content),
                link=s.link if s else None,
                attachment=AttachmentOut.model_validate(att) if att else None,
            )
        )
    return out


def _submission_detail(db: Session, sub: Submission, a: Assignment) -> SubmissionDetailOut:
    revisions = list(
        db.scalars(
            select(SubmissionRevision)
            .where(SubmissionRevision.submission_id == sub.id)
            .order_by(SubmissionRevision.revision_no)
        )
    )
    events = list(
        db.scalars(select(GradeEvent).where(GradeEvent.submission_id == sub.id).order_by(GradeEvent.id))
    )
    atts = list(
        db.scalars(
            select(SubmissionAttachment)
            .where(SubmissionAttachment.submission_id == sub.id)
            .order_by(SubmissionAttachment.revision_no, SubmissionAttachment.id)
        )
    )
    names = _names(db, {e.actor_id for e in events} | {sub.student_id})
    return SubmissionDetailOut(
        id=sub.id,
        assignment_id=sub.assignment_id,
        student_id=sub.student_id,
        student_name=names.get(sub.student_id),
        content=sub.content,
        link=sub.link,
        status=sub.status.value,
        marks=sub.marks,
        feedback=sub.feedback,
        submitted_at=sub.submitted_at,
        graded_at=sub.graded_at,
        graded_by_id=sub.graded_by_id,
        is_late=sub.is_late,
        revision_no=sub.revision_no,
        resubmission_allowed=sub.resubmission_allowed,
        max_marks=a.max_marks,
        attachments=[AttachmentOut.model_validate(x) for x in atts],
        revisions=[RevisionOut.model_validate(r) for r in revisions],
        grade_events=[
            GradeEventOut(
                id=e.id,
                revision_no=e.revision_no,
                kind=e.kind,
                old_marks=e.old_marks,
                new_marks=e.new_marks,
                old_feedback=e.old_feedback,
                new_feedback=e.new_feedback,
                reason=e.reason,
                actor_id=e.actor_id,
                actor_name=names.get(e.actor_id),
                created_at=e.created_at,
            )
            for e in events
        ],
    )


@router.get("/submissions/{submission_id}", response_model=SubmissionDetailOut)
def submission_detail(submission_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    sub, a = svc.require_submission(db, user, submission_id)
    return _submission_detail(db, sub, a)


# --- CA-05.9 / 05.10 / 05.11 grading --------------------------------------------------------------
@router.post("/submissions/{submission_id}/grade", response_model=SubmissionDetailOut)
def grade_submission(
    submission_id: int, payload: GradeIn, db: Session = Depends(get_db), user: User = Depends(staff_only)
):
    sub = svc.grade(db, user, submission_id, payload.marks, payload.feedback)
    return _submission_detail(db, sub, db.get(Assignment, sub.assignment_id))


@router.post("/submissions/{submission_id}/correct-grade", response_model=SubmissionDetailOut)
def correct_grade(
    submission_id: int, payload: GradeCorrectIn, db: Session = Depends(get_db), user: User = Depends(staff_only)
):
    sub = svc.correct_grade(
        db, user, submission_id, payload.marks, payload.feedback, payload.reason.strip(), payload.expected_marks
    )
    return _submission_detail(db, sub, db.get(Assignment, sub.assignment_id))


@router.post("/submissions/{submission_id}/resubmission", response_model=SubmissionDetailOut)
def set_resubmission(
    submission_id: int, payload: ResubmissionIn, db: Session = Depends(get_db), user: User = Depends(staff_only)
):
    sub = svc.allow_resubmission(db, user, submission_id, payload.allow)
    return _submission_detail(db, sub, db.get(Assignment, sub.assignment_id))


# --- CA-05.7 attachment download (owner student or authorized staff) ----------------------------
@router.post("/attachments/{attachment_id}/download", response_model=DownloadOut)
def attachment_download(
    attachment_id: int, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.student, UserRole.teacher, UserRole.admin))
):
    att = db.get(SubmissionAttachment, attachment_id)
    if att is None or att.tenant_id != user.tenant_id:
        raise not_found("Attachment")
    sub = db.get(Submission, att.submission_id)
    if sub is None:
        raise not_found("Attachment")
    if user.role == UserRole.student:
        if sub.student_id != user.id:
            raise not_found("Attachment")
    else:
        try:
            svc.require_assignment(db, user, sub.assignment_id)
        except HTTPException:
            raise not_found("Attachment")
    if not storage.storage_enabled():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="File storage is not configured on this server.")
    try:
        url = storage.create_signed_download_url(att.object_path, storage.DEFAULT_DOWNLOAD_EXPIRY)
    except storage.StorageError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The file could not be retrieved from storage. Please try again later.",
        )
    return DownloadOut(download_url=url, expires_in=storage.DEFAULT_DOWNLOAD_EXPIRY)


# --- student: own assignment + submission -----------------------------------------------------------
def _my_submission_out(db: Session, sub: Submission | None) -> MySubmissionOut | None:
    if sub is None:
        return None
    att = _current_attachments(db, [sub]).get(sub.id)
    return MySubmissionOut(
        id=sub.id,
        status=sub.status.value,
        content=sub.content,
        link=sub.link,
        submitted_at=sub.submitted_at,
        is_late=sub.is_late,
        revision_no=sub.revision_no,
        resubmission_allowed=sub.resubmission_allowed,
        marks=sub.marks,
        feedback=sub.feedback,
        graded_at=sub.graded_at,
        attachment=AttachmentOut.model_validate(att) if att else None,
    )


def _student_assignment(db: Session, student: User, assignment_id: int) -> tuple[Assignment, Submission | None]:
    a = db.get(Assignment, assignment_id)
    if a is None or a.tenant_id != student.tenant_id or a.status == "draft":
        raise not_found("Assignment")
    sub = db.scalar(
        select(Submission).where(Submission.assignment_id == a.id, Submission.student_id == student.id)
    )
    if student.section_id != a.section_id and sub is None:
        raise not_found("Assignment")
    return a, sub


@router.get("/my/assignments/{assignment_id}", response_model=MyAssignmentOut)
def my_assignment(assignment_id: int, db: Session = Depends(get_db), student: User = Depends(student_only)):
    a, sub = _student_assignment(db, student, assignment_id)
    accepting, late, why = svc.submission_window(a)
    member = student.section_id == a.section_id
    locked = sub is not None and sub.status == SubmissionStatus.graded and not sub.resubmission_allowed
    revisions = []
    if sub is not None:
        revisions = list(
            db.scalars(
                select(SubmissionRevision)
                .where(SubmissionRevision.submission_id == sub.id)
                .order_by(SubmissionRevision.revision_no)
            )
        )
    return MyAssignmentOut(
        id=a.id,
        title=a.title,
        description=a.description,
        subject_id=a.subject_id,
        due_date=svc.aware(a.due_date),
        max_marks=a.max_marks,
        status=a.status,
        late_policy=a.late_policy,
        late_until=svc.aware(a.late_until),
        accepting_submissions=accepting,
        would_be_late=late and accepting,
        closed_reason=why,
        can_submit=accepting and member and not locked,
        submission=_my_submission_out(db, sub),
        revisions=[RevisionOut.model_validate(r) for r in revisions],
    )


async def _read_capped(file: UploadFile) -> bytes:
    cap = int(settings.CLASSROOM_ATTACHMENT_MAX_BYTES)
    data = await file.read(cap + 1)
    return data


@router.post("/my/assignments/{assignment_id}/submit", response_model=MySubmissionOut)
async def my_submit(
    assignment_id: int,
    content: str | None = Form(default=None, max_length=10000),
    link: str | None = Form(default=None, max_length=500),
    file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    student: User = Depends(student_only),
):
    """Submit text, a link and/or ONE file (validated by the server: type,
    content signature, size). A graded submission is locked unless the teacher
    allowed a resubmission; earlier versions are kept with their grades."""
    validated = None
    if file is not None and (file.filename or "") != "":
        data = await _read_capped(file)
        validated = svc.validate_attachment(file.filename or "", file.content_type, data)
    sub = svc.submit(db, student, assignment_id, content, link, validated)
    return _my_submission_out(db, sub)


# --- CA-05.12 results ---------------------------------------------------------------------------------
def _result_rows_stmt(db: Session, user: User, subject_id: int, section_id: int):
    section = svc.require_section(db, user, section_id)
    svc.require_subject_in_section(db, user, section, subject_id)
    return svc.section_students(db, user.tenant_id, section_id)


@router.get("/results", response_model=list[ResultRowOut])
def list_results(
    response: Response,
    subject_id: int,
    section_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    students = list(paginate(db, response, _result_rows_stmt(db, user, subject_id, section_id), page))
    results = {
        r.student_id: r
        for r in db.scalars(
            select(Result).where(
                Result.tenant_id == user.tenant_id,
                Result.subject_id == subject_id,
                Result.student_id.in_([s.id for s in students] or [0]),
            )
        )
    }
    return [
        ResultRowOut(
            student_id=s.id,
            full_name=s.full_name,
            result=ClassroomResultOut.model_validate(results[s.id]) if s.id in results else None,
        )
        for s in students
    ]


@router.post("/results", response_model=ClassroomResultOut)
def save_result(payload: ResultDraftIn, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    """Create or edit a DRAFT result (students do not see it until published)."""
    r = svc.save_result_draft(db, user, payload.student_id, payload.subject_id, payload.marks_obtained, payload.max_marks)
    return ClassroomResultOut.model_validate(r)


@router.post("/results/publish", response_model=PublishOut)
def publish_results(payload: ResultPublishIn, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    rows = svc.publish_results(db, user, payload.subject_id, payload.section_id)
    return PublishOut(published=len(rows))


@router.post("/results/{result_id}/correct", response_model=ClassroomResultOut)
def correct_result(
    result_id: int, payload: ResultCorrectIn, db: Session = Depends(get_db), user: User = Depends(staff_only)
):
    r = svc.correct_result(
        db, user, result_id, payload.marks_obtained, payload.max_marks, payload.reason.strip(), payload.expected_marks
    )
    return ClassroomResultOut.model_validate(r)


@router.get("/results/{result_id}/history", response_model=list[ResultEventOut])
def result_history(result_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    r = db.get(Result, result_id)
    if r is None or r.tenant_id != user.tenant_id:
        raise not_found("Result")
    try:
        svc.require_result_scope(db, user, r.student_id, r.subject_id)
    except HTTPException:
        raise not_found("Result")
    events = list(db.scalars(select(ResultEvent).where(ResultEvent.result_id == r.id).order_by(ResultEvent.id)))
    names = _names(db, {e.actor_id for e in events})
    return [
        ResultEventOut(
            id=e.id,
            kind=e.kind,
            old_marks=e.old_marks,
            new_marks=e.new_marks,
            old_max_marks=e.old_max_marks,
            new_max_marks=e.new_max_marks,
            reason=e.reason,
            actor_id=e.actor_id,
            actor_name=names.get(e.actor_id),
            created_at=e.created_at,
        )
        for e in events
    ]


# --- CA-05.13 section announcements -------------------------------------------------------------------
def _ann_out(db: Session, rows: list[Announcement]) -> list[SectionAnnouncementOut]:
    secs = _names(db, {a.section_id for a in rows}, Section, "name")
    authors = _names(db, {a.author_id for a in rows})
    return [
        SectionAnnouncementOut(
            id=a.id,
            section_id=a.section_id,
            section_name=secs.get(a.section_id),
            title=a.title,
            body=a.body,
            status=a.status,
            author_id=a.author_id,
            author_name=authors.get(a.author_id),
            created_at=a.created_at,
            updated_at=a.updated_at,
            published_at=a.published_at,
            archived_at=a.archived_at,
        )
        for a in rows
    ]


def _own_announcement(db: Session, user: User, announcement_id: int) -> Announcement:
    a = db.scalar(select(Announcement).where(Announcement.id == announcement_id).with_for_update())
    if a is None or a.tenant_id != user.tenant_id or a.section_id is None:
        raise not_found("Announcement")
    if not svc.can_manage_section(db, user, a.section_id):
        raise not_found("Announcement")
    if user.role != UserRole.admin and a.author_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the author or an admin can change this")
    return a


def _notify_section(db: Session, user: User, a: Announcement) -> None:
    ids = list(db.scalars(svc.section_students(db, user.tenant_id, a.section_id).with_only_columns(User.id)))
    notify_many(
        db,
        tenant_id=user.tenant_id,
        user_ids=[i for i in ids if i != user.id],
        type=NotificationType.announcement.value,
        title=a.title,
        body=a.body,
        link="/announcements",
        actor_id=user.id,
    )


@router.get("/announcements", response_model=list[SectionAnnouncementOut])
def list_section_announcements(
    response: Response,
    section_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    scope = svc.scope_for(db, user)
    stmt = select(Announcement).where(Announcement.tenant_id == user.tenant_id, Announcement.section_id.is_not(None))
    allowed = svc.section_ids_filter(scope)
    if allowed is not None:
        stmt = stmt.where(Announcement.section_id.in_(allowed or {0}))
    if section_id is not None:
        svc.require_section(db, user, section_id, scope)
        stmt = stmt.where(Announcement.section_id == section_id)
    if status_filter is not None:
        if status_filter not in ("draft", "published", "archived"):
            raise unprocessable("Unknown status")
        stmt = stmt.where(Announcement.status == status_filter)
    rows = list(paginate(db, response, stmt.order_by(Announcement.created_at.desc(), Announcement.id.desc()), page))
    return _ann_out(db, rows)


@router.post("/announcements", response_model=SectionAnnouncementOut, status_code=status.HTTP_201_CREATED)
def create_section_announcement(
    payload: SectionAnnouncementCreate, db: Session = Depends(get_db), user: User = Depends(staff_only)
):
    section = svc.require_section(db, user, payload.section_id)
    if section.archived_at is not None:
        raise conflict("The section is archived")
    now = svc.now_utc()
    a = Announcement(
        tenant_id=user.tenant_id,
        title=payload.title.strip(),
        body=payload.body,
        audience="student",
        author_id=user.id,
        section_id=section.id,
        status="published" if payload.publish else "draft",
        published_at=now if payload.publish else None,
    )
    db.add(a)
    db.flush()
    _audit(db, user, "announcement.create", f"Section announcement #{a.id} for section #{section.id} ({a.status})", "announcement", a.id)
    if payload.publish:
        _notify_section(db, user, a)
    db.commit()
    db.refresh(a)
    return _ann_out(db, [a])[0]


@router.patch("/announcements/{announcement_id}", response_model=SectionAnnouncementOut)
def update_section_announcement(
    announcement_id: int,
    payload: SectionAnnouncementUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
):
    a = _own_announcement(db, user, announcement_id)
    if a.status == "archived":
        raise conflict("An archived announcement cannot be edited")
    if payload.title is not None:
        a.title = payload.title.strip()
    if payload.body is not None:
        a.body = payload.body
    a.updated_at = svc.now_utc()
    _audit(db, user, "announcement.update", f"Edited section announcement #{a.id} ({a.status})", "announcement", a.id)
    db.commit()
    db.refresh(a)
    return _ann_out(db, [a])[0]


@router.post("/announcements/{announcement_id}/publish", response_model=SectionAnnouncementOut)
def publish_section_announcement(announcement_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    a = _own_announcement(db, user, announcement_id)
    if a.status != "draft":
        raise conflict(f"A {a.status} announcement cannot be published")
    a.status, a.published_at, a.updated_at = "published", svc.now_utc(), svc.now_utc()
    _audit(db, user, "announcement.publish", f"Published section announcement #{a.id}", "announcement", a.id)
    _notify_section(db, user, a)
    db.commit()
    db.refresh(a)
    return _ann_out(db, [a])[0]


@router.post("/announcements/{announcement_id}/archive", response_model=SectionAnnouncementOut)
def archive_section_announcement(announcement_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    a = _own_announcement(db, user, announcement_id)
    if a.status == "archived":
        raise conflict("Already archived")
    a.status, a.archived_at, a.updated_at = "archived", svc.now_utc(), svc.now_utc()
    _audit(db, user, "announcement.archive", f"Archived section announcement #{a.id}", "announcement", a.id)
    db.commit()
    db.refresh(a)
    return _ann_out(db, [a])[0]


# --- CA-05.15 classroom reports ---------------------------------------------------------------------------
@router.get("/reports/attendance", response_model=list[AttendanceReportRow])
def attendance_report(
    response: Response,
    section_id: int,
    date_from: date_type | None = None,
    date_to: date_type | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    """Per-student attendance counts for an assigned section (raw marks; leave/OD
    condonation is shown on the student's own summary)."""
    svc.require_section(db, user, section_id)
    if date_from and date_to and date_to < date_from:
        raise unprocessable("date_to must be on or after date_from")
    students = list(paginate(db, response, svc.section_students(db, user.tenant_id, section_id), page))
    cond = [
        AttendanceRecord.tenant_id == user.tenant_id,
        AttendanceRecord.section_id == section_id,
        AttendanceRecord.student_id.in_([s.id for s in students] or [0]),
    ]
    if date_from:
        cond.append(AttendanceRecord.date >= date_from)
    if date_to:
        cond.append(AttendanceRecord.date <= date_to)
    counts: dict[int, dict[str, int]] = defaultdict(lambda: {"present": 0, "late": 0, "absent": 0})
    for sid, st, n in db.execute(
        select(AttendanceRecord.student_id, AttendanceRecord.status, func.count())
        .where(*cond)
        .group_by(AttendanceRecord.student_id, AttendanceRecord.status)
    ):
        counts[sid][st.value if isinstance(st, AttendanceStatus) else str(st)] += n
    out = []
    for s in students:
        c = counts[s.id]
        total = c["present"] + c["late"] + c["absent"]
        out.append(
            AttendanceReportRow(
                student_id=s.id,
                full_name=s.full_name,
                total=total,
                present=c["present"],
                late=c["late"],
                absent=c["absent"],
                percentage=round((c["present"] + c["late"]) / total * 100, 2) if total else 0.0,
            )
        )
    return out


@router.get("/reports/assignments", response_model=list[AssignmentReportRow])
def assignments_report(
    response: Response,
    section_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    """Submission status / late / grading summary per assignment."""
    scope = svc.scope_for(db, user)
    stmt = select(Assignment).where(
        Assignment.tenant_id == user.tenant_id, Assignment.status != "draft", svc.assignment_visible(scope)
    )
    if section_id is not None:
        svc.require_section(db, user, section_id, scope)
        stmt = stmt.where(Assignment.section_id == section_id)
    rows = list(paginate(db, response, stmt.order_by(Assignment.due_date.desc(), Assignment.id.desc()), page))
    counts = _submission_counts(db, [a.id for a in rows])
    roster = _roster_counts(db, user.tenant_id, {a.section_id for a in rows})
    return [
        AssignmentReportRow(
            assignment_id=a.id,
            title=a.title,
            status=a.status,
            due_date=svc.aware(a.due_date),
            roster=roster.get(a.section_id, 0),
            submitted=counts[a.id]["submitted"],
            late=counts[a.id]["late"],
            graded=counts[a.id]["graded"],
            awaiting_grading=counts[a.id]["awaiting"],
            not_submitted=max(roster.get(a.section_id, 0) - counts[a.id]["submitted"], 0),
        )
        for a in rows
    ]


@router.get("/reports/grading-queue", response_model=list[GradingQueueRow])
def grading_queue(
    response: Response,
    section_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
):
    """Submissions awaiting a grade in the caller's classes, oldest first."""
    scope = svc.scope_for(db, user)
    stmt = (
        select(Submission, Assignment)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(
            Assignment.tenant_id == user.tenant_id,
            Assignment.status != "archived",
            Submission.status == SubmissionStatus.submitted,
            svc.assignment_visible(scope),
        )
    )
    if section_id is not None:
        svc.require_section(db, user, section_id, scope)
        stmt = stmt.where(Assignment.section_id == section_id)
    stmt = stmt.order_by(Submission.submitted_at, Submission.id)
    response.headers["X-Total-Count"] = str(count_query(db, stmt))
    rows = db.execute(stmt.limit(page.limit).offset(page.offset)).all()
    names = _names(db, {s.student_id for s, _ in rows})
    return [
        GradingQueueRow(
            submission_id=s.id,
            assignment_id=a.id,
            assignment_title=a.title,
            section_id=a.section_id,
            student_id=s.student_id,
            student_name=names.get(s.student_id),
            submitted_at=s.submitted_at,
            is_late=s.is_late,
            revision_no=s.revision_no,
        )
        for s, a in rows
    ]


@router.get("/reports/results", response_model=ResultsReportOut)
def results_report(subject_id: int, section_id: int, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    """Draft / published / missing counts and the average for a subject in a section."""
    student_ids = list(
        db.scalars(_result_rows_stmt(db, user, subject_id, section_id).with_only_columns(User.id).limit(_SHEET_CAP * 5))
    )
    results = list(
        db.scalars(
            select(Result).where(
                Result.tenant_id == user.tenant_id,
                Result.subject_id == subject_id,
                Result.student_id.in_(student_ids or [0]),
            )
        )
    )
    pcts = [r.marks_obtained / r.max_marks * 100 for r in results if r.max_marks]
    return ResultsReportOut(
        subject_id=subject_id,
        section_id=section_id,
        roster=len(student_ids),
        draft=sum(1 for r in results if r.status == "draft"),
        published=sum(1 for r in results if r.status == "published"),
        missing=len(student_ids) - len(results),
        average_percentage=round(sum(pcts) / len(pcts), 2) if pcts else None,
        pass_count=sum(1 for p in pcts if p >= 40),
    )
