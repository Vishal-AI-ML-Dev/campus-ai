// CA-05 unit tests: Classroom pure helpers + static guards on the UI (flag-gated
// nav, teacher/admin page, real /classroom API calls only, no browser storage,
// no blocking browser dialogs). Run: npm run test:unit
import assert from "node:assert/strict"
import { readdirSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import {
	API,
	ATTACHMENT_EXTENSIONS,
	CLASSROOM_PATH,
	TABS,
	assignmentActions,
	classroomEnabled,
	deadlineProblem,
	fileProblem,
	isTabId,
	isoToLocalInput,
	localDateISO,
	localInputToISO,
	marksProblem,
	pageInfo,
	percent,
	query,
	safeHref,
	reasonProblem,
	stateTone,
	submissionStateLabel,
	weekdayMon0,
} from "../../src/components/classroom/classroomCore.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const DIR = join(ROOT, "src", "components", "classroom")
const read = (p) => readFileSync(join(ROOT, p), "utf8")
const uiFiles = readdirSync(DIR).filter((f) => f.endsWith(".tsx")).map((f) => join("src", "components", "classroom", f))

describe("classroomEnabled", () => {
	it("is on only for the exact string 'true'", () => {
		assert.equal(classroomEnabled("true"), true)
		for (const v of [undefined, "", "1", "TRUE", "yes", "false"]) assert.equal(classroomEnabled(v), false)
	})
	it("has stable tabs and paths", () => {
		assert.equal(CLASSROOM_PATH, "/dashboard/classroom")
		assert.equal(API, "/classroom")
		assert.deepEqual(TABS.map((t) => t.id), ["today", "attendance", "assignments", "results", "announcements", "reports"])
		assert.equal(isTabId("results"), true)
		assert.equal(isTabId("analytics"), false)
	})
})

describe("query and dates", () => {
	it("drops empty values", () => {
		assert.equal(query({ section_id: 3, status: "", x: null, y: undefined }), "?section_id=3")
	})
	it("uses local calendar dates and Monday-first weekdays", () => {
		const d = new Date(2026, 10, 30, 23, 30) // Monday 30 Nov 2026, local time
		assert.equal(localDateISO(d), "2026-11-30")
		assert.equal(weekdayMon0(d), 0)
		assert.equal(weekdayMon0(new Date(2026, 11, 6)), 6) // Sunday
	})
	it("round-trips datetime-local values", () => {
		const iso = localInputToISO("2026-12-01T10:30")
		assert.ok(iso && iso.endsWith("Z"))
		assert.equal(isoToLocalInput(iso), "2026-12-01T10:30")
		assert.equal(localInputToISO(""), null)
		assert.equal(isoToLocalInput(null), "")
	})
})

describe("deadline rules (mirror the server)", () => {
	const now = new Date("2026-11-30T10:00:00Z")
	it("requires a future due date", () => {
		assert.match(deadlineProblem(null, "allow", null, now), /Choose a due date/)
		assert.match(deadlineProblem("2026-11-29T10:00:00Z", "allow", null, now), /future/)
		assert.equal(deadlineProblem("2026-12-01T10:00:00Z", "allow", null, now), null)
		assert.equal(deadlineProblem("2026-11-29T10:00:00Z", "allow", null, now, false), null)
	})
	it("validates the late window", () => {
		assert.match(deadlineProblem("2026-12-01T10:00:00Z", "reject", "2026-12-02T10:00:00Z", now), /late window only applies/)
		assert.match(deadlineProblem("2026-12-01T10:00:00Z", "allow", "2026-12-01T09:00:00Z", now), /after the due date/)
		assert.equal(deadlineProblem("2026-12-01T10:00:00Z", "allow", "2026-12-03T10:00:00Z", now), null)
	})
})

describe("grading helpers", () => {
	it("checks marks against the maximum", () => {
		assert.match(marksProblem("", 10), /Enter marks/)
		assert.match(marksProblem("abc", 10), /number/)
		assert.match(marksProblem("-1", 10), /negative/)
		assert.match(marksProblem("11", 10), /exceed 10/)
		assert.equal(marksProblem("10", 10), null)
	})
	it("requires a correction reason", () => {
		assert.match(reasonProblem("  a "), /reason/)
		assert.match(reasonProblem("x".repeat(501)), /500/)
		assert.equal(reasonProblem("Recounted"), null)
	})
	it("labels submission states", () => {
		assert.equal(submissionStateLabel("late"), "Submitted late")
		assert.equal(stateTone("graded"), "green")
		assert.equal(percent(1, 4), "25%")
		assert.equal(percent(1, 0), "-")
	})
})

describe("assignment lifecycle actions", () => {
	it("never offers delete once work exists and nothing after archive", () => {
		assert.deepEqual(assignmentActions("draft", false), ["edit", "publish", "archive", "delete"])
		assert.deepEqual(assignmentActions("published", true), ["edit", "close", "archive"])
		assert.deepEqual(assignmentActions("closed", true), ["edit", "reopen", "archive"])
		assert.deepEqual(assignmentActions("archived", false), [])
	})
})

describe("attachments", () => {
	it("allows only the server's file types and size", () => {
		assert.ok(ATTACHMENT_EXTENSIONS.includes(".pdf"))
		assert.match(fileProblem("run.exe", 10), /not allowed/)
		assert.match(fileProblem("noext", 10), /not allowed/)
		assert.match(fileProblem("a.pdf", 0), /empty/)
		assert.match(fileProblem("a.pdf", 11 * 1024 * 1024), /10 MB/)
		assert.equal(fileProblem("Report.PDF", 2048), null)
	})
})

describe("safeHref", () => {
	it("links only http(s) URLs", () => {
		assert.equal(safeHref("https://github.com/x"), "https://github.com/x")
		assert.equal(safeHref(" http://a.b "), "http://a.b")
		for (const bad of ["javascript:alert(1)", "JaVaScRiPt:x", "data:text/html,x", "/relative", "", null, undefined]) assert.equal(safeHref(bad), null)
	})
})

describe("pagination", () => {
	it("computes the window from X-Total-Count", () => {
		assert.deepEqual(pageInfo(0, 50, 0), { from: 0, to: 0, hasPrev: false, hasNext: false })
		assert.deepEqual(pageInfo(50, 50, 62), { from: 51, to: 62, hasPrev: true, hasNext: false })
		assert.deepEqual(pageInfo(0, 50, 62), { from: 1, to: 50, hasPrev: false, hasNext: true })
	})
})

describe("static guards", () => {
	const files = [...uiFiles, "src/app/dashboard/classroom/page.tsx", "src/components/leaveod/LeaveStaffPanel.tsx", "src/components/assignments/AssignmentStudentPanel.tsx"]
	it("uses no browser storage and no blocking browser dialogs", () => {
		for (const f of files) {
			const src = read(f)
			for (const bad of ["localStorage", "sessionStorage", "window.confirm", "window.prompt", "window.alert", "indexedDB"]) {
				assert.equal(src.includes(bad), false, `${f} uses ${bad}`)
			}
		}
	})
	it("calls only /classroom routes or existing endpoints - no mock data", () => {
		for (const f of uiFiles) {
			const src = read(f)
			assert.equal(/mock|fake|lorem|faker/i.test(src), false, `${f} contains placeholder data`)
			for (const m of src.matchAll(/api\.(?:get|post|patch|put|delete|postFile|getWithHeaders)(?:<[^>]*>)?\(\s*[`"]([^`"]+)/g)) {
				const path = m[1]
				assert.ok(path.startsWith("${API}") || path === "/attendance/mark", `${f} calls ${path}`)
			}
		}
	})
	it("gates the page and nav behind the build flag and roles", () => {
		const page = read("src/app/dashboard/classroom/page.tsx")
		assert.match(page, /classroomEnabled\(\)/)
		assert.match(page, /user\.role !== "teacher" && user\.role !== "admin"/)
		assert.match(page, /"Not Found"/)
		const shell = read("src/components/AppShell.tsx")
		assert.match(shell, /CLASSROOM_UI && \(user\.role === "teacher" \|\| user\.role === "admin"\)/)
	})
	it("opens attachment links with a server-signed URL and noopener", () => {
		const shared = read("src/components/classroom/shared.tsx")
		assert.match(shared, /attachments\/\$\{attachmentId\}\/download/)
		assert.match(shared, /noopener,noreferrer/)
		const box = read("src/components/classroom/StudentSubmitBox.tsx")
		assert.match(box, /postFile\(`\$\{API\}\/my\/assignments\//)
	})
})
