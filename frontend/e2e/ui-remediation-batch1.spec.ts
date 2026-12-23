import { expect, test, type Page } from "@playwright/test";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";

/**
 * UI audit run-01, remediation batch 1: H1 (error states), H5 (contrast),
 * H3 (form names). Fully OFFLINE: every request to the API origin is answered
 * inside the browser with fictitious data, and any other non-app request is
 * aborted and fails the test. No backend, accounts or AI provider is involved,
 * so this does NOT verify real backend behaviour.
 *
 * Needs a running frontend (FRONTEND_URL, default http://localhost:3000) built
 * with the default API origin (http://localhost:8000):
 *   npx next dev -p 3105
 *   $env:FRONTEND_URL="http://localhost:3105"; npx playwright test e2e/ui-remediation-batch1.spec.ts
 */

const API_ORIGIN = (process.env.UI_MOCK_API_ORIGIN || "http://localhost:8000").replace(/\/$/, "");
const API_PREFIX = "/v1";

type Role = "student" | "teacher" | "tpo" | "admin" | "recruiter";
type Reply = { status: number; body?: unknown } | "network";

const USERS: Record<Role, Record<string, unknown>> = {
	student: { id: 101, email: "student@example.test", full_name: "Asha Student", role: "student", is_active: true, section_id: 11, must_change_password: false },
	teacher: { id: 201, email: "teacher@example.test", full_name: "Ravi Teacher", role: "teacher", is_active: true, section_id: null, must_change_password: false },
	tpo: { id: 301, email: "tpo@example.test", full_name: "Meera TPO", role: "tpo", is_active: true, section_id: null, must_change_password: false },
	admin: { id: 401, email: "admin@example.test", full_name: "Kiran Admin", role: "admin", is_active: true, section_id: null, must_change_password: false },
	recruiter: { id: 501, email: "recruiter@example.test", full_name: "Dev Recruiter", role: "recruiter", is_active: true, section_id: null, must_change_password: false },
};

// Object-shaped endpoints; every other unlisted GET answers [] (an empty list).
const OBJECTS: Record<string, unknown> = {
	"/notifications/unread-count": { unread: 0 },
	"/attendance/me/summary": { total: 0, present: 0, absent: 0, late: 0, percentage: 0 },
	"/analytics/me": { student_id: 101, student_name: "Asha Student", risk_score: 0, band: "low", attendance_pct: null, cgpa: null, submission_rate: null, reasons: [], factors: [] },
	"/academics/me/summary": { cgpa: 0, total_credits: 0, semesters: [] },
};

const SAMPLE = {
	summary: { cgpa: 7.9, total_credits: 44, semesters: [{ semester: 1, sgpa: 7.5, credits: 22 }, { semester: 2, sgpa: 8.1, credits: 22 }] },
	results: [{ id: 1, student_id: 101, subject_id: 7, marks_obtained: 72, max_marks: 100, grade_point: 7.0 }],
	subjects: [{ id: 7, name: "Data Structures", code: "CS201", credits: 4, semester: 2, department_id: 1 }],
	skill: { id: 1, student_id: 101, name: "FastAPI", evidence_url: null, evidence_note: null, status: "verified", ai_score: 0.9, review_note: null },
	drive: { id: 1, company_name: "Example Tech (fictitious)", role_title: "Graduate Engineer", location: "Pune", package_lpa: 6.5, min_cgpa: 7, min_attendance: 75, min_verified_projects: 1, required_skills: null, is_open: true, deadline: null },
	assignment: { id: 1, title: "Linked lists worksheet", description: null, due_date: "2026-12-20T18:00:00Z", max_marks: 10, section_id: 11, submitted: false, submission_status: null, marks: null },
};

class MockApi {
	calls: string[] = [];
	offsite: string[] = [];
	private queues = new Map<string, Reply[]>();
	private fixed = new Map<string, Reply>();
	constructor(public role: Role) {}

	/** Answer `path` with these replies in order; the last one repeats. */
	on(path: string, ...replies: Reply[]) {
		this.queues.set(path, replies);
		return this;
	}
	set(path: string, reply: Reply) {
		this.fixed.set(path, reply);
		return this;
	}
	count(path: string) {
		return this.calls.filter((c) => c === `GET ${path}`).length;
	}

	private reply(method: string, path: string): Reply {
		if (path === "/auth/me") return { status: 200, body: USERS[this.role] };
		const q = this.queues.get(path);
		if (q && q.length) return q.length > 1 ? q.shift()! : q[0];
		const f = this.fixed.get(path);
		if (f) return f;
		if (method !== "GET") return { status: 200, body: {} };
		if (path in OBJECTS) return { status: 200, body: OBJECTS[path] };
		return { status: 200, body: [] };
	}

	async install(page: Page, base: string) {
		const appOrigin = new URL(base).origin;
		await page.context().route("**/*", async (route) => {
			const req = route.request();
			const url = req.url();
			if (url.startsWith(appOrigin)) return route.continue();
			if (url.startsWith(API_ORIGIN + "/")) {
				const cors = {
					"access-control-allow-origin": appOrigin,
					"access-control-allow-credentials": "true",
					"access-control-allow-headers": "content-type, x-request-id, x-csrf-token, authorization",
					"access-control-allow-methods": "GET, POST, PATCH, PUT, DELETE, OPTIONS",
					"x-request-id": "mock-req-1",
				};
				if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
				const u = new URL(url);
				const path = u.pathname.replace(API_PREFIX, "");
				this.calls.push(`${req.method()} ${path}`); // query strings ignored
				const r = this.reply(req.method(), path);
				if (r === "network") return route.abort("failed");
				const body = r.status >= 400 && r.body === undefined ? { detail: "Internal Server Error", request_id: "mock-req-1" } : r.body;
				return route.fulfill({ status: r.status, headers: { ...cors, "content-type": "application/json" }, body: JSON.stringify(body ?? null) });
			}
			this.offsite.push(url);
			return route.abort();
		});
	}
}

async function open(page: Page, api: MockApi, path: string, theme: "light" | "dark" = "light") {
	await page.addInitScript((t) => {
		try {
			localStorage.setItem("campus-theme", t);
		} catch {}
	}, theme);
	await api.install(page, test.info().project.use.baseURL || "http://localhost:3000");
	await page.goto(path);
	await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
	await expect(page.locator("html")).toHaveClass(theme === "dark" ? /\bdark\b/ : /^(?!.*\bdark\b).*$/);
}

function watchConsole(page: Page) {
	const errors: string[] = [];
	page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
	page.on("console", (m) => {
		if (m.type() === "error" && !m.text().includes("Failed to load resource")) errors.push(m.text());
	});
	return errors;
}

// ---------------------------------------------------------------------------
// H1 - error states
// ---------------------------------------------------------------------------

type H1Case = {
	name: string;
	route: string;
	paths: string[]; // GET paths the page loads
	ok: Record<string, unknown>; // successful bodies
	empty: Record<string, unknown>; // genuinely empty bodies
	emptyText: RegExp;
	dataText: RegExp;
	friendly: RegExp;
	setup?: (page: Page) => Promise<void>;
};

const H1: H1Case[] = [
	{
		name: "academics",
		route: "/dashboard/academics",
		paths: ["/academics/me/summary", "/academics/me/results", "/academics/subjects"],
		ok: { "/academics/me/summary": SAMPLE.summary, "/academics/me/results": SAMPLE.results, "/academics/subjects": SAMPLE.subjects },
		empty: { "/academics/me/summary": { cgpa: 0, total_credits: 0, semesters: [] }, "/academics/me/results": [], "/academics/subjects": [] },
		emptyText: /No results published yet/,
		dataText: /Data Structures \(CS201\)/,
		friendly: /We couldn't load your academic results\./,
	},
	{
		name: "skills",
		route: "/dashboard/skills",
		paths: ["/skills/me"],
		ok: { "/skills/me": [SAMPLE.skill] },
		empty: { "/skills/me": [] },
		emptyText: /No skills claimed yet/,
		dataText: /AI score: 0\.90/,
		friendly: /We couldn't load your skills\./,
	},
	{
		name: "placements",
		route: "/dashboard/placements",
		paths: ["/drives/open", "/drives/me/applications"],
		ok: { "/drives/open": [SAMPLE.drive], "/drives/me/applications": [] },
		empty: { "/drives/open": [], "/drives/me/applications": [] },
		emptyText: /No open drives right now|You have not applied to any drive yet/,
		dataText: /Example Tech \(fictitious\)/,
		friendly: /We couldn't load placements\./,
	},
	{
		name: "assignments",
		route: "/dashboard/assignments",
		paths: ["/assignments/me"],
		ok: { "/assignments/me": [SAMPLE.assignment] },
		empty: { "/assignments/me": [] },
		emptyText: /No assignments for your section yet/,
		dataText: /Linked lists worksheet/,
		friendly: /We couldn't load your assignments\./,
	},
];

for (const c of H1) {
	test.describe(`H1 ${c.name}`, () => {
		test("success shows data, no error, no empty state", async ({ page }) => {
			const api = new MockApi("student");
			for (const p of c.paths) api.set(p, { status: 200, body: c.ok[p] });
			const errors = watchConsole(page);
			await open(page, api, c.route);
			await expect(page.getByText(c.dataText).first()).toBeVisible();
			await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
			await expect(page.getByText(c.emptyText)).toHaveCount(0);
			expect(errors).toEqual([]);
			expect(api.offsite).toEqual([]);
		});

		test("genuinely empty response shows the empty state only", async ({ page }) => {
			const api = new MockApi("student");
			for (const p of c.paths) api.set(p, { status: 200, body: c.empty[p] });
			await open(page, api, c.route);
			await expect(page.getByText(c.emptyText).first()).toBeVisible();
			await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
			await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
		});

		test("500 shows a friendly announced error, no empty state; retry recovers", async ({ page }) => {
			const api = new MockApi("student");
			const failing = c.paths[0];
			for (const p of c.paths) api.set(p, { status: 200, body: c.ok[p] });
			// Fails on every attempt (dev StrictMode sends each GET twice) until switched below.
			api.set(failing, { status: 500 });
			await open(page, api, c.route);
			const alert = page.locator("main").getByRole("alert");
			await expect(alert).toBeVisible();
			await expect(alert).toContainText(c.friendly);
			await expect(alert).toContainText("Please try again in a moment.");
			await expect(alert).toContainText("mock-req-1"); // request reference
			await expect(page.getByText("Internal Server Error")).toHaveCount(0);
			await expect(page.getByText(c.emptyText)).toHaveCount(0);
			await expect(page.getByText(c.dataText)).toHaveCount(0);
			await page.screenshot({ path: shot(`H1-${c.name}-500-light.png`), fullPage: true });

			const before = api.count(failing);
			api.set(failing, { status: 200, body: c.ok[failing] });
			// keyboard: the retry button is reachable and works with Enter
			const retry = page.getByRole("button", { name: "Try again" });
			await retry.focus();
			await expect(retry).toBeFocused();
			await page.keyboard.press("Enter");
			await expect(page.getByText(c.dataText).first()).toBeVisible();
			expect(api.count(failing)).toBeGreaterThan(before);
			await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
			await page.screenshot({ path: shot(`H1-${c.name}-recovered.png`), fullPage: true });
			expect(api.offsite).toEqual([]);
		});

		test("network failure shows a connection hint; retry re-requests", async ({ page }) => {
			const api = new MockApi("student");
			for (const p of c.paths) api.set(p, { status: 200, body: c.ok[p] });
			const failing = c.paths[c.paths.length - 1];
			api.set(failing, "network");
			await open(page, api, c.route, "dark");
			const alert = page.locator("main").getByRole("alert");
			await expect(alert).toContainText("Check your connection and try again.");
			await expect(page.getByText(c.emptyText)).toHaveCount(0);
			await page.screenshot({ path: shot(`H1-${c.name}-network-dark.png`), fullPage: true });
			const before = api.count(failing);
			await page.getByRole("button", { name: "Try again" }).click();
			await expect.poll(() => api.count(failing)).toBeGreaterThan(before);
			await expect(page.locator("main").getByRole("alert")).toBeVisible(); // still failing: error stays, no empty state
			await expect(page.getByText(c.emptyText)).toHaveCount(0);
		});

		test("403 keeps the backend's message and offers no pointless retry", async ({ page }) => {
			const api = new MockApi("student");
			for (const p of c.paths) api.set(p, { status: 200, body: c.ok[p] });
			api.set(c.paths[0], { status: 403, body: { detail: "Not enough permissions", request_id: "mock-req-1" } });
			await open(page, api, c.route);
			await expect(page.locator("main").getByRole("alert")).toContainText("Not enough permissions");
			await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
			await expect(page.getByText(c.emptyText)).toHaveCount(0);
		});

		test("error state fits a 375 px screen", async ({ page }) => {
			await page.setViewportSize({ width: 375, height: 812 });
			const api = new MockApi("student");
			for (const p of c.paths) api.set(p, { status: 500 });
			await open(page, api, c.route);
			await expect(page.locator("main").getByRole("alert")).toBeVisible();
			const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
			expect(overflow).toBeLessThanOrEqual(1);
			await page.screenshot({ path: shot(`H1-${c.name}-500-375.png`), fullPage: true });
		});
	});
}

// ---------------------------------------------------------------------------
// H5 - measured contrast of the rendered colours, light and dark
// ---------------------------------------------------------------------------

type Measured = { text: string; ratio: number; required: number; fg: string; bg: string };

/** WCAG 2.x contrast of an element's text against its composited background. */
async function contrast(page: Page, selector: string): Promise<Measured[]> {
	return page.$$eval(selector, (els) => {
		const cv = document.createElement("canvas");
		cv.width = cv.height = 1;
		const ctx = cv.getContext("2d", { willReadFrequently: true })!;
		// Let the browser parse any CSS colour (oklch included) into sRGB + alpha.
		const rgba = (c: string): [number, number, number, number] => {
			ctx.clearRect(0, 0, 1, 1);
			ctx.fillStyle = "rgba(0,0,0,0)";
			ctx.fillStyle = c;
			ctx.fillRect(0, 0, 1, 1);
			const d = ctx.getImageData(0, 0, 1, 1).data;
			return [d[0], d[1], d[2], d[3] / 255];
		};
		const over = (top: number[], under: number[]) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
		const lum = (c: number[]) => {
			const [r, g, b] = c.slice(0, 3).map((v) => {
				const s = v / 255;
				return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
			});
			return 0.2126 * r + 0.7152 * g + 0.0722 * b;
		};
		return els.map((el) => {
			const layers: number[][] = [];
			for (let n: Element | null = el; n; n = n.parentElement) {
				const c = rgba(getComputedStyle(n).backgroundColor);
				if (c[3] > 0) layers.push(c);
				if (c[3] >= 1) break;
			}
			let bg = [255, 255, 255, 1];
			for (const l of layers.reverse()) bg = over(l, bg);
			const cs = getComputedStyle(el);
			const fg = over(rgba(cs.color), bg);
			const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x);
			const size = parseFloat(cs.fontSize);
			const bold = Number(cs.fontWeight) >= 700;
			const large = size >= 24 || (size >= 18.66 && bold);
			const hex = (c: number[]) => "#" + c.slice(0, 3).map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
			return { text: (el as HTMLElement).innerText.trim(), ratio: Math.round(((a + 0.05) / (b + 0.05)) * 100) / 100, required: large ? 3 : 4.5, fg: hex(fg), bg: hex(bg) };
		});
	});
}

const measurements: Record<string, Measured[]> = {};

function expectReadable(name: string, m: Measured[], minCount: number) {
	measurements[name] = m;
	expect(m.length, `${name}: elements measured`).toBeGreaterThanOrEqual(minCount);
	for (const x of m) expect(x.ratio, `${name} "${x.text}" ${x.fg} on ${x.bg}`).toBeGreaterThanOrEqual(x.required);
}

for (const theme of ["light", "dark"] as const) {
	test.describe(`H5 ${theme}`, () => {
		test("academics CGPA, SGPA, GP and credit labels", async ({ page }) => {
			const api = new MockApi("student");
			// one value per colour band: >= 8 (emerald), 6.5-8 (amber), < 6.5 (red)
			api.set("/academics/me/summary", { status: 200, body: { cgpa: 7.2, total_credits: 66, semesters: [{ semester: 1, sgpa: 8.4, credits: 22 }, { semester: 2, sgpa: 7.0, credits: 22 }, { semester: 3, sgpa: 5.9, credits: 22 }] } });
			api.set("/academics/me/results", { status: 200, body: [7.0, 9.0, 5.0].map((gp, i) => ({ id: i + 1, student_id: 101, subject_id: 7, marks_obtained: 70, max_marks: 100, grade_point: gp })) });
			api.set("/academics/subjects", { status: 200, body: SAMPLE.subjects });
			await open(page, api, "/dashboard/academics", theme);
			await expect(page.getByText("7.20")).toBeVisible();
			expectReadable(`academics-gpa-${theme}`, await contrast(page, "main p.text-4xl"), 4);
			expectReadable(`academics-gp-${theme}`, await contrast(page, "main p.text-xs.font-semibold"), 3);
			expectReadable(`academics-credits-${theme}`, await contrast(page, "main .text-4xl + p.text-xs"), 4);
			await page.screenshot({ path: shot(`H5-academics-${theme}.png`), fullPage: true });
		});

		test("overview event and audience chips (Holiday included)", async ({ page }) => {
			const api = new MockApi("student");
			api.set("/calendar", {
				status: 200,
				body: ["holiday", "exam", "event", "deadline"].map((category, i) => ({ id: i + 1, title: `Fictitious ${category}`, event_date: `2026-12-1${i}`, end_date: null, category })),
			});
			api.set("/announcements", {
				status: 200,
				body: ["all", "student", "teacher", "tpo"].map((audience, i) => ({ id: i + 1, title: `Notice ${i + 1}`, body: "Fictitious.", audience, author_id: null, created_at: "2026-12-07T09:30:00Z" })),
			});
			await open(page, api, "/dashboard", theme);
			await expect(page.getByText("Holiday", { exact: true })).toBeVisible();
			const chips = await contrast(page, "main span.rounded-full.text-xs");
			expect(chips.map((c) => c.text)).toEqual(expect.arrayContaining(["Holiday", "Exam", "Event", "Deadline", "Everyone", "Students", "Teachers", "TPOs"]));
			expectReadable(`overview-chips-${theme}`, chips, 8);
			await page.screenshot({ path: shot(`H5-overview-${theme}.png`), fullPage: true });
		});

		for (const role of ["tpo", "admin"] as const) {
			test(`placement analytics KPI cards (${role})`, async ({ page }) => {
				const api = new MockApi(role);
				api.set("/placement/analytics/overview", {
					status: 200,
					body: { total_drives: 6, open_drives: 2, closed_drives: 4, total_applications: 210, unique_applicants: 150, placed_students: 44, total_active_students: 380, placement_rate: 11.6, applicant_conversion: 29.3, avg_package: 6.2, highest_package: 18, highest_package_company: "Example Tech (fictitious)", funnel: { applied: 210, shortlisted: 90, selected: 44, rejected: 60 }, drives: [], companies: [] },
				});
				await open(page, api, "/dashboard/placement-analytics", theme);
				const placed = page.locator("main div.rounded-lg.border.p-3", { has: page.getByText("Placed", { exact: true }) });
				await expect(placed.getByText("44", { exact: true })).toBeVisible();
				const sel = "main div.rounded-lg.border.p-3 > p";
				const all = await contrast(page, sel);
				expectReadable(`placement-kpis-${role}-${theme}`, all, 15);
				expect(all.some((x) => x.text === "44")).toBe(true);
				await page.screenshot({ path: shot(`H5-placement-analytics-${role}-${theme}.png`), fullPage: true });
			});
		}
	});
}

test.afterAll(async () => {
	const { writeFileSync, mkdirSync } = await import("node:fs");
	if (!EVIDENCE || !Object.keys(measurements).length) return;
	mkdirSync(EVIDENCE, { recursive: true });
	writeFileSync(`${EVIDENCE}/H5-contrast-${test.info().workerIndex}-${Date.now()}.json`, JSON.stringify(measurements, null, 2));
});

// ---------------------------------------------------------------------------
// H3 - accessible names for every control on the audited routes
// ---------------------------------------------------------------------------

const H3_ROUTES: [Role, string][] = [
	["student", "/dashboard/eca"],
	["student", "/dashboard/internships"],
	["student", "/dashboard/skills"],
	["student", "/dashboard/projects"],
	["student", "/dashboard/doubts"],
	["student", "/dashboard/mentor"],
	["teacher", "/dashboard/attendance"],
	["teacher", "/dashboard/study-hub"],
	["teacher", "/dashboard/doubts"],
	["teacher", "/dashboard/timetable"],
	["teacher", "/dashboard/gradebook"],
	["teacher", "/dashboard/analytics"],
	["teacher", "/dashboard/leave"],
	["tpo", "/dashboard/analytics"],
	["admin", "/dashboard/users"],
	["admin", "/dashboard/departments"],
	["admin", "/dashboard/announcements"],
	["admin", "/dashboard/calendar"],
	["admin", "/dashboard/study-hub"],
	["admin", "/dashboard/doubts"],
	["admin", "/dashboard/timetable"],
	["admin", "/dashboard/leave"],
	["admin", "/dashboard/analytics"],
	["admin", "/dashboard/audit"],
	["recruiter", "/dashboard/recruiter-candidates"],
];

/** Visible controls whose name would come only from a placeholder/title (or nothing). */
async function unnamedControls(page: Page) {
	return page.evaluate(() => {
		const vis = (el: Element) => !!((el as HTMLElement).offsetWidth || (el as HTMLElement).offsetHeight || el.getClientRects().length);
		const text = (el: Element | null) => (el ? (el as HTMLElement).innerText || el.textContent || "" : "").trim();
		const out: string[] = [];
		const ids = new Map<string, number>();
		for (const el of document.querySelectorAll("main input:not([type=hidden]), main select, main textarea")) {
			if (!vis(el)) continue;
			if (el.id) ids.set(el.id, (ids.get(el.id) || 0) + 1);
			const byFor = el.id ? document.querySelectorAll(`label[for="${CSS.escape(el.id)}"]`) : [];
			const wrap = el.closest("label");
			const aria = el.getAttribute("aria-label")?.trim();
			const labelledby = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean).map((i) => text(document.getElementById(i))).join(" ").trim();
			const name = [...byFor].map(text).join(" ").trim() || text(wrap) || aria || labelledby;
			if (!name) out.push(`${el.tagName.toLowerCase()}[${(el as HTMLInputElement).type}] ph="${(el as HTMLInputElement).placeholder || ""}"`);
		}
		const dup = [...ids].filter(([, n]) => n > 1).map(([id]) => `duplicate id ${id}`);
		return [...out, ...dup];
	});
}

const AXE = (() => {
	try {
		const p = createRequire(`${process.cwd()}/package.json`).resolve("axe-core/axe.min.js");
		return existsSync(p) ? p : null;
	} catch {
		return null;
	}
})();

async function axeNames(page: Page) {
	if (!AXE) return null;
	await page.addScriptTag({ path: AXE });
	return page.evaluate(async () => {
		// @ts-expect-error injected by addScriptTag
		const r = await window.axe.run(document.querySelector("main"), { runOnly: { type: "rule", values: ["label", "select-name", "duplicate-id-aria"] } });
		return r.violations.map((v: { id: string; nodes: { target: string[] }[] }) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
	});
}

test.describe("H3 accessible names", () => {
	for (const [role, route] of H3_ROUTES) {
		test(`${role} ${route}`, async ({ page }) => {
			const api = new MockApi(role);
			api.set("/admin/departments", { status: 200, body: [{ id: 1, name: "Computer Science", code: "CSE" }] });
			api.set("/admin/users", { status: 200, body: [{ id: 102, email: "s2@example.test", full_name: "Bina Student", role: "student", is_active: true, section_id: null, approval_pending: false }] });
			const errors = watchConsole(page);
			await open(page, api, route);
			await page.waitForLoadState("networkidle").catch(() => {});
			expect(await page.locator("main input, main select, main textarea").count(), "controls rendered").toBeGreaterThan(0);
			expect(await unnamedControls(page)).toEqual([]);
			const axe = await axeNames(page);
			if (axe) expect(axe).toEqual([]);
			expect(errors).toEqual([]);
			expect(api.offsite).toEqual([]);
		});
	}

	test("tpo New Drive form: each of the 10 fields by its label", async ({ page }) => {
		const api = new MockApi("tpo");
		await open(page, api, "/dashboard/drives");
		await page.locator("main button", { hasText: "New Drive" }).click();
		const fields: [string, string][] = [
			["Company *", "input"],
			["Role title *", "input"],
			["Location", "input"],
			["Package (LPA)", "input"],
			["Min CGPA", "input"],
			["Min attendance %", "input"],
			["Min verified projects", "input"],
			["Deadline", "input"],
			["Required skills (comma-separated)", "input"],
			["Description", "textarea"],
		];
		const seen = new Set<string>();
		for (const [label, tag] of fields) {
			const control = page.getByLabel(label, { exact: true });
			await expect(control, label).toHaveCount(1);
			expect(await control.evaluate((el) => el.tagName.toLowerCase()), label).toBe(tag);
			const id = await control.getAttribute("id");
			expect(id, label).toBeTruthy();
			expect(seen.has(id!), `unique id for ${label}`).toBe(false);
			seen.add(id!);
			// clicking the visible label focuses its field
			await page.locator(`label[for="${id}"]`).click();
			await expect(control, `${label} focus via label`).toBeFocused();
		}
		// validation unchanged: an empty submit is blocked by the required fields
		const posts = () => api.calls.filter((c) => c.startsWith("POST")).length;
		await page.getByRole("button", { name: "Post drive" }).click();
		await expect(page.getByLabel("Company *", { exact: true })).toBeFocused();
		expect(posts()).toBe(0);
		expect(await unnamedControls(page)).toEqual([]);
		await page.screenshot({ path: shot("H3-new-drive-form.png"), fullPage: true });
	});
});

// ---------------------------------------------------------------------------

const EVIDENCE = process.env.UI_EVIDENCE_DIR || "";
function shot(name: string) {
	return EVIDENCE ? `${EVIDENCE}/screens/${name}` : test.info().outputPath(name);
}
