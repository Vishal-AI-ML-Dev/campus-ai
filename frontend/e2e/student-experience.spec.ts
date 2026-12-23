import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * CA-06 Student Experience & Lifecycle - browser workflows against a LOCAL
 * stack (backend STUDENT_EXPERIENCE_ENABLED=true and TEACHING_CLASSROOM_ENABLED=
 * true with the institutes listed in both *_TENANT_IDS, frontend built with
 * NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED=true). Fresh synthetic accounts come
 * from the environment (never committed):
 *   E2E_PASSWORD (shared),
 *   E2E_TEACHER_A_EMAIL - mapped to section CSE-A + subject E2E_SUBJECT_A_ID
 *   E2E_SECTION_A_ID - the CSE-A section id
 *   E2E_STUDENT_A_EMAIL / E2E_STUDENT_A2_EMAIL - students of CSE-A
 *   E2E_OTHER_STUDENT_EMAIL - a student of a second institute
 * Every run uses unique titles, so it can be repeated on the same database.
 */

const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/$/, "");
const FRONTEND_ORIGIN = new URL(process.env.FRONTEND_URL || "http://localhost:3000").origin;
const PASSWORD = process.env.E2E_PASSWORD || "";
const TA = process.env.E2E_TEACHER_A_EMAIL || "";
const SA = process.env.E2E_STUDENT_A_EMAIL || "";
const SA2 = process.env.E2E_STUDENT_A2_EMAIL || "";
const OTHER = process.env.E2E_OTHER_STUDENT_EMAIL || "";
const SECTION_A = Number(process.env.E2E_SECTION_A_ID || "0");
const SUBJECT_A = Number(process.env.E2E_SUBJECT_A_ID || "0");
const RUN = Date.now().toString().slice(-6);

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
	const token = (await res.json()).access_token as string;
	const headers = { Authorization: `Bearer ${token}` };
	return {
		get: (p: string) => request.get(`${API_URL}/v1${p}`, { headers }),
		post: (p: string, data?: unknown) => request.post(`${API_URL}/v1${p}`, { headers, data }),
		patch: (p: string, data?: unknown) => request.patch(`${API_URL}/v1${p}`, { headers, data }),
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

async function openHub(page: Page) {
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /My Student Hub/ }).first().click();
	await expect(page.getByRole("heading", { name: "My Student Hub", exact: true })).toBeVisible();
}

async function openTab(page: Page, name: string) {
	await page.getByRole("tab", { name, exact: true }).click();
	await expect(page.getByRole("tab", { name, exact: true })).toHaveAttribute("aria-selected", "true");
	await page.waitForLoadState("networkidle").catch(() => {});
}

const panel = (page: Page) => page.getByRole("tabpanel");

test.beforeAll(() => {
	const need = { E2E_PASSWORD: PASSWORD, E2E_TEACHER_A_EMAIL: TA, E2E_STUDENT_A_EMAIL: SA, E2E_STUDENT_A2_EMAIL: SA2, E2E_OTHER_STUDENT_EMAIL: OTHER, E2E_SECTION_A_ID: String(SECTION_A || ""), E2E_SUBJECT_A_ID: String(SUBJECT_A || "") };
	const missing = Object.entries(need).filter(([, v]) => !v).map(([k]) => k);
	if (missing.length) throw new Error("Missing environment variables: " + missing.join(", "));
});

test("A-H: student home, profile, academics, assignments, grades, notifications, leave", async ({ page, request }) => {
	const errors = watchErrors(page);
	const teacher = await apiAs(request, TA);
	const due = new Date(Date.now() + 2 * 86_400_000).toISOString();
	const title = `Hub lab ${RUN}`;
	const created = await teacher.post("/classroom/assignments", { section_id: SECTION_A, subject_id: SUBJECT_A, title, due_date: due, max_marks: 20, publish: true });
	expect(created.status(), await created.text()).toBe(201);
	const asg = await created.json();

	// A. home dashboard + nav
	await login(page, SA);
	await page.goto("/dashboard");
	await expect(page.getByText("Assignments to do")).toBeVisible();
	await expect(page.getByText(title).first()).toBeVisible();
	await openHub(page);
	for (const t of ["Home", "Profile", "Academics", "Attendance", "Assignments", "Grades", "Materials", "Notifications", "Leave & OD", "Portfolio", "Placement", "Résumé & export"]) {
		await openTab(page, t);
		await expect(panel(page).getByRole("alert").filter({ hasText: /went wrong|failed/i })).toHaveCount(0);
	}

	// B. profile edit: invalid link refused in the UI, valid save persisted
	await openTab(page, "Profile");
	await panel(page).getByLabel("LinkedIn").fill("https://evil.example/in/x");
	await panel(page).getByRole("button", { name: "Save profile" }).click();
	await expect(panel(page).getByText("Enter a linkedin.com address.")).toBeVisible();
	await panel(page).getByLabel("LinkedIn").fill("https://www.linkedin.com/in/e2e-" + RUN);
	await panel(page).getByLabel("Headline").fill("E2E headline " + RUN);
	await panel(page).getByRole("button", { name: "Save profile" }).click();
	await expect(panel(page).getByText("Profile saved.")).toBeVisible();
	await page.reload();
	await expect(panel(page).getByLabel("Headline")).toHaveValue("E2E headline " + RUN);
	await expect(panel(page).getByText("Academic profile")).toBeVisible();

	// C/D. the new assignment is in "To do"; submit through the existing route; status moves
	await openTab(page, "Assignments");
	await expect(panel(page).getByText(title)).toBeVisible();
	const student = await apiAs(request, SA);
	const sub = await student.post(`/assignments/${asg.id}/submit`, { content: "my answer" });
	expect(sub.status(), await sub.text()).toBe(200);
	await panel(page).getByRole("button", { name: /^Submitted/ }).click();
	await expect(panel(page).getByText(title)).toBeVisible();
	await expect(panel(page).getByText("Submitted - awaiting review").first()).toBeVisible();

	// E. teacher grades -> visible immediately with feedback; resubmission is locked
	const graded = await teacher.post(`/classroom/submissions/${(await sub.json()).id}/grade`, { marks: 17, feedback: "Clear work " + RUN });
	expect(graded.ok(), await graded.text()).toBeTruthy();
	await openTab(page, "Grades");
	await expect(panel(page).getByText(title)).toBeVisible();
	// Scope to this run's grade row: earlier runs on the same database leave other graded work.
	const gradeRow = panel(page).getByRole("listitem").filter({ hasText: title }).filter({ hasText: "Clear work " + RUN }).first();
	await expect(gradeRow.getByText("17 / 20")).toBeVisible();
	await expect(gradeRow.getByText("Clear work " + RUN)).toBeVisible();
	expect((await student.post(`/assignments/${asg.id}/submit`, { content: "overwrite" })).status()).toBe(409);

	// F. notification centre: academic filter, mark all read
	await openTab(page, "Notifications");
	await panel(page).getByRole("button", { name: "Academic", exact: true }).click();
	await expect(panel(page).getByText(`New assignment: ${title}`)).toBeVisible();
	await panel(page).getByRole("button", { name: "Mark all as read" }).click();
	await expect(panel(page).getByText("All notifications marked as read.")).toBeVisible();

	// G/H. leave: request, teacher rejects with a reason, decision history visible
	const today = new Date().toISOString().slice(0, 10);
	const lv = await student.post("/leave", { request_type: "leave", category: "medical", title: `Fever ${RUN}`, start_date: today, end_date: today });
	expect(lv.status(), await lv.text()).toBe(201);
	const dec = await teacher.patch(`/leave/${(await lv.json()).id}/decision`, { status: "rejected", review_note: `Certificate needed ${RUN}` });
	expect(dec.ok(), await dec.text()).toBeTruthy();
	await openTab(page, "Leave & OD");
	const row = panel(page).getByRole("listitem").filter({ hasText: `Fever ${RUN}` });
	await expect(row.getByText("rejected").first()).toBeVisible();
	await row.getByRole("button", { name: "Decision history" }).click();
	await expect(row.getByText(`“Certificate needed ${RUN}”`)).toBeVisible();

	expect(errors, errors.join("\n")).toEqual([]);
});

test("I-L: portfolio edit and verification, placement, résumé PDF and data export", async ({ page, request }) => {
	const errors = watchErrors(page);
	const student = await apiAs(request, SA);
	const teacher = await apiAs(request, TA);
	const skillName = `Skill${RUN}`;
	const sk = await student.post("/skills", { name: skillName });
	expect(sk.status(), await sk.text()).toBe(201);
	const skillId = (await sk.json()).id;

	await login(page, SA);
	await page.goto("/dashboard/student?tab=portfolio");
	const item = panel(page).getByRole("listitem").filter({ hasText: skillName });
	await expect(item.getByText("Pending review")).toBeVisible();
	await item.getByRole("button", { name: "Edit" }).click();
	await item.getByLabel("Evidence link").fill("https://github.com/e2e/" + RUN);
	await item.getByRole("button", { name: "Save" }).click();
	await expect(item.getByText("https://github.com/e2e/" + RUN)).toBeVisible();

	// Teacher verifies -> the badge comes from the server; editing is locked.
	const ver = await teacher.patch(`/skills/${skillId}/decision`, { status: "verified" });
	expect(ver.ok(), await ver.text()).toBeTruthy();
	await page.reload();
	await expect(item.getByText("✓ Verified")).toBeVisible();
	await expect(item.getByRole("button", { name: "Edit" })).toHaveCount(0);
	expect((await student.patch(`/student/portfolio/skills/${skillId}`, { name: "x" })).status()).toBe(409);

	// J. placement tracker (read-only, honest about missing interview data)
	await page.goto("/dashboard/student?tab=placement");
	await expect(panel(page).getByText(/Interview rounds and schedules are not recorded/)).toBeVisible();

	// K. résumé PDF: a real PDF download
	await page.goto("/dashboard/student?tab=export");
	const [pdf] = await Promise.all([page.waitForEvent("download"), panel(page).getByRole("button", { name: "Download résumé PDF" }).click()]);
	const pdfPath = await pdf.path();
	const fs = await import("node:fs");
	expect(fs.readFileSync(pdfPath!).subarray(0, 5).toString()).toBe("%PDF-");

	// L. data export: one category -> CSV with own data only
	await panel(page).getByRole("checkbox", { name: /^Profile/ }).check();
	const [csv] = await Promise.all([page.waitForEvent("download"), panel(page).getByRole("button", { name: "Download", exact: true }).click()]);
	const text = fs.readFileSync((await csv.path())!, "utf8");
	expect(text).toContain("Login email");
	expect(text).toContain(SA);
	expect(text).not.toContain(SA2);

	expect(errors, errors.join("\n")).toEqual([]);
});

test("M-N: other students and roles are refused", async ({ page, request }) => {
	const a = await apiAs(request, SA);
	const a2 = await apiAs(request, SA2);
	const other = await apiAs(request, OTHER);
	const teacher = await apiAs(request, TA);
	const today = new Date().toISOString().slice(0, 10);
	const lv = await a.post("/leave", { request_type: "od", category: "competition", title: `OD ${RUN}`, start_date: today, end_date: today });
	expect(lv.status()).toBe(201);
	const id = (await lv.json()).id;
	expect((await a2.get(`/student/leave/${id}/history`)).status()).toBe(404);
	expect((await other.get(`/student/leave/${id}/history`)).status()).toBe(404);
	expect((await teacher.get("/student/dashboard")).status()).toBe(403);
	const gradesA2 = await (await a2.get("/student/grades")).json();
	expect(JSON.stringify(gradesA2)).not.toContain("Hub lab");
	const otherAssignments = await (await other.get("/student/assignments")).json();
	expect(JSON.stringify(otherAssignments)).not.toContain("Hub lab");

	// A teacher opening the hub URL gets the students-only notice, not data.
	await login(page, TA);
	await page.goto("/dashboard/student");
	await expect(page.getByRole("heading", { name: "This page isn't available for your role" })).toBeVisible();
});
