"""CA-04 Institute Administration & Academic Structure - request/response schemas.

Every request model forbids unknown fields (``extra="forbid"``): a client can
never smuggle a ``tenant_id`` or role claim in. The institute always comes from
the authenticated user.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import UserRole

YearStatus = Literal["planned", "active", "closed"]
BatchStatus = Literal["active", "graduated", "archived"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _require_any(model: BaseModel) -> BaseModel:
    if not model.model_fields_set:
        raise ValueError("Provide at least one field to change")
    return model


# --- CA-04.1 user profile correction ----------------------------------------
class UserProfileUpdate(_In):
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("full_name cannot be empty")
        if "email" in self.model_fields_set and self.email is None:
            raise ValueError("email cannot be empty")
        return self


class AdminUserRowOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    approval_pending: bool
    section_id: int | None = None
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


# --- CA-04.2 institute settings ----------------------------------------------
class InstituteProfileUpdate(_In):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    short_name: str | None = Field(default=None, max_length=60)
    institute_code: str | None = Field(default=None, max_length=40)
    affiliation: str | None = Field(default=None, max_length=200)
    established_year: int | None = Field(default=None, ge=1800, le=2100)
    contact_email: EmailStr | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9+()\-\s]{6,30}$")
    website: str | None = Field(default=None, max_length=255)
    address_line: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    country: str | None = Field(default=None, max_length=100)
    default_program_years: int | None = Field(default=None, ge=1, le=8)
    academic_year_start_month: int | None = Field(default=None, ge=1, le=12)

    @field_validator("website")
    @classmethod
    def _website(cls, v: str | None) -> str | None:
        if v and not v.lower().startswith(("https://", "http://")):
            raise ValueError("Website must start with http:// or https://")
        return v or None

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        for key in ("name", "default_program_years", "academic_year_start_month"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} cannot be empty")
        return self


class InstituteProfileOut(BaseModel):
    tenant_id: int
    name: str
    slug: str
    is_active: bool
    short_name: str | None = None
    institute_code: str | None = None
    affiliation: str | None = None
    established_year: int | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    website: str | None = None
    address_line: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None
    default_program_years: int = 4
    academic_year_start_month: int = 7
    updated_at: datetime | None = None


# --- CA-04.4 / 04.5 academic years and terms ---------------------------------
class AcademicYearCreate(_In):
    name: str = Field(min_length=2, max_length=20, examples=["2026-27"])
    start_date: date
    end_date: date
    status: YearStatus = "planned"


class AcademicYearUpdate(_In):
    name: str | None = Field(default=None, min_length=2, max_length=20)
    start_date: date | None = None
    end_date: date | None = None
    status: YearStatus | None = None

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        for key in self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be empty")
        return self


class AcademicYearOut(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    status: str
    is_current: bool
    term_count: int = 0
    enrollment_count: int = 0


class AcademicTermCreate(_In):
    academic_year_id: int
    name: str = Field(min_length=1, max_length=50, examples=["Odd semester"])
    term_number: int = Field(ge=1, le=4)
    start_date: date
    end_date: date
    status: YearStatus = "planned"


class AcademicTermUpdate(_In):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    term_number: int | None = Field(default=None, ge=1, le=4)
    start_date: date | None = None
    end_date: date | None = None
    status: YearStatus | None = None

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        for key in self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be empty")
        return self


class AcademicTermOut(BaseModel):
    id: int
    academic_year_id: int
    name: str
    term_number: int
    start_date: date
    end_date: date
    status: str


# --- CA-04.6 batches -----------------------------------------------------------
class BatchCreate(_In):
    department_id: int
    name: str = Field(min_length=2, max_length=80, examples=["CSE B.Tech 2026-30"])
    program: str = Field(default="", max_length=60)
    admission_year: int = Field(ge=2000, le=2100)
    program_years: int = Field(ge=1, le=8)


class BatchUpdate(_In):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    program: str | None = Field(default=None, max_length=60)
    program_years: int | None = Field(default=None, ge=1, le=8)
    status: BatchStatus | None = None

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        for key in self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be empty")
        return self


class BatchOut(BaseModel):
    id: int
    department_id: int
    department_code: str
    name: str
    program: str
    admission_year: int
    program_years: int
    expected_graduation_year: int
    status: str
    active_students: int = 0
    graduated_students: int = 0


# --- CA-04.7 / 04.8 / 04.9 departments, sections, subjects ----------------------
class DepartmentUpdate(_In):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    code: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        for key in self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be empty")
        return self


class DepartmentAdminOut(BaseModel):
    id: int
    name: str
    code: str
    archived_at: datetime | None = None
    section_count: int = 0
    subject_count: int = 0
    batch_count: int = 0
    student_count: int = 0


class SectionUpdate(_In):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    year: int | None = Field(default=None, ge=1, le=10)
    batch_id: int | None = None
    academic_year_id: int | None = None

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be empty")
        return self


class SectionAdminOut(BaseModel):
    id: int
    name: str
    year: int | None = None
    department_id: int
    batch_id: int | None = None
    academic_year_id: int | None = None
    archived_at: datetime | None = None
    student_count: int = 0


class SubjectAdminCreate(_In):
    department_id: int
    name: str = Field(min_length=1, max_length=150)
    code: str = Field(min_length=1, max_length=30)
    credits: int = Field(ge=1, le=10)
    semester: int = Field(ge=1, le=12)


class SubjectUpdate(_In):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    code: str | None = Field(default=None, min_length=1, max_length=30)
    credits: int | None = Field(default=None, ge=1, le=10)
    semester: int | None = Field(default=None, ge=1, le=12)

    @model_validator(mode="after")
    def _any(self):
        _require_any(self)
        for key in self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be empty")
        return self


class SubjectAdminOut(BaseModel):
    id: int
    name: str
    code: str
    credits: int
    semester: int
    department_id: int
    archived_at: datetime | None = None
    result_count: int = 0


# --- CA-04.10 / 04.11 faculty mappings ------------------------------------------
class FacultySubjectAssignmentCreate(_In):
    teacher_id: int
    subject_id: int
    section_id: int | None = None
    academic_term_id: int | None = None


class FacultySubjectAssignmentOut(BaseModel):
    id: int
    teacher_id: int
    teacher_name: str
    teacher_active: bool
    subject_id: int
    subject_code: str
    subject_name: str
    section_id: int | None = None
    section_name: str | None = None
    academic_term_id: int | None = None
    academic_term_name: str | None = None
    created_at: datetime


class FacultySectionAssignmentCreate(_In):
    teacher_id: int
    section_id: int
    academic_term_id: int | None = None
    is_class_teacher: bool = False


class FacultySectionAssignmentOut(BaseModel):
    id: int
    teacher_id: int
    teacher_name: str
    teacher_active: bool
    section_id: int
    section_name: str
    department_id: int
    academic_term_id: int | None = None
    academic_term_name: str | None = None
    is_class_teacher: bool
    created_at: datetime


class MyTeachingAssignmentsOut(BaseModel):
    subjects: list[FacultySubjectAssignmentOut]
    sections: list[FacultySectionAssignmentOut]


# --- CA-04.12 / 04.13 enrolment, promotion, graduation ---------------------------
class EnrollmentOut(BaseModel):
    id: int
    student_id: int
    batch_id: int
    batch_name: str
    academic_year_id: int
    academic_year_name: str
    academic_term_id: int | None = None
    academic_term_name: str | None = None
    section_id: int | None = None
    section_name: str | None = None
    year_of_study: int
    semester_number: int | None = None
    status: str
    started_on: date | None = None
    ended_on: date | None = None
    graduated_on: date | None = None
    completion_note: str | None = None
    created_at: datetime


class StudentAdminRowOut(BaseModel):
    id: int
    full_name: str
    email: str
    is_active: bool
    approval_pending: bool
    section_id: int | None = None
    section_name: str | None = None
    department_id: int | None = None
    department_code: str | None = None
    enrollment: EnrollmentOut | None = None


_STUDENT_IDS = Field(default=None, min_length=1, max_length=1000)


class EnrollmentCreate(_In):
    batch_id: int
    academic_year_id: int
    academic_term_id: int | None = None
    section_id: int | None = None
    year_of_study: int = Field(ge=1, le=8)
    semester_number: int | None = Field(default=None, ge=1, le=16)
    student_ids: list[int] = Field(min_length=1, max_length=1000)
    started_on: date | None = None
    assign_section: bool = True
    dry_run: bool = False


class PromotionCreate(_In):
    batch_id: int
    from_academic_year_id: int
    from_academic_term_id: int | None = None
    to_academic_year_id: int
    to_academic_term_id: int | None = None
    to_section_id: int | None = None
    year_increment: int = Field(default=1, ge=0, le=1)
    to_semester_number: int | None = Field(default=None, ge=1, le=16)
    student_ids: list[int] | None = _STUDENT_IDS
    effective_date: date | None = None
    note: str | None = Field(default=None, max_length=300)
    dry_run: bool = False


class GraduationCreate(_In):
    batch_id: int
    academic_year_id: int
    graduation_date: date
    student_ids: list[int] | None = _STUDENT_IDS
    note: str | None = Field(default=None, max_length=300)
    dry_run: bool = False


class ProgressionStudentOut(BaseModel):
    student_id: int
    full_name: str | None = None
    reason: str | None = None
    from_year_of_study: int | None = None
    to_year_of_study: int | None = None


class ProgressionResultOut(BaseModel):
    kind: Literal["enrollment", "promotion", "graduation"]
    dry_run: bool
    eligible: list[ProgressionStudentOut]
    ineligible: list[ProgressionStudentOut]
    processed_count: int = 0
    run_id: int | None = None


class ProgressionRunOut(BaseModel):
    id: int
    kind: str
    batch_id: int
    batch_name: str
    from_academic_year_id: int
    from_academic_year_name: str
    to_academic_year_id: int | None = None
    to_academic_year_name: str | None = None
    student_count: int
    effective_date: date
    note: str | None = None
    performed_by_email: str | None = None
    created_at: datetime


# --- CA-04.14 reports ------------------------------------------------------------
class ReportCount(BaseModel):
    key: str
    value: int


class DepartmentReportRow(BaseModel):
    id: int
    code: str
    name: str
    archived: bool
    sections: int
    subjects: int
    batches: int
    students: int
    teachers_assigned: int


class BatchReportRow(BaseModel):
    id: int
    name: str
    department_code: str
    admission_year: int
    program_years: int
    status: str
    sections: int
    active_students: int
    graduated_students: int


class SectionReportRow(BaseModel):
    id: int
    name: str
    department_code: str
    batch_name: str | None = None
    academic_year_name: str | None = None
    archived: bool
    students: int
    faculty: int
    class_teacher: str | None = None


class AcademicYearReportRow(BaseModel):
    id: int
    name: str
    status: str
    is_current: bool
    terms: int
    active_enrollments: int
    promoted: int
    graduated: int


class FacultyReportRow(BaseModel):
    teacher_id: int
    name: str
    is_active: bool
    subjects: int
    sections: int
    class_teacher_of: int


class InstituteReportOut(BaseModel):
    generated_at: datetime
    students: dict[str, int]
    staff: dict[str, int]
    departments: list[DepartmentReportRow]
    batches: list[BatchReportRow]
    sections: list[SectionReportRow]
    sections_truncated: bool = False
    academic_years: list[AcademicYearReportRow]
    faculty: list[FacultyReportRow]
