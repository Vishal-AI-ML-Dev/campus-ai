"""Milestone 2: Smart Timetable - one-day lecture adjustments (+ RLS)

Revision ID: a7c9e1f3b5d8
Revises: f6b8d0e2a4c7
Create Date: 2026-12-23

Additive only. The weekly timetable and the faculty mappings are not touched.

  * lecture_adjustments        - one lecture (slot + date) needing a substitute;
    at most one live (pending/accepted) row per lecture.
  * lecture_adjustment_offers  - the teachers asked, and their answers.
  * lecture_adjustment_events  - append-only history (admin audit view).
  * attendance_records.lecture_adjustment_id (NULL) - set when the accepted
    substitute marked the attendance.

ENABLE + FORCE ROW LEVEL SECURITY with the standard ``tenant_isolation`` policy.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7c9e1f3b5d8"
down_revision: Union[str, Sequence[str], None] = "f6b8d0e2a4c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ACTIVE = sa.text("status IN ('pending', 'accepted')")
_TABLES = ("lecture_adjustments", "lecture_adjustment_offers", "lecture_adjustment_events")
_FK = "fk_attendance_records_lecture_adjustment"


def _fk(name: str, target: str, ondelete: str = "SET NULL", nullable: bool = True):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable)


def _tenant():
    return _fk("tenant_id", "tenants.id", "CASCADE", nullable=False)


def _created():
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "lecture_adjustments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _fk("timetable_entry_id", "timetable_entries.id"),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        _fk("section_id", "sections.id"),
        _fk("subject_id", "subjects.id"),
        sa.Column("room", sa.String(100), nullable=True),
        _fk("original_teacher_id", "users.id"),
        _fk("requested_by_id", "users.id"),
        _fk("substitute_id", "users.id"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("previous_state", sa.JSON(), nullable=False),
        sa.Column("updated_state", sa.JSON(), nullable=True),
        _created(),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'declined', 'cancelled', 'closed')",
                           name="ck_lecture_adjustments_status"),
    )
    op.create_index("uq_lecture_adjustments_active", "lecture_adjustments", ["timetable_entry_id", "date"],
                    unique=True, postgresql_where=_ACTIVE, sqlite_where=_ACTIVE)
    op.create_index("ix_lecture_adjustments_tenant_date", "lecture_adjustments", ["tenant_id", "date"])
    for column in ("timetable_entry_id", "section_id", "substitute_id"):
        op.create_index(f"ix_lecture_adjustments_{column}", "lecture_adjustments", [column])

    op.create_table(
        "lecture_adjustment_offers",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _fk("adjustment_id", "lecture_adjustments.id", "CASCADE", nullable=False),
        _fk("teacher_id", "users.id", "CASCADE", nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("adjustment_id", "teacher_id", name="uq_lecture_adjustment_offers_teacher"),
        sa.CheckConstraint("status IN ('offered', 'accepted', 'rejected', 'unavailable', 'withdrawn')",
                           name="ck_lecture_adjustment_offers_status"),
    )
    op.create_index("ix_lecture_adjustment_offers_teacher_id", "lecture_adjustment_offers", ["teacher_id"])

    op.create_table(
        "lecture_adjustment_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        _fk("adjustment_id", "lecture_adjustments.id", "CASCADE", nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        _fk("actor_id", "users.id"),
        sa.Column("actor_name", sa.String(255), nullable=True),
        sa.Column("system_generated", sa.Boolean(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        _created(),
    )
    op.create_index("ix_lecture_adjustment_events_adjustment_id", "lecture_adjustment_events", ["adjustment_id"])
    for table in _TABLES:
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])

    with op.batch_alter_table("attendance_records") as batch:
        batch.add_column(sa.Column("lecture_adjustment_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(_FK, "lecture_adjustments", ["lecture_adjustment_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_attendance_records_lecture_adjustment_id", "attendance_records", ["lecture_adjustment_id"])

    if op.get_bind().dialect.name != "postgresql":
        return
    for table in _TABLES:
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
    op.drop_index("ix_attendance_records_lecture_adjustment_id", table_name="attendance_records")
    with op.batch_alter_table("attendance_records") as batch:
        batch.drop_constraint(_FK, type_="foreignkey")
        batch.drop_column("lecture_adjustment_id")
    for table in reversed(_TABLES):
        op.drop_table(table)
