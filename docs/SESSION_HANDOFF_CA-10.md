# CA-10 — Analytics, Communication & Platform Optimization — Session Handoff

**Status:** **CLOSED — Owner Accepted with Documented Limitations** (2026-12-02; §12). Limitations A1–A10 remain open.
CA-01 / CA-02 DEFERRED; CA-11 FUTURE SCOPE; the CampusAI project as a whole is not complete. (§1–§2 record the preflight
and scope discovery as they were at the start of the phase.)

## 1. Preflight (2026-12-02)
- Owner approval to start CA-10: given in the kickoff message (2026-12-02).
- Baseline: CA-09 closure `045d1182e21102d40e37695606fa56b76abdc8d6` (verified present).
- Worktree `<worktrees-dir>\Campus_Ai-ca-10`, branch `feature/ca-10-analytics-communication-optimization`, created from that
  commit with `git worktree add -b`; neither existed before. Working tree clean at creation.
- Other worktrees untouched: `<repo-root>` (protected), `<worktrees-dir>\Campus_Ai-mock-interview` (CA-03, owner changes),
  `<worktrees-dir>\Campus_Ai-ca-04` … `-ca-09`, `<worktrees-dir>\Campus_Ai-tenant-hardening` (CA-01, deferred).
- Not opened / not touched: `.env` values, `docker-compose.override.yml`, `ai-worker/qdrant_data/`.

## 2. Official scope (source: `docs/ROADMAP.md` § CA-10)
The roadmap lists exactly ten items. Items routed to CA-10 by `docs/KNOWN_ISSUES.md` are attached to the closest
roadmap item. Old Mock Interview "Phase 10" (production readiness / AI governance) is **not** CA-10 scope.

| # | Roadmap item | Exists today (verified in code) | Missing | KNOWN_ISSUES routed here |
|---|---|---|---|---|
| 10.1 | Principal dashboard | Admin-only `GET /institute/dashboard` (people, structure, moat, academics, placement, engagement, risk); CA-04 `GET /institute-admin/reports/overview`; CA-07 principal **placement-only** read grant (`placement_principal_viewers`) | No principal concept outside placement; institute dashboard computes risk by looping every section (`_assess_section` per section — N+1, loads every attendance row) | — |
| 10.2 | HOD dashboard | CA-07 HOD **placement-only** grant (`placement_department_viewers`) | No department-scoped academic view at all | — |
| 10.3 | Department analytics | Section analytics `GET /analytics/section/{id}` (+ at-risk); CA-04 per-department counts | No per-department attendance / CGPA / submission / risk aggregation | — |
| 10.4 | Attendance / performance reports | Section analytics; CA-04 CSV/XLSX exports (people/structure, admin only); student self-export (CA-06) | No department/section attendance and performance report or export | — |
| 10.5 | Placement analytics | Placement Hub v2 analytics + CSV export (`/placement…/analytics/export`); CA-07 `GET /recruitment/reports/summary` with HOD scope | CA-07 reports have no CSV/XLSX export | **P3** export, **P14** report performance |
| 10.6 | Audit history | `GET /audit` (admin, filters action/target_type/since/until, paginated) + `/dashboard/audit` page | No actor / free-text filter, no export; CA-05 grade/result/attendance histories live in their own tables | — |
| 10.7 | Missing notifications | 23 in-app types; helpers `notify` / `notify_many` | Verified: **no notification** for skill / project-member / ECA / internship verification decisions, sign-up approval, leave/OD submitted (staff never told), leave cancelled | "leave, verification, new-assignment, offer and approval events notify no one" (new-assignment and offer done in CA-06/07) |
| 10.8 | Search and filtering | Search exists on CA-04 Users tab, CA-06 student lists, CA-07 companies/drives, CA-08 documents | Legacy Users/Departments pages stop at 50 rows; audit lacks search | **L3 / M4** 50-row pages, **S5** teacher-side doubt scoping |
| 10.9 | Legacy and duplicate workflow cleanup | — | Duplicates listed in KNOWN_ISSUES "Redundancies" (legacy placement pages vs Placement Hub v2, `/dashboard/face` demo, role-dependent `/dashboard/analytics`, leads/feedback endpoints without UI, pricing page) | Redundancies section |
| 10.10 | Regression testing | — | Full regression at phase end | — |

Platform optimization items routed to CA-10 by KNOWN_ISSUES (not separate roadmap lines; treated under 10.1–10.5):
**S6 / P7** — no per-user/per-institute limit on exports, PDFs and report endpoints (only per-IP limits on public
routes, `app/core/rate_limit.py`); **P14** report performance.

### Candidate areas in the kickoff that are NOT explicitly CA-10 roadmap items
| Candidate | Finding | Classification |
|---|---|---|
| Scheduled announcements / reminders, a scheduler (S1, P1, P12, R9) | Routed "CA-02 / CA-10"; no roadmap line; needs new background infrastructure | Not explicit → **owner decision** (§4 Q3); default: not built |
| E-mail / SMS / push | No provider exists | CA-02 / CA-03.8 — out of scope |
| Announcement department/section targeting | Section targeting exists (CA-05.13); department targeting does not | Not on the roadmap → general future improvement unless owner adds it |
| Global API rate limiting | Only routed items S6/P7 (expensive authenticated endpoints) | In scope only for those endpoints |
| Admissions, fees, hostel, transport, exams, library, parent portal | — | CA-11 future scope |
| AI governance, release engineering (old "Phase 10") | — | Not CA-10 |
| CA-01 section-isolation hardening, S8 | — | CA-01 deferred |
| OQ-1 inactive-institute login, CA-03.7/.9 | — | Owner decision / CA-03 deferred |

## 3. Owner decisions (2026-12-02, recorded from the session)
| # | Question | Decision |
|---|---|---|
| Q1 | HOD / principal access model | **New general read-only grants.** New RLS tables `oversight_department_grants` (HOD = teacher + one or more departments) and `oversight_principal_grants` (principal = teacher, institute-wide), granted and revoked by an administrator (audited). Administrators always see the whole institute. CA-07 placement HOD/principal grants are unchanged and still govern placement package reports |
| Q2 | Legacy / duplicate workflow cleanup | **Hide + document.** With CA-10 on, the sidebar hides a legacy page only when its replacement is confirmed available for that user; every page stays reachable by URL; nothing is deleted (deprecation list §6) |
| Q3 | Scheduler / scheduled announcements | **No — left to CA-02.** No scheduler, no scheduled announcements or reminders |
| Q4 | Missing notifications | **Verification decisions, Leave/OD submitted (+ student told when staff cancel), Sign-up approved.** "Doubt posted" not chosen |

## 4. Design (as built)
- Flags (all default OFF, allow-list empty, no institute enabled): backend `ANALYTICS_COMMUNICATION_ENABLED` +
  `ANALYTICS_COMMUNICATION_TENANT_IDS` (empty = no institute), `HEAVY_REQUEST_USER_LIMIT` (`20/minute`) /
  `HEAVY_REQUEST_TENANT_LIMIT` (`120/minute`); frontend build `NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED`. Registered
  (default off) in `deploy/compose.prod.yml`, `deploy/prod.env.example`, `deploy/check_compose_prod.py`.
- With the flag off: every `/oversight` route 404s, the quota dependency is a no-op, no notification is emitted, the
  decision routes use the old `db.get`, `/institute/dashboard` uses the legacy loop, the new recruitment export 404s,
  the frontend shows no nav item and the legacy Users/Departments pages send the old requests. Existing responses unchanged.
- **Scope** (`services/oversight.resolve_scope`): inactive → none; admin → institute; teacher + principal grant →
  principal; teacher + department grants (active departments of the same institute) → HOD; otherwise none (403).
  Every query filters `tenant_id` explicitly (SQLite has no RLS) and the HOD's department ids; a department/section
  outside the scope or institute is 404. Institute-wide views are 403 for an HOD; audit and grants are admin-only.
- **Analytics**: one bulk metrics function (`student_metrics`, 6 grouped SQL queries whatever the size, test-proven)
  feeding the existing explainable risk model (`analytics.assess_values`, same formula as `/analytics/*`, parity
  test). Attendance is condonation-aware (approved leave/OD excuses covered absences), CGPA counts published results
  only, submissions count only assignments of the student's section. Definitions are returned with every dashboard/report.
- **Reports and exports**: `GET /oversight/reports/{attendance|performance}` (group by student/section/department;
  department, section, date range, band, below-75 %, name/e-mail search; paginated with `X-Total-Count`) and
  `…/export?format=csv|xlsx` built by **the same function** (identical scope and rows), capped at 10 000 rows (422),
  formula-injection safe (`safe_cell`), `no-store`, audited (`oversight.export` with the scope role).
  CA-07 reports gain `GET /recruitment/reports/export` (P3) using CA-07's own `report_scope` (HOD/principal there
  never see packages), audited `recruitment.report_export`.
- **Audit history**: `GET /oversight/audit` (+ export) for administrators: action, action prefix, actor, target,
  free-text search, time range; new index `ix_audit_logs_tenant_created`.
- **Quotas** (S6, P7): `core/quota.heavy_request` — moving window per user AND per institute (Redis when
  `REDIS_URL` is set, otherwise in-process), 429 + `Retry-After`; applied to the CA-10 dashboards/reports/exports and to
  `/student/resume.pdf`, `/student/export`, `/placement/analytics/export`, `/institute-admin/exports/{kind}`,
  `/recruitment/reports/summary`. Active only with CA-10 on for the institute.
- **Notifications** (Q4, same transaction as the event, flag-gated): `verification_decision` (skills, projects, ECA,
  internships; only on an actual status change, row locked with `SELECT … FOR UPDATE` so parallel decisions notify
  once), `leave_submitted` (to the section's mapped teachers, else the institute's admins), `leave_cancelled` (to the
  student, only when staff cancel), `registration_approved`. CA-06 notification centre lists the new academic types.
- **Search / filtering** (L3, M4): oversight reports and audit are paginated + searchable; legacy Users page gets
  search + real paging (`X-Total-Count`) and Departments page asks for 200 rows — both only with the build flag on.
- **Optimisation**: `/institute/dashboard` uses the bulk metrics with CA-10 on (was one risk pass per section); the
  legacy loop is unchanged with the flag off.
- **UI**: `/dashboard/oversight` (tabs by server-reported access: Institute, Departments, Reports, Audit history,
  Access), nav item "Oversight & Reports", legacy nav cleanup.

## 5. Files
New: `backend/app/models/oversight.py`, `backend/app/schemas/oversight.py`, `backend/app/services/oversight.py`,
`backend/app/routers/oversight.py`, `backend/app/core/quota.py`,
`backend/alembic/versions/d4f6a8c0e2b3_ca10_oversight_grants.py`, `backend/tests/test_oversight_ca10.py`,
`backend/tests/test_oversight_rls_postgres.py`, `backend/tests_pg_api/test_oversight_pg.py`,
`frontend/src/components/oversight/*` (core, api, access hook, dashboard/reports/audit/access panels),
`frontend/src/app/dashboard/oversight/page.tsx`, `frontend/tests/unit/oversight.test.mjs`.
Changed: `backend/app/core/config.py`, `models/__init__.py`, `models/enums.py` (4 notification types),
`models/operations.py` (audit index), `routers/analytics.py` (extracted `assess_values`, same output), `routers/skills.py`,
`projects.py`, `eca.py`, `internship.py`, `admin.py`, `leaveod.py` (flag-gated notifications/locks), `institute.py`,
`institute_admin.py`, `placement_insights.py`, `placement_recruitment.py`, `student_experience.py` (router: quota;
service: categories), `backend/main.py`, `backend/tests/test_rls_postgres.py`, `deploy/*`, `frontend/src/components/AppShell.tsx`,
`frontend/src/app/dashboard/users/page.tsx`, `frontend/src/app/dashboard/departments/page.tsx`.
Migration `d4f6a8c0e2b3` (revises `c2e4a6b8d0f1`): 2 FORCE-RLS tables + 1 index; additive only.

## 6. Deprecation list (Q2: hidden from the sidebar with CA-10 on, never deleted)
| Legacy page | Replacement | Hidden only when |
|---|---|---|
| `/dashboard/placements` (student drive list) | `/dashboard/placement-hub` | Placement Hub v2 available to the user |
| `/dashboard/drives` (TPO/admin drives) | `/dashboard/placement-hub/drives` | same |
| `/dashboard/placement-analytics` | `/dashboard/placement-hub/analytics` | same |
Documented, not changed: `/dashboard/face` is reachable but not in any nav (existing); the legacy `/institute/dashboard`
per-section loop relies on Postgres RLS to stay inside the institute (on SQLite it also counted another institute's
section — finding F1, §9); the old Users page remains the only place for some legacy actions.

## 7. Commits (local only; not pushed, no PR, not merged, not deployed)
Branch `feature/ca-10-analytics-communication-optimization` from `045d118`:
`625d2d0` backend · `84376d1` tests · `8f215f4` deploy templates (default off) · `7efd0c9` scoped section list +
notification categories · `1474f5e` frontend · `4bc76cf` large-dataset tests · `f256ddb` Postgres API tests ·
`9038edf` Playwright spec · plus the docs commit for this handoff. No closure commit (owner acceptance pending).

## 8. Verification (2026-12-02, all sequential, never two suites at once)
Environment note: Windows Application Control on this host blocks psycopg's compiled module **and** the bundled
`libpq.dll`, so no Postgres driver can load on Windows. All Postgres work therefore ran in a disposable Linux container
(`python:3.13-slim`, worktree mounted read-only, `uv sync --frozen` from the committed lockfile — no upgrades) on a
private Docker network with a disposable `postgres:16` container (CI-pinned digest `sha256:63e83b5a…`, published on
`127.0.0.1` only, throwaway passwords never printed), prepared exactly as `scripts/ci/pg_suite_setup.sh` (fresh
`campus_rls_test`, `alembic upgrade head` as owner, NOBYPASSRLS `app_user` from `app_role.template.sql`, attribute
check, `EXPECT_SYSID`). SQLite suite and frontend ran on the host.

| # | Suite | Command | Exit | Result |
|---|---|---|---|---|
| 1 | CA-10 backend (SQLite) | `cd backend && .venv/Scripts/python -m pytest -p no:cacheprovider -q tests/test_oversight_ca10.py` | 0 | **33 passed**, 0 failed, 0 skipped |
| 2 | Targeted regression (18 related files) | same, `--junitxml` | 0 | **270 passed**, 0 failed, 0 skipped (before the last 3 CA-10 tests; superseded by #3) |
| 3 | **Full backend (SQLite)** | `cd backend && .venv/Scripts/python -m pytest -p no:cacheprovider -q -rfEs --junitxml=…` (free memory ≈ 2.7 GB, single process) | 0 | **1 241 collected: 1 189 passed, 0 failed, 0 errors, 52 skipped** (4 min 23 s). Skips: 45 Postgres-only RLS tests (run in #5: all passed), 3 live Groq (paid — deliberately not run), 2 live storage, 1 live worker, 1 live Redis worker (opt-in) |
| 4 | **Full `tests_pg_api`** | in the runner: `pytest tests_pg_api --confcutdir=tests_pg_api -p no:cacheprovider -o addopts="" -q -rfEs --junitxml=…` with `RLS_TEST_DATABASE_URL` (app_user) + `EXPECT_SYSID` | 0 | **283 collected: 281 passed, 0 failed, 0 errors, 2 skipped** (23 min 8 s). Skips: 2 × `test_core_flows.py` queue path (`RQ_TEST_REDIS_URL` unset) — then run in #4b |
| 4b | Queue path with Redis | disposable `redis:7.4.12-alpine3.22` (network-internal); `RQ_TEST_REDIS_URL=redis://redis:6379/0 pytest tests_pg_api/test_core_flows.py …` | 0 | **37 passed, 0 skipped** (the 2 skips of #4 pass) |
| 4c | CA-10 quotas on Redis storage | runner, `REDIS_URL=redis://redis:6379/1 pytest tests/test_oversight_ca10.py -k quota` | 0 | **5 passed**; quota keys present in Redis db 1 (Redis storage used, not the memory fallback) |
| 5 | **Postgres RLS suites** (8 files incl. new `test_oversight_rls_postgres.py`) | runner: `pytest $(ls tests/*rls_postgres.py) …` | 0 | **45 passed, 0 skipped, 0 failed** — run twice (before and after #6) |
| 6 | **Migration up/down/up** (`d4f6a8c0e2b3`) | runner, as owner: `alembic current`; `downgrade -1`; `upgrade head`; `downgrade -1`; `upgrade head` | 0 every step | **PASSED**: ↔ `c2e4a6b8d0f1` twice, ends at head; downgrade removes both tables + index; afterwards both tables ENABLE + FORCE RLS, `tenant_isolation` policy, `app_user` DML grant, index present |
| 7 | CA-10 Postgres API (new file) | runner: `pytest tests_pg_api/test_oversight_pg.py …` | 0 | **4 passed** (also inside #4): RLS on grants, composite FK, HOD scope, report = export, audited exports, flag off 404, 4 parallel verification decisions → exactly 1 notification |
| 8 | **Frontend unit** | `cd frontend && npm run test:unit` | 0 | **344 passed** (323 existing + 21 CA-10), 0 failed, 0 skipped |
| 9 | **TypeScript** | `cd frontend && npx tsc --noEmit` | 0 | clean (incl. `e2e/oversight.spec.ts`) |
| 10 | **ESLint** | `npx eslint` on all changed/new frontend files incl. the e2e spec | 0 | changed files: 0 errors, 0 warnings; full `npm run lint`: **0 errors, 2 warnings** (the 2 existing unused-`eslint-disable` warnings, not CA-10 files) |
| 11 | **Playwright** `e2e/oversight.spec.ts` | see §11 | 0 | **9 passed, 0 failed, 0 skipped — twice, each on a fresh database** (final verification, §11). First recorded as NOT RUN (free memory 2.7 GB) |
| 12 | Deploy policy + config hardening | `pytest tests/test_deploy_policy.py tests/test_config_hardening.py` | 0 | **31 passed** |

Not claimed: load/timing on a real-size institute (A7); staging; any live AI (none is used by CA-10).
Note: #3/#4 ran at `f256ddb`; later commits are the e2e spec (`9038edf`, frontend test file only) and docs.

## 9. Security evidence and findings
- Institute isolation: every CA-10 query filters `tenant_id` explicitly (SQLite and Postgres) and new tables have
  FORCE RLS + composite user FKs (tested on real Postgres as NOBYPASSRLS `app_user`, #5/#7); cross-institute
  department/section/user ids → 404 (SQLite + Postgres tests).
- Department isolation: HOD scope applied on dashboards, reports, exports, section list; institute views 403; audit
  and grants admin-only; revoked grant / deactivated teacher → access removed (tests).
- Exports: built by the same function as the report (row-for-row equality tested), capped at 10 000 rows (report and
  audit), `safe_cell` formula-injection guard (tested), `Cache-Control: no-store`, `nosniff`, audited with scope role.
- Quotas: per user and per institute, 429 + `Retry-After`, recovery and concurrency tested, Redis storage verified (#4c).
- Notifications: same transaction as the event, only on a status change, row lock → no duplicates under 4 parallel
  requests on Postgres (#7); recipients limited to the event's institute (tested).
- Frontend: tabs follow server-reported access, forged `?tab=` falls back; no browser storage, no raw HTML, only
  `/oversight` and existing `/admin` endpoints (static guards).
- Self-review of the final diff (read-only, no subagent): no defect found. **F1** (pre-existing, documented, not
  changed): legacy `/institute/dashboard` loop relies on RLS (KNOWN_ISSUES A5).

## 10. Status, pilot readiness and recommendation
**CA-10 was OPEN — awaiting owner acceptance at the time of this section (closed afterwards, §12).** All ten roadmap items are implemented behind flags
that default OFF (allow-list empty, no institute enabled); with the flag off existing responses are unchanged
(full backend suite green). Pilot readiness for CA-10 features: ready to enable for one institute on staging after
(1) a staging check with `REDIS_URL` set (global quotas)
and realistic data volume (A6, A7), (2) the administrator granting HOD/principal access. The project's earlier pilot
gates (CA-01, CA-02 deferred; CA-08/CA-09 open limitations) are unaffected and still outstanding — the CampusAI
project as a whole is **not complete**.

**Recommendation: A — Ready for Owner Acceptance with Documented Limitations** (A1–A10; Playwright now run, §11).

## 11. Final verification — Playwright (2026-12-02, owner-requested; verification only, no new features)
**Memory:** 8 124 MB free at start; 5 096 MB before `next build` (Docker cache) → Docker page cache dropped →
6 152 MB; **6 004 MB with the whole stack up** before run 1; 6 271 MB before run 2, 6 453 MB before run 3, 6 382 MB before run 4.
Every run started at ≥ 6 GB free. Suites ran one at a time.

**Stack (throwaway, removed afterwards):** disposable `postgres:16` (CI digest) on a private Docker network, fresh
database `campus_e2e` migrated to head (`d4f6a8c0e2b3`) as owner, backend running as NOBYPASSRLS `app_user` in a Linux
container (`uv sync --frozen`; psycopg cannot load on this Windows host, §8) published on `127.0.0.1:8000` only;
`next build` + `next start` on the host. Flags were set **only in the throwaway processes' environment** — backend
`ANALYTICS_COMMUNICATION_ENABLED=true`, `ANALYTICS_COMMUNICATION_TENANT_IDS=1`, `PLACEMENT_MANAGEMENT_*` and
`PLACEMENT_RECRUITMENT_*` for institute 1; build `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`,
`NEXT_PUBLIC_ANALYTICS_COMMUNICATION_ENABLED=true`, `NEXT_PUBLIC_PLACEMENT_MANAGEMENT_ENABLED=true`,
`NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED=true`. No code, config, deploy file or allow-list was changed; defaults
remain OFF. Accounts: `backend/scripts/seed_ca08_e2e.py` (synthetic; A=1 listed, B=2 and C=3 not listed); throwaway
password never printed, deleted afterwards. No AI provider, nothing paid.

**Command:** `cd frontend && API_URL=http://localhost:8000 FRONTEND_URL=http://localhost:3000 npx playwright test e2e/oversight.spec.ts`
(+ `E2E_*` from the seed; 1 worker, 0 retries).

| Run | DB | Exit | Result |
|---|---|---|---|
| 1 | fresh | 1 | 0 passed, **1 failed**, 8 did not run — test-selector defect: `getByLabel("Department")` also matched the "Group by" select (its option "Department"); fixed in the spec (selects matched by role + name prefix). Not a product defect |
| 2 | fresh | 1 | **8 passed, 1 failed** — rate-limit UI step: the API returned 429 (`Retry-After`, message correct) but by the time the page loaded, hits from ~60 s earlier had left the 60-second moving window, so the UI export legitimately succeeded. Test timing assumption, not a product defect; the spec now fills the window from the open page and clicks at once (≤ 3 tries) |
| **3** | fresh | **0** | **9 passed, 0 failed, 0 skipped** (1.6 min). Backend log: 349 lines, 0 ERROR, 0 5xx, 0 tracebacks; 4xx only the asserted denials (403/404 scope, 3 × 429 quota) |
| **4** (repeat) | fresh | **0** | **9 passed, 0 failed, 0 skipped** (1.6 min). Backend log: 0 ERROR, 0 5xx, 0 tracebacks, 2 × 429 (asserted) |

**What the 9 tests verify (all passed in runs 3 and 4):**
| Requirement | Test | Checks |
|---|---|---|
| Principal dashboard, read-only | 2 | principal label, Institute tab, departments; no Audit/Access tabs; server 403 on grant + audit; revoke → institute view 403 |
| HOD scoping, cross-department denial | 1, 3 | admin grants HOD in the UI; HOD sees Departments + Reports only; other department of the same institute → 404 (dashboard **and** export); department list = own only; forged `?tab=audit` falls back; institute view 403 |
| Department analytics | 3 | department dashboard, sections, "Students most at risk" |
| Attendance/performance CSV + XLSX | 1 | attendance CSV = header + 2 student rows; performance XLSX is a real zip (`PK`); department grouping = 1 row; filenames; success notice |
| Placement analytics + exports | 8 | Placement Hub summary export 200; CA-07 report export CSV and XLSX 200, attachment, `no-store`; audited (`recruitment.report_export` ≥ 2); institute B (not listed) → 404 |
| Admin audit history search/export | 1 | prefix filter, free-text search narrows results, CSV export + notice |
| Notification workflows | 5 | leave submitted → admins; staff cancellation → student; verification decision → student exactly once (repeat decision: no 2nd notice); shown in the bell UI; self-registered student approved → `registration_approved` |
| Reports, audit and Users pagination/search | 1, 6 | report "row(s)" + pager; audit filters; old Users page requests `limit=50&offset=0`, "1–50 of N", Next → `offset=50`, search narrows to one user (52 synthetic users created) |
| Legacy placement sidebar | 7 | institute A student: Placement Hub shown, legacy `/dashboard/placements` hidden but reachable by URL; institute C student and institute B TPO (CA-10 off): legacy entries unchanged |
| Rate limit UI/API | 9 | HOD export → 429 with `Retry-After` > 0 and message; UI shows the message; another user of the same institute still gets 200 |
| Off for others | 4 | student: no nav item, "No oversight access", API 403; institute B: no nav item, `/oversight/access` 404, "switched off" page |

**Changes in this verification:** only `frontend/e2e/oversight.spec.ts` (6 tests added, 2 selector/timing fixes). No
product code changed, so no other suite needed re-running; the spec passed `tsc --noEmit` and ESLint.
**CA-10 regressions found: none.**

**Status at the end of §11:** CA-10 was still open, awaiting owner acceptance (closed afterwards, §12); nothing
pushed, merged or deployed; flags default OFF; no institute on any allow-list.

## 12. Closure — CLOSED, Owner Accepted with Documented Limitations (2026-12-02)
The project owner explicitly approved closing CA-10 as **CLOSED — Owner Accepted with Documented Limitations**.

**Accepted evidence** (§8, §11): full backend 1 241 collected / 1 189 passed / 0 failed / 0 errors / 52 skipped (45
Postgres-only, all passed separately; 7 opt-in live, 3 of them paid Groq, deliberately not run); `tests_pg_api` 283
collected / 281 passed / 0 failed / 2 skipped (the 2 Redis queue tests then passed with a disposable Redis, 37/37);
Postgres RLS 45 passed / 0 skipped (before and after the migration cycle); migration `d4f6a8c0e2b3` up/down/up passed;
CA-10 quotas on Redis 5 passed; frontend unit 344 passed; `tsc --noEmit` clean; ESLint 0 errors (2 existing warnings);
**Playwright `e2e/oversight.spec.ts` 9 passed / 0 failed / 0 skipped, twice, each on a fresh database** (runs 3 and 4;
runs 1–2 failed on two test defects, fixed in the spec, §11). **No product code changed during final verification**:
`cc463fa` changed only `frontend/e2e/oversight.spec.ts`; `55801e3` changed only documentation.

**Accepted limitations (still open, not fixed):** A1 no scheduler (CA-02); A2 in-app notifications only, no
e-mail/SMS/push; A3 teacher-side doubt scoping (S5) and doubt notifications not done; A4 legacy pages hidden from the
sidebar only, still reachable by URL; A5 legacy `/institute/dashboard` loop relies on Postgres RLS (finding F1); A6
in-process quota window without `REDIS_URL`, limits untuned; A7 analytics not load-tested on a real-size institute;
A8 Departments page asks for 200 rows without a pager; A9 no announcement department targeting; A10 browser
verification on a local throwaway stack, not staging. Details: `docs/KNOWN_ISSUES.md` (CA-10 section).

**Final Git state:** worktree `<worktrees-dir>\Campus_Ai-ca-10`, branch `feature/ca-10-analytics-communication-optimization` from
`045d118`; commits `625d2d0`, `84376d1`, `8f215f4`, `7efd0c9`, `1474f5e`, `4bc76cf`, `f256ddb`, `9038edf`, `c8e5515`,
`c1c5b43`, `cc463fa`, `55801e3`, plus this documentation-only closure commit
(`docs(ca-10): close phase with documented limitations`; its hash is reported in the closure message, since a commit
cannot contain its own hash). Not pushed, no PR, not merged, not deployed. Flags default OFF, allow-lists empty, no
institute enabled.

**Programme status:** CA-01 and CA-02 remain **DEFERRED**; CA-11 remains **FUTURE SCOPE**; the CampusAI project as a
whole is **INCOMPLETE**. No next phase is authorized by this closure.
