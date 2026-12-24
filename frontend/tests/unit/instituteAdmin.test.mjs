// CA-04 unit tests: Institute Control Center pure helpers + static guards on the
// UI (flag-gated, admin-only nav, real API calls only, no browser storage, no
// window.confirm). Run: npm run test:unit
import assert from "node:assert/strict"
import { readdirSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import {
	API,
	EXPORT_KINDS,
	INSTITUTE_ADMIN_PATH,
	TABS,
	accountStatusLabel,
	canConfirmProgression,
	dateRangeProblem,
	expectedGraduationYear,
	exportPath,
	instituteAdminEnabled,
	isTabId,
	profileCorrectionProblem,
	query,
	rangesOverlap,
	termRangeProblem,
} from "../../src/components/institute-admin/instituteAdminCore.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const DIR = join(ROOT, "src", "components", "institute-admin")
const read = (p) => readFileSync(join(ROOT, p), "utf8")
const panelFiles = readdirSync(DIR).filter((f) => f.endsWith(".tsx"))

describe("instituteAdminEnabled", () => {
	it("is on only for the exact string 'true'", () => {
		assert.equal(instituteAdminEnabled("true"), true)
		for (const v of [undefined, "", "1", "TRUE", "yes", "false"]) assert.equal(instituteAdminEnabled(v), false)
	})
})

describe("query", () => {
	it("drops empty values and encodes the rest", () => {
		assert.equal(query({ a: 1, b: "", c: null, d: undefined, e: "x y", f: false }), "?a=1&e=x+y&f=false")
		assert.equal(query({}), "")
	})
})

describe("date validation", () => {
	it("requires both dates in order", () => {
		assert.match(dateRangeProblem("", "2026-01-01"), /both dates/)
		assert.match(dateRangeProblem("2026-07-01", "2026-07-01"), /after/)
		assert.equal(dateRangeProblem("2026-07-01", "2027-06-30"), null)
	})
	it("keeps terms inside their year", () => {
		const year = { start_date: "2026-07-01", end_date: "2027-06-30" }
		assert.equal(termRangeProblem("2026-07-01", "2026-12-15", year), null)
		assert.match(termRangeProblem("2026-06-01", "2026-12-15", year), /within/)
		assert.match(termRangeProblem("2027-01-01", "2027-07-15", year), /within/)
		assert.match(termRangeProblem("2026-07-01", "2026-12-15", null), /academic year/)
	})
	it("detects overlapping ranges inclusively", () => {
		assert.equal(rangesOverlap("2026-07-01", "2027-06-30", "2027-06-30", "2028-06-30"), true)
		assert.equal(rangesOverlap("2026-07-01", "2027-06-30", "2027-07-01", "2028-06-30"), false)
	})
	it("computes the expected graduation year", () => {
		assert.equal(expectedGraduationYear(2026, 4), 2030)
	})
})

describe("profile correction", () => {
	it("validates name and email", () => {
		assert.match(profileCorrectionProblem(" ", "a@b.co"), /Name/)
		assert.match(profileCorrectionProblem("Asha", ""), /Email is required/)
		assert.match(profileCorrectionProblem("Asha", "not-an-email"), /valid email/)
		assert.equal(profileCorrectionProblem("Asha", "asha@campus.ai"), null)
	})
	it("labels account status without calling pending sign-ups disabled", () => {
		assert.equal(accountStatusLabel({ is_active: false, approval_pending: true }), "Pending approval")
		assert.equal(accountStatusLabel({ is_active: false, approval_pending: false }), "Inactive")
		assert.equal(accountStatusLabel({ is_active: true, approval_pending: false }), "Active")
	})
})

describe("bulk progression confirmation", () => {
	it("is allowed only after a clean, non-empty preview", () => {
		assert.equal(canConfirmProgression(null), false)
		assert.equal(canConfirmProgression({ eligible: [], ineligible: [] }), false)
		assert.equal(canConfirmProgression({ eligible: [{ student_id: 1 }], ineligible: [{ student_id: 2, reason: "x" }] }), false)
		assert.equal(canConfirmProgression({ eligible: [{ student_id: 1 }], ineligible: [] }), true)
	})
})

describe("exports", () => {
	it("leaves emails out unless asked and never sends a tenant id", () => {
		const p = exportPath("students", "xlsx", { department_id: 3, include_email: false })
		assert.equal(p, `${API}/exports/students?format=xlsx&department_id=3`)
		assert.match(exportPath("students", "csv", { include_email: true }), /include_email=true/)
		assert.doesNotMatch(exportPath("staff", "csv", { batch_id: 2 }), /tenant/)
	})
	it("lists exactly the server's export kinds", () => {
		assert.deepEqual(
			EXPORT_KINDS.map((k) => k.id).sort(),
			["enrollments", "faculty", "staff", "structure", "students", "subjects"],
		)
	})
})

describe("tabs", () => {
	it("covers every CA-04 workflow", () => {
		assert.deepEqual(TABS.map((t) => t.id), ["overview", "users", "profile", "calendar", "structure", "subjects", "faculty", "students", "exports"])
		assert.equal(isTabId("faculty"), true)
		assert.equal(isTabId("hacker"), false)
	})
})

describe("static guards", () => {
	it("nav entry is admin-only and behind the build flag", () => {
		const shell = read("src/components/AppShell.tsx")
		assert.match(shell, /INSTITUTE_ADMIN_UI && user\.role === "admin"/)
		assert.match(shell, /const INSTITUTE_ADMIN_UI = instituteAdminEnabled\(\)/)
		const page = read("src/app/dashboard/institute-admin/page.tsx")
		assert.match(page, /if \(!ENABLED\)/)
		assert.match(page, /user\.role !== "admin"/)
		assert.equal(INSTITUTE_ADMIN_PATH, "/dashboard/institute-admin")
	})
	it("panels use the real API, no browser storage, no window.confirm, no mock data", () => {
		assert.ok(panelFiles.length >= 9)
		for (const f of panelFiles) {
			const src = readFileSync(join(DIR, f), "utf8")
			assert.doesNotMatch(src, /localStorage|sessionStorage/, f)
			assert.doesNotMatch(src, /window\.confirm|\bconfirm\(/, f)
			assert.doesNotMatch(src, /mock(Data|Rows|Students)|faker|lorem/i, f)
			assert.doesNotMatch(src, /tenant_id/, f)
			assert.doesNotMatch(src, /console\.(log|debug)/, f)
		}
	})
	it("every bulk action previews (dry_run) before it applies", () => {
		const src = readFileSync(join(DIR, "StudentsPanel.tsx"), "utf8")
		assert.match(src, /dry_run: true/)
		assert.match(src, /dry_run: false/)
		assert.match(src, /canConfirmProgression\(preview\)/)
	})
	it("destructive actions require an inline confirmation", () => {
		for (const f of ["StructurePanel.tsx", "SubjectsPanel.tsx", "CalendarPanel.tsx", "FacultyPanel.tsx"]) {
			const src = readFileSync(join(DIR, f), "utf8")
			for (const m of src.matchAll(/api\.delete\(/g)) {
				const before = src.slice(Math.max(0, m.index - 400), m.index)
				assert.match(before, /ConfirmButton/, `${f}: delete without ConfirmButton`)
			}
		}
	})
})
