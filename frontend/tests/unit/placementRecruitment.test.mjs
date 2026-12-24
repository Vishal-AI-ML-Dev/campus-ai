// CA-07 unit tests: Placements & Recruitment pure helpers + static guards on the UI
// (flag-gated nav, role-driven tabs, only /recruitment or existing /placement
// endpoints, no browser storage, no blocking dialogs, safe links, students never
// shown interviewer feedback or scores, server-computed expiry).
// Run: npm run test:unit
import assert from "node:assert/strict"
import { readdirSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import {
	ALL_TABS,
	API,
	RECRUITMENT_PATH,
	deadlineText,
	internalLink,
	isTabId,
	isoToLocalInput,
	label,
	lifecycleTone,
	localInputToIso,
	lpa,
	offerTone,
	outcomeTone,
	isAccess,
	pageInfo,
	parseYears,
	percent,
	pickTab,
	placementRecruitmentEnabled,
	query,
	safeHref,
	slotProblems,
	stageTone,
	tabsFor,
	verificationLabel,
	verificationTone,
	zoneText,
} from "../../src/components/placement-recruitment/recruitmentCore.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const DIR = join("src", "components", "placement-recruitment")
const read = (p) => readFileSync(join(ROOT, p), "utf8")
const uiFiles = readdirSync(join(ROOT, DIR)).filter((f) => /\.tsx?$/.test(f)).map((f) => join(DIR, f))
const PAGE = join("src", "app", "dashboard", "placement-recruitment", "page.tsx")

const access = (over = {}) => ({ role: "tpo", can_manage: false, is_principal: false, is_admin: false, department_ids: [], can_see_packages: false, is_recruiter: false, is_student: false, timezone: "Asia/Kolkata", ...over })

describe("build flag and tabs", () => {
	it("is on only for the exact string 'true'", () => {
		assert.equal(placementRecruitmentEnabled("true"), true)
		for (const v of [undefined, "", "1", "TRUE", "yes", "false"]) assert.equal(placementRecruitmentEnabled(v), false)
		assert.equal(RECRUITMENT_PATH, "/dashboard/placement-recruitment")
		assert.equal(API, "/recruitment")
		assert.equal(new Set(ALL_TABS.map((t) => t.id)).size, ALL_TABS.length)
	})
	it("derives tabs from the server-reported role", () => {
		assert.deepEqual(tabsFor(null), [])
		// A malformed body (e.g. [] from a proxy or a catch-all mock) means no access, never a crash.
		for (const bad of [[], {}, "", 0, { role: "student" }, { department_ids: [] }]) {
			assert.equal(isAccess(bad), false)
			assert.deepEqual(tabsFor(bad), [])
		}
		assert.equal(isAccess(access({ role: "tpo", can_manage: true })), true)
		assert.deepEqual(tabsFor(access({ is_student: true, role: "student" })), ["journey"])
		assert.deepEqual(tabsFor(access({ is_recruiter: true, role: "recruiter" })), ["recruiter"])
		assert.deepEqual(tabsFor(access({ role: "teacher", department_ids: [3] })), ["reports", "placements"])
		assert.deepEqual(tabsFor(access({ role: "teacher" })), [])
		// Principal oversight (teacher with the grant): read-only reports + records only.
		assert.deepEqual(tabsFor(access({ role: "teacher", is_principal: true })), ["reports", "placements"])
		const staff = tabsFor(access({ can_manage: true }))
		assert.ok(staff.includes("companies") && staff.includes("offers") && !staff.includes("journey"))
	})
	it("never opens a tab the role does not have", () => {
		assert.equal(pickTab("companies", ["journey"]), "journey")
		assert.equal(pickTab("offers", ["overview", "offers"]), "offers")
		assert.equal(pickTab("bogus", ["reports", "placements"]), "reports")
		assert.equal(pickTab("journey", []), null)
		assert.equal(isTabId("drives"), true)
		assert.equal(isTabId("admin"), false)
	})
})

describe("formatting", () => {
	it("drops empty query values and pages by X-Total-Count", () => {
		assert.equal(query({ q: "acme", verification: "", company_id: null, x: undefined }), "?q=acme")
		assert.equal(query({ q: "a&b" }), "?q=a%26b")
		assert.deepEqual(pageInfo(20, 20, 45), { from: 21, to: 40, hasPrev: true, hasNext: true })
	})
	it("never invents numbers", () => {
		assert.equal(lpa(null), "—")
		assert.equal(lpa(12.5), `${(12.5).toLocaleString(undefined, { maximumFractionDigits: 2 })} LPA`)
		assert.equal(percent(undefined), "—")
		assert.equal(percent(66.7), "66.7%")
		assert.equal(label(null), "—")
		assert.equal(label("in_interview"), "In interview")
		assert.equal(label("something_new"), "something new")
	})
	it("maps statuses to tones", () => {
		assert.equal(verificationTone("verified"), "green")
		assert.equal(verificationTone("rejected"), "red")
		assert.equal(verificationTone("pending"), "amber")
		assert.equal(verificationLabel("rejected"), "Rejected") // never the application wording "Not selected"
		assert.equal(verificationLabel("pending"), "Pending verification")
		assert.equal(label("verified"), "Verified")
		assert.equal(lifecycleTone("cancelled"), "red")
		assert.equal(offerTone("expired"), "red")
		assert.equal(offerTone("revoked"), "red")
		assert.equal(label("revoked"), "Revoked")
		assert.equal(label("superseded"), "Superseded by an upgrade")
		assert.equal(label("confirmed"), "Active")
		assert.equal(offerTone("accepted"), "green")
		assert.equal(stageTone("in_interview"), "indigo")
		assert.equal(outcomeTone("passed"), "green")
		assert.equal(outcomeTone(null), "slate")
	})
	it("describes deadlines from the SERVER's days_left in the INSTITUTE's time zone", () => {
		const tz = "Asia/Kolkata"
		assert.equal(deadlineText(null, "2026-12-05", "expired", tz), "Expired (deadline 2026-12-05, end of day Asia/Kolkata time)")
		assert.equal(deadlineText(0, "2026-12-05", "extended", tz), "Respond today (by 11:59 PM, Asia/Kolkata time)")
		assert.equal(deadlineText(1, "2026-12-05", "extended", tz), "Respond by tomorrow (2026-12-05, end of day Asia/Kolkata time)")
		assert.equal(deadlineText(4, "2026-12-05", "extended", tz), "Respond within 4 days (by 2026-12-05, end of day Asia/Kolkata time)")
		assert.equal(deadlineText(null, "2026-12-05", "accepted", tz), "Deadline was 2026-12-05")
		assert.equal(deadlineText(null, "2026-12-05", "revoked", tz), "Deadline was 2026-12-05")
		// Never UTC wording, never the browser zone.
		assert.ok(!deadlineText(0, "2026-12-05", "extended", tz).includes("UTC"))
		assert.equal(zoneText(null), "institute time")
	})
})

describe("schedule form feedback mirrors the server", () => {
	const now = new Date(2026, 11, 1, 9, 0)
	const base = { start: "2026-12-02T10:00", end: "2026-12-02T10:30", mode: "offline", venue: "Room 1", meetingUrl: "", reason: "", rescheduling: false }
	it("accepts a valid slot", () => {
		assert.deepEqual(slotProblems(base, now), [])
		assert.deepEqual(slotProblems({ ...base, mode: "online", venue: "", meetingUrl: "https://meet.example.com/x" }, now), [])
	})
	it("refuses bad slots", () => {
		assert.ok(slotProblems({ ...base, end: "2026-12-02T09:00" }, now).some((p) => p.includes("end after")))
		assert.ok(slotProblems({ ...base, start: "2026-11-30T10:00", end: "2026-11-30T11:00" }, now).some((p) => p.includes("future")))
		assert.ok(slotProblems({ ...base, end: "2026-12-03T10:00" }, now).some((p) => p.includes("12 hours")))
		assert.ok(slotProblems({ ...base, venue: "" }, now).some((p) => p.includes("venue")))
		assert.ok(slotProblems({ ...base, mode: "online", meetingUrl: "javascript:alert(1)" }, now).some((p) => p.includes("meeting link")))
		assert.ok(slotProblems({ ...base, rescheduling: true }, now).some((p) => p.includes("reason")))
		assert.ok(slotProblems({ ...base, start: "" }, now).length > 0)
	})
	it("round-trips local input <-> ISO", () => {
		const iso = localInputToIso("2026-12-02T10:00")
		assert.equal(iso, new Date(2026, 11, 2, 10, 0).toISOString())
		assert.equal(isoToLocalInput(iso), "2026-12-02T10:00")
		assert.equal(localInputToIso("2026-12-02"), null)
		assert.equal(isoToLocalInput(null), "")
	})
	it("parses graduation batches", () => {
		assert.deepEqual(parseYears("2027, 2026 2026"), { years: [2026, 2027], error: null })
		assert.equal(parseYears("2026, abc").error, '"abc" is not a year.')
		assert.equal(parseYears("1999").error, "Years must be between 2000 and 2100.")
		assert.deepEqual(parseYears(""), { years: [], error: null })
	})
})

describe("links", () => {
	it("renders only http(s) external links and in-app internal links", () => {
		assert.equal(safeHref("https://meet.example.com/x"), "https://meet.example.com/x")
		for (const bad of ["javascript:alert(1)", "data:text/html,x", "/relative", "", null, "ftp://x.org"]) assert.equal(safeHref(bad), null, String(bad))
		assert.equal(internalLink("/dashboard/placement-recruitment?tab=journey"), "/dashboard/placement-recruitment?tab=journey")
		for (const bad of ["https://evil.example", "//evil.example", "javascript:x", null]) assert.equal(internalLink(bad), null)
	})
})

describe("static guards", () => {
	const all = [...uiFiles, PAGE].map((f) => [f, read(f)])
	it("uses no browser storage and no blocking dialogs", () => {
		for (const [f, src] of all) {
			assert.ok(!/localStorage|sessionStorage|indexedDB/.test(src), f)
			assert.ok(!/window\.(confirm|alert|prompt)\(|[^.\w]confirm\(|[^.\w]alert\(/.test(src), f)
		}
	})
	it("calls only /recruitment or the existing /placement routes", () => {
		for (const [f, src] of all) {
			for (const m of src.matchAll(/api\.(?:get|post|put|patch|delete|getWithHeaders)(?:<[^>]*>)?\(\s*`([^`]*)`/g)) {
				assert.ok(m[1].startsWith("${API}") || m[1].startsWith("${PLACEMENT_API}") || m[1].startsWith("${path}"), `${f}: ${m[1]}`)
			}
		}
	})
	it("opens external links safely", () => {
		for (const [f, src] of all) {
			for (const m of src.matchAll(/target="_blank"[^>]*/g)) assert.ok(m[0].includes('rel="noopener noreferrer"'), f)
		}
	})
	it("never shows students interviewer feedback or scores", () => {
		const portal = read(join(DIR, "PortalPanels.tsx"))
		const journey = portal.slice(portal.indexOf("function RoundLine"), portal.indexOf("export function RecruiterPanel"))
		assert.ok(!/\.feedback|\.score|interviewer_names/.test(journey))
		const types = read(join(DIR, "recruitmentApi.ts"))
		const studentRound = types.slice(types.indexOf("export type StudentRound"), types.indexOf("export type Journey"))
		assert.ok(!/feedback|score|interviewer/.test(studentRound))
	})
	it("hides individual packages from read-only viewers and keeps offer actions server-backed", () => {
		const outcomes = read(join(DIR, "OutcomesPanels.tsx"))
		assert.ok(outcomes.includes("access.can_see_packages ? <td className={td}>{lpa(r.package_lpa)}</td> : null"))
		assert.ok(outcomes.includes("expected_version: record.version"))
		assert.ok(/o\.status === "accepted" \? \(/.test(outcomes), "revoke only for accepted offers")
		assert.ok(outcomes.includes("/revoke`") && outcomes.includes("/upgrade-approval`"))
		const insights = read(join(DIR, "InsightPanels.tsx"))
		assert.ok(insights.includes("pkgText(") && insights.includes("access.is_admin ?"))
		assert.ok(!/is_principal \? <ConfirmButton/.test(insights), "principal never gets grant controls")
		const portal = read(join(DIR, "PortalPanels.tsx"))
		assert.ok(portal.includes("/revocation-request`") && !portal.includes("/revoke`"), "recruiters only request")
		const types = read(join(DIR, "recruitmentApi.ts"))
		assert.ok(/package_lpa\?: number \| null/.test(types), "records may omit packages")
	})
	it("computes nothing authoritative on the client", () => {
		for (const [f, src] of all) {
			assert.ok(!/eligible\s*=\s*[^=]/.test(src) || f.endsWith("recruitmentApi.ts"), `${f} assigns eligibility`)
			assert.ok(!/Date\.now\(\)\s*>\s*.*expires/.test(src), `${f} computes expiry`)
		}
	})
	it("shows the nav entry only behind the build flag and the server probe", () => {
		const shell = read(join("src", "components", "AppShell.tsx"))
		assert.ok(shell.includes("useRecruitmentNavItem(user?.role)"))
		const hook = read(join(DIR, "useRecruitmentAccess.ts"))
		assert.ok(hook.includes("RECRUITMENT_BUILD_ENABLED && role !== undefined"))
		assert.ok(hook.includes("tabsFor(s.access).length > 0"))
		const page = read(PAGE)
		assert.ok(page.includes("switched off for your institute"))
	})
})
