"""Milestone 2: Smart Timetable - one-day lecture adjustments (+ RLS).

The weekly timetable (``timetable_entries``) and the teacher-subject mappings
are never changed. An accepted adjustment is an overlay for ONE date.
"""

from datetime import date, datetime, time

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_ACTIVE = text("status IN ('pending', 'accepted')")


def _tenant() -> Mapped[int]:
    return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)


def _user(nullable: bool = True, index: bool = False) -> Mapped[int | None]:
    return mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=nullable, index=index)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LectureAdjustment(Base):
    """One lecture (timetable slot + date) for which a substitute is sought."""

    __tablename__ = "lecture_adjustments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'cancelled', 'closed')",
            name="ck_lecture_adjustments_status",
        ),
        # Duplicate requests: at most one live adjustment per lecture.
        Index("uq_lecture_adjustments_active", "timetable_entry_id", "date", unique=True,
              postgresql_where=_ACTIVE, sqlite_where=_ACTIVE),
        Index("ix_lecture_adjustments_tenant_date", "tenant_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    timetable_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("timetable_entries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # The lecture as it was when requested; acceptance requires it unchanged.
    date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    room: Mapped[str | None] = mapped_column(String(100), nullable=True)
    original_teacher_id: Mapped[int | None] = _user()
    requested_by_id: Mapped[int | None] = _user()
    substitute_id: Mapped[int | None] = _user(index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    # pending | accepted | declined (every teacher asked said no) | cancelled |
    # closed (the lecture changed or started before anyone accepted)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Readable snapshots (names included) that outlive deleted accounts.
    previous_state: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = _created()


class LectureAdjustmentOffer(Base):
    """One eligible, free teacher asked to take the lecture."""

    __tablename__ = "lecture_adjustment_offers"
    __table_args__ = (
        UniqueConstraint("adjustment_id", "teacher_id", name="uq_lecture_adjustment_offers_teacher"),
        CheckConstraint(
            "status IN ('offered', 'accepted', 'rejected', 'unavailable', 'withdrawn')",
            name="ck_lecture_adjustment_offers_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    adjustment_id: Mapped[int] = mapped_column(
        ForeignKey("lecture_adjustments.id", ondelete="CASCADE"), nullable=False
    )
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="offered")
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LectureAdjustmentEvent(Base):
    """Append-only history shown in the admin audit view."""

    __tablename__ = "lecture_adjustment_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = _tenant()
    adjustment_id: Mapped[int] = mapped_column(
        ForeignKey("lecture_adjustments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[int | None] = _user()
    actor_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # True for changes the system made by itself (e.g. applying an acceptance).
    system_generated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created()
