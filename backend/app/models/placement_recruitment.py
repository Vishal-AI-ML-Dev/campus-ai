"""CA-07 Placement & Recruitment Management (migration f8b2c4d6e1a3).

Feature-flagged (``PLACEMENT_RECRUITMENT_ENABLED`` + tenant allow-list, and
Placement Hub v2 on for the institute). Every table is additive, tenant-scoped
and protected by Postgres RLS (ENABLE + FORCE, ``tenant_isolation``); the app
also filters every query by ``tenant_id``. Existing placement tables
(``recruiters``, ``drives``, ``applications``, ``offers``) are not altered
apart from one additive ``offer_status`` enum value (``expired``).

Composite ``(id, tenant_id)`` foreign keys pin rows to users / companies / rounds
of the SAME institute where the parent table offers that key; single-column
FKs to ``drives`` / ``applications`` / ``offers`` / ``departments`` are checked in
the application (same approach as the Placement Hub v2 tables).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mock_interview import _in_list

VERIFICATION_VALUES = ("pending", "verified", "rejected")
EMPLOYMENT_TYPES = ("full_time", "internship", "internship_ppo", "contract", "part_time")
ROUND_TYPES = (
    "aptitude",
    "technical_test",
    "group_discussion",
    "technical_interview",
    "hr_interview",
    "final_interview",
    "other",
)
ROUND_STATUS_VALUES = ("planned", "in_progress", "completed", "cancelled")
SCHEDULE_STATUS_VALUES = ("unscheduled", "scheduled", "cancelled")
MODE_VALUES = ("online", "offline")
ATTENDANCE_VALUES = ("unknown", "present", "absent")
OUTCOME_VALUES = ("pending", "passed", "failed", "on_hold")
RESULT_STATUS_VALUES = ("draft", "published")
RECORD_STATUS_VALUES = ("confirmed", "cancelled")
EVENT_ENTITY_TYPES = ("company", "recruiter", "drive", "round", "round_candidate", "offer", "placement_record")


def _user_fk(column: str, name: str, ondelete: str = "CASCADE") -> ForeignKeyConstraint:
    return ForeignKeyConstraint([column, "tenant_id"], ["users.id", "users.tenant_id"], ondelete=ondelete, name=name)


def _company_fk(column: str, name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        [column, "tenant_id"], ["recruiters.id", "recruiters.tenant_id"], ondelete="CASCADE", name=name
    )


class PlacementCompanyProfile(Base):
    """1:1 extension of a ``recruiters`` (company) row: profile + verification."""

    __tablename__ = "placement_company_profiles"
    __table_args__ = (
        _company_fk("company_id", "fk_placement_company_profiles_company"),
        UniqueConstraint("company_id", name="uq_placement_company_profiles_company"),
        CheckConstraint(
            _in_list("verification_status", VERIFICATION_VALUES), name="ck_placement_company_profiles_verification"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, nullable=False)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)
    headquarters: Mapped[str | None] = mapped_column(String(150), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    verification_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    verified_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_company_profiles_verified_by"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_company_profiles_created_by"), nullable=True
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_company_profiles_updated_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlacementRecruiterContact(Base):
    """A recruiter RECORD of a company. Never grants login by itself (D3)."""

    __tablename__ = "placement_recruiter_contacts"
    __table_args__ = (
        _company_fk("company_id", "fk_placement_recruiter_contacts_company"),
        UniqueConstraint("tenant_id", "email", name="uq_placement_recruiter_contacts_email"),
        Index(
            "ix_placement_recruiter_contacts_user",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
            sqlite_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    designation: Mapped[str | None] = mapped_column(String(150), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Linked portal login (role recruiter of the same company), if any.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_recruiter_contacts_user"), nullable=True
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_recruiter_contacts_created_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlacementDriveDetails(Base):
    """1:1 CA-07 extension of a drive (job details + extra criteria)."""

    __tablename__ = "placement_drive_details"
    __table_args__ = (
        UniqueConstraint("drive_id", name="uq_placement_drive_details_drive"),
        CheckConstraint(_in_list("employment_type", EMPLOYMENT_TYPES), name="ck_placement_drive_details_type"),
        CheckConstraint(
            "vacancies IS NULL OR (vacancies >= 1 AND vacancies <= 100000)", name="ck_placement_drive_details_vacancies"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    drive_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("drives.id", ondelete="CASCADE", name="fk_placement_drive_details_drive"), nullable=False
    )
    employment_type: Mapped[str] = mapped_column(String(20), nullable=False, default="full_time")
    drive_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    vacancies: Mapped[int | None] = mapped_column(Integer, nullable=True)
    selection_process: Mapped[str | None] = mapped_column(Text, nullable=True)
    ctc_details: Mapped[str | None] = mapped_column(String(300), nullable=True)
    require_active_enrollment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancel_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_drive_details_created_by"), nullable=True
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_drive_details_updated_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlacementApplicationSnapshot(Base):
    """Eligibility as evaluated when the application was created (never rewritten)."""

    __tablename__ = "placement_application_snapshots"
    __table_args__ = (UniqueConstraint("application_id", name="uq_placement_application_snapshots_application"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    application_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="CASCADE", name="fk_placement_application_snapshots_application"),
        nullable=False,
    )
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reasons_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    metrics_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlacementRound(Base):
    __tablename__ = "placement_rounds"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_placement_rounds_id_tenant"),
        UniqueConstraint("drive_id", "sequence", name="uq_placement_rounds_drive_sequence"),
        CheckConstraint(_in_list("round_type", ROUND_TYPES), name="ck_placement_rounds_type"),
        CheckConstraint(_in_list("status", ROUND_STATUS_VALUES), name="ck_placement_rounds_status"),
        CheckConstraint("sequence >= 1 AND sequence <= 1000", name="ck_placement_rounds_sequence"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    drive_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("drives.id", ondelete="CASCADE", name="fk_placement_rounds_drive"), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    round_type: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned")
    results_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_rounds_created_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlacementRoundCandidate(Base):
    """One application's participation in one round: schedule, attendance, result."""

    __tablename__ = "placement_round_candidates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["round_id", "tenant_id"],
            ["placement_rounds.id", "placement_rounds.tenant_id"],
            ondelete="CASCADE",
            name="fk_placement_round_candidates_round",
        ),
        _user_fk("student_id", "fk_placement_round_candidates_student"),
        UniqueConstraint("round_id", "application_id", name="uq_placement_round_candidates_round_app"),
        CheckConstraint(
            _in_list("schedule_status", SCHEDULE_STATUS_VALUES), name="ck_placement_round_candidates_schedule"
        ),
        CheckConstraint("mode IS NULL OR " + _in_list("mode", MODE_VALUES), name="ck_placement_round_candidates_mode"),
        CheckConstraint(_in_list("attendance", ATTENDANCE_VALUES), name="ck_placement_round_candidates_attendance"),
        CheckConstraint(_in_list("outcome", OUTCOME_VALUES), name="ck_placement_round_candidates_outcome"),
        CheckConstraint(
            _in_list("result_status", RESULT_STATUS_VALUES), name="ck_placement_round_candidates_result_status"
        ),
        CheckConstraint(
            "scheduled_start IS NULL OR scheduled_end IS NULL OR scheduled_end > scheduled_start",
            name="ck_placement_round_candidates_window",
        ),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="ck_placement_round_candidates_score"),
        Index("ix_placement_round_candidates_student", "tenant_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    round_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    application_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="CASCADE", name="fk_placement_round_candidates_application"),
        nullable=False,
        index=True,
    )
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    schedule_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unscheduled")
    scheduled_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scheduled_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    venue: Mapped[str | None] = mapped_column(String(200), nullable=True)
    meeting_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    interviewer_names: Mapped[str | None] = mapped_column(String(300), nullable=True)
    attendance: Mapped[str] = mapped_column(String(10), nullable=False, default="unknown")
    outcome: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Confidential: staff and the drive's recruiters only, never students (D8).
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Shown to the student once the result is published.
    student_remark: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result_status: Mapped[str] = mapped_column(String(12), nullable=False, default="draft")
    result_recorded_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_round_candidates_recorded_by"), nullable=True
    )
    result_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Optimistic concurrency: every write bumps it (compare-and-set).
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlacementActivityEvent(Base):
    """Append-only CA-07 history (no route updates or deletes a row)."""

    __tablename__ = "placement_activity_events"
    __table_args__ = (
        CheckConstraint(_in_list("entity_type", EVENT_ENTITY_TYPES), name="ck_placement_activity_events_entity"),
        Index("ix_placement_activity_events_entity", "tenant_id", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    from_value: Mapped[str | None] = mapped_column(String(40), nullable=True)
    to_value: Mapped[str | None] = mapped_column(String(40), nullable=True)
    details_json: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_activity_events_actor"), nullable=True
    )
    actor_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlacementRecord(Base):
    """Final placement record: one per accepted offer (D7). ``confirmed`` = an
    active placement; ``cancelled`` = its offer was revoked or superseded (kept
    for history, never deleted). The offer/application/drive foreign keys do
    not cascade, so a final record cannot vanish with a parent row."""

    __tablename__ = "placement_records"
    __table_args__ = (
        UniqueConstraint("offer_id", name="uq_placement_records_offer"),
        _company_fk("company_id", "fk_placement_records_company"),
        _user_fk("student_id", "fk_placement_records_student"),
        CheckConstraint(_in_list("status", RECORD_STATUS_VALUES), name="ck_placement_records_status"),
        Index("ix_placement_records_student", "tenant_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    offer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("offers.id", name="fk_placement_records_offer"), nullable=False
    )
    application_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("applications.id", name="fk_placement_records_application"), nullable=False
    )
    drive_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("drives.id", name="fk_placement_records_drive"), nullable=False
    )
    company_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role_title: Mapped[str] = mapped_column(String(200), nullable=False)
    package_lpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    location: Mapped[str | None] = mapped_column(String(150), nullable=True)
    joining_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    placed_on: Mapped[date] = mapped_column(Date, nullable=False)
    department_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("departments.id", ondelete="SET NULL", name="fk_placement_records_department"), nullable=True
    )
    department_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    graduation_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="confirmed")
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Correction round: optimistic concurrency for corrections / cancellation.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_records_created_by"), nullable=True
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_records_updated_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlacementNotificationLog(Base):
    """One row per placement notification event key (D10): de-duplication +
    the observable delivery record. Channel is in-app only."""

    __tablename__ = "placement_notification_log"
    __table_args__ = (
        UniqueConstraint("tenant_id", "dedupe_key", name="uq_placement_notification_log_key"),
        _user_fk("user_id", "fk_placement_notification_log_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    notification_id: Mapped[int | None] = mapped_column(
        ForeignKey("notifications.id", ondelete="SET NULL", name="fk_placement_notification_log_notification"),
        nullable=True,
    )
    channel: Mapped[str] = mapped_column(String(10), nullable=False, default="in_app")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="delivered")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlacementDepartmentViewer(Base):
    """HOD access (D4): a teacher may read placement reports of a department."""

    __tablename__ = "placement_department_viewers"
    __table_args__ = (
        _user_fk("user_id", "fk_placement_department_viewers_user"),
        UniqueConstraint("user_id", "department_id", name="uq_placement_department_viewers"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("departments.id", ondelete="CASCADE", name="fk_placement_department_viewers_department"),
        nullable=False,
        index=True,
    )
    granted_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_department_viewers_granted_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlacementPrincipalViewer(Base):
    """Principal oversight (correction round, Policy G): a teacher account may
    read institute-wide placement summaries. Read-only; grants no admin power."""

    __tablename__ = "placement_principal_viewers"
    __table_args__ = (
        _user_fk("user_id", "fk_placement_principal_viewers_user"),
        UniqueConstraint("tenant_id", "user_id", name="uq_placement_principal_viewers"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    granted_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_principal_viewers_granted_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


UPGRADE_STATUS_VALUES = ("approved", "completed", "cancelled")


class PlacementOfferUpgrade(Base):
    """TPO/admin approval that lets a student who already accepted an offer
    accept ``offer_id`` instead (Policy C). The earlier offer stays accepted
    until the new one is actually accepted; then, atomically, it is revoked
    (superseded) and its record cancelled."""

    __tablename__ = "placement_offer_upgrades"
    __table_args__ = (
        UniqueConstraint("offer_id", name="uq_placement_offer_upgrades_offer"),
        _user_fk("student_id", "fk_placement_offer_upgrades_student"),
        CheckConstraint(_in_list("status", UPGRADE_STATUS_VALUES), name="ck_placement_offer_upgrades_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    offer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("offers.id", ondelete="CASCADE", name="fk_placement_offer_upgrades_offer"), nullable=False
    )
    replaces_offer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("offers.id", ondelete="CASCADE", name="fk_placement_offer_upgrades_replaces"), nullable=False
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="approved")
    approved_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_offer_upgrades_approved_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


RLS_TABLES = (
    "placement_company_profiles",
    "placement_recruiter_contacts",
    "placement_drive_details",
    "placement_application_snapshots",
    "placement_rounds",
    "placement_round_candidates",
    "placement_activity_events",
    "placement_records",
    "placement_notification_log",
    "placement_department_viewers",
    "placement_principal_viewers",
    "placement_offer_upgrades",
)
