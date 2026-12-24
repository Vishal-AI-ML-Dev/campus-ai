"""Milestone 2: reviewed institute onboarding (owner decision A) - platform level.

These tables belong to CampusAI, not to an institute. On Postgres they are only
visible to a transaction that opened the platform scope
(``app.services.institute_onboarding.open_scope``), so no institute-facing query
can read an application.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

APPLICATION_STATUSES = ("pending_review", "more_info_requested", "approved", "rejected")
_OPEN = text("status IN ('pending_review', 'more_info_requested')")


class PlatformOperator(Base):
    """An account allowed to review institutes. Created only by the operator CLI
    (scripts/platform_operator.py); the application role can read, never write."""

    __tablename__ = "platform_operators"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class InstituteApplication(Base):
    """One institute asking to join. No tenant exists until it is approved."""

    __tablename__ = "institute_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_review', 'more_info_requested', 'approved', 'rejected')",
            name="ck_institute_applications_status",
        ),
        # At most one open application per institute code and per e-mail.
        Index("uq_institute_applications_open_slug", "slug", unique=True,
              postgresql_where=_OPEN, sqlite_where=_OPEN),
        Index("uq_institute_applications_open_email", "contact_email", unique=True,
              postgresql_where=_OPEN, sqlite_where=_OPEN),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    institution_name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(63), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    website: Mapped[str | None] = mapped_column(String(300), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_review", index=True)
    # SHA-256 of the code the applicant uses to follow the application.
    status_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    reviewed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set on approval only.
    approved_institute_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True
    )
    invite_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenant_invites.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class InstituteApplicationEvent(Base):
    """Append-only history of an application."""

    __tablename__ = "institute_application_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("institute_applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # submitted | info_requested | info_provided | approved | rejected | invite_reissued
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    # NULL = the applicant.
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
