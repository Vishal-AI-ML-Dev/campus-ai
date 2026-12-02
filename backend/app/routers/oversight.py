"""CA-10 oversight routes: HOD / principal dashboards, department analytics,
attendance and performance reports (+ CSV/XLSX export), audit history search
(+ export) and the admin's oversight grants.

Every route is a 404 while CA-10 is off for the caller's institute
(``services.oversight.require_oversight``). Reports, dashboards and exports
also count against the per-user / per-institute heavy-request quota.

Mounted under ``/oversight`` by ``main.py`` (``/v1`` and unversioned).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.quota import heavy_request
from app.core.security import apply_tenant_guc, get_current_user, require_roles
from app.models import User, UserRole
from app.routers.audit import record_audit
from app.schemas.oversight import (
    AuditEntryOut,
    DepartmentDashboardOut,
    DepartmentGrantIn,
    DepartmentGrantOut,
    DepartmentRowOut,
    GrantsOut,
    OversightAccessOut,
    PrincipalDashboardOut,
    PrincipalGrantIn,
    PrincipalGrantOut,
    ReportOut,
    SectionRefOut,
)
from app.services import institute_admin as writers
from app.services import oversight as svc
from pagination import Pagination, paginate, pagination_params

router = APIRouter(
    prefix="/oversight",
    tags=["oversight"],
    dependencies=[Depends(apply_tenant_guc), Depends(svc.require_oversight)],
)

admin_only = require_roles(UserRole.admin)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file(header: list[str], rows: list[list], fmt: str, stem: str) -> Response:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    filename = re.sub(r"[^a-z0-9_.-]", "", f"{stem}_{stamp}.{fmt}")
    if fmt == "xlsx":
        body, media = writers.to_xlsx(header, rows, sheet_name=stem[:31]), XLSX
    else:
        body, media = writers.export_csv(header, rows), "text/csv; charset=utf-8"
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# --- Access + grants -------------------------------------------------------------
@router.get("/access", response_model=OversightAccessOut)
def access(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """What the caller may see (role admin / principal / hod / none)."""
    return svc.access_out(db, user)


@router.get("/grants", response_model=GrantsOut)
def list_grants(admin: User = Depends(admin_only), db: Session = Depends(get_db)) -> dict:
    return svc.grants_out(db, admin.tenant_id)


@router.post("/grants/principal", response_model=PrincipalGrantOut, status_code=status.HTTP_201_CREATED)
def add_principal(data: PrincipalGrantIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)) -> dict:
    row = svc.grant_principal(db, admin, data.user_id)
    return next(g for g in svc.grants_out(db, admin.tenant_id)["principals"] if g["id"] == row.id)


@router.delete("/grants/principal/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_principal(grant_id: int, admin: User = Depends(admin_only), db: Session = Depends(get_db)) -> Response:
    svc.revoke_principal(db, admin, grant_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/grants/departments", response_model=DepartmentGrantOut, status_code=status.HTTP_201_CREATED)
def add_department(data: DepartmentGrantIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)) -> dict:
    row = svc.grant_department(db, admin, data.user_id, data.department_id)
    return next(g for g in svc.grants_out(db, admin.tenant_id)["departments"] if g["id"] == row.id)


@router.delete("/grants/departments/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_department(grant_id: int, admin: User = Depends(admin_only), db: Session = Depends(get_db)) -> Response:
    svc.revoke_department(db, admin, grant_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sections", response_model=list[SectionRefOut])
def sections(
    department_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[dict]:
    """Sections in the caller's scope (report filter options)."""
    return svc.sections_in_scope(db, user, svc.require_scope(db, user), department_id)


# --- Dashboards --------------------------------------------------------------------
@router.get("/principal/dashboard", response_model=PrincipalDashboardOut)
def principal_dashboard(user: User = Depends(heavy_request), db: Session = Depends(get_db)) -> dict:
    """Institute-wide dashboard: admin or principal grant (HOD: 403)."""
    return svc.principal_dashboard(db, user, svc.require_scope(db, user))


@router.get("/departments", response_model=list[DepartmentRowOut])
def departments(user: User = Depends(heavy_request), db: Session = Depends(get_db)) -> list[dict]:
    """Department analytics for every department in the caller's scope."""
    return svc.departments_overview(db, user, svc.require_scope(db, user))


@router.get("/departments/{department_id}/dashboard", response_model=DepartmentDashboardOut)
def department_dashboard(
    department_id: int, user: User = Depends(heavy_request), db: Session = Depends(get_db)
) -> dict:
    """HOD dashboard (also open to the principal and administrators)."""
    return svc.department_dashboard(db, user, svc.require_scope(db, user), department_id)


# --- Reports + export (one builder) -------------------------------------------------
def _filters(
    department_id: int | None = None,
    section_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    group: str = Query(default="student", pattern="^(student|section|department)$"),
    band: str | None = Query(default=None, pattern="^(high|medium|low)$"),
    below_threshold: bool = False,
    q: str | None = Query(default=None, max_length=100),
) -> svc.ReportFilters:
    return svc.ReportFilters(
        department_id=department_id, section_id=section_id, date_from=date_from, date_to=date_to,
        group=group, band=band, below_threshold=below_threshold, q=q,
    )


@router.get("/reports/{kind}", response_model=ReportOut)
def get_report(
    kind: str,
    response: Response,
    f: svc.ReportFilters = Depends(_filters),
    page: Pagination = Depends(pagination_params),
    user: User = Depends(heavy_request),
    db: Session = Depends(get_db),
) -> dict:
    scope = svc.require_scope(db, user)
    header, rows, meta = svc.report(db, user, scope, kind, f)
    response.headers["X-Total-Count"] = str(len(rows))
    return dict(header=header, rows=rows[page.offset : page.offset + page.limit], total=len(rows), **meta)


@router.get("/reports/{kind}/export")
def export_report(
    kind: str,
    f: svc.ReportFilters = Depends(_filters),
    export_format: str = Query(default="csv", alias="format", pattern="^(csv|xlsx)$"),
    user: User = Depends(heavy_request),
    db: Session = Depends(get_db),
) -> Response:
    """Exactly the rows of ``GET /reports/{kind}`` with the same filters and
    scope, unpaginated (refused above the export row limit). Audited."""
    scope = svc.require_scope(db, user)
    header, rows, meta = svc.report(db, user, scope, kind, f)
    svc.check_export_size(rows)
    record_audit(
        db, user, "oversight.export",
        f"Oversight export '{kind}' ({export_format}, scope {scope.role}): {len(rows)} rows; "
        f"filters: {', '.join(meta['filters'])}",
        target_type="tenant", target_id=user.tenant_id,
    )
    db.commit()
    return _file(header, rows, export_format, f"{kind}_{f.group}_report")


# --- Audit history (admin) ---------------------------------------------------------
def _audit_filters(
    action: str | None = Query(default=None, max_length=60),
    action_prefix: str | None = Query(default=None, max_length=60),
    actor_id: int | None = None,
    target_type: str | None = Query(default=None, max_length=40),
    target_id: str | None = Query(default=None, max_length=40),
    q: str | None = Query(default=None, max_length=100),
    since: datetime | None = None,
    until: datetime | None = None,
) -> svc.AuditFilters:
    return svc.AuditFilters(
        action=action, action_prefix=action_prefix, actor_id=actor_id, target_type=target_type,
        target_id=target_id, q=q, since=since, until=until,
    )


@router.get("/audit", response_model=list[AuditEntryOut])
def audit_history(
    response: Response,
    f: svc.AuditFilters = Depends(_audit_filters),
    page: Pagination = Depends(pagination_params),
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> list:
    return list(paginate(db, response, svc.audit_query(admin.tenant_id, f), page))


@router.get("/audit/export")
def audit_export(
    f: svc.AuditFilters = Depends(_audit_filters),
    export_format: str = Query(default="csv", alias="format", pattern="^(csv|xlsx)$"),
    admin: User = Depends(admin_only),
    _quota: User = Depends(heavy_request),
    db: Session = Depends(get_db),
) -> Response:
    rows = svc.audit_rows(db, admin.tenant_id, f)
    record_audit(
        db, admin, "oversight.audit_export",
        f"Audit history export ({export_format}): {len(rows)} rows; filters: {', '.join(f.names()) or 'none'}",
        target_type="tenant", target_id=admin.tenant_id,
    )
    db.commit()
    return _file(svc.AUDIT_HEADER, rows, export_format, "audit_history")
