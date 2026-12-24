"""CA-05 Teaching & Classroom Management ORM models (history / audit tables).

    attendance_records -> attendance_corrections (old/new status, reason, who, when)
    submissions        -> submission_revisions   (every earlier version, with its grade)
    submissions        -> grade_events           (every grade / correction / regrade)
    submissions        -> submission_attachments (uploaded files per revision)
    results            -> result_events          (draft save / publish / correction)

Every table carries ``tenant_id`` and is under FORCE RLS on Postgres (migration
d5e8f2a4c6b7). Rows are append-only in normal use: the application never
updates or deletes them. They cascade only with their parent row (whose own
deletion is already guarded: e.g. a section/subject with history cannot be
deleted since CA-04), so a whole-institute deletion still works.
Types are dialect-neutral (String + CHECK, no native enums) so the SQLite test
schema builds via ``create_all``.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

ATTENDANCE_STATUS_VALUES = ("present", "absent", "late")
GRADE_EVENT_KINDS = ("grade", "regrade", "correction")
RESULT_EVENT_KINDS = ("draft_save", "publish", "correction")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _tenant() -> Mapped[int]:
    return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)


def _actor(name: str) -> Mapped[int | None]:
    return mapped_column(ForeignKey("users.id", ondelete="SET NULL", name=name), nullable=True)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AttendanceCorrection(Base):
    """One change of an existing attendance record (the original row is kept)."""

    __tablename__ = "attendance_corrections"
    __table_args__ = (
        CheckConstraint(_in("old_status", ATTENDANCE_STATUS_VALUES), name="ck_attendance_corrections_old"),
        CheckConstraint(_in("new_status", ATTENDANCE_STATUS_VALUES), name="ck_attendance_corrections_new"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    attendance_record_id: Mapped[int] = mapped_column(
        ForeignKey("attendance_records.id", ondelete="CASCADE", name="fk_attendance_corrections_record"),
        nullable=False,
        index=True,
    )
    old_status: Mapped[str] = mapped_column(String(10), nullable=False)
    new_status: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    corrected_by_id: Mapped[int | None] = _actor("fk_attendance_corrections_actor")
    corrected_at: Mapped[datetime] = _created()


class SubmissionRevision(Base):
    """An earlier version of a submission, frozen when the student resubmits."""

    __tablename__ = "submission_revisions"
    __table_args__ = (
        UniqueConstraint("submission_id", "revision_no", name="uq_submission_revisions_no"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE", name="fk_submission_revisions_submission"),
        nullable=False,
        index=True,
    )
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_late: Mapped[bool | None] = mapped_column(nullable=True)
    marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    graded_by_id: Mapped[int | None] = _actor("fk_submission_revisions_grader")
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime] = _created()


class GradeEvent(Base):
    """One grading action on a submission (never updated or deleted)."""

    __tablename__ = "grade_events"
    __table_args__ = (CheckConstraint(_in("kind", GRADE_EVENT_KINDS), name="ck_grade_events_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE", name="fk_grade_events_submission"),
        nullable=False,
        index=True,
    )
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    old_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    new_marks: Mapped[float] = mapped_column(Float, nullable=False)
    old_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_id: Mapped[int | None] = _actor("fk_grade_events_actor")
    created_at: Mapped[datetime] = _created()


class SubmissionAttachment(Base):
    """A file attached to one revision of a submission (object kept for history)."""

    __tablename__ = "submission_attachments"
    __table_args__ = (
        UniqueConstraint("object_path", name="uq_submission_attachments_path"),
        Index("ix_submission_attachments_sub_rev", "submission_id", "revision_no"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE", name="fk_submission_attachments_submission"),
        nullable=False,
        index=True,
    )
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    # Server-generated: {tenant}/submission/{student}/{32-hex}-{safe name}.
    object_path: Mapped[str] = mapped_column(String(512), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by_id: Mapped[int | None] = _actor("fk_submission_attachments_uploader")
    created_at: Mapped[datetime] = _created()


class ResultEvent(Base):
    """One change to a subject result: draft save, publication or correction."""

    __tablename__ = "result_events"
    __table_args__ = (CheckConstraint(_in("kind", RESULT_EVENT_KINDS), name="ck_result_events_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    result_id: Mapped[int] = mapped_column(
        ForeignKey("results.id", ondelete="CASCADE", name="fk_result_events_result"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    old_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    new_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    old_max_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    new_max_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_id: Mapped[int | None] = _actor("fk_result_events_actor")
    created_at: Mapped[datetime] = _created()
