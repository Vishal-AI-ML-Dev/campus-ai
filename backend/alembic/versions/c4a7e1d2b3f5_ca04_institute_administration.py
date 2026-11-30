"""CA-04 institute administration & academic structure

Revision ID: c4a7e1d2b3f5
Revises: b8d4f6a2c1e3
Create Date: 2026-11-29

Why: CA-04 (flag INSTITUTE_ADMIN_ENABLED, default off) adds institute settings,
academic years and terms, admission batches, archival of departments /
sections / subjects, faculty-to-subject and faculty-to-section mappings, and
student enrolment history with promotion and graduation.

What upgrade does (additive only; no existing row is rewritten)
  New tenant-scoped tables (ENABLE + FORCE ROW LEVEL SECURITY, standard
  ``tenant_isolation`` policy on app.current_tenant_id()):
    institute_profiles, academic_years, academic_terms, batches,
    faculty_subject_assignments, faculty_section_assignments,
    student_progression_runs, student_enrollments
  New nullable columns on existing tables (NULL for every existing row):
    departments.archived_at, subjects.archived_at,
    sections.archived_at, sections.batch_id -> batches (NO ACTION),
    sections.academic_year_id -> academic_years (NO ACTION)
  Every new reference to academic data is ON DELETE NO ACTION (a referenced row
  cannot be deleted; a whole-institute cascade still works), and new-to-new /
  new-to-users references are composite (id, tenant_id) keys, so history can
  never be cascade-deleted or linked across institutes.

Downgrade
  Drops the new columns and tables (and their policies). CA-04 data (years,
  terms, batches, mappings, enrolment history, institute profile) is lost;
  departments, sections, subjects, users, results and attendance are not
  touched.
"""

from alembic import op
import sqlalchemy as sa

revision = "c4a7e1d2b3f5"
down_revision = "b8d4f6a2c1e3"
branch_labels = None
depends_on = None

_RLS_TABLES = (
    "institute_profiles",
    "academic_years",
    "academic_terms",
    "batches",
    "faculty_subject_assignments",
    "faculty_section_assignments",
    "student_progression_runs",
    "student_enrollments",
)


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)


def _tenant() -> sa.Column:
    return sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)


def _user_fk(column: str, name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column, "tenant_id"], ["users.id", "users.tenant_id"], ondelete="NO ACTION", name=name
    )


def _tenant_fk(column: str, table: str, name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column, "tenant_id"], [f"{table}.id", f"{table}.tenant_id"], ondelete="NO ACTION", name=name
    )


def upgrade() -> None:
    # --- institute_profiles -------------------------------------------------
    op.create_table(
        "institute_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("short_name", sa.String(60), nullable=True),
        sa.Column("institute_code", sa.String(40), nullable=True),
        sa.Column("affiliation", sa.String(200), nullable=True),
        sa.Column("established_year", sa.Integer(), nullable=True),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("contact_phone", sa.String(30), nullable=True),
        sa.Column("website", sa.String(255), nullable=True),
        sa.Column("address_line", sa.String(255), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("state", sa.String(100), nullable=True),
        sa.Column("postal_code", sa.String(20), nullable=True),
        sa.Column("country", sa.String(100), nullable=True),
        sa.Column("default_program_years", sa.Integer(), nullable=False, server_default=sa.text("4")),
        sa.Column("academic_year_start_month", sa.Integer(), nullable=False, server_default=sa.text("7")),
        sa.Column(
            "updated_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_institute_profiles_updated_by"),
            nullable=True,
        ),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", name="uq_institute_profiles_tenant"),
        sa.CheckConstraint(
            "established_year IS NULL OR (established_year >= 1800 AND established_year <= 2100)",
            name="ck_institute_profiles_established",
        ),
        sa.CheckConstraint(
            "default_program_years >= 1 AND default_program_years <= 8",
            name="ck_institute_profiles_program_years",
        ),
        sa.CheckConstraint(
            "academic_year_start_month >= 1 AND academic_year_start_month <= 12",
            name="ck_institute_profiles_start_month",
        ),
    )
    op.create_index("ix_institute_profiles_tenant_id", "institute_profiles", ["tenant_id"])

    # --- academic_years -----------------------------------------------------
    op.create_table(
        "academic_years",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("name", sa.String(20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.false()),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_academic_years_id_tenant"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_academic_years_tenant_name"),
        sa.CheckConstraint("end_date > start_date", name="ck_academic_years_dates"),
        sa.CheckConstraint("status IN ('planned', 'active', 'closed')", name="ck_academic_years_status"),
    )
    op.create_index("ix_academic_years_tenant_id", "academic_years", ["tenant_id"])
    op.create_index(
        "uq_academic_years_tenant_current",
        "academic_years",
        ["tenant_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
        sqlite_where=sa.text("is_current = 1"),
    )

    # --- academic_terms -----------------------------------------------------
    op.create_table(
        "academic_terms",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("term_number", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_academic_terms_id_tenant"),
        sa.UniqueConstraint("academic_year_id", "term_number", name="uq_academic_terms_year_number"),
        sa.UniqueConstraint("academic_year_id", "name", name="uq_academic_terms_year_name"),
        sa.CheckConstraint("end_date > start_date", name="ck_academic_terms_dates"),
        sa.CheckConstraint("term_number >= 1 AND term_number <= 4", name="ck_academic_terms_number"),
        sa.CheckConstraint("status IN ('planned', 'active', 'closed')", name="ck_academic_terms_status"),
        _tenant_fk("academic_year_id", "academic_years", "fk_academic_terms_year"),
    )
    op.create_index("ix_academic_terms_tenant_id", "academic_terms", ["tenant_id"])
    op.create_index("ix_academic_terms_academic_year_id", "academic_terms", ["academic_year_id"])

    # --- batches --------------------------------------------------------------
    op.create_table(
        "batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="NO ACTION", name="fk_batches_department"),
            nullable=False,
        ),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("program", sa.String(60), nullable=False, server_default=sa.text("''")),
        sa.Column("admission_year", sa.Integer(), nullable=False),
        sa.Column("program_years", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_batches_id_tenant"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_batches_tenant_name"),
        sa.UniqueConstraint("department_id", "program", "admission_year", name="uq_batches_dept_program_year"),
        sa.CheckConstraint("admission_year >= 2000 AND admission_year <= 2100", name="ck_batches_admission_year"),
        sa.CheckConstraint("program_years >= 1 AND program_years <= 8", name="ck_batches_program_years"),
        sa.CheckConstraint("status IN ('active', 'graduated', 'archived')", name="ck_batches_status"),
    )
    op.create_index("ix_batches_tenant_id", "batches", ["tenant_id"])
    op.create_index("ix_batches_department_id", "batches", ["department_id"])

    # --- additive columns on existing academic tables ----------------------
    op.add_column("departments", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("subjects", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("sections") as batch:
        batch.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("batch_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("academic_year_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_sections_batch", "batches", ["batch_id"], ["id"], ondelete="NO ACTION")
        batch.create_foreign_key(
            "fk_sections_academic_year", "academic_years", ["academic_year_id"], ["id"], ondelete="NO ACTION"
        )
        batch.create_index("ix_sections_batch_id", ["batch_id"])
        batch.create_index("ix_sections_academic_year_id", ["academic_year_id"])

    # --- faculty mappings -----------------------------------------------------
    op.create_table(
        "faculty_subject_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("teacher_id", sa.Integer(), nullable=False),
        sa.Column(
            "subject_id",
            sa.Integer(),
            sa.ForeignKey("subjects.id", ondelete="NO ACTION", name="fk_faculty_subject_assignments_subject"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            sa.Integer(),
            sa.ForeignKey("sections.id", ondelete="NO ACTION", name="fk_faculty_subject_assignments_section"),
            nullable=True,
        ),
        sa.Column("academic_term_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_faculty_subject_assignments_created_by"),
            nullable=True,
        ),
        _ts("created_at"),
        _user_fk("teacher_id", "fk_faculty_subject_assignments_teacher"),
        _tenant_fk("academic_term_id", "academic_terms", "fk_faculty_subject_assignments_term"),
    )
    for col in ("tenant_id", "teacher_id", "subject_id", "section_id", "academic_term_id"):
        op.create_index(f"ix_faculty_subject_assignments_{col}", "faculty_subject_assignments", [col])
    op.create_index(
        "uq_faculty_subject_assignments_scope",
        "faculty_subject_assignments",
        [
            "teacher_id",
            "subject_id",
            sa.text("coalesce(section_id, 0)"),
            sa.text("coalesce(academic_term_id, 0)"),
        ],
        unique=True,
    )

    op.create_table(
        "faculty_section_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("teacher_id", sa.Integer(), nullable=False),
        sa.Column(
            "section_id",
            sa.Integer(),
            sa.ForeignKey("sections.id", ondelete="NO ACTION", name="fk_faculty_section_assignments_section"),
            nullable=False,
        ),
        sa.Column("academic_term_id", sa.Integer(), nullable=True),
        sa.Column("is_class_teacher", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_faculty_section_assignments_created_by"),
            nullable=True,
        ),
        _ts("created_at"),
        _user_fk("teacher_id", "fk_faculty_section_assignments_teacher"),
        _tenant_fk("academic_term_id", "academic_terms", "fk_faculty_section_assignments_term"),
    )
    for col in ("tenant_id", "teacher_id", "section_id", "academic_term_id"):
        op.create_index(f"ix_faculty_section_assignments_{col}", "faculty_section_assignments", [col])
    op.create_index(
        "uq_faculty_section_assignments_scope",
        "faculty_section_assignments",
        ["teacher_id", "section_id", sa.text("coalesce(academic_term_id, 0)")],
        unique=True,
    )
    op.create_index(
        "uq_faculty_section_assignments_class_teacher",
        "faculty_section_assignments",
        ["section_id", sa.text("coalesce(academic_term_id, 0)")],
        unique=True,
        postgresql_where=sa.text("is_class_teacher"),
        sqlite_where=sa.text("is_class_teacher = 1"),
    )

    # --- progression runs + enrolment history -------------------------------
    op.create_table(
        "student_progression_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("from_academic_year_id", sa.Integer(), nullable=False),
        sa.Column("to_academic_year_id", sa.Integer(), nullable=True),
        sa.Column("student_count", sa.Integer(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column(
            "performed_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_student_progression_runs_performed_by"),
            nullable=True,
        ),
        _ts("created_at"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_student_progression_runs_id_tenant"),
        sa.CheckConstraint("kind IN ('promotion', 'graduation')", name="ck_student_progression_runs_kind"),
        _tenant_fk("batch_id", "batches", "fk_student_progression_runs_batch"),
        _tenant_fk("from_academic_year_id", "academic_years", "fk_student_progression_runs_from_year"),
        _tenant_fk("to_academic_year_id", "academic_years", "fk_student_progression_runs_to_year"),
    )
    op.create_index("ix_student_progression_runs_tenant_id", "student_progression_runs", ["tenant_id"])
    op.create_index("ix_student_progression_runs_batch_id", "student_progression_runs", ["batch_id"])

    op.create_table(
        "student_enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("academic_term_id", sa.Integer(), nullable=True),
        sa.Column(
            "section_id",
            sa.Integer(),
            sa.ForeignKey("sections.id", ondelete="NO ACTION", name="fk_student_enrollments_section"),
            nullable=True,
        ),
        sa.Column("year_of_study", sa.Integer(), nullable=False),
        sa.Column("semester_number", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("started_on", sa.Date(), nullable=True),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("graduated_on", sa.Date(), nullable=True),
        sa.Column("completion_note", sa.String(300), nullable=True),
        sa.Column("created_by_run_id", sa.Integer(), nullable=True),
        sa.Column("closed_by_run_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_student_enrollments_created_by"),
            nullable=True,
        ),
        _ts("created_at"),
        _ts("updated_at"),
        _user_fk("student_id", "fk_student_enrollments_student"),
        _tenant_fk("batch_id", "batches", "fk_student_enrollments_batch"),
        _tenant_fk("academic_year_id", "academic_years", "fk_student_enrollments_year"),
        _tenant_fk("academic_term_id", "academic_terms", "fk_student_enrollments_term"),
        _tenant_fk("created_by_run_id", "student_progression_runs", "fk_student_enrollments_created_run"),
        _tenant_fk("closed_by_run_id", "student_progression_runs", "fk_student_enrollments_closed_run"),
        sa.CheckConstraint(
            "status IN ('active', 'promoted', 'graduated')", name="ck_student_enrollments_status"
        ),
        sa.CheckConstraint("year_of_study >= 1 AND year_of_study <= 8", name="ck_student_enrollments_year"),
        sa.CheckConstraint(
            "semester_number IS NULL OR (semester_number >= 1 AND semester_number <= 16)",
            name="ck_student_enrollments_semester",
        ),
    )
    for col in ("tenant_id", "student_id", "batch_id", "academic_year_id", "academic_term_id", "section_id"):
        op.create_index(f"ix_student_enrollments_{col}", "student_enrollments", [col])
    op.create_index("ix_student_enrollments_tenant_status", "student_enrollments", ["tenant_id", "status"])
    op.create_index(
        "uq_student_enrollments_one_active",
        "student_enrollments",
        ["student_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "uq_student_enrollments_student_period",
        "student_enrollments",
        ["student_id", "academic_year_id", sa.text("coalesce(academic_term_id, 0)")],
        unique=True,
    )

    # --- Postgres Row-Level Security ----------------------------------------
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in _RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
                FOR ALL
                USING (tenant_id = app.current_tenant_id())
                WITH CHECK (tenant_id = app.current_tenant_id())
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table in _RLS_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.drop_table("student_enrollments")
    op.drop_table("student_progression_runs")
    op.drop_table("faculty_section_assignments")
    op.drop_table("faculty_subject_assignments")
    with op.batch_alter_table("sections") as batch:
        batch.drop_index("ix_sections_academic_year_id")
        batch.drop_index("ix_sections_batch_id")
        batch.drop_constraint("fk_sections_academic_year", type_="foreignkey")
        batch.drop_constraint("fk_sections_batch", type_="foreignkey")
        batch.drop_column("academic_year_id")
        batch.drop_column("batch_id")
        batch.drop_column("archived_at")
    op.drop_column("subjects", "archived_at")
    op.drop_column("departments", "archived_at")
    op.drop_table("batches")
    op.drop_table("academic_terms")
    op.drop_table("academic_years")
    op.drop_table("institute_profiles")
