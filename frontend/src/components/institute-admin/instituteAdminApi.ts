// CA-04 Institute Control Center - typed API types (mirror
// backend/app/schemas/institute_admin.py). All calls go through `api` from
// @/lib/api (cookie auth, refresh-on-401, request ids).

export type Role = "student" | "teacher" | "tpo" | "admin" | "recruiter"

export type AdminUserRow = {
	id: number
	email: string
	full_name: string
	role: Role
	is_active: boolean
	approval_pending: boolean
	section_id: number | null
}

export type InstituteProfile = {
	tenant_id: number
	name: string
	slug: string
	is_active: boolean
	short_name: string | null
	institute_code: string | null
	affiliation: string | null
	established_year: number | null
	contact_email: string | null
	contact_phone: string | null
	website: string | null
	address_line: string | null
	city: string | null
	state: string | null
	postal_code: string | null
	country: string | null
	default_program_years: number
	academic_year_start_month: number
	updated_at: string | null
}

export type YearStatus = "planned" | "active" | "closed"

export type AcademicYear = {
	id: number
	name: string
	start_date: string
	end_date: string
	status: YearStatus
	is_current: boolean
	term_count: number
	enrollment_count: number
}

export type AcademicTerm = {
	id: number
	academic_year_id: number
	name: string
	term_number: number
	start_date: string
	end_date: string
	status: YearStatus
}

export type Batch = {
	id: number
	department_id: number
	department_code: string
	name: string
	program: string
	admission_year: number
	program_years: number
	expected_graduation_year: number
	status: "active" | "graduated" | "archived"
	active_students: number
	graduated_students: number
}

export type DepartmentRow = {
	id: number
	name: string
	code: string
	archived_at: string | null
	section_count: number
	subject_count: number
	batch_count: number
	student_count: number
}

export type SectionRow = {
	id: number
	name: string
	year: number | null
	department_id: number
	batch_id: number | null
	academic_year_id: number | null
	archived_at: string | null
	student_count: number
}

export type SubjectRow = {
	id: number
	name: string
	code: string
	credits: number
	semester: number
	department_id: number
	archived_at: string | null
	result_count: number
}

export type SubjectAssignment = {
	id: number
	teacher_id: number
	teacher_name: string
	teacher_active: boolean
	subject_id: number
	subject_code: string
	subject_name: string
	section_id: number | null
	section_name: string | null
	academic_term_id: number | null
	academic_term_name: string | null
	created_at: string
}

export type SectionAssignment = {
	id: number
	teacher_id: number
	teacher_name: string
	teacher_active: boolean
	section_id: number
	section_name: string
	department_id: number
	academic_term_id: number | null
	academic_term_name: string | null
	is_class_teacher: boolean
	created_at: string
}

export type Enrollment = {
	id: number
	student_id: number
	batch_id: number
	batch_name: string
	academic_year_id: number
	academic_year_name: string
	academic_term_id: number | null
	academic_term_name: string | null
	section_id: number | null
	section_name: string | null
	year_of_study: number
	semester_number: number | null
	status: "active" | "promoted" | "graduated"
	started_on: string | null
	ended_on: string | null
	graduated_on: string | null
	completion_note: string | null
	created_at: string
}

export type StudentRow = {
	id: number
	full_name: string
	email: string
	is_active: boolean
	approval_pending: boolean
	section_id: number | null
	section_name: string | null
	department_id: number | null
	department_code: string | null
	enrollment: Enrollment | null
}

export type ProgressionStudent = {
	student_id: number
	full_name: string | null
	reason: string | null
	from_year_of_study: number | null
	to_year_of_study: number | null
}

export type ProgressionResult = {
	kind: "enrollment" | "promotion" | "graduation"
	dry_run: boolean
	eligible: ProgressionStudent[]
	ineligible: ProgressionStudent[]
	processed_count: number
	run_id: number | null
}

export type ProgressionRun = {
	id: number
	kind: "promotion" | "graduation"
	batch_id: number
	batch_name: string
	from_academic_year_name: string
	to_academic_year_name: string | null
	student_count: number
	effective_date: string
	note: string | null
	performed_by_email: string | null
	created_at: string
}

export type InstituteReport = {
	generated_at: string
	students: Record<string, number>
	staff: Record<string, number>
	departments: {
		id: number
		code: string
		name: string
		archived: boolean
		sections: number
		subjects: number
		batches: number
		students: number
		teachers_assigned: number
	}[]
	batches: {
		id: number
		name: string
		department_code: string
		admission_year: number
		program_years: number
		status: string
		sections: number
		active_students: number
		graduated_students: number
	}[]
	sections: {
		id: number
		name: string
		department_code: string
		batch_name: string | null
		academic_year_name: string | null
		archived: boolean
		students: number
		faculty: number
		class_teacher: string | null
	}[]
	sections_truncated: boolean
	academic_years: {
		id: number
		name: string
		status: string
		is_current: boolean
		terms: number
		active_enrollments: number
		promoted: number
		graduated: number
	}[]
	faculty: {
		teacher_id: number
		name: string
		is_active: boolean
		subjects: number
		sections: number
		class_teacher_of: number
	}[]
}
