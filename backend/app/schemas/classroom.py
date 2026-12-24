"""CA-05 Teaching & Classroom Management request/response schemas (/classroom)."""

from datetime import date as DateT
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import AttendanceStatus

Reason = Field(min_length=3, max_length=500)


# --- workspace / classes --------------------------------------------------------
class SubjectRef(BaseModel):
    id: int
    code: str
    name: str


class ClassOut(BaseModel):
    section_id: int
    section_name: str
    year: int | None
    department_id: int
    department_name: str | None
    is_class_teacher: bool
    student_count: int
    subjects: list[SubjectRef]


class TimetableSlotOut(BaseModel):
    id: int
    section_id: int
    section_name: str | None
    subject_id: int | None
    subject_code: str | None
    day_of_week: int
    start_time: str
    end_time: str
    room: str | None


class DeadlineOut(BaseModel):
    assignment_id: int
    title: str
    section_id: int
    due_date: datetime
    submitted: int
    roster: int


class ActivityOut(BaseModel):
    kind: str
    at: datetime
    summary: str
    assignment_id: int | None = None
    submission_id: int | None = None


class WorkspaceOut(BaseModel):
    role: str
    class_count: int
    subject_count: int
    student_count: int
    active_assignments: int
    pending_grading: int
    pending_leave: int
    attendance_today_marked: int
    attendance_today_total: int
    classes: list[ClassOut]
    todays_classes: list[TimetableSlotOut]
    upcoming_deadlines: list[DeadlineOut]
    recent_activity: list[ActivityOut]


class RosterStudentOut(BaseModel):
    id: int
    full_name: str
    email: str


# --- attendance -------------------------------------------------------------------
class SheetRowOut(BaseModel):
    student_id: int
    full_name: str
    record_id: int | None
    status: AttendanceStatus | None
    corrections: int


class AttendanceSheetOut(BaseModel):
    section_id: int
    date: DateT
    marked: int
    total: int
    rows: list[SheetRowOut]


class AttendanceCorrectIn(BaseModel):
    status: AttendanceStatus
    reason: str = Reason


class AttendanceCorrectionOut(BaseModel):
    id: int
    attendance_record_id: int
    student_id: int | None = None
    date: DateT | None = None
    old_status: str
    new_status: str
    reason: str
    corrected_by_id: int | None
    corrected_by_name: str | None = None
    corrected_at: datetime


class AttendanceCorrectOut(BaseModel):
    record_id: int
    student_id: int
    date: DateT
    status: AttendanceStatus
    correction: AttendanceCorrectionOut


# --- assignments --------------------------------------------------------------------
class ClassroomAssignmentCreate(BaseModel):
    section_id: int = Field(gt=0)
    subject_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    due_date: datetime
    max_marks: float = Field(default=100.0, gt=0, le=10000)
    late_policy: Literal["allow", "reject"] = "allow"
    late_until: datetime | None = None
    publish: bool = False


class ClassroomAssignmentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    due_date: datetime | None = None
    max_marks: float | None = Field(default=None, gt=0, le=10000)
    late_policy: Literal["allow", "reject"] | None = None
    late_until: datetime | None = None
    clear_late_until: bool = False


class ReopenIn(BaseModel):
    due_date: datetime | None = None
    late_until: datetime | None = None


class ClassroomAssignmentOut(BaseModel):
    id: int
    section_id: int
    section_name: str | None = None
    subject_id: int | None
    subject_code: str | None = None
    title: str
    description: str | None
    due_date: datetime
    max_marks: float
    status: str
    late_policy: str
    late_until: datetime | None
    published_at: datetime | None
    closed_at: datetime | None
    archived_at: datetime | None
    created_by_id: int | None
    created_at: datetime
    updated_at: datetime | None
    accepting_submissions: bool = False
    roster: int = 0
    submitted: int = 0
    late: int = 0
    graded: int = 0
    awaiting_grading: int = 0


# --- submissions ----------------------------------------------------------------------
class AttachmentOut(BaseModel):
    id: int
    revision_no: int
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SubmissionRowOut(BaseModel):
    student_id: int
    full_name: str
    in_section: bool
    state: Literal["pending", "submitted", "late", "graded"]
    submission_id: int | None = None
    submitted_at: datetime | None = None
    is_late: bool | None = None
    revision_no: int | None = None
    marks: float | None = None
    feedback: str | None = None
    graded_at: datetime | None = None
    resubmission_allowed: bool = False
    has_text: bool = False
    link: str | None = None
    attachment: AttachmentOut | None = None


class RevisionOut(BaseModel):
    revision_no: int
    content: str | None
    link: str | None
    status: str
    submitted_at: datetime | None
    is_late: bool | None
    marks: float | None
    feedback: str | None
    graded_at: datetime | None
    archived_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GradeEventOut(BaseModel):
    id: int
    revision_no: int
    kind: str
    old_marks: float | None
    new_marks: float
    old_feedback: str | None
    new_feedback: str | None
    reason: str | None
    actor_id: int | None
    actor_name: str | None = None
    created_at: datetime


class SubmissionDetailOut(BaseModel):
    id: int
    assignment_id: int
    student_id: int
    student_name: str | None
    content: str | None
    link: str | None
    status: str
    marks: float | None
    feedback: str | None
    submitted_at: datetime
    graded_at: datetime | None
    graded_by_id: int | None
    is_late: bool | None
    revision_no: int
    resubmission_allowed: bool
    max_marks: float
    attachments: list[AttachmentOut]
    revisions: list[RevisionOut]
    grade_events: list[GradeEventOut]


class GradeIn(BaseModel):
    marks: float = Field(ge=0)
    feedback: str | None = Field(default=None, max_length=2000)


class GradeCorrectIn(GradeIn):
    reason: str = Reason
    expected_marks: float | None = None


class ResubmissionIn(BaseModel):
    allow: bool = True


class DownloadOut(BaseModel):
    download_url: str
    expires_in: int


# --- student view -----------------------------------------------------------------------
class MySubmissionOut(BaseModel):
    id: int
    status: str
    content: str | None
    link: str | None
    submitted_at: datetime
    is_late: bool | None
    revision_no: int
    resubmission_allowed: bool
    marks: float | None
    feedback: str | None
    graded_at: datetime | None
    attachment: AttachmentOut | None = None


class MyAssignmentOut(BaseModel):
    id: int
    title: str
    description: str | None
    subject_id: int | None
    due_date: datetime
    max_marks: float
    status: str
    late_policy: str
    late_until: datetime | None
    accepting_submissions: bool
    would_be_late: bool
    closed_reason: str | None
    can_submit: bool
    submission: MySubmissionOut | None
    revisions: list[RevisionOut]


# --- results ----------------------------------------------------------------------------------
class ResultDraftIn(BaseModel):
    student_id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    marks_obtained: float = Field(ge=0)
    max_marks: float = Field(default=100.0, gt=0)


class ResultPublishIn(BaseModel):
    subject_id: int = Field(gt=0)
    section_id: int = Field(gt=0)


class ResultCorrectIn(BaseModel):
    marks_obtained: float = Field(ge=0)
    max_marks: float = Field(gt=0)
    reason: str = Reason
    expected_marks: float | None = None


class ClassroomResultOut(BaseModel):
    id: int
    student_id: int
    subject_id: int
    marks_obtained: float
    max_marks: float
    grade_point: float
    status: str
    published_at: datetime | None
    updated_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class ResultRowOut(BaseModel):
    student_id: int
    full_name: str
    result: ClassroomResultOut | None


class PublishOut(BaseModel):
    published: int


class ResultEventOut(BaseModel):
    id: int
    kind: str
    old_marks: float | None
    new_marks: float | None
    old_max_marks: float | None
    new_max_marks: float | None
    reason: str | None
    actor_id: int | None
    actor_name: str | None = None
    created_at: datetime


# --- announcements -------------------------------------------------------------------------------
class SectionAnnouncementCreate(BaseModel):
    section_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    publish: bool = False


class SectionAnnouncementUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=5000)

    @model_validator(mode="after")
    def _something(self):
        if self.title is None and self.body is None:
            raise ValueError("Nothing to change")
        return self


class SectionAnnouncementOut(BaseModel):
    id: int
    section_id: int | None
    section_name: str | None = None
    title: str
    body: str
    status: str
    author_id: int | None
    author_name: str | None = None
    created_at: datetime
    updated_at: datetime | None
    published_at: datetime | None
    archived_at: datetime | None


# --- reports ------------------------------------------------------------------------------------------
class AttendanceReportRow(BaseModel):
    student_id: int
    full_name: str
    total: int
    present: int
    late: int
    absent: int
    percentage: float


class AssignmentReportRow(BaseModel):
    assignment_id: int
    title: str
    status: str
    due_date: datetime
    roster: int
    submitted: int
    late: int
    graded: int
    awaiting_grading: int
    not_submitted: int


class GradingQueueRow(BaseModel):
    submission_id: int
    assignment_id: int
    assignment_title: str
    section_id: int
    student_id: int
    student_name: str | None
    submitted_at: datetime
    is_late: bool | None
    revision_no: int


class ResultsReportOut(BaseModel):
    subject_id: int
    section_id: int
    roster: int
    draft: int
    published: int
    missing: int
    average_percentage: float | None
    pass_count: int
