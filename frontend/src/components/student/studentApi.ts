// CA-06 Student hub - response types of the /student API (backend
// app/schemas/student_experience.py and app/services/student_experience.py).

export type EditableProfile = {
	phone: string | null
	headline: string | null
	bio: string | null
	location: string | null
	linkedin_url: string | null
	github_url: string | null
	portfolio_url: string | null
	updated_at: string | null
}

export type StudentProfile = {
	full_name: string
	email: string
	editable: EditableProfile
	placement_record: {
		recorded: boolean
		roll_number: string | null
		graduation_year: number | null
		tenth_percent: number | null
		twelfth_percent: number | null
		diploma_percent: number | null
		active_backlogs: number | null
		placement_status: string | null
	}
	managed_by_institute: string[]
}

export type AcademicProfile = {
	institute: string
	institute_code: string | null
	department: { id: number; name: string } | null
	section: { id: number; name: string } | null
	section_year: number | null
	batch: {
		id: number
		name: string
		program: string | null
		admission_year: number
		program_years: number
		status: string
	} | null
	current_academic_year: string | null
	enrollment: {
		academic_year: string | null
		academic_term: string | null
		year_of_study: number
		semester_number: number | null
		status: string
		started_on: string | null
	} | null
	academic_status: string
	subjects: { id: number; name: string; code: string; credits: number; semester: number }[]
	subjects_basis: string | null
	unavailable: string[]
}

export type StudentAssignment = {
	id: number
	title: string
	description: string | null
	subject_id: number | null
	subject_name: string | null
	due_date: string
	max_marks: number
	assignment_status: string
	late_policy: string
	late_until: string | null
	state: string
	state_label: string
	accepting: boolean
	submitted_at: string | null
	is_late: boolean | null
	revision_no: number | null
	marks: number | null
	feedback: string | null
	graded_at: string | null
	resubmission_allowed: boolean
}

export type StudentGrade = {
	submission_id: number
	assignment_id: number
	assignment_title: string
	subject_name: string | null
	marks: number
	max_marks: number
	percentage: number
	feedback: string | null
	graded_at: string | null
	submitted_at: string | null
	is_late: boolean | null
	revision_no: number
	corrected: boolean
	history: { kind: string; revision_no: number; old_marks: number | null; new_marks: number; reason: string | null; at: string }[]
	earlier_versions: {
		revision_no: number
		submitted_at: string | null
		is_late: boolean | null
		marks: number | null
		feedback: string | null
		graded_at: string | null
	}[]
}

export type Reminder = {
	key: string
	kind: string
	severity: string
	title: string
	detail: string | null
	due_at: string | null
	link: string | null
}

export type StudentNotification = {
	id: number
	type: string
	category: string
	title: string
	body: string | null
	link: string | null
	is_read: boolean
	created_at: string
}

export type AttendanceOverview = {
	total: number
	present: number
	late: number
	absent: number
	excused: number
	percentage: number | null
	raw_percentage: number | null
	threshold: number
	subject_wise_available: boolean
	subject_wise_note: string
	monthly: { month: string; present: number; late: number; absent: number; excused: number; percentage: number | null }[]
}

export type AttendanceDay = { id: number; date: string; status: string; condoned: boolean; section_name: string | null }

export type Progress = {
	cgpa: number | null
	total_credits: number
	published_subjects: number
	semesters: {
		semester: number
		sgpa: number
		credits: number
		results: {
			subject_id: number
			subject_name: string
			subject_code: string
			credits: number
			marks_obtained: number
			max_marks: number
			percentage: number
			grade_point: number
			published_at: string | null
		}[]
	}[]
	note: string
}

export type PortfolioItem = {
	kind: "skill" | "project" | "activity" | "internship"
	id: number
	title: string
	subtitle: string | null
	description: string | null
	evidence_url: string | null
	status: string
	verified: boolean
	reviewed_at: string | null
	reviewer_name: string | null
	review_note: string | null
	editable: boolean
	start_date: string | null
	end_date: string | null
	created_at: string | null
	fields: Record<string, string | boolean | null>
}

export type PortfolioCounts = { verified: number; pending: number; flagged: number }

export type Portfolio = {
	skills: PortfolioItem[]
	projects: PortfolioItem[]
	activities: PortfolioItem[]
	internships: PortfolioItem[]
	counts: Record<"skills" | "projects" | "activities" | "internships", PortfolioCounts>
	academic: { cgpa: number | null; published_subjects: number; total_credits: number; attendance_percentage: number | null }
	completion: { checks: Record<string, boolean>; done: number; total: number }
}

export type OfferBrief = {
	id: number
	role_title: string
	company_name: string
	package_lpa: number | null
	location: string | null
	joining_date: string | null
	expires_on: string | null
	status: string
	expired: boolean
	responded_at: string | null
	student_response_note: string | null
	created_at: string
}

export type PlacementTracker = {
	placement_status: string | null
	applications: {
		id: number
		drive_id: number
		company_name: string
		role_title: string
		package_lpa: number | null
		location: string | null
		status: string
		note: string | null
		applied_at: string
		decided_at: string | null
		history: { from_status: string | null; to_status: string; actor_role: string | null; note: string | null; at: string }[]
		offer: OfferBrief | null
	}[]
	offers: OfferBrief[]
	final_placement: OfferBrief | null
	counts: Record<string, number>
	interview_schedule_available: boolean
	interview_schedule_note: string
}

export type Dashboard = {
	generated_at: string
	academic: {
		department: string | null
		section: string | null
		semester: number | null
		academic_status: string
		subjects: number
		cgpa: number | null
		published_subjects: number
	}
	attendance: { total: number; present: number; late: number; absent: number; excused: number; percentage: number | null; threshold: number }
	assignments: { counts: Record<string, number>; upcoming: StudentAssignment[] }
	recent_grades: StudentGrade[]
	reminders: Reminder[]
	announcements: { id: number; title: string; body: string; created_at: string; section_only: boolean }[]
	notifications: { unread: number; latest_unread: StudentNotification[] }
	leave: {
		pending: number
		approved: number
		rejected: number
		latest: { id: number; title: string; type: string; status: string; start_date: string; end_date: string } | null
	}
	placement: {
		status: string | null
		counts: Record<string, number>
		applications: number
		open_offers: number
		final_placement: OfferBrief | null
	}
	portfolio: { counts: Portfolio["counts"]; completion: Portfolio["completion"] }
}

export type StudentMaterial = {
	id: number
	title: string
	description: string | null
	content: string | null
	category: string
	subject_id: number | null
	subject_name: string | null
	link: string | null
	link_kind: "url" | "file" | null
	uploaded_by: string | null
	created_at: string
}

export type LeaveRequest = {
	id: number
	request_type: string
	category: string
	title: string
	reason: string | null
	start_date: string
	end_date: string
	status: string
	reviewer_name: string | null
	review_note: string | null
	reviewed_at: string | null
	days: number
	created_at: string
}

export type LeaveEvent = { kind: string; at: string | null; by: string | null; note: string | null }

export type ResumeCheck = {
	ready: boolean
	warnings: string[]
	verified_counts: Record<string, number>
	unverified_counts: Record<string, number>
}

export type ExportCategory = { key: string; label: string; rows: number; available: boolean; note: string | null }
