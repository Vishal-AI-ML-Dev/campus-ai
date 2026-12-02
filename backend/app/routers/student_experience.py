"""CA-06 Student Experience & Lifecycle - the student hub API (/v1/student).

Gate: STUDENT_EXPERIENCE_ENABLED + STUDENT_EXPERIENCE_TENANT_IDS. Off (or the
institute not listed) = every route here is a 404. On = students only (other
roles 403). The student is ALWAYS the authenticated caller: no route accepts a
student id, and any record id that is not the caller's own is a 404.

Reuse, not duplication: submissions still go through the existing assignment /
CA-05 classroom routes, leave requests through /leave, offer responses through
/recruiters/offers/{id}/respond, notification read state through
/notifications, materials and doubts through their own routes. This router adds
the read models, the student's own profile fields, edits of own not-yet-
verified portfolio rows, the résumé PDF and the personal data export.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import Response as RawResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import apply_tenant_guc
from app.models import ExtraCurricular, Internship, Skill, User
from app.routers.audit import record_audit
from app.schemas.student_experience import (
    AcademicProfileOut,
    AttendanceDayOut,
    AttendanceOverviewOut,
    ECAEdit,
    EditableProfileOut,
    ExportCategoryOut,
    InternshipEdit,
    LeaveEventOut,
    PlacementRecordOut,
    PlacementTrackerOut,
    PortfolioItemOut,
    PortfolioOut,
    ProgressOut,
    ProjectEdit,
    ReminderOut,
    ResumeCheckOut,
    SkillEdit,
    StudentAssignmentOut,
    StudentGradeOut,
    StudentMaterialOut,
    StudentNotificationOut,
    StudentProfileOut,
    StudentProfileUpdate,
)
from app.services import resume_pdf
from app.services import student_experience as svc
from app.services import student_export
from app.core.quota import heavy_request
from pagination import Pagination, paginate, paginate_list, paginate_rows, pagination_params

gate = svc.require_student_experience

router = APIRouter(
    prefix="/student",
    tags=["student-experience"],
    dependencies=[Depends(apply_tenant_guc), Depends(gate)],
)

MANAGED_BY_INSTITUTE = [
    "Full name and login email (institute admin)",
    "Section, batch and academic records (institute)",
    "Roll number, graduation year, school marks and backlogs (placement office)",
]

_NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


# --- CA-06.1 profile ---------------------------------------------------------------------
def _profile_out(db: Session, student: User) -> StudentProfileOut:
    row = svc.get_editable_profile(db, student)
    rec = svc.get_placement_record(db, student)
    editable = EditableProfileOut()
    if row is not None:
        editable = EditableProfileOut(
            **{f: getattr(row, f) for f in EditableProfileOut.model_fields if f != "updated_at"},
            updated_at=row.updated_at,
        )
    placement = PlacementRecordOut(recorded=False)
    if rec is not None:
        placement = PlacementRecordOut(
            recorded=True,
            roll_number=rec.roll_number,
            graduation_year=rec.graduation_year,
            tenth_percent=rec.tenth_percent,
            twelfth_percent=rec.twelfth_percent,
            diploma_percent=rec.diploma_percent,
            active_backlogs=rec.active_backlogs,
            placement_status=rec.placement_status,
        )
    return StudentProfileOut(
        full_name=student.full_name,
        email=student.email,
        editable=editable,
        placement_record=placement,
        managed_by_institute=MANAGED_BY_INSTITUTE,
    )


@router.get("/profile", response_model=StudentProfileOut)
def get_profile(db: Session = Depends(get_db), student: User = Depends(gate)):
    return _profile_out(db, student)


@router.put("/profile", response_model=StudentProfileOut)
def update_profile(payload: StudentProfileUpdate, db: Session = Depends(get_db), student: User = Depends(gate)):
    """Replace the student's own editable fields (fields left out are kept)."""
    svc.update_profile(db, student, payload.model_dump(exclude_unset=True))
    return _profile_out(db, student)


# --- CA-06.2 / .3 / .4 ----------------------------------------------------------------------
@router.get("/academic-profile", response_model=AcademicProfileOut)
def academic_profile(db: Session = Depends(get_db), student: User = Depends(gate)):
    return svc.academic_profile(db, student)


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), student: User = Depends(gate)) -> dict:
    return svc.dashboard(db, student)


@router.get("/progress", response_model=ProgressOut)
def progress(db: Session = Depends(get_db), student: User = Depends(gate)):
    return svc.progress(db, student)


# --- CA-06.5 attendance ------------------------------------------------------------------------
def _dates(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_to < date_from:
        raise svc.unprocessable("'to' must not be before 'from'")


@router.get("/attendance", response_model=list[AttendanceDayOut])
def attendance(
    response: Response,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    status_filter: Literal["present", "absent", "late"] | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    student: User = Depends(gate),
    page: Pagination = Depends(pagination_params),
):
    _dates(date_from, date_to)
    records = list(paginate(db, response, svc.attendance_stmt(student, date_from, date_to, status_filter), page))
    return svc.attendance_days(db, student, records)


@router.get("/attendance/overview", response_model=AttendanceOverviewOut)
def attendance_overview(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
    student: User = Depends(gate),
):
    _dates(date_from, date_to)
    return svc.attendance_overview(db, student, date_from, date_to)


# --- CA-06.6-.9 assignments & grades -----------------------------------------------------------
@router.get("/assignments", response_model=list[StudentAssignmentOut])
def assignments(
    response: Response,
    bucket: Literal["all", "pending", "upcoming", "overdue", "submitted", "late", "graded", "closed"] = "all",
    q: str | None = Query(default=None, max_length=100),
    subject_id: int | None = None,
    db: Session = Depends(get_db),
    student: User = Depends(gate),
    page: Pagination = Depends(pagination_params),
):
    rows = [r for r in svc.student_assignments(db, student) if svc.in_bucket(r, bucket)]
    if subject_id is not None:
        rows = [r for r in rows if r.a.subject_id == subject_id]
    if q and q.strip():
        needle = q.strip().lower()
        rows = [r for r in rows if needle in r.a.title.lower() or needle in (r.subject_name or "").lower()]
    if bucket in ("pending", "upcoming", "overdue"):
        rows.sort(key=lambda r: svc.aware(r.a.due_date))
    return [svc.assignment_out(r) for r in paginate_list(response, rows, page)]


@router.get("/assignments/summary")
def assignments_summary(db: Session = Depends(get_db), student: User = Depends(gate)) -> dict:
    rows = svc.student_assignments(db, student)
    subjects = sorted({(r.a.subject_id, r.subject_name) for r in rows if r.a.subject_id}, key=lambda x: x[1] or "")
    return {
        "counts": svc.bucket_counts(rows),
        "subjects": [{"id": i, "name": n} for i, n in subjects],
        "has_section": student.section_id is not None,
    }


@router.get("/grades", response_model=list[StudentGradeOut])
def grades(
    response: Response,
    db: Session = Depends(get_db),
    student: User = Depends(gate),
    page: Pagination = Depends(pagination_params),
):
    rows = list(paginate_rows(db, response, svc.grades_stmt(student), page))
    return svc.grades_out(db, student, rows)


# --- CA-06.11 study materials -----------------------------------------------------------------
@router.get("/materials", response_model=list[StudentMaterialOut])
def materials(
    response: Response,
    q: str | None = Query(default=None, max_length=100),
    category: Literal["notes", "slides", "video", "link", "other"] | None = None,
    subject_id: int | None = None,
    db: Session = Depends(get_db),
    student: User = Depends(gate),
    page: Pagination = Depends(pagination_params),
):
    stmt = svc.materials_stmt(student, q, category, subject_id)
    if stmt is None:
        response.headers["X-Total-Count"] = "0"
        return []
    return svc.materials_out(db, student, list(paginate(db, response, stmt, page)))


# --- CA-06.10 reminders / CA-06.13 notifications ---------------------------------------------
@router.get("/reminders", response_model=list[ReminderOut])
def reminders(db: Session = Depends(get_db), student: User = Depends(gate)):
    return svc.reminders(db, student)


@router.get("/notifications", response_model=list[StudentNotificationOut])
def notifications(
    response: Response,
    category: Literal["academic", "placement", "general"] | None = None,
    unread_only: bool = False,
    db: Session = Depends(get_db),
    student: User = Depends(gate),
    page: Pagination = Depends(pagination_params),
):
    rows = paginate(db, response, svc.notifications_stmt(student, category, unread_only), page)
    return [svc.notification_out(n) for n in rows]


# --- CA-06.17 leave ------------------------------------------------------------------------------
@router.get("/leave/{request_id}/history", response_model=list[LeaveEventOut])
def leave_history(request_id: int, db: Session = Depends(get_db), student: User = Depends(gate)):
    return svc.leave_history(db, student, request_id)


# --- CA-06.18-.22 portfolio ------------------------------------------------------------------------
@router.get("/portfolio", response_model=PortfolioOut)
def portfolio(db: Session = Depends(get_db), student: User = Depends(gate)):
    return svc.portfolio(db, student)


def _item_out(db: Session, student: User, kind: str, item_id: int) -> PortfolioItemOut:
    data = svc.portfolio(db, student)
    for item in data[kind]:
        if item["id"] == item_id:
            return PortfolioItemOut(**item)
    raise svc.not_found("Record")


@router.patch("/portfolio/skills/{skill_id}", response_model=PortfolioItemOut)
def edit_skill(skill_id: int, payload: SkillEdit, db: Session = Depends(get_db), student: User = Depends(gate)):
    svc.edit_owned(
        db, student, "skill", Skill, Skill.student_id, skill_id, payload.model_dump(exclude_unset=True), "name",
        "You already have a skill with this name",
    )
    return _item_out(db, student, "skills", skill_id)


@router.patch("/portfolio/activities/{eca_id}", response_model=PortfolioItemOut)
def edit_activity(eca_id: int, payload: ECAEdit, db: Session = Depends(get_db), student: User = Depends(gate)):
    svc.edit_owned(
        db, student, "activity", ExtraCurricular, ExtraCurricular.student_id, eca_id,
        payload.model_dump(exclude_unset=True), "title", "You already have an activity with this title",
    )
    return _item_out(db, student, "activities", eca_id)


@router.patch("/portfolio/internships/{internship_id}", response_model=PortfolioItemOut)
def edit_internship(
    internship_id: int, payload: InternshipEdit, db: Session = Depends(get_db), student: User = Depends(gate)
):
    svc.edit_owned(
        db, student, "internship", Internship, Internship.student_id, internship_id,
        payload.model_dump(exclude_unset=True), "role_title",
        "You already have an internship with this organization and role",
    )
    return _item_out(db, student, "internships", internship_id)


@router.patch("/portfolio/projects/{project_id}", response_model=PortfolioItemOut)
def edit_project(project_id: int, payload: ProjectEdit, db: Session = Depends(get_db), student: User = Depends(gate)):
    svc.edit_project(db, student, project_id, payload.model_dump(exclude_unset=True))
    return _item_out(db, student, "projects", project_id)


# --- CA-06.23 / .24 placement --------------------------------------------------------------------
@router.get("/placement", response_model=PlacementTrackerOut)
def placement(db: Session = Depends(get_db), student: User = Depends(gate)):
    return svc.placement_tracker(db, student)


# --- CA-06.25 résumé PDF ---------------------------------------------------------------------------
@router.get("/resume/check", response_model=ResumeCheckOut)
def resume_check(db: Session = Depends(get_db), student: User = Depends(gate)):
    return resume_pdf.check(db, student)


@router.get("/resume.pdf")
def resume_download(
    include_unverified: bool = False,
    db: Session = Depends(get_db),
    student: User = Depends(gate),
    _quota: User = Depends(heavy_request),  # CA-10 quota (no-op while CA-10 is off)
):
    data = resume_pdf.resume_data(db, student, include_unverified)
    try:
        body = resume_pdf.render(data, svc.now_utc().date())
    except resume_pdf.ResumeGenerationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The résumé PDF could not be generated right now; please try again later",
        )
    name = resume_pdf.filename_for(student.full_name)
    return RawResponse(
        content=body,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"', **_NO_STORE},
    )


# --- CA-06.26 data export --------------------------------------------------------------------------
@router.get("/export/categories", response_model=list[ExportCategoryOut])
def export_categories(db: Session = Depends(get_db), student: User = Depends(gate)):
    return student_export.category_overview(db, student)


@router.get("/export")
def export(
    categories: str = Query(min_length=1, max_length=200),
    export_format: Literal["csv", "xlsx"] = Query(default="csv", alias="format"),
    db: Session = Depends(get_db),
    student: User = Depends(gate),
    _quota: User = Depends(heavy_request),  # CA-10 quota (no-op while CA-10 is off)
):
    keys = student_export.parse_categories(categories)
    body, media, filename = student_export.build(db, student, keys, export_format)
    record_audit(
        db,
        student,
        "student.data_export",
        f"Student #{student.id} exported {', '.join(keys)} as {export_format}",
        target_type="student",
        target_id=student.id,
    )
    db.commit()
    return RawResponse(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', **_NO_STORE},
    )
