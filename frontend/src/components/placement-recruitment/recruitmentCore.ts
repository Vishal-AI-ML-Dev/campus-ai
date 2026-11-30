/**
 * CA-07 Placement & Recruitment Management - pure helpers (no React, no "@/"
 * aliases, so `npm run test:unit` can import this file directly).
 *
 * Build flag NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED (default OFF) only decides
 * whether the UI is shown. The backend decides what is served and enforces every
 * rule (PLACEMENT_RECRUITMENT_ENABLED + PLACEMENT_RECRUITMENT_TENANT_IDS + Placement
 * Hub v2; every /recruitment route 404s while off). These helpers only give early
 * feedback; nothing here decides eligibility, expiry or permissions.
 */

export const RECRUITMENT_PATH = "/dashboard/placement-recruitment"
export const API = "/recruitment"
export const PLACEMENT_API = "/placement"
export const PAGE_SIZE = 20

/** True only when the build flag is exactly "true". */
export function placementRecruitmentEnabled(
	value: string | undefined = process.env.NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED,
): boolean {
	return value === "true"
}

export type Access = {
	role: string
	can_manage: boolean
	is_principal: boolean
	department_ids: number[]
	is_recruiter: boolean
	is_student: boolean
}

export const ALL_TABS = [
	{ id: "overview", label: "Overview" },
	{ id: "companies", label: "Companies" },
	{ id: "recruiters", label: "Recruiters" },
	{ id: "drives", label: "Drives & interviews" },
	{ id: "offers", label: "Offers" },
	{ id: "placements", label: "Placement records" },
	{ id: "reports", label: "Reports" },
	{ id: "access", label: "Access & notifications" },
	{ id: "journey", label: "My placement journey" },
	{ id: "recruiter", label: "Interview rounds" },
] as const

export type TabId = (typeof ALL_TABS)[number]["id"]

/** Tabs a role may open. Mirrors the server's role checks (which stay authoritative). */
export function tabsFor(access: Access | null): TabId[] {
	if (!access) return []
	if (access.is_student) return ["journey"]
	if (access.is_recruiter) return ["recruiter"]
	if (access.can_manage) return ["overview", "companies", "recruiters", "drives", "offers", "placements", "reports", "access"]
	if (access.department_ids.length > 0) return ["reports", "placements"]
	return []
}

export function isTabId(value: string | null | undefined): value is TabId {
	return ALL_TABS.some((t) => t.id === value)
}

export function pickTab(requested: string | null | undefined, allowed: TabId[]): TabId | null {
	if (allowed.length === 0) return null
	return isTabId(requested) && allowed.includes(requested) ? requested : allowed[0]
}

export function query(params: Record<string, string | number | boolean | null | undefined>): string {
	const parts: string[] = []
	for (const [k, v] of Object.entries(params)) {
		if (v === null || v === undefined || v === "") continue
		parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
	}
	return parts.length ? `?${parts.join("&")}` : ""
}

export type Tone = "slate" | "green" | "amber" | "red" | "indigo"

export function verificationTone(status: string): Tone {
	return status === "verified" ? "green" : status === "rejected" ? "red" : "amber"
}

/** Company verification wording (distinct from an application's "rejected"). */
export function verificationLabel(status: string): string {
	return ({ pending: "Pending verification", verified: "Verified", rejected: "Rejected" } as Record<string, string>)[status] ?? status
}

export function lifecycleTone(lifecycle: string): Tone {
	return ({ draft: "slate", published: "green", closed: "amber", completed: "indigo", cancelled: "red" } as Record<string, Tone>)[lifecycle] ?? "slate"
}

export function offerTone(status: string): Tone {
	return ({ extended: "indigo", accepted: "green", declined: "slate", withdrawn: "amber", expired: "red" } as Record<string, Tone>)[status] ?? "slate"
}

export function stageTone(stage: string): Tone {
	if (stage === "offer_accepted" || stage === "selected") return "green"
	if (stage === "offer_received" || stage === "in_interview" || stage === "shortlisted") return "indigo"
	if (stage === "rejected") return "red"
	if (stage === "withdrawn") return "slate"
	return "amber"
}

export function outcomeTone(outcome: string | null): Tone {
	return outcome === "passed" ? "green" : outcome === "failed" ? "red" : outcome === "on_hold" ? "amber" : "slate"
}

const LABELS: Record<string, string> = {
	extended: "Offer open",
	accepted: "Accepted",
	declined: "Declined",
	withdrawn: "Withdrawn",
	expired: "Expired",
	offer_accepted: "Offer accepted",
	offer_received: "Offer received",
	in_interview: "In interview",
	applied: "Applied",
	shortlisted: "Shortlisted",
	selected: "Selected",
	rejected: "Not selected",
	pending: "Pending",
	passed: "Cleared",
	failed: "Not cleared",
	on_hold: "On hold",
	full_time: "Full-time",
	internship: "Internship",
	internship_ppo: "Internship + PPO",
	contract: "Contract",
	part_time: "Part-time",
	aptitude: "Aptitude test",
	technical_test: "Technical assessment",
	group_discussion: "Group discussion",
	technical_interview: "Technical interview",
	hr_interview: "HR interview",
	final_interview: "Final interview",
	other: "Other",
	unscheduled: "Not scheduled",
	scheduled: "Scheduled",
	cancelled: "Cancelled",
	planned: "Planned",
	in_progress: "In progress",
	completed: "Completed",
	unknown: "Not marked",
	present: "Present",
	absent: "Absent",
	draft: "Draft",
	published: "Published",
	closed: "Closed",
	verified: "Verified",
	active: "Active",
	inactive: "Inactive",
	delivered: "Delivered",
}

export function label(value: string | null | undefined): string {
	if (!value) return "—"
	return LABELS[value] ?? value.replace(/_/g, " ")
}

export const EMPLOYMENT_TYPES = ["full_time", "internship", "internship_ppo", "contract", "part_time"] as const
export const ROUND_TYPES = [
	"aptitude",
	"technical_test",
	"group_discussion",
	"technical_interview",
	"hr_interview",
	"final_interview",
	"other",
] as const

/** Text for an offer's deadline, from the SERVER's days_left (never the browser clock). */
export function deadlineText(daysLeft: number | null | undefined, expiresOn: string | null | undefined, status: string): string {
	if (status === "expired") return expiresOn ? `Expired (deadline ${expiresOn})` : "Expired"
	if (status !== "extended") return expiresOn ? `Deadline was ${expiresOn}` : ""
	if (daysLeft === null || daysLeft === undefined) return expiresOn ? `Respond by ${expiresOn}` : "No deadline"
	if (daysLeft === 0) return "Respond today (end of day, UTC)"
	if (daysLeft === 1) return "Respond by tomorrow"
	return `Respond within ${daysLeft} days (by ${expiresOn})`
}

/** "2026-12-01T10:30" from a <input type="datetime-local"> -> ISO with the browser's offset. */
export function localInputToIso(value: string): string | null {
	if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null
	const d = new Date(value)
	return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

/** ISO -> value for a datetime-local input (browser local time). */
export function isoToLocalInput(iso: string | null | undefined): string {
	if (!iso) return ""
	const d = new Date(iso)
	if (Number.isNaN(d.getTime())) return ""
	const pad = (n: number) => String(n).padStart(2, "0")
	return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export type SlotForm = {
	start: string
	end: string
	mode: "online" | "offline"
	venue: string
	meetingUrl: string
	reason: string
	rescheduling: boolean
}

/** Early feedback for the schedule form; the server checks all of it again. */
export function slotProblems(form: SlotForm, now: Date = new Date()): string[] {
	const problems: string[] = []
	const start = localInputToIso(form.start)
	const end = localInputToIso(form.end)
	if (!start) problems.push("Choose a start date and time.")
	if (!end) problems.push("Choose an end date and time.")
	if (start && end) {
		if (new Date(end) <= new Date(start)) problems.push("The interview must end after it starts.")
		if (new Date(start) <= now) problems.push("The interview must start in the future.")
		if (new Date(end).getTime() - new Date(start).getTime() > 12 * 3600 * 1000) problems.push("A slot cannot be longer than 12 hours.")
	}
	if (form.mode === "online" && !/^https?:\/\/\S+\.\S+/.test(form.meetingUrl.trim())) problems.push("An online interview needs a meeting link (https://…).")
	if (form.mode === "offline" && !form.venue.trim()) problems.push("An offline interview needs a venue.")
	if (form.rescheduling && !form.reason.trim()) problems.push("Give a reason for rescheduling.")
	return problems
}

export function fmtDateTime(iso: string | null | undefined): string {
	if (!iso) return "—"
	const d = new Date(iso)
	if (Number.isNaN(d.getTime())) return "—"
	return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
}

export function fmtDate(iso: string | null | undefined): string {
	if (!iso) return "—"
	const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
	if (Number.isNaN(d.getTime())) return "—"
	return d.toLocaleDateString(undefined, { dateStyle: "medium" })
}

export function lpa(value: number | null | undefined): string {
	return value === null || value === undefined ? "—" : `${value.toLocaleString(undefined, { maximumFractionDigits: 2 })} LPA`
}

export function percent(value: number | null | undefined): string {
	return value === null || value === undefined ? "—" : `${value}%`
}

/** Only in-app links ("/...") are followed; anything else is shown as text. */
export function internalLink(link: string | null | undefined): string | null {
	if (!link || !link.startsWith("/") || link.startsWith("//")) return null
	return link
}

/** Only http(s) links to a host are rendered as links (meeting URLs, websites). */
export function safeHref(url: string | null | undefined): string | null {
	if (!url) return null
	try {
		const u = new URL(url)
		return u.protocol === "https:" || u.protocol === "http:" ? u.toString() : null
	} catch {
		return null
	}
}

/** Parse "2026, 2027" into sorted unique years (2000-2100) or an error message. */
export function parseYears(text: string): { years: number[]; error: string | null } {
	const parts = text.split(/[\s,]+/).filter(Boolean)
	const years: number[] = []
	for (const p of parts) {
		if (!/^\d{4}$/.test(p)) return { years: [], error: `"${p}" is not a year.` }
		const y = Number(p)
		if (y < 2000 || y > 2100) return { years: [], error: "Years must be between 2000 and 2100." }
		if (!years.includes(y)) years.push(y)
	}
	if (years.length > 6) return { years: [], error: "At most 6 graduation years." }
	return { years: years.sort((a, b) => a - b), error: null }
}

export function pageInfo(offset: number, limit: number, total: number) {
	return {
		from: total === 0 ? 0 : offset + 1,
		to: Math.min(offset + limit, total),
		hasPrev: offset > 0,
		hasNext: offset + limit < total,
	}
}
