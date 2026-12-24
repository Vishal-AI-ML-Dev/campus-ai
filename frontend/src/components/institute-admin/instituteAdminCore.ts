/**
 * CA-04 Institute Control Center - pure helpers (no React, no "@/" aliases, so
 * `npm run test:unit` can import this file directly).
 *
 * Build flag NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED (default OFF) only decides
 * whether the UI is shown; the backend flag INSTITUTE_ADMIN_ENABLED decides
 * what the API serves (every /institute-admin route is a 404 while it is off).
 */

export const INSTITUTE_ADMIN_PATH = "/dashboard/institute-admin"
export const API = "/institute-admin"

/** True only when the build flag is exactly "true". */
export function instituteAdminEnabled(
	value: string | undefined = process.env.NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED,
): boolean {
	return value === "true"
}

export const TABS = [
	{ id: "overview", label: "Overview & reports" },
	{ id: "users", label: "Users" },
	{ id: "profile", label: "Institute profile" },
	{ id: "calendar", label: "Academic calendar" },
	{ id: "structure", label: "Departments, sections & batches" },
	{ id: "subjects", label: "Subjects" },
	{ id: "faculty", label: "Faculty assignments" },
	{ id: "students", label: "Promotion & graduation" },
	{ id: "exports", label: "Exports" },
] as const

export type TabId = (typeof TABS)[number]["id"]

export function isTabId(value: string | null | undefined): value is TabId {
	return TABS.some((t) => t.id === value)
}

/** Build a query string from defined, non-empty values only. */
export function query(params: Record<string, string | number | boolean | null | undefined>): string {
	const qs = new URLSearchParams()
	for (const [key, value] of Object.entries(params)) {
		if (value === undefined || value === null || value === "") continue
		qs.set(key, String(value))
	}
	const s = qs.toString()
	return s ? `?${s}` : ""
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

/** Problem with a start/end date pair (ISO yyyy-mm-dd), or null. */
export function dateRangeProblem(start: string, end: string): string | null {
	if (!ISO_DATE.test(start) || !ISO_DATE.test(end)) return "Enter both dates."
	if (end <= start) return "The end date must be after the start date."
	return null
}

/** Problem with a term's dates inside its academic year, or null. */
export function termRangeProblem(
	start: string,
	end: string,
	year: { start_date: string; end_date: string } | null,
): string | null {
	const basic = dateRangeProblem(start, end)
	if (basic) return basic
	if (!year) return "Choose an academic year."
	if (start < year.start_date || end > year.end_date) {
		return `Term dates must lie within ${year.start_date} to ${year.end_date}.`
	}
	return null
}

/** True when two inclusive ISO date ranges overlap. */
export function rangesOverlap(aStart: string, aEnd: string, bStart: string, bEnd: string): boolean {
	return aStart <= bEnd && bStart <= aEnd
}

export function expectedGraduationYear(admissionYear: number, programYears: number): number {
	return admissionYear + programYears
}

export type ExportKind = "students" | "staff" | "structure" | "subjects" | "faculty" | "enrollments"
export const EXPORT_KINDS: { id: ExportKind; label: string; personal: boolean }[] = [
	{ id: "students", label: "Students (current status)", personal: true },
	{ id: "enrollments", label: "Enrolment history", personal: true },
	{ id: "staff", label: "Staff", personal: true },
	{ id: "faculty", label: "Faculty assignments", personal: true },
	{ id: "structure", label: "Departments & sections", personal: false },
	{ id: "subjects", label: "Subjects", personal: false },
]

export type ExportFilters = {
	department_id?: number | null
	section_id?: number | null
	batch_id?: number | null
	academic_year_id?: number | null
	include_email?: boolean
}

/** API path for an export download; emails are only included when asked. */
export function exportPath(kind: ExportKind, format: "csv" | "xlsx", f: ExportFilters = {}): string {
	return `${API}/exports/${kind}${query({
		format,
		department_id: f.department_id,
		section_id: f.section_id,
		batch_id: f.batch_id,
		academic_year_id: f.academic_year_id,
		include_email: f.include_email ? true : undefined,
	})}`
}

/** Readable account status (pending sign-ups are not "disabled"). */
export function accountStatusLabel(u: { is_active: boolean; approval_pending: boolean }): string {
	if (u.approval_pending) return "Pending approval"
	return u.is_active ? "Active" : "Inactive"
}

/** Problem with a profile-correction form, or null. */
export function profileCorrectionProblem(fullName: string, email: string): string | null {
	if (!fullName.trim()) return "Name is required."
	const e = email.trim()
	if (!e) return "Email is required."
	if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e)) return "Enter a valid email address."
	return null
}

export type ProgressionPreview = {
	eligible: { student_id: number }[]
	ineligible: { student_id: number; reason?: string | null }[]
}

/** A bulk operation may be confirmed only after a clean preview. */
export function canConfirmProgression(preview: ProgressionPreview | null): boolean {
	return Boolean(preview && preview.eligible.length > 0 && preview.ineligible.length === 0)
}
