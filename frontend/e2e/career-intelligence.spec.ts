import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * CA-08 AI Career Intelligence - browser workflows against a LOCAL stack:
 *   backend AI_CAREER_INTELLIGENCE_ENABLED=true with institutes A and B listed in
 *   AI_CAREER_INTELLIGENCE_TENANT_IDS (institute C NOT listed); AI worker with
 *   CAREER_INTELLIGENCE_ENABLED=true and a disposable Qdrant; frontend built with
 *   NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED=true.
 * Accounts come from backend/scripts/seed_ca08_e2e.py (never committed):
 *   E2E_PASSWORD, E2E_ADMIN_A_EMAIL, E2E_TPO_A_EMAIL, E2E_TEACHER_A_EMAIL,
 *   E2E_STUDENT_A_EMAIL, E2E_STUDENT_A2_EMAIL, E2E_TPO_B_EMAIL, E2E_STUDENT_C_EMAIL.
 * The worker's text generator decides what answers look like (a real provider,
 * or the offline CAREER_TEST_LLM=extractive generator); assertions only rely on
 * grounding labels and citations, which the backend validates either way.
 * Unique titles per run, so it can be repeated on the same database.
 * Set E2E_EXPECT_WORKER_DOWN=1 (worker stopped) to run only the outage check.
 */

const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/$/, "");
const FRONTEND_ORIGIN = new URL(process.env.FRONTEND_URL || "http://localhost:3000").origin;
const PASSWORD = process.env.E2E_PASSWORD || "";
const env = (k: string) => process.env[k] || "";
const RUN = Date.now().toString().slice(-6);
const WORKER_DOWN = process.env.E2E_EXPECT_WORKER_DOWN === "1";

async function login(page: Page, email: string) {
	await page.context().clearCookies();
	const res = await page.request.post(`${API_URL}/v1/auth/login`, { form: { username: email, password: PASSWORD }, headers: { Origin: FRONTEND_ORIGIN } });
	expect(res.ok(), `login ${email}: ${res.status()}`).toBeTruthy();
}

async function apiAs(request: APIRequestContext, email: string) {
	const res = await request.post(`${API_URL}/v1/auth/login`, { form: { username: email, password: PASSWORD } });
	expect(res.ok(), `token ${email}`).toBeTruthy();
	const headers = { Authorization: `Bearer ${(await res.json()).access_token as string}` };
	return {
		get: (p: string) => request.get(`${API_URL}/v1${p}`, { headers }),
		post: (p: string, data?: unknown) => request.post(`${API_URL}/v1${p}`, { headers, data }),
		put: (p: string, data?: unknown) => request.put(`${API_URL}/v1${p}`, { headers, data }),
		del: (p: string) => request.delete(`${API_URL}/v1${p}`, { headers }),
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
}

const HANDBOOK = (run: string) =>
	`# Placement registration\nStudents of this institute need at least 75 percent attendance to register for campus placement drives (rule ${run}).\n` +
	`# Resume policy\nResumes for campus drives must fit on one page and list verified projects first.\n`;

test.describe.configure({ mode: "serial" });

test("11-13: admin uploads an approved document, it is indexed and isolated", async ({ page, request }) => {
	test.skip(WORKER_DOWN, "outage-only run")
	const errors = watchErrors(page);
	await login(page, env("E2E_TPO_A_EMAIL"));
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /Career Knowledge Base/ }).first().click();
	await expect(page.getByRole("heading", { name: "Career Knowledge Base" })).toBeVisible();
	await page.getByLabel(/^File/).setInputFiles({ name: `handbook-${RUN}.md`, mimeType: "text/markdown", buffer: Buffer.from(HANDBOOK(RUN)) });
	await page.getByLabel("Title").fill(`Placement Handbook ${RUN}`);
	await page.getByLabel("Category").first().selectOption("policy");
	await page.getByRole("button", { name: "Upload", exact: true }).click();
	await expect(page.getByText(/Uploaded\. Indexing runs in the background/)).toBeVisible();
	const row = page.getByRole("row", { name: new RegExp(`Placement Handbook ${RUN}`) });
	await expect(row.getByText("indexed", { exact: true })).toBeVisible({ timeout: 90_000 });
	// Retrieval check shows our own passage.
	await page.getByLabel("Test question").fill("What attendance do I need for placement drives?");
	await page.getByRole("button", { name: "Search", exact: true }).last().click();
	await expect(page.getByText(new RegExp(`rule ${RUN}`)).first()).toBeVisible();
	// Unsupported file type is refused before upload.
	await page.getByLabel(/^File/).setInputFiles({ name: "tool.exe", mimeType: "application/octet-stream", buffer: Buffer.from("MZ") });
	await expect(page.getByText(/Allowed file types/)).toBeVisible();
	// Institute B cannot see or delete institute A's document (13).
	const a = await apiAs(request, env("E2E_TPO_A_EMAIL"));
	const docs = await (await a.get(`/career/knowledge/documents?q=${RUN}`)).json();
	expect(docs.length).toBe(1);
	const b = await apiAs(request, env("E2E_TPO_B_EMAIL"));
	expect((await b.get(`/career/knowledge/documents/${docs[0].id}`)).status()).toBe(404);
	expect((await b.del(`/career/knowledge/documents/${docs[0].id}`)).status()).toBe(404);
	const bSearch = await (await b.post("/career/knowledge/search", { query: "attendance for placement drives" })).json();
	expect(JSON.stringify(bSearch)).not.toContain(`rule ${RUN}`);
	// Students cannot manage documents.
	const s = await apiAs(request, env("E2E_STUDENT_A_EMAIL"));
	expect((await s.get("/career/knowledge/documents")).status()).toBe(403);
	expect(errors).toEqual([]);
});

test("1-5: consent, grounded answer with citation, honest unanswerable answer", async ({ page, request }) => {
	test.skip(WORKER_DOWN, "outage-only run")
	const errors = watchErrors(page);
	const s = await apiAs(request, env("E2E_STUDENT_A_EMAIL"));
	await s.put("/career/consent", { ai_processing: false, profile_context: false, notice_version: "2026-12-23" });
	await login(page, env("E2E_STUDENT_A_EMAIL"));
	await page.goto("/dashboard");
	await page.getByRole("link", { name: /Career Intelligence/ }).first().click();
	await expect(page.getByRole("heading", { name: "Career Intelligence", exact: true })).toBeVisible();
	await openTab(page, "AI Mentor");
	await expect(page.getByText("AI consent needed")).toBeVisible();
	// Deny stays denied: the API refuses too.
	expect((await s.post("/career/mentor/ask", { question: "hello" })).status()).toBe(403);
	await page.getByRole("button", { name: "Review the AI privacy notice" }).click();
	await expect(page.getByText(/External AI provider/)).toBeVisible();
	await page.getByLabel(/Allow AI processing/).check();
	await page.getByRole("button", { name: "Save my choices" }).click();
	await expect(page.getByText("Your choices were saved.")).toBeVisible();
	await openTab(page, "AI Mentor");
	await page.getByLabel("Your question").fill("What attendance do I need to register for campus placement drives?");
	await page.getByRole("button", { name: "Ask", exact: true }).click();
	await expect(page.getByText("From your institute's documents").first()).toBeVisible({ timeout: 60_000 });
	const cite = page.getByRole("button", { name: new RegExp(`\\[S\\d+\\] Placement Handbook ${RUN}`) });
	await expect(cite).toBeVisible();
	await cite.click();
	await expect(page.locator("blockquote").filter({ hasText: `rule ${RUN}` })).toBeVisible();
	// Unanswerable in a new conversation.
	await page.getByRole("button", { name: "New", exact: true }).click();
	await page.getByLabel("Your question").fill("What time does the hostel mess close on Sundays?");
	await page.getByRole("button", { name: "Ask", exact: true }).click();
	await expect(page.getByText(/General AI guidance|Not covered by your institute/).first()).toBeVisible({ timeout: 60_000 });
	await expect(page.getByRole("button", { name: /\[S1\]/ })).toHaveCount(0);
	expect(errors).toEqual([]);
});

test("6-10: résumé, AI suggestion, PDF export, ATS, proof score, roadmap", async ({ page }) => {
	test.skip(WORKER_DOWN, "outage-only run")
	const errors = watchErrors(page);
	await login(page, env("E2E_STUDENT_A_EMAIL"));
	await page.goto("/dashboard/career?tab=resume");
	await page.getByLabel("Title").last().fill(`CV ${RUN}`);
	await page.getByRole("button", { name: "Create from my profile" }).click();
	await expect(page.getByText(`Editing: CV ${RUN}`)).toBeVisible();
	await expect(page.getByText("Verified record").first()).toBeVisible();
	// AI wording help on the verified project, applied by the student.
	const suggest = page.getByRole("button", { name: "Suggest wording" }).first();
	await suggest.click();
	await expect(page.getByRole("button", { name: "Use this text" })).toBeVisible({ timeout: 60_000 });
	await page.getByRole("button", { name: "Use this text" }).click();
	await expect(page.getByText("AI suggestion").first()).toBeVisible();
	await page.getByRole("button", { name: "Save", exact: true }).click();
	await expect(page.getByText("Saved.", { exact: true })).toBeVisible();
	await page.getByRole("button", { name: "Preview" }).click();
	await expect(page.getByLabel("Résumé preview")).toContainText("Library API");
	const download = page.waitForEvent("download");
	await page.getByRole("button", { name: "Export PDF" }).click();
	expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
	// ATS (8)
	await openTab(page, "ATS Analyzer");
	await page.getByLabel("Job title").fill(`Backend intern ${RUN}`);
	await page.getByRole("textbox", { name: /Job description/ }).fill("Backend developer intern. Requirements: Python, SQL and REST APIs are required. Nice to have: Docker and AWS.");
	await page.getByRole("button", { name: "Analyse", exact: true }).click();
	await expect(page.getByText(/not an employer ATS score/)).toBeVisible({ timeout: 30_000 });
	await expect(page.getByText("Matched skills")).toBeVisible();
	await page.getByText("How is this score calculated?").click();
	await expect(page.getByText(/always give the same result/)).toBeVisible();
	// Proof score (9)
	await openTab(page, "Proof Score");
	await page.getByRole("button", { name: /^Python/ }).click();
	await expect(page.getByText(/Skill claim: Python/)).toBeVisible();
	await page.getByText("How is the Proof Score calculated?").click();
	await expect(page.getByText(/not shown to staff/)).toBeVisible();
	// Roadmap (10)
	await openTab(page, "Roadmap");
	await page.getByRole("button", { name: /Create (roadmap|a roadmap for this goal)/ }).click();
	await expect(page.getByText(/Roadmap created|New roadmap created/)).toBeVisible();
	const first = page.getByRole("checkbox", { name: /^Mark .* as done$/ }).first();
	const label = (await first.getAttribute("aria-label")) || "";
	await first.click();
	// Controlled by the server: checked once the save returns.
	await expect(page.getByRole("checkbox", { name: label.replace(/as done$/, "as not done") })).toBeChecked();
	await expect(page.getByText(/ - 1\/\d+ tasks/)).toBeVisible();
	// Skill gap + readiness
	await openTab(page, "Skill gap & readiness");
	await page.getByRole("button", { name: "Check my skill gap and readiness" }).click();
	await expect(page.getByText(/Career readiness - \d+ of 7 indicators met/)).toBeVisible();
	expect(errors).toEqual([]);
});

test("14 + 16: other student cannot read AI data; unlisted institute keeps the app unchanged", async ({ page, request }) => {
	test.skip(WORKER_DOWN, "outage-only run")
	const a = await apiAs(request, env("E2E_STUDENT_A_EMAIL"));
	const convos = await (await a.get("/career/mentor/conversations")).json();
	const resumes = await (await a.get("/career/resumes")).json();
	const analyses = await (await a.get("/career/ats/analyses")).json();
	expect(convos.length && resumes.length && analyses.length).toBeTruthy();
	const a2 = await apiAs(request, env("E2E_STUDENT_A2_EMAIL"));
	expect((await a2.get(`/career/mentor/conversations/${convos[0].id}`)).status()).toBe(404);
	expect((await a2.get(`/career/resumes/${resumes[0].id}`)).status()).toBe(404);
	expect((await a2.get(`/career/ats/analyses/${analyses[0].id}`)).status()).toBe(404);
	expect(await (await a2.get("/career/proof")).json()).toMatchObject({ skills: [] });
	const tpo = await apiAs(request, env("E2E_TPO_A_EMAIL"));
	expect((await tpo.get("/career/proof")).status()).toBe(403);
	// Institute C is not in the allow-list: no nav entry, the page says it is off, other pages work.
	const errors = watchErrors(page);
	await login(page, env("E2E_STUDENT_C_EMAIL"));
	await page.goto("/dashboard");
	await expect(page.getByRole("link", { name: /Career Intelligence/ })).toHaveCount(0);
	await page.goto("/dashboard/career");
	await expect(page.getByText("Career Intelligence is switched off for your institute")).toBeVisible();
	const c = await apiAs(request, env("E2E_STUDENT_C_EMAIL"));
	expect((await c.get("/career/access")).status()).toBe(404);
	await page.goto("/dashboard/skills");
	await expect(page.getByRole("heading").first()).toBeVisible();
	expect(errors).toEqual([]);
	// Clean up this run's document so later runs' retrieval stays unambiguous.
	const docs = await (await tpo.get(`/career/knowledge/documents?q=${RUN}`)).json();
	for (const d of docs) expect((await tpo.del(`/career/knowledge/documents/${d.id}`)).status()).toBe(204);
});

test.describe("15: provider outage", () => {
	test.skip(!WORKER_DOWN, "run with E2E_EXPECT_WORKER_DOWN=1 after stopping the AI worker");
	test("mentor shows a safe error when the AI worker is down", async ({ page }) => {
		await login(page, env("E2E_STUDENT_A_EMAIL"));
		await page.goto("/dashboard/career?tab=mentor");
		await page.getByLabel("Your question").fill("Anything new?");
		await page.getByRole("button", { name: "Ask", exact: true }).click();
		await expect(page.getByRole("alert").filter({ hasText: /unavailable right now/ })).toBeVisible({ timeout: 60_000 });
		await expect(page.getByText(/Traceback|ConnectError|Exception/)).toHaveCount(0);
	});
});
