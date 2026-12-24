import { expect, test, type Browser, type Page } from "@playwright/test";

/**
 * CA-10 Oversight & Reports - browser workflow against a LOCAL stack:
 * backend ANALYTICS_COMMUNICATION_ENABLED=true with institute A listed in
 * ANALYTICS_COMMUNICATION_TENANT_IDS, frontend built with
 * NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED=true. Accounts from
 * backend/scripts/seed_ca08_e2e.py (synthetic; supplied through the
 * environment, never committed):
 *   E2E_ADMIN_A_EMAIL, E2E_TEACHER_A_EMAIL, E2E_STUDENT_A_EMAIL,
 *   E2E_STUDENT_A2_EMAIL, E2E_TPO_B_EMAIL, E2E_PASSWORD
 * Each run creates a uniquely named department + section, so it can be
 * repeated on the same database.
 */

const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/$/, "");
const FRONTEND_ORIGIN = new URL(process.env.FRONTEND_URL || "http://localhost:3000").origin;
const ADMIN = process.env.E2E_ADMIN_A_EMAIL || "";
const TEACHER = process.env.E2E_TEACHER_A_EMAIL || "";
const STUDENT = process.env.E2E_STUDENT_A_EMAIL || "";
const STUDENT2 = process.env.E2E_STUDENT_A2_EMAIL || "";
const TPO_B = process.env.E2E_TPO_B_EMAIL || "";
const STUDENT_C = process.env.E2E_STUDENT_C_EMAIL || "";
// Seeded admin e-mail "admin-a-<run>@<domain>" -> institute A's slug "ca08-e2e-a-<run>".
const SLUG_A = `ca08-e2e-a-${(ADMIN.match(/^admin-a-(\d+)@/) || [])[1] ?? ""}`;
const PASSWORD = process.env.E2E_PASSWORD || "";
const RUN = Date.now().toString().slice(-6);
const DEPT = `E2E Oversight ${RUN}`;

async function login(page: Page, email: string) {
	const res = await page.request.post(`${API_URL}/v1/auth/login`, {
		form: { username: email, password: PASSWORD },
		headers: { Origin: FRONTEND_ORIGIN },
	});
	expect(res.ok(), `login ${email}: ${res.status()}`).toBeTruthy();
}

async function as(browser: Browser, email: string) {
	const ctx = await browser.newContext();
	const page = await ctx.newPage();
	await login(page, email);
	return { ctx, page };
}

function watchErrors(page: Page) {
	const errors: string[] = [];
	page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
	page.on("console", (m) => {
		if (m.type() === "error" && !m.text().includes("Failed to load resource")) errors.push(`console: ${m.text()}`);
	});
	return errors;
}

type Note = { type: string; title: string };

async function notes(page: Page): Promise<Note[]> {
	return api<Note[]>(page, "GET", "/notifications?limit=100");
}

async function api<T>(page: Page, method: "GET" | "POST" | "PATCH", path: string, data?: unknown): Promise<T> {
	const res = await page.request.fetch(`${API_URL}/v1${path}`, { method, data, headers: { Origin: FRONTEND_ORIGIN } });
	expect(res.ok(), `${method} ${path}: ${res.status()} ${await res.text()}`).toBeTruthy();
	return (await res.json()) as T;
}

async function openTab(page: Page, name: string) {
	await page.getByRole("tab", { name }).click();
	await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
	await page.waitForLoadState("networkidle").catch(() => {});
	await expect(page.getByRole("tabpanel").getByRole("alert")).toHaveCount(0);
}

test.beforeAll(() => {
	const missing = Object.entries({ E2E_ADMIN_A_EMAIL: ADMIN, E2E_TEACHER_A_EMAIL: TEACHER, E2E_STUDENT_A_EMAIL: STUDENT, E2E_STUDENT_A2_EMAIL: STUDENT2, E2E_TPO_B_EMAIL: TPO_B, E2E_STUDENT_C_EMAIL: STUDENT_C, E2E_PASSWORD: PASSWORD })
		.filter(([, v]) => !v)
		.map(([k]) => k);
	if (missing.length) throw new Error("Missing environment variables: " + missing.join(", "));
});

test.describe.configure({ mode: "serial" });

test("admin grants HOD access, reviews reports, exports and the audit trail", async ({ page }) => {
	test.setTimeout(240_000);
	const errors = watchErrors(page);
	await login(page, ADMIN);

	// Setup through the existing admin API: a department with one section and both students in it.
	const dept = await api<{ id: number }>(page, "POST", "/admin/departments", { name: DEPT, code: `E${RUN}` });
	const sec = await api<{ id: number }>(page, "POST", `/admin/departments/${dept.id}/sections`, { name: `S-${RUN}` });
	const students = await api<{ id: number; email: string }[]>(page, "GET", "/admin/users?role=student&limit=200");
	for (const email of [STUDENT, STUDENT2]) {
		const s = students.find((u) => u.email === email);
		expect(s, email).toBeTruthy();
		await api(page, "PATCH", `/admin/users/${s!.id}/section`, { section_id: sec.id });
	}

	// Nav entry -> page with all admin tabs.
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /Oversight & Reports/ }).first().click();
	await expect(page.getByRole("heading", { name: "Oversight & Reports" })).toBeVisible();
	for (const tab of ["Institute", "Departments", "Reports", "Audit history", "Access"]) await openTab(page, tab);

	// Grant HOD access to the teacher for the new department.
	await openTab(page, "Access");
	const teacherValue = await page.getByLabel("Teacher").locator("option", { hasText: TEACHER }).getAttribute("value");
	expect(teacherValue, "teacher listed").toBeTruthy();
	await page.getByLabel("Teacher").selectOption(teacherValue!);
	await page.getByLabel("Department (for HOD access)").selectOption({ label: DEPT });
	await page.getByRole("button", { name: "Grant HOD access" }).click();
	await expect(page.getByText("HOD access granted.")).toBeVisible();
	await expect(page.getByRole("cell", { name: DEPT })).toBeVisible();

	// Institute dashboard lists the department.
	await openTab(page, "Institute");
	await expect(page.getByRole("link", { name: DEPT })).toBeVisible();

	// Reports: the student rows of the department; export uses the same filters.
	await openTab(page, "Reports");
	await page.getByRole("combobox", { name: /^Department/ }).selectOption({ label: DEPT });
	await expect(page.getByText("2 row(s)")).toBeVisible();
	const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export CSV" }).click()]);
	expect(download.suggestedFilename()).toMatch(/^attendance_student_report_\d{4}-\d{2}-\d{2}\.csv$/);
	await expect(page.getByText(/Report downloaded/)).toBeVisible();
	const csv = (await (await download.createReadStream()).toArray()).join("");
	expect(csv.split(/\r?\n/).filter(Boolean).length).toBe(3); // header + the 2 students
	// Performance report, XLSX.
	await page.getByRole("combobox", { name: /^Report/ }).selectOption("performance");
	await expect(page.getByText("2 row(s)")).toBeVisible();
	const [xlsx] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export XLSX" }).click()]);
	expect(xlsx.suggestedFilename()).toMatch(/^performance_student_report_\d{4}-\d{2}-\d{2}\.xlsx$/);
	const bytes = Buffer.concat(await (await xlsx.createReadStream()).toArray());
	expect(bytes.subarray(0, 2).toString()).toBe("PK"); // a real XLSX (zip) file
	// Grouped report: one row for the department.
	await page.getByRole("combobox", { name: /^Group by/ }).selectOption("department");
	await expect(page.getByText("1 row(s)")).toBeVisible();

	// Audit history shows the grant and the export.
	await openTab(page, "Audit history");
	await page.getByLabel("Action starts with").fill("oversight.");
	await expect(page.getByRole("cell", { name: "oversight.department_grant" }).first()).toBeVisible();
	await expect(page.getByRole("cell", { name: "oversight.export" }).first()).toBeVisible();
	await page.getByLabel("Search").fill("xlsx");
	await expect(page.getByText("oversight.department_grant")).toHaveCount(0);
	await expect(page.getByRole("cell", { name: "oversight.export" }).first()).toBeVisible();
	const [auditFile] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export CSV" }).click()]);
	expect(auditFile.suggestedFilename()).toMatch(/^audit_history_.*\.csv$/);
	await expect(page.getByText("Audit history downloaded.")).toBeVisible();
	expect(errors).toEqual([]);
});

test("principal: institute-wide, read-only; revoking removes access", async ({ page, browser }) => {
	test.setTimeout(180_000);
	await login(page, ADMIN);
	const teachers = await api<{ id: number; email: string }[]>(page, "GET", "/admin/users?role=teacher&limit=200");
	const tid = teachers.find((u) => u.email === TEACHER)!.id;
	const grant = await api<{ id: number }>(page, "POST", "/oversight/grants/principal", { user_id: tid });
	const t = await as(browser, TEACHER);
	const errors = watchErrors(t.page);
	await t.page.goto("/dashboard/oversight");
	await expect(t.page.getByText(/Principal \(read-only\) · whole institute/)).toBeVisible();
	await expect(t.page.getByRole("tab", { name: "Institute" })).toBeVisible();
	for (const hidden of ["Audit history", "Access"]) await expect(t.page.getByRole("tab", { name: hidden })).toHaveCount(0);
	await expect(t.page.getByRole("link", { name: DEPT })).toBeVisible();
	await expect(t.page.getByText("Active students")).toBeVisible();
	// Read-only: grants and audit stay admin-only on the server.
	expect((await t.page.request.post(`${API_URL}/v1/oversight/grants/principal`, { data: { user_id: tid }, headers: { Origin: FRONTEND_ORIGIN } })).status()).toBe(403);
	expect((await t.page.request.get(`${API_URL}/v1/oversight/audit`)).status()).toBe(403);
	expect(errors).toEqual([]);
	// Revoke principal: back to the HOD grant only.
	const del = await page.request.delete(`${API_URL}/v1/oversight/grants/principal/${grant.id}`, { headers: { Origin: FRONTEND_ORIGIN } });
	expect(del.status()).toBe(204);
	expect((await t.page.request.get(`${API_URL}/v1/oversight/principal/dashboard`)).status()).toBe(403);
	await t.ctx.close();
});

test("the HOD sees only their department, read-only", async ({ browser }) => {
	test.setTimeout(120_000);
	const { ctx, page } = await as(browser, TEACHER);
	const errors = watchErrors(page);
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /Oversight & Reports/ }).first().click();
	await expect(page.getByText(/Head of department \(read-only\)/)).toBeVisible();
	await expect(page.getByRole("tab", { name: "Departments" })).toBeVisible();
	await expect(page.getByRole("tab", { name: "Reports" })).toBeVisible();
	for (const hidden of ["Institute", "Audit history", "Access"]) await expect(page.getByRole("tab", { name: hidden })).toHaveCount(0);
	// The department dashboard (single department -> opened directly).
	await expect(page.getByRole("heading", { name: new RegExp(DEPT) })).toBeVisible();
	await expect(page.getByText("Students most at risk")).toBeVisible();
	// A forged tab in the URL falls back to an allowed one.
	await page.goto("/dashboard/oversight?tab=audit");
	await expect(page.getByRole("tab", { name: "Departments" })).toHaveAttribute("aria-selected", "true");
	// Another department of the same institute: denied (404), also via export.
	const admin = await as(browser, ADMIN);
	const other = await api<{ id: number }>(admin.page, "POST", "/admin/departments", { name: `E2E Other ${RUN}`, code: `O${RUN}` });
	await admin.ctx.close();
	expect((await page.request.get(`${API_URL}/v1/oversight/departments/${other.id}/dashboard`)).status()).toBe(404);
	expect((await page.request.get(`${API_URL}/v1/oversight/reports/attendance/export?department_id=${other.id}&format=csv`)).status()).toBe(404);
	const mine = await (await page.request.get(`${API_URL}/v1/oversight/departments`)).json();
	expect(mine.map((d: { name: string }) => d.name)).toEqual([DEPT]);
	// The server refuses institute-wide data even when asked directly.
	const r = await page.request.get(`${API_URL}/v1/oversight/principal/dashboard`);
	expect(r.status()).toBe(403);
	expect(errors).toEqual([]);
	await ctx.close();
});

test("students and other institutes get no oversight", async ({ browser }) => {
	test.setTimeout(120_000);
	const student = await as(browser, STUDENT);
	await student.page.goto("/dashboard");
	await expect(student.page.getByRole("link", { name: /Oversight & Reports/ })).toHaveCount(0);
	await student.page.goto("/dashboard/oversight");
	await expect(student.page.getByText("No oversight access")).toBeVisible();
	expect((await student.page.request.get(`${API_URL}/v1/oversight/reports/attendance`)).status()).toBe(403);
	await student.ctx.close();

	// Institute B is not on the allow-list: the module does not exist there.
	const tpo = await as(browser, TPO_B);
	await tpo.page.goto("/dashboard");
	await expect(tpo.page.getByRole("link", { name: /Oversight & Reports/ })).toHaveCount(0);
	expect((await tpo.page.request.get(`${API_URL}/v1/oversight/access`)).status()).toBe(404);
	await tpo.page.goto("/dashboard/oversight");
	await expect(tpo.page.getByText(/switched off for your institute/)).toBeVisible();
	await tpo.ctx.close();
});

test("notifications: leave submitted, staff cancellation, verification decision, sign-up approved", async ({ browser }) => {
	test.setTimeout(180_000);
	const student = await as(browser, STUDENT);
	const admin = await as(browser, ADMIN);
	const teacher = await as(browser, TEACHER);
	const day = new Date(Date.now() + 7 * 86400_000).toISOString().slice(0, 10);
	const leave = await api<{ id: number }>(student.page, "POST", "/leave", {
		request_type: "leave", category: "medical", title: `E2E leave ${RUN}`, start_date: day, end_date: day,
	});
	// No faculty mapping in this institute -> the active admins are told.
	expect((await notes(admin.page)).some((n) => n.type === "leave_submitted" && n.title.includes("Asha Kumar"))).toBeTruthy();
	await api(admin.page, "POST", `/leave/${leave.id}/cancel`);
	expect((await notes(student.page)).filter((n) => n.type === "leave_cancelled").length).toBeGreaterThanOrEqual(1);
	const skill = await api<{ id: number }>(student.page, "POST", "/skills", { name: `E2E Skill ${RUN}` });
	await api(teacher.page, "PATCH", `/skills/${skill.id}/decision`, { status: "verified" });
	await api(teacher.page, "PATCH", `/skills/${skill.id}/decision`, { status: "verified" }); // repeat: no 2nd notice
	const decided = (await notes(student.page)).filter((n) => n.type === "verification_decision" && n.title.includes(`E2E Skill ${RUN}`));
	expect(decided.length).toBe(1);
	// The bell shows it in the UI.
	await student.page.goto("/dashboard");
	await student.page.getByRole("button", { name: /^Notifications/ }).click();
	await expect(student.page.getByText(new RegExp(`E2E Skill ${RUN}`)).first()).toBeVisible();

	// Sign-up approved: a self-registered student is told on first login.
	const email = `signup-${RUN}@ca10-e2e.example.com`;
	const reg = await student.page.request.post(`${API_URL}/v1/auth/register`, {
		data: { email, full_name: `Signup ${RUN}`, password: PASSWORD, tenant_slug: SLUG_A }, headers: { Origin: FRONTEND_ORIGIN },
	});
	expect(reg.status(), await reg.text()).toBe(201);
	await api(admin.page, "POST", `/admin/users/${(await reg.json()).id}/approve`);
	const fresh = await as(browser, email);
	expect((await notes(fresh.page)).some((n) => n.type === "registration_approved")).toBeTruthy();
	for (const c of [student, admin, teacher, fresh]) await c.ctx.close();
});

test("legacy Users page: search and real paging", async ({ page }) => {
	test.setTimeout(240_000);
	await login(page, ADMIN);
	for (let i = 0; i < 52; i++) {
		await api(page, "POST", "/admin/users", { email: `bulk${i}-${RUN}@ca10-e2e.example.com`, full_name: `Bulk ${RUN} ${i}`, password: PASSWORD, role: "student" });
	}
	const first = page.waitForRequest((r) => /\/admin\/users\?limit=50&offset=0$/.test(r.url()));
	await page.goto("/dashboard/users");
	await first;
	await expect(page.getByText(/^1–50 of \d+$/)).toBeVisible();
	const next = page.waitForRequest((r) => /\/admin\/users\?limit=50&offset=50$/.test(r.url()));
	await page.getByRole("button", { name: "Next" }).click();
	await next;
	await expect(page.getByText(/^51–\d+ of \d+$/)).toBeVisible();
	await page.getByLabel("Search users by name or e-mail").fill(`bulk7-${RUN}`);
	await expect(page.getByText(`bulk7-${RUN}@ca10-e2e.example.com`)).toBeVisible();
	await expect(page.getByText(`bulk8-${RUN}@ca10-e2e.example.com`)).toHaveCount(0);
});

test("legacy placement sidebar: hidden only where CA-10 and Placement Hub are on", async ({ browser }) => {
	test.setTimeout(120_000);
	const a = await as(browser, STUDENT);
	await a.page.goto("/dashboard");
	await expect(a.page.getByRole("link", { name: "Placement Hub" }).first()).toBeVisible();
	await expect(a.page.locator('a[href="/dashboard/placements"]')).toHaveCount(0);
	await a.page.goto("/dashboard/placements"); // still reachable by URL
	await expect(a.page).toHaveURL(/\/dashboard\/placements$/);
	await a.ctx.close();
	// Institute C (CA-10 off): the legacy entry is unchanged.
	const c = await as(browser, STUDENT_C);
	await c.page.goto("/dashboard");
	await expect(c.page.locator('a[href="/dashboard/placements"]').first()).toBeVisible();
	await c.ctx.close();
	// Institute B TPO (CA-10 off): legacy Drives entry unchanged.
	const b = await as(browser, TPO_B);
	await b.page.goto("/dashboard");
	await expect(b.page.locator('a[href="/dashboard/drives"]').first()).toBeVisible();
	await b.ctx.close();
});

test("placement analytics exports: Placement Hub and CA-07 reports", async ({ page }) => {
	test.setTimeout(120_000);
	await login(page, ADMIN);
	const hub = await page.request.get(`${API_URL}/v1/placement/analytics/export?kind=summary`);
	expect(hub.status(), await hub.text()).toBe(200);
	for (const format of ["csv", "xlsx"]) {
		const r = await page.request.get(`${API_URL}/v1/recruitment/reports/export?kind=departments&format=${format}`);
		expect(r.status(), await r.text()).toBe(200);
		expect(r.headers()["content-disposition"]).toContain(`.${format}`);
		expect(r.headers()["cache-control"]).toContain("no-store");
	}
	const audit = await api<{ action: string }[]>(page, "GET", "/oversight/audit?action=recruitment.report_export");
	expect(audit.length).toBeGreaterThanOrEqual(2);
	// Institute B (not listed): the new export does not exist there.
	const tpoB = await page.context().browser()!.newContext();
	const pb = await tpoB.newPage();
	await login(pb, TPO_B);
	expect((await pb.request.get(`${API_URL}/v1/recruitment/reports/export?kind=summary&format=csv`)).status()).toBe(404);
	await tpoB.close();
});

test("rate limit: the HOD's export quota returns 429 and the UI explains it", async ({ browser }) => {
	test.setTimeout(180_000);
	const t = await as(browser, TEACHER);
	let limited: { status: number; retry?: string; detail?: string } | null = null;
	for (let i = 0; i < 40 && !limited; i++) {
		const r = await t.page.request.get(`${API_URL}/v1/oversight/reports/attendance/export?format=csv`);
		if (r.status() === 429) limited = { status: 429, retry: r.headers()["retry-after"], detail: (await r.json()).detail };
		else expect(r.status()).toBe(200);
	}
	expect(limited, "quota never reached").not.toBeNull();
	expect(Number(limited!.retry)).toBeGreaterThan(0);
	expect(limited!.detail).toMatch(/Too many report or export requests/);
	// The UI shows the server's message instead of failing silently. The quota is
	// a 60 s moving window, so older hits can expire at any moment: open the page,
	// fill the window from the same session, then click at once (up to 3 tries).
	await t.page.goto("/dashboard/oversight?tab=reports");
	await expect(t.page.getByRole("button", { name: "Export CSV" })).toBeEnabled();
	const message = t.page.getByText(/Too many report or export requests/).first();
	for (let attempt = 0; attempt < 3 && !(await message.isVisible()); attempt++) {
		for (let i = 0; i < 40; i++) {
			if ((await t.page.request.get(`${API_URL}/v1/oversight/reports/attendance/export?format=csv`)).status() === 429) break;
		}
		await t.page.getByRole("button", { name: "Export CSV" }).click();
		await expect(message.or(t.page.getByText(/Report downloaded/))).toBeVisible();
	}
	await expect(message).toBeVisible();
	// Another user of the same institute is not blocked by the HOD's quota.
	const admin = await as(browser, ADMIN);
	expect((await admin.page.request.get(`${API_URL}/v1/oversight/reports/attendance/export?format=csv`)).status()).toBe(200);
	await admin.ctx.close();
	await t.ctx.close();
});
