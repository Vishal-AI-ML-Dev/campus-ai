"""mock interview: per-session AI-processing consent (+ RLS)

Revision ID: c2e4a6b8d0f1
Revises: b7d9f1a3c5e8
Create Date: 2026-12-02

CA-09 privacy correction M5 (owner decision 2026-12-02): an AI mock interview
needs a separate, explicit, per-session AI-processing consent, independent of
the CA-08 Career Intelligence consent. One new tenant-scoped table; no
existing table, column, policy or grant is changed.

  * mock_interview_consents - one immutable row per interview session: the
    student, institute, session, decision (granted / declined), the version of
    the notice that was shown and the time. No résumé text or other content.

References its session through (session_id, tenant_id) and its student through
(student_id, tenant_id), like the other mock-interview tables, so no row can
point at another institute's data. ENABLE + FORCE ROW LEVEL SECURITY and the
standard ``tenant_isolation`` policy (Postgres-only block).

Downgrade drops the table and every recorded decision; the application then
cannot start any AI mock interview (no consent can be found), which fails safe.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2e4a6b8d0f1"
down_revision: Union[str, Sequence[str], None] = "b7d9f1a3c5e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = "mock_interview_consents"


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(length=10), nullable=False),
        sa.Column("notice_version", sa.String(length=40), nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["session_id", "tenant_id"],
            ["mock_interview_sessions.id", "mock_interview_sessions.tenant_id"],
            ondelete="CASCADE",
            name="fk_mock_interview_consents_session_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["student_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            ondelete="CASCADE",
            name="fk_mock_interview_consents_student_tenant",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", name="uq_mock_interview_consents_session"),
        sa.CheckConstraint(
            "decision IN ('granted', 'declined')", name="ck_mock_interview_consents_decision"
        ),
    )
    op.create_index(op.f("ix_mock_interview_consents_tenant_id"), _TABLE, ["tenant_id"])
    op.create_index(op.f("ix_mock_interview_consents_session_id"), _TABLE, ["session_id"])
    op.create_index(op.f("ix_mock_interview_consents_student_id"), _TABLE, ["student_id"])

    # --- Postgres Row-Level Security (defense-in-depth) ---------------------
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation ON {_TABLE}
            FOR ALL
            USING (tenant_id = app.current_tenant_id())
            WITH CHECK (tenant_id = app.current_tenant_id())
        """
    )


def downgrade() -> None:
    """Downgrade schema (drops every recorded consent decision)."""
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {_TABLE}")
        op.execute(f"ALTER TABLE {_TABLE} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {_TABLE} DISABLE ROW LEVEL SECURITY")
    op.drop_index(op.f("ix_mock_interview_consents_student_id"), table_name=_TABLE)
    op.drop_index(op.f("ix_mock_interview_consents_session_id"), table_name=_TABLE)
    op.drop_index(op.f("ix_mock_interview_consents_tenant_id"), table_name=_TABLE)
    op.drop_table(_TABLE)
