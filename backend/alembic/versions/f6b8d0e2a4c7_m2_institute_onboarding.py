"""Milestone 2: reviewed institute onboarding (platform-level tables + RLS)

Revision ID: f6b8d0e2a4c7
Revises: e5a7c9d1f3b6
Create Date: 2026-12-23

Additive only. Owner decision A: an institute applies, CampusAI reviews it, and
only an approval creates the tenant and its first admin's invitation.

  * platform_operators            - accounts allowed to review. The application
    role can read it, never write it (operator CLI only, owner role).
  * institute_applications        - one per institute; one open application per
    code and per e-mail.
  * institute_application_events  - append-only history.

These tables have no tenant. FORCE RLS keeps applications invisible unless the
transaction set ``app.platform_onboarding`` (onboarding service only).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f6b8d0e2a4c7"
down_revision: Union[str, Sequence[str], None] = "e5a7c9d1f3b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OPEN = sa.text("status IN ('pending_review', 'more_info_requested')")
_SCOPED = ("institute_applications", "institute_application_events")


def _created():
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "platform_operators",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        _created(),
    )
    op.create_table(
        "institute_applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(63), nullable=False),
        sa.Column("contact_name", sa.String(255), nullable=False),
        sa.Column("contact_email", sa.String(255), nullable=False),
        sa.Column("contact_phone", sa.String(30), nullable=True),
        sa.Column("website", sa.String(300), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("status_token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("reviewed_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_institute_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("invite_id", sa.Integer(), sa.ForeignKey("tenant_invites.id", ondelete="SET NULL"), nullable=True),
        _created(),
        sa.CheckConstraint(
            "status IN ('pending_review', 'more_info_requested', 'approved', 'rejected')",
            name="ck_institute_applications_status",
        ),
    )
    op.create_index("ix_institute_applications_status", "institute_applications", ["status"])
    for name, column in (("slug", "slug"), ("email", "contact_email")):
        op.create_index(f"uq_institute_applications_open_{name}", "institute_applications", [column],
                        unique=True, postgresql_where=_OPEN, sqlite_where=_OPEN)
    op.create_table(
        "institute_application_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(),
                  sa.ForeignKey("institute_applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        _created(),
    )
    op.create_index("ix_institute_application_events_application_id", "institute_application_events", ["application_id"])

    if op.get_bind().dialect.name != "postgresql":
        return
    for table in (*_SCOPED, "platform_operators"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    for table in _SCOPED:
        op.execute(
            f"""
            CREATE POLICY platform_onboarding ON {table}
                USING (current_setting('app.platform_onboarding', true) = 'on')
                WITH CHECK (current_setting('app.platform_onboarding', true) = 'on')
            """
        )
    # No write policy for anyone but the role that runs the migrations.
    op.execute("CREATE POLICY platform_operators_read ON platform_operators FOR SELECT USING (true)")
    op.execute("CREATE POLICY platform_operators_owner ON platform_operators FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)")


def downgrade() -> None:
    op.drop_table("institute_application_events")
    op.drop_table("institute_applications")
    op.drop_table("platform_operators")
