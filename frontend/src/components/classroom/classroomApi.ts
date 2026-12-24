// CA-05 Teaching & Classroom Management - response/request types for /classroom.
// Mirrors backend/app/schemas/classroom.py.

import type { AssignmentStatus, SubmissionState } from "./classroomCore"

export type AttendanceStatus = "present" | "absent" | "late"

export interface SubjectRef {
	id: number
	code: string
	name: string
}

export interface ClassInfo {
	section_id: number
	section_name: string
	year: number | null
	department_id: number
	department_name: string | null
	is_class_teacher: boolean
	student_count: number
	subjects: SubjectRef[]
}

export interface TimetableSlot {
	id: number
	section_id: number
	section_name: string | null
	subject_id: number | null
	subject_code: string | null
	day_of_week: number
	start_time: string
	end_time: string
	room: string | null
}

export interface Deadline {
	assignment_id: number
	title: string
	section_id: number
	due_date: string
	submitted: number
	roster: number
}

export interface Activity {
	kind: string
	at: string
	summary: string
	assignment_id: number | null
	submission_id: number | null
}

export interface Workspace {
	role: string
	class_count: number
	subject_count: number
	student_count: number
	active_assignments: number
	pending_grading: number
	pending_leave: number
	attendance_today_marked: number
	attendance_today_total: number
	classes: ClassInfo[]
	todays_classes: TimetableSlot[]
	upcoming_deadlines: Deadline[]
	recent_activity: Activity[]
}

export interface SheetRow {
	student_id: number
	full_name: string
	record_id: number | null
	status: AttendanceStatus | null
	corrections: number
}

export interface AttendanceSheet {
	section_id: number
	date: string
	marked: number
	total: number
	rows: SheetRow[]
}

export interface AttendanceCorrection {
	id: number
	attendance_record_id: number
	student_id: number | null
	date: string | null
	old_status: string
	new_status: string
	reason: string
	corrected_by_id: number | null
	corrected_by_name: string | null
	corrected_at: string
}

export interface ClassroomAssignment {
	id: number
	section_id: number
	section_name: string | null
	subject_id: number | null
	subject_code: string | null
	title: string
	description: string | null
	due_date: string
	max_marks: number
	status: AssignmentStatus
	late_policy: "allow" | "reject"
	late_until: string | null
	published_at: string | null
	closed_at: string | null
	archived_at: string | null
	created_by_id: number | null
	created_at: string
	updated_at: string | null
	accepting_submissions: boolean
	roster: number
	submitted: number
	late: number
	graded: number
	awaiting_grading: number
}

export interface Attachment {
	id: number
	revision_no: number
	filename: string
	content_type: string
	size_bytes: number
	created_at: string
}

export interface SubmissionRow {
	student_id: number
	full_name: string
	in_section: boolean
	state: SubmissionState
	submission_id: number | null
	submitted_at: string | null
	is_late: boolean | null
	revision_no: number | null
	marks: number | null
	feedback: string | null
	graded_at: string | null
	resubmission_allowed: boolean
	has_text: boolean
	link: string | null
	attachment: Attachment | null
}

export interface Revision {
	revision_no: number
	content: string | null
	link: string | null
	status: string
	submitted_at: string | null
	is_late: boolean | null
	marks: number | null
	feedback: string | null
	graded_at: string | null
	archived_at: string
}

export interface GradeEvent {
	id: number
	revision_no: number
	kind: "grade" | "regrade" | "correction"
	old_marks: number | null
	new_marks: number
	old_feedback: string | null
	new_feedback: string | null
	reason: string | null
	actor_id: number | null
	actor_name: string | null
	created_at: string
}

export interface SubmissionDetail {
	id: number
	assignment_id: number
	student_id: number
	student_name: string | null
	content: string | null
	link: string | null
	status: "submitted" | "graded"
	marks: number | null
	feedback: string | null
	submitted_at: string
	graded_at: string | null
	graded_by_id: number | null
	is_late: boolean | null
	revision_no: number
	resubmission_allowed: boolean
	max_marks: number
	attachments: Attachment[]
	revisions: Revision[]
	grade_events: GradeEvent[]
}

export interface MySubmission {
	id: number
	status: string
	content: string | null
	link: string | null
	submitted_at: string
	is_late: boolean | null
	revision_no: number
	resubmission_allowed: boolean
	marks: number | null
	feedback: string | null
	graded_at: string | null
	attachment: Attachment | null
}

export interface MyAssignment {
	id: number
	title: string
	description: string | null
	subject_id: number | null
	due_date: string
	max_marks: number
	status: string
	late_policy: string
	late_until: string | null
	accepting_submissions: boolean
	would_be_late: boolean
	closed_reason: string | null
	can_submit: boolean
	submission: MySubmission | null
	revisions: Revision[]
}

export interface ClassroomResult {
	id: number
	student_id: number
	subject_id: number
	marks_obtained: number
	max_marks: number
	grade_point: number
	status: "draft" | "published"
	published_at: string | null
	updated_at: string | null
}

export interface ResultRow {
	student_id: number
	full_name: string
	result: ClassroomResult | null
}

export interface ResultEvent {
	id: number
	kind: "draft_save" | "publish" | "correction"
	old_marks: number | null
	new_marks: number | null
	old_max_marks: number | null
	new_max_marks: number | null
	reason: string | null
	actor_id: number | null
	actor_name: string | null
	created_at: string
}

export interface SectionAnnouncement {
	id: number
	section_id: number | null
	section_name: string | null
	title: string
	body: string
	status: "draft" | "published" | "archived"
	author_id: number | null
	author_name: string | null
	created_at: string
	updated_at: string | null
	published_at: string | null
	archived_at: string | null
}

export interface AttendanceReportRow {
	student_id: number
	full_name: string
	total: number
	present: number
	late: number
	absent: number
	percentage: number
}

export interface AssignmentReportRow {
	assignment_id: number
	title: string
	status: string
	due_date: string
	roster: number
	submitted: number
	late: number
	graded: number
	awaiting_grading: number
	not_submitted: number
}

export interface GradingQueueRow {
	submission_id: number
	assignment_id: number
	assignment_title: string
	section_id: number
	student_id: number
	student_name: string | null
	submitted_at: string
	is_late: boolean | null
	revision_no: number
}

export interface ResultsReport {
	subject_id: number
	section_id: number
	roster: number
	draft: number
	published: number
	missing: number
	average_percentage: number | null
	pass_count: number
}

export interface DownloadLink {
	download_url: string
	expires_in: number
}
