import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * CA-07 Placement & Recruitment Management - browser workflows against a LOCAL
 * stack (backend PLACEMENT_MANAGEMENT_ENABLED + PLACEMENT_RECRUITMENT_ENABLED with
 * institute A listed in both *_TENANT_IDS and institute B NOT listed; frontend
 * built with NEXT_PUBLIC_PLACEMENT_MANAGEMENT_ENABLED=true and
 * NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED=true). Fresh synthetic accounts come
 * from the environment (never committed):
 *   E2E_PASSWORD (shared), E2E_TPO_EMAIL, E2E_ADMIN_EMAIL, E2E_TEACHER_EMAIL,
 *   E2E_STUDENT_EMAIL (institute A, with a section/department),
 *   E2E_OTHER_STUDENT_EMAIL (institute B).
 * Every run uses unique company names, so it can be repeated on the same database.
 */

const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/$/, "");
const FRONTEND_ORIGIN = new URL(process.env.FRONTEND_URL || "http://localhost:3000").origin;
const PASSWORD = process.env.E2E_PASSWORD || "";
const TPO = process.env.E2E_TPO_EMAIL || "";
const ADMIN = process.env.E2E_ADMIN_EMAIL || "";
const TEACHER = process.env.E2E_TEACHER_EMAIL || "";
const STUDENT = process.env.E2E_STUDENT_EMAIL || "";
const OTHER = process.env.E2E_OTHER_STUDENT_EMAIL || "";
const RUN = Date.now().toString().slice(-6);
const PAGE = "/dashboard/placement-recruitment";

async function login(page: Page, email: string) {
	await page.context().clearCookies();
	const res = await page.request.post(`${API_URL}/v1/auth/login`, {
		form: { username: email, password: PASSWORD },
		headers: { Origin: FRONTEND_ORIGIN },
	});
	expect(res.ok(), `login ${email}: ${res.status()}`).toBeTruthy();
}

async function apiAs(request: APIRequestContext, email: string) {
	const res = await request.post(`${API_URL}/v1/auth/login`, { form: { username: email, password: PASSWORD } });
	expect(res.ok(), `token ${email}`).toBeTruthy();
	const headers = { Authorization: `Bearer ${(await res.json()).access_token}` };
	return {
		get: (p: string) => request.get(`${API_URL}/v1${p}`, { headers }),
		post: (p: string, data?: unknown) => request.post(`${API_URL}/v1${p}`, { headers, data }),
	};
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
	await page.getByRole("tab", { name, exact: true }).click();
	await expect(page.getByRole("tab", { name, exact: true })).toHaveAttribute("aria-selected", "true");
	await page.waitForLoadState("networkidle").catch(() => {});
}

async function confirm(page: Page, button: string) {
	await page.getByRole("button", { name: button, exact: true }).first().click();
	await page.getByRole("button", { name: "Confirm", exact: true }).click();
}

function localInput(d: Date): string {
	const p = (n: number) => String(n).padStart(2, "0");
	return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

const panel = (page: Page) => page.getByRole("tabpanel");
// Open the list row for `name` (waits for the search filter, never "the first row").
async function openRow(page: Page, name: string) {
	await panel(page).locator("tr", { hasText: name }).getByRole("button", { name: "Open", exact: true }).click();
}

test.beforeAll(() => {
	const need = { E2E_PASSWORD: PASSWORD, E2E_TPO_EMAIL: TPO, E2E_ADMIN_EMAIL: ADMIN, E2E_TEACHER_EMAIL: TEACHER, E2E_STUDENT_EMAIL: STUDENT, E2E_OTHER_STUDENT_EMAIL: OTHER };
	const missing = Object.entries(need).filter(([, v]) => !v).map(([k]) => k);
	if (missing.length) throw new Error("Missing environment variables: " + missing.join(", "));
});

test("A: company -> verification -> drive -> interview -> result -> offer -> acceptance -> placement record", async ({ page, request }) => {
	const errors = watchErrors(page);
	const company = `E2E Corp ${RUN}`;
	const student = await apiAs(request, STUDENT);
	const studentName = (await (await student.get("/auth/me")).json()).full_name as string;

	// TPO: create + verify the company in the UI.
	await login(page, TPO);
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /Placements & Recruitment/ }).first().click();
	await expect(page.getByRole("heading", { name: "Placements & Recruitment" })).toBeVisible();
	await openTab(page, "Companies");
	await page.getByRole("button", { name: "Add company" }).click();
	await page.getByLabel("Company name *").fill(company);
	await page.getByLabel("Industry").first().fill("Software");
	await page.getByRole("button", { name: "Create company" }).click();
	await expect(panel(page).getByText("It stays pending until it is verified")).toBeVisible();
	await expect(panel(page).getByRole("heading", { name: company })).toBeVisible();
	await confirm(page, "Mark verified");
	await expect(panel(page).getByText("Company verified.")).toBeVisible();

	// TPO: create + publish a drive.
	await openTab(page, "Drives & interviews");
	await page.getByRole("button", { name: "New drive" }).click();
	await page.getByLabel("Company *").selectOption({ label: `${company} (Verified)` });
	await page.getByLabel("Job title *").fill("Graduate Engineer");
	await page.getByLabel("CTC (LPA)").first().fill("9.5");
	await page.getByLabel("Vacancies").fill("4");
	await page.getByRole("button", { name: "Create draft" }).click();
	await expect(panel(page).getByRole("heading", { name: `Graduate Engineer — ${company}` })).toBeVisible();
	await confirm(page, "Publish");
	await expect(panel(page).getByText("Drive published.")).toBeVisible();

	// The student applies (existing Placement Hub route; eligibility is server-side).
	const tpo = await apiAs(request, TPO);
	const drives = await (await tpo.get(`/recruitment/drives?q=${encodeURIComponent(company)}`)).json();
	const apply = await student.post(`/placement/drives/${drives[0].id}/apply`);
	expect(apply.status(), await apply.text()).toBe(201);

	// TPO: shortlist, plan a round, schedule the interview.
	await page.reload();
	await openTab(page, "Drives & interviews");
	await page.getByPlaceholder("Search company or job title").fill(company);
	await openRow(page, company);
	await page.getByRole("button", { name: "Shortlist", exact: true }).click();
	await expect(panel(page).getByText("Application shortlisted.")).toBeVisible();
	await page.getByLabel("New round name").fill("Technical interview");
	await page.getByRole("button", { name: "Add round" }).click();
	await expect(panel(page).getByText("Round added.")).toBeVisible();
	await page.getByRole("button", { name: "Candidates", exact: true }).click();
	await page.getByLabel(studentName).check();
	await page.getByRole("button", { name: /Add 1 to round/ }).click();
	await page.getByRole("button", { name: "Schedule", exact: true }).click();
	// A different day per run: the server refuses overlapping slots for the same student.
	const start = new Date(Date.now() + (2 + (Number(RUN) % 900)) * 86_400_000);
	start.setMinutes(0, 0, 0);
	await page.getByLabel("Starts").fill(localInput(start));
	await page.getByLabel("Ends").fill(localInput(new Date(start.getTime() + 45 * 60_000)));
	await page.getByLabel("Venue").fill(`Seminar Hall ${RUN}`);
	await page.getByRole("button", { name: "Save schedule" }).click();
	await expect(panel(page).getByText(`Seminar Hall ${RUN}`)).toBeVisible();

	// Student: sees the interview (own data only).
	await login(page, STUDENT);
	await page.goto(PAGE);
	await expect(page.getByRole("heading", { name: "Upcoming interviews" })).toBeVisible();
	await expect(page.getByText(`Seminar Hall ${RUN}`).first()).toBeVisible();

	// TPO: record a confidential result, publish, select.
	await login(page, TPO);
	await page.goto(`${PAGE}?tab=drives`);
	await page.getByPlaceholder("Search company or job title").fill(company);
	await openRow(page, company);
	await page.getByRole("button", { name: "Candidates", exact: true }).click();
	await page.getByLabel(`Attendance of ${studentName}`).selectOption("present");
	// Wait for the saved row (new version) before opening the result form.
	await expect(panel(page).getByRole("row", { name: new RegExp(`${studentName}.*Present`) })).toBeVisible();
	await page.waitForLoadState("networkidle").catch(() => {});
	await page.getByRole("button", { name: "Result", exact: true }).click();
	await page.getByLabel("Outcome").selectOption("passed");
	await page.getByLabel("Confidential interviewer feedback").fill(`Secret panel note ${RUN}`);
	await page.getByLabel("Remark shown to the student").fill("Well done");
	await page.getByRole("button", { name: "Save", exact: true }).click();
	await confirm(page, "Publish results");
	await expect(panel(page).getByText("1 results published")).toBeVisible();
	await confirm(page, "Select");
	await expect(panel(page).getByText("Application selected.")).toBeVisible();

	// TPO: issue the offer.
	await openTab(page, "Offers");
	await page.getByRole("button", { name: "Issue offer" }).click();
	await page.getByLabel("Drive (verified, active company)").selectOption({ label: `${company} — Graduate Engineer` });
	await page.getByLabel("Candidate (selected or shortlisted)").selectOption({ label: `${studentName} (Selected)` });
	const due = new Date(Date.now() + 5 * 86_400_000).toISOString().slice(0, 10);
	await page.getByLabel("Respond by *").fill(due);
	await page.getByRole("button", { name: "Issue offer" }).click();
	await expect(panel(page).getByText("Offer issued; the student has been notified.")).toBeVisible();

	// Student: published result + remark visible, feedback never; accepts the offer.
	await login(page, STUDENT);
	await page.goto(PAGE);
	await expect(page.getByText("Remark: Well done").first()).toBeVisible();
	await expect(page.getByText(`Secret panel note ${RUN}`)).toHaveCount(0);
	const card = page.locator("div.rounded-xl", { hasText: `Graduate Engineer — ${company}` }).filter({ hasText: "Offer open" }).first();
	// Scenario 8 (display): the deadline is stated in the institute's time zone.
	await expect(card).toContainText("end of day Asia/Kolkata time");
	await card.getByRole("button", { name: "Accept offer" }).click();
	await card.getByRole("button", { name: "Confirm", exact: true }).click();
	await expect(page.getByText("Offer accepted. Your placement record has been created.")).toBeVisible();
	await page.reload();
	await expect(page.getByText("You are placed. Congratulations!")).toBeVisible();
	await expect(page.getByRole("cell", { name: company }).first()).toBeVisible();

	// TPO: placement record + reports.
	await login(page, TPO);
	await page.goto(`${PAGE}?tab=placements`);
	await expect(panel(page).getByRole("cell", { name: studentName }).first()).toBeVisible();
	await openTab(page, "Reports");
	await expect(panel(page).getByText("How these figures are calculated")).toBeVisible();
	await openTab(page, "Overview");
	await expect(panel(page).getByText("Placed students")).toBeVisible();

	// Scenario 1 (correction round): the TPO revokes the accepted offer with a
	// reason; the record is cancelled (kept), the student is no longer placed.
	// (Also keeps the run repeatable under the one-accepted-offer rule.)
	await openTab(page, "Offers");
	const offerRow = panel(page).locator("tr", { hasText: company }).first();
	await offerRow.getByRole("button", { name: "Revoke", exact: true }).click();
	await page.getByRole("textbox", { name: /^Reason for revoking/ }).fill("E2E: role closed by the company");
	await page.getByRole("button", { name: "Confirm", exact: true }).click();
	await expect(panel(page).getByText("Offer revoked; its placement record was cancelled and kept in history.")).toBeVisible();
	await openTab(page, "Placement records");
	await page.getByLabel("Record status filter").selectOption("cancelled");
	await expect(panel(page).getByRole("cell", { name: studentName }).first()).toBeVisible();
	await login(page, STUDENT);
	await page.goto(PAGE);
	await expect(page.getByText("This offer was revoked by the placement office").first()).toBeVisible();
	await expect(page.getByText("You are placed. Congratulations!")).toHaveCount(0);
	expect(errors, errors.join("\n")).toEqual([]);
});

test("B/H: recruiter invite + rounds view, HOD grant, role and institute boundaries", async ({ page, request }) => {
	const errors = watchErrors(page);
	const company = `E2E Hire ${RUN}`;
	const tpo = await apiAs(request, TPO);
	const c = await (await tpo.post("/recruitment/companies", { company_name: company })).json();
	expect((await tpo.post(`/recruitment/companies/${c.id}/verification`, { status: "verified" })).ok()).toBeTruthy();

	// TPO records a recruiter and creates a portal invite in the UI.
	await login(page, TPO);
	await page.goto(`${PAGE}?tab=companies`);
	await page.getByPlaceholder("Search name, industry, location").fill(company);
	await openRow(page, company);
	await page.getByLabel("Name *").fill("Riya Recruiter");
	await page.getByLabel("Official e-mail *").fill(`hr-${RUN}@e2e.example.com`);
	await page.getByRole("button", { name: "Add recruiter" }).click();
	await expect(panel(page).getByText("A record does not give portal access")).toBeVisible();
	await confirm(page, "Invite to portal");
	const link = await panel(page).locator("code").first().innerText();
	const token = new URL(link).searchParams.get("token") || "";
	expect(token.length).toBeGreaterThan(10);
	const accept = await request.post(`${API_URL}/v1/recruiters/accept-invite`, {
		data: { token, full_name: "Riya Recruiter", password: PASSWORD },
		headers: { Origin: FRONTEND_ORIGIN },
	});
	expect(accept.status(), await accept.text()).toBe(200);

	// The recruiter sees only the "Interview rounds" view of the own company.
	await login(page, `hr-${RUN}@e2e.example.com`);
	await page.goto(PAGE);
	await expect(page.getByText("Your company's interview rounds and accepted offers.")).toBeVisible();
	await expect(page.getByText("No drives yet")).toBeVisible();
	await page.goto(`${PAGE}?tab=companies`); // a tab the role does not have falls back
	await expect(page.getByRole("heading", { name: "Your company's drives" })).toBeVisible();

	// Teacher without a grant: no access; admin grants HOD access; then reports only.
	await login(page, TEACHER);
	await page.goto(PAGE);
	await expect(page.getByText("No placement access")).toBeVisible();
	const teacherId = (await (await (await apiAs(request, TEACHER)).get("/auth/me")).json()).id as number;
	await login(page, ADMIN);
	await page.goto(`${PAGE}?tab=access`);
	await page.getByRole("combobox", { name: "Teacher", exact: true }).selectOption({ value: String(teacherId) });
	await page.getByLabel("Department").selectOption({ index: 1 });
	await page.getByRole("button", { name: "Grant access" }).click();
	await expect(panel(page).getByText("Access granted.", { exact: true })).toBeVisible();
	await login(page, TEACHER);
	await page.goto(PAGE);
	await expect(page.getByRole("tab", { name: "Reports", exact: true })).toBeVisible();
	await expect(page.getByRole("tab", { name: "Companies", exact: true })).toHaveCount(0);
	await expect(page.getByText("Read-only, for the departments you were given access to.").first()).toBeVisible();
	// Revoke again so the run is repeatable.
	await login(page, ADMIN);
	await page.goto(`${PAGE}?tab=access`);
	await confirm(page, "Revoke");
	await expect(panel(page).getByText("Access revoked.", { exact: true })).toBeVisible();

	// Scenario 10: principal oversight is read-only and institute-wide; admin grants it.
	await page.getByLabel("Teacher account").selectOption({ value: String(teacherId) });
	await page.getByRole("button", { name: "Grant oversight" }).click();
	await expect(panel(page).getByText("Principal oversight granted.")).toBeVisible();
	await login(page, TEACHER);
	await page.goto(PAGE);
	await expect(page.getByText("Read-only institute placement summaries (individual packages are not shown).")).toBeVisible();
	await expect(page.getByRole("tab", { name: "Offers", exact: true })).toHaveCount(0);
	await expect(page.getByRole("tab", { name: "Companies", exact: true })).toHaveCount(0);
	await login(page, ADMIN);
	await page.goto(`${PAGE}?tab=access`);
	await confirm(page, "Revoke");
	await expect(panel(page).getByText("Principal oversight revoked.")).toBeVisible();

	// Institute B is not enabled: its student sees the switched-off notice.
	await login(page, OTHER);
	await page.goto(PAGE);
	await expect(page.getByText("switched off for your institute")).toBeVisible();
	expect(errors, errors.join("\n")).toEqual([]);
});
