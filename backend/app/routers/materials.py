"""Study Hub (materials) module.

  * TEACHER/ADMIN: upload study material/notes for a section (optionally tied
    to a subject), list a section's materials, and delete uploads (admins any,
    teachers only their own).
  * STUDENT: browse their own section's materials (optionally filtered by
    subject) and open a single item.

Material is link-based (an external URL) and/or inline notes text - there is no
file storage yet (signed-URL uploads can be added later). Mounted under the
`/materials` prefix by `main.py`.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Material, Subject, User, UserRole
from pagination import Pagination, paginate, pagination_params
from app.schemas import MaterialCreate, MaterialOut
from app.core.security import (
    get_current_tenant_id,
    get_current_user,
    get_scoped_section,
    require_roles,
)
from app.services import classroom

router = APIRouter(prefix="/materials", tags=["materials"])

# Uploading + deleting material is staff work (teacher or admin).
staff_only = require_roles(UserRole.teacher, UserRole.admin)


@router.post("", response_model=MaterialOut, status_code=status.HTTP_201_CREATED)
def create_material(
    payload: MaterialCreate,
    db: Session = Depends(get_db),
    staff: User = Depends(staff_only),
) -> Material:
    """Upload a study material for a section (optionally tied to a subject)."""
    if not (payload.content or payload.link):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide notes content or a resource link",
        )
    if classroom.enabled_for(staff):
        # CA-05.1: only for an assigned section (+ a subject taught there).
        sec = classroom.require_section(db, staff, payload.section_id)
        if payload.subject_id is not None:
            classroom.require_subject_in_section(db, staff, sec, payload.subject_id)
    if get_scoped_section(db, payload.section_id, staff.tenant_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Section not found"
        )
    if (
        payload.subject_id is not None
        and db.get(Subject, payload.subject_id) is None
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found"
        )
    material = Material(
        tenant_id=staff.tenant_id,
        section_id=payload.section_id,
        subject_id=payload.subject_id,
        title=payload.title,
        description=payload.description,
        content=payload.content,
        link=payload.link,
        category=payload.category,
        uploaded_by_id=staff.id,
    )
    db.add(material)
    db.commit()
    db.refresh(material)
    return material


@router.get(
    "",
    response_model=list[MaterialOut],
)
def list_materials(
    response: Response,
    section_id: int | None = None,
    subject_id: int | None = None,
    db: Session = Depends(get_db),
    tenant_id: int = Depends(get_current_tenant_id),
    page: Pagination = Depends(pagination_params),
    staff: User = Depends(staff_only),
) -> list[Material]:
    """List materials (staff), optionally filtered by section and/or subject.

    Tenant-scoped: staff only see their own institute's materials.
    """
    stmt = select(Material).where(Material.tenant_id == tenant_id)
    if classroom.enabled_for(staff):
        allowed = classroom.section_ids_filter(classroom.scope_for(db, staff))
        if allowed is not None:  # CA-05.1: teacher -> assigned sections only
            stmt = stmt.where(Material.section_id.in_(allowed or {0}))
    if section_id is not None:
        stmt = stmt.where(Material.section_id == section_id)
    if subject_id is not None:
        stmt = stmt.where(Material.subject_id == subject_id)
    return list(
        paginate(db, response, stmt.order_by(Material.created_at.desc()), page)
    )


@router.get("/me", response_model=list[MaterialOut])
def my_materials(
    response: Response,
    subject_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    page: Pagination = Depends(pagination_params),
) -> list[Material]:
    """The logged-in student's section materials (optionally by subject)."""
    if current_user.section_id is None:
        response.headers["X-Total-Count"] = "0"
        return []
    stmt = select(Material).where(
        Material.section_id == current_user.section_id,
        Material.tenant_id == current_user.tenant_id,
    )
    if subject_id is not None:
        stmt = stmt.where(Material.subject_id == subject_id)
    return list(
        paginate(db, response, stmt.order_by(Material.created_at.desc()), page)
    )


@router.get("/{material_id}", response_model=MaterialOut)
def get_material(
    material_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Material:
    """Open a single material. Students may only read their own section's."""
    material = db.get(Material, material_id)
    # Tenant guard: nobody can read another institute's material.
    if material is None or material.tenant_id != current_user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Material not found"
        )
    is_staff = current_user.role in (
        UserRole.teacher,
        UserRole.admin,
        UserRole.tpo,
    )
    if not is_staff and material.section_id != current_user.section_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not allowed to view this material",
        )
    return material


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_material(
    material_id: int,
    db: Session = Depends(get_db),
    staff: User = Depends(staff_only),
) -> None:
    """Delete a material. Admins can delete any; teachers only their own."""
    material = db.get(Material, material_id)
    # Tenant guard: staff can only touch their own institute's material.
    if material is None or material.tenant_id != staff.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Material not found"
        )
    if staff.role != UserRole.admin and material.uploaded_by_id != staff.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own uploads",
        )
    db.delete(material)
    db.commit()
