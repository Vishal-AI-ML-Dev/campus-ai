"""CA-10 oversight (analytics / reports / audit) API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DepartmentRef(BaseModel):
    id: int
    name: str
    code: str


class SectionRefOut(BaseModel):
    id: int
    name: str
    year: int | None
    department_id: int


class OversightAccessOut(BaseModel):
    role: str  # admin | principal | hod | none
    institute_wide: bool
    departments: list[DepartmentRef]
    can_manage_grants: bool
    can_view_audit: bool


class PrincipalGrantIn(BaseModel):
    user_id: int = Field(gt=0)


class DepartmentGrantIn(BaseModel):
    user_id: int = Field(gt=0)
    department_id: int = Field(gt=0)


class PrincipalGrantOut(BaseModel):
    id: int
    user_id: int
    user_name: str
    user_email: str
    created_at: datetime


class DepartmentGrantOut(PrincipalGrantOut):
    department_id: int
    department_name: str


class GrantsOut(BaseModel):
    principals: list[PrincipalGrantOut]
    departments: list[DepartmentGrantOut]


class SummaryOut(BaseModel):
    students: int
    avg_attendance_pct: float | None
    students_with_attendance: int
    below_threshold: int
    avg_cgpa: float | None
    students_with_results: int
    avg_submission_rate: float | None
    risk_high: int
    risk_medium: int
    risk_low: int
    at_risk: int


class PlacementBlockOut(BaseModel):
    placed_students: int
    placement_rate: float | None


class DepartmentRowOut(SummaryOut, PlacementBlockOut):
    department_id: int
    name: str
    code: str
    archived: bool
    sections: int


class SectionRowOut(SummaryOut):
    section_id: int
    name: str
    year: int | None


class QueuesOut(BaseModel):
    leave_pending: int
    verifications_pending: int
    doubts_open: int
    signups_pending: int | None


class ScopeOut(BaseModel):
    role: str
    institute_wide: bool


class TotalsOut(BaseModel):
    students: int
    teachers: int
    departments: int
    sections: int


class PrincipalDashboardOut(BaseModel):
    generated_at: datetime
    scope: ScopeOut
    totals: TotalsOut
    academics: SummaryOut
    placement: PlacementBlockOut
    departments: list[DepartmentRowOut]
    no_section: SummaryOut
    queues: QueuesOut
    definitions: dict[str, str]


class AtRiskBriefOut(BaseModel):
    student_id: int
    student_name: str
    section_name: str | None
    risk_score: float
    band: str
    reasons: list[str]


class DepartmentInfoOut(BaseModel):
    id: int
    name: str
    code: str
    archived: bool


class DepartmentDashboardOut(BaseModel):
    generated_at: datetime
    scope: ScopeOut
    department: DepartmentInfoOut
    academics: SummaryOut
    placement: PlacementBlockOut
    sections: list[SectionRowOut]
    top_at_risk: list[AtRiskBriefOut]
    queues: QueuesOut
    definitions: dict[str, str]


class ReportOut(BaseModel):
    kind: str
    group: str
    filters: list[str]
    header: list[str]
    rows: list[list]
    total: int
    definitions: dict[str, str]


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None
    actor_email: str | None
    action: str
    target_type: str | None
    target_id: str | None
    summary: str
    created_at: datetime
