# CA-09 — AI Mock Interview & Assessment Platform — Session Handoff

**STATUS: CLOSED — Owner Accepted with Documented Limitations (2026-12-02).** Started with owner approval 2026-12-02; closure approved by the owner 2026-12-02 (§14). M1, M5 and M7 resolved; M2/R25, M3, M4, M6 and M8 accepted and still open; CA-08 pilot gates still outstanding. Sections §1–§13 are the dated working record; §14 is the closure record.

## 1. Preflight (2026-12-02)

| Item | Result |
|---|---|
| Baseline | CA-08 closure `420ac892ef88f7a01162d19b260cbbde5b1c7f23` ("docs(ca-08): close phase with documented limitations") — exists; its history contains every CA-08 commit (`93404fc` … `420ac89`, incl. corrections `ee0431d`, `182b0cb`, `3119484`, `2415f52`, `5a47fbd`) on top of CA-07 closure `4bbc8eb` |
| Branch / worktree | `feature/ca-09-ai-mock-interview-assessment` in `<worktrees-dir>\Campus_Ai-ca-09`, created with `git worktree add -b … 420ac89`; neither existed before. No other worktree was touched (the CA-08 worktree is clean at `420ac89`) |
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

## 13. Privacy correction M5 — per-session AI-processing consent (owner decision 2026-12-02)

Owner decision: an AI mock interview needs a separate, explicit, per-session AI-processing consent. CA-09 stays OPEN.

### 13.1 Data flow before the correction (traced from code at `19e0bed`)

| Step | Where | What is sent to the AI worker | Consent check before M5 |
|---|---|---|---|
| Résumé choice | `InterviewSetupForm` (`#mi-resume`, own résumés from `GET /options`) → `POST /mock-interview/sessions` stores only `resume_id` (ownership checked) | nothing | none |
| Plan + opening question | `POST /sessions/{id}/start` → `mock_interview.start_session` → worker `/interview/plan` and `/interview/turn` | `config` (type, difficulty, duration, target role, company name, language); `profile` = verified skill names, up to 10 verified project titles + contribution notes, CGPA (attendance computed but dropped); `resume_text` = the selected résumé's markdown, first 8 000 characters (it may contain the student's name and contact details); `job_description`; `company_context` (published institute profile) when chosen | **none** |
| Next question | `POST /answer` and `POST /next` → `advance` → `/interview/turn` | the above + transcript (questions, answers incl. reviewed speech-to-text, evaluations), remaining time | **none** |
| Report | `POST /report` → `mock_interview_report.generate_report` → `/interview/report` | config, slim plan, transcript (no profile/résumé) | **none** |
| Coding round | `start` (no AI) → hints `/interview/coding/hint`, explanation `/interview/coding/followup`, feedback `/interview/coding/review` | problem (public material), language, the student's code, explanation Q&A, hints used | **none** |
| JD skills | `POST /company/jd-skills` (student) → `/interview/jd/skills` | the job-description text only; no session, résumé, profile or answers | none (not session-bound) |

Provider operations: the worker (`ai-worker/interview/*`) calls the configured LLM (Groq default `openai/gpt-oss-120b`,
or Gemini) through LangChain with tracing disabled. There is **no background queue** for mock interviews: every AI call
runs synchronously inside the student's request (retries = the student repeating the request; the worker HTTP client
retries connection errors only). All calls go through `mock_interview_ai._post`. CA-08 Career Intelligence consent
(`career_ai_consents`) was never consulted by the mock interview.

### 13.2 Design (implemented)

- **Record** (`mock_interview_consents`, migration `c2e4a6b8d0f1`, additive): one immutable row per session — `tenant_id`,
  `session_id`, `student_id`, `decision` (`granted`/`declined`), `notice_version` (`mi-ai-consent-v1`), `decided_at`.
  Composite FKs `(session_id, tenant_id)` and `(student_id, tenant_id)`, unique `session_id`, CHECK on `decision`,
  ENABLE + FORCE RLS + `tenant_isolation`. No content column; résumé text is never copied.
- **API** (student only, own session, 404 otherwise; staff 403; flag off 404): `GET /mock-interview/sessions/{id}/consent`
  (the notice: purpose, processor, the exact list of what THIS session sends — naming the selected résumé by title —,
  limits, the recorded decision); `POST …/consent {decision, notice_version}` — only while the session is `setup`;
  same decision again = no-op; different decision = 409; stale notice version = 409; extra fields (e.g. `student_id`,
  `tenant_id`) = 422. **Declined** → the session is cancelled (`abandoned`, `end_reason = consent_declined`; a coding
  round via its own `end`) with no AI processing and a user-facing explanation.
- **Server enforcement, two independent layers:** (1) `mock_interview_consent.require(db, s)` before every AI step —
  `start_session`, `advance`, `generate_report`, coding `start`, coding feedback (409 before any lease, ledger row or
  call); coding hint / explanation follow-up treat "no consent" exactly like an AI outage (slot given back / fixed
  fallback question) and send nothing. (2) `mock_interview_ai._post` first calls `assert_transport_allowed`: every
  session worker call must run inside `session_ai_scope(proof)` for **that** session and institute, otherwise 409 before
  governance, breaker, ledger or HTTP. Only `/interview/jd/skills` (no session) is exempt.
- **Frontend:** `InterviewConsentGate` wraps every session in `setup` (text, voice, video lobby, coding round) — the start
  screens mount only after a `granted` decision. Unticked checkbox; "Allow and continue" disabled until ticked;
  "Don't allow"; loading / error (retry) / saving / declined states; résumé selection is not consent; the CA-08
  consent is not reused.
- **No feature flag of its own:** the consent is unconditional inside the (still flag-off) mock interview; a privacy
  control behind an off-by-default flag would be off by default.

### 13.3 Notes and limitations of M5

- `POST /company/jd-skills` is not session-bound and sends only job-description text. **Superseded (owner decision
  2026-12-02): it now needs its own action-level acknowledgement — §13.5.**
- Sessions created before M5 (none exist outside test databases; nothing was ever deployed) have no consent row: they
  can be finished or abandoned, but every AI step is refused.
- ~~A declined session counts toward the 10 new interviews per student per day.~~ **Superseded (owner decision
  2026-12-02): only started interviews consume the daily quota — §13.5.**
- Consent is per session by design; there is no "remember my choice".
- The notice text is versioned (`mi-ai-consent-v1`); changing it requires a new version (older pages get 409 and reload).

### 13.4 Verification evidence for M5 (2026-12-02) — PARTIAL

| Check | Result |
|---|---|
| New SQLite consent tests `tests/test_mock_interview_consent.py` | **15 passed** (no / explicit / declined consent, repeats, stale notice, malformed and extra-field bodies, every AI step incl. coding hint/follow-up/feedback on a session without consent, worker retry after consent, transport refusal without the session's own proof, cross-student / cross-institute / staff / flag off, CA-08 consent not accepted, minimal record columns, no résumé text in record or log) |
| Mutation checks (temporary, reverted byte-for-byte) | server check `require` disabled → **7 of 15** consent tests fail; transport gate disabled → the transport test and the ledger no-context test fail. Both layers are independently covered |
| Affected existing suites (all `test_mock_interview_*`, governance, circuit, ledger) | **515 tests: 495 passed, 0 failed, 20 skipped** (opt-in Postgres) — existing interview, voice, video, report and coding behaviour preserved for students who consent |
| Full backend suite (SQLite) | **1 181 tests: 1 134 passed, 0 failed, 0 errors, 47 skipped** (4 min 7 s). Skips: 40 opt-in Postgres RLS (34 existing + 6 new), 3 paid live Groq, 2 live storage, 1 live worker + Qdrant, 1 Redis + worker |
| Postgres, targeted (disposable PG 16, NOBYPASSRLS `app_user`, migrated to `c2e4a6b8d0f1`) | mock-interview `tests_pg_api` files **17 passed** (incl. new race/isolation test: 8 conflicting parallel decisions → exactly one row, every response agrees, other institute sees nothing); RLS **14 passed** (6 new for `mock_interview_consents` + 8 existing) |
| Frontend | unit **319/319**; `tsc` clean; ESLint **0 errors** (2 old warnings, `e2e/smoke.spec.ts`) |
| **Full `tests_pg_api`** | **NOT COMPLETED** — the background run was stopped by Claude Code because the machine was critically low on memory (it had reached ~26 % with no failure; this is not a result). Not restarted without owner approval |
| **Full RLS suite** | **NOT RUN** (same stop; it was queued after `tests_pg_api`) |
| **Migration up/down/up for `c2e4a6b8d0f1`** | **NOT RUN** (upgrade empty → head ran 2× via the setup script and succeeded; down/up not run) |
| **Playwright** (`e2e/mock-interview.spec.ts`, now with 3 consent tests + consent step in every flow, incl. video) | **NOT RUN** after the M5 change (spec updated, type-checked and linted only; earlier 6/6 ×2 results predate M5 and no longer apply) |

**M5 status: IMPLEMENTED, PARTIALLY VERIFIED — not marked resolved.** Remaining for resolution: full `tests_pg_api`,
full RLS suite, migration down/up/up, and the Playwright run (one full run per fresh seed; see `frontend/e2e/README.md`).

### 13.5 Owner decisions of 2026-12-02 (second round): JD-skills acknowledgement and quota on decline

**JD skills (`POST /mock-interview/company/jd-skills`).** Traced: the request names one source — pasted text, an open
drive (`drive_id`) or a published company profile (`profile_id`) of the student's own institute; the backend sends the
worker **only** `{"job_description": <text>}` (worker schema `JDSkillsRequest` has that one field); the student's verified
skills are matched on the backend and never sent; no résumé, profile, answers or identifiers are sent; nothing is
stored. Now: the request must carry `ai_notice_version = "jd-ai-notice-v1"` — the student's explicit, **per-request**
acknowledgement (no stored record, no consent subsystem). Missing → 409 "… Nothing was sent", stale → 409 "notice has
changed", both **before** any profile/drive lookup or AI call. The transport sends `/interview/jd/skills` only inside
`jd_ai_scope` (opened after the check): a session's consent proof never unlocks it, and the JD scope never unlocks a
session call. Frontend: next to "Map skills from the job description" a short notice (purpose; only the pasted or
profile JD text is sent; résumé and profile are not; provider Groq or Gemini; nothing stored) and an unticked checkbox;
the button is disabled until it is ticked.

**Daily interview quota.** Before: a rolling 24 h count of every **created** session, so a declined or cancelled
interview used quota. Now (`mock_interview_policy.student_sessions_last_day`, used by the built-in limit at create, the
institute's per-student limit, `/usage/me` and a new start-time check): interviews **started** in the last 24 h
(`started_at`) **plus the one pending (`setup`) reservation**. Declined, cancelled or failed/expired pre-start sessions
are no longer `setup` and have no `started_at`, so they release the reservation automatically and idempotently. The
start (`start_session`, coding `start`) re-checks the limit under the student's row lock (`enforce_start_quota`,
`SELECT … FOR UPDATE` on Postgres) after consent and before any AI call, excluding the session's own reservation.
Concurrency: creates and starts of one student are serialized by that row lock and the one-active-session rule.
Unchanged: the limit values (10 per day built-in; institute overrides only lower it), the one-active-session rule, and
the **institute monthly session cap**, which still counts created sessions (incl. declined ones) — a separate
institute budget not covered by the owner decision; flagged for the owner. Two existing tests encoded the old rule
(cancelled-before-start sessions consumed quota) and now start each interview before ending it.

### 13.6 Verification evidence for the second round (2026-12-02)

| Check | Result |
|---|---|
| New `tests/test_mock_interview_jd_ack_and_quota.py` (SQLite) | **9 passed**: JD missing / stale / malformed acknowledgement → nothing sent (incl. refusal before profile/drive lookup), acknowledged → only `{"job_description"}` sent, per-request, session consent not accepted, transport scope separation both ways, roles / other institute; quota: 12 declines in a row never block (reservation 1 → released 0, repeated decline idempotent), cancel twice, failed start, forced `failed` pre-start state all release, consent + start consumes once (repeated start counted once), limit reached → 429, start re-checks a lowered institute limit (429 before any AI call, session stays `setup`), per-student and per-institute isolation, another student cannot release my reservation (404) |
| Mutation checks (reverted byte-for-byte) | JD check removed → 3 of 9 fail; quota counting reverted to "every created session" → 2 of 9 fail |
| All affected SQLite suites (`test_mock_interview_*`, governance, circuit, ledger) | **545 tests: 519 passed, 0 failed, 26 skipped** (opt-in Postgres) |
| Frontend | `tsc` clean; ESLint on the changed files: no problems |
| New Postgres test `test_pg_mi_daily_quota_counts_starts_and_holds_under_parallel_requests` | written; **NOT RUN** (see below) |

**The four final checks (Task 4) were NOT RUN.** Memory guard (owner: ≥ 6 GB free before a heavy run): 5 034 MB free,
re-checked 4 974 MB free — below the guard both times (largest consumers: the browser and system processes, which are
not this session's to close; Docker idle ≈ 233 MB, containers stopped). Not run, no result: (1) migration
down/up/up for `c2e4a6b8d0f1`, (2) full `tests_pg_api`, (3) full Postgres RLS suite, (4) Playwright with the consent
and JD tests. The full backend SQLite suite has also not been re-run after this round (last full run: before it,
1 134 passed / 0 failed / 47 skipped). **M5 stays NOT RESOLVED** until these pass.

### 13.7 Final verification run (2026-12-02, verification only — no code changed; HEAD `826bbee`, clean tree)

Run strictly one at a time; free memory checked before each (owner guard: ≥ 6 GB). Disposable Postgres 16 container
(`127.0.0.1` only), recreated by `scripts/ci/pg_suite_setup.sh` (`PG_DISPOSABLE=yes`), runtime role NOBYPASSRLS `app_user`.

| # | Check | Free memory before | Exact command (secrets omitted) | Exit | Result |
|---|---|---|---|---|---|
| 1 | Migration down/up/up | 8 502 MB | setup script (empty → head: 70 upgrades, exit 0), then `alembic current`; `alembic downgrade -1`; `alembic upgrade head`; `alembic downgrade -1`; `alembic upgrade head` (as owner `postgres`) | 0 (every step) | **PASSED**: `c2e4a6b8d0f1` ↔ `b7d9f1a3c5e8` twice, ends at head; afterwards all 8 `mock_interview_*` tables incl. `mock_interview_consents`: ENABLE + FORCE RLS, `tenant_isolation` policy, `app_user` DML grants |
| 2 | Full `tests_pg_api` | 6 294 MB | fresh DB; `pytest tests_pg_api --confcutdir=tests_pg_api -p no:cacheprovider -q -rfEs --junitxml=…` with `RLS_TEST_DATABASE_URL` (app_user) + `EXPECT_SYSID` | 0 | **277 tests: 275 passed, 0 failed, 0 errors, 2 skipped** (23 min 25 s). Skips: 2 × `test_core_flows.py` queue path — `RQ_TEST_REDIS_URL not set` (no isolated Redis). Ran and passed incl. `test_pg_mi_consent_race_isolation_and_no_ai_without_it`, `test_pg_mi_daily_quota_counts_starts_and_holds_under_parallel_requests`, `test_pg_mi_parallel_finish_and_abandon_agree_on_one_end` |
| 3 | Full Postgres RLS suite | 6 334 MB | `pytest tests/*rls_postgres*.py -p no:cacheprovider -q -rfEs --junitxml=…` (7 files incl. `test_mock_interview_consent_rls_postgres.py`), same cluster, `RLS_TEST_DATABASE_URL` set | 0 | **40 passed, 0 failed, 0 skipped** (7 s) |
| 4 | Playwright `e2e/mock-interview.spec.ts` (incl. consent tests) | 6 319 MB before the build; **5 870 MB, re-checked 5 904 MB** with the stack up | prepared: `next build` (exit 0, `NEXT_PUBLIC_API_BASE_URL`, mock-interview + video build flags), fresh DB, stub worker, backend, `next start`, seed (A=1, B=2, C=3) | — | **NOT RUN** — free memory below the 6 GB guard once the stack was running (twice). The stack was stopped; nothing was started |
| 5 | Fresh full backend suite (SQLite) | 6 047 MB (after the stack was stopped) | `cd backend && .venv/Scripts/python -m pytest -p no:cacheprovider -q -rfEs --junitxml=…` | 0 | **1 190 tests: 1 143 passed, 0 failed, 0 errors, 47 skipped** (4 min 13 s). Skips: 40 opt-in Postgres RLS (run in #3: 40 passed), 3 paid live Groq (`CA08_LIVE_GROQ_TEST`), 2 live storage (`STORAGE_LIVE_TEST_*`), 1 live worker + Qdrant, 1 Redis + worker |

Totals are taken from the JUnit XML reports (pytest printed no summary line). No paid AI call was made; all flags remain
off in code; containers were stopped afterwards.

**M5 status: NOT RESOLVED — one check outstanding.** Checks 1, 2, 3 and 5 passed. Check 4 (Playwright, incl. the three
consent tests and the consent step in every flow) has never run after the M5 change; the last browser evidence (6/6 ×2,
§7) predates M5 and does not cover it.

### 13.8 Playwright (check 4) — completed 2026-12-02

Stack: disposable Postgres 16 (`app_user`), backend (development; `AI_MOCK_INTERVIEW_ENABLED=true`,
`AI_MOCK_INTERVIEW_TENANT_IDS=1`, video flags for institute 1 only — set in the shell for this throwaway stack, not in
code), stub worker `scripts/e2e/stub_interview_worker.py` (no LLM, nothing paid), `next start` of a build made with
`NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`, `NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED=true`,
`NEXT_PUBLIC_MOCK_INTERVIEW_VIDEO_ENABLED=true`; accounts from `backend/scripts/seed_ca08_e2e.py` (A=1, B=2, C=3).
Command: `cd frontend && E2E_VIDEO=1 API_URL=http://localhost:8000 FRONTEND_URL=http://localhost:3000 npx playwright test e2e/mock-interview.spec.ts`
(+ `E2E_*` accounts and password from the scratchpad, never printed).

| Run | Free memory with the stack up | Exit | Result |
|---|---|---|---|
| 1 (HEAD `af4e4e2`) | 5 700 MB — **below the 6 GB guard; run under a one-time owner override** (owner answer 2026-12-02) | 1 | **8 passed, 1 failed** (1.3 min). The decline test failed on `end_reason`: it read the session LIST, whose summary schema has never included `end_reason`. Not a product defect: the database showed the declined session `abandoned`, `end_reason = consent_declined`, consent `declined`, and the test's earlier steps (declined heading and explanation, **zero** stub calls) had passed; its later steps (direct start → 409, back to setup) did not run |
| — | — | — | Owner-approved one-line **test-spec** fix `a7dc759` (read `end_reason` from the session detail); no product code changed |
| 2 (HEAD `a7dc759`, fresh DB + fresh seed) | 6 353 MB (within the guard) | 0 | **9 passed, 0 failed, 0 skipped** (84 s): consent step shown unticked / blocking / listing what is sent; decline → explanation, `consent_declined`, direct start 409, **0 stub calls**; consent → start, AI called only afterwards; text interview → report → history; cancel before start; early end + late-abandon guard; provider outage + retry; isolation/roles; video with Chromium's fake camera (simulation, not a real device) |

Backend log of run 2: none of the answer texts present; 0 ERROR lines. Stack and container stopped afterwards.

**M5: RESOLVED** (2026-12-02). Evidence: SQLite consent + JD/quota tests with mutation checks (§13.4, §13.6); migration
down/up/up, full `tests_pg_api` 275/0/2, RLS 40/0/0, full backend 1 143/0/47 (§13.7; backend run at `826bbee`, the later
`a7dc759` changes only the browser spec); Playwright 9/9 (this section). Real-device voice/video is **not** claimed (M3).

### 13.9 Institute monthly quota correction (owner decision 2026-12-02, third round)

Owner decision: a declined interview must not consume the student daily quota (§13.5) **or the institute monthly quota**.

**Trace (before, at `102ce49`).** `mock_interview_policy.tenant_sessions_this_month` counted every session row **created**
in the calendar month (UTC), any status. It is enforced only when institute operations are on
(`AI_MOCK_INTERVIEW_OPS_ENABLED`, off) and the institute set `tenant_sessions_per_month`: at **create**
(`enforce_create`, after the student row lock, under the institute row lock `SELECT … FOR NO KEY UPDATE`) and in
`/usage/me` (`availability`, "institute_limit"). So the monthly usage was effectively incremented at session INSERT
and never released — declined, cancelled and failed sessions kept counting. The start did not check it. (Admin usage
reports show "sessions created" as a reporting metric, not a quota — unchanged.)

**Lifecycle now (`769614e`).** Usage is counted per session ROW, never by a separate counter:

| State | Student daily (rolling 24 h) | Institute monthly (calendar month, UTC) |
|---|---|---|
| Created, waiting (`setup`), with or without consent | 1 reservation (at most one: one active interview per student) | 1 reservation |
| Consent declined / cancelled / failed before start | released (row no longer `setup`, no `started_at`) | released |
| Started (`status → in_progress`, `started_at` set in one UPDATE) | consumed | consumed |
| Ended after starting (finished, abandoned, timed out) | stays consumed | stays consumed |

- **Create** refuses (429) when started + pending ≥ limit — student check under the student row lock, monthly check
  under the institute row lock (unchanged locks).
- **Start** (text/voice/video `start_session`, coding `start`), after consent and before any AI call:
  `enforce_start_quota` takes the same locks in the same order (student row, then institute row) and refuses (429)
  if the other sessions' usage already fills either limit (the session's own reservation is excluded). The reservation
  becomes consumption in the single UPDATE that sets `status` + `started_at`, so it is atomic, and a session row can
  only ever be counted once — duplicate starts cannot double-charge; repeated decline/cancel are no-ops.
- **Concurrency:** usage (started + pending) only grows at create, which is serialized per institute by the institute
  row lock and per student by the student row lock + one-active rule; a start never increases the total, and its
  re-check also runs under both locks (protects against a cap lowered meanwhile).
- **Expiry:** the existing lifecycle has **no automatic expiry of pre-start (`setup`) sessions**; a forgotten pending
  interview keeps its single reservation until the student cancels, declines or starts it (and blocks a second interview,
  as before). In-progress interviews that time out were started and stay consumed. Not changed (no new expiry added).
- Token budget (`tenant_tokens_per_month`) unchanged: a declined interview makes no AI call, so it uses no tokens.

**Evidence so far (2026-12-02).**

| Check | Result |
|---|---|
| New SQLite tests (`test_mock_interview_jd_ack_and_quota.py` §3: decline ×5 releases monthly + daily, idempotent; consent without start / cancel ×2 / failed start / failed pre-start state release; duplicate starts consume both exactly once; start re-checks a lowered monthly cap before any AI call; cross-institute isolation) | file **13 passed** (9 earlier + 4 new) |
| Mutation checks (reverted byte-for-byte) | monthly count reverted to "created" → 3 fail; start-time monthly check removed → 1 fails |
| Updated existing test | `test_institute_monthly_session_cap_counts_every_student` encoded the old rule (created-then-finished sessions used the cap); it now starts each interview |
| Affected SQLite suites (`test_mock_interview_*`, governance, circuit, ledger) | **549 tests: 523 passed, 0 failed, 26 skipped** (opt-in Postgres) |
| New Postgres concurrency test `test_pg_institute_monthly_cap_lifecycle_under_parallel_requests` (6 parallel creates at cap 3 → 3/3; 6 parallel duplicate declines → released; again 3/3; duplicate parallel starts → 3 started, 3 plan calls; then 3 parallel creates → all 429) | **written, NOT RUN** — free memory 3 371 MB, below the owner's 6 GB guard |
| Full `tests_pg_api`, fresh full backend suite | **NOT RUN** (same memory guard) |

No schema, migration or frontend change in this round, so the RLS suite, migration cycle and Playwright results of
§13.7–§13.8 are not affected.

### 13.10 M7 — pending interviews expire 30 minutes after creation (owner decision 2026-12-02)

**Lifecycle inspected (at `dd59681`).** Statuses `setup → in_progress → evaluating → completed`, plus `abandoned`, `failed`
(CHECK constraint). Quota usage is derived from session rows (no counters): started interviews + pending (`setup`)
reservations (§13.5, §13.9). Before M7 a `setup` session never expired. Existing time-based handling was lazy only:
`expire_if_overdue` closes overdue **in-progress** interviews on access (`get_owned_session`, `active_session`).
**Scheduling infrastructure:** `backend/worker.py` is an RQ worker whose built-in scheduler only serves retry backoff of
enqueued jobs; it needs Redis, which the free-tier pilot does not have (documented pilot limitation), and there is no
periodic/cron job mechanism. **Decision: no scheduler — logical expiry in the quota counts + physical expiry on access.**

**Policy implemented (`8a5b4a3`).**
- `expires_at = created_at + 30 min` (derived, UTC; `created_at` is stamped by the app server's UTC clock at create, and
  every comparison uses that clock: `mock_interview.utcnow`, `mock_interview_policy._utcnow`). Expired when
  `now >= expires_at`, whether consent is pending or was accepted, as long as the interview has not started.
  `GET /sessions/{id}/consent` returns `expires_at` while the session is pending.
- **Logical expiry (immediate):** both quota counts treat a `setup` row as a reservation only while
  `created_at > now − 30 min`, so daily and monthly reservations are released at `expires_at` without any write.
- **Physical expiry (lazy, on access):** `expire_if_pending_timed_out` runs first in `expire_if_overdue`, i.e. on every
  owned-session access (detail, consent read/decision, start, answer, finish/abandon, report, coding routes) and on the
  active-session lookup used by create and `/sessions/active`. One conditional UPDATE — `WHERE status = 'setup' AND
  updated_at = <as read>` → `status = abandoned`, `end_reason = pending_expired`, `completed_at = now`. "Marked expired"
  = this end reason (no new status value: the status CHECK constraint is unchanged, per the "do not change existing
  tables" rule; same pattern as `consent_declined` / `time_up`). Physical cleanup therefore happens on access; rows
  nobody touches stay `setup` but no longer count.
- Declined / cancelled / failed sessions are already terminal and are never rewritten (the UPDATE requires `setup`).
  Started sessions are exempt permanently (status is no longer `setup`); the separate in-progress time-out is unchanged.
- **Refusals:** start (text/voice/video and coding) and any consent decision on an expired session → **409** "This
  interview expired because it was not started within 30 minutes of being set up. It no longer counts toward your
  interview limits. Set up a new interview to continue." The student can create a new session at once (the expired one
  is no longer active). UI: the consent step shows that message with "Set up a new interview"; the finished view shows
  "Interview expired" instead of "Interview cancelled".
- **Concurrency:** a start that **claimed** the session (lease) before `expires_at` wins — expiry stands aside while the
  lease is active and the interview becomes active. If expiry commits first, it changes `updated_at`, so the start's
  compare-and-set (`_finalize` / coding `start` UPDATE) fails and the start is refused with the expiry message. Parallel
  expiries: only the first UPDATE matches; the rest change nothing (idempotent, no double release — there is nothing to
  release except the row state). Lock order unchanged (student row, then institute row, only in create/start).

**Evidence (2026-12-02).**

| Check | Command | Result |
|---|---|---|
| New `tests/test_mock_interview_pending_expiry.py` (pinned clock, no real waits) | `pytest -p no:cacheprovider -q tests/test_mock_interview_pending_expiry.py` | **9 passed** — covers the owner's 15 cases: valid at 29:59, expired at exactly 30:00 and after; consent-pending and consent-accepted sessions expire; daily + monthly released (logically before any access, and after physical expiry; cap of 1 free again); expired session refuses start and consent (409, no consent row, no AI call); started interview never expires; declined / cancelled reasons preserved; repeated and duplicate (stale-copy) expiry change the row once; start holding the lease before 30:00 wins against a concurrent expiry; expiry that commits first refuses a stale start; per-student and per-institute isolation |
| Mutation checks (reverted byte-for-byte) | — | physical expiry disabled → 6 fail; logical cutoff removed from both quota counts → 2 fail; expiry ignoring an in-flight start's lease → the start-wins test fails |
| Affected SQLite suites | `pytest -p no:cacheprovider -q tests/test_mock_interview_*.py tests/test_ai_governance.py tests/test_ai_circuit.py tests/test_ai_usage_ledger.py` | **558 tests: 532 passed, 0 failed, 26 skipped** (opt-in Postgres) — consent, daily and monthly quota, start/finish/abandon, AI invocation, reports, history, roles/isolation |
| Postgres targeted (disposable PG 16, fresh DB at head, `app_user`; free memory 5 521 MB) | `pytest tests_pg_api/test_mock_interview_pg.py tests_pg_api/test_mock_interview_ops_pg.py --confcutdir=tests_pg_api` | **17 passed, 0 failed, 0 skipped** (3 min 2 s), incl. `test_pg_mi_pending_expiry_under_parallel_reads_and_starts` (8 parallel starts/reads on a 31-min-old pending session: all starts 409, one expiry, no AI call; a 29-min-old one starts once and is never expired), `test_pg_institute_monthly_cap_lifecycle_under_parallel_requests` (§13.9), daily-quota and consent races |
| Frontend | `npx tsc --noEmit`; ESLint on changed files | clean; no problems |
| Full `tests_pg_api`, fresh full backend suite, Playwright | — | **NOT RUN** — free memory 5 521 MB and then 3 507 MB, below the owner's 6 GB guard |

### 13.11 Final regression round — M5 + monthly quota + M7 (2026-12-02, release candidate `7006e97`)

UI correction first (`7006e97`): the coding finished screen now says "Coding round expired" (with the 30-minute
explanation) only when `end_reason = pending_expired`, via a pure helper `codingEnd()` in `coding/codingFlow.ts`;
every other abandoned coding round still says "Coding round cancelled". New `frontend/tests/unit/codingExpiry.test.mjs`
(4 tests). Frontend unit **323/323**, `tsc` clean, ESLint clean on the changed files.

All three suites ran **on `7006e97` (the latest code)**, strictly one at a time; free memory checked before each
(owner guard ≥ 6 GB; when below, a watcher waited until ≥ 6 000 MB before starting — no override used this round).

| # | Suite | Free memory before | Exact command (secrets omitted) | Exit | Result |
|---|---|---|---|---|---|
| 1 | Full `tests_pg_api` | 7 645 MB | fresh DB via `scripts/ci/pg_suite_setup.sh`; `cd backend && .venv/Scripts/python -m pytest tests_pg_api --confcutdir=tests_pg_api -p no:cacheprovider -q -rfEs --junitxml=…` (`RLS_TEST_DATABASE_URL` = NOBYPASSRLS `app_user`, `EXPECT_SYSID`) | 0 | **279 tests: 277 passed, 0 failed, 0 errors, 2 skipped** (24 min 6 s). Skips: 2 × `test_core_flows.py` queue path — `RQ_TEST_REDIS_URL not set` (no isolated Redis) |
| 2 | Fresh full backend (SQLite) | 5 888 → container stopped → 5 945 → waited → **6 741 MB** | `cd backend && .venv/Scripts/python -m pytest -p no:cacheprovider -q -rfEs --junitxml=…` | 0 | **1 203 tests: 1 156 passed, 0 failed, 0 errors, 47 skipped** (4 min 4 s). Skips: 40 opt-in Postgres RLS (`RLS_TEST_DATABASE_URL` unset; last full RLS run 40/40, §13.7 — no schema change since), 3 paid live Groq, 2 live storage, 1 live worker + Qdrant, 1 Redis + worker |
| 3 | Playwright `e2e/mock-interview.spec.ts` (`E2E_VIDEO=1`) | 8 109 MB before the rebuild; with the stack up 5 621 → waited → **6 359 MB** | `next build` (exit 0) at `7006e97`; fresh DB + seed (A=1, B=2, C=3); stub worker, backend, `next start`; `cd frontend && E2E_VIDEO=1 API_URL=http://localhost:8000 FRONTEND_URL=http://localhost:3000 npx playwright test e2e/mock-interview.spec.ts` | 0 | **9 passed, 0 failed, 0 skipped** (84 s). Backend log: no answer text, 0 ERROR lines |

**Regression scope covered (Task 3):**

| Area | Covered by |
|---|---|
| Per-session consent | SQLite `test_mock_interview_consent.py` (15); PG `test_pg_mi_consent_race_isolation_and_no_ai_without_it`; Playwright consent-step / decline / consent tests |
| `/company/jd-skills` acknowledgement | SQLite `test_mock_interview_jd_ack_and_quota.py` §1 (5) + `test_mock_interview_company.py` |
| Daily quota release | `test_mock_interview_jd_ack_and_quota.py` §2/§3, `test_mock_interview_pending_expiry.py`; PG `test_pg_mi_daily_quota_counts_starts_and_holds_under_parallel_requests` |
| Institute monthly quota release | `test_mock_interview_jd_ack_and_quota.py` §3; PG `test_pg_institute_monthly_cap_lifecycle_under_parallel_requests` |
| Consent decline | SQLite consent tests; PG consent race; Playwright decline test (0 AI calls) |
| Start and duplicate start | SQLite quota/expiry tests (counted once); PG parallel starts in the daily, monthly and expiry tests |
| 30-minute pending expiry | `test_mock_interview_pending_expiry.py` (9, pinned clock) |
| Expiry versus start | same file (start-holding-lease wins; expiry-first refuses stale start); PG `test_pg_mi_pending_expiry_under_parallel_reads_and_starts` |
| Expired cannot start / started never expires | same SQLite file; same PG test |
| Coding and text flows | SQLite coding suites + consent coding tests; `codingExpiry.test.mjs`; Playwright text, video flows |
| Tenant and student isolation | SQLite consent / quota / expiry isolation tests; PG `tests_pg_api` (RLS app role); Playwright isolation test |

**M5: RESOLVED** (consent, JD acknowledgement, daily and monthly quota release — all evidence above and §13.4–§13.9).
**M7: RESOLVED** (implementation §13.10; targeted SQLite + PG tests; full `tests_pg_api`, full backend and Playwright on
`7006e97`). Not claimed: live AI (M2/R25), real devices (M3), coding security gates and problem review (M4).

## 14. Closure record — CLOSED, Owner Accepted with Documented Limitations (2026-12-02)

**Decision:** the owner approved closing CA-09 as **"Owner Accepted with Documented Limitations"** on **2026-12-02**.
Worktree `<worktrees-dir>\Campus_Ai-ca-09`, branch `feature/ca-09-ai-mock-interview-assessment` from CA-08 closure `420ac89`. Final
code commit `7006e97`; final pre-closure documentation commit `fc7a3c6`; this closure is a documentation-only local
commit. Not pushed, no PR, not merged, not deployed; all flags off; all institute allow-lists empty; no institute enabled.

### 14.1 Final verified evidence

| Check | Result | Where |
|---|---|---|
| PostgreSQL API (`tests_pg_api`, fresh disposable PG 16, NOBYPASSRLS `app_user`) on `7006e97` | **279 collected, 277 passed, 0 failed, 2 skipped** (Redis queue path, `RQ_TEST_REDIS_URL` unset) | §13.11 |
| Full backend (SQLite) on `7006e97` | **1 203 collected, 1 156 passed, 0 failed, 47 skipped** (40 opt-in Postgres RLS, 3 paid live Groq, 2 live storage, 1 live worker + Qdrant, 1 Redis + worker) | §13.11 |
| Playwright `e2e/mock-interview.spec.ts` on `7006e97` | **9 passed, 0 failed, 0 skipped** | §13.11 |
| Frontend unit | **323 passed** | §13.11 |
| TypeScript (`tsc --noEmit`) | **clean** | §13.11 |
| ESLint | **0 errors** (2 old warnings in `e2e/smoke.spec.ts`) | §13.11, §6 |
| PostgreSQL RLS suite | **40/40 passed in the previously recorded run (§13.7, at `826bbee`)** — **not** re-run on `7006e97`; no schema or migration change since | §13.7 |
| Migration `c2e4a6b8d0f1` (additive, RLS) | empty → head (70 upgrades) and down/up/down/up all exit 0; RLS + policy + grants intact on all 8 `mock_interview_*` tables | §13.7 |
| Quota lifecycle | institute monthly cap: §13.9 trace + SQLite tests + PG concurrency test (6 parallel creates at cap 3 → 3/3; parallel duplicate declines release; duplicate parallel starts → 3 started, 3 AI plan calls; full → all 429); daily quota §13.5; both re-verified in §13.11 | §13.5, §13.9, §13.11 |
| No paid provider call | none made during CA-09 | — |

### 14.2 Resolved

- **M1** — finish/abandon lost update (first terminal transition wins), `9495288`.
- **M5 — RESOLVED:** separate, explicit **per-session** mock-interview AI-processing consent (`mock_interview_consents`,
  immutable **auditable record**: student, institute, session, decision, notice version, time; no content); **JD skills
  action-level acknowledgement** (`ai_notice_version`, per request, 409 before any lookup or AI call); **declined consent
  blocks all AI processing** (enforced at every AI step and again at the worker transport); **daily and institute monthly
  quota** count only started interviews + pending reservations, so declines release both; **browser workflows verified**
  (Playwright consent step, decline with 0 AI calls, consent then start).
- **M7 — RESOLVED:** **30-minute pending-interview expiry** (`created_at + 30 min`, UTC); **daily and monthly reservations
  released** at expiry (logically at once, physically on access); **started interviews unaffected**; **expired sessions
  cannot be started** (or given consent) — 409 with a clear message; **concurrency and idempotency** evidence: pinned-clock
  SQLite tests (start-holding-lease wins, expiry-first refuses a stale start, duplicate/stale expiries change the row once)
  and the PG parallel test (8 parallel starts/reads on a timed-out session → all starts refused, one expiry, no AI call).

### 14.3 Accepted limitations — still open

- **M2 / R25:** the interview engine has **not** been validated against a live AI provider (only the deterministic stub /
  stubbed engine; no paid calls).
- **M3:** real-device voice and video testing remains outstanding; Chromium simulated-camera tests are **not** real-device
  proof (also screen readers, Hindi/Hinglish recognition).
- **M4:** coding-round security gates (Phase 8 G2–G5, human security acceptance) remain open; all **24 coding problems are
  unreviewed drafts** (production serves none); student code is never executed.
- **M6:** local test-setup notes only — informational.
- **M8:** expired pending interviews that nobody opens may remain `setup` in the database, but they **no longer count**
  against the daily or monthly quota.
- **CA-08 pilot gates remain outstanding** and were **not** resolved by CA-09: **R20, R24, R25, R1** and the **deployment and
  security acceptance checks**.

### 14.4 Roadmap position

CA-08: CLOSED. **CA-09: CLOSED — Owner Accepted with Documented Limitations.** **CA-10: PLANNED — NOT STARTED** (needs
separate owner approval; no CA-10 work started). CA-01 and CA-02: **DEFERRED**. CA-11: **FUTURE SCOPE**. The complete
CampusAI project is **not complete**.
