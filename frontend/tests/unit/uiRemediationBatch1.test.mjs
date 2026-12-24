// UI audit run-01, remediation batch 1 (H1 error states, H5 contrast, H3 form
// names). Pure helper tests + static guards on the changed components. The
// rendered behaviour (retry, recovery, real colours in both themes, accessible
// names) is exercised in e2e/ui-remediation-batch1.spec.ts against mocked APIs.
// Run: npm run test:unit
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import { describeApiError, isRetryableStatus, logApiError } from "../../src/lib/apiErrors.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const read = (p) => readFileSync(join(ROOT, p), "utf8")

// Shaped like ApiError from src/lib/api.ts (status + message + requestId).
function apiError(status, message, requestId) {
	const e = new Error(message)
	e.name = "ApiError"
	e.status = status
	e.requestId = requestId
	return e
}

describe("H1: describeApiError", () => {
	it("hides raw server text for 5xx and offers a retry", () => {
		const d = describeApiError(apiError(500, "Internal Server Error", "req-1"), "We couldn't load your skills.")
		assert.equal(d.message, "We couldn't load your skills. Please try again in a moment.")
		assert.equal(d.retryable, true)
		assert.equal(d.status, 500)
		assert.equal(d.requestId, "req-1")
		assert.doesNotMatch(d.message, /Internal Server Error/)
	})

	it("hides the client's 'Request failed (502)' fallback too", () => {
		const d = describeApiError(apiError(502, "Request failed (502)"), "We couldn't load placements.")
		assert.equal(d.message, "We couldn't load placements. Please try again in a moment.")
		assert.equal(d.retryable, true)
	})

	it("treats a failure without a status (network down) as a connection problem", () => {
		const d = describeApiError(new TypeError("Failed to fetch"), "We couldn't load your skills.")
		assert.equal(d.message, "We couldn't load your skills. Check your connection and try again.")
		assert.equal(d.retryable, true)
		assert.equal(d.status, undefined)
		assert.equal(d.requestId, undefined)
		for (const odd of [null, undefined, "boom", 42]) assert.equal(describeApiError(odd, "X.").retryable, true)
	})

	it("keeps the backend's message for other 4xx, without a retry", () => {
		const d = describeApiError(apiError(403, "Not enough permissions", "req-2"), "We couldn't load placements.")
		assert.equal(d.message, "Not enough permissions")
		assert.equal(d.retryable, false)
		assert.equal(d.requestId, "req-2")
		assert.equal(describeApiError(apiError(422, "Name: field required"), "X.").message, "Name: field required")
		assert.equal(describeApiError(apiError(404, "  "), "Nothing here.").message, "Nothing here.")
	})

	it("retries timeouts and rate limits", () => {
		for (const s of [408, 429, 500, 502, 503, 504, undefined]) assert.equal(isRetryableStatus(s), true, String(s))
		for (const s of [400, 401, 403, 404, 409, 422]) assert.equal(isRetryableStatus(s), false, String(s))
	})
})

describe("H1: logApiError", () => {
	function capture(env, fn) {
		const saved = { warn: console.warn, env: process.env.NODE_ENV }
		const calls = []
		console.warn = (...args) => calls.push(args)
		if (env === undefined) delete process.env.NODE_ENV
		else process.env.NODE_ENV = env
		try {
			fn()
		} finally {
			console.warn = saved.warn
			if (saved.env === undefined) delete process.env.NODE_ENV
			else process.env.NODE_ENV = saved.env
		}
		return calls
	}

	it("logs status, request id and backend detail outside production", () => {
		const calls = capture("development", () => logApiError("GET /skills/me", apiError(500, "Internal Server Error", "req-9")))
		assert.equal(calls.length, 1)
		assert.equal(calls[0][0], "[api] GET /skills/me failed")
		assert.deepEqual(calls[0][1], { status: 500, requestId: "req-9", detail: "Internal Server Error" })
		const net = capture("test", () => logApiError("GET /x", new TypeError("Failed to fetch")))
		assert.equal(net[0][1].status, "network")
	})

	it("is silent in production builds", () => {
		assert.equal(capture("production", () => logApiError("GET /x", apiError(500, "boom"))).length, 0)
	})
})

describe("H1: useApiResource stays backward compatible", () => {
	const hook = read("src/lib/useApiResource.ts")
	it("makes friendly errors opt-in and only adds a status field", () => {
		assert.match(hook, /options\?: \{ fallbackMessage\?: string; friendlyErrors\?: boolean \}/)
		assert.match(hook, /const friendlyErrors = options\?\.friendlyErrors \?\? false/)
		// the original (non-friendly) branch is unchanged
		assert.match(hook, /setError\(e instanceof ApiError \? e\.message : fallbackMessage\)/)
		assert.match(hook, /return \{ data, loading, error, requestId, status, reload \}/)
	})
})

describe("H1: the four audited pages use the shared error state", () => {
	const pages = {
		academics: "src/app/dashboard/academics/page.tsx",
		skills: "src/app/dashboard/skills/page.tsx",
		placements: "src/app/dashboard/placements/page.tsx",
		assignments: "src/components/assignments/AssignmentStudentPanel.tsx",
	}
	for (const [name, file] of Object.entries(pages)) {
		const src = read(file)
		it(`${name}: loads via useApiResource with friendly errors and renders ErrorState`, () => {
			assert.match(src, /useApiResource</)
			assert.match(src, /friendlyErrors: true/)
			assert.match(src, /<ErrorState/)
			assert.match(src, /isRetryableStatus\(/)
			// the old pattern surfaced err.message from the load straight to the page
			assert.doesNotMatch(src, /setError\(\s*err instanceof ApiError \? err\.message/)
			assert.doesNotMatch(src, /e instanceof ApiError \? e\.message : "Failed to load assignments"/)
		})
	}

	it("skills: the empty state is only reachable when the list loaded", () => {
		const s = read(pages.skills)
		const err = s.indexOf("{list.error ? (")
		const empty = s.lastIndexOf("No skills claimed yet")
		assert.ok(err > 0 && empty > err, "error branch must come before the empty-state branch")
	})

	it("placements: tab content (and its empty states) is hidden while a load failed", () => {
		const s = read(pages.placements)
		assert.match(s, /\{!loadFailure && tab === "open" && \(/)
		assert.match(s, /\{!loadFailure && tab === "mine" && \(/)
	})

	it("assignments: the classroom box still refreshes the list without unmounting", () => {
		const s = read(pages.assignments)
		assert.match(s, /onSubmitted=\{list\.reload\}/)
		assert.match(s, /if \(list\.loading && !list\.data\)/)
	})
})

describe("H5: contrast fixes are targeted", () => {
	it("academics: no text-amber-400; every GPA shade has a dark variant", () => {
		const s = read("src/app/dashboard/academics/page.tsx")
		const fn = s.slice(s.indexOf("function gpaColor"), s.indexOf("const LOAD_ERROR"))
		assert.doesNotMatch(fn, /text-amber-400/)
		for (const shade of ["emerald", "amber", "red"]) assert.match(fn, new RegExp(`"text-${shade}-700 dark:text-${shade}-\\d00"`))
	})

	it("overview: the Holiday chip is no longer rose-300 in light mode", () => {
		const s = read("src/app/dashboard/page.tsx")
		assert.match(s, /holiday: "bg-rose-500\/15 text-rose-700 dark:text-rose-300"/)
		const map = s.slice(s.indexOf("const EVENT_CATEGORY_STYLE"), s.indexOf("function eventDay"))
		for (const line of map.split("\n").filter((l) => l.includes(": \"bg-"))) assert.match(line, /text-\w+-[78]00 dark:text-\w+-300/)
	})

	it("placement analytics: the accent KPI card has dark-mode colours", () => {
		const s = read("src/components/placement-analytics/PlacementAnalyticsPanel.tsx")
		assert.match(s, /"border-green-200 bg-green-50 dark:border-emerald-500\/30 dark:bg-emerald-500\/10"/)
		assert.doesNotMatch(s.slice(s.indexOf("function Kpi")), /text-gray-400/)
	})
})

// Every <label htmlFor={`${fid}-x`}> must point at exactly one control with
// id={`${fid}-x`} in the same file, and vice versa (ids unique per component).
function linkedPairs(src) {
	const fors = [...src.matchAll(/htmlFor=\{`\$\{(\w+)\}-([\w-]+)`\}/g)].map((m) => `${m[1]}-${m[2]}`)
	const ids = [...src.matchAll(/\bid=\{`\$\{(\w+)\}-([\w-]+)`\}/g)].map((m) => `${m[1]}-${m[2]}`)
	return { fors, ids }
}

describe("H3: labels are linked to their controls", () => {
	// [file, number of label/control pairs expected] - from the audit inventory.
	const FILES = [
		["src/app/dashboard/drives/page.tsx", 10], // New Drive: all 10 fields
		["src/app/dashboard/internships/page.tsx", 10],
		["src/app/dashboard/eca/page.tsx", 5],
		["src/app/dashboard/projects/page.tsx", 5],
		["src/app/dashboard/skills/page.tsx", 3],
		["src/app/dashboard/attendance/page.tsx", 3],
		["src/app/dashboard/gradebook/page.tsx", 11],
		["src/app/dashboard/users/page.tsx", 8],
		["src/app/dashboard/announcements/page.tsx", 3],
		["src/app/dashboard/calendar/page.tsx", 6],
		["src/app/dashboard/departments/page.tsx", 4],
		["src/components/doubts/DoubtStudentPanel.tsx", 2],
		["src/components/doubts/SectionPicker.tsx", 2],
		["src/components/studyhub/SectionPicker.tsx", 2],
	]
	for (const [file, n] of FILES) {
		it(`${file}: ${n} linked pairs, ids unique`, () => {
			const { fors, ids } = linkedPairs(read(file))
			assert.equal(fors.length, n, "label count")
			assert.deepEqual([...fors].sort(), [...ids].sort(), "every label has its control and vice versa")
			assert.equal(new Set(ids).size, ids.length, "unique ids")
			assert.doesNotMatch(read(file), /<label className="[^"]*">[^<]*<\/label>\s*<(input|select|textarea)\b/, "no unlinked sibling label left")
		})
	}

	it("the New Drive form names each field", () => {
		const s = read("src/app/dashboard/drives/page.tsx")
		for (const key of ["company", "role-title", "location", "package-lpa", "min-cgpa", "min-attendance", "min-verified-projects", "deadline", "required-skills-comma", "description"])
			assert.match(s, new RegExp(`htmlFor=\\{\`\\$\\{fid\\}-${key}\`\\}`), key)
	})

	it("pickers without a visible label now wrap each select in one", () => {
		for (const f of ["analytics", "leaveod", "timetable"]) {
			const s = read(`src/components/${f}/SectionPicker.tsx`)
			assert.equal((s.match(/<label className="flex flex-col/g) || []).length, 2, f)
			assert.match(s, /Department\s*<select/, f)
			assert.match(s, /Section\s*<select/, f)
		}
	})

	it("controls without room for a visible label carry an aria-label", () => {
		const cases = [
			["src/app/dashboard/users/page.tsx", ["aria-label={`Section for ${u.full_name}`}"]],
			["src/components/admin/RoleChangeControl.tsx", ["aria-label={`Role for ${user.full_name}`}"]],
			["src/components/admin/BulkImportPanel.tsx", ['aria-label="CSV file to import"']],
			["src/app/dashboard/audit/page.tsx", ['aria-label="Filter by action"']],
			["src/components/recruiter/RecruiterCandidatesPanel.tsx", ['aria-label="Filter by drive"', 'aria-label="Filter by status"']],
			["src/components/leaveod/LeaveStaffPanel.tsx", ['aria-label="Filter requests by status"']],
			["src/app/dashboard/mentor/page.tsx", ['aria-label="Your question for the AI mentor"']],
		]
		for (const [file, labels] of cases) for (const l of labels) assert.ok(read(file).includes(l), `${file}: ${l}`)
	})
})
