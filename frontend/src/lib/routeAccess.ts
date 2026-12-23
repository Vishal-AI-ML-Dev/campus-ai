// Which roles each /dashboard page is for (UI audit H6).
//
// The dashboard shell checks this map BEFORE it renders a page, so a page that
// is not for the signed-in role never mounts and never calls its APIs. It
// mirrors rules that already exist (the backend's `require_roles`, the sidebar
// in lib/auth.tsx and the pages' own checks); it does not define new ones.
// It is a usability guard, NOT the security boundary: the backend re-checks the
// role on every request.
//
// "all" = every signed-in role reaches the page; where a feature has finer
// access (HOD, principal, department grants), the page asks the server.
//
// A dashboard page missing from this map is refused, and
// tests/unit/uiRemediationBatch2.test.mjs fails until it is added.
//
// Kept free of "@/..." imports so `node --test` can load it directly.

export type DashboardRole = "student" | "teacher" | "tpo" | "admin" | "recruiter"

type Allowed = "all" | readonly DashboardRole[]

const STUDENT = ["student"] as const
const ADMIN = ["admin"] as const
const TPO = ["tpo"] as const
const PLACEMENT_STAFF = ["tpo", "admin"] as const
const TEACHING_STAFF = ["teacher", "admin"] as const
const CLASS_MEMBERS = ["student", "teacher", "admin"] as const

/** Route pattern (a `[segment]` matches any one value) -> allowed roles. */
export const ROUTE_ACCESS: Record<string, Allowed> = {
	"/dashboard": "all",
	"/dashboard/account/password": "all",
	// CampusAI operators only; the server answers 404 to everyone else.
	"/dashboard/platform": ADMIN,

	// The student's own records (the backend refuses other roles' writes).
	"/dashboard/academics": STUDENT,
	"/dashboard/career": STUDENT,
	"/dashboard/eca": STUDENT,
	"/dashboard/internships": STUDENT,
	"/dashboard/mentor": STUDENT,
	"/dashboard/mock-interview": STUDENT,
	"/dashboard/offers": STUDENT,
	"/dashboard/placements": STUDENT,
	"/dashboard/projects": STUDENT,
	"/dashboard/resume": STUDENT,
	"/dashboard/skills": STUDENT,
	"/dashboard/student": STUDENT,

	// Class life: students see their own, teachers and admins manage it.
	"/dashboard/assignments": CLASS_MEMBERS,
	"/dashboard/attendance": CLASS_MEMBERS,
	"/dashboard/doubts": CLASS_MEMBERS,
	"/dashboard/leave": CLASS_MEMBERS,
	"/dashboard/study-hub": CLASS_MEMBERS,
	"/dashboard/timetable": CLASS_MEMBERS,
	"/dashboard/analytics": ["student", "teacher", "tpo", "admin"],

	// Teaching.
	"/dashboard/classroom": TEACHING_STAFF,
	"/dashboard/face": TEACHING_STAFF,
	"/dashboard/face-attendance": TEACHING_STAFF,
	"/dashboard/face-enroll": TEACHING_STAFF,
	"/dashboard/gradebook": ["teacher"],
	"/dashboard/verify": ["teacher", "tpo"],

	// Placement office.
	"/dashboard/applications": TPO,
	"/dashboard/drives": PLACEMENT_STAFF,
	"/dashboard/drives/[id]": TPO,
	"/dashboard/career-knowledge": PLACEMENT_STAFF,
	"/dashboard/interview-company-profiles": PLACEMENT_STAFF,
	"/dashboard/interview-operations": PLACEMENT_STAFF,
	"/dashboard/placement-analytics": PLACEMENT_STAFF,
	"/dashboard/recruiters": PLACEMENT_STAFF,
	"/dashboard/placement-hub": ["student", "teacher", "tpo", "admin"],
	"/dashboard/placement-hub/analytics": PLACEMENT_STAFF,
	"/dashboard/placement-hub/campaigns": ["teacher", "tpo", "admin"],
	"/dashboard/placement-hub/drives": PLACEMENT_STAFF,
	"/dashboard/placement-hub/drives/[id]": PLACEMENT_STAFF,
	"/dashboard/placement-hub/import": PLACEMENT_STAFF,
	"/dashboard/placement-hub/opportunities/[id]": STUDENT,
	"/dashboard/placement-hub/students": PLACEMENT_STAFF,

	// Recruiters.
	"/dashboard/recruiter-candidates": ["recruiter"],
	"/dashboard/recruiter-offers": ["recruiter"],

	// Institute administration.
	"/dashboard/announcements": ADMIN,
	"/dashboard/audit": ADMIN,
	"/dashboard/calendar": ADMIN,
	"/dashboard/departments": ADMIN,
	"/dashboard/institute": ADMIN,
	"/dashboard/institute-admin": ADMIN,
	"/dashboard/users": ADMIN,

	// The server decides per user (admins, HOD / principal grants, recruiters).
	"/dashboard/oversight": "all",
	"/dashboard/placement-recruitment": "all",
}

function matches(pattern: string, pathname: string): boolean {
	const want = pattern.split("/")
	const have = pathname.split("/")
	return want.length === have.length && want.every((s, i) => (s.startsWith("[") ? have[i] !== "" : s === have[i]))
}

/** True when `role` may open `pathname`; unknown dashboard paths are refused. */
export function canAccessRoute(pathname: string, role: string): boolean {
	const path = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname
	const pattern = path in ROUTE_ACCESS ? path : Object.keys(ROUTE_ACCESS).find((p) => matches(p, path))
	if (!pattern) return false
	const allowed = ROUTE_ACCESS[pattern]
	return allowed === "all" || (allowed as readonly string[]).includes(role)
}
