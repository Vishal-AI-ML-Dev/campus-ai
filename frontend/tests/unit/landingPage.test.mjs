// Public landing page: feature-status labels and claim guards.
// The homepage must never present a pilot or disabled feature as available,
// and must not carry claims the product cannot back (face attendance, SSO,
// uptime figures, "never hallucinated", guarantees, invented company results).
// Run: npm run test:unit
import assert from "node:assert/strict"
import { existsSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { describe, it } from "node:test"
import { fileURLToPath } from "node:url"
import { leadErrorMessage, validateLead } from "../../src/components/contactFormCore.ts"
import {
	DATA_ACCESS_NOTE,
	FAQ,
	LANDING_NAV,
	PRODUCT_AREAS,
	ROLE_CARDS,
	STATUS_LABEL,
	STEPS,
} from "../../src/components/landing/landingContent.ts"

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..")
const read = (p) => readFileSync(join(ROOT, p), "utf8")

const LANDING_FILES = [
	"src/app/page.tsx",
	"src/components/landing/landingContent.ts",
	"src/components/landing/ProductTour.tsx",
	"src/components/landing/SiteHeader.tsx",
	"src/components/landing/StatusBadge.tsx",
	"src/components/MarketingShell.tsx",
	"src/lib/marketing.ts",
]
const TOUR = "public/demo/campus-ai-tour.html"
/** Tour text without its explanatory comments. */
const tourText = () => read(TOUR).replace(/<!--[\s\S]*?-->/g, "").replace(/\/\*[\s\S]*?\*\//g, "")

const item = (name) => {
	for (const area of PRODUCT_AREAS) {
		const found = area.items.find((i) => i.name === name)
		if (found) return found
	}
	throw new Error(`no product-area item named ${name}`)
}

describe("status labels", () => {
	it("uses exactly the four approved labels", () => {
		assert.deepEqual(Object.values(STATUS_LABEL), ["Available", "Pilot", "In testing", "Planned"])
	})
	it("gives every product item a known status", () => {
		for (const area of PRODUCT_AREAS) {
			for (const i of area.items) assert.ok(i.status in STATUS_LABEL, `${i.name}: ${i.status}`)
		}
	})
	it("labels the flag-gated CA modules Pilot", () => {
		for (const name of [
			"Institute Control Center", // CA-04
			"Oversight & Reports", // CA-10
			"Classroom Workspace", // CA-05
			"My Student Hub", // CA-06
			"Placement Hub", // Placement Hub v2 (flagged off)
			"Recruitment workflows and offers", // CA-07
			"Career Intelligence", // CA-08
			"Knowledge Base", // CA-08
		]) {
			assert.equal(item(name).status, "pilot", name)
		}
	})
	it("keeps CA-08 consent and source requirements visible", () => {
		assert.match(item("Career Intelligence").detail, /consent/i)
		assert.match(item("Knowledge Base").detail, /sources/i)
		assert.match(item("Knowledge Base").detail, /pilot gates/i)
	})
	it("labels CA-09 interviews In testing and coding Planned", () => {
		assert.equal(item("AI mock interviews (text)").status, "in-testing")
		const media = item("Voice and video interviews")
		assert.equal(media.status, "in-testing")
		assert.match(media.detail, /not yet verified on real devices/i)
		const coding = item("Coding interviews")
		assert.equal(coding.status, "planned")
		assert.match(coding.detail, /drafts/i)
		assert.match(coding.detail, /no code is executed/i)
	})
	it("marks the HOD / principal experience as Pilot", () => {
		assert.equal(ROLE_CARDS.find((r) => r.id === "hods-principals")?.status, "pilot")
	})
})

describe("structure", () => {
	it("has the five product areas in order", () => {
		assert.deepEqual(
			PRODUCT_AREAS.map((a) => a.title),
			[
				"Run your institute",
				"Teach & manage classrooms",
				"Student development",
				"Placement & recruitment",
				"Career intelligence & AI",
			],
		)
	})
	it("has Build -> Practice -> Verify -> Place", () => {
		assert.deepEqual(STEPS.map((s) => s.label), ["Build", "Practice", "Verify", "Place"])
		assert.doesNotMatch(STEPS[0].text, /r[ée]sum[ée]/i)
		assert.equal(STEPS[1].status, item("AI mock interviews (text)").status)
		assert.match(STEPS[2].text, /teacher decides/i)
		assert.match(read("src/app/page.tsx"), /title="Build\. Practice\. Verify\. Place\."/)
	})
	it("covers all six roles", () => {
		assert.deepEqual(
			ROLE_CARDS.map((r) => r.title).sort(),
			["HODs and principals", "Institute administrators", "Placement teams", "Recruiters", "Students", "Teachers"],
		)
	})
	it("header links Features, Product, For Institutes, For Students, Contact", () => {
		assert.deepEqual(LANDING_NAV.map((l) => l.label), ["Features", "Product", "For Institutes", "For Students", "Contact"])
		assert.ok(LANDING_NAV.every((l) => !l.href.includes("pricing")))
		const page = read("src/app/page.tsx")
		for (const id of ["features", "product", "institutes", "students", "faq", "how-it-works", "responsible-ai"]) {
			const owner = id === "product" ? read("src/components/landing/ProductTour.tsx") : page
			assert.ok(owner.includes(`id="${id}"`), `missing section id ${id}`)
		}
	})
	it("footer and header link only to pages that exist", () => {
		const sources = read("src/components/MarketingShell.tsx") + read("src/components/landing/SiteHeader.tsx")
		const hrefs = [...sources.matchAll(/href: "(\/[a-z-]*)[#"]/g), ...sources.matchAll(/href="(\/[a-z-]*)[#"]/g)]
			.map((m) => m[1])
			.filter((h) => h !== "/")
		assert.ok(hrefs.length > 0)
		for (const href of new Set(hrefs)) {
			assert.ok(existsSync(join(ROOT, "src", "app", href.slice(1), "page.tsx")), `${href} has no page`)
		}
		assert.doesNotMatch(sources, /href[=:] ?"\/(privacy|terms)/i)
	})
})

describe("compact homepage", () => {
	const page = () => read("src/app/page.tsx")
	it("orders hero, how it works, tour, areas, roles, trust, FAQ, final CTA", () => {
		const p = page()
		const order = ['id="hero-title"', 'id="how-it-works"', "<ProductTour />", 'id="features"', 'id="roles"', 'id="responsible-ai"', 'id="faq"', 'id="cta-title"']
		const at = order.map((m) => p.indexOf(m))
		assert.ok(at.every((i) => i >= 0), `missing marker: ${order[at.indexOf(-1)]}`)
		assert.deepEqual([...at].sort((a, b) => a - b), at)
	})
	it("keeps mandatory caveats in always-visible caveat fields", () => {
		assert.match(item("Career Intelligence").caveat, /consent/i)
		assert.match(item("Knowledge Base").caveat, /pilot gates/i)
		assert.match(item("Voice and video interviews").caveat, /not yet verified on real devices/i)
		assert.match(item("Coding interviews").caveat, /drafts; no code is executed/i)
		assert.match(item("AI Mentor").caveat, /can be wrong/i)
	})
	it("renders badges and caveats outside the collapsible details", () => {
		const p = page()
		const details = p.indexOf("<details", p.indexOf('id="features"'))
		assert.ok(p.indexOf("{item.caveat}") > 0 && p.indexOf("{item.caveat}") < details)
		assert.ok(p.indexOf("<StatusBadge status={item.status} />") < details)
		assert.match(p, /What&rsquo;s included/)
	})
	it("keeps 'AI assists, people decide', the certification note and sample-data notices visible", () => {
		const p = page()
		assert.match(p, /title="AI assists\. People decide\."/)
		assert.match(p, /\{DATA_ACCESS_NOTE\}/)
		assert.match(p, /sample data/)
	})
	it("shows the sample student profile as Build -> Practice -> Verify -> Place", () => {
		const p = page()
		const hero = p.slice(p.indexOf("function HeroPreview"), p.indexOf("function RolePoints"))
		assert.deepEqual([...hero.matchAll(/>(\d · \w+)</g)].map((m) => m[1]), ["1 · Build", "2 · Practice", "3 · Verify", "4 · Place"])
		const stage = (from, to) => hero.slice(hero.indexOf(from), to ? hero.indexOf(to) : undefined)
		assert.doesNotMatch(stage("1 · Build", "2 · Practice"), /r[ée]sum[ée]/i)
		// Mock interviews are not offered yet, so the stage must carry the status label.
		assert.match(stage("2 · Practice", "3 · Verify"), /<StatusBadge status="in-testing" \/>/)
		assert.match(stage("3 · Verify", "4 · Place"), /Verified by teacher[\s\S]*AI score is advisory only/)
		assert.match(stage("4 · Place"), /Criteria set by the placement team/)
		assert.match(hero, /not a real student/)
	})
	it("removes only the two duplicate FAQ questions", () => {
		assert.equal(FAQ.length, 7)
		const qs = FAQ.map((f) => f.q)
		assert.ok(!qs.some((q) => /What do Available/.test(q)))
		assert.ok(!qs.some((q) => /Does AI make decisions/.test(q)))
	})
	it("does not turn section headings into links", () => {
		assert.doesNotMatch(page(), /<h[23][^>]*>\s*<Link/)
	})
	it("feature pages no longer promise a walkthrough", () => {
		assert.doesNotMatch(read("src/app/features/[slug]/page.tsx"), /walkthrough/i)
	})
})

describe("claim guards", () => {
	const banned = [
		[/never hallucinat/i, "never hallucinated"],
		[/99\.9/, "uptime figure"],
		[/\buptime\b/i, "uptime"],
		[/guarantee/i, "guarantee"],
		[/\bSSO\b/, "SSO"],
		[/face[- ]?(attendance|recogni|enrol)/i, "face attendance"],
		[/24\/7/, "24/7"],
		[/testimonial|trusted by/i, "testimonials / logos"],
	]
	it("homepage and marketing sources carry none of the banned claims (outside the FAQ denials)", () => {
		for (const file of LANDING_FILES) {
			let text = read(file)
			// Doc comments explain what is NOT claimed; FAQ answers deny face attendance and SSO.
			text = text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "")
			if (file.endsWith("landingContent.ts")) {
				const start = text.indexOf("export const FAQ")
				text = text.slice(0, start)
			}
			for (const [re, what] of banned) assert.doesNotMatch(text, re, `${file}: ${what}`)
		}
	})
	it("FAQ states the face-attendance, SSO, recording and coding facts plainly", () => {
		const all = FAQ.map((f) => `${f.q} ${f.a}`).join("\n")
		assert.match(all, /Face recognition attendance is not offered/)
		assert.match(all, /single sign-on[\s\S]*Not at present/)
		assert.match(all, /nothing is recorded, uploaded or stored/)
		assert.match(all, /Coding interviews are planned/)
		assert.match(all, /AI answers can be incomplete or incorrect/)
	})
	it("does not claim certification", () => {
		assert.match(DATA_ACCESS_NOTE, /not been independently audited or certified/)
	})
})

describe("product tour", () => {
	it("has no invented companies, people, results, uptime or face recognition", () => {
		const t = tourText()
		for (const [re, what] of [
			[/TCS|Infosys|KPMG|Wipro|Accenture|Acme/, "real or branded company"],
			[/LPA|CTC/, "salary / placement results"],
			[/placement rate|placed by department|overall placed/i, "placement statistics"],
			[/uptime|99\.9/i, "uptime"],
			[/face|recogni|embedding/i, "face recognition"],
			[/leave balance/i, "leave balance"],
			[/>Match</, "recruiter match percentage"],
			[/Rahul|Priya|Meera|Aman|Neha|Kabir|Sara/, "personal names"],
			[/campus-ai\.app/, "invented domain"],
			[/never hallucinat|guarantee/i, "unsupported promise"],
			[/Ranked|rank/i, "candidate ranking"],
			[/Scheduled/, "scheduled announcements (no scheduler)"],
		]) {
			assert.doesNotMatch(t, re, what)
		}
	})
	it("shows only the five available role tours and labels sample data", () => {
		const t = tourText()
		assert.match(t, /Sample data/)
		for (const role of ["student", "teacher", "tpo", "recruiter", "admin"]) assert.match(t, new RegExp(`\\n${role}:\\{`))
		assert.doesNotMatch(t, /Career Intelligence|Knowledge Base|Mock Interview|Placement Hub|Control Center/)
	})
	it("respects reduced motion and lets Escape close the parent's fullscreen view", () => {
		const t = tourText()
		assert.match(t, /prefers-reduced-motion: reduce/)
		assert.match(t, /playing=!reduceMotion/)
		assert.match(t, /postMessage\(\{type:"campus-ai-tour:escape"\},location\.origin\)/)
	})
	it("fullscreen view is a labelled modal dialog that closes on Escape and checks the message origin", () => {
		const c = read("src/components/landing/ProductTour.tsx")
		assert.match(c, /role="dialog"/)
		assert.match(c, /aria-modal="true"/)
		assert.match(c, /aria-labelledby="tour-dialog-title"/)
		assert.match(c, /event\.key === "Escape"/)
		assert.match(c, /event\.origin !== window\.location\.origin/)
		assert.match(c, /setAttribute\("inert", ""\)/)
		// Visible title and close button on the dark backdrop (white on white was the old defect).
		assert.doesNotMatch(c, /bg-white\/90/)
	})
})

describe("pricing and contact", () => {
	it("pricing is contact-only: no tiers, prices, limits or commitments", () => {
		const p = read("src/app/pricing/page.tsx").replace(/\/\*[\s\S]*?\*\//g, "")
		assert.doesNotMatch(p, /\b(SSO|SLA|popular|free|pilot|unlimited|up to|students|support|dedicated|per institute)\b/i)
		assert.match(p, /href="\/contact"/)
	})
	it("contact form explains each problem and never shows a raw server message", () => {
		const ok = { name: "A", email: "a@b.co", institute: "", role: "Other", message: "Hi" }
		assert.deepEqual(validateLead(ok), {})
		assert.deepEqual(Object.keys(validateLead({ ...ok, name: " ", email: "x@y", message: "" })), ["name", "email", "message"])
		for (const s of [null, 422, 429, 500, 503]) assert.doesNotMatch(leadErrorMessage(s), /\b\d{3}\b|server|backend|fetch|API/i)
		assert.doesNotMatch(read("src/components/ContactForm.tsx"), /err\.message/)
	})
	it("contact page and form promise no demo, reply time or walkthrough", () => {
		const t = read("src/app/contact/page.tsx") + read("src/components/ContactForm.tsx")
		assert.doesNotMatch(t, /walkthrough|get back to you|shortly|within \d|personali[sz]ed demo/i)
	})
})

describe("mobile navigation", () => {
	it("has an accessible menu button that Escape closes", () => {
		const h = read("src/components/landing/SiteHeader.tsx")
		assert.match(h, /aria-expanded=\{open\}/)
		assert.match(h, /aria-controls=\{PANEL_ID\}/)
		assert.match(h, /event\.key === "Escape"/)
		assert.match(h, /Skip to content/)
	})
})
