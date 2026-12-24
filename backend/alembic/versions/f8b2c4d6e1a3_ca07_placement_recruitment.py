"""CA-07 placement & recruitment management

Revision ID: f8b2c4d6e1a3
Revises: e6f9a3b5d7c8
Create Date: 2026-11-30

Why: CA-07 (flags PLACEMENT_RECRUITMENT_ENABLED + PLACEMENT_RECRUITMENT_TENANT_IDS,
default off; also needs Placement Hub v2 on for the institute) adds company
verification, recruiter records, drive job details, eligibility snapshots,
interview rounds and schedules, round results, offer expiry, final placement
records, placement notification de-duplication and HOD read access.

What upgrade does (additive only; no existing row or column is changed)
  * Ten new tenant-scoped tables, each with ENABLE + FORCE ROW LEVEL SECURITY
    and the standard ``tenant_isolation`` policy on app.current_tenant_id():
    placement_company_profiles, placement_recruiter_contacts,
    placement_drive_details, placement_application_snapshots,
    placement_rounds, placement_round_candidates, placement_activity_events,
    placement_records, placement_notification_log,
    placement_department_viewers.
    Composite (id, tenant_id) FKs to users / recruiters / placement_rounds pin
    rows to the same institute; FKs to drives / applications / offers /
    departments are single-column and checked in the application.
  * Postgres: ``ALTER TYPE offer_status ADD VALUE IF NOT EXISTS 'expired'``
    (outside a transaction block). SQLite stores the enum as plain text.

Privileges: app_user receives table and sequence privileges through the
owner's ALTER DEFAULT PRIVILEGES (scripts/app_role.template.sql), as for every
earlier table.

Downgrade
  REFUSES (raises) while any offer is 'expired', so no offer is silently
  rewritten; otherwise drops the ten tables and their policies (CA-07 history,
  rounds, schedules, results, placement records and recruiter records are
  lost; companies, drives, applications and offers stay). Postgres cannot
  drop an enum value: 'expired' stays (unused), which is harmless.
"""

from alembic import op
import sqlalchemy as sa

revision = "f8b2c4d6e1a3"
down_revision = "e6f9a3b5d7c8"
branch_labels = None
depends_on = None

_RLS_TABLES = (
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
)


def _in_list(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join("'" + v.replace("'", "''") + "'" for v in values)
    return f"{column} IN ({quoted})"


def _now():
    return sa.text("now()")


def _tenant():
    return sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)


def _user_ref(name: str, fk: str):
    return sa.Column(name, sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL", name=fk), nullable=True)


def _stamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
    ]


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE offer_status ADD VALUE IF NOT EXISTS 'expired'")

    op.create_table(
        "placement_company_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("industry", sa.String(100), nullable=True),
        sa.Column("headquarters", sa.String(150), nullable=True),
        sa.Column("contact_name", sa.String(150), nullable=True),
        sa.Column("contact_email", sa.String(255), nullable=True),
        sa.Column("contact_phone", sa.String(20), nullable=True),
        sa.Column("verification_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("verification_note", sa.String(500), nullable=True),
        _user_ref("verified_by_id", "fk_placement_company_profiles_verified_by"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status_note", sa.String(500), nullable=True),
        _user_ref("created_by_id", "fk_placement_company_profiles_created_by"),
        _user_ref("updated_by_id", "fk_placement_company_profiles_updated_by"),
        *_stamps(),
        sa.ForeignKeyConstraint(
            ["company_id", "tenant_id"], ["recruiters.id", "recruiters.tenant_id"], ondelete="CASCADE",
            name="fk_placement_company_profiles_company",
        ),
        sa.UniqueConstraint("company_id", name="uq_placement_company_profiles_company"),
        sa.CheckConstraint(
            _in_list("verification_status", ("pending", "verified", "rejected")),
            name="ck_placement_company_profiles_verification",
        ),
    )

    op.create_table(
        "placement_recruiter_contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(150), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("designation", sa.String(150), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        _user_ref("user_id", "fk_placement_recruiter_contacts_user"),
        _user_ref("created_by_id", "fk_placement_recruiter_contacts_created_by"),
        *_stamps(),
        sa.ForeignKeyConstraint(
            ["company_id", "tenant_id"], ["recruiters.id", "recruiters.tenant_id"], ondelete="CASCADE",
            name="fk_placement_recruiter_contacts_company",
        ),
        sa.UniqueConstraint("tenant_id", "email", name="uq_placement_recruiter_contacts_email"),
    )
    op.create_index(
        "ix_placement_recruiter_contacts_user", "placement_recruiter_contacts", ["user_id"], unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL"), sqlite_where=sa.text("user_id IS NOT NULL"),
    )
    op.create_index("ix_placement_recruiter_contacts_company_id", "placement_recruiter_contacts", ["company_id"])

    op.create_table(
        "placement_drive_details",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column(
            "drive_id", sa.Integer(),
            sa.ForeignKey("drives.id", ondelete="CASCADE", name="fk_placement_drive_details_drive"), nullable=False,
        ),
        sa.Column("employment_type", sa.String(20), nullable=False, server_default="full_time"),
        sa.Column("drive_date", sa.Date(), nullable=True),
        sa.Column("vacancies", sa.Integer(), nullable=True),
        sa.Column("selection_process", sa.Text(), nullable=True),
        sa.Column("ctc_details", sa.String(300), nullable=True),
        sa.Column("require_active_enrollment", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cancel_reason", sa.String(500), nullable=True),
        _user_ref("created_by_id", "fk_placement_drive_details_created_by"),
        _user_ref("updated_by_id", "fk_placement_drive_details_updated_by"),
        *_stamps(),
        sa.UniqueConstraint("drive_id", name="uq_placement_drive_details_drive"),
        sa.CheckConstraint(
            _in_list("employment_type", ("full_time", "internship", "internship_ppo", "contract", "part_time")),
            name="ck_placement_drive_details_type",
        ),
        sa.CheckConstraint(
            "vacancies IS NULL OR (vacancies >= 1 AND vacancies <= 100000)", name="ck_placement_drive_details_vacancies"
        ),
    )

    op.create_table(
        "placement_application_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column(
            "application_id", sa.Integer(),
            sa.ForeignKey("applications.id", ondelete="CASCADE", name="fk_placement_application_snapshots_application"),
            nullable=False,
        ),
        sa.Column("eligible", sa.Boolean(), nullable=False),
        sa.Column("reasons_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.UniqueConstraint("application_id", name="uq_placement_application_snapshots_application"),
    )

    op.create_table(
        "placement_rounds",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column(
            "drive_id", sa.Integer(),
            sa.ForeignKey("drives.id", ondelete="CASCADE", name="fk_placement_rounds_drive"), nullable=False,
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("round_type", sa.String(30), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="planned"),
        sa.Column("results_published_at", sa.DateTime(timezone=True), nullable=True),
        _user_ref("created_by_id", "fk_placement_rounds_created_by"),
        *_stamps(),
        sa.UniqueConstraint("id", "tenant_id", name="uq_placement_rounds_id_tenant"),
        sa.UniqueConstraint("drive_id", "sequence", name="uq_placement_rounds_drive_sequence"),
        sa.CheckConstraint(
            _in_list(
                "round_type",
                ("aptitude", "technical_test", "group_discussion", "technical_interview", "hr_interview",
                 "final_interview", "other"),
            ),
            name="ck_placement_rounds_type",
        ),
        sa.CheckConstraint(
            _in_list("status", ("planned", "in_progress", "completed", "cancelled")), name="ck_placement_rounds_status"
        ),
        sa.CheckConstraint("sequence >= 1 AND sequence <= 1000", name="ck_placement_rounds_sequence"),
    )
    op.create_index("ix_placement_rounds_drive_id", "placement_rounds", ["drive_id"])

    op.create_table(
        "placement_round_candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column(
            "application_id", sa.Integer(),
            sa.ForeignKey("applications.id", ondelete="CASCADE", name="fk_placement_round_candidates_application"),
            nullable=False,
        ),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("schedule_status", sa.String(20), nullable=False, server_default="unscheduled"),
        sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mode", sa.String(10), nullable=True),
        sa.Column("venue", sa.String(200), nullable=True),
        sa.Column("meeting_url", sa.String(500), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("interviewer_names", sa.String(300), nullable=True),
        sa.Column("attendance", sa.String(10), nullable=False, server_default="unknown"),
        sa.Column("outcome", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("student_remark", sa.String(500), nullable=True),
        sa.Column("result_status", sa.String(12), nullable=False, server_default="draft"),
        _user_ref("result_recorded_by_id", "fk_placement_round_candidates_recorded_by"),
        sa.Column("result_recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        *_stamps(),
        sa.ForeignKeyConstraint(
            ["round_id", "tenant_id"], ["placement_rounds.id", "placement_rounds.tenant_id"], ondelete="CASCADE",
            name="fk_placement_round_candidates_round",
        ),
        sa.ForeignKeyConstraint(
            ["student_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_placement_round_candidates_student",
        ),
        sa.UniqueConstraint("round_id", "application_id", name="uq_placement_round_candidates_round_app"),
        sa.CheckConstraint(
            _in_list("schedule_status", ("unscheduled", "scheduled", "cancelled")),
            name="ck_placement_round_candidates_schedule",
        ),
        sa.CheckConstraint(
            "mode IS NULL OR " + _in_list("mode", ("online", "offline")), name="ck_placement_round_candidates_mode"
        ),
        sa.CheckConstraint(
            _in_list("attendance", ("unknown", "present", "absent")), name="ck_placement_round_candidates_attendance"
        ),
        sa.CheckConstraint(
            _in_list("outcome", ("pending", "passed", "failed", "on_hold")), name="ck_placement_round_candidates_outcome"
        ),
        sa.CheckConstraint(
            _in_list("result_status", ("draft", "published")), name="ck_placement_round_candidates_result_status"
        ),
        sa.CheckConstraint(
            "scheduled_start IS NULL OR scheduled_end IS NULL OR scheduled_end > scheduled_start",
            name="ck_placement_round_candidates_window",
        ),
        sa.CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="ck_placement_round_candidates_score"),
    )
    op.create_index("ix_placement_round_candidates_round_id", "placement_round_candidates", ["round_id"])
    op.create_index("ix_placement_round_candidates_application_id", "placement_round_candidates", ["application_id"])
    op.create_index("ix_placement_round_candidates_student", "placement_round_candidates", ["tenant_id", "student_id"])

    op.create_table(
        "placement_activity_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("from_value", sa.String(40), nullable=True),
        sa.Column("to_value", sa.String(40), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        _user_ref("actor_id", "fk_placement_activity_events_actor"),
        sa.Column("actor_role", sa.String(20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.CheckConstraint(
            _in_list(
                "entity_type",
                ("company", "recruiter", "drive", "round", "round_candidate", "offer", "placement_record"),
            ),
            name="ck_placement_activity_events_entity",
        ),
    )
    op.create_index(
        "ix_placement_activity_events_entity", "placement_activity_events", ["tenant_id", "entity_type", "entity_id"]
    )

    op.create_table(
        "placement_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column(
            "offer_id", sa.Integer(),
            sa.ForeignKey("offers.id", ondelete="CASCADE", name="fk_placement_records_offer"), nullable=False,
        ),
        sa.Column(
            "application_id", sa.Integer(),
            sa.ForeignKey("applications.id", ondelete="CASCADE", name="fk_placement_records_application"),
            nullable=False,
        ),
        sa.Column(
            "drive_id", sa.Integer(),
            sa.ForeignKey("drives.id", ondelete="CASCADE", name="fk_placement_records_drive"), nullable=False,
        ),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("role_title", sa.String(200), nullable=False),
        sa.Column("package_lpa", sa.Float(), nullable=True),
        sa.Column("location", sa.String(150), nullable=True),
        sa.Column("joining_date", sa.Date(), nullable=True),
        sa.Column("placed_on", sa.Date(), nullable=False),
        sa.Column(
            "department_id", sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="SET NULL", name="fk_placement_records_department"),
            nullable=True,
        ),
        sa.Column("department_name", sa.String(150), nullable=True),
        sa.Column("graduation_year", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="confirmed"),
        sa.Column("notes", sa.String(500), nullable=True),
        _user_ref("created_by_id", "fk_placement_records_created_by"),
        _user_ref("updated_by_id", "fk_placement_records_updated_by"),
        *_stamps(),
        sa.UniqueConstraint("offer_id", name="uq_placement_records_offer"),
        sa.ForeignKeyConstraint(
            ["company_id", "tenant_id"], ["recruiters.id", "recruiters.tenant_id"], ondelete="CASCADE",
            name="fk_placement_records_company",
        ),
        sa.ForeignKeyConstraint(
            ["student_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_placement_records_student",
        ),
        sa.CheckConstraint(_in_list("status", ("confirmed", "cancelled")), name="ck_placement_records_status"),
    )
    op.create_index("ix_placement_records_student", "placement_records", ["tenant_id", "student_id"])
    op.create_index("ix_placement_records_company_id", "placement_records", ["company_id"])

    op.create_table(
        "placement_notification_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("dedupe_key", sa.String(160), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column(
            "notification_id", sa.Integer(),
            sa.ForeignKey("notifications.id", ondelete="SET NULL", name="fk_placement_notification_log_notification"),
            nullable=True,
        ),
        sa.Column("channel", sa.String(10), nullable=False, server_default="in_app"),
        sa.Column("status", sa.String(12), nullable=False, server_default="delivered"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "dedupe_key", name="uq_placement_notification_log_key"),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_placement_notification_log_user",
        ),
    )
    op.create_index("ix_placement_notification_log_user_id", "placement_notification_log", ["user_id"])
    op.create_index("ix_placement_notification_log_event_type", "placement_notification_log", ["event_type"])

    op.create_table(
        "placement_department_viewers",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "department_id", sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="CASCADE", name="fk_placement_department_viewers_department"),
            nullable=False,
        ),
        _user_ref("granted_by_id", "fk_placement_department_viewers_granted_by"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_placement_department_viewers_user",
        ),
        sa.UniqueConstraint("user_id", "department_id", name="uq_placement_department_viewers"),
    )
    op.create_index("ix_placement_department_viewers_user_id", "placement_department_viewers", ["user_id"])
    op.create_index("ix_placement_department_viewers_department_id", "placement_department_viewers", ["department_id"])

    for table in _RLS_TABLES:
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])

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
    bind = op.get_bind()
    in_use = bind.execute(
        sa.text("SELECT COUNT(*) FROM offers WHERE CAST(status AS VARCHAR) = 'expired'")
    ).scalar()
    if in_use:
        raise RuntimeError(
            "Cannot downgrade f8b2c4d6e1a3: expired offers exist. "
            "Turn PLACEMENT_RECRUITMENT_ENABLED off instead (the normal rollback keeps the data)."
        )
    if bind.dialect.name == "postgresql":
        for table in _RLS_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    # Children first (FK order).
    for table in (
        "placement_department_viewers",
        "placement_notification_log",
        "placement_records",
        "placement_activity_events",
        "placement_round_candidates",
        "placement_rounds",
        "placement_application_snapshots",
        "placement_drive_details",
        "placement_recruiter_contacts",
        "placement_company_profiles",
    ):
        op.drop_table(table)
