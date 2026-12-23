// UI audit, remediation batch 2: H1 (no operator text), H4 (titles, one h1) and
// H6 (role-based page access). Pure helper tests + static guards; the rendered
// behaviour is in e2e/ui-remediation-batch2.spec.ts and the server's own role
// checks are in backend/tests/test_role_route_matrix.py.
// Run: npm run test:unit
import assert from "node:assert/strict"
import { existsSync, readdirSync, readFileSync } from "node:fs"
import { dirname, join, relative } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import { publicServerMessage } from "../../src/lib/apiErrors.ts"
import { canAccessRoute, ROUTE_ACCESS } from "../../src/lib/routeAccess.ts"

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "src")
const ROLES = ["student", "teacher", "tpo", "admin", "recruiter"]

function files(dir, wanted) {
	return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
		const p = join(dir, e.name)
		return e.isDirectory() ? files(p, wanted) : wanted(e.name) ? [p] : []
	})
}
const DASHBOARD_PAGES = files(join(SRC, "app", "dashboard"), (n) => n === "page.tsx")
const routeOf = (page) => "/" + relative(join(SRC, "app"), dirname(page)).replaceAll("\\", "/")

describe("H6: route access map", () => {
	it("covers exactly the dashboard pages that exist", () => {
		assert.ok(DASHBOARD_PAGES.length > 40)
		assert.deepEqual(Object.keys(ROUTE_ACCESS).sort(), DASHBOARD_PAGES.map(routeOf).sort())
	})

	it("keeps admin, placement and recruiter pages to their roles", () => {
		const only = (path, roles) => assert.deepEqual(ROLES.filter((r) => canAccessRoute(path, r)), roles, path)
		only("/dashboard/users", ["admin"])
		only("/dashboard/audit", ["admin"])
		only("/dashboard/gradebook", ["teacher"])
		only("/dashboard/verify", ["teacher", "tpo"])
		only("/dashboard/drives", ["tpo", "admin"])
		only("/dashboard/drives/7", ["tpo"])
		only("/dashboard/applications", ["tpo"])
		only("/dashboard/recruiter-candidates", ["recruiter"])
		only("/dashboard/skills", ["student"])
		only("/dashboard", ROLES)
		only("/dashboard/account/password", ROLES)
	})

	it("refuses unknown paths and roles, and ignores a trailing slash", () => {
		assert.equal(canAccessRoute("/dashboard/not-a-page", "admin"), false)
		assert.equal(canAccessRoute("/dashboard/drives/7/extra", "tpo"), false)
		assert.equal(canAccessRoute("/dashboard/users", "superuser"), false)
		assert.equal(canAccessRoute("/dashboard/users/", "admin"), true)
		assert.equal(canAccessRoute("/dashboard/users/", "student"), false)
	})

	it("lets every role open every page in its own sidebar", () => {
		const src = readFileSync(join(SRC, "lib", "auth.tsx"), "utf8")
		const nav = src.slice(src.indexOf("export type NavItem"))
		let checked = 0
		for (const [, role, items] of nav.matchAll(/\n {2}(student|teacher|tpo|admin|recruiter): \[([\s\S]*?)\n {2}\]/g)) {
			for (const [, href] of items.matchAll(/href: "([^"]+)"/g)) {
				assert.ok(canAccessRoute(href, role), `${role} -> ${href}`)
				checked++
			}
		}
		assert.ok(checked > 45, `only ${checked} sidebar links found`)
	})
})

describe("H1/H7: server text shown to users", () => {
	it("removes operator hints and replaces contentless 5xx text", () => {
		const plain = "Something went wrong on our side. Please try again in a moment."
		assert.equal(publicServerMessage(500, "Internal Server Error"), plain)
		assert.equal(publicServerMessage(502, "Request failed (502)"), plain)
		assert.equal(publicServerMessage(502, "Resume generation failed (is the AI worker running?)"), "Resume generation failed")
		assert.equal(publicServerMessage(503, "Could not store the file. Please try again."), "Could not store the file. Please try again.")
	})
	it("leaves 4xx text alone", () => {
		assert.equal(publicServerMessage(401, "Incorrect email or password"), "Incorrect email or password")
	})
	it("has no developer instructions in the UI", () => {
		const bad = files(SRC, (n) => n.endsWith(".tsx")).filter((p) => /["`>][^"`<]*is the (backend|AI worker) running/i.test(readFileSync(p, "utf8")))
		assert.deepEqual(bad.map((p) => relative(SRC, p)), [])
	})
})

describe("H4: titles and headings", () => {
	it("gives every dashboard page its own title", () => {
		const titles = new Map()
		for (const page of DASHBOARD_PAGES) {
			const layout = join(dirname(page), "layout.tsx")
			assert.ok(existsSync(layout), `${routeOf(page)} has no layout.tsx with a title`)
			const m = readFileSync(layout, "utf8").match(/title: (?:"([^"]+)"|\{[^}]*default: "([^"]+)")/)
			assert.ok(m, `${routeOf(page)} has no title`)
			const title = m[1] ?? m[2]
			assert.ok(!titles.has(title), `${routeOf(page)} shares its title with ${titles.get(title)}`)
			titles.set(title, routeOf(page))
		}
	})
	it("leaves the page heading to the page, not the shell header", () => {
		const shell = readFileSync(join(SRC, "components", "AppShell.tsx"), "utf8")
		assert.equal((shell.match(/<h1/g) ?? []).length, 2) // the two full-page states: load failure, not for your role
	})
})
