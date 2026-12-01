"""CA-07 Placement & Recruitment Management - request/response schemas (/recruitment).

Every input is bounded and unknown fields are rejected (``extra="forbid"``), so a
client cannot smuggle tenant ids, verification states, scores or eligibility
values into a route that does not own them. Free text goes through the CA-06
``clean_text`` (control characters refused) and URLs through ``safe_url``.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models import ApplicationStatus, OfferStatus
from app.schemas.placement_management import DriveSettingsIn, DriveSettingsOut, Lifecycle
from app.schemas.student_experience import clean_text, safe_url

_PHONE = re.compile(r"^\+?[0-9][0-9 \-]{5,17}[0-9]$")

Verification = Literal["pending", "verified", "rejected"]
EmploymentType = Literal["full_time", "internship", "internship_ppo", "contract", "part_time"]
RoundType = Literal[
    "aptitude", "technical_test", "group_discussion", "technical_interview", "hr_interview", "final_interview", "other"
]
RoundStatus = Literal["planned", "in_progress", "completed", "cancelled"]
Mode = Literal["online", "offline"]
Attendance = Literal["unknown", "present", "absent"]
Outcome = Literal["pending", "passed", "failed", "on_hold"]
RecordStatus = Literal["confirmed", "cancelled"]


def _phone(value: str | None) -> str | None:
    value = clean_text(value)
    if value is not None and not _PHONE.match(value):
        raise ValueError("enter a phone number with 7-15 digits (optional leading +)")
    return value


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError("Timestamps must include a timezone offset")
    return value


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Companies -------------------------------------------------------------------
class CompanyIn(_In):
    company_name: str = Field(min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=300)
    about: str | None = Field(default=None, max_length=4000)
    industry: str | None = Field(default=None, max_length=100)
    headquarters: str | None = Field(default=None, max_length=150)
    contact_name: str | None = Field(default=None, max_length=150)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=20)

    @field_validator("company_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = clean_text(v)
        if v is None:
            raise ValueError("Company name is required")
        return v

    @field_validator("industry", "headquarters", "contact_name")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return clean_text(v)

    @field_validator("about")
    @classmethod
    def _about(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @field_validator("website")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return safe_url(v)

    @field_validator("contact_phone")
    @classmethod
    def _ph(cls, v: str | None) -> str | None:
        return _phone(v)

    @field_validator("contact_email")
    @classmethod
    def _email(cls, v):
        return v.lower() if v is not None else None


class VerificationIn(_In):
    status: Verification
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @model_validator(mode="after")
    def _reason(self) -> "VerificationIn":
        if self.status == "rejected" and not self.note:
            raise ValueError("A reason is required to reject a company")
        return self


class ActiveIn(_In):
    active: bool
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @model_validator(mode="after")
    def _need_reason(self) -> "ActiveIn":
        if not self.active and not self.reason:
            raise ValueError("A reason is required to deactivate")
        return self


class CompanyOut(BaseModel):
    id: int
    company_name: str
    website: str | None
    about: str | None
    industry: str | None
    headquarters: str | None
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    verification_status: Verification
    verification_note: str | None
    verified_at: datetime | None
    verified_by_name: str | None
    is_active: bool
    status_note: str | None
    portal_status: str = Field(description="Recruiter-portal status of the company row: pending / active / suspended.")
    portal_accounts: int
    recruiter_count: int
    drive_count: int
    created_at: datetime


class CompanyDriveOut(BaseModel):
    drive_id: int
    role_title: str
    lifecycle: Lifecycle
    created_at: datetime
    applications: int
    selected: int
    offers_accepted: int


class PortalAccountOut(BaseModel):
    user_id: int
    full_name: str
    email: str
    title: str | None
    is_active: bool


class CompanyDetailOut(CompanyOut):
    drives: list[CompanyDriveOut]
    portal_logins: list[PortalAccountOut]
    placed_students: int


class EventOut(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    action: str
    from_value: str | None
    to_value: str | None
    details: dict | None
    note: str | None
    actor_name: str | None
    actor_role: str | None
    created_at: datetime


# --- Recruiter records -----------------------------------------------------------
class RecruiterContactIn(_In):
    full_name: str = Field(min_length=1, max_length=150)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    designation: str | None = Field(default=None, max_length=150)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = clean_text(v)
        if v is None:
            raise ValueError("Name is required")
        return v

    @field_validator("designation")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return clean_text(v)

    @field_validator("phone")
    @classmethod
    def _ph(cls, v: str | None) -> str | None:
        return _phone(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return v.lower()


class RecruiterContactOut(BaseModel):
    id: int
    company_id: int
    company_name: str
    full_name: str
    email: str
    phone: str | None
    designation: str | None
    is_active: bool
    has_login: bool
    login_active: bool | None
    pending_invite: bool
    created_at: datetime


class RecruiterInviteIn(_In):
    expires_in_days: int = Field(default=7, ge=1, le=30)


class RecruiterInviteOut(BaseModel):
    contact_id: int
    email: str
    expires_at: datetime
    accept_path: str = Field(description="Shown once; share it with the recruiter through your own channel.")


# --- Drives ----------------------------------------------------------------------
class DriveDetailsFields(_In):
    company_id: int = Field(gt=0)
    role_title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    location: str | None = Field(default=None, max_length=150)
    package_lpa: float | None = Field(default=None, ge=0, le=1000)
    ctc_details: str | None = Field(default=None, max_length=300)
    employment_type: EmploymentType = "full_time"
    drive_date: date | None = None
    vacancies: int | None = Field(default=None, ge=1, le=100000)
    selection_process: str | None = Field(default=None, max_length=4000)
    min_cgpa: float = Field(default=0.0, ge=0, le=10)
    min_attendance: float = Field(default=0.0, ge=0, le=100)
    min_verified_projects: int = Field(default=0, ge=0, le=50)
    required_skills: str | None = Field(default=None, max_length=500)
    require_active_enrollment: bool = False
    settings: DriveSettingsIn = Field(default_factory=DriveSettingsIn)

    @field_validator("role_title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = clean_text(v)
        if v is None:
            raise ValueError("Job title is required")
        return v

    @field_validator("location", "ctc_details", "required_skills")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return clean_text(v)

    @field_validator("description", "selection_process")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)


class DriveLifecycleIn(_In):
    to: Literal["published", "closed", "completed", "cancelled"]
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @model_validator(mode="after")
    def _cancel_reason(self) -> "DriveLifecycleIn":
        if self.to == "cancelled" and not self.reason:
            raise ValueError("A reason is required to cancel a drive")
        return self


class DriveCountsOut(BaseModel):
    applications: int
    applied: int
    shortlisted: int
    selected: int
    rejected: int
    withdrawn: int
    in_interview: int
    offers_extended: int
    offers_accepted: int


class RecruitmentDriveOut(BaseModel):
    id: int
    company_id: int | None
    company_name: str
    company_verified: bool
    company_active: bool
    role_title: str
    description: str | None
    location: str | None
    package_lpa: float | None
    ctc_details: str | None
    employment_type: EmploymentType
    drive_date: date | None
    vacancies: int | None
    selection_process: str | None
    min_cgpa: float
    min_attendance: float
    min_verified_projects: int
    required_skills: str | None
    require_active_enrollment: bool
    cancel_reason: str | None
    settings: DriveSettingsOut
    has_details: bool
    counts: DriveCountsOut
    rounds: int
    created_at: datetime


# --- Applications ----------------------------------------------------------------
class SnapshotOut(BaseModel):
    eligible: bool
    reasons: list[dict]
    metrics: dict
    captured_at: datetime


class ApplicationDetailOut(BaseModel):
    application_id: int
    drive_id: int
    student_id: int
    student_name: str
    department_name: str | None
    status: ApplicationStatus
    stage: str
    note: str | None
    created_at: datetime
    decided_at: datetime | None
    snapshot: SnapshotOut | None
    history: list[dict]
    rounds: list[dict]
    offer: dict | None


# --- Rounds ----------------------------------------------------------------------
class RoundIn(_In):
    name: str = Field(min_length=1, max_length=120)
    round_type: RoundType
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = clean_text(v)
        if v is None:
            raise ValueError("Round name is required")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)


class RoundStatusIn(_In):
    to: Literal["in_progress", "completed", "cancelled"]
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)


class RoundOrderIn(_In):
    round_ids: list[int] = Field(min_length=1, max_length=50)


class RoundOut(BaseModel):
    id: int
    drive_id: int
    sequence: int
    name: str
    round_type: RoundType
    description: str | None
    status: RoundStatus
    results_published_at: datetime | None
    candidates: int
    scheduled: int
    passed: int
    failed: int
    pending: int
    created_at: datetime


class AddCandidatesIn(_In):
    application_ids: list[int] = Field(min_length=1, max_length=200)


class ItemResultOut(BaseModel):
    id: int
    ok: bool
    detail: str | None = None


class ScheduleIn(_In):
    scheduled_start: datetime
    scheduled_end: datetime
    mode: Mode
    venue: str | None = Field(default=None, max_length=200)
    meeting_url: str | None = Field(default=None, max_length=500)
    instructions: str | None = Field(default=None, max_length=2000)
    interviewer_names: str | None = Field(default=None, max_length=300)
    expected_version: int | None = Field(default=None, ge=1)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("scheduled_start", "scheduled_end")
    @classmethod
    def _tz(cls, v: datetime) -> datetime:
        return _aware(v)

    @field_validator("venue", "interviewer_names")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return clean_text(v)

    @field_validator("instructions", "reason")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @field_validator("meeting_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return safe_url(v)

    @model_validator(mode="after")
    def _window(self) -> "ScheduleIn":
        if self.scheduled_end <= self.scheduled_start:
            raise ValueError("The interview must end after it starts")
        if (self.scheduled_end - self.scheduled_start).total_seconds() > 12 * 3600:
            raise ValueError("An interview slot cannot be longer than 12 hours")
        if self.mode == "online" and not self.meeting_url:
            raise ValueError("An online interview needs a meeting link")
        if self.mode == "offline" and not self.venue:
            raise ValueError("An offline interview needs a venue")
        return self


class CancelIn(_In):
    reason: str = Field(min_length=1, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        v = clean_text(v, multiline=True)
        if v is None:
            raise ValueError("A reason is required")
        return v


class AttendanceIn(_In):
    attendance: Attendance
    expected_version: int | None = Field(default=None, ge=1)


class ResultIn(_In):
    outcome: Outcome
    score: float | None = Field(default=None, ge=0, le=100)
    feedback: str | None = Field(default=None, max_length=4000)
    student_remark: str | None = Field(default=None, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("feedback", "student_remark")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)


class CorrectionIn(_In):
    outcome: Literal["passed", "failed", "on_hold"]
    score: float | None = Field(default=None, ge=0, le=100)
    student_remark: str | None = Field(default=None, max_length=500)
    reason: str = Field(min_length=1, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("student_remark")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        v = clean_text(v, multiline=True)
        if v is None:
            raise ValueError("A reason is required")
        return v


class CandidateOut(BaseModel):
    """Staff / recruiter view of a round participant (contains confidential fields)."""

    id: int
    round_id: int
    application_id: int
    student_id: int
    student_name: str
    department_name: str | None
    application_status: ApplicationStatus
    schedule_status: str
    scheduled_start: datetime | None
    scheduled_end: datetime | None
    mode: Mode | None
    venue: str | None
    meeting_url: str | None
    instructions: str | None
    interviewer_names: str | None
    attendance: Attendance
    outcome: Outcome
    score: float | None
    feedback: str | None
    student_remark: str | None
    result_status: str
    published_at: datetime | None
    version: int


class PublishOut(BaseModel):
    round_id: int
    published: int
    still_pending: int


# --- Offers ----------------------------------------------------------------------
class OfferIssueIn(_In):
    application_id: int = Field(gt=0)
    role_title: str | None = Field(default=None, max_length=200)
    package_lpa: float | None = Field(default=None, ge=0, le=1000)
    location: str | None = Field(default=None, max_length=150)
    joining_date: date | None = None
    expires_on: date
    note: str | None = Field(default=None, max_length=1000)
    # Required when an earlier offer on the same application is re-issued (D11).
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("role_title", "location")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return clean_text(v)

    @field_validator("note", "reason")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)


class OfferWithdrawIn(_In):
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        v = clean_text(v, multiline=True)
        if v is None:
            raise ValueError("A reason is required")
        return v


class _ReasonIn(_In):
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        v = clean_text(v, multiline=True)
        if v is None or len(v) < 3:
            raise ValueError("A reason (at least 3 characters) is required")
        return v


class OfferRevokeIn(_ReasonIn):
    """Policy A: ``revoked`` (company / placement office) or ``student_reneged``."""

    kind: Literal["revoked", "student_reneged"] = "revoked"


class OfferUpgradeIn(_ReasonIn):
    """Policy C: approve this open offer as an upgrade of the student's accepted one."""


class RevocationRequestIn(_ReasonIn):
    """Policy A: a recruiter asks the placement office to revoke an accepted offer."""


class OfferRespondIn(_In):
    accept: bool
    note: str | None = Field(default=None, max_length=1000)
    expected_status: OfferStatus | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)


class RecruitmentOfferOut(BaseModel):
    id: int
    application_id: int
    drive_id: int
    company_id: int
    company_name: str
    student_id: int
    student_name: str
    role_title: str
    package_lpa: float | None
    location: str | None
    joining_date: date | None
    expires_on: date | None
    status: OfferStatus
    days_left: int | None
    can_respond: bool
    note: str | None
    student_response_note: str | None
    issued_at: datetime
    responded_at: datetime | None
    placement_record_id: int | None
    timezone: str = Field(description="Institute IANA time zone of the deadline (Policy E).")
    deadline_at: datetime | None = Field(
        description="First instant (UTC) at which the offer is expired: the local midnight after expires_on."
    )
    has_other_accepted_offer: bool
    upgrade_approved: bool
    revocation_requested: bool


class ExpirySweepOut(BaseModel):
    expired: int
    warned: int


# --- Placement records -----------------------------------------------------------
class PlacementRecordOut(BaseModel):
    id: int
    offer_id: int
    application_id: int
    drive_id: int
    company_id: int
    company_name: str
    student_id: int
    student_name: str
    role_title: str
    package_lpa: float | None
    location: str | None
    joining_date: date | None
    placed_on: date
    department_id: int | None
    department_name: str | None
    graduation_year: int | None
    status: RecordStatus
    notes: str | None
    updated_at: datetime
    version: int


class PlacementRecordReadOut(BaseModel):
    """HOD / principal view (Policies F/G): no individual package, no notes."""

    id: int
    offer_id: int
    application_id: int
    drive_id: int
    company_id: int
    company_name: str
    student_id: int
    student_name: str
    role_title: str
    location: str | None
    joining_date: date | None
    placed_on: date
    department_id: int | None
    department_name: str | None
    graduation_year: int | None
    status: RecordStatus
    updated_at: datetime


class PlacementRecordUpdateIn(_In):
    role_title: str = Field(min_length=1, max_length=200)
    package_lpa: float | None = Field(default=None, ge=0, le=1000)
    location: str | None = Field(default=None, max_length=150)
    joining_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(min_length=1, max_length=500)
    expected_version: int = Field(ge=1, description="The record version you saw (optimistic concurrency).")

    @field_validator("role_title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = clean_text(v)
        if v is None:
            raise ValueError("Job title is required")
        return v

    @field_validator("location")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return clean_text(v)

    @field_validator("notes", "reason")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @model_validator(mode="after")
    def _need_reason(self) -> "PlacementRecordUpdateIn":
        if not self.reason:
            raise ValueError("A reason is required for a correction")
        return self


class SyncOut(BaseModel):
    created: int


# --- Student journey -------------------------------------------------------------
class StudentRoundOut(BaseModel):
    """Student-safe view: never feedback or score (D8)."""

    candidate_id: int
    round_id: int
    round_name: str
    round_type: RoundType
    sequence: int
    round_status: RoundStatus
    schedule_status: str
    scheduled_start: datetime | None
    scheduled_end: datetime | None
    mode: Mode | None
    venue: str | None
    meeting_url: str | None
    instructions: str | None
    attendance: Attendance
    result: Outcome | None = Field(description="Null until the TPO publishes the round's results.")
    remark: str | None


class JourneyApplicationOut(BaseModel):
    application_id: int
    drive_id: int
    company_name: str
    role_title: str
    status: ApplicationStatus
    stage: str
    applied_at: datetime
    rounds: list[StudentRoundOut]
    offer: RecruitmentOfferOut | None


class JourneyOut(BaseModel):
    applications: list[JourneyApplicationOut]
    offers: list[RecruitmentOfferOut]
    placements: list[PlacementRecordOut]
    upcoming_interviews: list[StudentRoundOut]
    placed: bool


# --- Access / HOD ----------------------------------------------------------------
class AccessOut(BaseModel):
    role: str
    can_manage: bool
    is_principal: bool = Field(description="Teacher with the read-only principal oversight grant (Policy G).")
    is_admin: bool
    department_ids: list[int] = Field(description="HOD department grants (read-only, Policy F).")
    can_see_packages: bool
    is_recruiter: bool
    is_student: bool
    timezone: str


class PrincipalViewerIn(_In):
    user_id: int = Field(gt=0)


class PrincipalViewerOut(BaseModel):
    id: int
    user_id: int
    user_name: str
    user_email: str
    created_at: datetime


class SettingsOut(BaseModel):
    timezone: str
    default_timezone: str


class SettingsIn(_In):
    timezone: str = Field(min_length=1, max_length=64)


class ViewerIn(_In):
    user_id: int = Field(gt=0)
    department_id: int = Field(gt=0)


class ViewerOut(BaseModel):
    id: int
    user_id: int
    user_name: str
    user_email: str
    department_id: int
    department_name: str
    created_at: datetime


class NotificationLogOut(BaseModel):
    id: int
    event_type: str
    user_id: int
    user_name: str
    channel: str
    status: str
    created_at: datetime


# --- Reports ---------------------------------------------------------------------
class ReportOut(BaseModel):
    scope: dict
    definitions: dict[str, str]
    totals: dict
    packages: dict
    by_department: list[dict]
    by_company: list[dict]
    by_batch: list[dict]
    by_drive: list[dict]
    offers_by_status: dict[str, int]
