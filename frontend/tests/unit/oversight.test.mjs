// CA-10 unit tests: Oversight & Reports pure helpers + static guards on the UI
// (flag-gated nav and cleanup, role-driven tabs, export uses exactly the report
// filters, only /oversight or existing /admin endpoints, no browser storage, no
// blocking dialogs, no raw HTML).
// Run: npm run test:unit
import assert from "node:assert/strict"
import { readdirSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import {
	ALL_TABS,
	API,
	LEGACY_REPLACEMENTS,
	OVERSIGHT_PATH,
	auditExportPath,
	auditPath,
	bandTone,
	cellText,
	dateRangeProblem,
	exportPath,
	filterLegacyNav,
	isAccess,
	num,
	oversightEnabled,
	pct,
	pickTab,
	query,
	reportPath,
	roleLabel,
	tabsFor,
	usersPagePath,
} from "../../src/components/oversight/oversightCore.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const DIR = join("src", "components", "oversight")
const read = (p) => readFileSync(join(ROOT, p), "utf8")
const uiFiles = readdirSync(join(ROOT, DIR)).filter((f) => /\.tsx?$/.test(f)).map((f) => join(DIR, f))
const PAGE = join("src", "app", "dashboard", "oversight", "page.tsx")

const access = (over = {}) => ({ role: "hod", institute_wide: false, departments: [{ id: 1, name: "CSE", code: "CSE" }], can_manage_grants: false, can_view_audit: false, ...over })

describe("build flag and access", () => {
	it("is on only for the exact string 'true'", () => {
		assert.equal(oversightEnabled("true"), true)
		for (const v of [undefined, "", "TRUE", "1", "yes", "false"]) assert.equal(oversightEnabled(v), false)
	})
	it("validates the access payload", () => {
		assert.equal(isAccess(access()), true)
		assert.equal(isAccess(null), false)
		assert.equal(isAccess({ role: "admin" }), false)
		assert.equal(isAccess([]), false)
	})
	it("gives tabs by role", () => {
		assert.deepEqual(tabsFor(access({ role: "none" })), [])
		assert.deepEqual(tabsFor(access()), ["departments", "reports"])
		assert.deepEqual(tabsFor(access({ role: "principal", institute_wide: true })), ["institute", "departments", "reports"])
		assert.deepEqual(tabsFor(access({ role: "admin", institute_wide: true, can_view_audit: true, can_manage_grants: true })), ["institute", "departments", "reports", "audit", "access"])
		assert.equal(ALL_TABS.length, 5)
	})
	it("never opens a tab the access does not allow", () => {
		assert.equal(pickTab("audit", ["departments", "reports"]), null)
		assert.equal(pickTab("reports", ["departments", "reports"]), "reports")
		assert.equal(pickTab("<script>", ["reports"]), null)
		assert.equal(pickTab(null, ["reports"]), null)
	})
	it("labels roles", () => {
		assert.match(roleLabel("hod"), /read-only/)
		assert.match(roleLabel("principal"), /read-only/)
	})
})

describe("paths", () => {
	it("encodes queries and drops empty values", () => {
		assert.equal(query({ a: 1, b: "", c: null, d: undefined, e: false, f: true, g: "x y&z" }), "?a=1&f=true&g=x%20y%26z")
		assert.equal(query({}), "")
	})
	it("report and export use the same filters; export is never paginated", () => {
		const f = { department_id: 3, section_id: null, date_from: "2026-11-01", date_to: "2026-11-30", group: "student", band: "high", below_threshold: true, q: " asha " }
		const r = reportPath("attendance", f, { limit: 25, offset: 50 })
		const e = exportPath("attendance", f, "xlsx")
		assert.equal(r, `${API}/reports/attendance?department_id=3&date_from=2026-11-01&date_to=2026-11-30&group=student&below_threshold=true&q=asha&limit=25&offset=50`)
		assert.equal(e, `${API}/reports/attendance/export?department_id=3&date_from=2026-11-01&date_to=2026-11-30&group=student&below_threshold=true&q=asha&format=xlsx`)
		assert.ok(!e.includes("limit=") && !e.includes("offset="))
	})
	it("drops filters that do not apply to the report kind or group", () => {
		const f = { date_from: "2026-11-01", group: "section", band: "high", below_threshold: true, q: "x" }
		assert.equal(reportPath("performance", f, { limit: 25, offset: 0 }), `${API}/reports/performance?group=section&limit=25&offset=0`)
		assert.equal(exportPath("performance", { group: "student", band: "low", below_threshold: true }, "csv"), `${API}/reports/performance/export?group=student&band=low&format=csv`)
	})
	it("audit paths", () => {
		assert.equal(auditPath({ q: "s1", action_prefix: "leave." }, { limit: 25, offset: 0 }), `${API}/audit?q=s1&action_prefix=leave.&limit=25&offset=0`)
		assert.equal(auditExportPath({ q: null }, "csv"), `${API}/audit/export?format=csv`)
	})
	it("legacy users page path", () => {
		assert.equal(usersPagePath({ role: "", q: "  ", limit: 50, offset: 0 }), "/admin/users?limit=50&offset=0")
		assert.equal(usersPagePath({ role: "teacher", q: "ann", limit: 50, offset: 100 }), "/admin/users?role=teacher&q=ann&limit=50&offset=100")
	})
	it("date range check", () => {
		assert.equal(dateRangeProblem("2026-12-01", "2026-11-01") !== null, true)
		assert.equal(dateRangeProblem("2026-11-01", "2026-11-01"), null)
		assert.equal(dateRangeProblem(null, "2026-11-01"), null)
	})
})

describe("formatting", () => {
	it("shows missing values as a dash", () => {
		assert.equal(pct(null), "—")
		assert.equal(pct(75), "75%")
		assert.equal(num(undefined), "—")
		assert.equal(cellText(""), "—")
		assert.equal(cellText(true), "yes")
		assert.equal(cellText("=HYPERLINK(x)"), "=HYPERLINK(x)") // rendered as text, never HTML
	})
	it("band tones", () => {
		assert.equal(bandTone("high"), "red")
		assert.equal(bandTone("medium"), "amber")
		assert.equal(bandTone("low"), "green")
		assert.equal(bandTone(null), "slate")
	})
})

describe("legacy navigation cleanup (hide, never delete)", () => {
	const nav = [{ href: "/dashboard" }, { href: "/dashboard/placements" }, { href: "/dashboard/drives" }, { href: "/dashboard/placement-analytics" }, { href: "/dashboard/applications" }]
	it("changes nothing unless CA-10 is on", () => {
		assert.deepEqual(filterLegacyNav(nav, { cleanup: false, placementHub: true }), nav)
	})
	it("changes nothing unless the replacement is confirmed", () => {
		assert.deepEqual(filterLegacyNav(nav, { cleanup: true, placementHub: false }), nav)
	})
	it("hides only pages with a confirmed replacement", () => {
		assert.deepEqual(filterLegacyNav(nav, { cleanup: true, placementHub: true }).map((i) => i.href), ["/dashboard", "/dashboard/applications"])
	})
	it("every hidden page still exists (reachable by URL) and names a replacement", () => {
		for (const r of LEGACY_REPLACEMENTS) {
			const page = join("src", "app", ...r.href.split("/").filter(Boolean), "page.tsx")
			assert.ok(read(page).length > 0, page)
			assert.ok(r.replacedBy.startsWith("/dashboard/placement-hub"))
		}
	})
})

describe("static guards", () => {
	const files = [...uiFiles, PAGE]
	it("no browser storage, blocking dialogs or raw HTML", () => {
		for (const f of files) {
			const src = read(f)
			for (const bad of ["localStorage", "sessionStorage", "window.confirm", "window.prompt", "window.alert", "dangerouslySetInnerHTML"]) {
				assert.ok(!src.includes(bad), `${f} uses ${bad}`)
			}
		}
	})
	it("only talks to /oversight and the existing admin user list", () => {
		for (const f of files) {
			const src = read(f)
			for (const m of src.matchAll(/["'`](\/(?:v1\/)?[a-z-]+)[/?"'`$]/g)) {
				const p = m[1]
				if (p.startsWith("/dashboard")) continue
				assert.ok([API, "/admin"].includes(p), `${f} calls ${p}`)
			}
		}
	})
	it("the page and the nav are flag-gated", () => {
		assert.match(read(PAGE), /useOversightAccess/)
		assert.match(read(PAGE), /is not enabled/)
		const shell = read(join("src", "components", "AppShell.tsx"))
		assert.match(shell, /useOversightNav\(user\?\.role\)/)
		assert.match(shell, /filterLegacyNav\(/)
		const hook = read(join(DIR, "useOversightAccess.ts"))
		assert.match(hook, /OVERSIGHT_BUILD_ENABLED && role !== undefined/)
		assert.equal(OVERSIGHT_PATH, "/dashboard/oversight")
	})
	it("legacy Users / Departments pages keep the old requests while the flag is off", () => {
		const users = read(join("src", "app", "dashboard", "users", "page.tsx"))
		assert.match(users, /PAGED_USERS_UI = oversightEnabled\(\)/)
		assert.match(users, /`\/admin\/users\?role=\$\{roleFilter\}`/)
		const depts = read(join("src", "app", "dashboard", "departments", "page.tsx"))
		assert.match(depts, /oversightEnabled\(\) \? "\?limit=200" : ""/)
	})
})
