# Session Handoff — CA-04 — Institute Administration & Academic Structure

**Official name:** CA-04 — Institute Administration & Academic Structure (previous ID: Phase 13).
**Status:** **CA-04 — CLOSED (Owner Accepted with Documented Limitations)**, 2026-11-30 (§11). CA-04.1–.10 and
.12–.15 VERIFIED; CA-04.11 IMPLEMENTED — ENFORCEMENT DEFERRED TO CA-05. Flags default **off**. Committed locally only:
no push, no PR, no merge, no deployment.
**Session:** 2026-11-29 / 2026-11-30.

> Do not silently continue into CA-05 (or CA-01/CA-02) from a CA-04 session.

---

## 1. Git and worktree
| Item | Value |
|---|---|
| Worktree | `<worktrees-dir>\Campus_Ai-ca-04` (new; created with `git worktree add -b feature/ca-04-institute-administration <worktrees-dir>\Campus_Ai-ca-04 2c6b93c` — historical example; supply your own local path) |
| Branch | `feature/ca-04-institute-administration` (no upstream) |
| Base | `2c6b93c` = HEAD of `feature/ca-03-account-password` ("docs: close CA-03 with verification evidence"), as instructed (CA-03 is not on `origin/main`) |
| Local commits | `d8dadb1` backend, `e4c1b1e` tests, `5ff244f` frontend, plus a docs commit (this file). No upstream; not pushed |
| Other worktrees | `<worktrees-dir>\Campus_Ai-mock-interview` (CA-03 branch, 8 owner entries untouched), `<repo-root>`, `<worktrees-dir>\Campus_Ai-tenant-hardening` — not modified (the CA-01 worktree was only read with `git status`/`git diff`) |
| Protected files | `backend/scripts/reset_password.py`, owner `CLAUDE.md` edit, `.claude/`, `docker-compose.override.yml`, `frontend/AGENTS.md` (read from the CA-03 worktree only), Mock Interview Phase 7/8/9 handoffs, `.env*`, `ai-worker/qdrant_data/` — not touched; no `.env` value read |

## 2. Owner decisions taken in this session (2026-11-29)
1. Archival and section links are stored as **additive nullable columns** on existing tables (`departments/sections/subjects.archived_at`, `sections.batch_id`, `sections.academic_year_id`); existing API responses unchanged.
2. **OQ-1 stays deferred:** `Tenant.is_active` is still not enforced at login / per request.
3. **CA-04.11 "restrict access to assigned classes":** CA-04 stores and exposes validated mappings (`GET /institute-admin/faculty/me`, `services.institute_admin.assigned_section_ids/assigned_subject_ids`); enforcement inside existing attendance/gradebook/assignment routes is left to **CA-05** (it overlaps CA-05's scope and files the deferred CA-01 worktree edits).
4. **XLSX** is written by a small stdlib (`zipfile`) SpreadsheetML writer — no new dependency.
5. Owner instruction (2026-11-29): full regression suites only at the end, sequentially, no background test processes (§8).

## 3. Initial gap analysis (from `2c6b93c`)
| Step | Found | Gap |
|---|---|---|
| 04.1 Profile correction | nothing (`admin.py`: role/status/section/approve/reset only) | missing (KNOWN_ISSUES M3) |
| 04.2 Institute settings | `tenants` = name/slug/is_active only; read-only `/institute/dashboard` | missing |
| 04.3 User status | `PATCH /admin/users/{id}/status` with self-guard + audit; inactive users already rejected per request and on refresh | partial: refresh sessions not revoked on disable; no search/status filter; Users page capped at 50 (M4) |
| 04.4 / 04.5 Years, terms | nothing (`Subject.semester` is a curriculum number) | missing |
| 04.6 Batches | only `student_placement_profiles.graduation_year` | missing |
| 04.7 Departments | create/list (unique per tenant) + UI | partial: no edit/delete/archive. **Risk:** legacy `ON DELETE CASCADE` departments→sections/subjects→results/attendance |
| 04.8 Sections | create/list + UI, `year` column | partial: no edit/archive/links. `update_user_section` cross-tenant check is fixed in the deferred CA-01 worktree (left alone here) |
| 04.9 Subjects | teacher-only create/list | partial: no admin edit/archive; no grade protection |
| 04.10 / 04.11 Faculty mapping | only `timetable_entries.teacher_id` | missing |
| 04.12 / 04.13 Promotion, graduation | nothing | missing |
| 04.14 Reports | `/institute/dashboard` role/dept/section counts | partial |
| 04.15 Exports | placement CSV export (`safe_cell`) only | missing |

## 4. Step status (CA-04.1 – CA-04.15)
Status vocabulary: Verified / Implemented but needs verification / Needs work / Blocked / Not implemented.
"Verified" = implemented + automated backend tests (SQLite and, where listed, real Postgres) + frontend wiring
exercised in the browser workflow (§8, suite 8) — subject to owner acceptance.

| Step | Status | Evidence / notes |
|---|---|---|
| CA-04.1 User profile correction | **Verified** | `PATCH /institute-admin/users/{id}/profile`; case-insensitive platform-wide email uniqueness (409), recruiter accounts 403, other institute 404, identity/password/relations kept, login with new email; audited `user.profile_correct`. UI: Users tab "Correct details" |
| CA-04.2 Institute settings | **Verified** | `GET/PUT /institute-admin/profile` (name in `tenants.name`, slug read-only, contact/address/affiliation/codes, default programme length, year start month); validation (website scheme, phone, ranges); audited |
| CA-04.3 User status management | **Verified** | Flag on: disabling bumps `token_version` + revokes all refresh tokens under the users-row lock, keeps ≥1 active admin under a tenant lock (also on role change); Users tab search/role/status filters + real pagination. OQ-1 (inactive institute) deferred |
| CA-04.4 Academic years | **Verified** | create/edit/status/make-current/delete-if-unused; end>start, ≤2 years, no overlap (tenant lock), unique name, one current year (partial unique index) |
| CA-04.5 Semesters / terms | **Verified** | `academic_terms` 1–4 per year, dates inside the year, no overlap, unique number/name; closed year takes no terms; year dates cannot shrink past a term |
| CA-04.6 Batches | **Verified** | dept-scoped, unique name per institute and (dept, programme, admission year); expected graduation year; status active/graduated/archived; programme length cannot go below enrolled year; delete only if unused |
| CA-04.7 Departments | **Verified** | edit (409 on duplicate), archive (refused with active enrolments) / restore, delete **only with zero dependents** (generic FK scan, message lists what depends on it); archived dept refuses new sections (existing `/admin` route), subjects (existing teacher route + admin route) and batches |
| CA-04.8 Sections | **Verified** | rename/year, link batch (same department) and academic year (same institute); archive refused while active students; delete refused with history (e.g. attendance) |
| CA-04.9 Subjects | **Verified** | admin create/edit/archive/restore/delete; credits & semester **locked once results exist**; department never changes; results untouched |
| CA-04.10 Faculty-to-subject | **Verified** | active teacher of the same institute, unarchived subject, optional section/term; duplicate scope refused (app check + unique expression index) |
| CA-04.11 Faculty-to-section | **IMPLEMENTED — ENFORCEMENT DEFERRED TO CA-05** | mapping, one class teacher per section/term, teacher self-view and CA-05 helpers done and tested; **restricting existing teacher routes to assigned classes is deferred to CA-05** (owner decision 3) |
| CA-04.12 Student promotion | **Verified** | enrolment + promotion year→year or term→term, dry-run preview, all-or-nothing (any ineligible → 409, nothing written), duplicate/partial promotion blocked (one active enrolment + one row per period unique indexes, batch row lock), history rows kept, results/attendance unchanged; run records + audit |
| CA-04.13 Graduation | **Verified** | final-year check, date within the academic year (+6 months), enrolment → `graduated` with date/note, batch → `graduated` when none active; accounts, section, results, placement/portfolio untouched; login still works |
| CA-04.14 Institute reports | **Verified** | `GET /institute-admin/reports/overview`: student strength, staff, per-department, batches, sections (first 500 + truncation flag), academic years, faculty allocation; institute-scoped |
| CA-04.15 Data export | **Verified** | `GET /institute-admin/exports/{students,staff,structure,subjects,faculty,enrollments}?format=csv|xlsx` with department/section/batch/year filters validated against the institute (404), 10 000-row cap (422), emails only with `include_email=true`, no secrets, formula-injection guard (CSV) / inline strings (XLSX), `no-store`, every export audited with its filters |

## 5. Backend changes
- **New:** `app/models/institute_admin.py` (8 models), `app/schemas/institute_admin.py`, `app/services/institute_admin.py`
  (scoping, tenant lock, generic dependency scan, last-admin guard, enrol/promote/graduate, report, exports, XLSX writer,
  CA-05 helpers), `app/routers/institute_admin.py` (35 routes under `/v1/institute-admin` + unversioned alias; router
  dependencies `apply_tenant_guc` + flag gate → 404 when off; all writes admin-only; reads of structure lists also for
  teacher/TPO).
- **Changed (additive):** `app/core/config.py` (`INSTITUTE_ADMIN_ENABLED: bool = False`), `app/models/academics.py`
  (nullable `archived_at` ×3, `sections.batch_id`, `sections.academic_year_id`), `app/models/__init__.py`, `main.py`
  (router registration), `app/routers/admin.py` (optional `q` search on `GET /admin/users`; flag-on last-admin guard on
  role/status change; flag-on session revocation on disable; archived department refuses new sections),
  `app/routers/academics.py` (archived department refuses new subjects), `deploy/compose.prod.yml`,
  `deploy/prod.env.example`, `deploy/check_compose_prod.py` (flag registered `false`; enabling needs `--approve`).
- No existing response schema, table, column or env var changed. Every new behaviour is behind the flag except the
  archived-department checks (which can only trigger after the flag-on archive action) and the optional `q` filter.

## 6. Database (migration `c4a7e1d2b3f5`, revises `b8d4f6a2c1e3`; 64 revisions)
- New tenant tables (ENABLE + FORCE RLS, `tenant_isolation` policy): `institute_profiles`, `academic_years`,
  `academic_terms`, `batches`, `faculty_subject_assignments`, `faculty_section_assignments`,
  `student_progression_runs`, `student_enrollments`.
- Composite `(id, tenant_id)` foreign keys between new tables and to `users`, so cross-institute links are impossible at
  the database level. All new references to academic data are `ON DELETE NO ACTION` (a referenced row cannot be
  deleted; a whole-tenant cascade still works). Nothing new cascades into grades, attendance or submissions.
- Uniqueness: one current year per institute (partial), term number/name per year, batch name and
  (dept, programme, admission year), assignment scopes (expression indexes with `coalesce`), one class teacher per
  section/term (partial), one active enrolment per student (partial), one enrolment per student per period.
- Downgrade drops the new columns/tables only.

## 7. Frontend changes
- **New:** `src/app/dashboard/institute-admin/page.tsx` (Institute Control Center; build flag + admin-only; detects the
  server flag via 404), `src/components/institute-admin/` — `instituteAdminCore.ts` (pure helpers), `instituteAdminApi.ts`
  (types), `ui.tsx` (Card/Field/Notice/Badge/Table/ConfirmButton/useAction), panels `Overview`, `Users`, `Profile`,
  `Calendar`, `Structure` (departments, sections, batches), `Subjects`, `Faculty`, `Students` (enrol/promote/graduate with
  preview → confirm, history, runs), `Exports`.
- **Changed:** `AppShell.tsx` (nav entry for admins when `NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED=true`), `lib/api.ts`
  (error messages also read `{message}` objects — used by the structured 409 of bulk operations).
- Tests: `tests/unit/instituteAdmin.test.mjs` (16), `e2e/institute-admin.spec.ts` (browser workflow).
- The legacy `/dashboard/users` and `/dashboard/departments` pages are unchanged (flag-off behaviour preserved).

## 8. Test evidence (exact)
### 8.1 Targeted (during implementation)
| Command | Result |
|---|---|
| `pytest tests/test_institute_admin.py` (SQLite) | 38 passed (exit 0) — also after the `NO ACTION` change |
| 10 related files (CA-04 + approval, RBAC, isolation, password mgmt, deploy policy, versioning, auth, RLS) | 127 passed, 0 failed, 0 skipped (exit 0) |
| `tests_pg_api/test_institute_admin_pg.py` (real PG, app_user) | 5 passed |
| after the deactivation row-lock fix: SQLite status/approval subset; PG CA-04 + approval modules | 10 passed; 9 passed |
| `node --test tests/unit/instituteAdmin.test.mjs` | 16/16 |
| migration up → down → up on disposable PG 16.16 + autogenerate diff | OK; 0 CA-04 diffs (1 pre-existing: `ix_departments_code`) |

### 8.2 Final verification (owner-queued; sequential, foreground, each exit code recorded)
Disposable PostgreSQL 16.16 container `ca04-verify-pg` (CI-pinned image `postgres:16@sha256:63e83b5a…`, `127.0.0.1:55434`,
random throwaway passwords, no volume), prepared with `scripts/ci/pg_suite_setup.sh` (`PG_DISPOSABLE=yes`,
NOBYPASSRLS `app_user`, `EXPECT_SYSID` guard). The 10-minute foreground limit of the tool forced the long suites into
consecutive chunks of whole files (each its own foreground run, JUnit XML, exit 0); together they are exactly the collected set.

| # | Suite | Result |
|---|---|---|
| 1 | Full backend (SQLite), 954 collected, 17 chunks | **920 passed, 0 failed, 0 errors, 34 skipped**, all chunks exit 0, ~67 min. Skips = the 34 opt-in Postgres RLS tests (`RLS_TEST_DATABASE_URL` unset) → suite 3 |
| 2 | Complete `tests_pg_api` (real PG), 255 collected, 8 chunks | **253 passed, 0 failed, 2 skipped** (`test_core_flows.py:532/547`, `RQ_TEST_REDIS_URL` not set — same 2 as CA-03), all exit 0, ~39 min |
| 3 | PG RLS + tenant isolation: 6 `*_rls_postgres.py` + `test_rls.py`, `test_tenant_isolation.py`, `test_users_tenant_isolation.py` | **54 passed, 0 failed**, exit 0. Then the 8 CA-04 tables were added to `RLS_TABLES` in `test_rls_postgres.py` and that file rerun: **4 passed** |
| 4 | PG migration on a fresh DB | upgrade exit 0 → downgrade -1 exit 0 (existing dept/section rows kept, new tables gone) → upgrade exit 0; RLS 8/8 enabled, 8/8 forced, 8 policies; deleting a referenced batch/department refused (`fk_sections_batch`, `fk_batches_department`); whole-tenant cascade succeeds |
| 5 | Frontend unit (`npm run test:unit`) | **246/246 pass**, exit 0 |
| 6 | `npx tsc --noEmit` | exit 0, no output |
| 7 | `npm run lint` | exit 0 — 0 errors, 2 warnings (pre-existing, `e2e/smoke.spec.ts` unused eslint-disable; same as CA-03) |
| 8 | Playwright / browser | see §8.3 |

### 8.3 Browser verification (suite 8)
Stack: `next build` with `NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED=true` (exit 0, `/dashboard/institute-admin` built) +
`next start :3000`; `uvicorn main:app` (development, random secrets, `INSTITUTE_ADMIN_ENABLED=true`, `app_user` on the
disposable PG). Synthetic institute seeded through the API (admin, teacher, TPO, 3 students, CSE/A).
Playwright 1.61.1, Chromium; the matching browser build (1228) was first downloaded with `npx playwright install chromium`
(the first smoke attempt failed with "Executable doesn't exist" before any page was opened — infrastructure, not app).

| Spec | Result |
|---|---|
| `e2e/smoke.spec.ts` (existing; student, teacher, TPO, admin — 44 pages) | **4 passed**, exit 0; "No JS crash / error-boundary / 4xx-5xx recorded" |
| `e2e/institute-admin.spec.ts` (new CA-04 workflow) | **2 passed**, exit 0 — admin: nav entry, every tab without error state, profile save, client-side date validation, two academic years, batch, enrol 2 students (preview → confirm), whole-batch promotion (confirm disabled before preview; eligible 2 / not eligible 0), history `promoted` → `active`, name correction, report shows the batch, XLSX download; no page/console errors. Teacher: no nav entry, page refuses |

The CA-04 spec needed three selector fixes before it passed (Next.js route announcer `role=alert` outside the panel;
`<label>`-wrapped `<select>` names) — test-only changes; no application code changed after suites 1–7.
After adding the spec, `tsc` (exit 0) and `npm run lint` (exit 0, 0 errors, same 2 warnings) were rerun.
All servers stopped, container removed, throwaway passwords deleted.
Not run: `csrf-browser.spec.ts`, `real-integration.spec.ts`, `recruiter-invite-and-offers.spec.ts`, `resume-file.spec.ts`
(opt-in `E2E_REAL` specs for other phases' flows; unaffected by CA-04) and `demo-capture.spec.ts` (documentation screenshots).

**Code changes after the final suites started:** only `backend/tests/test_rls_postgres.py` (8 CA-04 tables added to
`RLS_TABLES`; rerun on PG: 4 passed) and the new e2e spec. No application code changed after suite 1 began.

## 9. Known issues, limitations and deferred items
- **CA-04.11 enforcement deferred to CA-05** (decision 3): teachers can still mark attendance / grade any section of
  their institute through the existing routes.
- **OQ-1 deferred:** an inactive institute's users can still sign in.
- Legacy `/dashboard/users` and `/dashboard/departments` pages still stop at 50 rows (M4); the Control Center Users tab
  paginates properly. Legacy list endpoints still include archived departments/sections/subjects (responses unchanged).
- `update_user_section` cross-tenant section check is fixed only in the deferred CA-01 worktree.
- Pre-existing schema drift: `departments.code` has `index=True` in the model but no `ix_departments_code` index in the
  migrations (not CA-04; found by the autogenerate diff).
- No enrolment correction/undo endpoint (a wrong promotion cannot be reversed in the UI; history rows are kept).
- Report section table capped at 500 rows (flag shown); exports capped at 10 000 rows (narrow the filters).
- Exports are not rate-limited (same as the existing placement export).
- Faculty/section/subject pickers in the UI load at most 200 subjects / 1 000 sections / 200 teachers.

## 10. Remaining after closure
Release steps (push, PR, merge, migration on real databases, per-environment flag decision) are **not authorized**.
CA-05 must implement and verify the CA-04.11 teacher-to-assigned-section authorization.

## 11. Official closure (owner decision, 2026-11-30)
**CA-04 — CLOSED — OWNER ACCEPTED WITH DOCUMENTED LIMITATIONS.**

### 11.1 Final step status
| Step | Status |
|---|---|
| CA-04.1 User Profile Correction | VERIFIED |
| CA-04.2 Institute Settings | VERIFIED |
| CA-04.3 User Status Management | VERIFIED |
| CA-04.4 Academic Year Management | VERIFIED |
| CA-04.5 Semester Management | VERIFIED |
| CA-04.6 Batch Management | VERIFIED |
| CA-04.7 Department Management | VERIFIED |
| CA-04.8 Section Management | VERIFIED |
| CA-04.9 Subject Management | VERIFIED |
| CA-04.10 Faculty-to-Subject Mapping | VERIFIED |
| CA-04.11 Faculty-to-Section Mapping | **IMPLEMENTED — ENFORCEMENT DEFERRED TO CA-05** (mappings stored and exposed; teachers not yet restricted to assigned sections; CA-05 must implement and verify the authorization) |
| CA-04.12 Student Promotion | VERIFIED |
| CA-04.13 Graduation Management | VERIFIED |
| CA-04.14 Institute Reports | VERIFIED |
| CA-04.15 Data Export | VERIFIED |

### 11.2 Final test evidence (exact; chronology in §8)
| Suite | Result |
|---|---|
| Full backend, 954 tests | 920 passed, 0 failed, 34 skipped |
| PostgreSQL API, 255 tests | 253 passed, 2 skipped |
| PostgreSQL RLS | 54 passed; new-table rerun 4 passed |
| PostgreSQL migration upgrade/downgrade/upgrade | Passed |
| Frontend unit tests | 246/246 |
| TypeScript | Clean |
| ESLint | 0 errors, 2 existing warnings |
| Browser smoke | 4/4, 44 pages |
| New CA-04 browser workflow | 2/2 |

Chronology: targeted tests during implementation (§8.1); then, after the last application-code change, the queued final
sequence 1 → 8 (§8.2–§8.3). The full backend (17 chunks) and PostgreSQL API (8 chunks) suites were run sequentially in
foreground chunks of whole files; every recorded chunk exited 0. After suite 1 began only test files changed
(`test_rls_postgres.py` table list, rerun 4 passed; the new e2e spec, followed by tsc/lint reruns).

### 11.3 Accepted limitations
**Accepted limitations (owner, 2026-11-30)** — still open, not fixed:
1. Teacher attendance and grading access is **not yet restricted to assigned sections** — enforcement transferred to
   **CA-05** (CA-04.11).
2. **OQ-1:** users of an inactive institute can still log in — kept deferred; a **security / pilot-readiness concern**.
3. The old **Users** and **Departments** pages still stop at **50 rows** (the Control Center Users tab paginates).
4. An incorrect student promotion **cannot be undone through the UI** (history rows are kept).
5. `departments.code` declares an index in the model but **no migration creates `ix_departments_code`** — predates CA-04.

Other recorded items (§9) remain as listed.

### 11.4 Commits (local, `feature/ca-04-institute-administration`, no upstream)
`d8dadb1` backend · `e4c1b1e` tests · `5ff244f` frontend · `c8568c4` documentation · plus the closure commit
`docs: close CA-04 with verification evidence` (documentation only). Not pushed, no PR, not merged, not deployed.

### 11.5 Next phase
**CA-05 — Teaching & Classroom Management: PLANNED — NOT STARTED.** Starts only with explicit owner authorization in a
new session; it inherits the CA-04.11 enforcement.
