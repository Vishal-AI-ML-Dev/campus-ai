"""CA-05 Teaching & Classroom Management - authorization and workflow rules.

Everything here is used only while the feature is active for the caller's
institute (``enabled_for``: TEACHING_CLASSROOM_ENABLED on AND the institute in
TEACHING_CLASSROOM_TENANT_IDS). With the feature off, the existing routes keep
their exact previous behaviour and every /classroom route is a 404.

Authorization model (CA-05.1, enforcing the CA-04.11 faculty mappings)
----------------------------------------------------------------------
* The institute always comes from the authenticated user (never the request).
* Institute admin: every section / subject of their own institute.
* Teacher: a section is accessible when a ``faculty_section_assignments`` row
  or a section-specific ``faculty_subject_assignments`` row maps them to it.
  A (section, subject) pair additionally needs a subject mapping that is
  either for that section or subject-wide (section NULL). A subject-wide
  mapping alone grants no section.
* Attendance is the exception (Milestone 2, owner decision C): a teacher may
  mark, read and correct attendance for EVERY section of their own institute.
* Anything outside that scope - including another institute's ids - is a 404
  with the same body as a missing row, so ids cannot be probed.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from fastapi import Depends, HTTPException, status
from sqlalchemy import and_, or_, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import storage
from app.core.config import settings
from app.core.security import get_current_user
from app.models import (
    Assignment,
    AttendanceCorrection,
    AttendanceRecord,
    AttendanceStatus,
    FacultySectionAssignment,
    FacultySubjectAssignment,
    GradeEvent,
    NotificationType,
    Result,
    ResultEvent,
    Section,
    Subject,
    Submission,
    SubmissionAttachment,
    SubmissionRevision,
    SubmissionStatus,
    User,
    UserRole,
)
from app.routers.audit import record_audit
from app.services.notifications import notify

ASSIGNMENT_STATUSES = ("draft", "published", "closed", "archived")
LATE_POLICIES = ("allow", "reject")


# --- feature gate ---------------------------------------------------------------
def _allowed_tenant_ids(raw: str) -> frozenset[int]:
    """Parse the institute list. Empty or invalid entries enable nobody."""
    ids: set[int] = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if part.isascii() and part.isdecimal():
            ids.add(int(part))
    return frozenset(ids)


def enabled_for(user: User | None) -> bool:
    """Fail closed: master switch on AND the institute explicitly listed."""
    if user is None or not settings.TEACHING_CLASSROOM_ENABLED:
        return False
    return user.tenant_id in _allowed_tenant_ids(settings.TEACHING_CLASSROOM_TENANT_IDS)


def require_classroom_enabled(current_user: User = Depends(get_current_user)) -> User:
    """Router gate: every /classroom route is a 404 while the feature is off."""
    if not enabled_for(current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return current_user


# --- errors -----------------------------------------------------------------------
def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes for timezone=True columns; they are UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


# --- CA-05.1 teacher scope ----------------------------------------------------------
@dataclass
class Scope:
    """What one staff member may reach. ``all_sections`` = institute admin."""

    tenant_id: int
    all_sections: bool = False
    section_ids: set[int] = field(default_factory=set)
    subject_any: set[int] = field(default_factory=set)
    subject_sections: set[tuple[int, int]] = field(default_factory=set)

    @property
    def subject_ids(self) -> set[int]:
        return set(self.subject_any) | {s for s, _ in self.subject_sections}

    def has_section(self, section_id: int | None) -> bool:
        if section_id is None:
            return False
        return self.all_sections or section_id in self.section_ids

    def has_subject_in_section(self, subject_id: int, section_id: int) -> bool:
        if not self.has_section(section_id):
            return False
        if self.all_sections:
            return True
        return subject_id in self.subject_any or (subject_id, section_id) in self.subject_sections


def scope_for(db: Session, user: User) -> Scope:
    """Resolve the caller's classroom scope (admin: everything in the institute)."""
    scope = Scope(tenant_id=user.tenant_id)
    if user.role == UserRole.admin:
        scope.all_sections = True
        return scope
    if user.role != UserRole.teacher:
        return scope  # students / TPO / recruiters: no teaching scope
    scope.section_ids = set(
        db.scalars(
            select(FacultySectionAssignment.section_id).where(
                FacultySectionAssignment.tenant_id == user.tenant_id,
                FacultySectionAssignment.teacher_id == user.id,
            )
        )
    )
    for subject_id, section_id in db.execute(
        select(FacultySubjectAssignment.subject_id, FacultySubjectAssignment.section_id).where(
            FacultySubjectAssignment.tenant_id == user.tenant_id,
            FacultySubjectAssignment.teacher_id == user.id,
        )
    ):
        if section_id is None:
            scope.subject_any.add(subject_id)
        else:
            scope.subject_sections.add((subject_id, section_id))
            scope.section_ids.add(section_id)
    return scope


def assignment_visible(scope: Scope):
    """SQL condition: assignments the scope may see (section, and subject if set)."""
    if scope.all_sections:
        return true()
    subject_conds = [Assignment.subject_id.is_(None)]
    if scope.subject_any:
        subject_conds.append(Assignment.subject_id.in_(scope.subject_any))
    for subject_id, section_id in scope.subject_sections:
        subject_conds.append(and_(Assignment.subject_id == subject_id, Assignment.section_id == section_id))
    return and_(Assignment.section_id.in_(scope.section_ids or {0}), or_(*subject_conds))


def section_ids_filter(scope: Scope) -> set[int] | None:
    """None = no restriction (admin); otherwise the explicit section set."""
    return None if scope.all_sections else set(scope.section_ids)


def require_section(db: Session, user: User, section_id: int, scope: Scope | None = None) -> Section:
    """The section, if it is in the caller's institute and scope - else 404."""
    section = db.get(Section, section_id)
    if section is None or section.tenant_id != user.tenant_id:
        raise not_found("Section")
    scope = scope or scope_for(db, user)
    if not scope.has_section(section.id):
        raise not_found("Section")
    return section


def require_attendance_section(db: Session, user: User, section_id: int) -> Section:
    """Attendance only (Milestone 2, owner decision C): any section of the
    caller's OWN institute, assigned or not. Another institute's id is a 404.

    Every other classroom action keeps the CA-05.1 assigned-section scope.
    """
    section = db.get(Section, section_id)
    if (
        section is None
        or section.tenant_id != user.tenant_id
        or user.role not in (UserRole.teacher, UserRole.admin)
    ):
        raise not_found("Section")
    return section


def can_manage_attendance(user: User, rec: AttendanceRecord) -> bool:
    return rec.tenant_id == user.tenant_id and user.role in (UserRole.teacher, UserRole.admin)


def require_subject_in_section(
    db: Session, user: User, section: Section, subject_id: int, scope: Scope | None = None
) -> Subject:
    """A subject the caller may teach in ``section`` (same institute and department)."""
    subject = db.get(Subject, subject_id)
    if subject is None or subject.tenant_id != user.tenant_id:
        raise not_found("Subject")
    scope = scope or scope_for(db, user)
    if not scope.has_subject_in_section(subject.id, section.id):
        raise not_found("Subject")
    if subject.department_id != section.department_id:
        raise unprocessable("This subject is not taught in the section's department")
    return subject


def require_assignment(db: Session, user: User, assignment_id: int, scope: Scope | None = None) -> Assignment:
    """An assignment the caller may manage (its section, and its subject if set)."""
    a = db.get(Assignment, assignment_id)
    if a is None or a.tenant_id != user.tenant_id:
        raise not_found("Assignment")
    scope = scope or scope_for(db, user)
    if not scope.has_section(a.section_id):
        raise not_found("Assignment")
    if a.subject_id is not None and not scope.has_subject_in_section(a.subject_id, a.section_id):
        raise not_found("Assignment")
    return a


def require_submission(db: Session, user: User, submission_id: int, *, lock: bool = False) -> tuple[Submission, Assignment]:
    stmt = select(Submission).where(Submission.id == submission_id)
    if lock:
        stmt = stmt.with_for_update()
    sub = db.scalar(stmt)
    if sub is None or sub.tenant_id != user.tenant_id:
        raise not_found("Submission")
    try:
        a = require_assignment(db, user, sub.assignment_id)
    except HTTPException:
        raise not_found("Submission")
    return sub, a


def can_manage_section(db: Session, user: User, section_id: int | None) -> bool:
    if section_id is None:
        return user.role == UserRole.admin
    return scope_for(db, user).has_section(section_id)


def section_students(db: Session, tenant_id: int, section_id: int, *, active_only: bool = True):
    stmt = select(User).where(
        User.tenant_id == tenant_id,
        User.role == UserRole.student,
        User.section_id == section_id,
        User.approval_pending.is_(False),
    )
    if active_only:
        stmt = stmt.where(User.is_active.is_(True))
    return stmt.order_by(User.full_name, User.id)


# --- CA-05.3 / 05.4 attendance ---------------------------------------------------------
def validate_attendance_students(db: Session, staff: User, section_id: int, student_ids: set[int]) -> None:
    """Every id must be an active student of the caller's institute IN this section."""
    ok = set(
        db.scalars(
            select(User.id).where(
                User.id.in_(student_ids),
                User.tenant_id == staff.tenant_id,
                User.role == UserRole.student,
                User.is_active.is_(True),
                User.section_id == section_id,
            )
        )
    )
    if ok != student_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more student_id values are invalid for this section",
        )


def record_attendance_change(
    db: Session, actor: User, rec: AttendanceRecord, new_status: AttendanceStatus, reason: str
) -> AttendanceCorrection | None:
    """Change an existing record, keeping the old value in attendance_corrections."""
    old = rec.status
    if old == new_status:
        return None
    corr = AttendanceCorrection(
        tenant_id=rec.tenant_id,
        attendance_record_id=rec.id,
        old_status=old.value,
        new_status=new_status.value,
        reason=reason,
        corrected_by_id=actor.id,
    )
    db.add(corr)
    rec.status = new_status
    rec.marked_by_id = actor.id
    record_audit(
        db,
        actor,
        action="attendance.correct",
        summary=f"Attendance #{rec.id} ({rec.date}) {old.value} -> {new_status.value}",
        target_type="attendance_record",
        target_id=rec.id,
    )
    return corr


def correct_attendance(db: Session, actor: User, record_id: int, new_status: AttendanceStatus, reason: str):
    rec = db.scalar(select(AttendanceRecord).where(AttendanceRecord.id == record_id).with_for_update())
    if rec is None or not can_manage_attendance(actor, rec):
        raise not_found("Attendance record")
    if rec.status == new_status:
        raise conflict(f"The record is already {new_status.value}")
    corr = record_attendance_change(db, actor, rec, new_status, reason)
    db.commit()
    db.refresh(rec)
    return rec, corr


# --- CA-05.5 / 05.6 assignments ------------------------------------------------------------
def validate_deadline(due: datetime, late_policy: str, late_until: datetime | None) -> None:
    due = aware(due)
    if late_policy not in LATE_POLICIES:
        raise unprocessable("late_policy must be 'allow' or 'reject'")
    if late_until is not None:
        if late_policy != "allow":
            raise unprocessable("late_until is only used with late_policy 'allow'")
        if aware(late_until) <= due:
            raise unprocessable("late_until must be after the due date")


def submission_window(a: Assignment, now: datetime | None = None) -> tuple[bool, bool, str | None]:
    """(accepting, late, reason_if_not). The server clock decides - never the client."""
    now = now or now_utc()
    if a.status != "published":
        return False, False, f"The assignment is {a.status}"
    due = aware(a.due_date)
    if now <= due:
        return True, False, None
    if a.late_policy == "reject":
        return False, True, "The deadline has passed"
    late_until = aware(a.late_until)
    if late_until is not None and now > late_until:
        return False, True, "The late-submission window has closed"
    return True, True, None


def has_graded_work(db: Session, assignment_id: int) -> bool:
    return (
        db.scalar(
            select(Submission.id)
            .where(Submission.assignment_id == assignment_id, Submission.status == SubmissionStatus.graded)
            .limit(1)
        )
        is not None
    )


def has_submissions(db: Session, assignment_id: int) -> bool:
    return db.scalar(select(Submission.id).where(Submission.assignment_id == assignment_id).limit(1)) is not None


# --- CA-05.7 attachments ---------------------------------------------------------------------
# extension -> (canonical content type, accepted declared types, signature check)
_ZIP_SIG = (b"PK\x03\x04",)
ATTACHMENT_TYPES: dict[str, tuple[str, set[str], tuple[bytes, ...] | None]] = {
    ".pdf": ("application/pdf", {"application/pdf"}, (b"%PDF-",)),
    ".png": ("image/png", {"image/png"}, (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", {"image/jpeg", "image/pjpeg"}, (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", {"image/jpeg", "image/pjpeg"}, (b"\xff\xd8\xff",)),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
        _ZIP_SIG,
    ),
    ".pptx": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
        _ZIP_SIG,
    ),
    ".xlsx": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
        _ZIP_SIG,
    ),
    ".zip": ("application/zip", {"application/zip", "application/x-zip-compressed"}, _ZIP_SIG),
    ".txt": ("text/plain", {"text/plain"}, None),  # checked as UTF-8 text below
}
# Browsers sometimes send a generic type; the extension + signature still decide.
_GENERIC_TYPES = {"application/octet-stream", ""}


@dataclass
class ValidatedFile:
    filename: str
    content_type: str
    data: bytes
    sha256: str


def validate_attachment(filename: str, declared_type: str | None, data: bytes) -> ValidatedFile:
    """Extension allow-list + declared MIME + content signature + size (server side)."""
    max_bytes = int(settings.CLASSROOM_ATTACHMENT_MAX_BYTES)
    if len(data) == 0:
        raise unprocessable("The file is empty")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"The file is larger than {max_bytes // (1024 * 1024)} MB",
        )
    safe = storage.sanitize_filename(filename or "")
    ext = os.path.splitext(safe)[1].lower()
    spec = ATTACHMENT_TYPES.get(ext)
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="File type not allowed. Allowed: " + ", ".join(sorted(ATTACHMENT_TYPES)),
        )
    canonical, accepted, sigs = spec
    declared = (declared_type or "").split(";")[0].strip().lower()
    if declared not in accepted and declared not in _GENERIC_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="The file's content type does not match its extension",
        )
    if sigs is not None:
        if not any(data.startswith(sig) for sig in sigs):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="The file content does not match its type",
            )
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        if text is None or "\x00" in text:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="The file content does not match its type",
            )
    return ValidatedFile(
        filename=safe, content_type=canonical, data=data, sha256=hashlib.sha256(data).hexdigest()
    )


def attachment_path(tenant_id: int, student_id: int, filename: str) -> str:
    """Server-generated object path; the client never supplies a storage path."""
    return storage.build_object_path(tenant_id=tenant_id, kind="submission", user_id=student_id, filename=filename)


def current_attachment(db: Session, sub: Submission) -> SubmissionAttachment | None:
    return db.scalar(
        select(SubmissionAttachment)
        .where(
            SubmissionAttachment.submission_id == sub.id,
            SubmissionAttachment.revision_no == sub.revision_no,
        )
        .order_by(SubmissionAttachment.id.desc())
        .limit(1)
    )


# --- CA-05.8 / 05.11 student submission ----------------------------------------------------
def submit(
    db: Session,
    student: User,
    assignment_id: int,
    content: str | None,
    link: str | None,
    file: ValidatedFile | None = None,
    *,
    legacy: bool = False,
) -> Submission:
    """Submit or resubmit. Never erases a grade without keeping it in history.

    ``legacy=True`` is the feature-OFF path of the existing POST
    /assignments/{id}/submit: no deadline/late policy, no link-scheme rule and
    no files (exactly as before), but the same data protection - a graded
    submission is locked (409) and every earlier version is archived in
    submission_revisions instead of being overwritten.
    """
    a = db.get(Assignment, assignment_id)
    if a is None or a.tenant_id != student.tenant_id or a.status == "draft":
        raise not_found("Assignment")
    if student.role != UserRole.student or student.section_id != a.section_id:
        # Same answer as the legacy route for a non-member.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only students of this section can submit")
    if legacy:
        # Unchanged legacy validation (raw values, text or link required).
        if not (content or link):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide submission text or a link")
        now = now_utc()
        late = None  # CA-05.6 late status is recorded only with the feature on
    else:
        content = (content or "").strip() or None
        link = (link or "").strip() or None
        if link is not None and not link.lower().startswith(("http://", "https://")):
            raise unprocessable("The link must start with http:// or https://")
        if not (content or link or file):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide submission text, a link or a file")
        now = now_utc()
        accepting, late, why = submission_window(a, now)
        if not accepting:
            raise conflict(why or "Submissions are closed")
    if file is not None and not storage.storage_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="File storage is not configured on this server."
        )

    existing = db.scalar(
        select(Submission)
        .where(Submission.assignment_id == a.id, Submission.student_id == student.id)
        .with_for_update()
    )
    if existing is not None and existing.status == SubmissionStatus.graded and not existing.resubmission_allowed:
        raise conflict(
            "This submission has been graded and is locked; your grade and feedback are kept."
            if legacy
            else "This submission has been graded. Ask your teacher to allow a resubmission."
        )

    object_path: str | None = None
    if file is not None:
        object_path = attachment_path(student.tenant_id, student.id, file.filename)
        try:
            storage.upload_object(object_path, file.data, file.content_type)
        except storage.StorageError:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Could not store the file. Please try again.")

    try:
        if existing is None:
            record = Submission(
                tenant_id=student.tenant_id,
                assignment_id=a.id,
                student_id=student.id,
                content=content,
                link=link,
                status=SubmissionStatus.submitted,
                submitted_at=now,
                revision_no=1,
                is_late=late,
            )
            db.add(record)
            db.flush()
        else:
            record = existing
            # Freeze the current version (with its grade) before replacing it.
            db.add(
                SubmissionRevision(
                    tenant_id=record.tenant_id,
                    submission_id=record.id,
                    revision_no=record.revision_no,
                    content=record.content,
                    link=record.link,
                    status=record.status.value,
                    submitted_at=record.submitted_at,
                    is_late=record.is_late,
                    marks=record.marks,
                    feedback=record.feedback,
                    graded_by_id=record.graded_by_id,
                    graded_at=record.graded_at,
                )
            )
            was_graded = record.status == SubmissionStatus.graded
            record.revision_no = record.revision_no + 1
            record.content = content
            record.link = link
            record.status = SubmissionStatus.submitted
            record.submitted_at = now
            record.is_late = late
            record.resubmission_allowed = False
            if was_graded:
                # The grade stays in submission_revisions / grade_events; the
                # new version waits for an explicit regrade.
                record.marks = None
                record.feedback = None
                record.graded_by_id = None
                record.graded_at = None
                record_audit(
                    db,
                    student,
                    action="submission.resubmit_after_grade",
                    summary=f"Resubmitted graded submission #{record.id} (now version {record.revision_no})",
                    target_type="submission",
                    target_id=record.id,
                )
        if file is not None:
            db.add(
                SubmissionAttachment(
                    tenant_id=record.tenant_id,
                    submission_id=record.id,
                    revision_no=record.revision_no,
                    object_path=object_path,
                    filename=file.filename,
                    content_type=file.content_type,
                    size_bytes=len(file.data),
                    sha256=file.sha256,
                    uploaded_by_id=student.id,
                )
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        if object_path:
            storage.delete_object(object_path)  # orphan cleanup
        raise conflict("A submission was saved at the same time. Please refresh and try again.")
    except Exception:
        db.rollback()
        if object_path:
            storage.delete_object(object_path)  # orphan cleanup
        raise
    db.refresh(record)
    return record


# --- CA-05.9 / 05.10 grading ------------------------------------------------------------------
def _grade_notify(db: Session, staff: User, sub: Submission, a: Assignment, marks: float, feedback: str | None, title: str):
    if sub.student_id != staff.id:
        notify(
            db,
            tenant_id=staff.tenant_id,
            user_id=sub.student_id,
            type=NotificationType.submission_graded.value,
            title=f"{title}: {marks:g}/{a.max_marks:g}",
            body=feedback or None,
            link="/assignments",
            actor_id=staff.id,
        )


def grade(db: Session, staff: User, submission_id: int, marks: float, feedback: str | None) -> Submission:
    """First grade of the current version. A graded version needs a correction."""
    sub, a = require_submission(db, staff, submission_id, lock=True)
    if marks < 0 or marks > a.max_marks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Marks cannot exceed the assignment max of {a.max_marks:g}",
        )
    if sub.status == SubmissionStatus.graded:
        raise conflict("Already graded. Use a grade correction with a reason.")
    feedback = (feedback or "").strip() or None
    kind = "regrade" if _was_graded_before(db, sub.id) else "grade"
    db.add(
        GradeEvent(
            tenant_id=sub.tenant_id,
            submission_id=sub.id,
            revision_no=sub.revision_no,
            kind=kind,
            old_marks=None,
            new_marks=marks,
            old_feedback=None,
            new_feedback=feedback,
            actor_id=staff.id,
        )
    )
    sub.marks = marks
    sub.feedback = feedback
    sub.status = SubmissionStatus.graded
    sub.graded_by_id = staff.id
    sub.graded_at = now_utc()
    record_audit(
        db,
        staff,
        action=f"submission.{kind}",
        summary=f"{kind.capitalize()}d submission #{sub.id} (version {sub.revision_no}): {marks:g}/{a.max_marks:g}",
        target_type="submission",
        target_id=sub.id,
    )
    _grade_notify(db, staff, sub, a, marks, feedback, "Submission graded")
    db.commit()
    db.refresh(sub)
    return sub


def _was_graded_before(db: Session, submission_id: int) -> bool:
    return db.scalar(select(GradeEvent.id).where(GradeEvent.submission_id == submission_id).limit(1)) is not None


def record_legacy_grade(db: Session, staff: User, sub: Submission, marks: float, feedback: str | None) -> None:
    """History for the feature-off grading route (its behaviour is unchanged)."""
    if sub.status == SubmissionStatus.graded:
        kind = "correction"
    elif _was_graded_before(db, sub.id):
        kind = "regrade"
    else:
        kind = "grade"
    db.add(
        GradeEvent(
            tenant_id=sub.tenant_id,
            submission_id=sub.id,
            revision_no=sub.revision_no,
            kind=kind,
            old_marks=sub.marks if kind == "correction" else None,
            new_marks=marks,
            old_feedback=sub.feedback if kind == "correction" else None,
            new_feedback=feedback,
            actor_id=staff.id,
        )
    )
    record_audit(
        db,
        staff,
        action="submission.grade_correct" if kind == "correction" else f"submission.{kind}",
        summary=(
            f"Changed grade of submission #{sub.id}: {sub.marks:g} -> {marks:g}"
            if kind == "correction"
            else f"Graded submission #{sub.id} (version {sub.revision_no}): {marks:g}"
        ),
        target_type="submission",
        target_id=sub.id,
    )


def correct_grade(
    db: Session,
    staff: User,
    submission_id: int,
    marks: float,
    feedback: str | None,
    reason: str,
    expected_marks: float | None,
) -> Submission:
    """Change an existing grade. Old and new values kept; stale edits refused."""
    sub, a = require_submission(db, staff, submission_id, lock=True)
    if sub.status != SubmissionStatus.graded:
        raise conflict("Only a graded submission can be corrected")
    if marks < 0 or marks > a.max_marks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Marks cannot exceed the assignment max of {a.max_marks:g}",
        )
    if expected_marks is not None and sub.marks != expected_marks:
        raise conflict("The grade was changed by someone else. Reload and try again.")
    feedback = (feedback or "").strip() or None
    if marks == sub.marks and feedback == sub.feedback:
        raise conflict("Nothing to change")
    db.add(
        GradeEvent(
            tenant_id=sub.tenant_id,
            submission_id=sub.id,
            revision_no=sub.revision_no,
            kind="correction",
            old_marks=sub.marks,
            new_marks=marks,
            old_feedback=sub.feedback,
            new_feedback=feedback,
            reason=reason,
            actor_id=staff.id,
        )
    )
    old = sub.marks
    sub.marks = marks
    sub.feedback = feedback
    sub.graded_by_id = staff.id
    sub.graded_at = now_utc()
    record_audit(
        db,
        staff,
        action="submission.grade_correct",
        summary=f"Corrected grade of submission #{sub.id}: {old:g} -> {marks:g}",
        target_type="submission",
        target_id=sub.id,
    )
    _grade_notify(db, staff, sub, a, marks, feedback, "Grade corrected")
    db.commit()
    db.refresh(sub)
    return sub


def allow_resubmission(db: Session, staff: User, submission_id: int, allow: bool) -> Submission:
    sub, a = require_submission(db, staff, submission_id, lock=True)
    if allow and sub.status != SubmissionStatus.graded:
        raise conflict("Only a graded submission needs a resubmission permission")
    if sub.resubmission_allowed == allow:
        db.rollback()
        return sub
    sub.resubmission_allowed = allow
    record_audit(
        db,
        staff,
        action="submission.allow_resubmission" if allow else "submission.revoke_resubmission",
        summary=f"{'Allowed' if allow else 'Withdrew'} one resubmission of submission #{sub.id}",
        target_type="submission",
        target_id=sub.id,
    )
    db.commit()
    db.refresh(sub)
    return sub


# --- CA-05.12 results -------------------------------------------------------------------------
def grade_point_for(percentage: float) -> float:
    from app.routers.academics import grade_point_for as gp  # one slab table

    return gp(percentage)


def require_result_scope(db: Session, staff: User, student_id: int, subject_id: int) -> tuple[User, Subject]:
    """Student + subject the caller may grade: subject taught by them in the student's section."""
    subject = db.get(Subject, subject_id)
    if subject is None or subject.tenant_id != staff.tenant_id:
        raise not_found("Subject")
    student = db.get(User, student_id)
    if (
        student is None
        or student.tenant_id != staff.tenant_id
        or student.role != UserRole.student
        or student.approval_pending
    ):
        raise not_found("Student")
    scope = scope_for(db, staff)
    if not scope.all_sections:
        if student.section_id is None or not scope.has_subject_in_section(subject.id, student.section_id):
            raise not_found("Student")
    return student, subject


def save_result_draft(db: Session, staff: User, student_id: int, subject_id: int, marks: float, max_marks: float) -> Result:
    if marks > max_marks:
        raise unprocessable("marks_obtained cannot exceed max_marks")
    student, subject = require_result_scope(db, staff, student_id, subject_id)
    existing = db.scalar(
        select(Result)
        .where(Result.tenant_id == staff.tenant_id, Result.student_id == student.id, Result.subject_id == subject.id)
        .with_for_update()
    )
    gp = grade_point_for(marks / max_marks * 100)
    if existing is not None and existing.status == "published":
        raise conflict("This result is published. Use a result correction with a reason.")
    if existing is None:
        record = Result(
            tenant_id=staff.tenant_id,
            student_id=student.id,
            subject_id=subject.id,
            marks_obtained=marks,
            max_marks=max_marks,
            grade_point=gp,
            status="draft",
        )
        db.add(record)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise conflict("A result was saved at the same time. Please reload.")
        old_marks = old_max = None
    else:
        record = existing
        old_marks, old_max = record.marks_obtained, record.max_marks
        record.marks_obtained, record.max_marks, record.grade_point = marks, max_marks, gp
        record.updated_at = now_utc()
    db.add(
        ResultEvent(
            tenant_id=record.tenant_id,
            result_id=record.id,
            kind="draft_save",
            old_marks=old_marks,
            new_marks=marks,
            old_max_marks=old_max,
            new_max_marks=max_marks,
            actor_id=staff.id,
        )
    )
    db.commit()
    db.refresh(record)
    return record


def publish_results(db: Session, staff: User, subject_id: int, section_id: int) -> list[Result]:
    section = require_section(db, staff, section_id)
    subject = require_subject_in_section(db, staff, section, subject_id)
    rows = list(
        db.scalars(
            select(Result)
            .join(User, User.id == Result.student_id)
            .where(
                Result.tenant_id == staff.tenant_id,
                Result.subject_id == subject.id,
                Result.status == "draft",
                User.section_id == section.id,
            )
            .with_for_update(of=Result)
        )
    )
    if not rows:
        raise conflict("There are no draft results to publish for this subject and section")
    now = now_utc()
    for r in rows:
        r.status = "published"
        r.published_at = now
        r.published_by_id = staff.id
        db.add(
            ResultEvent(
                tenant_id=r.tenant_id,
                result_id=r.id,
                kind="publish",
                new_marks=r.marks_obtained,
                new_max_marks=r.max_marks,
                actor_id=staff.id,
            )
        )
        notify(
            db,
            tenant_id=staff.tenant_id,
            user_id=r.student_id,
            type=NotificationType.results_published.value,
            title=f"Result published: {subject.code}",
            link="/academics",
            actor_id=staff.id,
        )
    record_audit(
        db,
        staff,
        action="result.publish",
        summary=f"Published {len(rows)} result(s) for subject {subject.code} in section #{section.id}",
        target_type="subject",
        target_id=subject.id,
    )
    db.commit()
    return rows


def correct_result(
    db: Session, staff: User, result_id: int, marks: float, max_marks: float, reason: str, expected_marks: float | None
) -> Result:
    r = db.scalar(select(Result).where(Result.id == result_id).with_for_update())
    if r is None or r.tenant_id != staff.tenant_id:
        raise not_found("Result")
    try:
        require_result_scope(db, staff, r.student_id, r.subject_id)
    except HTTPException:
        raise not_found("Result")
    if r.status != "published":
        raise conflict("A draft result is edited directly; corrections apply to published results")
    if marks > max_marks:
        raise unprocessable("marks_obtained cannot exceed max_marks")
    if expected_marks is not None and r.marks_obtained != expected_marks:
        raise conflict("The result was changed by someone else. Reload and try again.")
    if marks == r.marks_obtained and max_marks == r.max_marks:
        raise conflict("Nothing to change")
    db.add(
        ResultEvent(
            tenant_id=r.tenant_id,
            result_id=r.id,
            kind="correction",
            old_marks=r.marks_obtained,
            new_marks=marks,
            old_max_marks=r.max_marks,
            new_max_marks=max_marks,
            reason=reason,
            actor_id=staff.id,
        )
    )
    old = r.marks_obtained
    r.marks_obtained, r.max_marks = marks, max_marks
    r.grade_point = grade_point_for(marks / max_marks * 100)
    r.updated_at = now_utc()
    record_audit(
        db,
        staff,
        action="result.correct",
        summary=f"Corrected published result #{r.id}: {old:g} -> {marks:g} / {max_marks:g}",
        target_type="result",
        target_id=r.id,
    )
    db.commit()
    db.refresh(r)
    return r


# --- small helpers for reports -----------------------------------------------------------------
def today() -> date:
    return now_utc().date()
