"""People / roster routes (staff-facing).

Lets teachers, TPOs, and admins list students - optionally filtered to one
section - so they can build attendance rosters and gradebook views.

This fills the gap where students are linked to a section (`users.section_id`)
but previously only admins could enumerate users. Reads here are open to all
staff roles; assigning a student to a section stays admin-only (see admin.py).

Mounted under the `/people` prefix by `main.py`.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Section, User, UserRole
from pagination import Pagination, paginate, pagination_params
from app.schemas import UserOut
from app.core.security import require_roles
from app.services import classroom

router = APIRouter(prefix="/people", tags=["people"])

# Rosters are staff work: teachers (attendance/gradebook), TPOs, and admins.
staff_only = require_roles(UserRole.teacher, UserRole.tpo, UserRole.admin)


@router.get(
    "/students",
    response_model=list[UserOut],
)
def list_students(
    response: Response,
    section_id: int | None = None,
    db: Session = Depends(get_db),
    staff: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
) -> list[User]:
    """List ACTIVE student accounts, optionally filtered to one section.

    Pass ?section_id=<id> to get just that section's roster (e.g. for marking
    attendance). Omit it to list every student the caller may see (CA-05, feature
    on: a teacher sees only assigned sections either way). Inactive accounts (pending
    sign-up requests and disabled students) are excluded; admins see them on
    the Users page (GET /admin/users).
    """
    stmt = select(User).where(
        User.role == UserRole.student,
        User.tenant_id == staff.tenant_id,
        User.is_active.is_(True),
    )
    teacher_scoped = staff.role == UserRole.teacher and classroom.enabled_for(staff)
    if teacher_scoped:
        # CA-05.1: a teacher only ever lists students of assigned sections -
        # with or without ?section_id (no section filter is NOT "everyone"; a
        # teacher with no assigned section sees nobody). Admin and TPO keep the
        # institute-wide list.
        allowed = classroom.scope_for(db, staff).section_ids
        stmt = stmt.where(User.section_id.in_(allowed or {0}))
    if section_id is not None:
        if teacher_scoped:
            classroom.require_section(db, staff, section_id)
        section = db.get(Section, section_id)
        # Another institute's section id is "not found" (never an empty 200).
        if section is None or section.tenant_id != staff.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Section not found"
            )
        stmt = stmt.where(User.section_id == section_id)
    return list(paginate(db, response, stmt.order_by(User.full_name), page))
