// CA-06 unit tests: Student hub pure helpers + static guards on the UI
// (flag-gated nav, students-only page, real /student or existing endpoints
// only, no browser storage, no blocking dialogs, safe links, no fake
// verification badges). Run: npm run test:unit
import assert from "node:assert/strict"
import { readdirSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import {
	API,
	ASSIGNMENT_BUCKETS,
	PROFILE_FIELDS,
	STUDENT_PATH,
	TABS,
	applicationTone,
	dueText,
	exportFilename,
	exportPath,
	fmtDate,
	internalLink,
	isTabId,
	pageInfo,
	percent,
	phoneProblem,
	profileChanges,
	profileProblems,
	query,
	safeHref,
	severityTone,
	stateTone,
	studentExperienceEnabled,
	urlProblem,
	verificationLabel,
	verificationTone,
} from "../../src/components/student/studentCore.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const DIR = join(ROOT, "src", "components", "student")
const read = (p) => readFileSync(join(ROOT, p), "utf8")
const uiFiles = readdirSync(DIR).filter((f) => f.endsWith(".tsx")).map((f) => join("src", "components", "student", f))

const blankForm = () => Object.fromEntries(PROFILE_FIELDS.map((f) => [f, ""]))

describe("studentExperienceEnabled", () => {
	it("is on only for the exact string 'true'", () => {
		assert.equal(studentExperienceEnabled("true"), true)
		for (const v of [undefined, "", "1", "TRUE", "yes", "false"]) assert.equal(studentExperienceEnabled(v), false)
	})
	it("has stable tabs and paths", () => {
		assert.equal(STUDENT_PATH, "/dashboard/student")
		assert.equal(API, "/student")
		assert.equal(TABS[0].id, "home")
		assert.equal(new Set(TABS.map((t) => t.id)).size, TABS.length)
		assert.equal(isTabId("portfolio"), true)
		assert.equal(isTabId("admin"), false)
		assert.equal(isTabId(null), false)
		assert.deepEqual(ASSIGNMENT_BUCKETS.map((b) => b.id), ["pending", "submitted", "late", "graded", "closed", "all"])
	})
})

describe("query, paging and formatting", () => {
	it("drops empty values", () => {
		assert.equal(query({ bucket: "pending", q: "", subject_id: null, x: undefined }), "?bucket=pending")
		assert.equal(query({}), "")
	})
	it("computes the window from X-Total-Count", () => {
		assert.deepEqual(pageInfo(0, 20, 0), { from: 0, to: 0, hasPrev: false, hasNext: false })
		assert.deepEqual(pageInfo(20, 20, 45), { from: 21, to: 40, hasPrev: true, hasNext: true })
	})
	it("never invents a percentage", () => {
		assert.equal(percent(null), "—")
		assert.equal(percent(undefined), "—")
		assert.equal(percent(75), "75%")
		assert.equal(percent(66.667), "66.7%")
	})
	it("formats a calendar date as a local day", () => {
		assert.equal(fmtDate("2026-11-02"), new Date(2026, 10, 2).toLocaleDateString())
		assert.equal(fmtDate(null), "—")
		assert.equal(fmtDate("garbage"), "—")
	})
	it("describes deadlines relative to now", () => {
		const now = new Date("2026-11-30T10:00:00Z")
		assert.equal(dueText("2026-11-30T15:00:00Z", now), "due in 5 h")
		assert.equal(dueText("2026-12-05T10:00:00Z", now), "due in 5 days")
		assert.equal(dueText("2026-11-30T08:00:00Z", now), "2 h overdue")
		assert.equal(dueText("nope", now), "")
	})
})

describe("tones and labels", () => {
	it("maps server states", () => {
		assert.equal(stateTone("graded"), "green")
		assert.equal(stateTone("overdue"), "red")
		assert.equal(stateTone("upcoming"), "amber")
		assert.equal(stateTone("anything"), "slate")
		assert.equal(verificationTone("verified"), "green")
		assert.equal(verificationTone("flagged"), "red")
		assert.equal(verificationTone("pending"), "amber")
		assert.equal(verificationLabel("verified"), "Verified")
		assert.equal(verificationLabel("pending"), "Pending review")
		assert.equal(severityTone("danger"), "red")
		assert.equal(applicationTone("selected"), "green")
	})
})

describe("links", () => {
	it("renders only http(s) external links", () => {
		assert.equal(safeHref("https://github.com/x"), "https://github.com/x")
		for (const bad of ["javascript:alert(1)", "data:text/html,x", "/relative", "", null, undefined, "ftp://x.org"]) {
			assert.equal(safeHref(bad), null, String(bad))
		}
	})
	it("follows notification links only inside the app", () => {
		assert.equal(internalLink("/dashboard/offers"), "/dashboard/offers")
		for (const bad of ["https://evil.example", "//evil.example", "javascript:x", "", null]) assert.equal(internalLink(bad), null)
	})
})

describe("profile validation mirrors the server", () => {
	it("checks phone numbers", () => {
		assert.equal(phoneProblem(""), null)
		assert.equal(phoneProblem("+91 98765 43210"), null)
		assert.notEqual(phoneProblem("12"), null)
		assert.notEqual(phoneProblem("call me"), null)
	})
	it("checks links and hosts", () => {
		assert.equal(urlProblem("https://www.linkedin.com/in/x", ["linkedin.com"]), null)
		assert.notEqual(urlProblem("https://evil.example/in/x", ["linkedin.com"]), null)
		assert.notEqual(urlProblem("javascript:alert(1)"), null)
		assert.notEqual(urlProblem("https://127.0.0.1/x"), null)
		assert.notEqual(urlProblem("https://localhost/x"), null)
		assert.notEqual(urlProblem("https://u:p@zoe.dev"), null)
		assert.equal(urlProblem("https://zoe.dev/work"), null)
	})
	it("collects problems per field", () => {
		const form = { ...blankForm(), phone: "x", github_url: "https://gitlab.com/x", headline: "h".repeat(121) }
		assert.deepEqual(Object.keys(profileProblems(form)).sort(), ["github_url", "headline", "phone"])
		assert.deepEqual(profileProblems(blankForm()), {})
	})
	it("sends only changed, trimmed fields", () => {
		const saved = { phone: "+911234567", headline: "Dev", bio: null }
		const form = { ...blankForm(), phone: "+911234567", headline: "  Dev  ", location: " Pune " }
		assert.deepEqual(profileChanges(form, saved), { location: "Pune" })
		assert.deepEqual(profileChanges({ ...form, headline: "" }, saved), { headline: "", location: "Pune" })
	})
})

describe("export", () => {
	it("builds the export path from chosen categories", () => {
		assert.equal(exportPath([], "csv"), null)
		assert.equal(exportPath(["grades"], "xlsx"), "/student/export?categories=grades&format=xlsx")
		assert.equal(exportPath(["grades", "grades", "leave"], "csv"), "/student/export?categories=grades%2Cleave&format=csv")
	})
	it("names the downloaded file like the server", () => {
		const d = new Date(2026, 10, 30)
		assert.equal(exportFilename(["grades"], "csv", d), "campusai-my-grades-20261130.csv")
		assert.equal(exportFilename(["grades", "leave"], "xlsx", d), "campusai-my-data-20261130.zip")
	})
})

describe("static guards", () => {
	const files = [...uiFiles, "src/app/dashboard/student/page.tsx", "src/app/dashboard/page.tsx"]
	it("uses no browser storage and no blocking browser dialogs", () => {
		for (const f of files) {
			const src = read(f)
			for (const bad of ["localStorage", "sessionStorage", "window.confirm", "window.prompt", "window.alert", "indexedDB"]) {
				assert.equal(src.includes(bad), false, `${f} uses ${bad}`)
			}
		}
	})
	it("calls only /student routes or existing endpoints - no mock data", () => {
		const allowed = ["/leave/me", "/files/sign-download", "/notifications/read-all"]
		for (const f of uiFiles) {
			const src = read(f)
			assert.equal(/mock|fake|lorem|faker/i.test(src), false, `${f} contains placeholder data`)
			for (const m of src.matchAll(/(?:api\.(?:get|post|patch|put|delete|postFile|getWithHeaders|getBlob)(?:<[^>]*>)?|useApiResource<[^>]*>|usePaged<[^>]*>)\(\s*[`"]([^`"]+)/g)) {
				const path = m[1]
				assert.ok(
					path.startsWith("${API}") || allowed.includes(path) || path.startsWith("/notifications/${"),
					`${f} calls ${path}`,
				)
			}
		}
	})
	it("gates the page and nav behind the build flag and the student role", () => {
		const page = read("src/app/dashboard/student/page.tsx")
		assert.match(page, /studentExperienceEnabled\(\)/)
		assert.match(page, /user\.role !== "student"/)
		assert.match(page, /"Not Found"/)
		const shell = read("src/components/AppShell.tsx")
		assert.match(shell, /STUDENT_HUB_UI && user\.role === "student"/)
		const home = read("src/app/dashboard/page.tsx")
		assert.match(home, /user\.role === "student" && STUDENT_HUB_UI/)
	})
	it("shows the Verified badge only from the server's verification status", () => {
		const p = read("src/components/student/PortfolioPanel.tsx")
		assert.match(p, /item\.verified \? "✓ "/)
		assert.equal(/verified:\s*true/.test(p), false)
	})
	it("opens external links safely", () => {
		for (const f of uiFiles) {
			const src = read(f)
			for (const m of src.matchAll(/target="_blank"[^>]*/g)) assert.match(m[0], /rel="noopener noreferrer"/, f)
		}
		const comms = read("src/components/student/CommsPanels.tsx")
		assert.match(comms, /noopener,noreferrer/)
		assert.match(comms, /safeHref\(m\.link\)/)
	})
})
