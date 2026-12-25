# CA-01 — Multi-Tenant Security & Isolation — Session Handoff

**Status: CA-01 CLOSED — Owner Accepted with Documented Limitations (2026-12-02)** (§10). Local closure only: not
production-ready, no pilot acceptance; the limitations and pilot gates in §7 remain open.
Nothing pushed, merged or deployed. Flags off by default; tenant allow-lists empty; no institute enabled.

## 1. Preflight (2026-12-02)
- Kickoff authorized by the owner ("CA-01 Phase Kickoff"): branch `feature/ca-01-multi-tenant-security-isolation`,
  worktree `<worktrees-dir>\Campus_Ai-ca-01`. Neither existed before this session.
- **Base established from Git history (owner-confirmed):** the closed phases form one linear local chain
  `origin/main 9a11af7` → CA-03 `2c6b93c` → CA-04 `220f987` → … → CA-10 `acec1a7` (91 commits ahead of `origin/main`,
  0 behind; every phase CA-04…CA-10 started from the previous closure commit). `origin/main` is the only pushed
  baseline but contains none of CA-03…CA-10. The owner chose **CA-10 tip `acec1a7`** so CA-01 hardens the code that
  will ship. CA-01 is therefore stacked on 91 unpushed commits.
- **Deferred CA-01 work** (uncommitted in `<worktrees-dir>\Campus_Ai-tenant-hardening`, branch `fix/tenant-section-hardening`
  @ `9a11af7`): copied read-only and **ported by hand** (owner choice). The tenant-hardening worktree was not
  modified. Against `acec1a7` its `security.py`, `doubts.py`, `face.py` and test hunks applied; `admin.py`,
  `assignments.py`, `attendance.py`, `materials.py`, `people.py` conflicted (CA-03…CA-10 changes) and were re-applied
  manually. `people.py` needed no change: CA-05 had already added the tenant check there.
- Original checkout and other phase worktrees untouched.

## 2. Official scope (source: `docs/ROADMAP.md` § CA-01)
Section-level tenant isolation · scoped section access · cross-tenant API tests · PostgreSQL catalog-wide RLS
verification · SQLite/PostgreSQL test evidence · review, approval, merge and handoff (merge **not** done: needs owner
approval). The kickoff's wider checklist (jobs, files, caches, vectors, notifications, exports, privileged paths) was
audited against the real architecture (§3).

## 3. Requirements → code → test matrix
Legend: **V** = existing protection verified by tests · **E** = existing protection, evidence thin (added here) ·
**G** = gap fixed in CA-01 · **L** = limitation left open.

| # | Requirement | Code (enforcement point) | Evidence | Class |
|---|---|---|---|---|
| R1 | Tenant identity is server-side, never client-supplied | `get_authenticated_user` takes the tenant from the user row and stamps the RLS GUC (`set_current_tenant`); no request schema accepts `tenant_id` (only `*Out` schemas carry it); jobs take the tenant from the server-written row | route audit (§6.2): 490 feature routes, no `tenant_id` input; `tests_pg_api/test_tenant_context.py` | V |
| R2 | Unauthenticated surface is minimal | 10 public feature routes: register, login, refresh, logout, tenant/recruiter accept-invite, tenant signup, leads, feedback, client-errors; platform routes `GET/POST /tenants` fail closed (`platform_operator_only` = 403 for everyone) | route audit §6.2; existing auth tests | V |
| R3 | Fail closed without a tenant | `app.current_tenant_id()` maps unset/empty to NULL → `tenant_id = NULL` matches nothing | `test_rls_catalog_ca01::test_tenant_function_cannot_be_hijacked`, `::test_every_standard_table_is_default_deny`; `test_rls_postgres::test_default_deny_with_no_tenant_set` | V |
| R4 | **Every** tenant table under FORCE RLS + standard policy (catalog-wide) | migrations | **new** `tests/test_rls_catalog_ca01.py` (82 tables, structural check incl. FOR ALL / PERMISSIVE / PUBLIC / USING / WITH CHECK) | E → V |
| R5 | No tenant data in tables without tenant_id + RLS; no widening extra policies | reviewed exemptions: `alembic_version`, `tenants`, `face_enrollments`; extra policies `recruiter_invites.invite_token_lookup` (SELECT-only, pending + digest), `refresh_tokens_open`, `ai_platform_counter` | **new** `::test_tables_without_tenant_id_are_reviewed`, `::test_no_unreviewed_extra_policies`, `::test_exemptions_are_current`, `::test_recruiter_invite_lookup_policy_is_read_only_and_narrow` | E → V |
| R6 | Runtime role cannot bypass RLS | NOBYPASSRLS `app_user` (`scripts/app_role.template.sql`); production startup refuses superuser/BYPASSRLS (`runtime_role_issues`) | `tests_pg_api/test_runtime_role.py`; **new** `::test_runtime_role_cannot_bypass_rls` (no superuser/BYPASSRLS/CREATEROLE/CREATEDB, owns nothing, no CREATE on `public`/`app`) | V |
| R7 | Cross-tenant section ids cannot be used (read or write) | **new** `get_scoped_section` on `admin` section assign, `assignments` create, `attendance` mark / photo / section view, `doubts` create, `face` roster, `materials` create (defence in depth behind RLS on `sections`) | **new** `tests/test_section_tenant_scope.py` (SQLite, no RLS), **ported** `tests_pg_api/test_cross_tenant_sections.py` (Postgres); `tests_pg_api/test_cross_tenant_parent_ids.py` | **G** (KNOWN_ISSUES S8) |
| R8 | Object ids of other tables cannot bypass isolation | Postgres: RLS on every tenant table; app layer: tenant comparison after by-id lookups (audit §6.3 — every remaining `db.get` either compares `tenant_id` or follows an id from an already-scoped row) | `tests_pg_api/test_cross_tenant_parent_ids.py`, per-phase RLS and PG API suites | V |
| R9 | `users` (no RLS) never read across tenants | `get_scoped_user` and explicit `tenant_id` comparisons (all 17 `db.get(User…)` sites reviewed) | `tests/test_users_tenant_isolation.py`, PG suites | V |
| R10 | Revoked / inactive institute denied | **new** `tenant_access_denied` in login, `get_authenticated_user` (every request), `rotate_refresh_session`, tenant + recruiter accept-invite, behind **`TENANT_ACTIVE_ENFORCEMENT_ENABLED` (default off)** | **new** `tests/test_tenant_active_ca01.py` (SQLite), `tests_pg_api/test_ca01_tenant_security_pg.py` (Postgres, app_user) | **G** (flag off; KNOWN_ISSUES L2/OQ-1) |
| R11 | Privileged roles constrained to their institute | `require_roles` + tenant filters; admin section assignment now tenant-scoped (R7); platform administration unavailable to institute accounts | `tests_pg_api/test_policies_5r.py`, `test_policies_5s.py`, CA-04/CA-10 oversight suites | V |
| R12 | Background jobs carry and enforce tenant | `ai_client._tenant_job_session` (score_skill/project), `career_rag.index_document_job`, `mentor._persist_assistant`, `ai_usage.record_event` set the GUC from a server-supplied tenant and re-check row ownership | `tests/test_career_intelligence.py`, `tests_pg_api/test_core_flows.py` (Redis queue path), `test_career_redis_live.py` (wrong-tenant replays are no-ops) | V |
| R13 | Files / object storage | paths `{tenant}/{kind}/{user}/…`; `/files/sign-download` requires well-formed path, own tenant prefix, no `..`, and a record the caller may read | `tests/test_files.py`, `tests_pg_api/test_policies_5r.py` | V |
| R14 | Caches | no live tenant cache: `app/core/cache.py` `cached_json` is used only in its docstring | code audit | V (n/a) |
| R15 | Vector stores | face (`ai-worker/face.py`) and career KB (`career_kb.py`) filter every upsert/search/delete on a mandatory positive `tenant_id`; legacy `rag.py` collection holds shared static content only | `ai-worker/tests/test_face_tenant_filter.py`, `test_career_kb*.py` (**not re-run in CA-01**, worker unchanged) | V (prior evidence) |
| R16 | Biometric records (`face_enrollments`, no tenant_id/RLS) | every access scoped via the student (`get_scoped_user`, tenant-filtered rosters); worker call made only after the tenant check | `tests_pg_api/test_recruiter_face_authz.py`, R7 tests, **new** catalog exemption review | V |
| R17 | Notifications, audit logs, analytics, exports | RLS tables with explicit tenant filters on the CA-07/CA-10 paths | CA-07/CA-10 PG API + RLS suites; **new** legacy dashboard isolation test | V |
| R18 | Legacy `/institute/dashboard` (CA-10 off) | counts rely on RLS (no explicit filter) | **new** `test_legacy_institute_dashboard_never_mixes_institutes` (Postgres, app_user): A's dashboard identical before/after B's activity, B's changes (control) | E → V; **L** (A5 stays open: no app-layer filter) |
| R19 | WebSocket / real-time | none exist (streaming mentor uses HTTP + a fresh tenant-stamped session) | code audit | n/a |
| R20 | Same-tenant workflows keep working | unchanged behaviour on Postgres; SQLite cross-tenant 200 [] → 404 only | own-tenant controls in every new test; full regression (§6) | V |

## 4. Owner decisions (2026-12-02, this session)
1. Base = CA-10 tip `acec1a7` (not `origin/main`).
2. Deferred tenant-hardening work = port it as input; leave the original worktree untouched.
3. Inactive-institute enforcement = implement behind a new backend flag, **default OFF**.
4. Legacy dashboard (A5) = prove isolation with a Postgres test; no code change; A5 stays open.

## 5. Changes
**Code (commit `c23366e`):** `backend/app/core/security.py` (`get_scoped_section`, `tenant_access_denied`, checks in
`get_authenticated_user` and `rotate_refresh_session`), `backend/app/core/config.py` (`TENANT_ACTIVE_ENFORCEMENT_ENABLED
= False`), routers `admin.py`, `assignments.py`, `attendance.py`, `doubts.py`, `face.py`, `materials.py` (scoped
section lookups), `auth.py` (login), `tenants.py` + `recruiters.py` (accept-invite), `deploy/compose.prod.yml`,
`deploy/prod.env.example` (flag listed as `false`).
**Tests (commit `ebc0842`):** new `backend/tests/test_section_tenant_scope.py`, `test_tenant_active_ca01.py`,
`test_rls_catalog_ca01.py`, `backend/tests_pg_api/test_cross_tenant_sections.py` (ported),
`test_ca01_tenant_security_pg.py`; modified `backend/tests/test_tenant_isolation.py` (cross-tenant section attendance
is now 404 on SQLite as on Postgres — stricter, not weakened).
**CI (commit `fa707d4`):** `.github/workflows/ci.yml` only — the backend-postgres "RLS suites" step now also runs
`test_mock_interview_consent_rls_postgres.py` (CA-09), `test_oversight_rls_postgres.py` (CA-10) and
`test_rls_catalog_ca01.py` (CA-01 catalog-wide RLS guard) as the NOBYPASSRLS `app_user`; pushes to
`feature/ca-01-multi-tenant-security-isolation` now trigger CI. `main`, `feature/ai-mock-interview` and
`pull_request` triggers unchanged.
**No migration, no schema change, no frontend change, no API response change for legitimate callers.** Behaviour
changes: SQLite only (cross-tenant section id 404 instead of 200/201); with the new flag on (off by default) inactive
institutes get 401/400.

## 6. Verification
### 6.1 Environment
Windows Application Control blocks the host venv interpreters and psycopg/libpq, so all backend runs used a
disposable Linux container (`python:3.13-slim`, worktree mounted **read-only**, `uv sync --frozen` from the committed
lockfile) on a private Docker network with a disposable `postgres:16` (CI-pinned digest `sha256:63e83b5a…`), prepared
exactly as `scripts/ci/pg_suite_setup.sh` (fresh `campus_rls_test`, `alembic upgrade head` as owner → `d4f6a8c0e2b3`,
NOBYPASSRLS `app_user` from `app_role.template.sql`, attribute check, `EXPECT_SYSID`). Throwaway passwords never
printed. Frontend ran on the host. Suites ran sequentially.

### 6.2 Audits (read-only)
- Route audit: 490 feature routes; 10 without authentication (listed in R2).
- Catalog dump (as postgres): 92 tables; 82 standard; exceptions listed in R4/R5.
- `db.get` sweep: every by-id lookup without a nearby tenant check reviewed; only the 9 section lookups (R7) lacked
  an app-layer check.

### 6.3 Results
| # | Suite | Where | Result |
|---|---|---|---|
| 1 | CA-01 SQLite targeted (`test_section_tenant_scope`, `test_tenant_active_ca01`, `test_tenant_isolation`) | runner | **29 passed**, 0 failed |
| 2 | Full backend (SQLite), run 1 | runner | 1 264 collected: 1 203 passed, **1 failed**, 60 skipped — `test_deploy_policy`: new flag not registered in `deploy/check_compose_prod.py` → fixed in `9905f92` (registered as a product flag that must be `false` unless approved) |
| 3 | **Full backend (SQLite), run 2 on `9905f92`** | runner | **1 264 collected: 1 204 passed, 0 failed, 0 errors, 60 skipped** (286 s). Skips: 53 Postgres-only (run in #4), 3 live paid Groq (deliberately not run), 2 live storage, 1 live worker, 1 live Redis worker (opt-in) |
| 4 | **All Postgres RLS suites** (`tests/*rls_postgres*.py` + `test_rls_catalog_ca01.py`) as `app_user` | runner + disposable PG | **53 passed**, 0 failed, 0 skipped (incl. 8 new catalog tests) |
| 5 | **Full `tests_pg_api`** as `app_user` | runner + disposable PG | **293 collected: 291 passed, 0 failed, 0 errors, 2 skipped** (23 min 32 s). Skips: 2 × `test_core_flows.py` queue path (`RQ_TEST_REDIS_URL` unset) → #6 |
| 6 | Queue path with Redis (`test_core_flows.py`) | disposable `redis:7.4.12-alpine3.22`, network-internal | **37 passed**, 0 skipped (both background-job tenant tests pass) |
| 7 | CA-01 Postgres API targeted (`test_ca01_tenant_security_pg`, `test_cross_tenant_sections`, `test_cross_tenant_parent_ids`) | runner + PG | **23 passed** (also inside #5) |
| 8 | Migration | fresh `campus_rls_test` | `alembic upgrade head` → `d4f6a8c0e2b3` passed; **CA-01 adds no migration** (no up/down needed) |
| 9 | Frontend `npx tsc --noEmit` | host | exit 0, clean |
| 10 | Frontend `npm run lint` | host | **0 errors**, 2 warnings (pre-existing unused `eslint-disable` in `e2e/smoke.spec.ts`) |
| 11 | Frontend unit (`npm run test:unit`) | host | **344 passed**, 0 failed, 0 skipped |
| 12 | `ruff check` | runner | changed/new files clean; 5 pre-existing findings in untouched files (`career_intelligence.py`, `career_resume.py`, `services/institute_admin.py`, `services/mock_interview.py`) |
| 13 | **CI RLS step coverage (`fa707d4`)** — the exact file list of the updated `ci.yml` RLS step, run locally as `app_user` | runner + disposable PG | **53 collected, 53 passed, 0 failed, 0 skipped**. Local run only; GitHub Actions has not run (§9) |
| — | Playwright, AI-worker tests | — | **not run** (no frontend/worker change; see §7 C5, C7) |

### 6.4 Mutation checks (tests proven to detect the defect)
- SQLite, throwaway copy: removing the tenant comparison from `get_scoped_section` → section tests fail; making
  `tenant_access_denied` always allow → inactive-institute tests fail; removing the per-request check → token test fails.
- Postgres, disposable DB: `ALTER TABLE departments NO FORCE ROW LEVEL SECURITY`, a new table without tenant_id/RLS,
  a new table with tenant_id but no RLS, and an extra `FOR SELECT USING (true)` policy on `skills` → 3 catalog tests
  failed; after reverting, 8/8 passed and the catalog state was confirmed restored.

## 7. Remaining limitations (open)
| # | Limitation | Why open / next |
|---|---|---|
| C1 | Inactive-institute enforcement is **off by default**; nothing deactivates an institute (no API, no platform-operator role — OQ-1) | owner decision to enable; operator procedure needed |
| C2 | Legacy `/institute/dashboard` (A5) still relies on RLS alone (no app-layer filter). Proven isolated on Postgres as `app_user` | fix when the legacy path is retired |
| C3 | Many other by-id lookups (non-section tables) rely on Postgres RLS alone; the app layer compares tenants where the audit found user-supplied ids, but the SQLite suite cannot prove RLS-only paths | production must run as NOBYPASSRLS `app_user` (startup enforces it) |
| C4 | Exempt tables (`users`, `tenant_invites`, `leads`, `feedback`, `refresh_tokens`, `face_enrollments`, `tenants`) are protected in the application layer only; the catalog guard pins the list so new exemptions need review | design (pre-auth lookups) |
| C5 | AI-worker tenant-filter tests (face, career KB) were **not re-run** in CA-01 (native build of insightface not available in the runner); worker code is unchanged since their last recorded pass | re-run on the Linux staging/CI image |
| C6 | Real Supabase Storage, Qdrant, Redis and the deployed Linux stack were **not** exercised in CA-01; evidence is from earlier phases (CA-05 local storage, CA-08 Redis/Qdrant) | CA-02 / staging |
| C7 | No browser (Playwright) run: CA-01 changed no frontend code | run with the next full regression |
| C8 | Composite tenant FKs (KNOWN_ISSUES P13) not added — child rows rely on RLS `WITH CHECK` + app checks | future hardening (needs unique `(id, tenant_id)`) |
| C9 | `deploy/check_compose_prod.py` was not run end-to-end (needs `docker compose config` with the deploy env); its policy is covered by `tests/test_deploy_policy.py` | run during deployment checks |
| C10 | CA-01 is stacked on 91 unpushed commits (CA-03…CA-10); review/merge order is an owner decision | owner |
| C11 | **Pilot gate — Qdrant access (KNOWN_ISSUES G1).** Tenant filters exist in code, but `QDRANT_API_KEY` is optional (empty → no authentication). An unauthenticated, reachable Qdrant exposes every tenant's vectors regardless of the filters. **Not verified; not claimed configured** | before pilot: authenticated Qdrant (API key) **or** verified private-network-only access |
| C12 | **Pilot gate — Supabase Storage bucket privacy (KNOWN_ISSUES G2).** The backend's service-role key bypasses Storage policies, so file isolation relies on app-layer path checks (R13) and on `campus-uploads` being private. **Hosted bucket not verified** | before pilot: verify the hosted `campus-uploads` bucket is private (deployment verification gate) |

## 8. Flags and allow-lists
New: backend `TENANT_ACTIVE_ENFORCEMENT_ENABLED` (default **false**; deploy templates `false`). No frontend flag. No
existing flag changed; no allow-list populated; no institute enabled; no paid AI call; synthetic data only.

## 9. Git
Branch `feature/ca-01-multi-tenant-security-isolation` from `acec1a7`; local commits `c23366e` (code), `ebc0842`
(tests), `9905f92` (deploy policy fix) + this docs commit. Not pushed, no PR, not merged, not deployed. CA-01 stays **OPEN** until the owner reviews the evidence
and explicitly approves closure.
Later local commits: `cad3052` (this handoff) and `fa707d4` (CI coverage, §5). **GitHub Actions has NOT run for this
branch:** it has not been pushed, so the new `ci.yml` trigger has never fired. **Remote CI remains unverified**; the
only CI-equivalent evidence is the local run in §6.3 #13.

## 10. Owner closure (2026-12-02)
**CA-01 CLOSED — Owner Accepted with Documented Limitations (2026-12-02).** The owner approved closure after the
read-only review and the reviewed documentation diff; recorded in the local docs-only commit "docs: close CA-01 with
documented limitations". This is a local phase closure only: the cumulative branch stays unpushed, no PR, not merged,
not deployed. It is **not** a production-readiness or pilot acceptance. Still open:
- GitHub Actions remote CI is unverified until an approved push (§9).
- Qdrant needs verified API-key authentication or private-network-only access before pilot (C11, KNOWN_ISSUES G1).
- Hosted `campus-uploads` bucket privacy must be verified before pilot (C12, KNOWN_ISSUES G2).
- Worker/Linux/Redis, real Storage, Playwright and the other recorded checks remain outstanding (C5–C7, C9).
- Every other limitation in §7 (C1–C4, C8, C10) stays open.
- `TENANT_ACTIVE_ENFORCEMENT_ENABLED` remains **OFF** by default; no flag changed, no institute enabled.
CA-02 Pilot Readiness & Release Acceptance remains deferred / not started.
