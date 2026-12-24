import { expect, test, type Page } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

/**
 * UI audit, remediation batch 2: H1 (error states), H2 (confirmations), H3
 * (form names), H4 (titles / headings), H5 (contrast), H6 (role access) and H7
 * (sign-in errors). Fully OFFLINE, like ui-remediation-batch1.spec.ts: every
 * API request is answered inside the browser with fictitious data. This proves
 * what the UI does; it does NOT prove backend authorization - see
 * backend/tests/test_role_route_matrix.py for that.
 *
 *   npx next dev -p 3105
 *   $env:FRONTEND_URL="http://localhost:3105"; npx playwright test e2e/ui-remediation-batch2.spec.ts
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

class MockApi {
	calls: string[] = [];
	/** Overrides GET /auth/me while set. */
	meReply?: Reply;
	/** JSON bodies of the writes, in order. */
	bodies: unknown[] = [];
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
		if (path === "/auth/me" && this.meReply) return this.meReply;
		if (path === "/auth/refresh") return { status: 401, body: { detail: "Not authenticated" } };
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
				if (req.method() !== "GET" && (req.headers()["content-type"] ?? "").includes("json")) this.bodies.push(req.postDataJSON());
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

const main = (page: Page) => page.locator("main");
const writes = (api: MockApi) => api.calls.filter((c) => !c.startsWith("GET "));

async function axe(page: Page, rules: string[]) {
	const p = createRequire(`${process.cwd()}/package.json`).resolve("axe-core/axe.min.js");
	expect(existsSync(p), "axe-core is required").toBeTruthy();
	await page.evaluate(readFileSync(p, "utf8")); // evaluate, not a <script>: the CSP allows it
	return page.evaluate(async (values) => {
		// @ts-expect-error injected global
		const r = await window.axe.run(document, { runOnly: { type: "rule", values } });
		return r.violations.flatMap((v: { id: string; nodes: { html: string }[] }) => v.nodes.map((n) => `${v.id}: ${n.html}`));
	}, rules);
}

const PEOPLE = [
	{ id: 201, email: "teacher@example.test", full_name: "Ravi Teacher", role: "teacher", is_active: true, section_id: null, approval_pending: false, created_at: "2026-12-07T09:30:00Z" },
	{ id: 102, email: "student2@example.test", full_name: "Bala Student", role: "student", is_active: false, section_id: null, approval_pending: true, created_at: "2026-12-07T09:30:00Z" },
];

// ---------------------------------------------------------------------------
// H1 - a failed load is announced, never shown as "nothing here", and recovers
// ---------------------------------------------------------------------------

const LOADS: { role: Role; route: string; path: string; emptyText?: RegExp }[] = [
	{ role: "admin", route: "/dashboard/users", path: "/admin/users" },
	{ role: "admin", route: "/dashboard/departments", path: "/admin/departments", emptyText: /No departments/i },
	{ role: "admin", route: "/dashboard/announcements", path: "/announcements", emptyText: /No announcements/i },
	{ role: "admin", route: "/dashboard/calendar", path: "/calendar", emptyText: /No events/i },
	{ role: "admin", route: "/dashboard/audit", path: "/audit", emptyText: /No (audit|activity|entries)/i },
	{ role: "tpo", route: "/dashboard/drives", path: "/drives", emptyText: /No drives yet/ },
	{ role: "tpo", route: "/dashboard/recruiters", path: "/recruiters", emptyText: /No companies onboarded yet|No invites yet|No drives posted yet/ },
	{ role: "teacher", route: "/dashboard/gradebook", path: "/academics/subjects", emptyText: /No subjects/i },
	{ role: "teacher", route: "/dashboard/verify", path: "/skills/queue", emptyText: /Nothing|No (pending|skill)/i },
	{ role: "teacher", route: "/dashboard/attendance", path: "/admin/departments" },
	{ role: "student", route: "/dashboard/attendance", path: "/attendance/me/summary" },
	{ role: "student", route: "/dashboard/projects", path: "/projects/me", emptyText: /No projects/i },
	{ role: "student", route: "/dashboard/eca", path: "/eca/me", emptyText: /No activities/i },
	{ role: "student", route: "/dashboard/internships", path: "/internships/me", emptyText: /No internships/i },
	{ role: "student", route: "/dashboard/mentor", path: "/mentor/conversations", emptyText: /No (saved )?(chats|conversations)/i },
];

test.describe("H1: failed loads", () => {
	for (const c of LOADS) {
		test(`${c.role} ${c.route}: 500 -> alert + retry -> recovered`, async ({ page }) => {
			const api = new MockApi(c.role).set(c.path, { status: 500 });
			await open(page, api, c.route);
			const alert = main(page).getByRole("alert").filter({ hasText: /We couldn't load/ }).first();
			await expect(alert).toBeVisible();
			await expect(main(page)).not.toContainText(/Internal Server Error|Request failed/);
			if (c.emptyText) await expect(main(page).getByText(c.emptyText)).toHaveCount(0);
			api.set(c.path, { status: 200, body: c.path in OBJECTS ? OBJECTS[c.path] : [] });
			const before = api.count(c.path);
			// Lists that failed separately (Users: accounts, sign-up requests) are retried separately.
			const failed = main(page).getByRole("alert").filter({ hasText: /We couldn't load/ });
			for (let left = await failed.count(); left > 0; left--) {
				await failed.first().getByRole("button", { name: /try again/i }).click();
				await expect(failed).toHaveCount(left - 1);
			}
			expect(api.count(c.path)).toBeGreaterThan(before);
			expect(api.offsite).toEqual([]);
		});
	}

	test("a server failure while checking the session does not sign the user out", async ({ page }) => {
		const api = new MockApi("student");
		api.meReply = { status: 503 };
		await open(page, api, "/dashboard/skills");
		await expect(page).toHaveURL(/\/dashboard\/skills$/);
		api.meReply = undefined;
		await page.getByRole("button", { name: /try again/i }).click();
		await expect(page.getByRole("heading", { level: 1, name: /skills/i })).toBeVisible();
	});

	test("a 401 while checking the session still goes to sign-in", async ({ page }) => {
		const api = new MockApi("student");
		api.meReply = { status: 401, body: { detail: "Not authenticated" } };
		await open(page, api, "/dashboard/skills");
		await expect(page).toHaveURL(/\/login/);
	});
});

// ---------------------------------------------------------------------------
// H2 - destructive actions ask first and are sent once
// ---------------------------------------------------------------------------

const DESTRUCTIVE: { name: string; role: Role; route: string; data: Record<string, unknown>; trigger: RegExp; confirm: RegExp; call: string }[] = [
	{ name: "disable a user", role: "admin", route: "/dashboard/users", data: { "/admin/users": PEOPLE }, trigger: /^Disable Ravi Teacher/, confirm: /^Yes, disable/, call: "PATCH /admin/users/201/status" },
	{ name: "delete a mentor chat", role: "student", route: "/dashboard/mentor", data: { "/mentor/conversations": [{ id: 5, title: "Resume tips", created_at: "2026-12-07T09:30:00Z", updated_at: "2026-12-07T09:30:00Z" }] }, trigger: /^Delete chat: Resume tips/, confirm: /^Yes, delete/, call: "DELETE /mentor/conversations/5" },
	{ name: "delete a skill claim", role: "student", route: "/dashboard/skills", data: { "/skills/me": [{ id: 9, student_id: 101, name: "FastAPI", evidence_url: null, evidence_note: null, status: "pending", ai_score: null, review_note: null }] }, trigger: /^Delete/, confirm: /^Yes/, call: "DELETE /skills/9" },
];

test.describe("H2: confirmations", () => {
	for (const c of DESTRUCTIVE) {
		test(`${c.name}: asks, can be cancelled, sends one request`, async ({ page }) => {
			const api = new MockApi(c.role);
			for (const [p, body] of Object.entries(c.data)) api.set(p, { status: 200, body });
			await open(page, api, c.route);
			const trigger = main(page).getByRole("button", { name: c.trigger });
			await trigger.click();
			expect(writes(api)).toEqual([]);
			await expect(main(page).getByRole("button", { name: "Cancel" })).toBeFocused();
			await page.keyboard.press("Escape");
			await expect(trigger).toBeFocused();
			expect(writes(api)).toEqual([]);
			await trigger.click();
			// Two clicks in the same task: the second must not send again.
			await main(page).getByRole("button", { name: c.confirm }).evaluate((b: HTMLButtonElement) => { b.click(); b.click(); });
			await expect.poll(() => writes(api)).toEqual([c.call]);
			await page.waitForTimeout(300);
			expect(writes(api)).toEqual([c.call]);
		});
	}
});

const roleSelect = (page: Page) => main(page).getByRole("combobox", { name: "Role for Ravi Teacher" });
const roleQuestion = (page: Page) => main(page).getByRole("group", { name: /^Change Ravi Teacher/ });

test.describe("H2: changing a user's role", () => {
	const ROLE_CALL = "PATCH /admin/users/201/role";
	async function start(page: Page, ...replies: Reply[]) {
		const api = new MockApi("admin").set("/admin/users", { status: 200, body: PEOPLE });
		if (replies.length) api.on("/admin/users/201/role", ...replies);
		await open(page, api, "/dashboard/users");
		await expect(roleSelect(page)).toHaveValue("teacher");
		return api;
	}

	test("asks with the person and both roles, and saves nothing until confirmed", async ({ page }) => {
		const api = await start(page);
		await roleSelect(page).selectOption("admin");
		const q = roleQuestion(page);
		await expect(q).toContainText("Change Ravi Teacher (teacher@example.test) from Teacher to Admin?");
		await expect(q).toContainText("Their permissions change right away");
		await expect(main(page).getByRole("status").filter({ hasText: "Not saved yet" })).toHaveCount(1);
		await page.waitForTimeout(300);
		expect(writes(api)).toEqual([]);
		expect(await axe(page, ["label", "select-name", "button-name", "color-contrast", "aria-allowed-role"])).toEqual([]);
	});

	test("Cancel and Escape restore the role, send nothing and return focus", async ({ page }) => {
		const api = await start(page);
		for (const leave of ["button", "escape"]) {
			await roleSelect(page).selectOption("tpo");
			if (leave === "button") await roleQuestion(page).getByRole("button", { name: "Cancel" }).click();
			else await page.keyboard.press("Escape");
			await expect(roleQuestion(page)).toHaveCount(0);
			await expect(roleSelect(page)).toHaveValue("teacher");
			await expect(roleSelect(page)).toBeFocused();
		}
		expect(writes(api)).toEqual([]);
	});

	test("browsing roles with the arrow keys saves nothing; Tab reaches the question", async ({ page }) => {
		const api = await start(page);
		await roleSelect(page).focus();
		await page.keyboard.press("ArrowDown");
		await page.keyboard.press("ArrowDown");
		await expect(roleSelect(page)).toBeFocused();
		await expect(roleQuestion(page)).toContainText("to Admin?");
		await page.keyboard.press("Tab");
		await expect(roleQuestion(page).getByRole("button", { name: "Yes, change role" })).toBeFocused();
		expect(writes(api)).toEqual([]);
		// Picking the current role again withdraws the question.
		await roleSelect(page).selectOption("teacher");
		await expect(roleQuestion(page)).toHaveCount(0);
		expect(writes(api)).toEqual([]);
	});

	test("repeated clicks send one request; the result is announced", async ({ page }) => {
		const api = await start(page);
		await roleSelect(page).selectOption("tpo");
		api.set("/admin/users", { status: 200, body: [{ ...PEOPLE[0], role: "tpo" }, PEOPLE[1]] });
		await roleQuestion(page).getByRole("button", { name: "Yes, change role" }).evaluate((b: HTMLButtonElement) => { b.click(); b.click(); b.click(); });
		await expect(main(page).getByRole("status").filter({ hasText: "Ravi Teacher is now TPO (placement office) (was Teacher)." })).toBeVisible();
		await page.waitForTimeout(300);
		expect(writes(api)).toEqual([ROLE_CALL]);
		expect(api.bodies).toEqual([{ role: "tpo" }]);
		await expect(roleSelect(page)).toHaveValue("tpo");
		await expect(roleSelect(page)).toBeFocused();
	});

	const failures: [string, Reply, RegExp][] = [
		["refused by the backend", { status: 409, body: { detail: "The institute needs at least one active administrator" } }, /at least one active administrator/],
		["server error", { status: 500 }, /We couldn't change the role of Ravi Teacher\. Please try again in a moment\./],
		["network down", "network", /We couldn't change the role of Ravi Teacher\. Check your connection/],
	];
	for (const [name, reply, text] of failures) {
		test(`failed request (${name}): announced, real role shown, can be tried again`, async ({ page }) => {
			const api = await start(page, reply, { status: 200, body: {} });
			await roleSelect(page).selectOption("student");
			await roleQuestion(page).getByRole("button", { name: "Yes, change role" }).click();
			await expect(main(page).getByRole("alert").filter({ hasText: text })).toBeVisible();
			await expect(main(page).getByText(/is now Student/)).toHaveCount(0);
			await expect(roleQuestion(page)).toHaveCount(0);
			await expect(roleSelect(page)).toHaveValue("teacher");
			expect(writes(api)).toEqual([ROLE_CALL]); // no automatic retry
			await roleSelect(page).selectOption("student");
			await roleQuestion(page).getByRole("button", { name: "Yes, change role" }).click();
			await expect(main(page).getByRole("status").filter({ hasText: "Ravi Teacher is now Student" })).toBeVisible();
			await expect(main(page).getByRole("alert")).toHaveCount(0);
			expect(writes(api)).toEqual([ROLE_CALL, ROLE_CALL]);
		});
	}

	test("when the row leaves the filtered list, focus moves to the result message", async ({ page }) => {
		const api = await start(page);
		await roleSelect(page).selectOption("tpo");
		api.set("/admin/users", { status: 200, body: [PEOPLE[1]] });
		await roleQuestion(page).getByRole("button", { name: "Yes, change role" }).click();
		await expect(main(page).getByRole("status").filter({ hasText: "Ravi Teacher is now TPO" })).toBeFocused();
		expect(writes(api)).toEqual([ROLE_CALL]);
	});

	test("your own role and a pending request cannot be changed", async ({ page }) => {
		const me = { ...PEOPLE[0], id: 401, full_name: "Kiran Admin", email: "admin@example.test", role: "admin" };
		const api = new MockApi("admin").set("/admin/users", { status: 200, body: [me, PEOPLE[1]] });
		await open(page, api, "/dashboard/users");
		await expect(main(page).getByRole("combobox", { name: "Role for Kiran Admin" })).toBeDisabled();
		await expect(main(page).getByRole("combobox", { name: "Role for Bala Student" })).toBeDisabled();
	});
});

const REJECT_PAGES = [
	{ where: "old Applications page", route: "/dashboard/applications" },
	{ where: "old drive detail page", route: "/dashboard/drives/1" },
];
for (const { where, route } of REJECT_PAGES) test.describe(`H2: rejecting an application (${where})`, () => {
	const LIST = "/drives/1/applications";
	const CALL = "PATCH /drives/applications/91/status";
	const DRIVE = { id: 1, company_name: "Example Tech", role_title: "Engineer", is_open: true };
	const row = (id: number, name: string, status: string) => ({ application_id: id, student_id: id + 10, full_name: name, status, eligible: true, cgpa: 8, attendance: 90, verified_skills: 1, verified_projects: 1, note: null });
	const APPLIED = [row(91, "Asha Student", "shortlisted"), row(92, "Bala Student", "applied"), row(93, "Chitra Student", "withdrawn")];
	const REJECTED = [row(91, "Asha Student", "rejected"), APPLIED[1], APPLIED[2]];
	const button = (page: Page, name: string, nth = 0) => main(page).getByRole("button", { name, exact: true }).nth(nth);
	const dialog = (page: Page) => page.getByRole("dialog", { name: "Reject the application of Asha Student?" });

	async function start(page: Page, replies: Reply[] = [], theme: "light" | "dark" = "light") {
		const api = new MockApi("tpo").set("/drives", { status: 200, body: [DRIVE] }).set("/drives/1", { status: 200, body: DRIVE }).set(LIST, { status: 200, body: APPLIED });
		if (replies.length) api.on("/drives/applications/91/status", ...replies);
		await open(page, api, route, theme);
		if (route !== "/dashboard/applications") await main(page).getByRole("button", { name: "Applicants", exact: true }).click();
		await expect(button(page, "Reject")).toBeEnabled();
		return api;
	}

	for (const theme of ["light", "dark"] as const) {
		test(`names the application and the consequence, sends nothing (${theme})`, async ({ page }) => {
			const api = await start(page, [], theme);
			await button(page, "Reject").click();
			await expect(dialog(page)).toContainText("Example Tech — Engineer (application no. 91)");
			await expect(dialog(page)).toContainText("changes from shortlisted to Rejected, and the student is notified right away");
			await expect(dialog(page).getByRole("button", { name: "Cancel" })).toBeFocused();
			await page.waitForTimeout(300);
			expect(writes(api)).toEqual([]);
			expect(await axe(page, ["aria-dialog-name", "button-name", "color-contrast", "heading-order", "aria-valid-attr-value"])).toEqual([]);
		});
	}

	test("Cancel and Escape close it, send nothing and return focus; Tab stays inside", async ({ page }) => {
		const api = await start(page);
		for (const leave of ["button", "escape"]) {
			await button(page, "Reject").focus();
			await page.keyboard.press("Enter");
			for (let i = 0; i < 3; i++) {
				await page.keyboard.press("Tab");
				expect(await dialog(page).evaluate((d) => d.contains(document.activeElement))).toBe(true);
			}
			if (leave === "button") await dialog(page).getByRole("button", { name: "Cancel" }).click();
			else await page.keyboard.press("Escape");
			await expect(dialog(page)).toHaveCount(0);
			await expect(button(page, "Reject")).toBeFocused();
		}
		expect(writes(api)).toEqual([]);
	});

	test("repeated clicks send one request; the result is announced and focused", async ({ page }) => {
		const api = await start(page);
		await button(page, "Reject").click();
		api.set(LIST, { status: 200, body: REJECTED });
		await dialog(page).getByRole("button", { name: "Yes, reject" }).evaluate((b: HTMLButtonElement) => { b.click(); b.click(); b.click(); });
		await expect(main(page).getByRole("status").filter({ hasText: "The application of Asha Student was rejected." })).toBeFocused();
		await expect(dialog(page)).toHaveCount(0);
		await expect(button(page, "Reject")).toBeDisabled();
		await page.waitForTimeout(300);
		expect(writes(api)).toEqual([CALL]);
		expect(api.bodies).toEqual([{ status: "rejected" }]);
	});

	test("while the request runs, Escape, Cancel and further clicks do nothing", async ({ page }) => {
		const api = await start(page);
		let release = () => {};
		const held = new Promise<void>((done) => { release = done; });
		await page.route("**/drives/applications/91/status", async (route) => {
			if (route.request().method() === "PATCH") await held;
			return route.fallback();
		});
		await button(page, "Reject").click();
		await dialog(page).getByRole("button", { name: "Yes, reject" }).click();
		const saving = dialog(page).getByRole("button", { name: "Rejecting..." });
		await expect(saving).toBeFocused();
		await page.keyboard.press("Escape");
		await page.keyboard.press("Enter");
		await dialog(page).getByRole("button", { name: "Cancel" }).evaluate((b: HTMLButtonElement) => b.click());
		await expect(saving).toBeVisible();
		release();
		await expect(dialog(page)).toHaveCount(0);
		expect(writes(api)).toEqual([CALL]);
	});

	const failures: [string, Reply, RegExp][] = [
		["refused by the backend", { status: 409, body: { detail: "This application was changed by someone else. Reload and try again." } }, /changed by someone else/],
		["server error", { status: 500 }, /We couldn't reject the application of Asha Student\. Please try again in a moment\./],
		["network down", "network", /We couldn't reject the application of Asha Student\. Check your connection/],
	];
	for (const [name, reply, text] of failures) {
		test(`failed request (${name}): announced in the dialog, no false success, can be tried again`, async ({ page }) => {
			const api = await start(page, [reply, { status: 200, body: {} }]);
			await button(page, "Reject").click();
			const yes = dialog(page).getByRole("button", { name: "Yes, reject" });
			await yes.click();
			await expect(dialog(page).getByRole("alert")).toContainText(text);
			await expect(dialog(page).getByRole("alert")).not.toContainText("Internal Server Error");
			await expect(main(page).getByText(/was rejected/)).toHaveCount(0);
			await expect(yes).toBeFocused();
			expect(writes(api)).toEqual([CALL]); // no automatic retry
			await yes.click();
			await expect(main(page).getByRole("status").filter({ hasText: "was rejected" })).toBeFocused();
			expect(writes(api)).toEqual([CALL, CALL]);
		});
	}

	test("Shortlist and Select are unchanged; a withdrawn application offers no decision", async ({ page }) => {
		const api = await start(page);
		await button(page, "Shortlist", 1).click();
		await expect.poll(() => writes(api).length).toBe(1);
		await button(page, "Select", 1).click();
		await expect.poll(() => api.bodies).toEqual([{ status: "shortlisted" }, { status: "selected" }]);
		await expect(page.getByRole("dialog")).toHaveCount(0);
		for (const name of ["Shortlist", "Select", "Reject"]) await expect(button(page, name, 2)).toBeDisabled();
	});
});

test.describe("H3: dialogs and form fields", () => {
	const CANDIDATE = { application_id: 9, drive_id: 1, drive_role: "Engineer", status: "selected", full_name: "Asha Student", cgpa: 8, attendance: 90, verified_skills: [], verified_projects: 0, verified_eca: [], verified_internships: [], contact_revealed: false, email: null, recruiter_decision: "pending", recruiter_decision_note: null, has_active_offer: false };

	for (const theme of ["light", "dark"] as const) {
		test(`the offer dialog is named, keeps Tab inside, closes on Escape and returns focus (${theme})`, async ({ page }) => {
			const api = new MockApi("recruiter").set("/recruiters/me/candidates", { status: 200, body: [CANDIDATE] });
			await open(page, api, "/dashboard/recruiter-candidates", theme);
			const opener = main(page).getByRole("button", { name: "Extend offer" });
			await opener.click();
			const dialog = page.getByRole("dialog", { name: "Extend offer" });
			await expect(dialog.getByLabel("Role title")).toBeFocused();
			for (const key of ["Shift+Tab", "Tab", ...Array(9).fill("Tab")]) {
				await page.keyboard.press(key);
				expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
			}
			expect(await axe(page, ["label", "aria-dialog-name", "color-contrast", "button-name"])).toEqual([]);
			await page.keyboard.press("Escape");
			await expect(dialog).toHaveCount(0);
			await expect(opener).toBeFocused();
			expect(writes(api)).toEqual([]);
		});

		test(`field borders have at least 3:1 contrast, focused or not (${theme})`, async ({ page }) => {
			await open(page, new MockApi("admin"), "/dashboard/users", theme);
			const field = main(page).getByRole("combobox").first();
			const border = () => field.evaluate((e) => getComputedStyle(e).borderTopColor);
			await expect.poll(border).toBe("rgb(100, 116, 139)"); // 4.8:1 on white, 3.7:1 on slate-900
			await field.focus();
			await expect.poll(border).toBe("rgb(99, 102, 241)"); // 4.5:1 and 4.0:1
		});
	}
});

// ---------------------------------------------------------------------------
// H3 / H4 / H5
// ---------------------------------------------------------------------------

test("H3: the contact form's fields have names", async ({ page }) => {
	await open(page, new MockApi("student"), "/contact");
	for (const label of ["Name *", "Email *", "Institute", "I am a", "Message *"]) await expect(page.getByLabel(label, { exact: true })).toBeVisible();
	expect(await axe(page, ["label", "select-name", "duplicate-id-aria", "heading-order"])).toEqual([]);
});

const PAGES: [Role | "public", string, string][] = [
	["admin", "/dashboard", "Dashboard \u00b7 Campus AI"],
	["admin", "/dashboard/users", "Users & Roles \u00b7 Campus AI"],
	["admin", "/dashboard/calendar", "Academic Calendar \u00b7 Campus AI"],
	["admin", "/dashboard/drives", "Placement Drives \u00b7 Campus AI"],
	["teacher", "/dashboard/face-enroll", "Face Enrollment \u00b7 Campus AI"],
	["student", "/dashboard/mentor", "AI Career Mentor \u00b7 Campus AI"],
	["public", "/login", "Sign in \u00b7 Campus AI"],
	["public", "/register", "Request a student account \u00b7 Campus AI"],
];

for (const theme of ["light", "dark"] as const) {
	test(`H3-H5: titles, one h1, heading order, names and contrast (${theme})`, async ({ page }) => {
		for (const [role, route, title] of PAGES) {
			await page.context().unrouteAll({ behavior: "ignoreErrors" });
			const api = new MockApi(role === "public" ? "student" : role).set("/admin/users", { status: 200, body: PEOPLE });
			await open(page, api, route, theme);
			await page.waitForLoadState("networkidle");
			await expect(page, route).toHaveTitle(title);
			await expect(page.locator("h1"), route).toHaveCount(1);
			expect(await axe(page, ["heading-order", "label", "select-name", "color-contrast"]), `${route} ${theme}`).toEqual([]);
		}
	});
}

test("H4: an unknown address gets a real 'not found' page", async ({ page }) => {
	await open(page, new MockApi("student"), "/no-such-page");
	await expect(page.getByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
	await expect(page).toHaveTitle(/Page not found/);
});

// ---------------------------------------------------------------------------
// H6 - a page for another role is not rendered and its APIs are not called
// ---------------------------------------------------------------------------

const DENIED: [Role, string, string][] = [
	["student", "/dashboard/users", "/admin/users"],
	["student", "/dashboard/audit", "/audit"],
	["teacher", "/dashboard/institute", "/institute/dashboard"],
	["tpo", "/dashboard/gradebook", "/academics/subjects"],
	["recruiter", "/dashboard/drives", "/drives"],
	["admin", "/dashboard/recruiter-candidates", "/recruiters/me/candidates"],
	["admin", "/dashboard/skills", "/skills/me"],
];

test.describe("H6: role access", () => {
	for (const [role, route, apiPath] of DENIED) {
		test(`${role} cannot open ${route}`, async ({ page }) => {
			const api = new MockApi(role);
			await open(page, api, route);
			await expect(page.getByRole("heading", { level: 1, name: "This page isn't available for your role" })).toBeVisible();
			await page.waitForLoadState("networkidle");
			expect(api.count(apiPath)).toBe(0);
			await main(page).getByRole("link", { name: "Go to your dashboard" }).click();
			await expect(page).toHaveURL(/\/dashboard$/);
		});
	}

	test("an admin reads the drives list without the TPO's controls", async ({ page }) => {
		const drive = { id: 1, company_name: "Example Tech (fictitious)", role_title: "Graduate Engineer", location: "Pune", package_lpa: 6.5, min_cgpa: 7, min_attendance: 75, min_verified_projects: 1, required_skills: null, is_open: true, deadline: null };
		const admin = new MockApi("admin").set("/drives", { status: 200, body: [drive] });
		await open(page, admin, "/dashboard/drives");
		await expect(main(page).getByText("Graduate Engineer")).toBeVisible();
		await expect(main(page).getByRole("button", { name: /post|new drive|close|open/i })).toHaveCount(0);
		await page.context().unrouteAll({ behavior: "ignoreErrors" });
		const tpo = new MockApi("tpo").set("/drives", { status: 200, body: [drive] });
		await open(page, tpo, "/dashboard/drives");
		await expect(main(page).getByRole("button", { name: /post|new drive/i }).first()).toBeVisible();
	});
});

// ---------------------------------------------------------------------------
// H7 - sign-in errors
// ---------------------------------------------------------------------------

test.describe("H7: sign-in errors", () => {
	const cases: { name: string; reply: Reply; shows: RegExp; hint: boolean }[] = [
		{ name: "wrong password", reply: { status: 401, body: { detail: "Incorrect email or password" } }, shows: /Incorrect email or password/, hint: true },
		{ name: "rate limited", reply: { status: 429, body: { detail: "Too many attempts. Please wait a minute." } }, shows: /Too many attempts\. Please wait a minute\./, hint: false },
		{ name: "server error", reply: { status: 500, body: { detail: "psycopg.OperationalError: connection to 10.0.0.5 failed" } }, shows: /We couldn't sign you in\. Please try again in a moment\./, hint: false },
		{ name: "network down", reply: "network", shows: /We couldn't sign you in\. Check your connection/, hint: false },
	];
	for (const c of cases) {
		test(c.name, async ({ page }) => {
			const api = new MockApi("student").set("/auth/login", c.reply);
			await open(page, api, "/login");
			await page.locator("#email").fill("student@example.test");
			await page.locator("#password").fill("not-a-real-password");
			const submit = page.getByRole("button", { name: /^sign in/i });
			await submit.focus();
			await submit.evaluate((b: HTMLButtonElement) => { b.click(); b.click(); });
			const alert = page.locator("form").getByRole("alert");
			await expect(alert).toContainText(c.shows);
			await expect(alert).not.toContainText(/psycopg|10\.0\.0\.5|backend/i);
			expect(/approv/i.test((await alert.textContent()) ?? "")).toBe(c.hint);
			await expect(submit).toBeFocused();
			expect(api.calls.filter((x) => x === "POST /auth/login")).toHaveLength(1);
			await expect(page).toHaveURL(/\/login$/);
		});
	}
});
