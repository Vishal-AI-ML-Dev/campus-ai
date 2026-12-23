/**
 * CA-08 AI Career Intelligence - pure helpers (no React, no "@/" aliases, so
 * `npm run test:unit` can import this file directly).
 *
 * Build flag NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED (default OFF) only
 * decides whether the UI is shown. The backend decides what is served:
 * AI_CAREER_INTELLIGENCE_ENABLED + AI_CAREER_INTELLIGENCE_TENANT_IDS (every
 * /career route is a 404 while the feature is off for the institute). Every
 * rule shown here is enforced again by the server.
 */

export const CAREER_PATH = "/dashboard/career"
export const KNOWLEDGE_PATH = "/dashboard/career-knowledge"
export const API = "/career"
export const NOTICE_VERSION = "2026-12-23"
export const PAGE_SIZE = 20

/** True only when the build flag is exactly "true". */
export function careerIntelligenceEnabled(
	value: string | undefined = process.env.NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED,
): boolean {
	return value === "true"
}

export const TABS = [
	{ id: "overview", label: "Overview" },
	{ id: "mentor", label: "AI Mentor" },
	{ id: "proof", label: "Proof Score" },
	{ id: "gap", label: "Skill gap & readiness" },
	{ id: "roadmap", label: "Roadmap" },
	{ id: "resume", label: "Résumé Builder" },
	{ id: "ats", label: "ATS Analyzer" },
	{ id: "privacy", label: "Privacy & AI consent" },
] as const

export type TabId = (typeof TABS)[number]["id"]

export function isTabId(value: string | null | undefined): value is TabId {
	return TABS.some((t) => t.id === value)
}

export type Tone = "slate" | "green" | "amber" | "red" | "indigo"

export type Access = {
	enabled: boolean
	role: string
	student_tools: boolean
	knowledge_management: boolean
	consent: { ai_processing: boolean; profile_context: boolean; needs_review: boolean } | null
}

export function isAccess(value: unknown): value is Access {
	if (!value || typeof value !== "object") return false
	const v = value as Record<string, unknown>
	return v.enabled === true && typeof v.role === "string" && typeof v.student_tools === "boolean" && typeof v.knowledge_management === "boolean"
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

export function groundingLabel(g: string | null | undefined): { text: string; tone: Tone } {
	switch (g) {
		case "grounded":
			return { text: "From your institute's documents", tone: "green" }
		case "partial":
			return { text: "Partly from your institute's documents - some statements unverified", tone: "amber" }
		case "unverified":
			return { text: "Could not be verified against your institute's documents", tone: "red" }
		case "insufficient":
			return { text: "Not covered by your institute's documents", tone: "amber" }
		case "general":
			return { text: "General AI guidance (not from institute documents)", tone: "indigo" }
		default:
			return { text: "AI-generated", tone: "slate" }
	}
}

export function strengthTone(s: string): Tone {
	return s === "strong" ? "green" : s === "moderate" ? "indigo" : s === "weak" ? "amber" : "slate"
}

export function evidenceTone(level: string): Tone {
	return level === "verified" ? "green" : level === "inferred" ? "indigo" : "amber"
}

export function gapTone(state: string): Tone {
	return state === "evidenced" ? "green" : state === "claimed" ? "amber" : "slate"
}

export function indicatorTone(status: string): Tone {
	return status === "met" ? "green" : status === "partly" ? "amber" : status === "not_met" ? "red" : "slate"
}

export function indicatorLabel(status: string): string {
	return { met: "Met", partly: "Partly", not_met: "Not yet", not_recorded: "Not recorded" }[status] ?? status
}

export function docStatusTone(status: string): Tone {
	return status === "indexed" ? "green" : status === "failed" ? "red" : status === "processing" ? "indigo" : "amber"
}

export function scoreTone(score: number): Tone {
	return score >= 70 ? "green" : score >= 50 ? "amber" : "red"
}

/** "[S1]" etc. -> citation label shown next to the answer. */
export function citationLabel(c: { ref: string; title: string; page: number | null; section: string | null }): string {
	const where = [c.page ? `p. ${c.page}` : null, c.section].filter(Boolean).join(", ")
	return `[${c.ref}] ${c.title}${where ? ` (${where})` : ""}`
}

/** Split an answer into text / citation-marker parts for rendering. */
export function splitCitations(answer: string, validRefs: string[]): { text: string; ref?: string }[] {
	const out: { text: string; ref?: string }[] = []
	const re = /\[\s*(S\d{1,2})\s*\]/g
	let last = 0
	let m: RegExpExecArray | null
	while ((m = re.exec(answer)) !== null) {
		if (m.index > last) out.push({ text: answer.slice(last, m.index) })
		const ref = m[1].toUpperCase()
		if (validRefs.includes(ref)) out.push({ text: `[${ref}]`, ref })
		last = m.index + m[0].length
	}
	if (last < answer.length) out.push({ text: answer.slice(last) })
	return out
}

export const ALLOWED_UPLOAD = ["pdf", "docx", "pptx", "txt", "md"] as const

/** Early client check of a knowledge upload (the server validates again). */
export function uploadProblem(name: string, size: number, maxMb: number): string | null {
	const ext = name.includes(".") ? name.split(".").pop()!.toLowerCase() : ""
	if (!(ALLOWED_UPLOAD as readonly string[]).includes(ext === "markdown" ? "md" : ext)) {
		return "Allowed file types: PDF, DOCX, PPTX, TXT, MD."
	}
	if (size <= 0) return "The file is empty."
	if (size > maxMb * 1024 * 1024) return `The file is larger than ${maxMb} MB.`
	return null
}

/** "Python, SQL ,  docker" -> ["Python", "SQL", "docker"] (unique, max 25). */
export function parseSkills(text: string): string[] {
	const seen = new Set<string>()
	const out: string[] = []
	for (const raw of text.split(/[,\n;]/)) {
		const s = raw.trim().replace(/\s+/g, " ")
		if (!s || seen.has(s.toLowerCase())) continue
		seen.add(s.toLowerCase())
		out.push(s.slice(0, 100))
		if (out.length >= 25) break
	}
	return out
}

export type GoalChoice = { goal_key: string | null; custom_title: string; custom_skills: string[] }

export function goalPayload(choice: GoalChoice): Record<string, unknown> | null {
	if (choice.goal_key) return { goal_key: choice.goal_key }
	const title = choice.custom_title.trim()
	if (!title || choice.custom_skills.length === 0) return null
	return { custom_title: title, custom_skills: choice.custom_skills }
}

export const SOURCE_LABEL: Record<string, { text: string; tone: Tone }> = {
	profile_verified: { text: "Verified record", tone: "green" },
	profile_unverified: { text: "Self-reported (not verified)", tone: "amber" },
	student: { text: "Written by you", tone: "slate" },
	ai_suggestion: { text: "AI suggestion", tone: "indigo" },
}

export const CATEGORY_LABEL: Record<string, string> = {
	career_guidance: "Career guidance",
	placement_preparation: "Placement preparation",
	resume_guidelines: "Résumé guidelines",
	interview_preparation: "Interview preparation",
	skill_guide: "Skill guide",
	course_material: "Course material",
	policy: "Institute policy",
	training: "Training",
	other: "Other",
}

export function fmtDateTime(value: string | null | undefined): string {
	if (!value) return "—"
	const d = new Date(value)
	return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString()
}

export function fmtBytes(n: number): string {
	if (n < 1024) return `${n} B`
	if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
	return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

/** Safe external link: only http(s) URLs, else null (rendered as text). */
export function safeHref(url: string | null | undefined): string | null {
	if (!url) return null
	try {
		const u = new URL(url)
		return u.protocol === "http:" || u.protocol === "https:" ? u.toString() : null
	} catch {
		return null
	}
}

/** Résumé section fields (mirrors backend career_resume.SECTION_SPECS). */
export const SECTION_FIELDS: Record<string, { field: string; label: string; long?: boolean }[]> = {
	personal: [
		{ field: "name", label: "Full name" },
		{ field: "headline", label: "Headline" },
		{ field: "email", label: "E-mail" },
		{ field: "phone", label: "Phone" },
		{ field: "location", label: "Location" },
	],
	summary: [{ field: "text", label: "Summary", long: true }],
	education: [
		{ field: "institution", label: "Institution" },
		{ field: "program", label: "Programme" },
		{ field: "period", label: "Period" },
		{ field: "details", label: "Details" },
	],
	skills: [{ field: "name", label: "Skill" }],
	projects: [
		{ field: "title", label: "Title" },
		{ field: "technologies", label: "Technologies" },
		{ field: "description", label: "Description", long: true },
		{ field: "link", label: "Link" },
	],
	experience: [
		{ field: "role", label: "Role" },
		{ field: "organization", label: "Organisation" },
		{ field: "period", label: "Period" },
		{ field: "description", label: "Description", long: true },
	],
	certifications: [
		{ field: "name", label: "Certification" },
		{ field: "issuer", label: "Issuer" },
		{ field: "year", label: "Year" },
	],
	achievements: [
		{ field: "title", label: "Title" },
		{ field: "description", label: "Description", long: true },
	],
	links: [
		{ field: "label", label: "Label" },
		{ field: "url", label: "URL" },
	],
}

export const ASSISTABLE = new Set(["summary", "projects", "experience", "achievements"])
export const TEMPLATES = [
	{ id: "classic", label: "Classic" },
	{ id: "modern", label: "Modern" },
	{ id: "compact", label: "Compact" },
] as const

/** Move an element of a list up (-1) or down (+1); returns a new list. */
export function moveItem<T>(list: T[], index: number, delta: -1 | 1): T[] {
	const to = index + delta
	if (index < 0 || index >= list.length || to < 0 || to >= list.length) return list
	const out = list.slice()
	const [x] = out.splice(index, 1)
	out.splice(to, 0, x)
	return out
}

/** A new empty résumé entry typed by the student. */
export function blankItem(sectionKey: string, id: string): { id: string; fields: Record<string, string>; source: "student"; confirmed: true; record_ref: null } {
	const fields: Record<string, string> = {}
	for (const f of SECTION_FIELDS[sectionKey] ?? []) fields[f.field] = ""
	return { id, fields, source: "student", confirmed: true, record_ref: null }
}

/** Entries that will be printed (unconfirmed AI suggestions are left out). */
export function printable(item: { source: string; confirmed: boolean }): boolean {
	return !(item.source === "ai_suggestion" && !item.confirmed)
}
