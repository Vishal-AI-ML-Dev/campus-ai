"""Milestone 2: institute deactivation time and logout marker

Revision ID: e5a7c9d1f3b6
Revises: d4f6a8c0e2b3
Create Date: 2026-12-23

Additive only; no existing column, policy, grant or row is changed.

  * tenants.deactivated_at (NULL)        - when the institute was deactivated.
    Existing sessions end 30 minutes later (owner decision B).
  * refresh_tokens.logged_out_at (NULL)  - set by logout; access tokens of that
    login are refused from then on.
  * Postgres: trigger ``trg_tenants_stamp_deactivation`` keeps deactivated_at in
    step with is_active, so a plain SQL UPDATE is covered as well as the app.

Institutes that are ALREADY inactive keep deactivated_at = NULL, which means "no
grace period": with enforcement on, their sessions end at once.

Run this BEFORE deploying the code that uses it: the ORM selects both columns.

Downgrade drops the trigger, its function and both columns.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5a7c9d1f3b6"
down_revision: Union[str, Sequence[str], None] = "d4f6a8c0e2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("refresh_tokens", sa.Column("logged_out_at", sa.DateTime(timezone=True), nullable=True))
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        """
        CREATE FUNCTION app.stamp_tenant_deactivation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            IF OLD.is_active AND NOT NEW.is_active THEN
                NEW.deactivated_at := COALESCE(NEW.deactivated_at, now());
            ELSIF NEW.is_active THEN
                NEW.deactivated_at := NULL;
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_tenants_stamp_deactivation
            BEFORE UPDATE OF is_active ON tenants
            FOR EACH ROW EXECUTE FUNCTION app.stamp_tenant_deactivation()
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_tenants_stamp_deactivation ON tenants")
        op.execute("DROP FUNCTION IF EXISTS app.stamp_tenant_deactivation()")
    op.drop_column("refresh_tokens", "logged_out_at")
    op.drop_column("tenants", "deactivated_at")
