"""CA-10: read-only academic oversight grants (+ RLS) and an audit-history index

Revision ID: d4f6a8c0e2b3
Revises: c2e4a6b8d0f1
Create Date: 2026-12-02

Owner decision Q1 (2026-12-02): HOD and principal dashboards use admin-given,
read-only grants on teacher accounts. Additive only; no existing table, column,
policy or grant is changed.

  * oversight_department_grants - HOD: (teacher, department) pairs.
  * oversight_principal_grants  - principal: one row per teacher.
  * ix_audit_logs_tenant_created - (tenant_id, created_at) for the per-institute,
    newest-first audit history (CA-10 search/export).

The grantee is pinned to the same institute by a composite (user_id, tenant_id)
foreign key (like the CA-07 viewer tables); the department is checked in the
application. ENABLE + FORCE ROW LEVEL SECURITY and the standard
``tenant_isolation`` policy (Postgres-only block).

Downgrade drops both tables (every grant is lost; HODs/principals then see
nothing, which fails safe) and the index.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4f6a8c0e2b3"
down_revision: Union[str, Sequence[str], None] = "c2e4a6b8d0f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW_TABLES = ("oversight_department_grants", "oversight_principal_grants")


def _now():
    return sa.text("CURRENT_TIMESTAMP")


def upgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"

    op.create_table(
        "oversight_department_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "department_id", sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="CASCADE", name="fk_oversight_department_grants_department"),
            nullable=False,
        ),
        sa.Column(
            "granted_by_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_oversight_department_grants_granted_by"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_oversight_department_grants_user",
        ),
        sa.UniqueConstraint("user_id", "department_id", name="uq_oversight_department_grants"),
    )
    op.create_index("ix_oversight_department_grants_user_id", "oversight_department_grants", ["user_id"])
    op.create_index(
        "ix_oversight_department_grants_department_id", "oversight_department_grants", ["department_id"]
    )

    op.create_table(
        "oversight_principal_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "granted_by_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_oversight_principal_grants_granted_by"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_oversight_principal_grants_user",
        ),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_oversight_principal_grants"),
    )
    op.create_index("ix_oversight_principal_grants_user_id", "oversight_principal_grants", ["user_id"])

    for table in _NEW_TABLES:
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])

    op.create_index("ix_audit_logs_tenant_created", "audit_logs", ["tenant_id", "created_at"])

    if not pg:
        return
    for table in _NEW_TABLES:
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
    pg = op.get_bind().dialect.name == "postgresql"
    if pg:
        for table in _NEW_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_audit_logs_tenant_created", table_name="audit_logs")
    for table in ("oversight_principal_grants", "oversight_department_grants"):
        op.drop_table(table)
