import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * CA-09 AI Mock Interview - browser workflows against a LOCAL throwaway stack:
 *   backend AI_MOCK_INTERVIEW_ENABLED=true, AI_MOCK_INTERVIEW_TENANT_IDS=1 (institute A only;
 *   C is NOT listed), AI_WORKER_URL pointing at the deterministic stub
 *   `scripts/e2e/stub_interview_worker.py` (no LLM, no provider, nothing paid);
 *   frontend built with NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED=true.
 * Accounts come from backend/scripts/seed_ca08_e2e.py on a FRESH database (A=1, B=2, C=3):
 *   E2E_PASSWORD, E2E_STUDENT_A_EMAIL, E2E_STUDENT_A2_EMAIL, E2E_TEACHER_A_EMAIL,
 *   E2E_TPO_B_EMAIL, E2E_STUDENT_C_EMAIL.
 * STUB_URL (default http://127.0.0.1:8199) is used to switch the stub into its outage mode.
 * Optional video run (E2E_VIDEO=1): also backend AI_MOCK_INTERVIEW_VIDEO_ENABLED=true +
 *   AI_MOCK_INTERVIEW_VIDEO_TENANT_IDS=1 and frontend NEXT_PUBLIC_MOCK_INTERVIEW_VIDEO_ENABLED=true;
 *   Chromium's fake camera is used (a simulation, NOT a real-device test).
 * Every test ends its own interview. A full run (incl. the 3 CA-09 M5 consent tests) creates 8
 * interviews for student A and the backend allows 10 new interviews per student per day, so ONE
 * full run fits per day per seed; after that the page correctly shows the daily-limit alert -
 * re-seed a fresh DB. The stub's GET /__stats call counter proves "declined = no AI call".
 */

const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/$/, "");
const STUB_URL = (process.env.STUB_URL || "http://127.0.0.1:8199").replace(/\/$/, "");
const FRONTEND_ORIGIN = new URL(process.env.FRONTEND_URL || "http://localhost:3000").origin;
const PASSWORD = process.env.E2E_PASSWORD || "";
const env = (k: string) => process.env[k] || "";
const PAGE = "/dashboard/mock-interview";

// Chromium's synthetic camera/microphone (used only by the opt-in video test; harmless for the others).
test.use({ launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] } });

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
	const headers = { Authorization: `Bearer ${(await res.json()).access_token as string}` };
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

async function stubMode(request: APIRequestContext, mode: "ok" | "error") {
	const res = await request.post(`${STUB_URL}/__mode`, { data: { mode } });
	expect(res.ok(), `stub mode ${mode}`).toBeTruthy();
}

/** End any interview a previous (failed) run left active, so each test starts clean. */
async function clearActive(request: APIRequestContext, email: string) {
	const api = await apiAs(request, email);
	const active = await api.get("/mock-interview/sessions/active");
	const body = active.ok() ? await active.json() : null;
	if (body && body.id) await api.post(`/mock-interview/sessions/${body.id}/abandon`);
}

async function stubCalls(request: APIRequestContext): Promise<number> {
	const res = await request.get(`${STUB_URL}/__stats`);
	expect(res.ok(), "stub stats").toBeTruthy();
	const calls = (await res.json()).calls as Record<string, number>;
	return Object.values(calls).reduce((a, b) => a + b, 0);
}

const CONSENT_HEADING = "Before you start: AI processing for this interview";
const CONSENT_BOX = /I agree that the information listed above is sent/;

/** CA-09 M5: the consent step must appear, unticked and blocking, before any start screen. */
async function expectConsentStep(page: Page) {
	await expect(page.getByRole("heading", { name: CONSENT_HEADING })).toBeVisible();
	await expect(page.getByRole("checkbox", { name: CONSENT_BOX })).not.toBeChecked();
	await expect(page.getByRole("button", { name: "Allow and continue" })).toBeDisabled();
	await expect(page.getByRole("button", { name: "Start interview" })).toHaveCount(0);
}

async function giveConsent(page: Page) {
	await expectConsentStep(page);
	await page.getByRole("checkbox", { name: CONSENT_BOX }).check();
	await page.getByRole("button", { name: "Allow and continue" }).click();
}

async function setUpTextInterview(page: Page, role: string, { consent = true } = {}) {
	await page.goto(PAGE);
	await expect(page.getByRole("heading", { name: "Set up your practice interview" })).toBeVisible();
	await page.locator("#mi-role").fill(role);
	await page.getByRole("button", { name: "Continue" }).click();
	if (!consent) return;
	await giveConsent(page);
	await expect(page.getByRole("button", { name: "Start interview" })).toBeVisible();
}

async function answer(page: Page, text: string) {
	const box = page.getByRole("textbox", { name: "Your answer" });
	await expect(box).toBeEditable();
	await box.fill(text);
	await page.getByRole("button", { name: "Submit answer" }).click();
}

test.describe("CA-09 mock interview", () => {
	test.beforeAll(() => {
		expect(PASSWORD.length, "E2E_PASSWORD").toBeGreaterThanOrEqual(12);
		for (const k of ["E2E_STUDENT_A_EMAIL", "E2E_STUDENT_A2_EMAIL", "E2E_TEACHER_A_EMAIL", "E2E_TPO_B_EMAIL", "E2E_STUDENT_C_EMAIL"])
			expect(env(k), k).not.toBe("");
	});

	test.beforeEach(async ({ request }) => {
		await stubMode(request, "ok");
		await clearActive(request, env("E2E_STUDENT_A_EMAIL"));
	});

	test("consent step: shown before starting, never pre-ticked, lists what is sent", async ({ page, request }) => {
		const before = await stubCalls(request);
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await setUpTextInterview(page, "Data Engineer", { consent: false });
		await expectConsentStep(page);
		await expect(page.getByText(/Your verified profile: your verified skills/)).toBeVisible();
		await expect(page.getByText(/No résumé is selected for this interview/)).toBeVisible();
		await expect(page.getByText(/Groq or Google Gemini/)).toBeVisible();
		// Ticking alone records nothing; the start screen still does not exist.
		await page.getByRole("checkbox", { name: CONSENT_BOX }).check();
		await expect(page.getByRole("button", { name: "Allow and continue" })).toBeEnabled();
		await page.getByRole("checkbox", { name: CONSENT_BOX }).uncheck();
		await expect(page.getByRole("button", { name: "Allow and continue" })).toBeDisabled();
		// Reloading keeps asking (nothing was recorded).
		await page.reload();
		await expectConsentStep(page);
		// A direct API start without consent is refused and reaches no AI.
		const api = await apiAs(request, env("E2E_STUDENT_A_EMAIL"));
		const active = await (await api.get("/mock-interview/sessions/active")).json();
		const start = await api.post(`/mock-interview/sessions/${active.id}/start`);
		expect(start.status()).toBe(409);
		expect(await stubCalls(request)).toBe(before);
	});

	test("declining: interview cancelled with an explanation and no AI call", async ({ page, request }) => {
		const before = await stubCalls(request);
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await setUpTextInterview(page, "Data Engineer", { consent: false });
		await expectConsentStep(page);
		await page.getByRole("button", { name: "Don't allow" }).click();
		await expect(page.getByRole("heading", { name: "AI processing not allowed" })).toBeVisible();
		await expect(page.getByText(/Nothing from it was sent to the AI/)).toBeVisible();
		expect(await stubCalls(request)).toBe(before);
		const api = await apiAs(request, env("E2E_STUDENT_A_EMAIL"));
		const latestId = (await (await api.get("/mock-interview/sessions")).json())[0].id;
		// end_reason is only on the session detail (the list summary never had it).
		const latest = await (await api.get(`/mock-interview/sessions/${latestId}`)).json();
		expect([latest.status, latest.end_reason]).toEqual(["abandoned", "consent_declined"]);
		expect((await api.post(`/mock-interview/sessions/${latest.id}/start`)).status()).toBe(409);
		expect(await stubCalls(request)).toBe(before);
		await page.getByRole("button", { name: "Set up a new interview" }).click();
		await expect(page.getByRole("heading", { name: "Set up your practice interview" })).toBeVisible();
	});

	test("consenting: the interview starts and the AI is called only afterwards", async ({ page, request }) => {
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await setUpTextInterview(page, "Site Reliability Engineer", { consent: false });
		const before = await stubCalls(request);
		await giveConsent(page);
		await expect(page.getByRole("button", { name: "Start interview" })).toBeVisible();
		expect(await stubCalls(request)).toBe(before); // consent alone calls nothing
		await page.getByRole("button", { name: "Start interview" }).click();
		await expect(page.getByText("Tell me about yourself.")).toBeVisible();
		expect(await stubCalls(request)).toBeGreaterThan(before);
		await page.getByRole("button", { name: "End interview" }).click();
		await page.getByRole("button", { name: "Yes, end" }).click();
		await expect(page.getByRole("heading", { name: "Interview cancelled" })).toBeVisible();
	});

	test("text interview: setup, three answers, natural end, evidence-based report, history", async ({ page }) => {
		const errors = watchErrors(page);
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await setUpTextInterview(page, "Backend Developer");
		await page.getByRole("button", { name: "Start interview" }).click();

		await expect(page.getByText("Tell me about yourself.")).toBeVisible();
		await answer(page, "I am a final-year student who built a library API with FastAPI and PostgreSQL.");
		await expect(page.getByText(/Practice question 2/)).toBeVisible();
		await answer(page, "In my team project I split the work into tickets and reviewed every pull request.");
		await expect(page.getByText(/Practice question 3/)).toBeVisible();
		await answer(page, "I want to grow into a backend engineer who designs reliable services.");

		await expect(page.getByRole("heading", { name: "Interview complete" })).toBeVisible();
		await expect(page.getByText("Thank you, that is the end of this practice interview.")).toBeVisible();
		await expect(page.getByText("3 questions answered.")).toBeVisible();
		// Report: generated once by the backend from the stub, validated and recomputed server-side.
		await expect(page.getByRole("heading", { name: "Scores by category" })).toBeVisible({ timeout: 30_000 });
		await expect(page.getByText(/practice scores do not predict selection in a real interview/)).toBeVisible();
		await expect(page.getByRole("heading", { name: "What to practise next" })).toBeVisible();

		await page.goto(PAGE);
		await expect(page.getByRole("button", { name: "View report" }).first()).toBeVisible();
		expect(errors).toEqual([]);
	});

	test("cancel before starting: interview cancelled, no report", async ({ page }) => {
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await setUpTextInterview(page, "Data Analyst");
		await page.getByRole("button", { name: "Cancel interview" }).click();
		await expect(page.getByRole("heading", { name: "Interview cancelled" })).toBeVisible();
		await expect(page.getByText(/Cancelled interviews don't get a feedback report/)).toBeVisible();
		await expect(page.getByRole("heading", { name: "Scores by category" })).toHaveCount(0);
	});

	test("ending early after one answer completes the interview; a second end changes nothing", async ({ page, request }) => {
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await setUpTextInterview(page, "QA Engineer");
		await page.getByRole("button", { name: "Start interview" }).click();
		await answer(page, "I wrote automated tests for a college events portal using Playwright.");
		await expect(page.getByText(/Practice question 2/)).toBeVisible();
		await page.getByRole("button", { name: "End interview" }).click();
		await page.getByRole("button", { name: "Yes, end" }).click();
		await expect(page.getByRole("heading", { name: "Interview complete" })).toBeVisible();

		// A late abandon (another tab) must not flip the finished interview (CA-09 W2).
		const api = await apiAs(request, env("E2E_STUDENT_A_EMAIL"));
		const sessions = await (await api.get("/mock-interview/sessions")).json();
		const latest = sessions[0];
		expect(latest.status).toBe("completed");
		const late = await api.post(`/mock-interview/sessions/${latest.id}/abandon`);
		expect(late.ok()).toBeTruthy();
		expect((await late.json()).status).toBe("completed");
	});

	test("provider outage: the answer is kept and the next question can be retried", async ({ page, request }) => {
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await setUpTextInterview(page, "Cloud Engineer");
		await page.getByRole("button", { name: "Start interview" }).click();
		await expect(page.getByText("Tell me about yourself.")).toBeVisible();

		await stubMode(request, "error");
		await answer(page, "I deployed a small API on a free cloud tier and set up health checks.");
		await expect(page.getByText(/Your answer to question 1 is saved\. The next question did not load\./)).toBeVisible({ timeout: 30_000 });

		await stubMode(request, "ok");
		await page.getByRole("button", { name: "Get next question" }).click();
		await expect(page.getByText(/Practice question 2/)).toBeVisible();
		await page.getByRole("button", { name: "End interview" }).click();
		await page.getByRole("button", { name: "Yes, end" }).click();
		await expect(page.getByRole("heading", { name: "Interview complete" })).toBeVisible();
	});

	test("isolation and roles: other student 404, staff 403, other institutes cannot see it", async ({ page, request }) => {
		const owner = await apiAs(request, env("E2E_STUDENT_A_EMAIL"));
		const mine = await (await owner.get("/mock-interview/sessions")).json();
		expect(mine.length, "run the text-interview test first").toBeGreaterThan(0);
		const sid = mine[0].id as number;

		const peer = await apiAs(request, env("E2E_STUDENT_A2_EMAIL"));
		expect((await peer.get(`/mock-interview/sessions/${sid}`)).status()).toBe(404);
		expect((await peer.get(`/mock-interview/sessions/${sid}/report`)).status()).toBe(404);
		expect((await peer.post(`/mock-interview/sessions/${sid}/abandon`)).status()).toBe(404);
		expect(await (await peer.get("/mock-interview/history")).json()).toEqual([]);

		const teacher = await apiAs(request, env("E2E_TEACHER_A_EMAIL"));
		expect((await teacher.get(`/mock-interview/sessions/${sid}`)).status()).toBe(403);

		// Institutes B and C are not in the allow-list: the feature is off for them (404), never a leak.
		const tpoB = await apiAs(request, env("E2E_TPO_B_EMAIL"));
		expect((await tpoB.get(`/mock-interview/sessions/${sid}`)).status()).toBe(404);
		const studentC = await apiAs(request, env("E2E_STUDENT_C_EMAIL"));
		expect((await studentC.get(`/mock-interview/sessions/${sid}`)).status()).toBe(404);
		expect((await (await studentC.get("/mock-interview/status")).json()).enabled).toBe(false);

		await login(page, env("E2E_STUDENT_C_EMAIL"));
		await page.goto(PAGE);
		await expect(page.getByText("AI Mock Interview is not available yet.")).toBeVisible();
	});
});

test.describe("CA-09 video interview (fake camera, simulation only)", () => {
	test.skip(process.env.E2E_VIDEO !== "1", "set E2E_VIDEO=1 with the video flags on");
	test.use({ permissions: ["camera", "microphone"] });

	test.beforeEach(async ({ request }) => {
		await stubMode(request, "ok");
		await clearActive(request, env("E2E_STUDENT_A_EMAIL"));
	});

	test("camera check and privacy acknowledgement gate the start; nothing is recorded", async ({ page }) => {
		const errors = watchErrors(page);
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await page.goto(PAGE);
		await page.locator("#mi-role").fill("Frontend Developer");
		await page.locator("label[for='mode-video']").click(); // the radio itself is visually hidden (sr-only)
		await expect(page.getByRole("radio", { name: "Video" })).toBeChecked();
		await page.getByRole("button", { name: "Continue" }).click();
		await giveConsent(page); // CA-09 M5: before the camera lobby too

		const start = page.getByRole("button", { name: "Start interview" });
		await expect(start).toBeDisabled();
		await page.getByRole("button", { name: "Turn on camera" }).click();
		await expect(page.getByText("Camera is on")).toBeVisible();
		await expect(start).toBeDisabled(); // acknowledgement still missing
		await page.getByRole("checkbox", { name: /I understand how my camera and microphone are used/ }).check();
		await expect(start).toBeEnabled();
		await start.click();

		await expect(page.getByText("Tell me about yourself.")).toBeVisible({ timeout: 30_000 });
		await answer(page, "I built a responsive dashboard in React for our college fest.");
		await expect(page.getByText(/Practice question 2/)).toBeVisible();
		await page.getByRole("button", { name: "End interview" }).click();
		await page.getByRole("button", { name: "Yes, end" }).click();
		await expect(page.getByRole("heading", { name: "Interview complete" })).toBeVisible();
		await expect(page.getByText(/It was not recorded, uploaded or\s+analysed/)).toBeVisible();
		expect(errors).toEqual([]);
	});
});
