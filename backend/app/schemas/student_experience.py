"""CA-06 Student Experience & Lifecycle - request/response schemas (/student)."""

from __future__ import annotations

import ipaddress
import re
from datetime import date, datetime
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ECACategory, InternshipType

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_PHONE = re.compile(r"^\+?[0-9][0-9 \-]{5,17}[0-9]$")


def clean_text(value: str | None, *, multiline: bool = False) -> str | None:
    """Strip; empty -> None; reject control characters (newlines only if multiline)."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    probe = value.replace("\n", "").replace("\r", "").replace("\t", "") if multiline else value
    if _CONTROL.search(probe) or (not multiline and ("\n" in value or "\r" in value)):
        raise ValueError("contains characters that are not allowed")
    return value


def safe_url(value: str | None, *, hosts: tuple[str, ...] = ()) -> str | None:
    """An absolute http(s) URL to a public host name (no credentials, no IPs).

    ``hosts``: when given, the host must be one of them or a sub-domain.
    """
    value = clean_text(value)
    if value is None:
        return None
    if any(c.isspace() for c in value):
        raise ValueError("must not contain spaces")
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https"):
        raise ValueError("must start with https:// or http://")
    if parts.username or parts.password or "@" in parts.netloc:
        raise ValueError("must not contain credentials")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or "." not in host or host == "localhost" or host.endswith(".localhost"):
        raise ValueError("must point to a public web address")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("must use a host name, not an IP address")
    if hosts and not any(host == h or host.endswith("." + h) for h in hosts):
        raise ValueError("must be a " + " or ".join(hosts) + " address")
    return value


# --- CA-06.1 profile ---------------------------------------------------------------
class StudentProfileUpdate(BaseModel):
    """Only these fields are student-editable (owner decision 2026-11-30).

    Unknown fields (role, email, section_id, tenant_id, ...) are rejected, so a
    client cannot even attempt to change anything else through this route.
    """

    model_config = ConfigDict(extra="forbid")

    phone: str | None = Field(default=None, max_length=20)
    headline: str | None = Field(default=None, max_length=120)
    bio: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=100)
    linkedin_url: str | None = Field(default=None, max_length=300)
    github_url: str | None = Field(default=None, max_length=300)
    portfolio_url: str | None = Field(default=None, max_length=300)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        v = clean_text(v)
        if v is not None and not _PHONE.match(v):
            raise ValueError("enter a phone number with 7-15 digits (optional leading +)")
        return v

    @field_validator("headline", "location")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return clean_text(v)

    @field_validator("bio")
    @classmethod
    def _bio(cls, v: str | None) -> str | None:
        return clean_text(v, multiline=True)

    @field_validator("linkedin_url")
    @classmethod
    def _linkedin(cls, v: str | None) -> str | None:
        return safe_url(v, hosts=("linkedin.com",))

    @field_validator("github_url")
    @classmethod
    def _github(cls, v: str | None) -> str | None:
        return safe_url(v, hosts=("github.com",))

    @field_validator("portfolio_url")
    @classmethod
    def _portfolio(cls, v: str | None) -> str | None:
        return safe_url(v)


class EditableProfileOut(BaseModel):
    phone: str | None = None
    headline: str | None = None
    bio: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None
    updated_at: datetime | None = None


class PlacementRecordOut(BaseModel):
    """Staff-maintained placement profile, read-only for the student."""

    recorded: bool
    roll_number: str | None = None
    graduation_year: int | None = None
    tenth_percent: float | None = None
    twelfth_percent: float | None = None
    diploma_percent: float | None = None
    active_backlogs: int | None = None
    placement_status: str | None = None


class StudentProfileOut(BaseModel):
    full_name: str
    email: str
    editable: EditableProfileOut
    placement_record: PlacementRecordOut
    managed_by_institute: list[str]


# --- CA-06.2 academic profile ------------------------------------------------------
class NamedRef(BaseModel):
    id: int
    name: str


class BatchOut(BaseModel):
    id: int
    name: str
    program: str | None = None
    admission_year: int
    program_years: int
    status: str


class EnrollmentOut(BaseModel):
    academic_year: str | None = None
    academic_term: str | None = None
    year_of_study: int
    semester_number: int | None = None
    status: str
    started_on: date | None = None


class SubjectBrief(BaseModel):
    id: int
    name: str
    code: str
    credits: int
    semester: int


class AcademicProfileOut(BaseModel):
    institute: str
    institute_code: str | None = None
    department: NamedRef | None = None
    section: NamedRef | None = None
    section_year: int | None = None
    batch: BatchOut | None = None
    current_academic_year: str | None = None
    enrollment: EnrollmentOut | None = None
    academic_status: str
    subjects: list[SubjectBrief]
    subjects_basis: str | None = None
    unavailable: list[str]


# --- CA-06.4 progress ----------------------------------------------------------------
class SubjectResultOut(BaseModel):
    subject_id: int
    subject_name: str
    subject_code: str
    credits: int
    marks_obtained: float
    max_marks: float
    percentage: float
    grade_point: float
    published_at: datetime | None = None


class SemesterProgressOut(BaseModel):
    semester: int
    sgpa: float
    credits: int
    results: list[SubjectResultOut]


class ProgressOut(BaseModel):
    cgpa: float | None
    total_credits: int
    published_subjects: int
    semesters: list[SemesterProgressOut]
    note: str


# --- CA-06.5 attendance ----------------------------------------------------------------
class AttendanceDayOut(BaseModel):
    id: int
    date: date
    status: str
    condoned: bool
    section_name: str | None = None


class AttendanceOverviewOut(BaseModel):
    total: int
    present: int
    late: int
    absent: int
    excused: int
    percentage: float | None
    raw_percentage: float | None
    threshold: float
    subject_wise_available: bool
    subject_wise_note: str
    monthly: list[dict]


# --- CA-06.6-.9 assignments & grades ------------------------------------------------
class StudentAssignmentOut(BaseModel):
    id: int
    title: str
    description: str | None = None
    subject_id: int | None = None
    subject_name: str | None = None
    due_date: datetime
    max_marks: float
    assignment_status: str
    late_policy: str
    late_until: datetime | None = None
    state: str
    state_label: str
    accepting: bool
    submitted_at: datetime | None = None
    is_late: bool | None = None
    revision_no: int | None = None
    marks: float | None = None
    feedback: str | None = None
    graded_at: datetime | None = None
    resubmission_allowed: bool = False


class GradeHistoryItem(BaseModel):
    kind: str
    revision_no: int
    old_marks: float | None = None
    new_marks: float
    reason: str | None = None
    at: datetime


class EarlierVersionOut(BaseModel):
    revision_no: int
    submitted_at: datetime | None = None
    is_late: bool | None = None
    marks: float | None = None
    feedback: str | None = None
    graded_at: datetime | None = None


class StudentGradeOut(BaseModel):
    submission_id: int
    assignment_id: int
    assignment_title: str
    subject_name: str | None = None
    marks: float
    max_marks: float
    percentage: float
    feedback: str | None = None
    graded_at: datetime | None = None
    submitted_at: datetime | None = None
    is_late: bool | None = None
    revision_no: int
    corrected: bool
    history: list[GradeHistoryItem]
    earlier_versions: list[EarlierVersionOut]


# --- CA-06.10 reminders -------------------------------------------------------------
class ReminderOut(BaseModel):
    key: str
    kind: str
    severity: str
    title: str
    detail: str | None = None
    due_at: datetime | None = None
    link: str | None = None


# --- CA-06.11 materials ------------------------------------------------------------------
class StudentMaterialOut(BaseModel):
    id: int
    title: str
    description: str | None = None
    content: str | None = None
    category: str
    subject_id: int | None = None
    subject_name: str | None = None
    link: str | None = None
    link_kind: str | None = None
    uploaded_by: str | None = None
    created_at: datetime


# --- CA-06.13 notifications ---------------------------------------------------------
class StudentNotificationOut(BaseModel):
    id: int
    type: str
    category: str
    title: str
    body: str | None = None
    link: str | None = None
    is_read: bool
    created_at: datetime


# --- CA-06.17 leave -------------------------------------------------------------------
class LeaveEventOut(BaseModel):
    kind: str
    at: datetime | None
    by: str | None = None
    note: str | None = None


# --- CA-06.18-.22 portfolio ----------------------------------------------------------
class SkillEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=100)
    evidence_url: str | None = Field(default=None, max_length=500)
    evidence_note: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        v = clean_text(v)
        if v is None:
            raise ValueError("enter a skill name")
        return v

    @field_validator("evidence_url")
    @classmethod
    def _url(cls, v):
        return safe_url(v)

    @field_validator("evidence_note")
    @classmethod
    def _note(cls, v):
        return clean_text(v, multiline=True)


class ProjectEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    tech_stack: str | None = Field(default=None, max_length=300)
    repo_url: str | None = Field(default=None, max_length=500)
    demo_url: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def _title(cls, v):
        v = clean_text(v)
        if v is None:
            raise ValueError("enter a title")
        return v

    @field_validator("tech_stack")
    @classmethod
    def _line(cls, v):
        return clean_text(v)

    @field_validator("description")
    @classmethod
    def _desc(cls, v):
        return clean_text(v, multiline=True)

    @field_validator("repo_url", "demo_url")
    @classmethod
    def _url(cls, v):
        return safe_url(v)


class ECAEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=150)
    category: ECACategory | None = None
    organization: str | None = Field(default=None, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    evidence_url: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def _title(cls, v):
        v = clean_text(v)
        if v is None:
            raise ValueError("enter a title")
        return v

    @field_validator("organization")
    @classmethod
    def _line(cls, v):
        return clean_text(v)

    @field_validator("description")
    @classmethod
    def _desc(cls, v):
        return clean_text(v, multiline=True)

    @field_validator("evidence_url")
    @classmethod
    def _url(cls, v):
        return safe_url(v)


class InternshipEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    organization: str | None = Field(default=None, min_length=1, max_length=200)
    role_title: str | None = Field(default=None, min_length=1, max_length=150)
    internship_type: InternshipType | None = None
    mode: str | None = Field(default=None, max_length=20)
    location: str | None = Field(default=None, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    skills_used: str | None = Field(default=None, max_length=300)
    start_date: date | None = None
    end_date: date | None = None
    is_ongoing: bool | None = None
    certificate_url: str | None = Field(default=None, max_length=500)

    @field_validator("organization", "role_title")
    @classmethod
    def _required_line(cls, v):
        v = clean_text(v)
        if v is None:
            raise ValueError("must not be empty")
        return v

    @field_validator("mode", "location", "skills_used")
    @classmethod
    def _line(cls, v):
        return clean_text(v)

    @field_validator("description")
    @classmethod
    def _desc(cls, v):
        return clean_text(v, multiline=True)

    @field_validator("certificate_url")
    @classmethod
    def _url(cls, v):
        return safe_url(v)


class PortfolioItemOut(BaseModel):
    kind: str
    id: int
    title: str
    subtitle: str | None = None
    description: str | None = None
    evidence_url: str | None = None
    status: str
    verified: bool
    reviewed_at: datetime | None = None
    reviewer_name: str | None = None
    review_note: str | None = None
    editable: bool
    start_date: date | None = None
    end_date: date | None = None
    created_at: datetime | None = None
    fields: dict = Field(default_factory=dict)


class PortfolioCountsOut(BaseModel):
    verified: int
    pending: int
    flagged: int


class PortfolioOut(BaseModel):
    skills: list[PortfolioItemOut]
    projects: list[PortfolioItemOut]
    activities: list[PortfolioItemOut]
    internships: list[PortfolioItemOut]
    counts: dict[str, PortfolioCountsOut]
    academic: dict
    completion: dict


# --- CA-06.23/.24 placement ------------------------------------------------------------
class ApplicationEventBrief(BaseModel):
    from_status: str | None = None
    to_status: str
    actor_role: str | None = None
    note: str | None = None
    at: datetime


class OfferBrief(BaseModel):
    id: int
    role_title: str
    company_name: str
    package_lpa: float | None = None
    location: str | None = None
    joining_date: date | None = None
    expires_on: date | None = None
    status: str
    expired: bool
    responded_at: datetime | None = None
    student_response_note: str | None = None
    created_at: datetime


class TrackedApplicationOut(BaseModel):
    id: int
    drive_id: int
    company_name: str
    role_title: str
    package_lpa: float | None = None
    location: str | None = None
    status: str
    note: str | None = None
    applied_at: datetime
    decided_at: datetime | None = None
    history: list[ApplicationEventBrief]
    offer: OfferBrief | None = None


class PlacementTrackerOut(BaseModel):
    placement_status: str | None
    applications: list[TrackedApplicationOut]
    offers: list[OfferBrief]
    final_placement: OfferBrief | None
    counts: dict[str, int]
    interview_schedule_available: bool
    interview_schedule_note: str


# --- CA-06.25 / .26 ---------------------------------------------------------------------
class ResumeCheckOut(BaseModel):
    ready: bool
    warnings: list[str]
    verified_counts: dict[str, int]
    unverified_counts: dict[str, int]


class ExportCategoryOut(BaseModel):
    key: str
    label: str
    rows: int
    available: bool
    note: str | None = None
