/**
 * CA-10 Analytics, Communication & Platform Optimization - pure helpers (no
 * React, no "@/" aliases, so `npm run test:unit` can import this file directly).
 *
 * Build flag NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED (default OFF) only
 * decides whether the UI is shown. The backend decides what is served and
 * enforces every rule (ANALYTICS_COMMUNICATION_ENABLED + _TENANT_IDS; every
 * /oversight route 404s while off; HOD/principal scope on every request).
 */

export const OVERSIGHT_PATH = "/dashboard/oversight"
export const API = "/oversight"
export const PAGE_SIZE = 25

/** True only when the build flag is exactly "true". */
export function oversightEnabled(
	value: string | undefined = process.env.NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED,
): boolean {
	return value === "true"
}

export type OversightRole = "admin" | "principal" | "hod" | "none"

export type Access = {
	role: OversightRole
	institute_wide: boolean
	departments: { id: number; name: string; code: string }[]
	can_manage_grants: boolean
	can_view_audit: boolean
}

export function isAccess(v: unknown): v is Access {
	if (typeof v !== "object" || v === null) return false
	const a = v as Record<string, unknown>
	return (
		typeof a.role === "string" &&
		typeof a.institute_wide === "boolean" &&
		Array.isArray(a.departments) &&
		typeof a.can_manage_grants === "boolean" &&
		typeof a.can_view_audit === "boolean"
	)
}

export const ALL_TABS = [
	{ id: "institute", label: "Institute" },
	{ id: "departments", label: "Departments" },
	{ id: "reports", label: "Reports" },
	{ id: "audit", label: "Audit history" },
	{ id: "access", label: "Access" },
] as const

export type TabId = (typeof ALL_TABS)[number]["id"]

export function isTabId(v: string | null | undefined): v is TabId {
	return ALL_TABS.some((t) => t.id === v)
}

/** Tabs the server-reported access allows (the server re-checks every call). */
export function tabsFor(a: Access): TabId[] {
	if (a.role === "none") return []
	const tabs: TabId[] = []
	if (a.institute_wide) tabs.push("institute")
	tabs.push("departments", "reports")
	if (a.can_view_audit) tabs.push("audit")
	if (a.can_manage_grants) tabs.push("access")
	return tabs
}

export function pickTab(requested: string | null, allowed: TabId[]): TabId | null {
	return isTabId(requested) && allowed.includes(requested) ? requested : null
}

/** "?a=1&b=x" from the non-empty values (booleans only when true). */
export function query(params: Record<string, string | number | boolean | null | undefined>): string {
	const parts: string[] = []
	for (const [k, v] of Object.entries(params)) {
		if (v === null || v === undefined || v === "" || v === false) continue
		parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
	}
	return parts.length ? `?${parts.join("&")}` : ""
}

export type ReportKind = "attendance" | "performance"
export type ReportGroup = "student" | "section" | "department"

export type ReportFilters = {
	department_id?: number | null
	section_id?: number | null
	date_from?: string | null
	date_to?: string | null
	group: ReportGroup
	band?: "high" | "medium" | "low" | null
	below_threshold?: boolean
	q?: string | null
}

function filterParams(f: ReportFilters, kind: ReportKind) {
	return {
		department_id: f.department_id ?? null,
		section_id: f.section_id ?? null,
		// The date range applies to attendance only (performance uses all records).
		date_from: kind === "attendance" ? (f.date_from ?? null) : null,
		date_to: kind === "attendance" ? (f.date_to ?? null) : null,
		group: f.group,
		band: kind === "performance" && f.group === "student" ? (f.band ?? null) : null,
		below_threshold: kind === "attendance" && f.group === "student" ? Boolean(f.below_threshold) : false,
		q: f.group === "student" ? (f.q?.trim() || null) : null,
	}
}

export function reportPath(kind: ReportKind, f: ReportFilters, page: { limit: number; offset: number }): string {
	return `${API}/reports/${kind}${query({ ...filterParams(f, kind), ...page })}`
}

/** Same filters as the report (never paginated): the server applies the same scope. */
export function exportPath(kind: ReportKind, f: ReportFilters, format: "csv" | "xlsx"): string {
	return `${API}/reports/${kind}/export${query({ ...filterParams(f, kind), format })}`
}

export function dateRangeProblem(from: string | null | undefined, to: string | null | undefined): string | null {
	if (from && to && from > to) return "The start date must not be after the end date."
	return null
}

export type AuditFilters = {
	q?: string | null
	action_prefix?: string | null
	actor_id?: number | null
	target_type?: string | null
	since?: string | null
	until?: string | null
}

export function auditPath(f: AuditFilters, page?: { limit: number; offset: number }): string {
	return `${API}/audit${query({ ...f, ...(page ?? {}) })}`
}

export function auditExportPath(f: AuditFilters, format: "csv" | "xlsx"): string {
	return `${API}/audit/export${query({ ...f, format })}`
}

export function pct(v: number | null | undefined): string {
	return v === null || v === undefined ? "—" : `${v}%`
}

export function num(v: number | null | undefined): string {
	return v === null || v === undefined ? "—" : String(v)
}

export type Tone = "slate" | "green" | "amber" | "red" | "indigo"

export function bandTone(band: string | null | undefined): Tone {
	return band === "high" ? "red" : band === "medium" ? "amber" : band === "low" ? "green" : "slate"
}

export function roleLabel(role: OversightRole): string {
	return { admin: "Administrator", principal: "Principal (read-only)", hod: "Head of department (read-only)", none: "No access" }[role]
}

/** A cell from the report table, safe to render as text (never HTML). */
export function cellText(v: unknown): string {
	if (v === null || v === undefined || v === "") return "—"
	if (typeof v === "boolean") return v ? "yes" : "no"
	return String(v)
}

// -----------------------------------------------------------------------------
// Legacy / duplicate navigation cleanup (owner decision Q2: hide + document).
// With CA-10 on in the build, a legacy page is hidden from the sidebar only when
// its replacement is confirmed available for this user by the server; the page
// itself still works by direct URL. Nothing is deleted.
// -----------------------------------------------------------------------------
export const LEGACY_REPLACEMENTS: { href: string; replacedBy: string; when: "placementHub" }[] = [
	// Student legacy drive list -> Placement Hub opportunities (P10: students apply there).
	{ href: "/dashboard/placements", replacedBy: "/dashboard/placement-hub", when: "placementHub" },
	// TPO/admin legacy drive management -> Placement Hub drives.
	{ href: "/dashboard/drives", replacedBy: "/dashboard/placement-hub/drives", when: "placementHub" },
	// Legacy placement analytics -> Placement Hub analytics (with CSV export).
	{ href: "/dashboard/placement-analytics", replacedBy: "/dashboard/placement-hub/analytics", when: "placementHub" },
]

export function filterLegacyNav<T extends { href: string }>(
	items: T[],
	available: { cleanup: boolean; placementHub: boolean },
): T[] {
	if (!available.cleanup) return items
	const hidden = new Set(LEGACY_REPLACEMENTS.filter((r) => available[r.when]).map((r) => r.href))
	return items.filter((i) => !hidden.has(i.href))
}

/** Legacy Users page (CA-10 L3 / M4): one page of /admin/users with search. */
export function usersPagePath(p: { role: string; q: string; limit: number; offset: number }): string {
	return `/admin/users${query({ role: p.role || null, q: p.q.trim() || null, limit: p.limit, offset: p.offset })}`
}
