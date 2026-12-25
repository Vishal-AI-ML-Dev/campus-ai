# Session Handoff — CA-03 — Account & Password Management

**Official name:** CA-03 — Account & Password Management (previous ID: Phase 12).
**Status:** **CA-03 — CLOSED (Owner Accepted with Documented Limitations)**, 2026-11-29 (§18). CA-03.1–CA-03.6
accepted as implemented; CA-03.7, CA-03.8 and CA-03.9 DEFERRED. Committed locally on `feature/ca-03-account-password`
(`8155947` backend, `ffaf9c7` tests, `3b78b4b` frontend, `a5fb4fc` docs); not pushed, no PR, not merged, not deployed. Flags default off.
**Written:** 2026-11-29 (planning); **implementation session:** 2026-11-29 (see §10–§14).

> Do not silently continue into CA-04 (or CA-01/CA-02) from a CA-03 session.

---

## 1. Scope steps (from `docs/ROADMAP.md`)
- CA-03.1 Self-service password change.
- CA-03.2 Admin password reset.
- CA-03.3 Temporary password and forced first-login change.
- CA-03.4 Password strength and validation.
- CA-03.5 Old access/refresh session invalidation.
- CA-03.6 Password security audit events.
- CA-03.7 Account lockout and login security improvements. — *pending, not in the first package*
- CA-03.8 Forgot-password through email. — *blocked: no email provider exists in the code base*
- CA-03.9 Logout everywhere and account session management. — *pending, not in the first package*
- CA-03.10 Complete API, frontend, integration and security testing.

**Proposed first implementation package:** CA-03.1–CA-03.6, plus their CA-03.10 tests. CA-03 is not complete until
every accepted step has evidence and the owner closes it.

## 2. Previous investigation (2026-11-29, read-only, from source on `origin/main` `9a11af7`; pre-implementation)

**Already exists**
- Login, logout, refresh with single-use rotating refresh tokens and family revocation (reuse → whole family revoked):
  `backend/app/core/security.py` (`issue_refresh_token`, `rotate_refresh_token`, `revoke_refresh_token`, `_revoke_family`).
- bcrypt hashing (`hash_password`, `verify_password`); `get_current_user` reloads the user on every request and
  rejects `is_active = False`.
- `backend/app/routers/auth.py`: only `register`, `login`, `refresh`, `logout`, `me`. Per-IP rate limits
  (register 15/min, login 30/min, refresh 60/min).
- `backend/app/routers/admin.py`: `POST /admin/users` with an **admin-chosen password**; bulk CSV import with a
  password column or a generated `secrets.token_urlsafe(9)` temporary password shown once (`temp_password` in the
  result; `frontend/src/components/admin/BulkImportPanel.tsx`); role/status/section/approve endpoints, all audited via
  `record_audit` (`backend/app/routers/audit.py`); tenant scoping via `get_scoped_user` (404 outside the tenant).
- `backend/app/routers/tenants.py`: invite acceptance and institute sign-up, where the user chooses the password.
- `backend/scripts/reset_password.py`: CLI reset needing direct DB access (owner's uncommitted changes; 12-character
  minimum, 72-byte maximum; does **not** revoke sessions). **Must not be modified.**

**Known gaps**
1. No self-service password change (no endpoint, no page).
2. No admin reset-password action in the API or UI.
3. Temporary/admin-set passwords never have to be changed; the admin knows them permanently.
4. Password changes cannot invalidate sessions: access tokens are stateless JWTs valid 24 h
   (`ACCESS_TOKEN_EXPIRE_MINUTES=1440`) with only `sub` + `exp` claims; refresh tokens last 30 days.
5. Weak policy: `min_length=6` in `UserCreate`, `AdminUserCreate`, `TenantSignup`, `TenantAcceptInvite`
   (`backend/app/schemas/identity.py`), the recruiter accept schema (`backend/app/schemas/placement.py`) and the
   bulk-import check; `hash_password` silently truncates beyond 72 bytes.
6. No audit events for password actions.
7. No per-account lockout (per-IP only); no session list or logout-everywhere; no email provider.

## 3. Approved owner decisions (for when implementation is authorized)
1. Add `must_change_password` and `password_changed_at` to `users` (additive migration; existing rows unaffected;
   `users` has no RLS policy).
2. Add `must_change_password` to `/auth/me`; update response schemas, frontend types, documentation and tests.
3. New passwords: minimum **12** characters; maximum **72 UTF-8 bytes**, rejected rather than silently truncated.
4. Existing passwords keep working; existing users are **not** forced to reset.
5. Apply the new-password policy consistently to all relevant new-password creation flows.
6. Access-token invalidation via **`token_version`** (or an existing equivalent) — not a same-second timestamp
   comparison. Keep `password_changed_at` as the change timestamp.
7. Revoke all refresh-token sessions after a password change and after an admin reset.
8. Generate temporary passwords securely; show them only once.
9. Never write actual or temporary passwords into audit logs.
10. Backend and frontend password-management flags, both **OFF** by default; with flags off, behaviour unchanged.

## 4. Proposed implementation scope (first package)
**Backend**
- Additive Alembic migration (on a throwaway DB only), model fields, `token_version` claim checked in
  `get_current_user`.
- `POST /auth/change-password`: current-password verification, policy validation, same-password rejection, rate limit,
  revoke all refresh tokens, bump token version, issue a fresh session for the caller, audit `user.password_change`.
- `POST /admin/users/{id}/reset-password`: admin only, own institute only (404 otherwise), no self-reset, not for
  pending sign-ups (409), secure temporary password returned once, `must_change_password = true`, all sessions
  revoked, audit `user.password_reset`.
- Admin-created and bulk-imported users start with `must_change_password = true`.
- Forced-change enforcement: while pending, authenticated routes are refused except `/auth/me`,
  `/auth/change-password`, `/auth/logout`, `/auth/refresh` (both `/v1` and unversioned mounts).

**Frontend** (`frontend/` is Next.js 16 — read `frontend/AGENTS.md` first)
- `/dashboard/account/password`: current/new/confirm fields, validation, loading/error/success states
  (`components/ui/states.tsx`).
- Link to it for every role; forced-change redirect in the dashboard layout.
- Users page: reset-password action with confirmation and one-time, copyable temporary password.
- Updated bulk-import instructions.
- No decorative or non-functional controls.

**Exclusions:** forgot-password email (CA-03.8, no provider); active-session list UI; any change to
`backend/scripts/reset_password.py`; anything from CA-01, CA-02 or later phases.

## 5. Protected files and resources
- `<repo-root>` (original checkout) and `<worktrees-dir>\Campus_Ai-tenant-hardening` (deferred CA-01 work): never modify, never
  switch branches there.
- `backend/scripts/reset_password.py` (owner's uncommitted changes).
- `.env` files (list key names only, never values), `docker-compose.override.yml` (never open),
  `ai-worker/qdrant_data/` (never touch).
- Owner's untracked files in `<worktrees-dir>\Campus_Ai-mock-interview`: `.claude/`, `docs/mock-interview/PHASE_7/8/9_MASTER_HANDOFF.md`,
  `frontend/AGENTS.md`; the uncommitted 2026-11-29 documentation (`docs/ROADMAP.md`, `docs/PROJECT_STATE.md`,
  `docs/KNOWN_ISSUES.md`, this file, the `CLAUDE.md` edit).

## 6. Required starting inspection (new session)
1. Follow the startup procedure in `docs/ROADMAP.md` (CLAUDE.md → PROJECT_STATE → ROADMAP → this handoff).
2. `git worktree list`, `git status` in each relevant worktree, latest commit; `git fetch` and confirm `origin/main`
   (was `9a11af7`).
3. Confirm with the owner: CA-03 authorized, package scope (CA-03.1–CA-03.6), flag names, and where the
   documentation above should be committed.
4. Create a **new isolated worktree and branch** from the verified `origin/main` (never from CA-01 work), with **no
   upstream pointing at `main`** (`git branch --unset-upstream` if `-b … origin/main` set one).
5. Re-read `security.py`, `auth.py`, `admin.py`, `schemas/identity.py`, `models/identity.py`, the latest migration,
   `frontend/src/lib/auth.tsx`, `dashboard/layout.tsx`, `dashboard/users/page.tsx`, `BulkImportPanel.tsx` before
   editing; check the frontend API client's 401 handling (wrong current password must not log the user out).

## 7. Testing expectations
Tests must cover: flag-off behaviour; successful change; incorrect current password; weak and oversized password;
same-password rejection; unauthenticated request; non-admin reset; cross-institute reset; self-reset; pending sign-up;
forced-change route restrictions and allowed auth routes; old access-token and refresh-token invalidation; audit events
(without passwords); admin-created and bulk-imported users flagged; frontend forced redirect and reset flow.

Run: the new tests; existing `tests/test_auth.py`, `test_auth_refresh.py`, `test_csrf.py`, `test_rate_limit.py`,
`test_student_approval.py`, `test_rbac.py`, `test_users_tenant_isolation.py`, `test_versioning.py`; the migration
on a disposable database only; frontend `npx tsc --noEmit` and `npm run lint`. Backend command:
`cd backend && .venv/Scripts/python -m pytest …` — never two backend pytest runs at once (shared
`%TEMP%\campus_ai_test.db`). Record exact commands and real results; anything not run is reported as **NOT RUN**;
never report a background run as passed before it finishes.

## 8. Git restrictions
No commit without the owner's review and authorization; no push of any branch; no PR; no merge into `main`; no
deployment to staging or production. Never `git reset --hard`, `git clean`, bare `git stash`, force-push or
force-checkout; stage only explicit paths, never `git add .`/`-A`. Do not close CA-03 automatically.

## 9. Next step
Superseded: the first package was implemented on 2026-11-29 (§10–§14). Next: owner review, see §14.

---

## 10. Implementation record — first package (session 2026-11-29)

**Authorization:** owner instruction "CA-03 — Account & Password Management", CA-03.1–CA-03.6 + CA-03.10 testing;
CA-03.7–CA-03.9 explicitly deferred. Release actions (commit, push, PR, merge, deploy) **not** authorized.

### Git
- Worktree `<worktrees-dir>\Campus_Ai-mock-interview`, new branch **`feature/ca-03-account-password`** created with
  `git switch --no-track -c … origin/main` from **`origin/main` = `9a11af7`** (tree identical to the previous
  `fix/frontend-ui-stability` @ `e9a34de`, verified with `git diff --quiet`, so every uncommitted owner file carried
  over unchanged). No upstream. Nothing committed, staged, pushed or merged.
- Other worktrees (`<repo-root>`, `<worktrees-dir>\Campus_Ai-tenant-hardening`) not touched. Owner files untouched:
  `backend/scripts/reset_password.py`, `CLAUDE.md` edit, `.claude/`, `docker-compose.override.yml`,
  `frontend/AGENTS.md`, `docs/mock-interview/PHASE_7/8/9_MASTER_HANDOFF.md`, `.env*`, `ai-worker/qdrant_data/`.

### Step status
| Step | Status |
|---|---|
| CA-03.1 Self-service password change | Implemented + automated tests pass |
| CA-03.2 Admin password reset | Implemented + automated tests pass |
| CA-03.3 Temporary password / forced first-login change | Implemented + automated tests pass |
| CA-03.4 Password policy (12 chars … 72 UTF-8 bytes) | Implemented + automated tests pass |
| CA-03.5 Session/token invalidation (`token_version`) | Implemented + automated tests pass |
| CA-03.6 Audit events | Implemented + automated tests pass |
| CA-03.7 Account lockout improvements | **Deferred** (not implemented) |
| CA-03.8 Forgot-password email | **Deferred** — blocked, no email provider |
| CA-03.9 Session list / logout everywhere | **Deferred** (not implemented; password change/reset already revoke all sessions) |
| CA-03.10 Testing | Automated: done (§12). Browser E2E and Postgres migration: **NOT RUN** (§12) |

### Files changed
**Backend**
- `backend/app/core/config.py` — `PASSWORD_MANAGEMENT_ENABLED: bool = False`.
- `backend/app/core/security.py` — policy (`PASSWORD_MIN_CHARS`, `PASSWORD_MAX_BYTES`, `password_policy_error`,
  `enforce_new_password_policy`), `generate_temporary_password`, `password_management_enabled`, `tv` claim in
  `create_access_token(subject, token_version=0)`, `access_token_for(user)`, new `get_authenticated_user` (token +
  version check, no forced-change gate), `get_current_user` (= authenticated + forced-change gate),
  `revoke_all_refresh_tokens`, `PASSWORD_CHANGE_REQUIRED`.
- `backend/app/models/identity.py` — `User.must_change_password`, `password_changed_at`, `token_version`.
- `backend/app/schemas/identity.py`, `backend/app/schemas/__init__.py` — `MeOut`, `ChangePasswordRequest`,
  `AdminPasswordResetOut`.
- `backend/app/routers/auth.py` — `POST /auth/change-password`; `/auth/me` → `MeOut`; register applies policy;
  login/refresh mint versioned tokens.
- `backend/app/routers/admin.py` — `POST /admin/users/{id}/reset-password`; create/bulk import apply policy and set
  `must_change_password` (flag on); bulk template sample password meets the policy (flag on).
- `backend/app/routers/tenants.py`, `backend/app/routers/recruiters.py` — policy on institute sign-up and invite
  acceptance; versioned tokens.
- `deploy/compose.prod.yml`, `deploy/prod.env.example`, `deploy/check_compose_prod.py` — flag registered as
  `false` (required by `tests/test_deploy_policy.py`; turning it on now needs `--approve PASSWORD_MANAGEMENT_ENABLED`).

**Database:** `backend/alembic/versions/b8d4f6a2c1e3_users_password_management.py` (§11).

**Frontend**
- New: `src/components/account/passwordPolicy.ts` (policy, flag, redirect rule), `src/components/account/accountApi.ts`,
  `src/components/account/ChangePasswordPanel.tsx`, `src/app/dashboard/account/password/page.tsx`,
  `src/components/admin/ResetPasswordDialog.tsx`.
- Changed: `src/lib/auth.tsx` (`must_change_password`, `reload()`, forced redirect), `src/components/AppShell.tsx`
  ("Change password" nav for every role; only entry while a change is forced; notification bell hidden then),
  `src/app/dashboard/users/page.tsx` (Reset password action + one-time dialog; create-form hint),
  `src/components/admin/BulkImportPanel.tsx` (first-login change text), `src/app/dashboard/audit/page.tsx` (labels).

**Tests:** `backend/tests/test_password_management.py` (36 tests), `frontend/tests/unit/passwordManagement.test.mjs`.

**Docs:** this file, `docs/PROJECT_STATE.md`, `docs/ROADMAP.md`, `docs/KNOWN_ISSUES.md`, `README.md` §4.

## 11. Schema, API and security decisions

### Migration `b8d4f6a2c1e3` (revises `f3a5c7e9b1d2`; new Alembic head; 63 revisions)
| Column (`users`) | Type | Default | Existing rows |
|---|---|---|---|
| `must_change_password` | `BOOLEAN NOT NULL` | `false` (server default) | `false` — nobody is forced by the migration |
| `password_changed_at` | `TIMESTAMPTZ NULL` | none | `NULL` |
| `token_version` | `INTEGER NOT NULL` | `0` (server default) | `0` |
Additive; downgrade drops the three columns. `users` has no RLS (unchanged). Verified only on a throwaway SQLite
file (stamp head → downgrade -1 → seed a row → upgrade head: row got `false / NULL / 0`). **PostgreSQL upgrade/downgrade
NOT RUN** (no local Postgres; Docker daemon not running) — run on a disposable cluster before release.

### APIs (both mounts, `/v1/…` and unversioned)
- `POST /auth/change-password` — body `{current_password, new_password}` → `200 {access_token, token_type}` and fresh
  `access_token`/`refresh_token` cookies. 404 flag off; 401 unauthenticated; **400** wrong current password; 422 policy;
  400 same password; 429 above **10/minute** per IP. Effects: new hash, `must_change_password=false`,
  `password_changed_at=now`, `token_version+1`, every refresh token revoked, then a new session for the caller.
- `POST /admin/users/{id}/reset-password` — admin only (403 others) → `200 {user, temporary_password,
  must_change_password: true, sessions_revoked}`. 404 flag off / unknown id / other institute (same body); 400 own id;
  409 pending sign-up. Temporary password: `secrets.token_urlsafe(12)` (16 chars, ~96 bits), returned once, only its
  bcrypt hash stored.
- `GET /auth/me` — adds `must_change_password` (true only when the flag is on and the account must change).
- New-password policy (flag on; **422**): register, admin create, bulk import (row skipped with reason), institute
  sign-up, tenant invite accept, recruiter invite accept. Flag off: old 6-character rule unchanged.

### Forced change (flag on)
`get_current_user` raises **403 `{"detail": "password_change_required"}`** when `must_change_password` is set. Every
authenticated application route depends on it (directly, via `require_roles`, `apply_tenant_guc` or
`get_current_tenant_id`). Allowed: `/auth/me` and `/auth/change-password` (use `get_authenticated_user`);
`/auth/refresh` and `/auth/logout` never needed an access token; login and public routes unchanged.
Flags: admin-created and bulk-imported accounts get `must_change_password=true` **only while the flag is on**;
self-registration, institute sign-up and invite acceptance (self-chosen passwords) never do.

### Session versions
Access tokens carry `tv`; `get_authenticated_user` compares it with `users.token_version` on every request
(mismatch → 401). Tokens without `tv` (issued before CA-03) count as 0 and keep working until expiry or the next
change/reset. The check is always on (it is inert until a flag-gated route bumps a version). Refresh mints the current
version. No timestamp comparison, so same-second changes are safe.

### Audit
`user.password_change` (actor = target = user) and `user.password_reset` (actor = admin, target = user), via the
existing `record_audit` in the same transaction. Summary text holds the email and number of revoked sessions only —
tests assert no plaintext, temporary password, hash or JWT appears in the row.

### Frontend (build flag `NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED`, off)
Off: no nav entry, no reset button, no redirect; the password page shows "not available". On: the AuthProvider
redirects to `/dashboard/account/password` while `must_change_password` (never from that page — no loop), the shell
shows only that nav entry plus Logout. Temporary passwords live only in React state and are dropped when the dialog
closes (unit test asserts no `localStorage`/`sessionStorage`/`console.` in these files). A wrong current password is a
400, so the API client does not attempt a refresh or log the user out.

## 12. Test evidence (2026-11-29, local, SQLite, offline)
| Command (from `backend/` unless noted) | Result |
|---|---|
| `.venv/Scripts/python -m pytest tests/test_password_management.py -q -p no:cacheprovider -x` | exit 0 — **36 passed** |
| `.venv/Scripts/python -m pytest tests/test_auth.py tests/test_auth_refresh.py -q` (smoke, before new tests) | exit 0 — 12 passed |
| targeted: new file + `test_auth`, `test_auth_refresh`, `test_csrf`, `test_rate_limit`, `test_student_approval`, `test_rbac`, `test_users_tenant_isolation`, `test_versioning`, `test_tenant_signup`, `test_invite_token_hashing`, `test_tenant_isolation`, `test_config_hardening`, `test_deploy_policy` | exit 1 — only `test_deploy_policy` ×2 failed (new setting not in the deploy template); fixed (deploy files above). Pass count not printed (an extra `-q` on top of `addopts = "-q"`). |
| `.venv/Scripts/python -m pytest tests/test_deploy_policy.py` (after fix) | exit 0 — 9 passed |
| full suite `.venv/Scripts/python -m pytest -p no:cacheprovider -rfE` | exit 1 — **870 passed, 1 failed, 34 skipped** (55 min). Failure: `tests/test_rls.py::test_get_current_user_sets_guc` — it calls `get_current_user(request, token=…, db=…)` directly and my first refactor had changed that signature. **Fixed** (original signature restored; it now calls `get_authenticated_user` internally). |
| after the fix: `.venv/Scripts/python -m pytest -p no:cacheprovider -rfE tests/test_rls.py tests/test_password_management.py tests/test_auth.py tests/test_auth_refresh.py tests/test_csrf.py tests/test_rate_limit.py tests/test_student_approval.py tests/test_rbac.py tests/test_users_tenant_isolation.py tests/test_versioning.py tests/test_tenant_signup.py tests/test_invite_token_hashing.py tests/test_tenant_isolation.py tests/test_deploy_policy.py` | exit 0 — **144 passed** |
| full suite re-run after the fix | exit 0 — **871 passed, 0 failed, 34 skipped** (see §15.1) |
| Migration round-trip on throwaway SQLite (`alembic stamp head / downgrade -1 / upgrade head`) | exit 0 (see §11) |
| `frontend/`: `npx tsc --noEmit` | exit 0 |
| `frontend/`: `npm run lint` | exit 0 — 0 errors, 2 pre-existing warnings in `e2e/smoke.spec.ts` |
| `frontend/`: `npm run test:unit` | exit 0 — 230 tests, 230 pass, 0 fail (48 suites) |

**Update (§15):** the migration on Postgres and browser workflows A–E were executed afterwards (§15.2, §15.3).
Still **NOT RUN:** opt-in PostgreSQL suites (`tests_pg_api/`, `*_rls_postgres.py`) and the repository's own Playwright
`e2e/smoke.spec.ts`. Their API-level equivalents are
automated in `test_password_management.py`: A (`test_forced_change_gate_and_allowed_routes`), B
(`test_admin_reset_success`, `test_reset_then_login_forced_then_normal`), C
(`test_change_password_success_keeps_current_session`), D (`test_admin_reset_cross_institute_404_and_no_change`),
E (`test_flag_off_routes_404_and_no_policy_or_gate`, `test_flag_off_existing_must_change_row_is_not_enforced`).

## 13. Known limitations
- Accounts created by an admin/import **while the flag is off** are not flagged; turning the flag on later does not
  force them (by design: flag off = unchanged behaviour). Use an admin reset if needed.
- The policy applies only while the flag is on; with it off the old 6-character / silent 72-byte truncation behaviour
  remains (`hash_password` is unchanged so existing long passwords keep verifying).
- Rate limit on change-password is per IP (existing convention), not per account (CA-03.7).
- An admin may reset another admin of the same institute (same rule as role/status changes).
- Frontend and backend flags must be switched together; frontend-on/backend-off shows a page whose submit 404s
  (no redirect happens because `/auth/me` reports `must_change_password=false`).
- `backend/scripts/reset_password.py` (CLI) still does not bump `token_version` or revoke sessions (owner file, not
  modified).
- ~~Login is not serialized with a concurrent admin reset (see §16.6).~~ Fixed in §17.

## 14. Next steps
1. Owner reviews the diff on `feature/ca-03-account-password` and decides on commit (explicit paths only; file
   classes in §15.4).
2. Done (§15): full suite, migration on a disposable Postgres, workflows A–E (ON) and E (OFF). Optional before
   release: opt-in Postgres suites; owner decides the flags per environment.
3. CA-03.7 / CA-03.8 (needs an email provider) / CA-03.9 remain open inside CA-03; each needs owner authorization.
4. CA-03 stays **IN PROGRESS** until the owner closes it. Do not start CA-04 without explicit authorization.

---

## 15. Final verification (owner request "CA-03 FINAL VERIFICATION ONLY", 2026-11-29)
No code change in this pass except the scripts/evidence below (all outside the repository, in the session
scratchpad). Nothing staged or committed; no push, PR, merge or deploy.

### 15.1 Full backend suite after the `security.py` signature fix
Command (from `backend/`): `.venv/Scripts/python -m pytest -p no:cacheprovider -rfEs` → **exit 0 — 871 passed,
0 failed, 34 skipped, 2 warnings in 3916 s (1:05:16)**. (Previous run before the fix: 870 passed / 1 failed / 34
skipped; the extra pass is `test_rls.py::test_get_current_user_sets_guc`.)
- **Skips (34), all opt-in PostgreSQL RLS suites** that skip when `RLS_TEST_DATABASE_URL` is unset (by design, see
  CLAUDE.md "Postgres suites are opt-in"): `test_mock_interview_rls_postgres.py` 8, `test_mock_interview_coding_rls_postgres.py` 6,
  `test_mock_interview_batch2_rls_postgres.py` 6, `test_placement_phase9_rls_postgres.py` 5,
  `test_placement_management_rls_postgres.py` 5, `test_rls_postgres.py` 4. Same 34 as the 2026-11-25 baseline.
  **These suites (and `tests_pg_api/`) were NOT RUN** in this pass. CA-03 adds no RLS table or policy (`users` has
  no RLS), and the app-role path was exercised end to end in §15.3.
- **Warnings (2), pre-existing and unrelated:** Starlette's `httpx` TestClient deprecation, and
  `HTTP_413_REQUEST_ENTITY_TOO_LARGE` deprecated in `app/routers/placement_management.py:863`.

### 15.2 Alembic on a disposable PostgreSQL
Throwaway container `ca03-verify-pg` (CI's pinned image `postgres:16@sha256:63e83b5a…`, PostgreSQL 16.16), bound to
`127.0.0.1:55433`, random throwaway passwords, no volume, removed afterwards (`--rm`; stopped at the end). No
staging/production database was contacted. Owner role `postgres` ran the migrations.
| Step | Result |
|---|---|
| `alembic upgrade f3a5c7e9b1d2` (whole chain from an empty DB to the previous head) | exit 0 |
| seed a tenant + a legacy user (bcrypt-style hash) | inserted |
| `alembic upgrade head` → `b8d4f6a2c1e3` | exit 0; `must_change_password boolean NOT NULL default false`, `password_changed_at timestamptz NULL`, `token_version integer NOT NULL default 0`; legacy row → `false / NULL / 0`, hash unchanged |
| `alembic downgrade -1` → `f3a5c7e9b1d2` | exit 0; three columns gone; legacy row intact (active, same hash) |
| `alembic upgrade head` again | exit 0; same three columns |
| `users` RLS | `relrowsecurity = false` (unchanged; `users` has no RLS by design) |
Then the canonical runtime role was created from `backend/scripts/app_role.template.sql` (NOBYPASSRLS `app_user`,
verified `rolsuper=f, rolbypassrls=f`), and the backend for §15.3 ran **as `app_user`**, so RLS was active.

### 15.3 Browser workflows A–E (real UI, headless Chromium)
Stack: `uvicorn main:app` (ENVIRONMENT=development, random SECRET_KEY, DATABASE_URL = `app_user` on the disposable
Postgres) + `next build` / `next start` of this branch (`NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`). Driven by
Playwright scripts (`ca03_on.cjs`, `ca03_off.cjs` in the session scratchpad; Chromium 1248 from the local
ms-playwright cache) — every step is a real page load, form fill or click; database assertions via `psql` on the
disposable DB. Data: two institutes created through `POST /v1/tenants/signup` (a 9-char admin password was refused
with 422 first). `frontend/AGENTS.md` and `next-env.d.ts` hashes verified unchanged after both builds.

**Both flags ON — 40 checks, 40 passed** (first attempt: 2 failures, both in my script's waits — a check made before
the forced-change notice rendered, and `networkidle` never reached because the notification bell polls; the
screenshot showed the notice correct. Fixed the waits, re-ran with a fresh student: 40/40.)
- **A** admin A creates a student in the Users page (an 11-char password is refused with the backend's 422 message);
  DB `must_change_password=t`; student logs in → redirected to `/dashboard/account/password` with the mandatory
  notice; nav shows only "Change password"; typing `/dashboard/attendance` redirects back; the backend answers
  `403 password_change_required` to `/v1/announcements`; a short new password is stopped by the form; valid change →
  `/dashboard` with full nav; DB `must_change_password=false, token_version=1`; logout; temporary password refused;
  new password → dashboard without redirect.
- **B** admin clicks Reset password → confirm dialog names the user → 16-character temporary password shown once;
  Copy puts exactly it on the clipboard; not in local/session storage; after Done it is gone from the page; DB: 0 live
  refresh sessions, `must_change_password=true`, `token_version=2`; the student's open browser session is bounced to
  `/login`; login with the temporary password → forced change → dashboard.
- **C** student with a second session ("other device") opens Change password from the nav; wrong current password →
  "Current password is incorrect", still signed in; valid change → success message; DB exactly 1 live refresh
  session; other device bounced to `/login`; current session stays on `/dashboard`; new password works on next login.
- **D** Institute B admin: Users list does not contain the Institute A student; `POST /v1/admin/users/{A-student}/reset-password`
  with B's session → `404 {"detail":"User not found"}` (identical to an unknown id, no user data); DB hash,
  `token_version` and flag unchanged.
- **Audit** `audit_logs` has `user.password_change` / `user.password_reset` rows (actor/target ids, email, number of
  revoked sessions); none of the plaintext, temporary passwords, the bcrypt hash or `$2b$` appear anywhere in the table.

**Both flags OFF (Workflow E) — 12 checks, 12 passed.** Backend restarted with `PASSWORD_MANAGEMENT_ENABLED=false`,
frontend rebuilt with `NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED=false`. A user created while ON (still
`must_change_password=true` in the DB) logs in → `/dashboard`, no redirect, normal nav without "Change password";
`/auth/me` → `must_change_password:false`; `/v1/announcements` 200; `POST /auth/change-password` 404;
`POST /admin/users/{id}/reset-password` 404; the password page shows "Password management is not available";
no Reset password button; admin create with a 9-char password still 201 (legacy rule) and the user is not flagged;
the flagged row is unchanged.

### 15.4 Git diff classification
| Class | Files |
|---|---|
| **Pre-existing owner changes (not touched by CA-03)** | `CLAUDE.md` (+7), `backend/scripts/reset_password.py` (+131/−23) — same stats as at session start; untracked `.claude/`, `docker-compose.override.yml`, `frontend/AGENTS.md`, `docs/mock-interview/PHASE_7/8/9_MASTER_HANDOFF.md` |
| **Owner docs updated by CA-03 (untracked, pre-existing)** | `docs/PROJECT_STATE.md`, `docs/ROADMAP.md`, `docs/KNOWN_ISSUES.md`, `docs/SESSION_HANDOFF_CA-03.md` |
| **CA-03 modified (tracked)** | `README.md`; `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/models/identity.py`, `backend/app/routers/{admin,auth,recruiters,tenants}.py`, `backend/app/schemas/{__init__,identity}.py`; `deploy/{check_compose_prod.py,compose.prod.yml,prod.env.example}`; `frontend/src/app/dashboard/{audit,users}/page.tsx`, `frontend/src/components/AppShell.tsx`, `frontend/src/components/admin/BulkImportPanel.tsx`, `frontend/src/lib/auth.tsx` |
| **CA-03 new (untracked)** | `backend/alembic/versions/b8d4f6a2c1e3_users_password_management.py`, `backend/tests/test_password_management.py`, `frontend/src/app/dashboard/account/password/page.tsx`, `frontend/src/components/account/{ChangePasswordPanel.tsx,accountApi.ts,passwordPolicy.ts}`, `frontend/src/components/admin/ResetPasswordDialog.tsx`, `frontend/tests/unit/passwordManagement.test.mjs` |
`frontend/.next/` (build output) is git-ignored.

### 15.5 Verification matrix
| Property | Evidence |
|---|---|
| Flags default OFF | `config.py` default `False`; deploy template `:-false`; frontend helper true only for `"true"`; Workflow E |
| Token invalidation | unit tests (`test_token_version_mismatch_rejected`, old access token 401 after change/reset); browser B6c/C5b |
| Refresh-session revocation | tests (old refresh token 401, live-row counts); browser DB counts (B6a = 0, C5a = 1) |
| Tenant isolation | `test_admin_reset_cross_institute_404_and_no_change`; browser D0–D4 |
| Audit-log safety | `test_*_audit_has_no_secret`, `test_admin_reset_success`; browser AU1–AU2 |

### 15.6 Environment notes
Docker Desktop was not running at the start of this pass; it was started locally to host the throwaway container and
was left running. The disposable container was stopped (auto-removed). All verification servers were stopped.

---

## 16. Security correction: concurrent refresh vs password change / admin reset (2026-11-29)
Owner request "CA-03 — FINAL SECURITY CORRECTION AND REPORT RECONCILIATION", after the read-only review (§15 era)
found that refresh-token rotation did not serialize with a password change or admin reset for the same user.

### 16.1 The race (before the fix)
1. **Change/reset first, refresh waiting:** a refresh that had already looked up its (still valid) refresh token
   could finish after the change/reset committed and mint a successor in the revoked family — a session surviving
   the change. Its access token would fail the version check, but the successor refresh token could mint a
   current-version access token on the next refresh.
2. **Refresh first, then a reset before the access token was minted:** `refresh` re-read the user after the rotation
   commit, so a reset committing in between handed the new access token the *new* `token_version` (valid ≈ 24 h).
3. **Change vs reset:** change-password committed and only then issued the caller's new refresh token in a separate
   transaction; a reset in between could be followed by a fresh, unrevoked session for the changer.

### 16.2 The fix (narrow; existing per-user row-lock convention)
- `backend/app/core/security.py`
  - New `lock_user_row(db, user_id)`: `SELECT … FROM users WHERE id = :id FOR NO KEY UPDATE` with
    `populate_existing` (fresh values replace stale session copies). Same per-user `users`-row lock approach as
    Phase 9 placement and mock-interview session creation. `NO KEY UPDATE` conflicts with itself, `FOR UPDATE` and
    row updates, but not with the `KEY SHARE` locks that inserts referencing the user take (audit rows etc.), so no
    unrelated writer is blocked. Other users' rows are never locked. No-op on SQLite.
  - New `rotate_refresh_session(db, raw, user_agent) -> (user, new_raw, token_version)`: looks up the token, takes
    `lock_user_row`, **re-reads the token row**, then applies the existing rules (revoked → reuse → family revoked →
    401; expired / inactive → 401) and rotates. Returns the `token_version` read under the lock.
    `rotate_refresh_token` is kept as a backward-compatible wrapper `(user, new_raw)`.
- `backend/app/routers/auth.py`
  - `refresh` mints the access token from the version returned by `rotate_refresh_session` (never a later re-read).
  - `change_password`: policy check and the new bcrypt hash first (no DB state), then `lock_user_row`; re-checks
    active flag and that `token_version` still equals the version the caller authenticated with (else **401**),
    verifies the current password and same-password rule against the hash read under the lock; then new hash,
    flags, `token_version+1`, revoke all refresh tokens, audit row **and the caller's new refresh token in one
    commit** (`issue_refresh_token` commits); the access token is minted from the version written under the lock.
- `backend/app/routers/admin.py` — `reset_user_password`: temporary password hashed first, then `lock_user_row` on
  the target; re-checks institute (404) and pending sign-up (409) on the locked row before changing anything.
- Lock order is always `users` row → `refresh_tokens` rows, in all three paths (no deadlock cycle).
- Behaviour visible to clients is unchanged except: a change whose access token was invalidated by a concurrent
  reset/change now gets 401 instead of succeeding. With the flag off, only refresh takes the (uncontended) lock.

### 16.3 New tests
- `backend/tests/test_password_session_race.py` (SQLite, 7 tests). Deterministic interleavings: the request under
  test is paused exactly before `lock_user_row` with `threading.Event`s (no sleeps), the competing operation runs to
  completion, then the request is released. Covers: refresh-first → change revokes the rotated session; change-first
  → waiting refresh 401, no successor; refresh-first → reset revokes it; reset-first → waiting refresh 401;
  access token minted from the locked version (reset between rotation and minting); change refused (401) when a
  reset moved the version after authentication; `lock_user_row` returns fresh values.
  - **Mutation check:** removing the post-lock re-read made the 2 "change/reset first" tests fail; minting from a
    re-read user made the locked-version test fail. Both files restored byte-identical (SHA-256 checked).
- `backend/tests_pg_api/test_password_session_lock_pg.py` (opt-in, real PostgreSQL, 4 tests; existing Phase 9 lock
  test pattern). A second connection holds `FOR UPDATE` on the student's row; requests in threads must be seen
  **blocked on a lock in `pg_stat_activity`** (state condition, not timing): refresh blocks and is refused after a
  committed change; refresh + change queued on the lock → only the changer's session survives; refresh + admin
  reset queued → no session survives; another student's refresh is not blocked by the lock.

### 16.4 Test results after the fix
| Command | Result |
|---|---|
| `backend`: `.venv/Scripts/python -m pytest tests/test_password_session_race.py -p no:cacheprovider -rfE -x` | exit 0 — **7 passed** |
| same file with the re-check removed (mutation 1) | exit 1 — 2 failed, 5 passed (expected) |
| same file with re-read version minting (mutation 2) | exit 1 — 1 failed, 6 passed (expected) |
| disposable PostgreSQL 16.16 prepared with `scripts/ci/pg_suite_setup.sh` (`PG_DISPOSABLE=yes`, 63 migrations, NOBYPASSRLS `app_user`, `EXPECT_SYSID` guard) | exit 0 |
| `RLS_TEST_DATABASE_URL=… EXPECT_SYSID=… pytest tests_pg_api/test_password_session_lock_pg.py --confcutdir=tests_pg_api` | exit 0 — **4 passed** |
| `pytest tests_pg_api --confcutdir=tests_pg_api -rfEs` (whole opt-in API suite on Postgres) | exit 0 — **247 passed, 2 skipped** (`test_core_flows.py:532/547`: `RQ_TEST_REDIS_URL` not set — no isolated Redis) |
| `pytest tests/test_rls_postgres.py tests/test_mock_interview_rls_postgres.py tests/test_mock_interview_coding_rls_postgres.py tests/test_mock_interview_batch2_rls_postgres.py tests/test_placement_phase9_rls_postgres.py tests/test_placement_management_rls_postgres.py` (with `RLS_TEST_DATABASE_URL`) | exit 0 — **34 passed** (the 34 that skip in the default SQLite run) |
| full backend suite `.venv/Scripts/python -m pytest -p no:cacheprovider -rfEs` (SQLite; includes `test_auth`, `test_auth_refresh`, `test_csrf`, `test_rate_limit`, `test_password_management`, `test_password_session_race`, `test_student_approval`, `test_rbac`, isolation, versioning) | **878 passed, 0 failed, 34 skipped**, exit 0, 1:00:57 (871 earlier + 7 new race tests). All 34 skips are the opt-in Postgres RLS tests (`RLS_TEST_DATABASE_URL` unset); they were run separately on the disposable Postgres: 34 passed |
| `frontend`: `npx tsc --noEmit` | exit 0 |
| `frontend`: `npm run lint` | exit 0 — 0 errors, 2 pre-existing warnings (`e2e/smoke.spec.ts`) |
| `frontend`: `npm run test:unit` | exit 0 — 230 tests, 230 pass, 0 fail |
The background wrapper of the Postgres run reported exit 1 only because of a malformed trailing `tail -2` in my
shell command; both pytest invocations recorded `exit=0` and contain no FAILED/ERROR lines.
**Still NOT RUN:** the repository's Playwright `frontend/e2e/smoke.spec.ts`; the two Redis-queue tests (skipped).
Browser workflows A–E (§15.3) were not repeated after this server-side change.

### 16.5 File inventory (from `git diff --numstat` / `git status --untracked-files=all`, after the fix)
- **Tracked modified: 20** = **18 CA-03** + **2 pre-existing owner** (`CLAUDE.md` +7/−0,
  `backend/scripts/reset_password.py` +108/−23 — unchanged since session start).
  CA-03 (18): `README.md`; `backend/app/core/config.py`, `backend/app/core/security.py`,
  `backend/app/models/identity.py`, `backend/app/routers/admin.py`, `backend/app/routers/auth.py`,
  `backend/app/routers/recruiters.py`, `backend/app/routers/tenants.py`, `backend/app/schemas/__init__.py`,
  `backend/app/schemas/identity.py`; `deploy/check_compose_prod.py`, `deploy/compose.prod.yml`,
  `deploy/prod.env.example`; `frontend/src/app/dashboard/audit/page.tsx`, `frontend/src/app/dashboard/users/page.tsx`,
  `frontend/src/components/AppShell.tsx`, `frontend/src/components/admin/BulkImportPanel.tsx`, `frontend/src/lib/auth.tsx`.
  (The earlier review text said "16 modified tracked files" but listed 18 CA-03 paths; **18 is correct**.)
- **Untracked: 20 files** (19 outside `.claude/` + 1 in `.claude/skills/`) =
  - **10 new CA-03 files:** `backend/alembic/versions/b8d4f6a2c1e3_users_password_management.py`,
    `backend/tests/test_password_management.py`, `backend/tests/test_password_session_race.py`,
    `backend/tests_pg_api/test_password_session_lock_pg.py`, `frontend/src/app/dashboard/account/password/page.tsx`,
    `frontend/src/components/account/ChangePasswordPanel.tsx`, `frontend/src/components/account/accountApi.ts`,
    `frontend/src/components/account/passwordPolicy.ts`, `frontend/src/components/admin/ResetPasswordDialog.tsx`,
    `frontend/tests/unit/passwordManagement.test.mjs`;
  - **4 pre-existing owner docs updated by CA-03:** `docs/PROJECT_STATE.md`, `docs/ROADMAP.md`,
    `docs/KNOWN_ISSUES.md`, `docs/SESSION_HANDOFF_CA-03.md`;
  - **6 pre-existing owner files untouched:** `docker-compose.override.yml`, `frontend/AGENTS.md`,
    `docs/mock-interview/PHASE_7_MASTER_HANDOFF.md`, `…PHASE_8…`, `…PHASE_9…`,
    `.claude/skills/phase-wise-development/SKILL.md`.
- Staged: 0. Nothing committed, pushed, merged or deployed.

### 16.6 Residual concern (RESOLVED in §17)
**Login vs concurrent reset:** `POST /auth/login` reads the user and issues a refresh token without the user-row lock.
A login with the *old* password that verifies just before an admin reset commits, but inserts its refresh token
after the reset's revocation, would keep a session. It needs the old password and exact timing (low severity).
The same `lock_user_row` + re-check in `login` would close it; left for an owner decision.

## 17. Security correction: concurrent login vs admin reset / password change (2026-11-29)

### 17.1 Fix (`backend/app/routers/auth.py`, `login` only)
bcrypt still runs **outside** the lock. After a successful verify, login takes `lock_user_row` (same users-row lock,
same order as refresh / change / reset) and re-checks that the stored hash is still the one just verified and the
account is still active. If a reset or change committed meanwhile, it rolls back and returns the **same generic 401**
("Incorrect email or password"), creating no session. The access token is minted from the `token_version` read under
the lock; `issue_refresh_token`'s commit releases the lock. The now-unused `access_token_for` import was removed from
`auth.py` (the helper itself is unchanged and still used by `tenants.py` / `recruiters.py`). No API, schema, flag or
migration change. `backend/scripts/reset_password.py` untouched.

### 17.2 New tests
- `backend/tests/test_password_session_race.py` (+4, now 11): reset-first → waiting login 401, no session, temp
  password works; login-first → reset revokes the login's access + refresh token; change-first → waiting login with
  the old password 401; waiting login with an unchanged password succeeds (no false refusal).
- `backend/tests_pg_api/test_password_session_lock_pg.py` (+1, now 5): login blocks on the real Postgres row lock
  (detected via `pg_stat_activity`), holder commits a hash change → login 401, no live session.

### 17.3 Targeted regression results (full suites were NOT re-run for this change)
Run from `backend/`, one pytest at a time; output in the session scratchpad.

| Command | Exit | Result |
|---|---|---|
| `.venv/Scripts/python -m pytest -p no:cacheprovider -rfEs tests/test_password_session_race.py` | 0 | 11 passed |
| Mutation: hash re-check removed, `-k login` | 1 (expected) | 2 failed (reset-first, change-first), 2 passed; `auth.py` restored, SHA-256 identical |
| `.venv/Scripts/python -m pytest -p no:cacheprovider -rfEs tests/test_password_management.py tests/test_auth.py tests/test_auth_refresh.py tests/test_password_session_race.py "tests/test_rls.py::test_get_current_user_sets_guc" tests/test_rbac.py tests/test_tenant_isolation.py tests/test_users_tenant_isolation.py tests/test_tenant_signup.py` | 0 | 85 passed, 0 failed, 0 skipped |
| `.venv/Scripts/python -m pytest tests_pg_api/test_password_session_lock_pg.py --confcutdir=tests_pg_api -p no:cacheprovider -rfEs` (disposable `postgres:16@sha256:63e83b5a…`, prepared by `scripts/ci/pg_suite_setup.sh`; container removed afterwards) | 0 | 5 passed |

**Earlier evidence (before this login change, not re-run):** full SQLite backend suite 878 passed / 0 failed /
34 skipped (§16.4); `tests_pg_api` 247 passed / 2 skipped (Redis); Postgres RLS 34 passed; frontend tsc 0 / lint 0
errors / unit 230/230 (no frontend change since). Not run: Playwright `e2e/smoke.spec.ts`, the 2 Redis queue tests,
browser workflows after §16/§17 (no frontend change).

### 17.4 Inventory
Unchanged counts from §16.5 (`auth.py` and both race test files were already in the CA-03 set): 20 tracked modified
(18 CA-03 + 2 owner), 20 untracked (10 CA-03 + 4 updated owner docs + 6 untouched owner files), 0 staged.

## 18. Official closure (2026-11-29)

### 18.1 Decision
**CA-03 — CLOSED (Owner Accepted with Documented Limitations).** Closed by the project owner on 2026-11-29.
- **Accepted as implemented:** CA-03.1 self-service password change, CA-03.2 admin password reset, CA-03.3 temporary
  password and forced change, CA-03.4 password policy (12 characters .. 72 UTF-8 bytes, rejected not truncated),
  CA-03.5 session invalidation (`users.token_version` / `tv` claim), CA-03.6 password audit events (no secrets), with
  their CA-03.10 automated tests.
- **DEFERRED:** CA-03.7 Account Lockout Improvements; CA-03.8 Forgot Password via Email (pending an email provider);
  CA-03.9 Active Session Management / Logout Everywhere.
- Not every possible password-management feature is implemented; see §13 and `docs/KNOWN_ISSUES.md`.

### 18.2 Implementation summary
Backend and frontend behind `PASSWORD_MANAGEMENT_ENABLED` / `NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED` (both default
off); additive migration `b8d4f6a2c1e3` (three `users` columns). Existing passwords keep working; existing users are
not forced to change; admin-created and bulk-imported users are (flag on). Details: §10–§14.

### 18.3 Final security fixes
- §16: refresh-token rotation serializes with password change / admin reset on the `users` row lock
  (`lock_user_row`, `SELECT … FOR NO KEY UPDATE`) and re-checks token and session version after the lock.
- §17: login takes the same lock after bcrypt and re-checks that the verified hash is still current (generic 401,
  no session otherwise).

### 18.4 Test evidence — chronology (do not read earlier results as post-fix runs)
| When | Check | Result |
|---|---|---|
| Before the §16 refresh fix | Browser workflows A–D (flags ON) | 40/40 passed |
| Before the §16 refresh fix | Browser workflow E (flags OFF) | 12/12 passed |
| Before the §16 refresh fix | Alembic upgrade → downgrade → re-upgrade, disposable PostgreSQL 16 | passed |
| After §16, **before** the §17 login fix | Full SQLite backend suite | 878 passed, 0 failed, 34 skipped |
| After §16, **before** §17 | Full PostgreSQL API suite (`tests_pg_api`) | 247 passed, 2 skipped (Redis) |
| After §16, **before** §17 | PostgreSQL RLS suite | 34 passed |
| After §16 (no frontend change since) | Frontend unit / TypeScript / lint | 230 passed / passed / 0 errors, 2 existing warnings |
| **After** the §17 login fix | Targeted backend regression (auth, refresh, password, race, GUC, RBAC, tenant isolation) | 85 passed, 0 failed |
| **After** §17 | SQLite concurrency tests (`test_password_session_race.py`) | 11 passed |
| **After** §17 | PostgreSQL concurrency lock tests (`test_password_session_lock_pg.py`) | 5 passed |

### 18.5 Verification limitations (accepted by the owner for closure; keep documented)
- The full backend suite was **not** rerun after the final login-vs-reset fix (§17).
- The full PostgreSQL API and RLS suites were **not** rerun after that fix.
- The repository's general Playwright smoke test (`frontend/e2e/smoke.spec.ts`) was not run.
- Two Redis queue tests were skipped (`RQ_TEST_REDIS_URL` not set).
- Browser workflows were not repeated after the final backend-only concurrency fixes.

### 18.6 Git state
Branch `feature/ca-03-account-password` (from `origin/main` `9a11af7`), local only — no upstream, not pushed, no PR,
not merged, not deployed. Implementation commits (unchanged): `8155947` feat(auth) backend, `ffaf9c7` test(auth),
`3b78b4b` feat(frontend), `a5fb4fc` docs; closure: one documentation-only commit `docs: close CA-03 with verification
evidence`. Owner files remain uncommitted and untouched: `CLAUDE.md` edit, `backend/scripts/reset_password.py`,
`.claude/`, `docker-compose.override.yml`, `frontend/AGENTS.md`, `docs/mock-interview/PHASE_7/8/9_MASTER_HANDOFF.md`.
Release (push, PR, merge, flag enablement per environment, migration on real databases) needs separate owner approval.

### 18.7 Next phase
**CA-04 — Institute Administration & Academic Structure: PLANNED — NOT STARTED.** It starts only with explicit owner
authorization in a new session.
