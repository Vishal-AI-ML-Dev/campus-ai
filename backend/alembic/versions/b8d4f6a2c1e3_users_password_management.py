"""users: password management columns (CA-03)

Revision ID: b8d4f6a2c1e3
Revises: f3a5c7e9b1d2
Create Date: 2026-11-29

Why: CA-03 (Account & Password Management, flag PASSWORD_MANAGEMENT_ENABLED)
adds self-service password change, admin password reset, a forced change after
a password someone else chose, and version-based access-token invalidation.

What upgrade does (additive only; no data rewritten)
  ALTER TABLE users ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT false
  ALTER TABLE users ADD COLUMN password_changed_at TIMESTAMPTZ NULL
  ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0
  Every existing row gets must_change_password=false (nobody is forced to change
  a password because of the migration), password_changed_at=NULL (unknown) and
  token_version=0. Access tokens minted before CA-03 carry no ``tv`` claim and
  are treated as version 0, so they keep working until their normal expiry or
  the next password change/reset. On PostgreSQL 11+ constant defaults are a
  catalog-only change (no table rewrite). ``users`` has no RLS policy; the
  runtime role's existing table grants cover the new columns.

Downgrade
  Drops the three columns. Pending forced changes and session versions are lost
  (accounts keep their current password hash). Nothing else is touched.
"""

from alembic import op
import sqlalchemy as sa


revision = "b8d4f6a2c1e3"
down_revision = "f3a5c7e9b1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "users",
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "token_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "must_change_password")
