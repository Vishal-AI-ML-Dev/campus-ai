/**
 * CA-06 Student Experience & Lifecycle - pure helpers (no React, no "@/"
 * aliases, so `npm run test:unit` can import this file directly).
 *
 * Build flag NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED (default OFF) only decides
 * whether the UI is shown. The backend decides what is served:
 * STUDENT_EXPERIENCE_ENABLED + STUDENT_EXPERIENCE_TENANT_IDS (every /student
 * route is a 404 while the feature is off for the institute). Every rule shown
 * here is enforced again by the server; these helpers only give early feedback.
 */

export const STUDENT_PATH = "/dashboard/student"
export const API = "/student"
export const PAGE_SIZE = 20

/** True only when the build flag is exactly "true". */
export function studentExperienceEnabled(
	value: string | undefined = process.env.NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED,
): boolean {
	return value === "true"
}

export const TABS = [
	{ id: "home", label: "Home" },
	{ id: "profile", label: "Profile" },
	{ id: "academics", label: "Academics" },
	{ id: "attendance", label: "Attendance" },
	{ id: "assignments", label: "Assignments" },
	{ id: "grades", label: "Grades" },
	{ id: "materials", label: "Materials" },
	{ id: "notifications", label: "Notifications" },
	{ id: "leave", label: "Leave & OD" },
	{ id: "portfolio", label: "Portfolio" },
	{ id: "placement", label: "Placement" },
	{ id: "export", label: "Résumé & export" },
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

export function pageInfo(offset: number, limit: number, total: number) {
	const from = total === 0 ? 0 : offset + 1
	const to = Math.min(offset + limit, total)
	return { from, to, hasPrev: offset > 0, hasNext: offset + limit < total }
}

export const ASSIGNMENT_BUCKETS = [
	{ id: "pending", label: "To do" },
	{ id: "submitted", label: "Submitted" },
	{ id: "late", label: "Late" },
	{ id: "graded", label: "Graded" },
	{ id: "closed", label: "Closed" },
	{ id: "all", label: "All" },
] as const

export type BucketId = (typeof ASSIGNMENT_BUCKETS)[number]["id"]

export type Tone = "slate" | "green" | "amber" | "red" | "indigo"

/** Badge colour for an assignment state (states come from the server). */
export function stateTone(state: string): Tone {
	switch (state) {
		case "graded":
			return "green"
		case "submitted":
			return "indigo"
		case "overdue":
		case "missed":
			return "red"
		case "resubmission_open":
		case "upcoming":
			return "amber"
		default:
			return "slate"
	}
}

export function verificationTone(status: string): Tone {
	if (status === "verified") return "green"
	if (status === "flagged") return "red"
	return "amber"
}

export function verificationLabel(status: string): string {
	if (status === "verified") return "Verified"
	if (status === "flagged") return "Needs changes"
	return "Pending review"
}

export function severityTone(severity: string): Tone {
	if (severity === "danger") return "red"
	if (severity === "warning") return "amber"
	if (severity === "success") return "green"
	return "indigo"
}

export function applicationTone(status: string): Tone {
	if (status === "selected") return "green"
	if (status === "shortlisted") return "indigo"
	if (status === "rejected" || status === "withdrawn") return "red"
	return "amber"
}

/** Human "due in" text from the server deadline, against the local clock. */
export function dueText(dueISO: string, now: Date = new Date()): string {
	const due = new Date(dueISO)
	if (Number.isNaN(due.getTime())) return ""
	const ms = due.getTime() - now.getTime()
	const abs = Math.abs(ms)
	const hours = Math.round(abs / 3_600_000)
	const days = Math.round(abs / 86_400_000)
	const span = hours < 48 ? `${Math.max(hours, 1)} h` : `${days} days`
	return ms >= 0 ? `due in ${span}` : `${span} overdue`
}

export function percent(value: number | null | undefined): string {
	return value === null || value === undefined ? "—" : `${value.toFixed(value % 1 === 0 ? 0 : 1)}%`
}

export function fmtDate(iso: string | null | undefined): string {
	if (!iso) return "—"
	// A calendar date ("2026-11-02") is a local day, not UTC midnight.
	const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
	const d = day ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3])) : new Date(iso)
	return Number.isNaN(d.getTime()) ? "—" : d.toLocaleDateString()
}

export function fmtDateTime(iso: string | null | undefined): string {
	if (!iso) return "—"
	const d = new Date(iso)
	return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString()
}

/** Only absolute http(s) links are rendered as links (never javascript: etc.). */
export function safeHref(url: string | null | undefined): string | null {
	if (!url) return null
	try {
		const u = new URL(url)
		return u.protocol === "https:" || u.protocol === "http:" ? u.toString() : null
	} catch {
		return null
	}
}

// --- profile validation (mirrors the server; the server decides) -------------------
const PHONE = /^\+?[0-9][0-9 -]{5,17}[0-9]$/

export function phoneProblem(value: string): string | null {
	const v = value.trim()
	if (!v) return null
	return PHONE.test(v) ? null : "Enter a phone number with 7-15 digits (optional leading +)."
}

export function urlProblem(value: string, hosts: string[] = []): string | null {
	const v = value.trim()
	if (!v) return null
	let u: URL
	try {
		u = new URL(v)
	} catch {
		return "Enter a full web address starting with https://"
	}
	if (u.protocol !== "https:" && u.protocol !== "http:") return "Enter a full web address starting with https://"
	if (u.username || u.password) return "The address must not contain a user name or password."
	const host = u.hostname.toLowerCase()
	if (!host.includes(".") || host === "localhost" || /^[0-9.]+$/.test(host) || host.includes(":")) {
		return "Enter a public web address."
	}
	if (hosts.length && !hosts.some((h) => host === h || host.endsWith(`.${h}`))) {
		return `Enter a ${hosts.join(" or ")} address.`
	}
	return null
}

export const PROFILE_FIELDS = [
	"phone",
	"headline",
	"bio",
	"location",
	"linkedin_url",
	"github_url",
	"portfolio_url",
] as const

export type ProfileField = (typeof PROFILE_FIELDS)[number]

export function profileProblems(form: Record<ProfileField, string>): Partial<Record<ProfileField, string>> {
	const out: Partial<Record<ProfileField, string>> = {}
	const phone = phoneProblem(form.phone)
	if (phone) out.phone = phone
	if (form.headline.trim().length > 120) out.headline = "Keep the headline under 120 characters."
	if (form.bio.trim().length > 1000) out.bio = "Keep the bio under 1000 characters."
	if (form.location.trim().length > 100) out.location = "Keep the location under 100 characters."
	const li = urlProblem(form.linkedin_url, ["linkedin.com"])
	if (li) out.linkedin_url = li
	const gh = urlProblem(form.github_url, ["github.com"])
	if (gh) out.github_url = gh
	const pf = urlProblem(form.portfolio_url)
	if (pf) out.portfolio_url = pf
	return out
}

/** Only the fields that changed, trimmed ("" clears a field on the server). */
export function profileChanges(
	form: Record<ProfileField, string>,
	saved: Partial<Record<ProfileField, string | null>>,
): Partial<Record<ProfileField, string>> {
	const out: Partial<Record<ProfileField, string>> = {}
	for (const f of PROFILE_FIELDS) {
		const next = form[f].trim()
		if (next !== (saved[f] ?? "")) out[f] = next
	}
	return out
}

// --- export -----------------------------------------------------------------------------
export function exportPath(categories: string[], format: "csv" | "xlsx"): string | null {
	const keys = [...new Set(categories)].filter(Boolean)
	if (keys.length === 0) return null
	return `${API}/export${query({ categories: keys.join(","), format })}`
}

export function exportFilename(categories: string[], format: "csv" | "xlsx", today: Date = new Date()): string {
	const p = (n: number) => String(n).padStart(2, "0")
	const stamp = `${today.getFullYear()}${p(today.getMonth() + 1)}${p(today.getDate())}`
	const keys = [...new Set(categories)].filter(Boolean)
	return keys.length === 1 ? `campusai-my-${keys[0]}-${stamp}.${format}` : `campusai-my-data-${stamp}.zip`
}

export const NOTIFICATION_FILTERS = [
	{ id: "", label: "All" },
	{ id: "academic", label: "Academic" },
	{ id: "placement", label: "Placement" },
	{ id: "general", label: "General" },
] as const

/** Internal links only: notification links must stay inside the app. */
export function internalLink(link: string | null | undefined): string | null {
	if (!link || !link.startsWith("/") || link.startsWith("//")) return null
	return link
}
