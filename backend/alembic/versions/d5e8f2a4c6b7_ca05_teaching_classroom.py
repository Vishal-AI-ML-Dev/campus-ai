"""CA-05 teaching & classroom management

Revision ID: d5e8f2a4c6b7
Revises: c4a7e1d2b3f5
Create Date: 2026-11-30

Why: CA-05 (flags TEACHING_CLASSROOM_ENABLED + TEACHING_CLASSROOM_TENANT_IDS,
default off) adds attendance correction history, an assignment lifecycle with
deadlines and a late policy, submission revisions (a resubmission never erases
a grade), grade history, submission attachments, result draft/publication with
correction history, and section announcements.

What upgrade does (additive only; no existing row is rewritten)
  New tenant-scoped tables (ENABLE + FORCE ROW LEVEL SECURITY, standard
  ``tenant_isolation`` policy on app.current_tenant_id()):
    attendance_corrections, submission_revisions, grade_events,
    submission_attachments, result_events
  New columns on existing tables (defaults reproduce today's behaviour for
  every existing row):
    assignments.status = 'published', assignments.late_policy = 'allow',
      assignments.late_until / published_at / closed_at / archived_at /
      updated_at (NULL)
    submissions.revision_no = 1, submissions.is_late (NULL = before CA-05),
      submissions.resubmission_allowed = false
    results.status = 'published', results.published_at / published_by_id /
      updated_at (NULL)
    announcements.section_id (NULL = institute-wide), announcements.status =
      'published', announcements.updated_at / published_at / archived_at (NULL)
  The new history tables cascade only with their parent row (attendance
  record, submission, result); those parents keep their existing delete
  rules. announcements.section_id is ON DELETE NO ACTION (a section with
  announcements cannot be deleted; a whole-institute cascade still works).

Privileges: app_user receives table and sequence privileges through the
owner's ALTER DEFAULT PRIVILEGES (scripts/app_role.template.sql), as for every
earlier table.

Downgrade
  Drops the new tables (and their policies) and columns. CA-05 history
  (corrections, revisions, grade events, attachment metadata, result events),
  lifecycle states and section links are lost; attendance, assignments,
  submissions, results and announcements rows themselves are kept.
"""

from alembic import op
import sqlalchemy as sa

revision = "d5e8f2a4c6b7"
down_revision = "c4a7e1d2b3f5"
branch_labels = None
depends_on = None

_RLS_TABLES = (
    "attendance_corrections",
    "submission_revisions",
    "grade_events",
    "submission_attachments",
    "result_events",
)


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)


def _tenant() -> sa.Column:
    return sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)


def _actor(column: str, name: str) -> sa.Column:
    return sa.Column(column, sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL", name=name), nullable=True)


def _parent(column: str, table: str, name: str) -> sa.Column:
    return sa.Column(column, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="CASCADE", name=name), nullable=False)


def _opt_ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    # --- existing tables: additive columns ----------------------------------
    with op.batch_alter_table("assignments") as batch:
        batch.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="published"))
        batch.add_column(sa.Column("late_policy", sa.String(20), nullable=False, server_default="allow"))
        batch.add_column(_opt_ts("late_until"))
        batch.add_column(_opt_ts("published_at"))
        batch.add_column(_opt_ts("closed_at"))
        batch.add_column(_opt_ts("archived_at"))
        batch.add_column(_opt_ts("updated_at"))
        batch.create_index("ix_assignments_status", ["status"])

    with op.batch_alter_table("submissions") as batch:
        batch.add_column(sa.Column("revision_no", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("is_late", sa.Boolean(), nullable=True))
        batch.add_column(
            sa.Column("resubmission_allowed", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    with op.batch_alter_table("results") as batch:
        batch.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="published"))
        batch.add_column(_opt_ts("published_at"))
        batch.add_column(
            sa.Column(
                "published_by_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_results_published_by"),
                nullable=True,
            )
        )
        batch.add_column(_opt_ts("updated_at"))
        batch.create_index("ix_results_status", ["status"])

    with op.batch_alter_table("announcements") as batch:
        batch.add_column(
            sa.Column(
                "section_id",
                sa.Integer(),
                sa.ForeignKey("sections.id", ondelete="NO ACTION", name="fk_announcements_section"),
                nullable=True,
            )
        )
        batch.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="published"))
        batch.add_column(_opt_ts("updated_at"))
        batch.add_column(_opt_ts("published_at"))
        batch.add_column(_opt_ts("archived_at"))
        batch.create_index("ix_announcements_section_id", ["section_id"])
        batch.create_index("ix_announcements_status", ["status"])

    # --- new history tables -------------------------------------------------
    op.create_table(
        "attendance_corrections",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _parent("attendance_record_id", "attendance_records", "fk_attendance_corrections_record"),
        sa.Column("old_status", sa.String(10), nullable=False),
        sa.Column("new_status", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        _actor("corrected_by_id", "fk_attendance_corrections_actor"),
        _ts("corrected_at"),
        sa.CheckConstraint("old_status IN ('present', 'absent', 'late')", name="ck_attendance_corrections_old"),
        sa.CheckConstraint("new_status IN ('present', 'absent', 'late')", name="ck_attendance_corrections_new"),
    )
    op.create_index("ix_attendance_corrections_tenant_id", "attendance_corrections", ["tenant_id"])
    op.create_index(
        "ix_attendance_corrections_attendance_record_id", "attendance_corrections", ["attendance_record_id"]
    )

    op.create_table(
        "submission_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _parent("submission_id", "submissions", "fk_submission_revisions_submission"),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("link", sa.String(500), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        _opt_ts("submitted_at"),
        sa.Column("is_late", sa.Boolean(), nullable=True),
        sa.Column("marks", sa.Float(), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        _actor("graded_by_id", "fk_submission_revisions_grader"),
        _opt_ts("graded_at"),
        _ts("archived_at"),
        sa.UniqueConstraint("submission_id", "revision_no", name="uq_submission_revisions_no"),
    )
    op.create_index("ix_submission_revisions_tenant_id", "submission_revisions", ["tenant_id"])
    op.create_index("ix_submission_revisions_submission_id", "submission_revisions", ["submission_id"])

    op.create_table(
        "grade_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _parent("submission_id", "submissions", "fk_grade_events_submission"),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("old_marks", sa.Float(), nullable=True),
        sa.Column("new_marks", sa.Float(), nullable=False),
        sa.Column("old_feedback", sa.Text(), nullable=True),
        sa.Column("new_feedback", sa.Text(), nullable=True),
        sa.Column("reason", sa.String(500), nullable=True),
        _actor("actor_id", "fk_grade_events_actor"),
        _ts("created_at"),
        sa.CheckConstraint("kind IN ('grade', 'regrade', 'correction')", name="ck_grade_events_kind"),
    )
    op.create_index("ix_grade_events_tenant_id", "grade_events", ["tenant_id"])
    op.create_index("ix_grade_events_submission_id", "grade_events", ["submission_id"])

    op.create_table(
        "submission_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _parent("submission_id", "submissions", "fk_submission_attachments_submission"),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("object_path", sa.String(512), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        _actor("uploaded_by_id", "fk_submission_attachments_uploader"),
        _ts("created_at"),
        sa.UniqueConstraint("object_path", name="uq_submission_attachments_path"),
    )
    op.create_index("ix_submission_attachments_tenant_id", "submission_attachments", ["tenant_id"])
    op.create_index("ix_submission_attachments_submission_id", "submission_attachments", ["submission_id"])
    op.create_index(
        "ix_submission_attachments_sub_rev", "submission_attachments", ["submission_id", "revision_no"]
    )

    op.create_table(
        "result_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _parent("result_id", "results", "fk_result_events_result"),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("old_marks", sa.Float(), nullable=True),
        sa.Column("new_marks", sa.Float(), nullable=True),
        sa.Column("old_max_marks", sa.Float(), nullable=True),
        sa.Column("new_max_marks", sa.Float(), nullable=True),
        sa.Column("reason", sa.String(500), nullable=True),
        _actor("actor_id", "fk_result_events_actor"),
        _ts("created_at"),
        sa.CheckConstraint("kind IN ('draft_save', 'publish', 'correction')", name="ck_result_events_kind"),
    )
    op.create_index("ix_result_events_tenant_id", "result_events", ["tenant_id"])
    op.create_index("ix_result_events_result_id", "result_events", ["result_id"])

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
    op.drop_table("result_events")
    op.drop_table("submission_attachments")
    op.drop_table("grade_events")
    op.drop_table("submission_revisions")
    op.drop_table("attendance_corrections")
    with op.batch_alter_table("announcements") as batch:
        batch.drop_index("ix_announcements_status")
        batch.drop_index("ix_announcements_section_id")
        batch.drop_constraint("fk_announcements_section", type_="foreignkey")
        for col in ("archived_at", "published_at", "updated_at", "status", "section_id"):
            batch.drop_column(col)
    with op.batch_alter_table("results") as batch:
        batch.drop_index("ix_results_status")
        batch.drop_constraint("fk_results_published_by", type_="foreignkey")
        for col in ("updated_at", "published_by_id", "published_at", "status"):
            batch.drop_column(col)
    with op.batch_alter_table("submissions") as batch:
        for col in ("resubmission_allowed", "is_late", "revision_no"):
            batch.drop_column(col)
    with op.batch_alter_table("assignments") as batch:
        batch.drop_index("ix_assignments_status")
        for col in ("updated_at", "archived_at", "closed_at", "published_at", "late_until", "late_policy", "status"):
            batch.drop_column(col)
