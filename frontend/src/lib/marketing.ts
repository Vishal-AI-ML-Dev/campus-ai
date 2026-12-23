/**
 * Campus AI - shared marketing/site content for the /features/[slug] and
 * /for-[role] pages.
 *
 * Place this file at: src/lib/marketing.ts
 *
 * The homepage reads src/components/landing/landingContent.ts (with feature
 * status labels). Keep both factual: only workflows that are Available in the
 * standard product are described here. Face attendance is disabled in this
 * release and SSO does not exist, so neither is listed.
 */

export type Feature = {
	/** URL slug, e.g. "verified-skills" -> /features/verified-skills */
	slug: string
	icon: string
	title: string
	tagline: string
	description: string
	highlights: string[]
}

export const FEATURES: Feature[] = [
	{
		slug: "verified-skills",
		icon: "🛡️",
		title: "Verified Skills",
		tagline: "Proof, not claims.",
		description:
			"Students claim skills with evidence and a teacher verifies or flags each one. AI can suggest an advisory score; the teacher decides.",
		highlights: [
			"Evidence-backed skill claims",
			"Optional advisory AI score",
			"Teacher verify / flag decision",
			"Verified skills feed the résumé builder",
		],
	},
	{
		slug: "verified-projects",
		icon: "🧩",
		title: "Verified Projects",
		tagline: "Credit where it is due.",
		description:
			"Group projects are reviewed per contributor, so each team member's part is verified on its own.",
		highlights: [
			"Per-member contribution review",
			"Proof links for every project",
			"Advisory AI suggestion; the teacher decides",
			"Verified projects count towards drive criteria",
		],
	},
	{
		slug: "ai-resume",
		icon: "📄",
		title: "Résumé + ATS check",
		tagline: "Built from verified records.",
		description:
			"Build a résumé from verified skills and projects, keep versions, and check it against a job description's keywords.",
		highlights: [
			"Built from verified data",
			"ATS keyword-match check",
			"Version history",
			"Optional PDF attachment per version",
		],
	},
	{
		slug: "ai-mentor",
		icon: "🤖",
		title: "AI Career Mentor",
		tagline: "Guidance from your own profile.",
		description:
			"A career mentor that answers from the student's verified profile. Its answers are suggestions and can be wrong, so students should check important decisions with staff.",
		highlights: [
			"Uses the verified profile as context",
			"Saved conversations",
			"Suggestions, not decisions",
			"Answers can be incorrect",
		],
	},
	{
		slug: "academics",
		icon: "📊",
		title: "Academics & Results",
		tagline: "Results in one place.",
		description: "Semester results with SGPA and CGPA, alongside the timetable, assignments and gradebook.",
		highlights: [
			"SGPA / CGPA",
			"Semester-wise breakdown",
			"Assignments and gradebook",
			"Feeds placement eligibility",
		],
	},
	{
		slug: "placement-drives",
		icon: "🏢",
		title: "Placement Drives",
		tagline: "From drive to offer.",
		description:
			"Placement teams create drives with eligibility criteria, students apply to the drives they qualify for, and offers are tracked.",
		highlights: [
			"Criteria: CGPA, attendance, verified projects, skills",
			"Eligibility shown to each student",
			"Application tracking",
			"Invite-only recruiter access",
		],
	},
	{
		slug: "analytics",
		icon: "📈",
		title: "Analytics",
		tagline: "See trouble early.",
		description:
			"Class and placement analytics bring attendance and marks together, so staff can see which students may need support.",
		highlights: [
			"Class analytics",
			"Students who may need support",
			"Placement analytics",
			"A student's own risk view",
		],
	},
	{
		slug: "admin-rbac",
		icon: "🛠️",
		title: "Administration & roles",
		tagline: "Your institute, structured.",
		description:
			"Departments, sections, subjects, users and roles, with each institute's data kept separate and every role limited to what it needs.",
		highlights: [
			"Departments / sections / subjects",
			"Role-based access",
			"Bulk user import and invitations",
			"Audit log",
		],
	},
]

export function getFeature(slug: string): Feature | undefined {
	return FEATURES.find((f) => f.slug === slug)
}

export type RolePage = {
	/** "students" -> route /for-students */
	slug: string
	emoji: string
	title: string
	pitch: string
	points: string[]
}

export const ROLES: RolePage[] = [
	{
		slug: "students",
		emoji: "👨‍🎓",
		title: "For Students",
		pitch: "Build a verified profile for placements.",
		points: [
			"Claim skills & projects with proof",
			"Track attendance and results",
			"Build a résumé and check it against a job description",
			"Apply to drives you are eligible for",
			"Ask the AI Mentor for guidance (answers can be wrong)",
		],
	},
	{
		slug: "teachers",
		emoji: "👩‍🏫",
		title: "For Teachers",
		pitch: "Less busywork, more teaching.",
		points: [
			"Mark attendance for your classes",
			"Verify skills & projects from a queue",
			"Assignments, gradebook and class analytics",
			"See students who may need support",
		],
	},
	{
		slug: "tpos",
		emoji: "🏢",
		title: "For Placement Teams",
		pitch: "Run drives on verified records.",
		points: [
			"Create drives with eligibility criteria",
			"Eligibility checked on verified data",
			"Review applications for each drive",
			"Invite recruiters",
		],
	},
	{
		slug: "admins",
		emoji: "🛠️",
		title: "For Admins",
		pitch: "Run the institute from one console.",
		points: [
			"Set up departments & sections",
			"Manage users and roles",
			"Academic calendar & announcements",
			"Audit log",
		],
	},
]

export function getRole(slug: string): RolePage | undefined {
	return ROLES.find((r) => r.slug === slug)
}
