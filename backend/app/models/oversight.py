"""CA-10 read-only academic oversight grants (migration d4f6a8c0e2b3).

Owner decision Q1 (2026-12-02): CampusAI has no HOD or principal role; an
administrator grants read-only oversight to a teacher account:

* ``OversightDepartmentGrant`` - HOD: the teacher may read the academic
  dashboards and reports of that department (one row per department).
* ``OversightPrincipalGrant`` - principal: institute-wide read-only view.

Administrators always see the whole institute without a grant. These grants
are separate from the CA-07 placement viewer grants (``placement_*_viewers``),
which are unchanged and still govern placement packages. Both tables are
tenant-scoped with ENABLE + FORCE RLS (``tenant_isolation``); the grantee is
pinned to the same institute by a composite ``(user_id, tenant_id)`` key.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _user_fk(name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["user_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE", name=name
    )


class OversightDepartmentGrant(Base):
    __tablename__ = "oversight_department_grants"
    __table_args__ = (
        _user_fk("fk_oversight_department_grants_user"),
        UniqueConstraint("user_id", "department_id", name="uq_oversight_department_grants"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("departments.id", ondelete="CASCADE", name="fk_oversight_department_grants_department"),
        nullable=False,
        index=True,
    )
    granted_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_oversight_department_grants_granted_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class OversightPrincipalGrant(Base):
    __tablename__ = "oversight_principal_grants"
    __table_args__ = (
        _user_fk("fk_oversight_principal_grants_user"),
        UniqueConstraint("tenant_id", "user_id", name="uq_oversight_principal_grants"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    granted_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_oversight_principal_grants_granted_by"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
