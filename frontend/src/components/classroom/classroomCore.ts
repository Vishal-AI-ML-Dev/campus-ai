/**
 * CA-05 Teaching & Classroom Management - pure helpers (no React, no "@/"
 * aliases, so `npm run test:unit` can import this file directly).
 *
 * Build flag NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED (default OFF) only decides
 * whether the UI is shown. The backend decides what is served:
 * TEACHING_CLASSROOM_ENABLED + TEACHING_CLASSROOM_TENANT_IDS (every /classroom
 * route is a 404 while the feature is off for the institute). Every rule shown
 * here is enforced again by the server; these helpers only give early feedback.
 */

export const CLASSROOM_PATH = "/dashboard/classroom"
export const API = "/classroom"
export const PAGE_SIZE = 50

/** True only when the build flag is exactly "true". */
export function classroomEnabled(
	value: string | undefined = process.env.NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED,
): boolean {
	return value === "true"
}

export const TABS = [
	{ id: "today", label: "Today" },
	{ id: "attendance", label: "Attendance" },
	{ id: "assignments", label: "Assignments & grading" },
	{ id: "results", label: "Results" },
	{ id: "announcements", label: "Announcements" },
	{ id: "reports", label: "Reports" },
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

/** Local calendar date as yyyy-mm-dd (the teacher's "today"). */
export function localDateISO(d: Date = new Date()): string {
	const p = (n: number) => String(n).padStart(2, "0")
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** Weekday with Monday = 0 (the timetable convention). */
export function weekdayMon0(d: Date = new Date()): number {
	return (d.getDay() + 6) % 7
}

/** `<input type="datetime-local">` value -> ISO string with the local offset. */
export function localInputToISO(value: string): string | null {
	if (!value) return null
	const d = new Date(value)
	return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

/** ISO timestamp -> `<input type="datetime-local">` value in local time. */
export function isoToLocalInput(iso: string | null | undefined): string {
	if (!iso) return ""
	const d = new Date(iso)
	if (Number.isNaN(d.getTime())) return ""
	const p = (n: number) => String(n).padStart(2, "0")
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

/** Problem with an assignment deadline (client-side mirror of the server rules). */
export function deadlineProblem(
	dueISO: string | null,
	latePolicy: "allow" | "reject",
	lateUntilISO: string | null,
	now: Date = new Date(),
	requireFuture = true,
): string | null {
	if (!dueISO) return "Choose a due date."
	const due = new Date(dueISO)
	if (Number.isNaN(due.getTime())) return "Choose a valid due date."
	if (requireFuture && due.getTime() <= now.getTime()) return "The due date must be in the future."
	if (lateUntilISO) {
		if (latePolicy !== "allow") return "A late window only applies when late work is allowed."
		if (new Date(lateUntilISO).getTime() <= due.getTime()) return "The late window must end after the due date."
	}
	return null
}

/** Problem with marks for a given maximum, or null. */
export function marksProblem(marks: string, max: number): string | null {
	if (marks.trim() === "") return "Enter marks."
	const n = Number(marks)
	if (!Number.isFinite(n)) return "Marks must be a number."
	if (n < 0) return "Marks cannot be negative."
	if (n > max) return `Marks cannot exceed ${max}.`
	return null
}

/** A correction reason is required (3-500 characters). */
export function reasonProblem(reason: string): string | null {
	const r = reason.trim()
	if (r.length < 3) return "Give a reason (at least 3 characters)."
	if (r.length > 500) return "Keep the reason under 500 characters."
	return null
}

export const ATTACHMENT_EXTENSIONS = [".pdf", ".docx", ".pptx", ".xlsx", ".zip", ".txt", ".png", ".jpg", ".jpeg"]
export const ATTACHMENT_MAX_MB = 10

/** Early check of a picked file (the server validates type, signature and size). */
export function fileProblem(name: string, sizeBytes: number, maxMb: number = ATTACHMENT_MAX_MB): string | null {
	const dot = name.lastIndexOf(".")
	const ext = dot >= 0 ? name.slice(dot).toLowerCase() : ""
	if (!ATTACHMENT_EXTENSIONS.includes(ext)) return `File type not allowed. Allowed: ${ATTACHMENT_EXTENSIONS.join(", ")}`
	if (sizeBytes <= 0) return "The file is empty."
	if (sizeBytes > maxMb * 1024 * 1024) return `The file is larger than ${maxMb} MB.`
	return null
}

/** Only http(s) links are rendered as links (older rows may hold anything). */
export function safeHref(link: string | null | undefined): string | null {
	if (!link) return null
	const t = link.trim()
	return /^https?:\/\//i.test(t) ? t : null
}

export type SubmissionState = "pending" | "submitted" | "late" | "graded"

export function submissionStateLabel(state: SubmissionState): string {
	return { pending: "Not submitted", submitted: "Submitted", late: "Submitted late", graded: "Graded" }[state]
}

export function stateTone(state: SubmissionState): "slate" | "indigo" | "amber" | "green" {
	return ({ pending: "slate", submitted: "indigo", late: "amber", graded: "green" } as const)[state]
}

export type AssignmentStatus = "draft" | "published" | "closed" | "archived"

/** Lifecycle actions the UI offers for a status (the server re-checks). */
export function assignmentActions(status: AssignmentStatus, hasSubmissions: boolean): string[] {
	switch (status) {
		case "draft":
			return ["edit", "publish", "archive", ...(hasSubmissions ? [] : ["delete"])]
		case "published":
			return ["edit", "close", "archive", ...(hasSubmissions ? [] : ["delete"])]
		case "closed":
			return ["edit", "reopen", "archive", ...(hasSubmissions ? [] : ["delete"])]
		default:
			return []
	}
}

export function statusTone(status: string): "slate" | "green" | "amber" | "red" | "indigo" {
	if (status === "published") return "green"
	if (status === "draft") return "amber"
	if (status === "closed") return "indigo"
	if (status === "archived") return "slate"
	return "slate"
}

export function percent(part: number, whole: number): string {
	if (!whole) return "-"
	return `${Math.round((part / whole) * 100)}%`
}

/** Page window helper for X-Total-Count pagination. */
export function pageInfo(offset: number, limit: number, total: number): { from: number; to: number; hasPrev: boolean; hasNext: boolean } {
	const from = total === 0 ? 0 : offset + 1
	const to = Math.min(offset + limit, total)
	return { from, to, hasPrev: offset > 0, hasNext: offset + limit < total }
}
