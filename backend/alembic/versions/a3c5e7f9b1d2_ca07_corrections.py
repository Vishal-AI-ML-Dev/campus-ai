"""CA-07 correction round: offer revocation/upgrade, institute time zone,
principal oversight grants, record versioning, non-cascading final records.

Revision ID: a3c5e7f9b1d2
Revises: f8b2c4d6e1a3
Create Date: 2026-12-01

Additive only:
  * ``offer_status`` gains ``revoked`` (Policy A/C). Postgres: ``ALTER TYPE ...
    ADD VALUE IF NOT EXISTS`` in an autocommit block (same as ``expired``).
  * ``institute_profiles.timezone`` (nullable IANA name; NULL = Asia/Kolkata).
  * ``placement_records.version`` (optimistic concurrency, default 1).
  * Two new tenant tables with ENABLE + FORCE RLS and the ``tenant_isolation``
    policy: ``placement_principal_viewers`` and ``placement_offer_upgrades``.
  * ``placement_records`` foreign keys to offers / applications / drives no
    longer CASCADE (NO ACTION): a final record cannot disappear with a parent
    row. Deleting a whole institute still works (all rows go in one statement).

Downgrade REFUSES while any offer is ``revoked`` (it would have to rewrite
history); otherwise it drops the two tables and two columns and restores the
cascading foreign keys. Postgres cannot drop an enum value: ``revoked`` stays
(unused), which is harmless.
"""

from alembic import op
import sqlalchemy as sa

revision = "a3c5e7f9b1d2"
down_revision = "f8b2c4d6e1a3"
branch_labels = None
depends_on = None

_NEW_TABLES = ("placement_principal_viewers", "placement_offer_upgrades")
_RECORD_FKS = (
    ("fk_placement_records_offer", "offer_id", "offers"),
    ("fk_placement_records_application", "application_id", "applications"),
    ("fk_placement_records_drive", "drive_id", "drives"),
)


def _now():
    return sa.text("now()")


def upgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    if pg:
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE offer_status ADD VALUE IF NOT EXISTS 'revoked'")

    op.add_column("institute_profiles", sa.Column("timezone", sa.String(64), nullable=True))
    op.add_column(
        "placement_records", sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1"))
    )

    op.create_table(
        "placement_principal_viewers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "granted_by_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_principal_viewers_granted_by"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_placement_principal_viewers_user",
        ),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_placement_principal_viewers"),
    )
    op.create_index("ix_placement_principal_viewers_user_id", "placement_principal_viewers", ["user_id"])

    op.create_table(
        "placement_offer_upgrades",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column(
            "offer_id", sa.Integer(),
            sa.ForeignKey("offers.id", ondelete="CASCADE", name="fk_placement_offer_upgrades_offer"), nullable=False,
        ),
        sa.Column(
            "replaces_offer_id", sa.Integer(),
            sa.ForeignKey("offers.id", ondelete="CASCADE", name="fk_placement_offer_upgrades_replaces"),
            nullable=False,
        ),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="approved"),
        sa.Column(
            "approved_by_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_placement_offer_upgrades_approved_by"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["student_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE",
            name="fk_placement_offer_upgrades_student",
        ),
        sa.UniqueConstraint("offer_id", name="uq_placement_offer_upgrades_offer"),
        sa.CheckConstraint(
            "status IN ('approved', 'completed', 'cancelled')", name="ck_placement_offer_upgrades_status"
        ),
    )
    op.create_index("ix_placement_offer_upgrades_student_id", "placement_offer_upgrades", ["student_id"])

    for table in _NEW_TABLES:
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])

    if not pg:
        return
    for name, column, target in _RECORD_FKS:
        op.drop_constraint(name, "placement_records", type_="foreignkey")
        op.create_foreign_key(name, "placement_records", target, [column], ["id"])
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
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    in_use = bind.execute(
        sa.text("SELECT COUNT(*) FROM offers WHERE CAST(status AS VARCHAR) = 'revoked'")
    ).scalar()
    if in_use:
        raise RuntimeError(
            "Cannot downgrade a3c5e7f9b1d2: revoked offers exist. "
            "Turn PLACEMENT_RECRUITMENT_ENABLED off instead (the normal rollback keeps the data)."
        )
    if pg:
        for table in _NEW_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        for name, column, target in _RECORD_FKS:
            op.drop_constraint(name, "placement_records", type_="foreignkey")
            op.create_foreign_key(name, "placement_records", target, [column], ["id"], ondelete="CASCADE")
    for table in ("placement_offer_upgrades", "placement_principal_viewers"):
        op.drop_table(table)
    op.drop_column("placement_records", "version")
    op.drop_column("institute_profiles", "timezone")
