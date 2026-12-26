/**
 * Campus AI - public homepage content (single source of truth for the landing
 * page copy and the feature-status labels it shows).
 *
 * Every status here was checked against the integrated code base (README §4,
 * docs/ROADMAP.md, docs/PROJECT_STATE.md):
 *  - "available"  = in the default code path, no feature flag.
 *  - "pilot"      = implemented, switched off by default and enabled per
 *                   institute only after review (CA-04 … CA-08, CA-10,
 *                   Placement Hub).
 *  - "in-testing" = implemented behind flags, verification still open
 *                   (CA-09 text / voice / video interviews).
 *  - "planned"    = not usable yet (coding interviews: all problems are drafts
 *                   and no code is executed).
 *
 * Do not add Face Attendance, SSO, uptime figures, placement guarantees,
 * customer logos, testimonials or platform statistics: none are real.
 *
 * Plain data only (no imports) so the unit tests can load it with Node.
 */

export type FeatureStatus = "available" | "pilot" | "in-testing" | "planned"

export const STATUS_LABEL: Record<FeatureStatus, string> = {
	available: "Available",
	pilot: "Pilot",
	"in-testing": "In testing",
	planned: "Planned",
}

export const STATUS_HELP: Record<FeatureStatus, string> = {
	available: "Part of the standard product.",
	pilot: "Built, off by default and switched on for selected institutes after review.",
	"in-testing": "Built and under verification; not offered to institutes yet.",
	planned: "Not usable yet.",
}

/** One-line meanings for the compact label key on the homepage. */
export const STATUS_SHORT: Record<FeatureStatus, string> = {
	available: "standard product",
	pilot: "selected institutes, after review",
	"in-testing": "being verified, not offered yet",
	planned: "not usable yet",
}

export type NavLink = { label: string; href: string }

/** Header links. Pricing ("contact us") is linked from the footer. */
export const LANDING_NAV: NavLink[] = [
	{ label: "Features", href: "/#features" },
	{ label: "Product", href: "/#product" },
	{ label: "For Institutes", href: "/#institutes" },
	{ label: "For Students", href: "/#students" },
	{ label: "Contact", href: "/contact" },
]

export type Step = {
	label: string
	title: string
	text: string
	/** Set when the stage relies on a feature that is not generally available. */
	status?: FeatureStatus
}

export const STEPS: Step[] = [
	{
		label: "Build",
		title: "Skills through real work",
		text: "Students develop practical skills through projects and hands-on work, and record both in their profile.",
	},
	{
		label: "Practice",
		title: "Ready for the job",
		text: "Improve job readiness through mock interviews, aptitude tests, and communication practice.",
		status: "in-testing",
	},
	{
		label: "Verify",
		title: "Records people can trust",
		text: "Students add evidence for skills and projects and teachers verify each one. AI may suggest an advisory score; the teacher decides.",
	},
	{
		label: "Place",
		title: "Drives run on the same data",
		text: "Placement teams run drives with eligibility criteria; invited recruiters review candidates and offers.",
	},
]

export type AreaItem = {
	name: string
	/** Longer explanation, shown under "What's included". */
	detail: string
	status: FeatureStatus
	/** Limitation that must stay visible next to the item (never collapsed). */
	caveat?: string
}

export type ProductArea = {
	id: string
	number: string
	title: string
	summary: string
	items: AreaItem[]
}

export const PRODUCT_AREAS: ProductArea[] = [
	{
		id: "institute",
		number: "01",
		title: "Run your institute",
		summary: "Set up the institute once and keep structure, people and records consistent for everyone.",
		items: [
			{
				name: "Institute administration",
				detail: "Departments, sections, subjects, users and roles, bulk CSV import, invitations, announcements, academic calendar and audit log.",
				status: "available",
			},
			{
				name: "Institute Control Center",
				detail: "Academic years and terms, batches and promotion, faculty-to-subject mapping, institute reports and exports.",
				status: "pilot",
			},
			{
				name: "Oversight & Reports",
				detail: "Read-only dashboards for HODs and principals, attendance and performance reports with export, and audit history.",
				status: "pilot",
			},
		],
	},
	{
		id: "classrooms",
		number: "02",
		title: "Teach & manage classrooms",
		summary: "The day-to-day work of teaching, in one place, with every change recorded.",
		items: [
			{
				name: "Attendance",
				detail: "Teachers mark attendance by class; students see their own record and percentage.",
				status: "available",
			},
			{
				name: "Assignments",
				detail: "Create assignments, collect submissions and grade them, alongside the gradebook.",
				status: "available",
			},
			{
				name: "Academics and results",
				detail: "Semester results with SGPA and CGPA, timetable, study materials, doubts and leave/OD requests.",
				status: "available",
			},
			{
				name: "Classroom Workspace",
				detail: "Section-scoped teacher access, attendance corrections with audit, deadlines and late policy, attachments and result publication.",
				status: "pilot",
			},
		],
	},
	{
		id: "students",
		number: "03",
		title: "Student development",
		summary: "Students build a record of what they can do, and the institute can see that it has been checked.",
		items: [
			{
				name: "Verified skills",
				detail: "Students claim a skill with evidence; a teacher verifies or flags it.",
				status: "available",
			},
			{
				name: "Projects",
				detail: "Projects with proof links, and each team member's contribution reviewed separately.",
				status: "available",
			},
			{
				name: "Résumé and portfolio",
				detail: "Résumé builder from verified skills and projects, version history, ATS keyword check, activities and internships.",
				status: "available",
			},
			{
				name: "My Student Hub",
				detail: "One home for progress, reminders, verified portfolio, offer tracking, résumé PDF and personal data export.",
				status: "pilot",
			},
		],
	},
	{
		id: "placements",
		number: "04",
		title: "Placement & recruitment",
		summary: "From drive announcement to offer, on the records the institute already keeps.",
		items: [
			{
				name: "Drives and applications",
				detail: "Drives with eligibility criteria, student applications and offer tracking.",
				status: "available",
			},
			{
				name: "Recruiter access",
				detail: "Invite-only recruiter accounts to review candidates and the offers they make.",
				status: "available",
			},
			{
				name: "Placement Hub",
				detail: "Bulk shortlisting, academic data import, a TPO dashboard and audited exports.",
				status: "pilot",
			},
			{
				name: "Recruitment workflows and offers",
				detail: "Company verification, interview rounds and schedules, offers with expiry and final placement records.",
				status: "pilot",
			},
		],
	},
	{
		id: "ai",
		number: "05",
		title: "Career intelligence & AI",
		summary: "AI assistance for career preparation, with consent, sources and a person in charge of every decision.",
		items: [
			{
				name: "AI Mentor",
				caveat: "Answers can be wrong.",
				detail: "Career questions answered from the student's own records, after the student allows AI use. Answers are suggestions and can be wrong.",
				status: "available",
			},
			{
				name: "Career Intelligence",
				caveat: "Needs recorded AI consent.",
				detail: "Skill gaps, readiness indicators, editable roadmaps and résumé wording suggestions that the student confirms. Needs recorded AI consent.",
				status: "pilot",
			},
			{
				name: "Knowledge Base",
				caveat: "Cites sources. Pilot gates still open.",
				detail: "Institute documents the mentor can draw on, with answers that cite their sources. Pilot gates still open.",
				status: "pilot",
			},
			{
				name: "AI mock interviews (text)",
				caveat: "AI-processing consent asked every session.",
				detail: "Practice HR and technical interviews with a feedback report. Each session asks for AI-processing consent.",
				status: "in-testing",
			},
			{
				name: "Voice and video interviews",
				caveat: "Not yet verified on real devices.",
				detail: "Speech and camera run in the browser only; nothing is recorded or uploaded. Not yet verified on real devices.",
				status: "in-testing",
			},
			{
				name: "Coding interviews",
				caveat: "All problems are drafts; no code is executed.",
				detail: "A review-only coding round. All problems are still drafts and no code is executed.",
				status: "planned",
			},
		],
	},
]

export type RoleCard = {
	id: string
	title: string
	audience: "institute" | "student"
	summary: string
	points: string[]
	/** Set only when the whole role experience depends on a pilot module. */
	status?: FeatureStatus
}

export const ROLE_CARDS: RoleCard[] = [
	{
		id: "students",
		title: "Students",
		audience: "student",
		summary: "Classes, progress and placements in one place.",
		points: [
			"Attendance, results, timetable and assignments",
			"Skills and projects with evidence, and a résumé built from them",
			"Apply to drives you are eligible for and track offers",
		],
	},
	{
		id: "teachers",
		title: "Teachers",
		audience: "institute",
		summary: "Teaching work, verification and follow-up.",
		points: [
			"Attendance, assignments and gradebook",
			"Verify or flag skills and projects from a queue",
			"Leave and OD decisions and class analytics",
		],
	},
	{
		id: "placement-teams",
		title: "Placement teams",
		audience: "institute",
		summary: "Drives and recruiters on verified records.",
		points: [
			"Drives with eligibility criteria",
			"Applications for each drive",
			"Recruiter invitations and placement analytics",
		],
	},
	{
		id: "administrators",
		title: "Institute administrators",
		audience: "institute",
		summary: "Structure, people and records for the institute.",
		points: [
			"Departments, sections, subjects, users and roles",
			"Bulk import, invitations and sign-up approval",
			"Announcements, calendar and audit log",
		],
	},
	{
		id: "hods-principals",
		title: "HODs and principals",
		audience: "institute",
		status: "pilot",
		summary: "Read-only oversight for a department or the institute.",
		points: [
			"Attendance, performance and placement summaries",
			"Exports with the same scope as the screen",
		],
	},
	{
		id: "recruiters",
		title: "Recruiters",
		audience: "institute",
		summary: "Invite-only access for the institute's drives.",
		points: [
			"Review candidates for your drives",
			"Track the offers you have made",
		],
	},
]

/** Trust section, AI column. "AI assists, people decide" is its heading. */
export const RESPONSIBLE_AI: { title: string; text: string }[] = [
	{
		title: "Suggestions only.",
		text: "Teachers verify evidence, placement teams shortlist and students choose what goes on their résumé.",
	},
	{
		title: "Answers can be wrong.",
		text: "Check anything important with a teacher, a placement officer or the source.",
	},
	{
		title: "Consent first.",
		text: "AI features need the student's recorded consent; interviews ask every session.",
	},
	{
		title: "Sources you can check.",
		text: "With the Knowledge Base pilot, mentor answers cite the institute documents they use.",
	},
]

/** Trust section, data column. */
export const DATA_ACCESS: { title: string; text: string }[] = [
	{
		title: "Separated by institute.",
		text: "Queries are scoped to the user's institute and the database enforces row-level isolation.",
	},
	{
		title: "Role-based permissions.",
		text: "Each role sees only what it needs.",
	},
	{
		title: "Recorded changes.",
		text: "Verifications, role changes and corrections go to an audit log.",
	},
	{
		title: "No hidden recording.",
		text: "Interview voice and video stay in the browser; nothing is recorded, uploaded or stored.",
	},
]

export const DATA_ACCESS_NOTE =
	"Campus AI has not been independently audited or certified against a security or privacy standard."

export const FAQ: { q: string; a: string }[] = [
	{
		q: "What is Campus AI?",
		a: "A campus platform for institutes that brings administration, classroom work, student development, placements and AI career preparation into one product, with one account per person and one set of records.",
	},
	{
		q: "Who uses it?",
		a: "Students, teachers, placement teams, institute administrators, HODs and principals, and recruiters invited by the institute. Each role has its own view and permissions.",
	},
	{
		q: "Can the AI be wrong?",
		a: "Yes. AI answers can be incomplete or incorrect. Treat them as a starting point and check anything important with a teacher, a placement officer or the cited source.",
	},
	{
		q: "Does Campus AI take attendance with face recognition?",
		a: "No. Face recognition attendance is not offered. Teachers mark attendance in the product.",
	},
	{
		q: "Can we sign in with our institute's single sign-on?",
		a: "Not at present. People sign in with their email address and password.",
	},
	{
		q: "Are AI mock interviews recorded?",
		a: "No. Mock interviews are in testing. Voice and video run in the browser, and nothing is recorded, uploaded or stored. Coding interviews are planned and do not run code.",
	},
	{
		q: "How do people get an account?",
		a: "The institute creates accounts by bulk import or invitation. Students can also request to join an institute, and an administrator approves the request before they can sign in.",
	},
]
