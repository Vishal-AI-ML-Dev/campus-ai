"""Admin routes: manage users and the institute's structure.

Sections:
  * Users        - list / create / change role / enable-disable accounts
  * Departments  - top-level academic units
  * Sections     - classes within a department

NOTE: Subjects are managed by TEACHERS (curriculum), not admins - see the
academics routes. All write operations here are admin-only via
`require_roles(UserRole.admin)`; reads require a valid login. Mounted under the
`/admin` prefix by `main.py`.
"""

import csv
import io
import secrets
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.routers.audit import record_audit
from app.services import oversight
from app.services import institute_admin as institute_admin_svc
from app.core.db import get_db
from app.models import Department, Section, User, UserRole
from pagination import Pagination, paginate, pagination_params
from uploads import read_csv_upload
from app.schemas import (
    AdminPasswordResetOut,
    AdminUserCreate,
    BulkImportResult,
    BulkImportRowResult,
    DepartmentCreate,
    DepartmentOut,
    SectionCreate,
    SectionOut,
    UserOut,
    UserRoleUpdate,
    UserSectionUpdate,
    UserStatusUpdate,
)
from app.core.security import (
    enforce_new_password_policy,
    generate_temporary_password,
    get_current_user,
    get_scoped_section,
    get_scoped_user,
    hash_password,
    lock_user_row,
    password_management_enabled,
    password_policy_error,
    require_roles,
    revoke_all_refresh_tokens,
)

router = APIRouter(prefix="/admin", tags=["admin"])

# Reusable dependency: only admins may pass.
admin_only = require_roles(UserRole.admin)

# Roles an institute admin may assign directly (create / role change / bulk
# import). Recruiters are excluded: they must onboard through the recruiter
# flow, which also links the account to a company (Phase 5F).
ADMIN_ASSIGNABLE_ROLES = frozenset(
    {UserRole.admin, UserRole.tpo, UserRole.teacher, UserRole.student}
)


def _require_assignable(role: UserRole) -> None:
    if role not in ADMIN_ASSIGNABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"The role '{role.value}' cannot be assigned here",
        )


# --- Users -----------------------------------------------------------------
@router.get("/users", response_model=list[UserOut])
def list_users(
    response: Response,
    role: UserRole | None = None,
    is_active: bool | None = None,
    approval_pending: bool | None = None,
    q: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
    page: Pagination = Depends(pagination_params),
) -> list[User]:
    """List users in the caller's institute, optionally filtered.

    ``approval_pending=true`` lists only sign-up requests awaiting approval;
    ``is_active=false`` lists every inactive account (pending or disabled).
    ``q`` (CA-04, optional) matches name or email, case-insensitively.
    """
    stmt = select(User).where(User.tenant_id == admin.tenant_id).order_by(User.id)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(func.lower(User.full_name).like(like), func.lower(User.email).like(like))
        )
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    if approval_pending is not None:
        stmt = stmt.where(User.approval_pending == approval_pending)
    return list(paginate(db, response, stmt, page))


@router.post(
    "/users",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
)
def create_user(
    payload: AdminUserCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> User:
    """Create an account with an explicit role. Email must be unique.

    CA-03 (flag on): the admin-chosen password must meet the new-password
    policy and the account must change it at first login.
    """
    _require_assignable(payload.role)
    enforce_new_password_policy(payload.password)
    exists = db.scalar(select(User).where(User.email == payload.email))
    if exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )
    user = User(
        tenant_id=admin.tenant_id,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        must_change_password=password_management_enabled(admin),
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        admin,
        action="user.create",
        summary=f"Created {payload.role.value} account {payload.email}",
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> User:
    """Change a user's role. An admin cannot change their own role (lockout guard)."""
    _require_assignable(payload.role)
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot change your own role",
        )
    user = get_scoped_user(db, user_id, admin.tenant_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if user.approval_pending:
        # A pending self-registration is a student request: approve or
        # decline it first; it must not be promoted while unapproved.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This sign-up request is pending; approve or decline it first",
        )
    if (
        institute_admin_svc.enabled()
        and user.role == UserRole.admin
        and payload.role != UserRole.admin
    ):
        # CA-04.3: never leave the institute without an active administrator
        # (tenant lock: two admins demoting each other cannot both succeed).
        institute_admin_svc.lock_tenant(db, admin.tenant_id)
        db.refresh(user)
        institute_admin_svc.guard_last_active_admin(db, admin.tenant_id, user)
    user.role = payload.role
    record_audit(
        db,
        admin,
        action="user.role_change",
        summary=f"Changed role of {user.email} to {payload.role.value}",
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> User:
    """Enable/disable an account. An admin cannot disable themselves.

    A PENDING self-registration cannot be enabled here (409): approval goes
    only through POST /admin/users/{id}/approve. Disabling a pending request
    DECLINES it: it stops being pending and stays inactive as an ordinary
    disabled account.
    """
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot change your own status",
        )
    user = get_scoped_user(db, user_id, admin.tenant_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if user.approval_pending:
        if payload.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This sign-up request is pending; use Approve to activate it",
            )
        user.approval_pending = False
        record_audit(
            db,
            admin,
            action="user.registration_declined",
            summary=f"Declined sign-up request from {user.email}",
            target_type="user",
            target_id=user.id,
        )
        db.commit()
        db.refresh(user)
        return user
    sessions_note = ""
    if institute_admin_svc.enabled() and not payload.is_active and user.is_active:
        # CA-04.3 (flag on): keep at least one active administrator, and end
        # every session of the disabled account at once (access tokens via
        # token_version, refresh tokens revoked) instead of relying only on
        # the per-request is_active check.
        institute_admin_svc.lock_tenant(db, admin.tenant_id)
        # Same users-row lock as refresh rotation / password change (CA-03.5),
        # so no refresh can slip a new session in between.
        user = lock_user_row(db, user.id)
        institute_admin_svc.guard_last_active_admin(db, admin.tenant_id, user)
        user.token_version = (user.token_version or 0) + 1
        revoked = revoke_all_refresh_tokens(db, user.id)
        sessions_note = f"; {revoked} session(s) revoked"
    user.is_active = payload.is_active
    record_audit(
        db,
        admin,
        action="user.status_change",
        summary=(
            f"{'Enabled' if payload.is_active else 'Disabled'} account {user.email}"
            + sessions_note
        ),
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/approve", response_model=UserOut)
def approve_registration(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> User:
    """Approve a pending student self-registration (same institute only).

    Only accounts with ``approval_pending`` qualify; an active account or one
    an admin disabled gets 409, so this can never re-enable a disabled user.
    Another institute's account is a 404, exactly like an unknown id.
    """
    user = get_scoped_user(db, user_id, admin.tenant_id)
    if user is not None and oversight.enabled_for(admin):
        # CA-10: lock + re-read, so a double approval notifies once (the second
        # request sees approval_pending False and gets 409).
        user = oversight.load_for_decision(db, User, user.id, admin)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if not user.approval_pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account has no pending sign-up request",
        )
    user.approval_pending = False
    user.is_active = True
    record_audit(
        db,
        admin,
        action="user.registration_approved",
        summary=f"Approved sign-up request from {user.email}",
        target_type="user",
        target_id=user.id,
    )
    oversight.notify_registration_approved(db, admin, user)  # CA-10 (flag-gated)
    db.commit()
    db.refresh(user)
    return user


@router.post(
    "/users/{user_id}/reset-password", response_model=AdminPasswordResetOut
)
def reset_user_password(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> AdminPasswordResetOut:
    """CA-03.2: issue a temporary password for an account in the admin's institute.

    404 while PASSWORD_MANAGEMENT_ENABLED is off. Another institute's account
    is a 404 (same as an unknown id); the admin's own account is a 400 (use
    /auth/change-password); a pending sign-up request is a 409.

    A cryptographically random temporary password meeting the policy replaces
    the old one (only its bcrypt hash is stored), ``must_change_password`` is
    set, ``token_version`` is bumped (every access token dies) and every
    refresh-token session is revoked. The temporary password is in this
    response ONCE; it is never stored in plain text and never audited.
    """
    if not password_management_enabled(admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot reset your own password here; use Change password",
        )
    user = get_scoped_user(db, user_id, admin.tenant_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if user.approval_pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This sign-up request is pending; approve or decline it first",
        )

    temporary = generate_temporary_password()
    new_hash = hash_password(temporary)  # bcrypt work before taking the lock

    # CA-03.5: lock the target's users row so a concurrent refresh rotation or
    # password change for this user runs strictly before or after the reset;
    # re-check scope and state on the freshly locked row.
    user = lock_user_row(db, user.id)
    if user is None or user.tenant_id != admin.tenant_id:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if user.approval_pending:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This sign-up request is pending; approve or decline it first",
        )
    user.hashed_password = new_hash
    user.must_change_password = True
    user.password_changed_at = datetime.now(timezone.utc)
    user.token_version = (user.token_version or 0) + 1
    revoked = revoke_all_refresh_tokens(db, user.id)
    record_audit(
        db,
        admin,
        action="user.password_reset",
        summary=(
            f"Reset the password of {user.email} (temporary password issued; "
            f"{revoked} session(s) revoked)"
        ),
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    db.refresh(user)
    return AdminPasswordResetOut(
        user=UserOut.model_validate(user),
        temporary_password=temporary,
        must_change_password=True,
        sessions_revoked=revoked,
    )


@router.patch("/users/{user_id}/section", response_model=UserOut)
def update_user_section(
    user_id: int,
    payload: UserSectionUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> User:
    """Assign a user to a section (or clear it with section_id=null).

    Builds the class roster so teachers can mark attendance and enter marks
    for the students in a section.
    """
    user = get_scoped_user(db, user_id, admin.tenant_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    if payload.section_id is not None:
        section = get_scoped_section(db, payload.section_id, admin.tenant_id)
        if section is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Section not found"
            )
    user.section_id = payload.section_id
    record_audit(
        db,
        admin,
        action="user.section_assign",
        summary=(
            f"Cleared section of {user.email}"
            if payload.section_id is None
            else f"Assigned {user.email} to section #{payload.section_id}"
        ),
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    db.refresh(user)
    return user


# --- Departments -----------------------------------------------------------
@router.post(
    "/departments",
    response_model=DepartmentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_department(
    payload: DepartmentCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> Department:
    """Create a department. Name and code must be unique within the institute."""
    dept = Department(
        tenant_id=admin.tenant_id, name=payload.name, code=payload.code
    )
    db.add(dept)
    try:
        db.flush()
        record_audit(
            db,
            admin,
            action="department.create",
            summary=f"Created department {payload.name} ({payload.code})",
            target_type="department",
            target_id=dept.id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A department with this name or code already exists",
        )
    db.refresh(dept)
    return dept


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    page: Pagination = Depends(pagination_params),
) -> list[Department]:
    """List departments in the caller's institute (any logged-in user)."""
    stmt = (
        select(Department)
        .where(Department.tenant_id == user.tenant_id)
        .order_by(Department.code)
    )
    return list(paginate(db, response, stmt, page))


# --- Sections --------------------------------------------------------------
@router.post(
    "/departments/{department_id}/sections",
    response_model=SectionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_section(
    department_id: int,
    payload: SectionCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> Section:
    """Create a section inside a department. Name unique within the department."""
    department = db.get(Department, department_id)
    # Tenant guard: a department from another institute is hidden as 404.
    if department is None or department.tenant_id != admin.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Department not found"
        )
    if department.archived_at is not None:
        # CA-04.7: an archived department takes no new sections.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="The department is archived"
        )
    section = Section(
        tenant_id=department.tenant_id,
        name=payload.name,
        year=payload.year,
        department_id=department_id,
    )
    db.add(section)
    try:
        db.flush()
        record_audit(
            db,
            admin,
            action="section.create",
            summary=f"Created section {payload.name} in department #{department_id}",
            target_type="section",
            target_id=section.id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A section with this name already exists in this department",
        )
    db.refresh(section)
    return section


@router.get(
    "/departments/{department_id}/sections", response_model=list[SectionOut]
)
def list_sections(
    department_id: int,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    page: Pagination = Depends(pagination_params),
) -> list[Section]:
    """List sections for a department (any logged-in user, own institute)."""
    department = db.get(Department, department_id)
    # Tenant guard: a department from another institute is hidden as 404.
    if department is None or department.tenant_id != user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Department not found"
        )
    stmt = (
        select(Section)
        .where(Section.department_id == department_id)
        .order_by(Section.name)
    )
    return list(paginate(db, response, stmt, page))


# --- Bulk user import ------------------------------------------------------
_MAX_BULK_ROWS = 1000


@router.get("/users/bulk-template")
def bulk_user_template(_admin: User = Depends(admin_only)) -> Response:
    """Download a sample CSV showing the columns expected by bulk import."""
    # CA-03.4: with the flag on the sample password meets the new policy.
    sample_password = (
        "Change-me-2026" if password_management_enabled(_admin) else "Secret123"
    )
    sample = (
        "full_name,email,role,password,section_id\n"
        "Asha Verma,asha.verma@campus.ai,student,,1\n"
        f"Ravi Kumar,ravi.kumar@campus.ai,student,{sample_password},1\n"
        "Prof Iyer,prof.iyer@campus.ai,teacher,,\n"
    )
    return Response(
        content=sample,
        media_type="text/csv",
        headers={
            "Content-Disposition": (
                "attachment; filename=campus_users_template.csv"
            )
        },
    )


@router.post("/users/bulk-import", response_model=BulkImportResult)
async def bulk_import_users(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> BulkImportResult:
    """Create many accounts at once from an uploaded CSV.

    Header row is required. Columns: full_name, email, role, password,
    section_id. `role` defaults to "student"; a password is auto-generated
    when blank (and returned once so you can share it); `section_id` is
    optional (only meaningful for students). Each row is validated on its
    own - invalid rows are skipped with a reason and never abort the rest -
    and all valid rows are committed together in one transaction.
    """
    raw = await read_csv_upload(file)
    try:
        text_data = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must be a UTF-8 encoded CSV",
        )

    reader = csv.DictReader(io.StringIO(text_data))
    if reader.fieldnames is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV is empty or missing a header row",
        )

    # Map normalised (lowercase) header names back to the originals.
    field_map = {
        (name or "").strip().lower(): name for name in reader.fieldnames
    }
    if "email" not in field_map:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV must include an 'email' column",
        )

    def cell(row: dict, key: str) -> str:
        src = field_map.get(key)
        return (row.get(src) or "").strip() if src else ""

    # Preload existing emails + valid section ids once (transaction-safe).
    existing_emails = {e.lower() for e in db.scalars(select(User.email))}
    valid_section_ids = set(
        db.scalars(select(Section.id).where(Section.tenant_id == admin.tenant_id))
    )
    valid_roles = {r.value for r in ADMIN_ASSIGNABLE_ROLES}

    results: list[BulkImportRowResult] = []
    seen_in_file: set[str] = set()
    pending: list[tuple[int, User, str | None]] = []
    total = 0

    for i, row in enumerate(reader, start=2):  # row 1 is the header
        total += 1
        if total > _MAX_BULK_ROWS:
            results.append(
                BulkImportRowResult(
                    row=i,
                    status="skipped",
                    detail=f"Exceeded the limit of {_MAX_BULK_ROWS} rows",
                )
            )
            continue

        email = cell(row, "email").lower()
        full_name = cell(row, "full_name") or cell(row, "name")
        role_raw = (cell(row, "role") or "student").lower()
        password = cell(row, "password")
        section_raw = cell(row, "section_id")

        domain = email.split("@")[-1] if "@" in email else ""
        if not email or "@" not in email or "." not in domain:
            results.append(
                BulkImportRowResult(
                    row=i,
                    email=email or None,
                    status="skipped",
                    detail="Invalid or missing email",
                )
            )
            continue
        if not full_name:
            results.append(
                BulkImportRowResult(
                    row=i,
                    email=email,
                    status="skipped",
                    detail="Missing full_name",
                )
            )
            continue
        if role_raw not in valid_roles:
            results.append(
                BulkImportRowResult(
                    row=i,
                    email=email,
                    status="skipped",
                    detail=f"Invalid role '{role_raw}'",
                )
            )
            continue
        if email in seen_in_file:
            results.append(
                BulkImportRowResult(
                    row=i,
                    email=email,
                    status="skipped",
                    detail="Duplicate email within the file",
                )
            )
            continue
        if email in existing_emails:
            results.append(
                BulkImportRowResult(
                    row=i,
                    email=email,
                    status="skipped",
                    detail="Email already registered",
                )
            )
            continue

        section_id: int | None = None
        if section_raw:
            if (
                not section_raw.isdigit()
                or int(section_raw) not in valid_section_ids
            ):
                results.append(
                    BulkImportRowResult(
                        row=i,
                        email=email,
                        status="skipped",
                        detail=f"Unknown section_id '{section_raw}'",
                    )
                )
                continue
            section_id = int(section_raw)

        generated: str | None = None
        policy_on = password_management_enabled(admin)
        if not password:
            # CA-03.4: with the flag on the generated password meets the policy.
            password = (
                generate_temporary_password() if policy_on else secrets.token_urlsafe(9)
            )
            generated = password
        elif policy_on and (problem := password_policy_error(password)):
            results.append(
                BulkImportRowResult(
                    row=i,
                    email=email,
                    status="skipped",
                    detail=problem,
                )
            )
            continue
        elif len(password) < 6:
            results.append(
                BulkImportRowResult(
                    row=i,
                    email=email,
                    status="skipped",
                    detail="Password must be at least 6 characters",
                )
            )
            continue

        seen_in_file.add(email)
        pending.append(
            (
                i,
                User(
                    tenant_id=admin.tenant_id,
                    email=email,
                    full_name=full_name,
                    hashed_password=hash_password(password),
                    role=UserRole(role_raw),
                    section_id=section_id,
                    # CA-03.3: imported accounts change their password at first login.
                    must_change_password=policy_on,
                ),
                generated,
            )
        )

    # Persist every valid row together, then record one audit entry.
    created_rows: list[tuple[int, int, str, UserRole, str | None]] = []
    if pending:
        for _, user, _ in pending:
            db.add(user)
        db.flush()
        for i, user, generated in pending:
            created_rows.append(
                (i, user.id, user.email, user.role, generated)
            )
        record_audit(
            db,
            admin,
            action="user.bulk_import",
            summary=f"Bulk-imported {len(pending)} user(s) from CSV",
            target_type="user",
        )
        db.commit()

    for i, uid, email, role, generated in created_rows:
        results.append(
            BulkImportRowResult(
                row=i,
                email=email,
                status="created",
                detail="Created",
                user_id=uid,
                role=role,
                temp_password=generated,
            )
        )

    results.sort(key=lambda r: r.row)
    created = sum(1 for r in results if r.status == "created")
    return BulkImportResult(
        total_rows=total,
        created=created,
        skipped=total - created,
        results=results,
    )
