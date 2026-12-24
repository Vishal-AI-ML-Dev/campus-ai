// CA-10 response types (mirror backend/app/schemas/oversight.py).

export type Summary = {
	students: number
	avg_attendance_pct: number | null
	students_with_attendance: number
	below_threshold: number
	avg_cgpa: number | null
	students_with_results: number
	avg_submission_rate: number | null
	risk_high: number
	risk_medium: number
	risk_low: number
	at_risk: number
}

export type PlacementBlock = { placed_students: number; placement_rate: number | null }

export type DepartmentRow = Summary &
	PlacementBlock & { department_id: number; name: string; code: string; archived: boolean; sections: number }

export type SectionRow = Summary & { section_id: number; name: string; year: number | null }

export type Queues = {
	leave_pending: number
	verifications_pending: number
	doubts_open: number
	signups_pending: number | null
}

export type PrincipalDashboard = {
	generated_at: string
	scope: { role: string; institute_wide: boolean }
	totals: { students: number; teachers: number; departments: number; sections: number }
	academics: Summary
	placement: PlacementBlock
	departments: DepartmentRow[]
	no_section: Summary
	queues: Queues
	definitions: Record<string, string>
}

export type AtRisk = {
	student_id: number
	student_name: string
	section_name: string | null
	risk_score: number
	band: string
	reasons: string[]
}

export type DepartmentDashboard = {
	generated_at: string
	scope: { role: string; institute_wide: boolean }
	department: { id: number; name: string; code: string; archived: boolean }
	academics: Summary
	placement: PlacementBlock
	sections: SectionRow[]
	top_at_risk: AtRisk[]
	queues: Queues
	definitions: Record<string, string>
}

export type Report = {
	kind: string
	group: string
	filters: string[]
	header: string[]
	rows: (string | number | boolean | null)[][]
	total: number
	definitions: Record<string, string>
}

export type AuditEntry = {
	id: number
	actor_id: number | null
	actor_email: string | null
	action: string
	target_type: string | null
	target_id: string | null
	summary: string
	created_at: string
}

export type PrincipalGrant = { id: number; user_id: number; user_name: string; user_email: string; created_at: string }
export type DepartmentGrant = PrincipalGrant & { department_id: number; department_name: string }
export type Grants = { principals: PrincipalGrant[]; departments: DepartmentGrant[] }

export type SectionOption = { id: number; name: string; year: number | null; department_id: number }
export type TeacherOption = { id: number; full_name: string; email: string; role: string; is_active: boolean }
