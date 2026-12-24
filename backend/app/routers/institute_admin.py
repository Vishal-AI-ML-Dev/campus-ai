"""CA-04 Institute Administration & Academic Structure (``/institute-admin``).

Feature flag ``INSTITUTE_ADMIN_ENABLED`` (default off): every route here is a
404 while it is off. All writes are institute-admin only; the institute is
always the authenticated admin's own (never taken from the request), and any
id from another institute is a 404 exactly like an unknown id. Every change is
audited through ``record_audit`` in the same transaction.

Existing endpoints are reused, not duplicated: departments and sections are
still CREATED through ``POST /admin/departments`` and
``POST /admin/departments/{id}/sections``; this router edits, links, archives
and (only when nothing depends on them) deletes them.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.quota import heavy_request
from app.core.security import apply_tenant_guc, get_current_user, get_scoped_user, require_roles
from app.models import (
    AcademicTerm,
    AcademicYear,
    Batch,
    Department,
    FacultySectionAssignment,
    FacultySubjectAssignment,
    InstituteProfile,
    Result,
    Section,
    StudentEnrollment,
    StudentProgressionRun,
    Subject,
    Tenant,
    User,
    UserRole,
)
from app.routers.audit import record_audit
from app.schemas.institute_admin import (
    AcademicTermCreate,
    AcademicTermOut,
    AcademicTermUpdate,
    AcademicYearCreate,
    AcademicYearOut,
    AcademicYearUpdate,
    AdminUserRowOut,
    BatchCreate,
    BatchOut,
    BatchUpdate,
    DepartmentAdminOut,
    DepartmentUpdate,
    EnrollmentCreate,
    EnrollmentOut,
    FacultySectionAssignmentCreate,
    FacultySectionAssignmentOut,
    FacultySubjectAssignmentCreate,
    FacultySubjectAssignmentOut,
    GraduationCreate,
    InstituteProfileOut,
    InstituteProfileUpdate,
    InstituteReportOut,
    MyTeachingAssignmentsOut,
    ProgressionResultOut,
    ProgressionRunOut,
    PromotionCreate,
    SectionAdminOut,
    SectionUpdate,
    StudentAdminRowOut,
    SubjectAdminCreate,
    SubjectAdminOut,
    SubjectUpdate,
    UserProfileUpdate,
)
from app.services import institute_admin as svc
from app.services.institute_admin import conflict, not_found, scoped, unprocessable
from pagination import Pagination, paginate, pagination_params


def require_institute_admin_enabled(current_user: User = Depends(get_current_user)) -> User:
    """Gate for every route here: 404 while INSTITUTE_ADMIN_ENABLED is off."""
    if not svc.enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return current_user


router = APIRouter(
    prefix="/institute-admin",
    tags=["institute-admin"],
    dependencies=[Depends(apply_tenant_guc), Depends(require_institute_admin_enabled)],
)

admin_only = require_roles(UserRole.admin)
staff_only = require_roles(UserRole.admin, UserRole.teacher, UserRole.tpo)

# Accounts an institute admin may correct here (recruiters have their own flow).
_EDITABLE_ROLES = frozenset({UserRole.admin, UserRole.tpo, UserRole.teacher, UserRole.student})


def _changes(obj, payload, fields: list[str]) -> list[str]:
    """Apply the provided fields; return 'field' labels that actually changed."""
    changed = []
    for name in fields:
        if name in payload.model_fields_set:
            value = getattr(payload, name)
            if getattr(obj, name) != value:
                setattr(obj, name, value)
                changed.append(name)
    return changed


# =============================================================================
# CA-04.1 user profile correction (+ CA-04.3 status visibility via search)
# =============================================================================
@router.get("/users", response_model=list[AdminUserRowOut])
def search_users(
    response: Response,
    q: str | None = Query(default=None, max_length=100),
    role: UserRole | None = None,
    account_status: str | None = Query(default=None, pattern="^(active|inactive|pending)$"),
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
    page: Pagination = Depends(pagination_params),
) -> list[User]:
    """Search the institute's accounts by name/email, role and status (paginated)."""
    stmt = select(User).where(User.tenant_id == admin.tenant_id)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.full_name).like(like), func.lower(User.email).like(like)))
    if role is not None:
        stmt = stmt.where(User.role == role)
    if account_status == "active":
        stmt = stmt.where(User.is_active.is_(True))
    elif account_status == "inactive":
        stmt = stmt.where(User.is_active.is_(False), User.approval_pending.is_(False))
    elif account_status == "pending":
        stmt = stmt.where(User.approval_pending.is_(True))
    return list(paginate(db, response, stmt.order_by(User.full_name, User.id), page))


@router.patch("/users/{user_id}/profile", response_model=AdminUserRowOut)
def correct_user_profile(
    user_id: int,
    payload: UserProfileUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> User:
    """Correct a student/staff member's name and/or login email.

    The account keeps its id, role, password, sessions, section and every
    related record; only the given fields change. Emails are unique across the
    platform, compared case-insensitively (409 on a clash). The new email is
    the login from the next sign-in on.
    """
    user = get_scoped_user(db, user_id, admin.tenant_id)
    if user is None:
        raise not_found("User")
    if user.role not in _EDITABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Recruiter accounts are managed through the recruiter workflow",
        )
    notes: list[str] = []
    if "full_name" in payload.model_fields_set and payload.full_name != user.full_name:
        notes.append(f"name '{user.full_name}' -> '{payload.full_name}'")
        user.full_name = payload.full_name
    if "email" in payload.model_fields_set and payload.email != user.email:
        new_email = str(payload.email)
        clash = db.scalar(
            select(User.id).where(func.lower(User.email) == new_email.lower(), User.id != user.id)
        )
        if clash is not None:
            raise conflict("Email already registered")
        notes.append(f"email {user.email} -> {new_email}")
        user.email = new_email
    if not notes:
        return user
    record_audit(
        db,
        admin,
        action="user.profile_correct",
        summary=f"Corrected account #{user.id}: " + "; ".join(notes),
        target_type="user",
        target_id=user.id,
    )
    svc.commit_or_conflict(db, "Email already registered")
    db.refresh(user)
    return user


# =============================================================================
# CA-04.2 institute profile / settings
# =============================================================================
_PROFILE_FIELDS = [
    "short_name", "institute_code", "affiliation", "established_year", "contact_email",
    "contact_phone", "website", "address_line", "city", "state", "postal_code", "country",
    "default_program_years", "academic_year_start_month",
]


def _profile_out(tenant: Tenant, profile: InstituteProfile | None) -> InstituteProfileOut:
    data = {"tenant_id": tenant.id, "name": tenant.name, "slug": tenant.slug, "is_active": tenant.is_active}
    if profile is not None:
        data.update({k: getattr(profile, k) for k in _PROFILE_FIELDS})
        data["updated_at"] = profile.updated_at
    return InstituteProfileOut(**data)


@router.get("/profile", response_model=InstituteProfileOut)
def get_institute_profile(
    db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> InstituteProfileOut:
    tenant = db.get(Tenant, admin.tenant_id)
    profile = db.scalar(select(InstituteProfile).where(InstituteProfile.tenant_id == admin.tenant_id))
    return _profile_out(tenant, profile)


@router.put("/profile", response_model=InstituteProfileOut)
def update_institute_profile(
    payload: InstituteProfileUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> InstituteProfileOut:
    """Update the institute's name and details. The slug and status are not editable here."""
    tenant = db.get(Tenant, admin.tenant_id)
    profile = db.scalar(select(InstituteProfile).where(InstituteProfile.tenant_id == admin.tenant_id))
    if profile is None:
        profile = InstituteProfile(tenant_id=admin.tenant_id, default_program_years=4, academic_year_start_month=7)
        db.add(profile)
    changed = []
    if "name" in payload.model_fields_set and payload.name != tenant.name:
        tenant.name = payload.name
        changed.append("name")
    for key in _PROFILE_FIELDS:
        if key in payload.model_fields_set:
            value = getattr(payload, key)
            value = str(value) if key == "contact_email" and value is not None else value
            if value == "":
                value = None
            if getattr(profile, key) != value:
                setattr(profile, key, value)
                changed.append(key)
    profile.updated_by_id = admin.id
    if changed:
        record_audit(
            db,
            admin,
            action="institute.profile_update",
            summary="Updated institute profile: " + ", ".join(changed),
            target_type="tenant",
            target_id=admin.tenant_id,
        )
    db.commit()
    db.refresh(profile)
    db.refresh(tenant)
    return _profile_out(tenant, profile)


# =============================================================================
# CA-04.4 academic years
# =============================================================================
def _check_year_dates(db: Session, tid: int, start, end, exclude_id: int | None = None) -> None:
    if end <= start:
        raise unprocessable("The end date must be after the start date")
    if (end - start).days > 731:
        raise unprocessable("An academic year cannot be longer than two years")
    stmt = select(AcademicYear).where(
        AcademicYear.tenant_id == tid, AcademicYear.start_date <= end, AcademicYear.end_date >= start
    )
    if exclude_id is not None:
        stmt = stmt.where(AcademicYear.id != exclude_id)
    clash = db.scalars(stmt).first()
    if clash is not None:
        raise conflict(f"These dates overlap the academic year {clash.name}")


def _year_out(db: Session, y: AcademicYear) -> AcademicYearOut:
    terms = db.scalar(select(func.count()).select_from(AcademicTerm).where(AcademicTerm.academic_year_id == y.id)) or 0
    enr = db.scalar(select(func.count()).select_from(StudentEnrollment).where(StudentEnrollment.academic_year_id == y.id)) or 0
    return AcademicYearOut(
        id=y.id, name=y.name, start_date=y.start_date, end_date=y.end_date, status=y.status,
        is_current=y.is_current, term_count=terms, enrollment_count=enr,
    )


@router.get("/academic-years", response_model=list[AcademicYearOut])
def list_academic_years(db: Session = Depends(get_db), user: User = Depends(staff_only)) -> list[AcademicYearOut]:
    rows = db.scalars(
        select(AcademicYear).where(AcademicYear.tenant_id == user.tenant_id).order_by(AcademicYear.start_date.desc())
    ).all()
    return [_year_out(db, y) for y in rows]


@router.post("/academic-years", response_model=AcademicYearOut, status_code=status.HTTP_201_CREATED)
def create_academic_year(
    payload: AcademicYearCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> AcademicYearOut:
    svc.lock_tenant(db, admin.tenant_id)
    _check_year_dates(db, admin.tenant_id, payload.start_date, payload.end_date)
    year = AcademicYear(tenant_id=admin.tenant_id, **payload.model_dump())
    db.add(year)
    svc.flush_or_conflict(db, "An academic year with this name already exists")
    record_audit(db, admin, "academic_year.create",
                 f"Created academic year {year.name} ({year.start_date} to {year.end_date})",
                 target_type="academic_year", target_id=year.id)
    svc.commit_or_conflict(db, "An academic year with this name already exists")
    db.refresh(year)
    return _year_out(db, year)


@router.patch("/academic-years/{year_id}", response_model=AcademicYearOut)
def update_academic_year(
    year_id: int, payload: AcademicYearUpdate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> AcademicYearOut:
    svc.lock_tenant(db, admin.tenant_id)
    year = scoped(db, AcademicYear, year_id, admin.tenant_id, "Academic year")
    start = payload.start_date if "start_date" in payload.model_fields_set else year.start_date
    end = payload.end_date if "end_date" in payload.model_fields_set else year.end_date
    if (start, end) != (year.start_date, year.end_date):
        _check_year_dates(db, admin.tenant_id, start, end, exclude_id=year.id)
        outside = db.scalars(
            select(AcademicTerm).where(
                AcademicTerm.academic_year_id == year.id,
                or_(AcademicTerm.start_date < start, AcademicTerm.end_date > end),
            )
        ).first()
        if outside is not None:
            raise conflict(f"The term {outside.name} would fall outside the new dates")
    if payload.status == "closed" and year.is_current:
        raise conflict("Make another academic year current before closing this one")
    changed = _changes(year, payload, ["name", "start_date", "end_date", "status"])
    if changed:
        record_audit(db, admin, "academic_year.update",
                     f"Updated academic year {year.name}: {', '.join(changed)}",
                     target_type="academic_year", target_id=year.id)
    svc.commit_or_conflict(db, "An academic year with this name already exists")
    db.refresh(year)
    return _year_out(db, year)


@router.post("/academic-years/{year_id}/make-current", response_model=AcademicYearOut)
def make_academic_year_current(
    year_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> AcademicYearOut:
    svc.lock_tenant(db, admin.tenant_id)
    year = scoped(db, AcademicYear, year_id, admin.tenant_id, "Academic year")
    if year.status == "closed":
        raise conflict("A closed academic year cannot be made current")
    for other in db.scalars(
        select(AcademicYear).where(AcademicYear.tenant_id == admin.tenant_id, AcademicYear.is_current.is_(True))
    ):
        other.is_current = False
    db.flush()
    year.is_current = True
    if year.status == "planned":
        year.status = "active"
    record_audit(db, admin, "academic_year.make_current", f"Made {year.name} the current academic year",
                 target_type="academic_year", target_id=year.id)
    svc.commit_or_conflict(db, "Another academic year was made current at the same time")
    db.refresh(year)
    return _year_out(db, year)


@router.delete("/academic-years/{year_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_academic_year(year_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    year = scoped(db, AcademicYear, year_id, admin.tenant_id, "Academic year")
    svc.refuse_if_dependents(db, "academic_years", year.id, "academic year")
    record_audit(db, admin, "academic_year.delete", f"Deleted unused academic year {year.name}",
                 target_type="academic_year", target_id=year.id)
    db.delete(year)
    svc.commit_or_conflict(db, "This academic year is in use and cannot be deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =============================================================================
# CA-04.5 terms / semesters
# =============================================================================
def _check_term_dates(db: Session, year: AcademicYear, start, end, exclude_id: int | None = None) -> None:
    if end <= start:
        raise unprocessable("The end date must be after the start date")
    if start < year.start_date or end > year.end_date:
        raise unprocessable(f"Term dates must lie within {year.name} ({year.start_date} to {year.end_date})")
    stmt = select(AcademicTerm).where(
        AcademicTerm.academic_year_id == year.id, AcademicTerm.start_date <= end, AcademicTerm.end_date >= start
    )
    if exclude_id is not None:
        stmt = stmt.where(AcademicTerm.id != exclude_id)
    clash = db.scalars(stmt).first()
    if clash is not None:
        raise conflict(f"These dates overlap the term {clash.name}")


def _term_out(t: AcademicTerm) -> AcademicTermOut:
    return AcademicTermOut(
        id=t.id, academic_year_id=t.academic_year_id, name=t.name, term_number=t.term_number,
        start_date=t.start_date, end_date=t.end_date, status=t.status,
    )


@router.get("/academic-terms", response_model=list[AcademicTermOut])
def list_academic_terms(
    academic_year_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(staff_only)
) -> list[AcademicTermOut]:
    stmt = select(AcademicTerm).where(AcademicTerm.tenant_id == user.tenant_id)
    if academic_year_id is not None:
        stmt = stmt.where(AcademicTerm.academic_year_id == academic_year_id)
    return [_term_out(t) for t in db.scalars(stmt.order_by(AcademicTerm.start_date))]


@router.post("/academic-terms", response_model=AcademicTermOut, status_code=status.HTTP_201_CREATED)
def create_academic_term(
    payload: AcademicTermCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> AcademicTermOut:
    svc.lock_tenant(db, admin.tenant_id)
    year = scoped(db, AcademicYear, payload.academic_year_id, admin.tenant_id, "Academic year")
    if year.status == "closed":
        raise conflict("Terms cannot be added to a closed academic year")
    _check_term_dates(db, year, payload.start_date, payload.end_date)
    term = AcademicTerm(tenant_id=admin.tenant_id, **payload.model_dump())
    db.add(term)
    svc.flush_or_conflict(db, "This academic year already has a term with this name or number")
    record_audit(db, admin, "academic_term.create", f"Created term {term.name} in {year.name}",
                 target_type="academic_term", target_id=term.id)
    svc.commit_or_conflict(db, "This academic year already has a term with this name or number")
    db.refresh(term)
    return _term_out(term)


@router.patch("/academic-terms/{term_id}", response_model=AcademicTermOut)
def update_academic_term(
    term_id: int, payload: AcademicTermUpdate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> AcademicTermOut:
    svc.lock_tenant(db, admin.tenant_id)
    term = scoped(db, AcademicTerm, term_id, admin.tenant_id, "Academic term")
    year = db.get(AcademicYear, term.academic_year_id)
    start = payload.start_date if "start_date" in payload.model_fields_set else term.start_date
    end = payload.end_date if "end_date" in payload.model_fields_set else term.end_date
    if (start, end) != (term.start_date, term.end_date):
        _check_term_dates(db, year, start, end, exclude_id=term.id)
    changed = _changes(term, payload, ["name", "term_number", "start_date", "end_date", "status"])
    if changed:
        record_audit(db, admin, "academic_term.update", f"Updated term {term.name}: {', '.join(changed)}",
                     target_type="academic_term", target_id=term.id)
    svc.commit_or_conflict(db, "This academic year already has a term with this name or number")
    db.refresh(term)
    return _term_out(term)


@router.delete("/academic-terms/{term_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_academic_term(term_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    term = scoped(db, AcademicTerm, term_id, admin.tenant_id, "Academic term")
    svc.refuse_if_dependents(db, "academic_terms", term.id, "term")
    record_audit(db, admin, "academic_term.delete", f"Deleted unused term {term.name}",
                 target_type="academic_term", target_id=term.id)
    db.delete(term)
    svc.commit_or_conflict(db, "This term is in use and cannot be deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =============================================================================
# CA-04.6 batches
# =============================================================================
def _batch_out(db: Session, b: Batch) -> BatchOut:
    dept = db.get(Department, b.department_id)
    counts = {
        s: n
        for s, n in db.execute(
            select(StudentEnrollment.status, func.count(func.distinct(StudentEnrollment.student_id)))
            .where(StudentEnrollment.batch_id == b.id)
            .group_by(StudentEnrollment.status)
        ).all()
    }
    return BatchOut(
        id=b.id, department_id=b.department_id, department_code=dept.code if dept else "",
        name=b.name, program=b.program, admission_year=b.admission_year, program_years=b.program_years,
        expected_graduation_year=b.admission_year + b.program_years, status=b.status,
        active_students=counts.get("active", 0), graduated_students=counts.get("graduated", 0),
    )


@router.get("/batches", response_model=list[BatchOut])
def list_batches(
    department_id: int | None = None,
    batch_status: str | None = Query(default=None, alias="status", pattern="^(active|graduated|archived)$"),
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
) -> list[BatchOut]:
    stmt = select(Batch).where(Batch.tenant_id == user.tenant_id)
    if department_id is not None:
        stmt = stmt.where(Batch.department_id == department_id)
    if batch_status is not None:
        stmt = stmt.where(Batch.status == batch_status)
    rows = db.scalars(stmt.order_by(Batch.admission_year.desc(), Batch.name)).all()
    return [_batch_out(db, b) for b in rows]


@router.post("/batches", response_model=BatchOut, status_code=status.HTTP_201_CREATED)
def create_batch(payload: BatchCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> BatchOut:
    dept = scoped(db, Department, payload.department_id, admin.tenant_id, "Department")
    if dept.archived_at is not None:
        raise conflict("The department is archived")
    batch = Batch(tenant_id=admin.tenant_id, status="active", **payload.model_dump())
    db.add(batch)
    svc.flush_or_conflict(db, "A batch with this name, or for this programme and admission year, already exists")
    record_audit(db, admin, "batch.create", f"Created batch {batch.name} ({dept.code}, {batch.admission_year})",
                 target_type="batch", target_id=batch.id)
    svc.commit_or_conflict(db, "A batch with this name, or for this programme and admission year, already exists")
    db.refresh(batch)
    return _batch_out(db, batch)


@router.patch("/batches/{batch_id}", response_model=BatchOut)
def update_batch(
    batch_id: int, payload: BatchUpdate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> BatchOut:
    batch = scoped(db, Batch, batch_id, admin.tenant_id, "Batch")
    if "program_years" in payload.model_fields_set:
        highest = db.scalar(
            select(func.max(StudentEnrollment.year_of_study)).where(StudentEnrollment.batch_id == batch.id)
        )
        if highest is not None and payload.program_years < highest:
            raise conflict(f"Students of this batch are already in year {highest}")
    if payload.status in ("graduated", "archived"):
        active = db.scalar(
            select(func.count()).select_from(StudentEnrollment).where(
                StudentEnrollment.batch_id == batch.id, StudentEnrollment.status == "active"
            )
        ) or 0
        if active:
            raise conflict(f"{active} student(s) of this batch are still active")
    changed = _changes(batch, payload, ["name", "program", "program_years", "status"])
    if changed:
        record_audit(db, admin, "batch.update", f"Updated batch {batch.name}: {', '.join(changed)}",
                     target_type="batch", target_id=batch.id)
    svc.commit_or_conflict(db, "A batch with this name, or for this programme and admission year, already exists")
    db.refresh(batch)
    return _batch_out(db, batch)


@router.delete("/batches/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_batch(batch_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    batch = scoped(db, Batch, batch_id, admin.tenant_id, "Batch")
    svc.refuse_if_dependents(db, "batches", batch.id, "batch")
    record_audit(db, admin, "batch.delete", f"Deleted unused batch {batch.name}", target_type="batch", target_id=batch.id)
    db.delete(batch)
    svc.commit_or_conflict(db, "This batch is in use and cannot be deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =============================================================================
# CA-04.7 departments (create stays POST /admin/departments)
# =============================================================================
def _department_rows(db: Session, tid: int, depts: list[Department]) -> list[DepartmentAdminOut]:
    def grouped(stmt):
        return {k: v for k, v in db.execute(stmt).all()}

    secs = grouped(select(Section.department_id, func.count()).where(Section.tenant_id == tid).group_by(Section.department_id))
    subs = grouped(select(Subject.department_id, func.count()).where(Subject.tenant_id == tid).group_by(Subject.department_id))
    bats = grouped(select(Batch.department_id, func.count()).where(Batch.tenant_id == tid).group_by(Batch.department_id))
    stus = grouped(
        select(Section.department_id, func.count(User.id))
        .join(User, User.section_id == Section.id)
        .where(Section.tenant_id == tid, User.role == UserRole.student)
        .group_by(Section.department_id)
    )
    return [
        DepartmentAdminOut(
            id=d.id, name=d.name, code=d.code, archived_at=d.archived_at,
            section_count=secs.get(d.id, 0), subject_count=subs.get(d.id, 0),
            batch_count=bats.get(d.id, 0), student_count=stus.get(d.id, 0),
        )
        for d in depts
    ]


@router.get("/departments", response_model=list[DepartmentAdminOut])
def list_departments_admin(
    include_archived: bool = True, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> list[DepartmentAdminOut]:
    stmt = select(Department).where(Department.tenant_id == admin.tenant_id)
    if not include_archived:
        stmt = stmt.where(Department.archived_at.is_(None))
    return _department_rows(db, admin.tenant_id, db.scalars(stmt.order_by(Department.code)).all())


@router.patch("/departments/{department_id}", response_model=DepartmentAdminOut)
def update_department(
    department_id: int, payload: DepartmentUpdate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> DepartmentAdminOut:
    dept = scoped(db, Department, department_id, admin.tenant_id, "Department")
    changed = _changes(dept, payload, ["name", "code"])
    if changed:
        record_audit(db, admin, "department.update", f"Updated department #{dept.id}: {', '.join(changed)}",
                     target_type="department", target_id=dept.id)
    svc.commit_or_conflict(db, "A department with this name or code already exists")
    db.refresh(dept)
    return _department_rows(db, admin.tenant_id, [dept])[0]


def _active_enrollments_in_department(db: Session, dept_id: int) -> int:
    return db.scalar(
        select(func.count())
        .select_from(StudentEnrollment)
        .join(Batch, Batch.id == StudentEnrollment.batch_id)
        .where(Batch.department_id == dept_id, StudentEnrollment.status == "active")
    ) or 0


@router.post("/departments/{department_id}/archive", response_model=DepartmentAdminOut)
def archive_department(department_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> DepartmentAdminOut:
    """Archive: history stays intact; no new sections, subjects or batches."""
    dept = scoped(db, Department, department_id, admin.tenant_id, "Department")
    if dept.archived_at is None:
        active = _active_enrollments_in_department(db, dept.id)
        if active:
            raise conflict(f"{active} student(s) of this department are still actively enrolled")
        dept.archived_at = datetime.now(timezone.utc)
        record_audit(db, admin, "department.archive", f"Archived department {dept.name} ({dept.code})",
                     target_type="department", target_id=dept.id)
        db.commit()
        db.refresh(dept)
    return _department_rows(db, admin.tenant_id, [dept])[0]


@router.post("/departments/{department_id}/restore", response_model=DepartmentAdminOut)
def restore_department(department_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> DepartmentAdminOut:
    dept = scoped(db, Department, department_id, admin.tenant_id, "Department")
    if dept.archived_at is not None:
        dept.archived_at = None
        record_audit(db, admin, "department.restore", f"Restored department {dept.name} ({dept.code})",
                     target_type="department", target_id=dept.id)
        db.commit()
        db.refresh(dept)
    return _department_rows(db, admin.tenant_id, [dept])[0]


@router.delete("/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(department_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    """Delete only a department nothing refers to (else 409: archive it instead)."""
    dept = scoped(db, Department, department_id, admin.tenant_id, "Department")
    svc.refuse_if_dependents(db, "departments", dept.id, "department")
    record_audit(db, admin, "department.delete", f"Deleted unused department {dept.name} ({dept.code})",
                 target_type="department", target_id=dept.id)
    db.delete(dept)
    svc.commit_or_conflict(db, "This department is in use and cannot be deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =============================================================================
# CA-04.8 sections (create stays POST /admin/departments/{id}/sections)
# =============================================================================
def _section_rows(db: Session, tid: int, sections: list[Section]) -> list[SectionAdminOut]:
    ids = [s.id for s in sections]
    counts = {
        k: v
        for k, v in db.execute(
            select(User.section_id, func.count())
            .where(User.tenant_id == tid, User.role == UserRole.student, User.section_id.in_(ids))
            .group_by(User.section_id)
        ).all()
    } if ids else {}
    return [
        SectionAdminOut(
            id=s.id, name=s.name, year=s.year, department_id=s.department_id, batch_id=s.batch_id,
            academic_year_id=s.academic_year_id, archived_at=s.archived_at, student_count=counts.get(s.id, 0),
        )
        for s in sections
    ]


@router.get("/sections", response_model=list[SectionAdminOut])
def list_sections_admin(
    department_id: int | None = None,
    batch_id: int | None = None,
    include_archived: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
) -> list[SectionAdminOut]:
    stmt = select(Section).where(Section.tenant_id == user.tenant_id)
    if department_id is not None:
        stmt = stmt.where(Section.department_id == department_id)
    if batch_id is not None:
        stmt = stmt.where(Section.batch_id == batch_id)
    if not include_archived:
        stmt = stmt.where(Section.archived_at.is_(None))
    rows = db.scalars(stmt.order_by(Section.department_id, Section.name).limit(1000)).all()
    return _section_rows(db, user.tenant_id, rows)


@router.patch("/sections/{section_id}", response_model=SectionAdminOut)
def update_section(
    section_id: int, payload: SectionUpdate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> SectionAdminOut:
    """Rename a section or link it to a batch/academic year of the same institute.

    The department of a section never changes (its attendance and rosters
    belong to that department).
    """
    section = scoped(db, Section, section_id, admin.tenant_id, "Section")
    fields = payload.model_fields_set
    if "batch_id" in fields and payload.batch_id is not None:
        batch = scoped(db, Batch, payload.batch_id, admin.tenant_id, "Batch")
        if batch.department_id != section.department_id:
            raise unprocessable("The batch belongs to a different department")
    if "academic_year_id" in fields and payload.academic_year_id is not None:
        scoped(db, AcademicYear, payload.academic_year_id, admin.tenant_id, "Academic year")
    changed = _changes(section, payload, ["name", "year", "batch_id", "academic_year_id"])
    if changed:
        record_audit(db, admin, "section.update", f"Updated section #{section.id}: {', '.join(changed)}",
                     target_type="section", target_id=section.id)
    svc.commit_or_conflict(db, "A section with this name already exists in this department")
    db.refresh(section)
    return _section_rows(db, admin.tenant_id, [section])[0]


@router.post("/sections/{section_id}/archive", response_model=SectionAdminOut)
def archive_section(section_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> SectionAdminOut:
    section = scoped(db, Section, section_id, admin.tenant_id, "Section")
    if section.archived_at is None:
        active_students = db.scalar(
            select(func.count()).select_from(User).where(
                User.section_id == section.id, User.role == UserRole.student, User.is_active.is_(True)
            )
        ) or 0
        active_enr = db.scalar(
            select(func.count()).select_from(StudentEnrollment).where(
                StudentEnrollment.section_id == section.id, StudentEnrollment.status == "active"
            )
        ) or 0
        if active_students or active_enr:
            raise conflict("Move or promote the section's active students before archiving it")
        section.archived_at = datetime.now(timezone.utc)
        record_audit(db, admin, "section.archive", f"Archived section {section.name} (#{section.id})",
                     target_type="section", target_id=section.id)
        db.commit()
        db.refresh(section)
    return _section_rows(db, admin.tenant_id, [section])[0]


@router.post("/sections/{section_id}/restore", response_model=SectionAdminOut)
def restore_section(section_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> SectionAdminOut:
    section = scoped(db, Section, section_id, admin.tenant_id, "Section")
    if section.archived_at is not None:
        dept = db.get(Department, section.department_id)
        if dept is not None and dept.archived_at is not None:
            raise conflict("Restore the department first")
        section.archived_at = None
        record_audit(db, admin, "section.restore", f"Restored section {section.name} (#{section.id})",
                     target_type="section", target_id=section.id)
        db.commit()
        db.refresh(section)
    return _section_rows(db, admin.tenant_id, [section])[0]


@router.delete("/sections/{section_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_section(section_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    section = scoped(db, Section, section_id, admin.tenant_id, "Section")
    svc.refuse_if_dependents(db, "sections", section.id, "section")
    record_audit(db, admin, "section.delete", f"Deleted unused section {section.name} (#{section.id})",
                 target_type="section", target_id=section.id)
    db.delete(section)
    svc.commit_or_conflict(db, "This section is in use and cannot be deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =============================================================================
# CA-04.9 subjects
# =============================================================================
def _subject_rows(db: Session, subjects: list[Subject]) -> list[SubjectAdminOut]:
    ids = [s.id for s in subjects]
    counts = {
        k: v for k, v in db.execute(
            select(Result.subject_id, func.count()).where(Result.subject_id.in_(ids)).group_by(Result.subject_id)
        ).all()
    } if ids else {}
    return [
        SubjectAdminOut(
            id=s.id, name=s.name, code=s.code, credits=s.credits, semester=s.semester,
            department_id=s.department_id, archived_at=s.archived_at, result_count=counts.get(s.id, 0),
        )
        for s in subjects
    ]


@router.get("/subjects", response_model=list[SubjectAdminOut])
def list_subjects_admin(
    response: Response,
    department_id: int | None = None,
    semester: int | None = Query(default=None, ge=1, le=12),
    q: str | None = Query(default=None, max_length=100),
    include_archived: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(staff_only),
    page: Pagination = Depends(pagination_params),
) -> list[SubjectAdminOut]:
    stmt = select(Subject).where(Subject.tenant_id == user.tenant_id)
    if department_id is not None:
        stmt = stmt.where(Subject.department_id == department_id)
    if semester is not None:
        stmt = stmt.where(Subject.semester == semester)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Subject.name).like(like), func.lower(Subject.code).like(like)))
    if not include_archived:
        stmt = stmt.where(Subject.archived_at.is_(None))
    rows = list(paginate(db, response, stmt.order_by(Subject.department_id, Subject.semester, Subject.code), page))
    return _subject_rows(db, rows)


@router.post("/subjects", response_model=SubjectAdminOut, status_code=status.HTTP_201_CREATED)
def create_subject_admin(
    payload: SubjectAdminCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> SubjectAdminOut:
    dept = scoped(db, Department, payload.department_id, admin.tenant_id, "Department")
    if dept.archived_at is not None:
        raise conflict("The department is archived")
    subject = Subject(tenant_id=admin.tenant_id, **payload.model_dump())
    db.add(subject)
    svc.flush_or_conflict(db, "A subject with this code already exists in this department")
    record_audit(db, admin, "subject.create", f"Created subject {subject.code} {subject.name} in {dept.code}",
                 target_type="subject", target_id=subject.id)
    svc.commit_or_conflict(db, "A subject with this code already exists in this department")
    db.refresh(subject)
    return _subject_rows(db, [subject])[0]


@router.patch("/subjects/{subject_id}", response_model=SubjectAdminOut)
def update_subject_admin(
    subject_id: int, payload: SubjectUpdate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> SubjectAdminOut:
    """Edit a subject. Credits and semester are locked once results exist (they
    drive historical SGPA/CGPA); the department never changes."""
    subject = scoped(db, Subject, subject_id, admin.tenant_id, "Subject")
    locked = [
        k for k in ("credits", "semester")
        if k in payload.model_fields_set and getattr(payload, k) != getattr(subject, k)
    ]
    if locked:
        has_results = db.scalar(select(func.count()).select_from(Result).where(Result.subject_id == subject.id)) or 0
        if has_results:
            raise conflict(
                "Credits and semester cannot change after results are recorded "
                "(historical grades depend on them). Create a new subject instead."
            )
    changed = _changes(subject, payload, ["name", "code", "credits", "semester"])
    if changed:
        record_audit(db, admin, "subject.update", f"Updated subject #{subject.id}: {', '.join(changed)}",
                     target_type="subject", target_id=subject.id)
    svc.commit_or_conflict(db, "A subject with this code already exists in this department")
    db.refresh(subject)
    return _subject_rows(db, [subject])[0]


@router.post("/subjects/{subject_id}/archive", response_model=SubjectAdminOut)
def archive_subject(subject_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> SubjectAdminOut:
    subject = scoped(db, Subject, subject_id, admin.tenant_id, "Subject")
    if subject.archived_at is None:
        subject.archived_at = datetime.now(timezone.utc)
        record_audit(db, admin, "subject.archive", f"Archived subject {subject.code}",
                     target_type="subject", target_id=subject.id)
        db.commit()
        db.refresh(subject)
    return _subject_rows(db, [subject])[0]


@router.post("/subjects/{subject_id}/restore", response_model=SubjectAdminOut)
def restore_subject(subject_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> SubjectAdminOut:
    subject = scoped(db, Subject, subject_id, admin.tenant_id, "Subject")
    if subject.archived_at is not None:
        dept = db.get(Department, subject.department_id)
        if dept is not None and dept.archived_at is not None:
            raise conflict("Restore the department first")
        subject.archived_at = None
        record_audit(db, admin, "subject.restore", f"Restored subject {subject.code}",
                     target_type="subject", target_id=subject.id)
        db.commit()
        db.refresh(subject)
    return _subject_rows(db, [subject])[0]


@router.delete("/subjects/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(subject_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    subject = scoped(db, Subject, subject_id, admin.tenant_id, "Subject")
    svc.refuse_if_dependents(db, "subjects", subject.id, "subject")
    record_audit(db, admin, "subject.delete", f"Deleted unused subject {subject.code}",
                 target_type="subject", target_id=subject.id)
    db.delete(subject)
    svc.commit_or_conflict(db, "This subject is in use and cannot be deleted")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =============================================================================
# CA-04.10 / 04.11 faculty mappings
# =============================================================================
def _teacher(db: Session, tid: int, teacher_id: int) -> User:
    teacher = get_scoped_user(db, teacher_id, tid, role=UserRole.teacher)
    if teacher is None:
        raise not_found("Teacher")
    if not teacher.is_active:
        raise conflict("This teacher's account is inactive")
    return teacher


def _optional_term(db: Session, tid: int, term_id: int | None) -> AcademicTerm | None:
    if term_id is None:
        return None
    term = scoped(db, AcademicTerm, term_id, tid, "Academic term")
    if term.status == "closed":
        raise conflict("The selected term is closed")
    return term


def _active_section(db: Session, tid: int, section_id: int) -> Section:
    section = scoped(db, Section, section_id, tid, "Section")
    if section.archived_at is not None:
        raise conflict("The selected section is archived")
    return section


def _fsub_out(db: Session, rows: list[FacultySubjectAssignment]) -> list[FacultySubjectAssignmentOut]:
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.teacher_id for r in rows})))} if rows else {}
    subjects = {s.id: s for s in db.scalars(select(Subject).where(Subject.id.in_({r.subject_id for r in rows})))} if rows else {}
    sections = svc._name_map(db, Section, {r.section_id for r in rows if r.section_id})
    terms = svc._name_map(db, AcademicTerm, {r.academic_term_id for r in rows if r.academic_term_id})
    return [
        FacultySubjectAssignmentOut(
            id=r.id, teacher_id=r.teacher_id, teacher_name=users[r.teacher_id].full_name,
            teacher_active=users[r.teacher_id].is_active, subject_id=r.subject_id,
            subject_code=subjects[r.subject_id].code, subject_name=subjects[r.subject_id].name,
            section_id=r.section_id, section_name=sections.get(r.section_id) if r.section_id else None,
            academic_term_id=r.academic_term_id,
            academic_term_name=terms.get(r.academic_term_id) if r.academic_term_id else None,
            created_at=r.created_at,
        )
        for r in rows
    ]


def _fsec_out(db: Session, rows: list[FacultySectionAssignment]) -> list[FacultySectionAssignmentOut]:
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.teacher_id for r in rows})))} if rows else {}
    sections = {s.id: s for s in db.scalars(select(Section).where(Section.id.in_({r.section_id for r in rows})))} if rows else {}
    terms = svc._name_map(db, AcademicTerm, {r.academic_term_id for r in rows if r.academic_term_id})
    return [
        FacultySectionAssignmentOut(
            id=r.id, teacher_id=r.teacher_id, teacher_name=users[r.teacher_id].full_name,
            teacher_active=users[r.teacher_id].is_active, section_id=r.section_id,
            section_name=sections[r.section_id].name, department_id=sections[r.section_id].department_id,
            academic_term_id=r.academic_term_id,
            academic_term_name=terms.get(r.academic_term_id) if r.academic_term_id else None,
            is_class_teacher=r.is_class_teacher, created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/faculty/subject-assignments", response_model=list[FacultySubjectAssignmentOut])
def list_subject_assignments(
    teacher_id: int | None = None,
    subject_id: int | None = None,
    academic_term_id: int | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> list[FacultySubjectAssignmentOut]:
    stmt = select(FacultySubjectAssignment).where(FacultySubjectAssignment.tenant_id == admin.tenant_id)
    if teacher_id is not None:
        stmt = stmt.where(FacultySubjectAssignment.teacher_id == teacher_id)
    if subject_id is not None:
        stmt = stmt.where(FacultySubjectAssignment.subject_id == subject_id)
    if academic_term_id is not None:
        stmt = stmt.where(FacultySubjectAssignment.academic_term_id == academic_term_id)
    return _fsub_out(db, db.scalars(stmt.order_by(FacultySubjectAssignment.id).limit(2000)).all())


@router.post("/faculty/subject-assignments", response_model=FacultySubjectAssignmentOut, status_code=status.HTTP_201_CREATED)
def create_subject_assignment(
    payload: FacultySubjectAssignmentCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> FacultySubjectAssignmentOut:
    tid = admin.tenant_id
    teacher = _teacher(db, tid, payload.teacher_id)
    subject = scoped(db, Subject, payload.subject_id, tid, "Subject")
    if subject.archived_at is not None:
        raise conflict("The selected subject is archived")
    section = _active_section(db, tid, payload.section_id) if payload.section_id is not None else None
    term = _optional_term(db, tid, payload.academic_term_id)
    dup = db.scalar(
        select(FacultySubjectAssignment.id).where(
            FacultySubjectAssignment.teacher_id == teacher.id,
            FacultySubjectAssignment.subject_id == subject.id,
            FacultySubjectAssignment.section_id == section.id if section else FacultySubjectAssignment.section_id.is_(None),
            FacultySubjectAssignment.academic_term_id == term.id if term else FacultySubjectAssignment.academic_term_id.is_(None),
        )
    )
    if dup is not None:
        raise conflict("This teacher is already assigned to this subject for that section and term")
    row = FacultySubjectAssignment(
        tenant_id=tid, teacher_id=teacher.id, subject_id=subject.id,
        section_id=section.id if section else None, academic_term_id=term.id if term else None,
        created_by_id=admin.id,
    )
    db.add(row)
    svc.flush_or_conflict(db, "This teacher is already assigned to this subject for that section and term")
    record_audit(db, admin, "faculty.subject_assign",
                 f"Assigned {teacher.full_name} to subject {subject.code}"
                 + (f", section {section.name}" if section else "") + (f", {term.name}" if term else ""),
                 target_type="user", target_id=teacher.id)
    svc.commit_or_conflict(db, "This teacher is already assigned to this subject for that section and term")
    db.refresh(row)
    return _fsub_out(db, [row])[0]


@router.delete("/faculty/subject-assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject_assignment(assignment_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    row = scoped(db, FacultySubjectAssignment, assignment_id, admin.tenant_id, "Assignment")
    record_audit(db, admin, "faculty.subject_unassign",
                 f"Removed subject assignment #{row.id} (teacher #{row.teacher_id}, subject #{row.subject_id})",
                 target_type="user", target_id=row.teacher_id)
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/faculty/section-assignments", response_model=list[FacultySectionAssignmentOut])
def list_section_assignments(
    teacher_id: int | None = None,
    section_id: int | None = None,
    academic_term_id: int | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> list[FacultySectionAssignmentOut]:
    stmt = select(FacultySectionAssignment).where(FacultySectionAssignment.tenant_id == admin.tenant_id)
    if teacher_id is not None:
        stmt = stmt.where(FacultySectionAssignment.teacher_id == teacher_id)
    if section_id is not None:
        stmt = stmt.where(FacultySectionAssignment.section_id == section_id)
    if academic_term_id is not None:
        stmt = stmt.where(FacultySectionAssignment.academic_term_id == academic_term_id)
    return _fsec_out(db, db.scalars(stmt.order_by(FacultySectionAssignment.id).limit(2000)).all())


@router.post("/faculty/section-assignments", response_model=FacultySectionAssignmentOut, status_code=status.HTTP_201_CREATED)
def create_section_assignment(
    payload: FacultySectionAssignmentCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> FacultySectionAssignmentOut:
    tid = admin.tenant_id
    teacher = _teacher(db, tid, payload.teacher_id)
    section = _active_section(db, tid, payload.section_id)
    term = _optional_term(db, tid, payload.academic_term_id)
    term_match = (
        FacultySectionAssignment.academic_term_id == term.id if term else FacultySectionAssignment.academic_term_id.is_(None)
    )
    if db.scalar(select(FacultySectionAssignment.id).where(
        FacultySectionAssignment.teacher_id == teacher.id, FacultySectionAssignment.section_id == section.id, term_match
    )) is not None:
        raise conflict("This teacher is already assigned to this section for that term")
    if payload.is_class_teacher and db.scalar(select(FacultySectionAssignment.id).where(
        FacultySectionAssignment.section_id == section.id,
        FacultySectionAssignment.is_class_teacher.is_(True),
        term_match,
    )) is not None:
        raise conflict("This section already has a class teacher for that term")
    row = FacultySectionAssignment(
        tenant_id=tid, teacher_id=teacher.id, section_id=section.id,
        academic_term_id=term.id if term else None, is_class_teacher=payload.is_class_teacher,
        created_by_id=admin.id,
    )
    db.add(row)
    svc.flush_or_conflict(db, "This assignment already exists (or the section already has a class teacher)")
    record_audit(db, admin, "faculty.section_assign",
                 f"Assigned {teacher.full_name} to section {section.name} (#{section.id})"
                 + (" as class teacher" if row.is_class_teacher else "") + (f", {term.name}" if term else ""),
                 target_type="user", target_id=teacher.id)
    svc.commit_or_conflict(db, "This assignment already exists (or the section already has a class teacher)")
    db.refresh(row)
    return _fsec_out(db, [row])[0]


@router.delete("/faculty/section-assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_section_assignment(assignment_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> Response:
    row = scoped(db, FacultySectionAssignment, assignment_id, admin.tenant_id, "Assignment")
    record_audit(db, admin, "faculty.section_unassign",
                 f"Removed section assignment #{row.id} (teacher #{row.teacher_id}, section #{row.section_id})",
                 target_type="user", target_id=row.teacher_id)
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/faculty/me", response_model=MyTeachingAssignmentsOut)
def my_teaching_assignments(db: Session = Depends(get_db), user: User = Depends(staff_only)) -> MyTeachingAssignmentsOut:
    """A teacher's own subject and section assignments (read-only)."""
    subs = db.scalars(select(FacultySubjectAssignment).where(
        FacultySubjectAssignment.tenant_id == user.tenant_id, FacultySubjectAssignment.teacher_id == user.id
    ).order_by(FacultySubjectAssignment.id)).all()
    secs = db.scalars(select(FacultySectionAssignment).where(
        FacultySectionAssignment.tenant_id == user.tenant_id, FacultySectionAssignment.teacher_id == user.id
    ).order_by(FacultySectionAssignment.id)).all()
    return MyTeachingAssignmentsOut(subjects=_fsub_out(db, subs), sections=_fsec_out(db, secs))


# =============================================================================
# CA-04.12 / 04.13 students, enrolment, promotion, graduation
# =============================================================================
@router.get("/students", response_model=list[StudentAdminRowOut])
def list_students_admin(
    response: Response,
    q: str | None = Query(default=None, max_length=100),
    department_id: int | None = None,
    section_id: int | None = None,
    batch_id: int | None = None,
    enrollment_status: str | None = Query(default=None, pattern="^(active|promoted|graduated|none)$"),
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
    page: Pagination = Depends(pagination_params),
) -> list[StudentAdminRowOut]:
    tid = admin.tenant_id
    stmt = select(User).where(User.tenant_id == tid, User.role == UserRole.student)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.full_name).like(like), func.lower(User.email).like(like)))
    if section_id is not None:
        stmt = stmt.where(User.section_id == section_id)
    if department_id is not None:
        stmt = stmt.where(User.section_id.in_(select(Section.id).where(Section.tenant_id == tid, Section.department_id == department_id)))
    if batch_id is not None:
        stmt = stmt.where(User.id.in_(select(StudentEnrollment.student_id).where(StudentEnrollment.batch_id == batch_id)))
    if enrollment_status == "none":
        stmt = stmt.where(User.id.not_in(select(StudentEnrollment.student_id).where(StudentEnrollment.tenant_id == tid)))
    elif enrollment_status == "active":
        stmt = stmt.where(User.id.in_(select(StudentEnrollment.student_id).where(StudentEnrollment.status == "active")))
    elif enrollment_status == "graduated":
        stmt = stmt.where(User.id.in_(select(StudentEnrollment.student_id).where(StudentEnrollment.status == "graduated")))
    elif enrollment_status == "promoted":
        stmt = stmt.where(
            User.id.in_(select(StudentEnrollment.student_id).where(StudentEnrollment.status == "promoted")),
            User.id.not_in(select(StudentEnrollment.student_id).where(StudentEnrollment.status.in_(["active", "graduated"]))),
        )
    users = list(paginate(db, response, stmt.order_by(User.full_name, User.id), page))
    cur = svc.current_enrollments(db, tid, [u.id for u in users])
    enr_out = {e.student_id: e for e in svc.enrollment_dtos(db, list(cur.values()))}
    secs = {s.id: s for s in db.scalars(select(Section).where(Section.id.in_({u.section_id for u in users if u.section_id})))}
    depts = svc._name_map(db, Department, {s.department_id for s in secs.values()}, attr="code")
    return [
        StudentAdminRowOut(
            id=u.id, full_name=u.full_name, email=u.email, is_active=u.is_active,
            approval_pending=u.approval_pending, section_id=u.section_id,
            section_name=secs[u.section_id].name if u.section_id in secs else None,
            department_id=secs[u.section_id].department_id if u.section_id in secs else None,
            department_code=depts.get(secs[u.section_id].department_id) if u.section_id in secs else None,
            enrollment=enr_out.get(u.id),
        )
        for u in users
    ]


@router.get("/students/{student_id}/enrollments", response_model=list[EnrollmentOut])
def student_enrollment_history(
    student_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> list[EnrollmentOut]:
    student = get_scoped_user(db, student_id, admin.tenant_id, role=UserRole.student)
    if student is None:
        raise not_found("Student")
    rows = db.scalars(
        select(StudentEnrollment).where(StudentEnrollment.student_id == student.id).order_by(StudentEnrollment.id)
    ).all()
    return svc.enrollment_dtos(db, rows)


@router.post("/enrollments", response_model=ProgressionResultOut)
def create_enrollments(
    payload: EnrollmentCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> ProgressionResultOut:
    """Enrol students into a batch for an academic year/term (all-or-nothing)."""
    return svc.enroll(db, admin, payload)


@router.post("/promotions", response_model=ProgressionResultOut)
def promote_students(
    payload: PromotionCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> ProgressionResultOut:
    """Promote students to the next academic period (``dry_run`` previews)."""
    return svc.promote(db, admin, payload)


@router.post("/graduations", response_model=ProgressionResultOut)
def graduate_students(
    payload: GraduationCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
) -> ProgressionResultOut:
    """Mark final-year students graduated (``dry_run`` previews)."""
    return svc.graduate(db, admin, payload)


@router.get("/progression-runs", response_model=list[ProgressionRunOut])
def list_progression_runs(
    response: Response,
    batch_id: int | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
    page: Pagination = Depends(pagination_params),
) -> list[ProgressionRunOut]:
    stmt = select(StudentProgressionRun).where(StudentProgressionRun.tenant_id == admin.tenant_id)
    if batch_id is not None:
        stmt = stmt.where(StudentProgressionRun.batch_id == batch_id)
    runs = list(paginate(db, response, stmt.order_by(StudentProgressionRun.id.desc()), page))
    batches = svc._name_map(db, Batch, {r.batch_id for r in runs})
    years = svc._name_map(db, AcademicYear, {r.from_academic_year_id for r in runs} | {r.to_academic_year_id for r in runs if r.to_academic_year_id})
    emails = svc._name_map(db, User, {r.performed_by_id for r in runs if r.performed_by_id}, attr="email")
    return [
        ProgressionRunOut(
            id=r.id, kind=r.kind, batch_id=r.batch_id, batch_name=batches.get(r.batch_id, ""),
            from_academic_year_id=r.from_academic_year_id, from_academic_year_name=years.get(r.from_academic_year_id, ""),
            to_academic_year_id=r.to_academic_year_id,
            to_academic_year_name=years.get(r.to_academic_year_id) if r.to_academic_year_id else None,
            student_count=r.student_count, effective_date=r.effective_date, note=r.note,
            performed_by_email=emails.get(r.performed_by_id) if r.performed_by_id else None,
            created_at=r.created_at,
        )
        for r in runs
    ]


# =============================================================================
# CA-04.14 reports / CA-04.15 exports
# =============================================================================
@router.get("/reports/overview", response_model=InstituteReportOut)
def institute_report(db: Session = Depends(get_db), admin: User = Depends(admin_only)) -> dict:
    return svc.build_report(db, admin.tenant_id)


@router.get("/exports/{kind}")
def export_institute_data(
    kind: str,
    export_format: str = Query(default="csv", alias="format", pattern="^(csv|xlsx)$"),
    department_id: int | None = None,
    section_id: int | None = None,
    batch_id: int | None = None,
    academic_year_id: int | None = None,
    include_email: bool = False,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
    _quota: User = Depends(heavy_request),  # CA-10 quota (no-op while CA-10 is off)
) -> Response:
    """Institute-scoped CSV/XLSX export. Emails are left out unless requested;
    passwords, tokens and other secrets are never exported. Every export is
    audited with its filters."""
    if kind not in svc.EXPORT_KINDS:
        raise not_found("Export")
    f = svc.ExportFilters(
        department_id=department_id, section_id=section_id, batch_id=batch_id,
        academic_year_id=academic_year_id, include_email=include_email,
    )
    svc.validate_export_filters(db, admin.tenant_id, f)
    header, rows = svc.export_rows(db, admin.tenant_id, kind, f)
    record_audit(
        db,
        admin,
        "institute.export",
        f"Institute export '{kind}' ({export_format}): {len(rows)} rows; filters: {', '.join(f.names()) or 'none'}",
        target_type="tenant",
        target_id=admin.tenant_id,
    )
    db.commit()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    filename = re.sub(r"[^a-z0-9_.-]", "", f"institute_{kind}_{stamp}.{export_format}")
    if export_format == "xlsx":
        body = svc.to_xlsx(header, rows, sheet_name=kind.capitalize())
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body = svc.export_csv(header, rows)
        media = "text/csv; charset=utf-8"
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
