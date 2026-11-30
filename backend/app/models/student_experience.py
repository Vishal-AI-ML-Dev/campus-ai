"""CA-06 Student Experience & Lifecycle ORM model.

``student_profiles`` holds the few fields a student may edit about themself
(CA-06.1, owner decision 2026-11-30): phone, headline, bio, location and three
public profile links. Everything else about a student stays staff-controlled:
name and login email (CA-04 admin correction), roll number / graduation year /
marks (placement profile, TPO), section and academic records (CA-04/CA-05).

One row per student (unique), created on the first save. Tenant-scoped with
FORCE RLS on Postgres (migration e6f9a3b5d7c8). The composite foreign key
(student_id, tenant_id) -> users(id, tenant_id) makes a row for a student of
another institute impossible at the database level.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

STUDENT_PROFILE_FIELDS = (
    "phone",
    "headline",
    "bio",
    "location",
    "linkedin_url",
    "github_url",
    "portfolio_url",
)


class StudentProfile(Base):
    __tablename__ = "student_profiles"
    __table_args__ = (
        ForeignKeyConstraint(
            ["student_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            ondelete="CASCADE",
            name="fk_student_profiles_student_tenant",
        ),
        UniqueConstraint("student_id", name="uq_student_profiles_student"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(120), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str | None] = mapped_column(String(100), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    github_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    portfolio_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
