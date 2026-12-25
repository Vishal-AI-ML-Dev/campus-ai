# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository. It is the entry point:
rules and pointers only. Details belong in the linked documents.

## Project and status
CampusAI is a multi-tenant campus platform (one institute = one tenant): `backend/` (FastAPI, SQLAlchemy 2, Alembic, Postgres RLS),
`ai-worker/` (separate FastAPI service: LangChain/LangGraph, Groq|Gemini, Qdrant), `frontend/` (Next.js 16).

**Status 2026-12-25** (always check `docs/PROJECT_STATE.md` for newer facts): staging is usable, **not production-ready**; no production
environment is recorded. Confirmed by the owner on staging: login, logout, migrations current. **Not verified there:** other signed-in
workflows, two-institute isolation, Storage, live AI on this build, and which feature flags are on.

## What to read
**Every task:** this file → `docs/PROJECT_STATE.md` → the module's entry in `docs/MODULES.md`.

| Before you change | Read |
|---|---|
| Backend | `docs/ARCHITECTURE.md`, `docs/MODULES.md`, `docs/SECURITY.md` |
| Frontend | `frontend/AGENTS.md`, `docs/MODULES.md`, `frontend/src/lib/routeAccess.ts` (route access rules) |
| AI worker or any AI feature | `docs/ARCHITECTURE.md`, `docs/MODULES.md`, `docs/mock-interview/runbooks/ai-governance.md`, `…/privacy-observability.md` |
| Database | `docs/DATABASE.md`, `docs/SECURITY.md`, `docs/DECISIONS.md` |
| Release or migration on a host | `deploy/README.md`, `docs/PROJECT_STATE.md`, `docs/KNOWN_ISSUES.md` |
| Mock interviews | `docs/mock-interview/API.md` and the runbooks; its `PROJECT_STATE.md` is history (November/early December) |

**Current or history?** `SESSION_HANDOFF_*`, `CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md` and the mock-interview specs describe the day they were
written. If documents disagree, trust the code, then `PROJECT_STATE.md`; report the difference, do not silently choose.

## Hard rules
- Never commit to or push `main`: Vercel deploys every push to `main`. No commits, pushes, merges or deploys without explicit approval.
- Never read or print `.env` values (list key names only). Never connect to staging/production databases.
- Never run Alembic against anything but a throwaway local DB. Migrations are additive only.
- Don't change existing API responses, tables, columns or env vars. New features go behind a flag that defaults OFF.
- The repository is public: no secrets, connection strings, private hosts, personal paths or real personal data in any file.

**User changes.** Run `git status` and `git diff` first. Uncommitted and untracked files belong to the user: never overwrite, delete, stage or
"clean up" those outside the task. Never run `git reset --hard`, `git clean`, `git stash`, force-push or force-checkout. Stage files
explicitly, by name. Do not touch other worktrees, `docker-compose.override.yml` or `ai-worker/qdrant_data/`.

## Commands
```bash
docker compose up --build                                    # local stack only; its DB role is a superuser, so RLS is NOT enforced
cd backend   && uv sync --frozen && uv run uvicorn main:app --reload --port 8000
cd frontend  && npm ci && npm run dev                        # use localhost, not 127.0.0.1, for both (SameSite=Lax cookies)
cd backend   && uv run pytest tests/test_health.py -k readiness   # one file / matching tests
cd backend   && uv run alembic heads                         # migration head; needs no database
cd frontend  && npx tsc --noEmit && npm run lint && npm run test:unit && npm run build
cd frontend  && node --test tests/unit/classroom.test.mjs    # one unit file
cd ai-worker && uv run pytest --ignore=tests/test_face_qdrant_server.py --ignore=tests/test_face_tenant_filter.py  # those two need Qdrant
python scripts/sync_observability.py [--check]               # after editing packages/campus_obs/
```
CI (`.github/workflows/ci.yml`) runs the test, lint, build and sync checks, plus the Postgres suites, compose policy, image builds and gitleaks.

## Testing and evidence
- Backend: `cd backend && .venv/Scripts/python -m pytest` (SQLite, offline; the full suite took about 7 min when last recorded).
  All runs share `%TEMP%\campus_ai_test.db`, so **never run two at once**.
- Postgres suites (`tests_pg_api/`, `test_rls_postgres.py` and the other `*_rls_postgres.py`) are opt-in and need a local throwaway Postgres:
  set it up with `scripts/ci/pg_suite_setup.sh` and run `tests_pg_api` with `--confcutdir=tests_pg_api`, as in `ci.yml`.
  SQLite has no RLS, so a tenancy change needs these suites.
- Playwright (`frontend/e2e/`) needs a running stack and is not in CI.
- Write test output to the session scratchpad, never to a drive root.
- **Keep five facts apart:** implemented, covered by tests, verified on staging, on by default, on in staging. One never proves another.
  Say what was run, on which commit, with the result. Skipped or not run is not passed. Label unknowns "not verified".

## Architecture in short
- **Request path:** browser → `frontend/src/lib/api.ts` (cookie auth, adds `/v1`, one refresh-and-retry on 401) → on staging,
  `frontend/src/proxy.ts` rewrites `/v1/*` to the backend and adds the gate header → `backend/main.py` middleware → router → service.
- **AI path:** router → `ai_client` with `ai_governance` checks → worker (`X-Worker-Token`) → `ai-worker/llm.py`.
  The worker is stateless; the backend owns all persistence.
- **Jobs:** `jobs.py` uses Redis/RQ when `REDIS_URL` is set, otherwise in-process tasks that are lost on restart (staging has no Redis).
- `observability.py`, `errors.py` and `metrics.py` in backend and worker are copies: edit `packages/campus_obs/`, then sync.

## Institute isolation (invariants)
- **Two layers, keep both:** every query filters by `tenant_id`, and Postgres RLS checks it again.
- `get_current_user` puts the caller's tenant on the session (`set_current_tenant`), and an `after_begin` listener in `app/core/db.py`
  re-applies it to every transaction, because commits can switch pooled connections.
- Code that opens its own `SessionLocal()` (jobs, streaming) must call `set_current_tenant` itself.
- Tenant-scoped routers use `dependencies=[Depends(apply_tenant_guc)]`; objects outside the caller's tenant or ownership return 404.
- `users` does not get RLS protection (login runs before the tenant is known): look users up by id only through `get_scoped_user`.
- New tenant tables: `tenant_id` FK + `ENABLE/FORCE ROW LEVEL SECURITY` + `tenant_isolation` policy (copy
  `a1b2c3d4e5f7_mentor_conversations_and_messages.py`). Types must also work on SQLite.
  `tests/test_rls_catalog_ca01.py` fails for unreviewed tables; exceptions are listed in `docs/DATABASE.md`.
- The runtime role (`app_user`) must never be a superuser, bypass RLS or own tables.

## Migrations and releases
- Migrations are **not** run at startup. They run **before** the code is deployed; code ahead of its migrations can break login
  (it did on 2026-12-24), and `/health/ready` then returns 503.
- Hosted steps are run by the owner, one by one, following `deploy/README.md`: verified backup, rehearsal on a local copy, migrate once as
  `campus_owner`, check, then deploy. `postgres` is for backups, `app_user` only for the running app.
- Never downgrade a hosted database and never retry a failed migration automatically. Fix forward.
- Restoring into a hosted project has never been tested. Do not present it as a working plan.
- New backend settings must also be registered in the `deploy/` files; `tests/test_deploy_policy.py` fails otherwise.

## AI governance and consent
- Every LLM call goes through `ai_governance` (kill switches, limits, ledger); never add an ungoverned AI path.
  `AI_GOVERNANCE_ENABLED` is off in code and **required in production**, with the platform daily limits; the worker also needs
  `LLM_TIMEOUT_SECONDS` and `LLM_MAX_RETRIES` there.
- `AI_CONSENT_REQUIRED`: mentor, resume, ATS and proof scoring need recorded consent. Mock interviews ask for consent per session.
- The mentor receives only teacher-verified skills and projects. AI scores are advice; a teacher decides.
- Interview LLM calls must never reach Langfuse/LangSmith/Sentry AI integrations. Never log prompts, answers or student content.
- Never invent AI prices (`AI_PRICE_TABLE` empty = cost not configured). Budget is zero: no paid fallback.
- `FACE_ENABLED` stays off; the worker refuses to start with it in production.

## Feature flags
- Most newer features have a backend flag plus a `…_TENANT_IDS` allow-list (**empty = no institute**; routes return 404) and a matching
  `NEXT_PUBLIC_…` flag that is fixed at build time. Flags per module: `docs/MODULES.md`.
- **One exception:** with `AI_MOCK_INTERVIEW_ENABLED` on, an empty `AI_MOCK_INTERVIEW_TENANT_IDS` means **all institutes**.
  Preserve this exception when configuring or changing feature flags; to limit the feature, fill in the list before switching it on.
- **ON by default (approved safety gates):** `TENANT_ACTIVE_ENFORCEMENT_ENABLED` (deactivated institute: no new sign-ins; existing sessions
  end 30 min after `tenants.deactivated_at`), `AI_CONSENT_REQUIRED`, `AI_CIRCUIT_ENABLED`.
- Never guess which flags are on in staging.

## Conventions
- Routers: `backend/app/routers/<feature>.py`, added once to `FEATURE_ROUTERS` in `backend/main.py` (mounted at `/v1` and unversioned).
- The backend calls the worker through `ai_client._worker_request`.
- Frontend: pages in `src/app/dashboard/<feature>/page.tsx`, panels and API helpers in `src/components/<feature>/`; use `useApiResource`
  and `components/ui/states.tsx`. Every new dashboard page needs an entry in `src/lib/routeAccess.ts`, or it is refused and a unit test fails.

## Owner decisions that limit changes
More in `docs/DECISIONS.md`.
- **Attendance:** a teacher may mark/read/correct every section of their OWN institute (`require_attendance_section`);
  assignments, results and rosters stay limited to assigned sections.
- **Reviewed onboarding** (`INSTITUTE_REVIEW_ENABLED`, off; runtime, no build flag): closes public signup; a CampusAI operator decides on
  `/dashboard/platform`. Operators exist only through `backend/scripts/platform_operator.py` (owner role); the app role can never write
  `platform_operators`. Create an operator BEFORE switching the flag on.
- **Smart Timetable** (all flags off): one-date substitutes in `lecture_adjustments`. Never edit `timetable_entries` or faculty assignments from
  this feature; no Admin/TPO approval step; no ranking policy without an owner decision (everyone eligible and free is asked, first to accept wins).
- **Coding round:** review-only, no code is ever executed and AI feedback is never a score. Hidden tests/reference solutions never go in this
  repo (`backend/app/coding_bank/` is public material only); they live in a separate private test-pack repository.
  `AI_MOCK_INTERVIEW_CODING_ALLOW_DRAFT_PROBLEMS` is for development only.
- **`code-runner/`** is not connected to the backend. Its hostile fixtures (`code-runner/tests/escape/`) run ONLY on a host that passes
  `sandbox.self_check` (pinned gVisor); never on plain Docker or a dev machine. `code-runner/runner/packformat.py` must stay byte-identical
  to the test-pack repository's `tools/packformat.py`.

## End of session
1. Re-check `git status` and `git diff --check`; confirm that only intended files changed.
2. Update what your change made untrue, and only with approval to edit it: `docs/PROJECT_STATE.md` (facts, evidence), `docs/KNOWN_ISSUES.md` (opened or
   resolved), `docs/MODULES.md` (routes, tables, flags, tests), `docs/DATABASE.md` (migrations, policies), `docs/SECURITY.md` (controls),
   `docs/DECISIONS.md` (new owner decision, with date and source), `docs/ARCHITECTURE.md` (parts or flows).
3. Mark staging facts only from evidence the owner supplied, with the date. Move old facts to history; do not delete them.
4. Report what was done, tested, not tested and still open. Do not commit or push unless asked.
