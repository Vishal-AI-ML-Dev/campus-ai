import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * CA-05 Teaching & Classroom Management - browser workflows against a LOCAL
 * stack (backend TEACHING_CLASSROOM_ENABLED=true with the institutes in
 * TEACHING_CLASSROOM_TENANT_IDS, frontend built with
 * NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED=true). Fresh synthetic accounts come
 * from the environment (never committed):
 *   E2E_PASSWORD (shared), E2E_ADMIN_EMAIL,
 *   E2E_TEACHER_A_EMAIL - mapped to section CSE-A + subject E2E_SUBJECT_A_CODE (class teacher)
 *   E2E_TEACHER_B_EMAIL - mapped to section CSE-B + another subject
 *   E2E_STUDENT_A_EMAIL / E2E_STUDENT_A2_EMAIL - students of CSE-A
 *   E2E_STUDENT_B_EMAIL - student of CSE-B
 *   E2E_OTHER_ADMIN_EMAIL, E2E_OTHER_TEACHER_EMAIL - a second institute
 * Every run uses unique titles, so it can be repeated on the same database.
 */

const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/$/, "");
const FRONTEND_ORIGIN = new URL(process.env.FRONTEND_URL || "http://localhost:3000").origin;
const PASSWORD = process.env.E2E_PASSWORD || "";
const ADMIN = process.env.E2E_ADMIN_EMAIL || "";
const TA = process.env.E2E_TEACHER_A_EMAIL || "";
const TB = process.env.E2E_TEACHER_B_EMAIL || "";
const SA = process.env.E2E_STUDENT_A_EMAIL || "";
const SA2 = process.env.E2E_STUDENT_A2_EMAIL || "";
const SB = process.env.E2E_STUDENT_B_EMAIL || "";
const OTHER_ADMIN = process.env.E2E_OTHER_ADMIN_EMAIL || "";
const OTHER_TEACHER = process.env.E2E_OTHER_TEACHER_EMAIL || "";
const SUBJECT_A = process.env.E2E_SUBJECT_A_CODE || "";
const RUN = Date.now().toString().slice(-6);

async function login(page: Page, email: string) {
	await page.context().clearCookies();
	const res = await page.request.post(`${API_URL}/v1/auth/login`, {
		form: { username: email, password: PASSWORD },
		headers: { Origin: FRONTEND_ORIGIN },
	});
	expect(res.ok(), `login ${email}: ${res.status()}`).toBeTruthy();
}

/** A bearer-token API client for direct authorization probes. */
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

async function openClassroom(page: Page) {
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /Classroom/ }).first().click();
	await expect(page.getByRole("heading", { name: "Classroom", exact: true })).toBeVisible();
}

async function openTab(page: Page, name: string) {
	await page.getByRole("tab", { name }).click();
	await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
	await page.waitForLoadState("networkidle").catch(() => {});
}

const panel = (page: Page) => page.getByRole("tabpanel");

test.beforeAll(() => {
	const need = { E2E_PASSWORD: PASSWORD, E2E_ADMIN_EMAIL: ADMIN, E2E_TEACHER_A_EMAIL: TA, E2E_TEACHER_B_EMAIL: TB, E2E_STUDENT_A_EMAIL: SA, E2E_STUDENT_A2_EMAIL: SA2, E2E_STUDENT_B_EMAIL: SB, E2E_OTHER_ADMIN_EMAIL: OTHER_ADMIN, E2E_OTHER_TEACHER_EMAIL: OTHER_TEACHER, E2E_SUBJECT_A_CODE: SUBJECT_A };
	const missing = Object.entries(need).filter(([, v]) => !v).map(([k]) => k);
	if (missing.length) throw new Error("Missing environment variables: " + missing.join(", "));
});

test.describe.configure({ mode: "serial" });

test("A + B: teacher sees only assigned classes; attendance marked, corrected and audited", async ({ page, request }) => {
	test.setTimeout(240_000);
	const errors = watchErrors(page);
	await login(page, TA);
	await openClassroom(page);
	// Workflow A: only CSE-A is listed for Teacher A.
	await expect(panel(page).getByText("CSE-A").first()).toBeVisible();
	await expect(panel(page).getByText("CSE-B")).toHaveCount(0);
	for (const tab of ["Attendance", "Assignments & grading", "Results", "Announcements", "Reports", "Today"]) {
		await openTab(page, tab);
		await expect(panel(page).getByRole("alert")).toHaveCount(0);
	}
	// Backend rejects Teacher A on CSE-B even when called directly.
	const ta = await apiAs(request, TA);
	const tb = await apiAs(request, TB);
	const classesB = await (await tb.get("/classroom/classes")).json();
	expect(classesB.map((c: { section_name: string }) => c.section_name)).toEqual(["CSE-B"]);
	const secB = classesB[0].section_id as number;
	expect((await ta.get(`/classroom/sections/${secB}/roster`)).status()).toBe(404);
	expect((await ta.post("/attendance/mark", { section_id: secB, date: new Date().toISOString().slice(0, 10), records: [{ student_id: 1, status: "present" }] })).status()).toBe(404);
	expect((await tb.get(`/classroom/sections/${secB}/roster`)).status()).toBe(200);

	// Workflow B: mark, save, correct with a reason, see the history.
	await openTab(page, "Attendance");
	const sheet = panel(page);
	await expect(sheet.getByText(/Attendance sheet/)).toBeVisible();
	const saveBtn = sheet.getByRole("button", { name: /Save \d+ new mark/ });
	if (await saveBtn.count()) {
		const firstGroup = sheet.getByRole("group", { name: /Status for/ }).first();
		await firstGroup.getByLabel("absent").check();
		await saveBtn.click();
		await expect(sheet.getByText(/Saved attendance for/)).toBeVisible();
	}
	await sheet.getByRole("button", { name: "Correct", exact: true }).first().click();
	const heading = (await sheet.getByRole("heading", { name: /Correct attendance/ }).textContent()) ?? ""
	const target = heading.includes("currently late") ? "present" : "late"
	await sheet.getByLabel("New status").selectOption(target);
	await sheet.getByLabel(/Reason/).fill(`E2E correction ${RUN}`);
	await sheet.getByRole("button", { name: "Save correction" }).click();
	await expect(sheet.getByText("Correction saved.", { exact: false })).toBeVisible();
	const history = page.getByRole("tabpanel").locator("section", { hasText: "Correction history for this section" });
	await expect(history.getByText(`E2E correction ${RUN}`)).toBeVisible();
	await expect(history.getByText(new RegExp(`→ ${target}`)).first()).toBeVisible();
	expect(errors).toEqual([]);
});

test("C + D: assignment lifecycle, submission, grading, lock and permitted resubmission", async ({ page, request }) => {
	test.setTimeout(300_000);
	const errors = watchErrors(page);
	const title = `E2E Lab ${RUN}`;
	await login(page, TA);
	await openClassroom(page);
	await openTab(page, "Assignments & grading");
	await panel(page).getByRole("button", { name: "New assignment" }).click();
	const opts = await panel(page).getByLabel("Subject").locator("option").allTextContents();
	const subjectLabel = opts.find((o) => o.startsWith(SUBJECT_A));
	expect(subjectLabel, `subject ${SUBJECT_A} offered`).toBeTruthy();
	await panel(page).getByLabel("Subject").selectOption({ label: subjectLabel as string });
	await panel(page).getByLabel("Title").fill(title);
	await panel(page).getByLabel("Maximum marks").fill("10");
	const due = new Date(Date.now() + 3 * 86400_000);
	const p = (n: number) => String(n).padStart(2, "0");
	await panel(page).getByLabel("Due date and time").fill(`${due.getFullYear()}-${p(due.getMonth() + 1)}-${p(due.getDate())}T17:00`);
	await panel(page).getByRole("button", { name: "Save as draft" }).click();
	await expect(panel(page).getByText(title)).toBeVisible();
	const row = panel(page).locator("li", { hasText: title });
	await expect(row.getByText("draft", { exact: true })).toBeVisible();

	// Draft is invisible to the student.
	const sa = await apiAs(request, SA);
	const mineBefore = await (await sa.get("/assignments/me")).json();
	expect(mineBefore.some((a: { title: string }) => a.title === title)).toBe(false);
	await row.getByRole("button", { name: "Publish" }).click();
	await expect(row.getByText("published", { exact: true })).toBeVisible();

	// Student submits through the UI (classroom box), with an invalid file first.
	await login(page, SA);
	await page.goto("/dashboard/assignments");
	const card = page.locator("div.rounded-lg", { hasText: title }).first();
	await card.getByRole("button", { name: "Open and submit" }).click();
	await card.locator('input[type="file"]').setInputFiles({ name: "malware.exe", mimeType: "application/octet-stream", buffer: Buffer.from("MZ") });
	await expect(card.getByText(/File type not allowed/)).toBeVisible();
	await card.locator('input[type="file"]').setInputFiles([]);
	await card.getByPlaceholder("Your answer / notes").fill(`My answer ${RUN}`);
	await card.getByRole("button", { name: "Submit", exact: true }).click();
	await expect(card.getByText("Submitted.")).toBeVisible();
	await expect(card.getByText(`My answer ${RUN}`)).toBeVisible();

	// Teacher grades.
	await login(page, TA);
	await openClassroom(page);
	await openTab(page, "Assignments & grading");
	await panel(page).locator("li", { hasText: title }).getByRole("button", { name: "Submissions" }).click();
	await page.getByRole("button", { name: "Grade", exact: true }).first().click();
	await page.getByLabel(/Marks \(out of 10\)/).fill("12");
	await expect(page.getByText("Marks cannot exceed 10.")).toBeVisible();
	await page.getByLabel(/Marks \(out of 10\)/).fill("7");
	await page.getByLabel("Feedback").fill("Good start");
	await page.getByRole("button", { name: "Save grade" }).click();
	await expect(page.getByText("Graded.")).toBeVisible();

	// Student sees the grade; resubmission is locked (Workflow D).
	await login(page, SA);
	await page.goto("/dashboard/assignments");
	const card2 = page.locator("div.rounded-lg", { hasText: title }).first();
	await card2.getByRole("button", { name: "View my submission" }).click();
	await expect(card2.getByText(/Score: 7 \/ 10/)).toBeVisible();
	await expect(card2.getByText(/graded and is locked/)).toBeVisible();
	const asg = (await (await sa.get("/assignments/me")).json()).find((a: { title: string }) => a.title === title);
	expect((await sa.post(`/assignments/${asg.id}/submit`, { content: "overwrite" })).status()).toBe(409);

	// Teacher corrects with a reason and allows one resubmission.
	await login(page, TA);
	await openClassroom(page);
	await openTab(page, "Assignments & grading");
	await panel(page).locator("li", { hasText: title }).getByRole("button", { name: "Submissions" }).click();
	await page.getByRole("button", { name: "Review", exact: true }).first().click();
	await page.getByLabel(/Marks \(out of 10\)/).fill("8");
	await page.getByLabel(/Reason for the correction/).fill("Rubric recount");
	await page.getByRole("button", { name: "Save correction" }).click();
	await expect(page.getByText("Grade corrected.")).toBeVisible();
	await page.getByRole("button", { name: "Allow one resubmission" }).click();
	await page.getByRole("button", { name: "Confirm", exact: true }).click();
	await expect(page.getByRole("button", { name: "Withdraw resubmission permission" })).toBeVisible();

	// Student resubmits; the earlier graded version stays in the history.
	await login(page, SA);
	await page.goto("/dashboard/assignments");
	const card3 = page.locator("div.rounded-lg", { hasText: title }).first();
	await card3.getByRole("button", { name: "View my submission" }).click();
	await expect(card3.getByText(/allowed one resubmission/)).toBeVisible();
	await card3.getByPlaceholder("Your answer / notes").fill(`Improved answer ${RUN}`);
	await card3.getByRole("button", { name: "Submit new version" }).click();
	await expect(card3.getByText("Submitted.")).toBeVisible();
	await card3.getByText(/Earlier versions/).click();
	await expect(card3.getByText(/Version 1: .* graded 8\/10/)).toBeVisible();

	// Teacher regrades and closes; history remains visible.
	await login(page, TA);
	await openClassroom(page);
	await openTab(page, "Assignments & grading");
	const row2 = panel(page).locator("li", { hasText: title });
	await row2.getByRole("button", { name: "Submissions" }).click();
	await page.getByRole("button", { name: "Grade", exact: true }).first().click();
	await page.getByLabel(/Marks \(out of 10\)/).fill("9");
	await page.getByRole("button", { name: "Save grade" }).click();
	await expect(page.getByText("Graded.")).toBeVisible();
	await page.getByText(/History \(1 earlier version/).click();
	await expect(page.getByText(/correction \(v1\).*7 → 8 - Rubric recount/)).toBeVisible();
	await expect(page.getByText(/regrade \(v2\)/)).toBeVisible();
	await page.getByRole("button", { name: /Back to assignments/ }).click();
	const row3 = panel(page).locator("li", { hasText: title });
	await row3.getByRole("button", { name: "Close", exact: true }).click();
	await row3.getByRole("button", { name: "Confirm", exact: true }).click();
	await expect(row3.getByText("closed", { exact: true })).toBeVisible();
	await expect(row3.getByRole("button", { name: "Delete" })).toHaveCount(0);
	// Teacher B cannot touch it.
	const tb = await apiAs(request, TB);
	expect((await tb.get(`/classroom/assignments/${asg.id}`)).status()).toBe(404);
	expect(errors).toEqual([]);
});

test("E + F: results draft/publish/correct and section announcements", async ({ page, request }) => {
	test.setTimeout(240_000);
	const errors = watchErrors(page);
	await login(page, TA);
	await openClassroom(page);
	await openTab(page, "Results");
	const firstRow = panel(page).locator("tbody tr").first();
	const studentName = (await firstRow.locator("td").first().textContent())?.trim() ?? "";
	const action = firstRow.getByRole("button");
	const label = (await action.textContent())?.trim();
	if (label === "Enter" || label === "Edit draft") {
		await action.click();
		await panel(page).getByLabel("Marks obtained").fill("78");
		await panel(page).getByRole("button", { name: "Save draft" }).click();
		await expect(firstRow.getByText("draft", { exact: true })).toBeVisible();
		await panel(page).getByRole("button", { name: /Publish \d+ draft/ }).click();
		await panel(page).getByRole("button", { name: "Confirm", exact: true }).click();
		await expect(panel(page).getByText(/Published \d+ result/)).toBeVisible();
	}
	await expect(firstRow.getByText("published", { exact: true })).toBeVisible();
	await firstRow.getByRole("button", { name: "Correct", exact: true }).click();
	await panel(page).getByLabel("Marks obtained").fill("80");
	await panel(page).getByLabel(/Reason/).fill(`Re-evaluation ${RUN}`);
	await panel(page).getByRole("button", { name: "Save correction" }).click();
	await expect(firstRow.getByText("80/100")).toBeVisible();

	// Section announcement: CSE-A students see it, CSE-B student does not.
	const annTitle = `E2E notice ${RUN}`;
	await openTab(page, "Announcements");
	await panel(page).getByRole("button", { name: "New announcement" }).click();
	await panel(page).getByLabel("Title").fill(annTitle);
	await panel(page).getByLabel("Message").fill("Quiz on Friday");
	await panel(page).getByRole("button", { name: "Publish now" }).click();
	await expect(panel(page).locator("li", { hasText: annTitle }).getByText("published", { exact: true })).toBeVisible();
	for (const [email, visible] of [[SA, true], [SA2, true], [SB, false]] as const) {
		const c = await apiAs(request, email);
		const titles = (await (await c.get("/announcements")).json()).map((a: { title: string }) => a.title);
		expect(titles.includes(annTitle), email).toBe(visible);
	}
	await login(page, SA);
	// Students read announcements on their Overview feed.
	await page.goto("/dashboard");
	await expect(page.getByText(annTitle)).toBeVisible();
	await page.goto("/dashboard/academics");
	await page.waitForLoadState("networkidle").catch(() => {});
	expect(studentName.length).toBeGreaterThan(0);
	expect(errors).toEqual([]);
});

test("G + H: leave decision authority and cross-institute isolation", async ({ page, request }) => {
	test.setTimeout(180_000);
	const errors = watchErrors(page);
	const sb = await apiAs(request, SB);
	const today = new Date().toISOString().slice(0, 10);
	const lv = await (await sb.post("/leave", { request_type: "leave", category: "medical", title: `E2E leave ${RUN}`, start_date: today, end_date: today })).json();
	const ta = await apiAs(request, TA);
	expect((await ta.patch(`/leave/${lv.id}/decision`, { status: "approved" })).status()).toBe(404);
	// Teacher B (CSE-B) rejects in the browser with a reason.
	await login(page, TB);
	await page.goto("/dashboard/leave");
	const item = page.locator("li", { hasText: `E2E leave ${RUN}` });
	await item.getByRole("button", { name: "Reject" }).click();
	await expect(item.getByRole("button", { name: "Confirm rejection" })).toBeDisabled();
	await item.getByLabel(/Reason for rejection/).fill("No certificate attached");
	await item.getByRole("button", { name: "Confirm rejection" }).click();
	// The inbox shows pending requests; the decided one moves to "rejected".
	await expect(item).toHaveCount(0);
	await page.getByRole("combobox").first().selectOption("rejected");
	await expect(page.locator("li", { hasText: `E2E leave ${RUN}` }).getByText("Note: No certificate attached")).toBeVisible();
	const mine = await (await sb.get("/leave/me")).json();
	expect(mine.find((r: { id: number }) => r.id === lv.id).status).toBe("rejected");

	// Workflow H: the other institute cannot read or write institute A's data.
	const otherAdmin = await apiAs(request, OTHER_ADMIN);
	const otherTeacher = await apiAs(request, OTHER_TEACHER);
	const classesA = await (await ta.get("/classroom/classes")).json();
	const secA = classesA[0].section_id as number;
	for (const c of [otherAdmin, otherTeacher]) {
		expect((await c.get(`/classroom/sections/${secA}/roster`)).status()).toBe(404);
		expect((await c.get(`/attendance/section/${secA}`)).status()).toBe(404);
		expect((await c.patch(`/leave/${lv.id}/decision`, { status: "approved" })).status()).toBe(404);
		const anns = await (await c.get("/announcements")).json();
		expect(anns.some((a: { title: string }) => a.title.startsWith("E2E notice"))).toBe(false);
	}
	expect(errors).toEqual([]);
});
