"""CA-04 Institute Administration & Academic Structure ORM models.

Conceptual structure (existing tables in brackets):

    [tenants] -> institute_profiles (1:1 settings/contact details)
    [tenants] -> academic_years -> academic_terms (semesters with dates)
    [departments] -> batches (admission cohorts)
    [departments] -> [sections] (now optionally linked to a batch + year)
    [departments] -> [subjects] (curriculum semester number kept as is)
    faculty_subject_assignments / faculty_section_assignments (teacher mapping)
    student_enrollments (one row per student per academic year/term = the
        academic history; promotion closes a row and opens the next one)
    student_progression_runs (one row per promotion / graduation operation)

Integrity rules
---------------
* Every table carries ``tenant_id`` and is under FORCE RLS on Postgres
  (migration c4a7e1d2b3f5). New-to-new and new-to-users references use
  composite ``(id, tenant_id)`` foreign keys, so a row can never point at
  another institute's year, term, batch, enrolment or user - even if the
  application check were bypassed.
* Every reference to academic data is ``ON DELETE NO ACTION`` (checked at the
  end of each statement): deleting a year,
  batch, section, subject or user that still has history fails instead of
  cascading. Nothing here cascades into grades, attendance or submissions.
* Types are dialect-neutral (String status + CHECK, no native enums) so the
  SQLite test schema builds via ``create_all``.
"""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

YEAR_STATUS_VALUES = ("planned", "active", "closed")
BATCH_STATUS_VALUES = ("active", "graduated", "archived")
ENROLLMENT_STATUS_VALUES = ("active", "promoted", "graduated")
RUN_KIND_VALUES = ("promotion", "graduation")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _user_fk(column: str, name: str, ondelete: str = "NO ACTION") -> ForeignKeyConstraint:
    """(column, tenant_id) -> users(id, tenant_id): same-institute user only."""
    return ForeignKeyConstraint(
        [column, "tenant_id"], ["users.id", "users.tenant_id"], ondelete=ondelete, name=name
    )


class InstituteProfile(Base):
    """Institute details and settings (one row per institute, created on first save).

    The institute's display name stays in ``tenants.name`` (edited through the
    same endpoint); ``tenants.slug`` is never editable here.
    """

    __tablename__ = "institute_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_institute_profiles_tenant"),
        CheckConstraint(
            "established_year IS NULL OR (established_year >= 1800 AND established_year <= 2100)",
            name="ck_institute_profiles_established",
        ),
        CheckConstraint(
            "default_program_years >= 1 AND default_program_years <= 8",
            name="ck_institute_profiles_program_years",
        ),
        CheckConstraint(
            "academic_year_start_month >= 1 AND academic_year_start_month <= 12",
            name="ck_institute_profiles_start_month",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    short_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    institute_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    affiliation: Mapped[str | None] = mapped_column(String(200), nullable=True)
    established_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Institute-specific settings.
    default_program_years: Mapped[int] = mapped_column(
        Integer, nullable=False, default=4, server_default=text("4")
    )
    academic_year_start_month: Mapped[int] = mapped_column(
        Integer, nullable=False, default=7, server_default=text("7")
    )
    # CA-07 correction round (Policy E): IANA time zone for date-only deadlines
    # (offer expiry, placement dates). NULL = the default Asia/Kolkata.
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_institute_profiles_updated_by"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AcademicYear(Base):
    """An academic year, e.g. '2026-27' running 2026-07-01 .. 2027-06-30.

    Years of one institute never overlap (checked by the API under a tenant
    lock); at most one is ``is_current`` (partial unique index).
    """

    __tablename__ = "academic_years"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_academic_years_id_tenant"),
        UniqueConstraint("tenant_id", "name", name="uq_academic_years_tenant_name"),
        CheckConstraint("end_date > start_date", name="ck_academic_years_dates"),
        CheckConstraint(_in("status", YEAR_STATUS_VALUES), name="ck_academic_years_status"),
        Index(
            "uq_academic_years_tenant_current",
            "tenant_id",
            unique=True,
            postgresql_where=text("is_current"),
            sqlite_where=text("is_current = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(20), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="planned")
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AcademicTerm(Base):
    """A semester/term inside an academic year (dates inside the year, no overlap)."""

    __tablename__ = "academic_terms"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_academic_terms_id_tenant"),
        UniqueConstraint("academic_year_id", "term_number", name="uq_academic_terms_year_number"),
        UniqueConstraint("academic_year_id", "name", name="uq_academic_terms_year_name"),
        CheckConstraint("end_date > start_date", name="ck_academic_terms_dates"),
        CheckConstraint("term_number >= 1 AND term_number <= 4", name="ck_academic_terms_number"),
        CheckConstraint(_in("status", YEAR_STATUS_VALUES), name="ck_academic_terms_status"),
        ForeignKeyConstraint(
            ["academic_year_id", "tenant_id"],
            ["academic_years.id", "academic_years.tenant_id"],
            ondelete="NO ACTION",
            name="fk_academic_terms_year",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    academic_year_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    term_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="planned")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Batch(Base):
    """An admission batch/cohort of one department, e.g. 'CSE B.Tech 2024-28'."""

    __tablename__ = "batches"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_batches_id_tenant"),
        UniqueConstraint("tenant_id", "name", name="uq_batches_tenant_name"),
        UniqueConstraint(
            "department_id", "program", "admission_year", name="uq_batches_dept_program_year"
        ),
        CheckConstraint(
            "admission_year >= 2000 AND admission_year <= 2100", name="ck_batches_admission_year"
        ),
        CheckConstraint("program_years >= 1 AND program_years <= 8", name="ck_batches_program_years"),
        CheckConstraint(_in("status", BATCH_STATUS_VALUES), name="ck_batches_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="NO ACTION", name="fk_batches_department"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    # Programme label, e.g. 'B.Tech' ('' when the department runs one programme).
    program: Mapped[str] = mapped_column(
        String(60), nullable=False, default="", server_default=text("''")
    )
    admission_year: Mapped[int] = mapped_column(Integer, nullable=False)
    program_years: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FacultySubjectAssignment(Base):
    """A teacher assigned to teach a subject (optionally for one section / term)."""

    __tablename__ = "faculty_subject_assignments"
    __table_args__ = (
        _user_fk("teacher_id", "fk_faculty_subject_assignments_teacher"),
        ForeignKeyConstraint(
            ["academic_term_id", "tenant_id"],
            ["academic_terms.id", "academic_terms.tenant_id"],
            ondelete="NO ACTION",
            name="fk_faculty_subject_assignments_term",
        ),
        Index(
            "uq_faculty_subject_assignments_scope",
            "teacher_id",
            "subject_id",
            func.coalesce(text("section_id"), 0),
            func.coalesce(text("academic_term_id"), 0),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    teacher_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="NO ACTION", name="fk_faculty_subject_assignments_subject"),
        nullable=False,
        index=True,
    )
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="NO ACTION", name="fk_faculty_subject_assignments_section"),
        nullable=True,
        index=True,
    )
    academic_term_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_faculty_subject_assignments_created_by"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FacultySectionAssignment(Base):
    """A teacher authorised for a section (optionally per term; one class teacher)."""

    __tablename__ = "faculty_section_assignments"
    __table_args__ = (
        _user_fk("teacher_id", "fk_faculty_section_assignments_teacher"),
        ForeignKeyConstraint(
            ["academic_term_id", "tenant_id"],
            ["academic_terms.id", "academic_terms.tenant_id"],
            ondelete="NO ACTION",
            name="fk_faculty_section_assignments_term",
        ),
        Index(
            "uq_faculty_section_assignments_scope",
            "teacher_id",
            "section_id",
            func.coalesce(text("academic_term_id"), 0),
            unique=True,
        ),
        # At most one class teacher per section per term.
        Index(
            "uq_faculty_section_assignments_class_teacher",
            "section_id",
            func.coalesce(text("academic_term_id"), 0),
            unique=True,
            postgresql_where=text("is_class_teacher"),
            sqlite_where=text("is_class_teacher = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    teacher_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    section_id: Mapped[int] = mapped_column(
        ForeignKey("sections.id", ondelete="NO ACTION", name="fk_faculty_section_assignments_section"),
        nullable=False,
        index=True,
    )
    academic_term_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    is_class_teacher: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_faculty_section_assignments_created_by"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class StudentProgressionRun(Base):
    """One promotion or graduation operation (all-or-nothing) and who ran it."""

    __tablename__ = "student_progression_runs"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_student_progression_runs_id_tenant"),
        CheckConstraint(_in("kind", RUN_KIND_VALUES), name="ck_student_progression_runs_kind"),
        ForeignKeyConstraint(
            ["batch_id", "tenant_id"],
            ["batches.id", "batches.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_progression_runs_batch",
        ),
        ForeignKeyConstraint(
            ["from_academic_year_id", "tenant_id"],
            ["academic_years.id", "academic_years.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_progression_runs_from_year",
        ),
        ForeignKeyConstraint(
            ["to_academic_year_id", "tenant_id"],
            ["academic_years.id", "academic_years.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_progression_runs_to_year",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    batch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    from_academic_year_id: Mapped[int] = mapped_column(Integer, nullable=False)
    to_academic_year_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    student_count: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    performed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_student_progression_runs_performed_by"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class StudentEnrollment(Base):
    """A student's academic membership for one academic year (and optional term).

    The sequence of rows per student IS the academic history. Promotion sets
    the current row to ``promoted`` (``ended_on``, ``closed_by_run_id``) and
    inserts the next ``active`` row; graduation sets ``graduated``. Rows are
    never deleted by these operations, and grades/attendance/submissions are
    never touched.
    """

    __tablename__ = "student_enrollments"
    __table_args__ = (
        _user_fk("student_id", "fk_student_enrollments_student"),
        ForeignKeyConstraint(
            ["batch_id", "tenant_id"],
            ["batches.id", "batches.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_enrollments_batch",
        ),
        ForeignKeyConstraint(
            ["academic_year_id", "tenant_id"],
            ["academic_years.id", "academic_years.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_enrollments_year",
        ),
        ForeignKeyConstraint(
            ["academic_term_id", "tenant_id"],
            ["academic_terms.id", "academic_terms.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_enrollments_term",
        ),
        ForeignKeyConstraint(
            ["created_by_run_id", "tenant_id"],
            ["student_progression_runs.id", "student_progression_runs.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_enrollments_created_run",
        ),
        ForeignKeyConstraint(
            ["closed_by_run_id", "tenant_id"],
            ["student_progression_runs.id", "student_progression_runs.tenant_id"],
            ondelete="NO ACTION",
            name="fk_student_enrollments_closed_run",
        ),
        CheckConstraint(_in("status", ENROLLMENT_STATUS_VALUES), name="ck_student_enrollments_status"),
        CheckConstraint("year_of_study >= 1 AND year_of_study <= 8", name="ck_student_enrollments_year"),
        CheckConstraint(
            "semester_number IS NULL OR (semester_number >= 1 AND semester_number <= 16)",
            name="ck_student_enrollments_semester",
        ),
        # One ACTIVE membership per student (blocks duplicate/partial promotions).
        Index(
            "uq_student_enrollments_one_active",
            "student_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
        # One membership per student per academic year (+ term).
        Index(
            "uq_student_enrollments_student_period",
            "student_id",
            "academic_year_id",
            func.coalesce(text("academic_term_id"), 0),
            unique=True,
        ),
        Index("ix_student_enrollments_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    batch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    academic_year_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    academic_term_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="NO ACTION", name="fk_student_enrollments_section"),
        nullable=True,
        index=True,
    )
    year_of_study: Mapped[int] = mapped_column(Integer, nullable=False)
    semester_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active")
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    graduated_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    completion_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    closed_by_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_student_enrollments_created_by"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
