# CA-09 — AI Mock Interview & Assessment Platform — Session Handoff

**STATUS: IN PROGRESS** (started with owner approval 2026-12-02). Not closed; closure needs separate owner approval.

## 1. Preflight (2026-12-02)

| Item | Result |
|---|---|
| Baseline | CA-08 closure `420ac892ef88f7a01162d19b260cbbde5b1c7f23` ("docs(ca-08): close phase with documented limitations") — exists; its history contains every CA-08 commit (`93404fc` … `420ac89`, incl. corrections `ee0431d`, `182b0cb`, `3119484`, `2415f52`, `5a47fbd`) on top of CA-07 closure `4bbc8eb` |
| Branch / worktree | `feature/ca-09-ai-mock-interview-assessment` in `D:\Campus_Ai-ca-09`, created with `git worktree add -b … 420ac89`; neither existed before. No other worktree was touched (the CA-08 worktree is clean at `420ac89`) |
| Environments | `backend/.venv`, `ai-worker/.venv` via `uv sync --frozen`; `frontend/node_modules` via `npm ci` (all exit 0) |
| Docker | 29.10.1 available (for disposable Postgres) |

## 2. Scope source

`docs/ROADMAP.md` CA-09 lists ten items and nothing else. Each corresponds to the AI Mock Interview subsystem's
historical Phases 3–9 (state: `docs/mock-interview/PROJECT_STATE.md`; specs in `docs/mock-interview/specs/`), which are
**already in the CA-08 baseline**. Per the owner's start instruction ("do not rebuild an existing working feature"),
CA-09 = verify the subsystem on the integrated CampusAI baseline (CA-03…CA-08 changes on top of it) and close real
gaps. No new requirements are invented.

## 3. Requirements checklist (scope discovery)

Legend: **IMPL** implemented in baseline · **VERIFIED-BASELINE** automated tests pass on `420ac89` (§4) ·
**GAP** missing work CA-09 can do locally · **GATE** needs owner/infra, cannot be closed locally.

| # | Roadmap item | Student workflow | Staff workflow | Backend / DB | Frontend | Status |
|---|---|---|---|---|---|---|
| 1 | Text interview | `/dashboard/mock-interview`: create → start → answer/next → finish or abandon; one active session; overdue sessions close themselves | — | `routers/mock_interview.py`, `services/mock_interview.py`; tables `mock_interview_sessions/turns/reports` (RLS, migration Phase 2); states `setup → in_progress → evaluating → completed`, `abandoned`, `failed` | `components/mock-interview/*` | IMPL, VERIFIED-BASELINE |
| 2 | Question generation | plan from profile + optional own résumé (ownership enforced server-side) + JD | — | worker `interview/graph.py` (LangGraph plan/turn graphs, structured output + JSON fallback, heuristic fallback when the LLM fails) | — | IMPL, VERIFIED-BASELINE (stubbed LLM); live model GATE (R25) |
| 3 | Evaluation | report + per-turn feedback; disclaimer (not a hiring decision) | — | `services/mock_interview_report.py`, worker `interview/report.py` + `rubric.py`; deterministic score aggregation separate from LLM text; unique key on report (parallel generation → one row) | report view | IMPL, VERIFIED-BASELINE |
| 4 | Voice workflow | browser STT/TTS, student edits transcript, `answer_source=stt/typed`; no audio stored | — | flag `AI_MOCK_INTERVIEW_VOICE_ENABLED` | speech dictation | IMPL; real devices GATE (Phase 5 A1) |
| 5 | Video workflow | lobby + room; camera stays local | — | flags `AI_MOCK_INTERVIEW_VIDEO_ENABLED` + tenant list | video room | IMPL; real devices GATE (RD-01…RD-24) |
| 6 | Mic/camera verification | device check in the lobby | — | — | `cameraMedia`, permissions policy (`microphone=(self)` only with the build flag) | IMPL; real devices GATE |
| 7 | Coding review workflow | review-only coding round, AI hints/explanations, review feedback (never a score) | — | `mock_interview_coding*`; flags `AI_MOCK_INTERVIEW_CODING_*`; `code-runner/` standalone, not connected | coding panel | IMPL; all 24 problems are drafts (production serves none) — GATE (human reviewer); execution GATE (G2–G5) |
| 8 | Company profiles | interview with a published company context | admin/TPO create/publish/archive, audited content-free | `mock_interview_company*`; flag `AI_MOCK_INTERVIEW_COMPANY_ENABLED` | `/dashboard/interview-company-profiles` | IMPL, VERIFIED-BASELINE |
| 9 | Feedback and interview history | `/history`, past session + report, own only (404 otherwise) | faculty campaigns see completion status only (Phase 9) | history endpoints | history list | IMPL, VERIFIED-BASELINE |
| 10 | Operations and concurrency tests | quotas/usage `/usage/me` | admin/TPO view, admin edits controls (audited) at `/dashboard/interview-operations` | usage ledger, institute caps, circuit breaker, AI governance (kill switch, idempotency, concurrency cap), `/metrics` token; Postgres parallel tests for create/start/answer/report/coding/caps | ops page | IMPL; see §5 for gaps |

Cross-cutting:
- **Tenancy/authorization:** tenant GUC on routers, every query filtered by `tenant_id`, own-session 404, RLS on all
  mock-interview tables (`tests/test_mock_interview*_rls_postgres.py`, opt-in). Admin ops: `admin`+`tpo` view, `admin`
  edit.
- **AI provider:** Groq default `openai/gpt-oss-120b` (CA-08 R21) unchanged; interview LLM calls untraced
  (no Langfuse/LangSmith); every call through `ai_governance`.
- **Audit/retention:** controls and company-profile writes audited; retention script + runbook
  `docs/mock-interview/runbooks/data-retention.md`.
- **Flags:** all default OFF, tenant allow-lists empty (unchanged by CA-09).

Observation (not changed, for the owner): the CA-08 AI-processing consent covers mentor/résumé/ATS only. The mock
interview uses a résumé only when the student explicitly selects one for that session; this pre-existing design is
recorded here, not altered.

## 4. Baseline verification on `420ac89` (before any CA-09 change)

| Suite | Command | Result |
|---|---|---|
| Backend mock-interview + governance | `backend: .venv/Scripts/python -m pytest -p no:cacheprovider -q -rfEs tests/test_mock_interview_*.py tests/test_ai_governance.py` | **447 passed, 0 failed, 20 skipped**, exit 0 (51 s). Skips: opt-in Postgres RLS tests (`RLS_TEST_DATABASE_URL` unset). Counts taken from the progress markers (the run printed no final summary line) |
| Worker interview | `ai-worker: .venv/Scripts/python -m pytest -p no:cacheprovider -q tests/test_interview_*.py` | **106 passed**, 0 failed |
| Frontend unit | `npm run test:unit` | **319/319** |
| TypeScript | `npx tsc --noEmit` | clean |

## 5. Gaps CA-09 will close locally (plan)

- **W1** Browser workflows: no committed Playwright spec covers any mock-interview workflow (earlier Phase 5/6/9
  "browser smoke" runs were scripted and not committed). Add `frontend/e2e/mock-interview.spec.ts`.
- **W2** Lifecycle concurrency audit: check races not yet covered by tests (finish vs answer, abandon vs
  answer/report, double finish); add tests; fix any defect found.
- **W3** Cross-phase checks: CA-04 roles (HOD, principal, faculty, recruiter …) on mock-interview admin/company
  endpoints; governance kill switch / disabled feature for interview paths.
- **W4** Final validation: full backend, `tests_pg_api` + RLS on disposable Postgres, migration up/down/up, worker
  full suite, frontend unit/tsc/lint, Playwright.

## 6. Gates CA-09 cannot close (stay open)

Live Groq/Gemini run of the interview engine (R25 — paid, needs owner approval); real-device voice/video matrix;
Phase 8 G2–G5 and human review of the 24 coding problems; staging (R1, Linux worker + Redis); CA-08 pilot gates R24,
R25, R1, deployment/security checks. CA-01/CA-02 deferred; CA-10 not started; CA-11 future scope.
