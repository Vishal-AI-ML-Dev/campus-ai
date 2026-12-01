// CA-07 response types (mirror backend/app/schemas/placement_recruitment.py).

export type Company = {
	id: number
	company_name: string
	website: string | null
	about: string | null
	industry: string | null
	headquarters: string | null
	contact_name: string | null
	contact_email: string | null
	contact_phone: string | null
	verification_status: "pending" | "verified" | "rejected"
	verification_note: string | null
	verified_at: string | null
	verified_by_name: string | null
	is_active: boolean
	status_note: string | null
	portal_status: string
	portal_accounts: number
	recruiter_count: number
	drive_count: number
	created_at: string
}

export type CompanyDetail = Company & {
	drives: { drive_id: number; role_title: string; lifecycle: string; created_at: string; applications: number; selected: number; offers_accepted: number }[]
	portal_logins: { user_id: number; full_name: string; email: string; title: string | null; is_active: boolean }[]
	placed_students: number
}

export type HistoryEvent = {
	id: number
	entity_type: string
	entity_id: number
	action: string
	from_value: string | null
	to_value: string | null
	details: Record<string, unknown> | null
	note: string | null
	actor_name: string | null
	actor_role: string | null
	created_at: string
}

export type RecruiterRecord = {
	id: number
	company_id: number
	company_name: string
	full_name: string
	email: string
	phone: string | null
	designation: string | null
	is_active: boolean
	has_login: boolean
	login_active: boolean | null
	pending_invite: boolean
	created_at: string
}

export type DriveSettings = {
	drive_id: number
	configured: boolean
	lifecycle: string
	is_open: boolean
	applications_open_at: string | null
	applications_close_at: string | null
	academic_year: string | null
	graduation_years: number[]
	department_ids: number[]
	min_tenth_percent: number | null
	min_twelfth_percent: number | null
	max_active_backlogs: number | null
	exclude_placed: boolean
}

export type DriveCounts = {
	applications: number
	applied: number
	shortlisted: number
	selected: number
	rejected: number
	withdrawn: number
	in_interview: number
	offers_extended: number
	offers_accepted: number
}

export type RecruitmentDrive = {
	id: number
	company_id: number | null
	company_name: string
	company_verified: boolean
	company_active: boolean
	role_title: string
	description: string | null
	location: string | null
	package_lpa: number | null
	ctc_details: string | null
	employment_type: string
	drive_date: string | null
	vacancies: number | null
	selection_process: string | null
	min_cgpa: number
	min_attendance: number
	min_verified_projects: number
	required_skills: string | null
	require_active_enrollment: boolean
	cancel_reason: string | null
	settings: DriveSettings
	has_details: boolean
	counts: DriveCounts
	rounds: number
	created_at: string
}

export type Round = {
	id: number
	drive_id: number
	sequence: number
	name: string
	round_type: string
	description: string | null
	status: string
	results_published_at: string | null
	candidates: number
	scheduled: number
	passed: number
	failed: number
	pending: number
	created_at: string
}

export type Candidate = {
	id: number
	round_id: number
	application_id: number
	student_id: number
	student_name: string
	department_name: string | null
	application_status: string
	schedule_status: string
	scheduled_start: string | null
	scheduled_end: string | null
	mode: "online" | "offline" | null
	venue: string | null
	meeting_url: string | null
	instructions: string | null
	interviewer_names: string | null
	attendance: string
	outcome: string
	score: number | null
	feedback: string | null
	student_remark: string | null
	result_status: string
	published_at: string | null
	version: number
}

export type ItemResult = { id: number; ok: boolean; detail: string | null }

export type Applicant = {
	application_id: number
	student_id: number
	full_name: string
	roll_number: string | null
	department_name: string | null
	graduation_year: number | null
	status: string
	eligible: boolean
	failed_criteria: string[]
	placed: boolean
	note: string | null
	offer_status: string | null
	applied_at: string
}

export type ApplicationDetail = {
	application_id: number
	drive_id: number
	student_id: number
	student_name: string
	department_name: string | null
	status: string
	stage: string
	note: string | null
	created_at: string
	decided_at: string | null
	snapshot: { eligible: boolean; reasons: { criterion: string; passed: boolean; detail: string }[]; metrics: Record<string, unknown>; captured_at: string } | null
	history: { from_status: string | null; to_status: string; actor_role: string | null; note: string | null; created_at: string }[]
	rounds: { round_id: number; round_name: string; sequence: number; schedule_status: string; scheduled_start: string | null; attendance: string; outcome: string; result_status: string }[]
	offer: Offer | null
}

export type Offer = {
	id: number
	application_id: number
	drive_id: number
	company_id: number
	company_name: string
	student_id: number
	student_name: string
	role_title: string
	package_lpa: number | null
	location: string | null
	joining_date: string | null
	expires_on: string | null
	status: string
	days_left: number | null
	can_respond: boolean
	note: string | null
	student_response_note: string | null
	issued_at: string
	responded_at: string | null
	placement_record_id: number | null
	timezone: string
	deadline_at: string | null
	has_other_accepted_offer: boolean
	upgrade_approved: boolean
	revocation_requested: boolean
}

export type PlacementRecord = {
	id: number
	offer_id: number
	application_id: number
	drive_id: number
	company_id: number
	company_name: string
	student_id: number
	student_name: string
	role_title: string
	location: string | null
	joining_date: string | null
	placed_on: string
	department_id: number | null
	department_name: string | null
	graduation_year: number | null
	status: string
	updated_at: string
	/** Only for TPO/admin: HOD / principal responses omit package, notes and version. */
	package_lpa?: number | null
	notes?: string | null
	version?: number
}

export type StudentRound = {
	candidate_id: number
	round_id: number
	round_name: string
	round_type: string
	sequence: number
	round_status: string
	schedule_status: string
	scheduled_start: string | null
	scheduled_end: string | null
	mode: "online" | "offline" | null
	venue: string | null
	meeting_url: string | null
	instructions: string | null
	attendance: string
	result: string | null
	remark: string | null
}

export type Journey = {
	applications: {
		application_id: number
		drive_id: number
		company_name: string
		role_title: string
		status: string
		stage: string
		applied_at: string
		rounds: StudentRound[]
		offer: Offer | null
	}[]
	offers: Offer[]
	placements: PlacementRecord[]
	upcoming_interviews: StudentRound[]
	placed: boolean
}

export type Report = {
	scope: {
		department_ids: number[] | null
		graduation_year: number | null
		company_id: number | null
		institute_wide: boolean
		viewer: "manager" | "principal" | "hod"
		packages_visible: boolean
		package_min_group: number | null
	}
	definitions: Record<string, string>
	totals: Record<string, number | null>
	packages: { students_with_package: number; highest: number | null; lowest: number | null; average: number | null; median: number | null; suppressed: boolean }
	by_department: { department_id: number | null; department_name: string; registered: number; placed: number; placement_percent: number | null; highest_package: number | null; average_package: number | null; package_suppressed: boolean }[]
	by_company: { company_id: number | null; company_name: string; drives: number; applications: number; selected: number; offers_accepted: number; placed_students: number }[]
	by_batch: { graduation_year: number | null; registered: number; placed: number; placement_percent: number | null }[]
	by_drive: { drive_id: number; company_name: string; role_title: string; applications: number; shortlisted: number; selected: number; offers_accepted: number; conversion_percent: number | null }[]
	offers_by_status: Record<string, number>
}

export type Options = {
	departments: { id: number; name: string }[]
	companies: { id: number; name: string; verification_status: string; is_active: boolean }[]
	teachers: { id: number; name: string; email: string }[]
}

export type PrincipalViewer = { id: number; user_id: number; user_name: string; user_email: string; created_at: string }

export type InstituteSettings = { timezone: string; default_timezone: string }

export type Viewer = { id: number; user_id: number; user_name: string; user_email: string; department_id: number; department_name: string; created_at: string }

export type NotificationLogRow = { id: number; event_type: string; user_id: number; user_name: string; channel: string; status: string; created_at: string }
