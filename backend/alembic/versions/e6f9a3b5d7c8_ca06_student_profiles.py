"""CA-06 student experience: student-editable profile fields

Revision ID: e6f9a3b5d7c8
Revises: d5e8f2a4c6b7
Create Date: 2026-11-30

Why: CA-06.1 (flags STUDENT_EXPERIENCE_ENABLED + STUDENT_EXPERIENCE_TENANT_IDS,
default off) lets a student edit a small set of their own profile fields
(owner decision 2026-11-30). No existing table holds student-editable data:
``users`` name/email are admin-corrected (CA-04) and the placement profile is
TPO-written, so a separate table keeps those records untouched.

What upgrade does (additive only; no existing row is touched)
  New tenant-scoped table ``student_profiles`` (ENABLE + FORCE ROW LEVEL
  SECURITY, standard ``tenant_isolation`` policy on app.current_tenant_id()):
  one row per student (unique student_id), composite FK (student_id,
  tenant_id) -> users(id, tenant_id) ON DELETE CASCADE, so a row can never
  point at a student of another institute and leaves with its student.

Privileges: app_user receives table and sequence privileges through the
owner's ALTER DEFAULT PRIVILEGES (scripts/app_role.template.sql), as for every
earlier table.

Downgrade
  Drops the table and its policy. Student-entered phone/headline/bio/location
  and profile links are lost; no other data is affected.
"""

from alembic import op
import sqlalchemy as sa

revision = "e6f9a3b5d7c8"
down_revision = "d5e8f2a4c6b7"
branch_labels = None
depends_on = None

_RLS_TABLES = ("student_profiles",)


def upgrade() -> None:
    op.create_table(
        "student_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("headline", sa.String(120), nullable=True),
        sa.Column("bio", sa.Text(), nullable=True),
        sa.Column("location", sa.String(100), nullable=True),
        sa.Column("linkedin_url", sa.String(300), nullable=True),
        sa.Column("github_url", sa.String(300), nullable=True),
        sa.Column("portfolio_url", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["student_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            ondelete="CASCADE",
            name="fk_student_profiles_student_tenant",
        ),
        sa.UniqueConstraint("student_id", name="uq_student_profiles_student"),
    )
    op.create_index("ix_student_profiles_tenant_id", "student_profiles", ["tenant_id"])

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
    op.drop_index("ix_student_profiles_tenant_id", table_name="student_profiles")
    op.drop_table("student_profiles")
