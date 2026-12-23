import { expect, test, type Page } from "@playwright/test";

/**
 * CA-04 Institute Control Center - browser workflow against a LOCAL stack
 * (backend INSTITUTE_ADMIN_ENABLED=true, frontend built with
 * NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED=true). Uses fresh synthetic accounts
 * supplied through the environment (never committed):
 *   E2E_ADMIN_EMAIL, E2E_TEACHER_EMAIL, E2E_PASSWORD
 * The institute must have one department with one section and at least two
 * students in it who were never enrolled. Each run creates uniquely named
 * academic years and a batch, so it can be repeated on the same database.
 */

const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/$/, "");
const FRONTEND_ORIGIN = new URL(process.env.FRONTEND_URL || "http://localhost:3000").origin;
const ADMIN = process.env.E2E_ADMIN_EMAIL || "";
const TEACHER = process.env.E2E_TEACHER_EMAIL || "";
const PASSWORD = process.env.E2E_PASSWORD || "";
const RUN = Date.now().toString().slice(-6);
// Two consecutive, unique academic years for this run (far future, no overlap).
const BASE_YEAR = 2100 + (Number(RUN) % 500) * 2;
const Y1 = `${BASE_YEAR}-a${RUN.slice(-3)}`;
const Y2 = `${BASE_YEAR + 1}-b${RUN.slice(-3)}`;
const BATCH = `E2E batch ${RUN}`;

async function login(page: Page, email: string) {
	const res = await page.request.post(`${API_URL}/v1/auth/login`, {
		form: { username: email, password: PASSWORD },
		headers: { Origin: FRONTEND_ORIGIN },
	});
	expect(res.ok(), `login ${email}: ${res.status()}`).toBeTruthy();
}

function watchErrors(page: Page) {
	const errors: string[] = [];
	page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
	page.on("console", (m) => {
		if (m.type() === "error" && !m.text().includes("Failed to load resource")) errors.push(`console: ${m.text()}`);
	});
	return errors;
}

async function openTab(page: Page, name: string) {
	await page.getByRole("tab", { name }).click();
	await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
}

test.beforeAll(() => {
	const missing = [!ADMIN && "E2E_ADMIN_EMAIL", !TEACHER && "E2E_TEACHER_EMAIL", !PASSWORD && "E2E_PASSWORD"].filter(Boolean);
	if (missing.length) throw new Error("Missing environment variables: " + missing.join(", "));
});

test("admin runs the CA-04 workflow end to end", async ({ page }) => {
	test.setTimeout(240_000);
	const errors = watchErrors(page);
	await login(page, ADMIN);

	// Nav entry (admin, flag on) leads to the control center.
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /Institute Control Center/ }).first().click();
	await expect(page.getByRole("heading", { name: "Institute Control Center" })).toBeVisible();
	await expect(page.getByText("Student strength")).toBeVisible();

	// Every tab renders without an error state.
	for (const tab of ["Users", "Institute profile", "Academic calendar", "Departments, sections & batches", "Subjects", "Faculty assignments", "Promotion & graduation", "Exports", "Overview & reports"]) {
		await openTab(page, tab);
		await page.waitForLoadState("networkidle").catch(() => {});
		// Scoped to the panel: Next.js renders its own route-announcer role="alert".
		await expect(page.getByRole("tabpanel").getByRole("alert")).toHaveCount(0);
	}

	// Institute profile.
	await openTab(page, "Institute profile");
	await page.getByLabel("City").fill("Pune");
	await page.getByRole("button", { name: "Save profile" }).click();
	await expect(page.getByText("Institute profile saved.")).toBeVisible();

	// Academic calendar: two years; invalid dates are rejected client-side.
	await openTab(page, "Academic calendar");
	await page.getByLabel("Name").fill("bad");
	await page.getByLabel("Starts").fill(`${BASE_YEAR}-07-01`);
	await page.getByLabel("Ends").fill(`${BASE_YEAR}-06-01`);
	await page.getByRole("button", { name: "Add academic year" }).click();
	await expect(page.getByText("The end date must be after the start date.")).toBeVisible();
	for (const [name, y] of [[Y1, BASE_YEAR], [Y2, BASE_YEAR + 1]] as const) {
		await page.getByLabel("Name").fill(name);
		await page.getByLabel("Starts").fill(`${y}-07-01`);
		await page.getByLabel("Ends").fill(`${y + 1}-06-30`);
		await page.getByRole("button", { name: "Add academic year" }).click();
		await expect(page.getByText(`Academic year ${name} created.`)).toBeVisible();
	}

	// Batch in the seeded department.
	await openTab(page, "Departments, sections & batches");
	await page.getByRole("button", { name: "Sections & batches" }).first().click();
	await page.getByLabel("Batch name").fill(BATCH);
	await page.getByLabel("Programme (optional)").fill(`P${RUN}`);
	await page.getByLabel("Admission year").fill("2026");
	await page.getByLabel("Length (years)").selectOption("2");
	await page.getByRole("button", { name: "Add batch" }).click();
	await expect(page.getByText(`Batch ${BATCH} created.`)).toBeVisible();

	// Enrol two never-enrolled students: preview, then confirm.
	await openTab(page, "Promotion & graduation");
	// A <label> wrapping a <select> includes the option text, so select by role + name.
	await page.getByRole("combobox", { name: "Batch", exact: true }).selectOption({ label: `${BATCH} (CSE, 0 active)` });
	await page.getByRole("checkbox", { name: /^Select / }).nth(0).check();
	await page.getByRole("checkbox", { name: /^Select / }).nth(1).check();
	await page.getByRole("combobox", { name: "Academic year", exact: true }).selectOption({ label: Y1 });
	await page.getByRole("button", { name: "Preview" }).click();
	await expect(page.getByText("Eligible (2)")).toBeVisible();
	await page.getByRole("button", { name: /Confirm: enrol 2 student/ }).click();
	await expect(page.getByText("2 student(s) enrolled.")).toBeVisible();

	// Promote the batch to the next year (whole batch scope).
	await page.getByRole("tab", { name: "Promote" }).click();
	await page.getByLabel("Apply to").selectOption("batch");
	await page.getByLabel("Current academic year").selectOption({ label: Y1 });
	await page.getByLabel("Promote to academic year").selectOption({ label: Y2 });
	const confirm = page.getByRole("button", { name: /Confirm: promote/ });
	await expect(confirm).toBeDisabled(); // no preview yet
	await page.getByRole("button", { name: "Preview" }).click();
	await expect(page.getByText("Eligible (2)")).toBeVisible();
	await expect(page.getByText("Not eligible (0)")).toBeVisible();
	await confirm.click();
	await expect(page.getByText("2 student(s) promoted.")).toBeVisible();
	await expect(page.getByRole("cell", { name: "promotion" })).toBeVisible();

	// History of one student shows promoted -> active.
	await page.getByRole("button", { name: "History" }).first().click();
	await expect(page.getByRole("cell", { name: "promoted" })).toBeVisible();
	await expect(page.getByRole("cell", { name: "active" }).first()).toBeVisible();

	// Users: correct a name.
	await openTab(page, "Users");
	await page.getByLabel("Search name or email").fill("teacher");
	await page.getByRole("button", { name: "Correct details" }).first().click();
	await page.getByLabel("Full name").fill(`E2E Teacher ${RUN}`);
	await page.getByRole("button", { name: "Save", exact: true }).click();
	await expect(page.getByText(`Saved the corrected details for E2E Teacher ${RUN}.`)).toBeVisible();

	// Reports reflect the promotion.
	await openTab(page, "Overview & reports");
	await expect(page.getByRole("cell", { name: BATCH })).toBeVisible();

	// XLSX export downloads a real workbook.
	await openTab(page, "Exports");
	const [download] = await Promise.all([
		page.waitForEvent("download"),
		page.getByRole("button", { name: "Download" }).click(),
	]);
	expect(download.suggestedFilename()).toMatch(/^institute_students_.*\.xlsx$/);
	await expect(page.getByText(/Export downloaded/)).toBeVisible();

	expect(errors, errors.join("\n")).toEqual([]);
});

test("teacher has no nav entry and is refused on the page", async ({ page }) => {
	const errors = watchErrors(page);
	await login(page, TEACHER);
	await page.goto("/dashboard");
	await expect(page.getByRole("link", { name: /Institute Control Center/ })).toHaveCount(0);
	await page.goto("/dashboard/institute-admin");
	await expect(page.getByRole("heading", { name: "This page isn't available for your role" })).toBeVisible();
	expect(errors, errors.join("\n")).toEqual([]);
});
