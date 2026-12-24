"""Assignments module.

  * TEACHER/ADMIN: create assignments for a section, list them, view every
    submission, and grade each one (marks + feedback).
  * STUDENT: see their own section's assignments (with their submission state),
    submit/re-submit work, and read their grade + feedback.

Mounted under the `/assignments` prefix by `main.py`.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from pagination import Pagination, paginate, pagination_params
from app.services.notifications import notify
from app.services import student_experience
from app.models import (
    Assignment,
    NotificationType,
    Subject,
    Submission,
    SubmissionStatus,
    User,
    UserRole,
)
from app.schemas import (
    AssignmentCreate,
    AssignmentOut,
    AssignmentWithStatusOut,
    SubmissionCreate,
    SubmissionGrade,
    SubmissionOut,
)
from app.core.security import (
    get_current_tenant_id,
    get_current_user,
    get_scoped_section,
    require_roles,
)
from app.services import classroom

router = APIRouter(prefix="/assignments", tags=["assignments"])

# Posting + grading is staff work (teacher or admin).
staff_only = require_roles(UserRole.teacher, UserRole.admin)


@router.post(
    "", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED
)
def create_assignment(
    payload: AssignmentCreate,
    db: Session = Depends(get_db),
    staff: User = Depends(staff_only),
) -> Assignment:
    """Create an assignment for a section (optionally tied to a subject)."""
    if classroom.enabled_for(staff):
        # CA-05.1/.5: assigned section (+ subject taught there), valid deadline.
        sec = classroom.require_section(db, staff, payload.section_id)
        if payload.subject_id is not None:
            classroom.require_subject_in_section(db, staff, sec, payload.subject_id)
        if classroom.aware(payload.due_date) <= classroom.now_utc():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The due date must be in the future",
            )
    section = get_scoped_section(db, payload.section_id, staff.tenant_id)
    if section is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Section not found"
        )
    if (
        payload.subject_id is not None
        and db.get(Subject, payload.subject_id) is None
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found"
        )
    assignment = Assignment(
        tenant_id=staff.tenant_id,
        section_id=payload.section_id,
        subject_id=payload.subject_id,
        title=payload.title,
        description=payload.description,
        due_date=payload.due_date,
        max_marks=payload.max_marks,
        created_by_id=staff.id,
    )
    db.add(assignment)
    db.flush()
    # CA-06.14: tell the section's students (no-op unless CA-06 is on).
    student_experience.notify_assignment_published(db, staff, assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


@router.get(
    "",
    response_model=list[AssignmentOut],
)
def list_assignments(
    response: Response,
    section_id: int | None = None,
    db: Session = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
    page: Pagination = Depends(pagination_params),
    staff: User = Depends(staff_only),
) -> list[Assignment]:
    """List assignments (staff), optionally filtered to one section.

    Tenant-scoped: staff only see their own institute's assignments.
    """
    stmt = select(Assignment).where(Assignment.tenant_id == tenant_id)
    if classroom.enabled_for(staff):
        # CA-05.1: a teacher lists only their assigned sections.
        stmt = stmt.where(
            classroom.assignment_visible(classroom.scope_for(db, staff))
        )
    if section_id is not None:
        stmt = stmt.where(Assignment.section_id == section_id)
    return list(
        paginate(db, response, stmt.order_by(Assignment.due_date.desc()), page)
    )


@router.get("/me", response_model=list[AssignmentWithStatusOut])
def my_assignments(
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    page: Pagination = Depends(pagination_params),
) -> list[AssignmentWithStatusOut]:
    """The logged-in student's section assignments + their submission state."""
    if current_user.section_id is None:
        response.headers["X-Total-Count"] = "0"
        return []
    stmt = (
        select(Assignment)
        .where(
            Assignment.section_id == current_user.section_id,
            Assignment.tenant_id == current_user.tenant_id,
            # CA-05.5: a draft is never visible to students (no pre-CA-05
            # row is a draft, so this changes nothing for existing data).
            Assignment.status != "draft",
        )
        .order_by(Assignment.due_date.desc())
    )
    assignments = list(paginate(db, response, stmt, page))
    if not assignments:
        return []
    subs = {
        s.assignment_id: s
        for s in db.scalars(
            select(Submission).where(
                Submission.student_id == current_user.id,
                Submission.assignment_id.in_([a.id for a in assignments]),
            )
        )
    }
    out: list[AssignmentWithStatusOut] = []
    for a in assignments:
        item = AssignmentWithStatusOut.model_validate(a)
        sub = subs.get(a.id)
        if sub is not None:
            item.submitted = True
            item.submission_status = sub.status
            item.marks = sub.marks
        out.append(item)
    return out


@router.post("/{assignment_id}/submit", response_model=SubmissionOut)
def submit_assignment(
    assignment_id: int,
    payload: SubmissionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Submission:
    """Submit (or re-submit) work. Students only, and only for an assignment in
    their own section. Re-submitting an UNGRADED submission replaces it (the
    previous version is archived in submission_revisions); a GRADED submission
    is locked (409) so marks and feedback are never erased (CA-05.11).

    CA-05 (feature on): deadline / late policy decided by the server, a graded
    submission is locked unless the teacher allowed a resubmission, and every
    earlier version is kept with its grade (submission_revisions)."""
    if classroom.enabled_for(current_user):
        return classroom.submit(
            db, current_user, assignment_id, payload.content, payload.link
        )
    # CA-05.11 (feature off as well): never erase a grade. A graded submission
    # is locked (409, grade + feedback untouched); an ungraded resubmission
    # archives the previous version in submission_revisions.
    return classroom.submit(
        db, current_user, assignment_id, payload.content, payload.link, legacy=True
    )

@router.get("/{assignment_id}/my-submission", response_model=SubmissionOut)
def my_submission(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Submission:
    """The logged-in student's submission for one assignment (404 if none)."""
    sub = db.scalar(
        select(Submission).where(
            Submission.assignment_id == assignment_id,
            Submission.student_id == current_user.id,
        )
    )
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No submission yet"
        )
    return sub


@router.get(
    "/{assignment_id}/submissions",
    response_model=list[SubmissionOut],
)
def list_submissions(
    assignment_id: int,
    response: Response,
    db: Session = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
    page: Pagination = Depends(pagination_params),
    staff: User = Depends(staff_only),
) -> list[Submission]:
    """All submissions for an assignment (teacher grading view).

    Tenant-scoped: staff can only open assignments from their own institute.
    """
    if classroom.enabled_for(staff):
        classroom.require_assignment(db, staff, assignment_id)  # CA-05.1
    assignment = db.get(Assignment, assignment_id)
    if assignment is None or assignment.tenant_id != tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found"
        )
    stmt = (
        select(Submission)
        .where(Submission.assignment_id == assignment_id)
        .order_by(Submission.submitted_at)
    )
    return list(paginate(db, response, stmt, page))


@router.patch(
    "/submissions/{submission_id}/grade", response_model=SubmissionOut
)
def grade_submission(
    submission_id: int,
    payload: SubmissionGrade,
    db: Session = Depends(get_db),
    staff: User = Depends(staff_only),
) -> Submission:
    """Assign marks + feedback to a submission (teacher/admin).

    CA-05 (feature on): only an assigned teacher/admin; first grade only (a
    graded version is changed through the audited correction route)."""
    if classroom.enabled_for(staff):
        return classroom.grade(db, staff, submission_id, payload.marks, payload.feedback)
    sub = db.get(Submission, submission_id)
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found"
        )
    assignment = db.get(Assignment, sub.assignment_id)
    # Tenant guard: staff can only grade submissions in their own institute.
    if assignment is None or assignment.tenant_id != staff.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found"
        )
    if payload.marks > assignment.max_marks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Marks cannot exceed the assignment max of {assignment.max_marks}",
        )
    # CA-05.10/.11 (feature off): the legacy route keeps working, but every
    # grade - including an overwrite of an existing grade - is kept in
    # grade_events with the old and new values, and audited.
    classroom.record_legacy_grade(db, staff, sub, payload.marks, payload.feedback)
    sub.marks = payload.marks
    sub.feedback = payload.feedback
    sub.status = SubmissionStatus.graded
    sub.graded_by_id = staff.id
    sub.graded_at = datetime.now(timezone.utc)
    # Notify the student that their submission was graded.
    if sub.student_id != staff.id:
        notify(
            db,
            tenant_id=staff.tenant_id,
            user_id=sub.student_id,
            type=NotificationType.submission_graded.value,
            title=f"Submission graded: {payload.marks}/{assignment.max_marks}",
            body=payload.feedback or None,
            link="/assignments",
            actor_id=staff.id,
        )
    db.commit()
    db.refresh(sub)
    return sub
