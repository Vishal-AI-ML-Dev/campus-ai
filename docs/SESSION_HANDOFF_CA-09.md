# CA-09 — AI Mock Interview & Assessment Platform — Session Handoff

**STATUS: IN PROGRESS — implementation and validation complete, AWAITING OWNER ACCEPTANCE** (started with owner
approval 2026-12-02). Not closed; no closure commit; closure needs separate owner approval. Recommendation: §11; open gates: §12.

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

## 5. Gaps closed in CA-09

| Work item | Result |
|---|---|
| **W1** Browser workflows (no mock-interview Playwright spec had ever been committed) | **DONE** `3f00c9d`: `frontend/e2e/mock-interview.spec.ts` + `scripts/e2e/stub_interview_worker.py` (loopback-only stand-in speaking the worker's interview contract; no LLM, nothing paid; backend still validates every report). See §7 |
| **W2** Lifecycle concurrency audit | **DEFECT FOUND AND FIXED** `9495288` (KNOWN_ISSUES **M1**): `end_session` (finish/abandon for text/voice/video) wrote the session unconditionally — a stale request could flip completed → abandoned or reopen abandoned → completed (report-eligible) and overwrite plan meta. Now a conditional UPDATE on `status IN ('setup','in_progress')` (first terminal transition wins; still beats an in-flight AI step), same rule as the coding round's `end()`. Tests: 3 SQLite regressions (all 3 failed before the fix), Postgres 8-thread finish/abandon race `e2f9823`, browser late-abandon check. Other paths audited and already guarded: create (row lock), start/answer/next (lease + CAS), report (lease + unique key), coding (conditional updates), overdue expiry (CAS) |
| **W3** Cross-phase checks | **No gap.** Roles are unchanged since the subsystem (`student/teacher/tpo/admin/recruiter`; HOD/principal are teacher designations): students only on interview routes (staff 403), ops admin+TPO view / admin edit, company admin+TPO write; existing tests cover teacher/recruiter 403. `AI_DISABLED_FEATURES=mock_interview` and the kill switch refuse interview plan/turn (existing `test_ai_governance.py`). Résumé consent observation → KNOWN_ISSUES **M5** (decision, no change) |
| **W4** Final validation | **DONE**, §6 |

## 6. Final validation (2026-12-02, sequential, code at `e2f9823`)

| Suite | Command / environment | Result |
|---|---|---|
| Backend full (SQLite, offline) | `backend: .venv/Scripts/python -m pytest -p no:cacheprovider -q -rfEs --junitxml=…` | **1 160 tests: 1 119 passed, 0 failed, 0 errors, 41 skipped** (6 min 41 s). Skips: 34 opt-in Postgres RLS (run below), 3 paid live Groq, 2 live storage, 1 live worker+Qdrant, 1 Redis+worker |
| `tests_pg_api` (full) | Disposable Postgres 16 container (`127.0.0.1` only), DB recreated by `scripts/ci/pg_suite_setup.sh`, as NOBYPASSRLS `app_user`; `pytest tests_pg_api --confcutdir=tests_pg_api` | **275 tests: 273 passed, 0 failed, 2 skipped** (48 min). Skips: 2 Redis queue tests (`RQ_TEST_REDIS_URL` unset). Includes the new parallel finish/abandon test |
| RLS / tenant isolation | `pytest tests/*rls_postgres*.py` with `RLS_TEST_DATABASE_URL` (same cluster) | **34 passed**, 0 failed, 0 skipped |
| Migrations | Empty → head `b7d9f1a3c5e8` (5 times via the setup script); head down −1 → up → down −1 → up | **OK.** CA-09 adds **no migration**. After re-upgrade all 7 `mock_interview_*` and 8 `career_*` tables: ENABLE + FORCE RLS, `tenant_isolation` policy, `app_user` DML grants |
| AI worker full | `ai-worker: .venv/Scripts/python -m pytest -p no:cacheprovider -q -rfEs` with `CAREER_QDRANT_TEST_URL` = disposable Qdrant 1.18.3 | **185 tests: 179 passed, 0 failed, 6 skipped** (76 s). Skips: 1 paid live Groq, 5 face-Qdrant (face recognition out of scope; `FACE_ENABLED` off). The Sentry-privacy subprocess tests (CA-08 R16) ran and passed |
| Frontend unit | `npm run test:unit` | **319/319** |
| TypeScript | `npx tsc --noEmit` | clean |
| ESLint | `npm run lint` | **0 errors**, 2 old warnings (`e2e/smoke.spec.ts`, unused eslint-disable) |
| Browser (Playwright) | §7 | **6/6, repeated 6/6** |

Targeted runs during implementation (not added to the totals above): mock-interview session/voice/video/report suites
127 passed after the fix; `tests_pg_api/test_mock_interview_pg.py` 7/7.

## 7. Browser workflows

Local stack: backend (development, `app_user` on the disposable Postgres, `AI_MOCK_INTERVIEW_ENABLED=true`,
`AI_MOCK_INTERVIEW_TENANT_IDS=1`, video flags on for institute 1 only), stub worker, `next build` + `next start` with
`NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`, `NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED=true`,
`NEXT_PUBLIC_MOCK_INTERVIEW_VIDEO_ENABLED=true`; synthetic accounts from `backend/scripts/seed_ca08_e2e.py` (A=1, B=2,
C=3). Flags were set in the shell for this throwaway stack only; nothing changed in code or templates.

| Workflow | Result |
|---|---|
| Text HR interview: setup → instructions → 3 answers → natural end + closing message → report (scores by category, disclaimer "practice scores do not predict selection…", recommendations) → history "View report"; no page/console errors | pass |
| Cancel before starting → "Interview cancelled", no report | pass |
| End early after one answer → completed; a late abandon via API returns `completed` (M1 regression) | pass |
| Provider outage (stub 502): answer kept, "next question did not load" → retry after recovery → continues | pass |
| Isolation/roles: other student 404 on session/report/abandon and empty history; teacher 403; TPO of institute B and student of institute C 404 (feature off for them); C's page shows the "not available" notice | pass |
| Video (Chromium **fake** camera — simulation, not a real device): Start disabled until camera on **and** privacy box ticked; interview runs; finished screen states the video was not recorded/uploaded/analysed | pass |

Run twice in a row on a freshly seeded DB: 6/6 and 6/6. An earlier repeat on the same seed failed at session creation
because the backend's daily limit (10 per student) was reached — correct behaviour; the spec header now documents it.
Answer text was searched for in the backend log: **not present**; 0 ERROR lines.

## 8. Security and tenant-isolation evidence

Server-derived tenant and ownership on every route (404 outside tenant/ownership, 403 for wrong role) — SQLite API
tests, `tests_pg_api` as NOBYPASSRLS `app_user`, 34 RLS tests (default deny, cross-tenant invisibility, WITH CHECK),
browser isolation workflow. Admin controls and company-profile writes audited content-free (unchanged). Interview LLM
calls untraced; no raw interview content in logs (browser-run check). The fix (M1) also closes a path by which an
abandoned interview could become report-eligible. No secret, `.env` value or real data used; throwaway passwords were
generated into the session scratchpad and never printed.

## 9. AI behaviour

Unchanged by CA-09. Deterministic and AI parts stay separate: the backend recomputes every category and overall score
from the worker's per-question scores, rejects any score whose evidence is not a quote of the student's stored answer,
rejects reports that do not match the transcript, and shows a disclaimer that the result is practice feedback and
does not predict selection. Provider failures → 503 with the answer kept and a retry path (browser-verified). **No
live provider call was made** (no paid test approved); live quality is open (M2 / R25).

## 10. Git, flags and environment state

Commits on `feature/ca-09-ai-mock-interview-assessment` after `420ac89` (local only; not pushed, no PR, not merged, not
deployed): `0ff44ed` docs start, `ab40e2c` docs path fix, `9495288` fix M1, `3f00c9d` browser spec + stub, `e2f9823`
Postgres test, plus this documentation commit. Changed code: `backend/app/services/mock_interview.py` (`end_session`
only); everything else is tests, a test-only script and docs. No migration, no API response, table, column or env var
changed. Flags: all defaults unchanged and OFF; allow-lists empty; no institute enabled; Groq default model unchanged.
Disposable containers `ca09-pg` (Postgres 16) and `ca09-qdrant` were created for this session on `127.0.0.1` only
and stopped at the end; venvs and `node_modules` exist only in this worktree. No other worktree was modified.

## 11. Recommendation

**A. Ready for Owner Acceptance with Documented Limitations.** Every CA-09 roadmap item is implemented and verified
by automated, Postgres and browser tests on the integrated baseline; the one defect found (M1) is fixed with
regression tests. Accepting does **not** make the feature pilot-ready: M2 (live AI, with CA-08 R25), M3 (real devices),
M4 (coding gates/review), M5 (consent decision) and every CA-08 pilot gate remain open. Not production ready.

## 12. Gates CA-09 cannot close (stay open)

Live Groq/Gemini run of the interview engine (R25 — paid, needs owner approval); real-device voice/video matrix;
Phase 8 G2–G5 and human review of the 24 coding problems; staging (R1, Linux worker + Redis); CA-08 pilot gates R24,
R25, R1, deployment/security checks. CA-01/CA-02 deferred; CA-10 not started; CA-11 future scope.
