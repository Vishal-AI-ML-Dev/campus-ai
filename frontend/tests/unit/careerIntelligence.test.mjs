// CA-08 unit tests: Career Intelligence pure helpers + static guards on the UI
// (flag-gated nav and pages, real /career endpoints only, AI content labelled,
// no browser storage, no blocking dialogs, no raw HTML). Run: npm run test:unit
import assert from "node:assert/strict"
import { readdirSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import {
	API,
	CAREER_PATH,
	KNOWLEDGE_PATH,
	NOTICE_VERSION,
	SECTION_FIELDS,
	TABS,
	blankItem,
	careerIntelligenceEnabled,
	citationLabel,
	docStatusTone,
	goalPayload,
	groundingLabel,
	indicatorLabel,
	isAccess,
	isTabId,
	moveItem,
	parseSkills,
	printable,
	query,
	safeHref,
	scoreTone,
	splitCitations,
	strengthTone,
	uploadProblem,
} from "../../src/components/career/careerCore.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const DIR = join(ROOT, "src", "components", "career")
const read = (p) => readFileSync(join(ROOT, p), "utf8")
const uiFiles = readdirSync(DIR).filter((f) => f.endsWith(".tsx") || f.endsWith(".ts")).map((f) => join("src", "components", "career", f))
const pages = ["src/app/dashboard/career/page.tsx", "src/app/dashboard/career-knowledge/page.tsx"]

describe("flag and navigation", () => {
	it("is on only for the exact string 'true'", () => {
		assert.equal(careerIntelligenceEnabled("true"), true)
		for (const v of [undefined, "", "1", "TRUE", "yes", "false"]) assert.equal(careerIntelligenceEnabled(v), false)
	})
	it("has stable paths and tabs", () => {
		assert.equal(CAREER_PATH, "/dashboard/career")
		assert.equal(KNOWLEDGE_PATH, "/dashboard/career-knowledge")
		assert.equal(API, "/career")
		assert.equal(NOTICE_VERSION, "2026-12-01")
		assert.equal(new Set(TABS.map((t) => t.id)).size, TABS.length)
		assert.ok(isTabId("mentor") && isTabId("privacy") && !isTabId("knowledge") && !isTabId(null))
	})
	it("validates the access probe", () => {
		assert.equal(isAccess({ enabled: true, role: "student", student_tools: true, knowledge_management: false, consent: null }), true)
		for (const bad of [null, {}, { enabled: false, role: "x", student_tools: true, knowledge_management: true }, "yes"]) assert.equal(isAccess(bad), false)
	})
	it("adds sidebar entries only through the server-confirmed access hook", () => {
		const shell = read("src/components/AppShell.tsx")
		assert.match(shell, /useCareerNavItems\(user\?\.role\)/)
		const hook = read("src/components/career/useCareerAccess.ts")
		assert.match(hook, /CAREER_BUILD_ENABLED && role !== undefined/)
		assert.match(hook, /s\.access\.student_tools/)
		assert.match(hook, /s\.access\.knowledge_management/)
	})
	it("pages refuse to render when the build flag is off", () => {
		for (const p of pages) assert.match(read(p), /if \(!ENABLED\)/)
		assert.match(read(pages[0]), /user\.role !== "student"/)
		assert.match(read(pages[1]), /knowledge_management/)
	})
})

describe("helpers", () => {
	it("labels grounding honestly", () => {
		assert.equal(groundingLabel("grounded").tone, "green")
		assert.match(groundingLabel("general").text, /not from institute documents/)
		assert.equal(groundingLabel("partial").tone, "amber")
		assert.match(groundingLabel("partial").text, /unverified/)
		assert.equal(groundingLabel("unverified").tone, "red")
		assert.match(groundingLabel("insufficient").text, /Not covered/)
		assert.equal(groundingLabel(undefined).text, "AI-generated")
	})
	it("renders only citations the server returned", () => {
		const parts = splitCitations("Rule A [S1] and invented [S9].", ["S1"])
		assert.deepEqual(parts.filter((p) => p.ref).map((p) => p.ref), ["S1"])
		assert.ok(!parts.some((p) => p.text.includes("S9")))
		assert.equal(citationLabel({ ref: "S2", title: "Handbook", page: 3, section: "Rules" }), "[S2] Handbook (p. 3, Rules)")
		assert.equal(citationLabel({ ref: "S1", title: "Notes", page: null, section: null }), "[S1] Notes")
	})
	it("checks uploads early", () => {
		assert.equal(uploadProblem("guide.pdf", 1000, 10), null)
		assert.equal(uploadProblem("notes.markdown", 10, 10), null)
		assert.match(uploadProblem("virus.exe", 10, 10), /Allowed/)
		assert.match(uploadProblem("a.pdf", 0, 10), /empty/)
		assert.match(uploadProblem("a.pdf", 11 * 1024 * 1024, 10), /larger/)
	})
	it("parses skills and goal payloads", () => {
		assert.deepEqual(parseSkills("Python, sql ,PYTHON\nDocker;  "), ["Python", "sql", "Docker"])
		assert.equal(parseSkills(Array.from({ length: 40 }, (_, i) => `s${i}`).join(",")).length, 25)
		assert.deepEqual(goalPayload({ goal_key: "backend", custom_title: "", custom_skills: [] }), { goal_key: "backend" })
		assert.equal(goalPayload({ goal_key: null, custom_title: "  ", custom_skills: ["C++"] }), null)
		assert.equal(goalPayload({ goal_key: null, custom_title: "Game dev", custom_skills: [] }), null)
		assert.deepEqual(goalPayload({ goal_key: null, custom_title: "Game dev", custom_skills: ["C++"] }), { custom_title: "Game dev", custom_skills: ["C++"] })
	})
	it("résumé helpers", () => {
		assert.deepEqual(moveItem([1, 2, 3], 0, 1), [2, 1, 3])
		assert.deepEqual(moveItem([1, 2, 3], 0, -1), [1, 2, 3])
		assert.deepEqual(moveItem([1, 2, 3], 2, 1), [1, 2, 3])
		const item = blankItem("projects", "x1")
		assert.deepEqual(Object.keys(item.fields), SECTION_FIELDS.projects.map((f) => f.field))
		assert.equal(item.source, "student")
		assert.equal(printable({ source: "ai_suggestion", confirmed: false }), false)
		assert.equal(printable({ source: "ai_suggestion", confirmed: true }), true)
		assert.equal(printable({ source: "profile_verified", confirmed: true }), true)
	})
	it("tones, queries and links", () => {
		assert.equal(strengthTone("strong"), "green")
		assert.equal(scoreTone(80), "green")
		assert.equal(scoreTone(10), "red")
		assert.equal(docStatusTone("failed"), "red")
		assert.equal(indicatorLabel("not_recorded"), "Not recorded")
		assert.equal(query({ a: "", b: null, c: 2, d: "x y" }), "?c=2&d=x+y")
		assert.equal(safeHref("javascript:alert(1)"), null)
		assert.equal(safeHref("https://example.org/a"), "https://example.org/a")
	})
})

describe("static guards", () => {
	const all = [...uiFiles, ...pages]
	it("uses no browser storage, blocking dialogs or raw HTML", () => {
		for (const f of all) {
			const src = read(f)
			for (const bad of ["localStorage", "sessionStorage", "window.confirm", "window.prompt", "window.alert", "indexedDB", "dangerouslySetInnerHTML"]) {
				assert.ok(!src.includes(bad), `${f} must not use ${bad}`)
			}
		}
	})
	it("calls only the CA-08 API and never sends a tenant id", () => {
		for (const f of uiFiles) {
			const src = read(f)
			assert.ok(!/tenant_id/.test(src), `${f} must not send tenant ids`)
			for (const m of src.matchAll(/api\.(?:get|post|put|patch|delete|postFile)(?:<[^>]*>)?\(\s*`([^`]+)`/g)) {
				assert.ok(m[1].startsWith("${API}/"), `${f}: unexpected endpoint ${m[1]}`)
			}
		}
	})
	it("labels AI output and explains scores", () => {
		assert.match(read("src/components/career/MentorPanel.tsx"), /<AiLabel/)
		assert.match(read("src/components/career/MentorPanel.tsx"), /<GroundingBadge/)
		assert.match(read("src/components/career/ResumePanel.tsx"), /I confirm these details are true/)
		assert.match(read("src/components/career/AtsPanel.tsx"), /How is this score calculated/)
		assert.match(read("src/components/career/InsightPanels.tsx"), /How is the Proof Score calculated/)
	})
	it("asks for consent before any AI feature is used", () => {
		assert.match(read("src/components/career/MentorPanel.tsx"), /if \(!consent\?\.ai_processing\)/)
		assert.match(read("src/components/career/AtsPanel.tsx"), /disabled=\{!consent\?\.ai_processing\}/)
		assert.match(read("src/components/career/ResumePanel.tsx"), /consent\?\.ai_processing/)
	})
})
