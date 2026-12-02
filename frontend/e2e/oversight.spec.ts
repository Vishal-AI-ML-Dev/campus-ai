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
	const missing = Object.entries({ E2E_ADMIN_A_EMAIL: ADMIN, E2E_TEACHER_A_EMAIL: TEACHER, E2E_STUDENT_A_EMAIL: STUDENT, E2E_STUDENT_A2_EMAIL: STUDENT2, E2E_TPO_B_EMAIL: TPO_B, E2E_PASSWORD: PASSWORD })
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
	await page.getByLabel("Department").selectOption({ label: DEPT });
	await expect(page.getByText("2 row(s)")).toBeVisible();
	const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export CSV" }).click()]);
	expect(download.suggestedFilename()).toMatch(/^attendance_student_report_\d{4}-\d{2}-\d{2}\.csv$/);
	await expect(page.getByText(/Report downloaded/)).toBeVisible();

	// Audit history shows the grant and the export.
	await openTab(page, "Audit history");
	await page.getByLabel("Action starts with").fill("oversight.");
	await expect(page.getByRole("cell", { name: "oversight.department_grant" }).first()).toBeVisible();
	await expect(page.getByRole("cell", { name: "oversight.export" }).first()).toBeVisible();
	expect(errors).toEqual([]);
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
