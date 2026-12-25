# Campus AI - deployment notes (Phase 7)

Status: the files in this folder are **templates** for a self-hosted Compose
deployment, and that deployment has not been run. Separately, a **public
free-tier staging demo** exists on hosted services (see below). A production
host, domain, proxy topology and cookie policy are **not decided**; no value
below is a guess at them.

**Releasing or recovering?** Go to
[Release / migration runbook](#release--migration-runbook-each-step-needs-explicit-approval) and
[Recovery and forward fix](#recovery-and-forward-fix). This file is the only current
release procedure. Dated measurements below are historical: they were true on
their date and were not repeated since, unless the text says so.

| File | Purpose |
|---|---|
| `compose.prod.yml` | Production/staging Compose template: prebuilt digest-pinned images, read-only containers, all caps dropped, owner DB role only in the one-off `migrate` job, no data services, ai-worker unpublished. |
| `prod.env.example` | Key names only. Real values go in the host secret store. Comments on their own lines (see the file header). |
| `check_compose_prod.py` | Policy check over the resolved config (use a **synthetic** env file). The dev `docker-compose.yml` fails it by design. |

`../docker-compose.yml` is the **local dev stack only** (superuser DB, dev
secrets, `ENVIRONMENT=development`). Never deploy it.

## Free-tier public staging: known limitations

Staging uses free plans: Vercel (frontend), Render web services (backend and
ai-worker), Supabase (Postgres + Storage), and Qdrant Cloud, with synthetic
data only. Since 2026-11-17 the production frontend URL is **public** (Vercel
Deployment Protection set to Standard Protection). The backend still answers
only requests carrying the staging-gate header, which the frontend's `/v1`
proxy adds server-side, and the ai-worker still requires its token.

Where each item below was checked:

- **On the hosted services (2026-11-16 and 2026-11-17):**
  - Production mode: `/docs`, `/openapi.json` and `/metrics` return 404.
  - Backend gate: 403 without the gate header.
  - Worker token: 401 without it, or with a wrong one.
  - Public frontend and its `/v1` proxy.
  - AI proof-scoring of one synthetic skill claim, run in-process.
  - One mentor question.
  - One résumé generation and PDF upload.
  - The Storage deletion diagnostic.
  - Face routes disabled.
  - The RLS and role-permission checks.
- **Locally only (2026-11-16):** the memory figures and the 170 s
  cold-start timing at 0.1 CPU.
  These were measured on images built from commit `f6de3d5`, with each
  container capped at 512 MB RAM and the ai-worker also capped at 0.1 CPU.
  They have not been measured on Render.

- **`ENVIRONMENT=production` on staging.** The setting accepts only
  `development`, `test` or `production`. Staging runs as `production` so the
  startup secret checks, the closed `/docs` and `/metrics`, and Secure cookies
  all apply.
- **No Redis and no separate job worker.** Render does not offer background
  workers on its free plan. With `REDIS_URL` unset, AI proof-scoring runs
  in-process as FastAPI `BackgroundTasks` (see `backend/jobs.py`).
  - **Limitation:** a job is lost if the API instance restarts, redeploys or
    goes to sleep while the job is running. The claim then stays `pending`
    with no `ai_score`. Nothing retries it. A teacher still reviews and
    decides every claim, so the score is advisory only.
  - Rate-limit counters are kept in memory, per instance, and reset on
    restart.
- **The ai-worker is a public Render URL protected only by its token.**
  Private networking is not available on the free plan.
  - Every path except `/` and `/health` returns 401 without the correct
    `X-Worker-Token`.
  - In production, the worker refuses to start if the token is shorter than
    32 characters.
- **Mentor cold start.** Free Render services sleep after 15 minutes idle.
  After a wake, the first mentor request downloads and loads the embedding
  model. On Render (2026-11-17) the first question took about 49 s
  server-side and succeeded, close to the backend's 60 s worker timeout. In
  the local test at 0.1 CPU it took about 170 s. So the first mentor question
  after a wake may fail; timing varies after each wake. Later requests took
  about 1 s locally. To warm the worker up, send one mentor question and retry
  after about 3 minutes if it fails.
- **Memory measured locally at 512 MB:**
  - backend: about 120 MiB
  - ai-worker: about 85 MiB idle and about 305 MiB peak during mentor
    retrieval
  - Not measured yet: LLM scoring with a real key, and resume/ATS.
- **Deleted files stay downloadable until each issued link expires.** Supabase
  serves signed downloads through Cloudflare's cache. In the 2026-11-17
  diagnostic, a file deleted from Storage was still served from that cache
  through a link issued before the delete, until the link expired. After
  expiry the link returned 400 (`InvalidJWT`, the expiry check). A new link
  for the deleted path was refused. So the window lasts as long as the link
  does: 10 minutes by default and up to 24 hours (`backend/storage.py`).
  Shortening it would need a code change.
- **Face attendance is disabled and UNTESTED.** The Render ai-worker runs
  with `FACE_ENABLED=false`. Verified on 2026-11-17 with requests that cannot
  reach the face handlers: `/face/match`, `/face/enroll` and `/face/embed`
  return 503 ("Face attendance is disabled on this deployment.") before any
  model loads. Qdrant held only `career_kb` before and after the check; no
  face collection exists. The InsightFace model, its licence terms and its
  real behaviour have not been verified. Its memory use at 512 MB is unknown,
  and loading it may crash the worker. Keep it disabled.
- **Tables without forced RLS (historical count).** On 2026-11-17, at migration head
  `f0a1b2c3d4e5` (staging is now at `a7c9e1f3b5d8`, with more tables), 31 of the 39 tables in `public` had RLS enabled and forced.
  The other 8 did not:
  - With a `tenant_id` column: `feedback`, `leads`, `users`,
    `tenant_invites` and `refresh_tokens` (the last has RLS enabled with one
    policy, but not forced).
  - Without one: `tenants`, `alembic_version` and `face_enrollments` (keyed
    by `student_id`).

  `app_user` can read all 8. It can also insert, update and delete in all of
  them except `alembic_version`, where it can only read. On these tables
  isolation therefore depends on the application code filtering by tenant,
  not on the database.
- **Restricted-role permissions observed (2026-11-17, read-only checks).**
  - All 39 tables are owned by `campus_owner` (not superuser, not
    `BYPASSRLS`).
  - `app_user` (not superuser, not `BYPASSRLS`) has `SELECT` on all 39
    tables, `INSERT`/`UPDATE`/`DELETE` on 38, `TRUNCATE` on none, and no
    `CREATE` on schema `public`.
  - Supabase's API roles (`anon`, `authenticated`, `service_role`) have
    `USAGE` on schema `public` but **no table privileges** on any of the 39
    tables. There are no `PUBLIC` table grants. None of them, nor
    `authenticator`, is a member of `app_user` or `campus_owner`.
    `service_role` has `BYPASSRLS`, but that does not grant table
    privileges.
  - Supabase's admin role `postgres` is a member of both `app_user` and
    `campus_owner`. (Observed on this date. It does not mean `postgres` can run
    the migrations: see [Database roles](#database-roles-staging).)
  - **Supabase Data API: not disabled.** The REST endpoint is still
    reachable. During the check, every request (including the API root)
    returned 503 `PGRST002` (schema cache could not be loaded), so no table
    data was returned. This is a failure state, not a deliberate setting, and
    may change.
  - These are point-in-time observations. Re-run the privilege check after
    any migration or role change. It has **not** been re-run in full since the
    December 2026 migrations (see
    [the record](#staging-migration-record-december-2026)). The optional `REVOKE` in
    `backend/scripts/app_role.template.sql` has not been applied.

## Public endpoint exposure (production)

| Endpoint | Production | Notes |
|---|---|---|
| `/docs`, `/redoc`, `/openapi.json` (API + ai-worker) | **404** | Not registered when `ENVIRONMENT=production`. |
| `/metrics` (API + ai-worker) | **404** unless `METRICS_TOKEN` is set | Decided in AI Mock Interview Phase 7.9 (P7-D7): with a valid dedicated `METRICS_TOKEN` (>= 32 chars, different from every other secret) the endpoint is registered and requires `Authorization: Bearer <METRICS_TOKEN>` (constant-time compare, 401 otherwise; on the worker it is exempt from `X-Worker-Token`). Empty or invalid token = not registered, as before. See `docs/mock-interview/runbooks/metrics-access.md`. |
| `/health` | 200 `{"status":"healthy"}` | Liveness. Dependency-free; safe to expose. Use for container restarts. |
| `/health/ready` | 200/503 | Readiness: DB required, Redis optional. Reveals only status, latency and an exception class name. Keep it for platform health checks; restrict at the proxy if the platform allows private health checks. |
| `/db-check` | **404** | Not registered in production (Phase 7A decision); dev/test only. Use `/health/ready` for DB readiness. |
| `/`, `/version` | 200 | App name and API version only. |
| ai-worker `/`, `/health` | 200 | The only open worker paths in production. Everything else needs `X-Worker-Token`, compared in constant time. |

## Security headers

- **API:** `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Cache-Control: no-store`, a strict `default-src 'none'` CSP, COOP and
  Permissions-Policy on every response, including 403/404/429 responses.
  HSTS is sent only when `HSTS_MAX_AGE > 0`.
- **Frontend:** CSP built at image build time from `NEXT_PUBLIC_API_BASE_URL`
  plus `CSP_CONNECT_SRC_EXTRA`. The storage origin must be listed there, or
  signed-URL uploads are blocked. Other headers: `X-Frame-Options: SAMEORIGIN`,
  `nosniff`, `Referrer-Policy`, Permissions-Policy, COOP. HSTS only with
  `HSTS_MAX_AGE` set at build time.
- **HSTS rollout:** first confirm HTTPS-only on the final domain. Start with
  `HSTS_MAX_AGE=300`, then move to `31536000`. `includeSubDomains` and preload
  are separate decisions.

## Migration `f0a1b2c3d4e5`: invite tokens stored as SHA-256 digests (historical)

Already applied on staging. It is not the current head. Kept because code older than this
revision cannot run against the current schema.

- **Chain:** `e7f8a9b0c1d2` → `5e1f0a7b9c3d` (`resumes.file_path`, additive)
  → `f0a1b2c3d4e5` (invite token hashing).
- **What it changes:** renames `tenant_invites.token` and
  `recruiter_invites.token` to `token_hash`, and hashes every existing value
  in place. It adds a `CHECK` constraint for a 64-character hex digest, renames
  the indexes, and rebuilds the `invite_token_lookup` RLS policy to use
  `app.invite_token_hash`. Everything runs in one transaction.
- **Existing pending invites keep working:** the stored digest equals what the
  new code computes from the link the user already has. Verified on the
  isolated test cluster with synthetic rows, through the real API.
- **API contract is unchanged:** the create response still returns the token
  once, and accept still takes the raw token.
- **Code/schema coupling:** new code needs the new schema, and old code fails
  against it (column renamed). Deploy order: back up → migrate → roll out the
  new images. Pending invites cannot be accepted in the gap between those
  steps, so keep the gap short.
- **Verified (Phase 7A)** on the production image `prod-7a-rc1` against a disposable
  database. After a downgrade the OLD backend refuses a pending invite (400). After
  re-upgrading, the NEW backend accepts the same invite (200), with no double hash.
- **Downgrade (throwaway local databases only; never on a hosted database):** structural only. Values stay digests because hashing is
  irreversible, so invites still pending at downgrade time cannot be accepted
  by the old code and must be re-issued. Nothing is deleted. Upgrading again
  skips rows that are already digests (no double hash), so those invites work
  again. Prefer rolling forward.

## Database roles (staging)

| Role | What it is | Use it for | Do not use it for |
|---|---|---|---|
| `campus_owner` | Owns the application tables, types and schema `app`. Not superuser, not `BYPASSRLS` | Migrations (`MIGRATION_DATABASE_URL`) and any other change to application objects | Backups: forced RLS applies to it, so it cannot read every row |
| `postgres` | Supabase's administrative connection role. Has `BYPASSRLS`; does **not** own the application objects | Backups and read-only checks before and after a migration | Migrations: the December check found it lacks the ownership they need |
| `app_user` | Runtime role of the backend. Not superuser, not `BYPASSRLS`, owns nothing | `DATABASE_URL` | Migrations, backups |

- **Administrative access is not object ownership.** In November `postgres` was recorded as a member of `campus_owner`. In
  December the read-only check, connected as `postgres`, still reported that it did not meet the ownership requirements
  of the migrations. Both are recorded observations. The options of that membership were not recorded, so this document
  does not explain the difference. In practice: sign in as `campus_owner` itself to migrate, and do not rely on the membership.
- Older text and script comments in this repository say "owner role" for both jobs, or call `postgres` the owner. On
  staging, read "owner" as `campus_owner` for migrations and as `postgres` for backups.
- `campus_owner`'s default privileges give `app_user` access to tables it creates later (staging owner check,
  2026-12-24, run by the owner: ready, no problems). Tables created by another role would not get that access.
- `backend/scripts/app_role.template.sql` defaults to `owner_role=postgres`. Pass the role that really runs the
  migrations (`-v owner_role=campus_owner` where that role exists).
- `app_user` is for the running application only. Do not use it, or give it more rights, for the other two jobs.
- Do not transfer ownership to `postgres` or add grants to work around an ownership error. Check which role is connected.

## Release / migration runbook (each step needs explicit approval)

**Current migration head in the code: `a7c9e1f3b5d8`** (2026-12-25; `alembic heads` from `backend/` shows it without
a database connection). Always compare with the head of the commit being released, not with a revision copied from a document.

Two rules:

1. **Migrate and verify first, then deploy the code that needs it.** Migrations do not run at startup. On 2026-12-24
   code was live before its migrations, and login on staging returned 500 until they were applied.
2. **Never run `alembic downgrade` on a hosted database.** Fix forward. Downgrades are for throwaway local databases.

Vercel deploys on every push to `main`. Whether Render also deploys automatically is **not verified**. So treat a merge
to `main` as a deployment, and finish steps 1 to 5 before it.

1. **Target check:** confirm the project and environment, the connected role, the current revision (`alembic current`)
   and the list of pending migrations. Never point at the old compromised project.
2. **Review and rehearse:** read every pending migration for drops, data rewrites and separately committed stages.
   Run them on a **local** restored copy, and compare the existing data before and after.
3. **Backup:** take a fresh backup as `postgres` and record the file, its SHA-256 and its revision. Prove that it restores
   into a **separate** database before migrating. Never restore over a live database. See
   [backup and recovery](../docs/mock-interview/runbooks/backup-restore.md).
   - **Missing instruction:** this repository has no backup procedure verified against staging. The December backups came
     from a one-off tool that is not in the repository. Agree and rehearse the method before the next release.
4. **Migrate, once, as `campus_owner`:** `alembic upgrade head`, in a quiet period.
   - Self-hosted Compose template (never run against a hosted database):
     `docker compose ... --profile migrate run --rm migrate`.
   - On Supabase use a session connection, not the transaction pooler. The owner runs the command and enters the
     password at a hidden prompt. Never put it in a command line, a document or a chat.
   - **Missing instruction:** a lock timeout is advisable, so that a busy table stops the migration instead of blocking
     the application, but nothing in this repository sets one: not the Alembic setup, not the `migrate` job. A plain
     `alembic upgrade head` therefore uses whatever the database or role has configured, which is not verified. The one-off
     December script set a 10-second lock timeout on its own connection; that applied to that run only. Agree the
     method before the next release.
   - Stop at the first error. Do not retry automatically; see "Recovery and forward fix".
5. **Verify the database before deploying:**
   - the revision equals the head of the commit being released;
   - existing row counts are unchanged, apart from real use since the backup;
   - new tables belong to `campus_owner`, have forced RLS and a policy (or are reviewed exemptions), and `app_user` can use them;
   - `anon` and `authenticated` have no access to them.

   For a hosted database use the approved script in
   [MILESTONE_2_RELEASE.md](../docs/MILESTONE_2_RELEASE.md#owner-block-approved-staging-check-script-2026-12-24), and read
   the warning above it first. It does not check individual table grants.
6. **Deploy the code:** backend, then job worker (if there is one), then ai-worker, then frontend. `/health/ready` must
   return 200 with `migrations` state `current`. A 503 with state `behind` means step 4 did not reach this database.
7. **Smoke test:** `/health`, `/health/ready`, `/version` (shows the commit if `BUILD_COMMIT` is set), login and logout, one
   tenant-scoped read per important feature, and an invite create + accept.

Milestone 2 has further steps of its own (storage limit, operator, flags):
[Staging order](../docs/MILESTONE_2_RELEASE.md#staging-order-each-step-needs-owner-approval).

## Recovery and forward fix

First stop, keep the output, and find out which revision the database is at (read-only). Then:

| Situation | Action |
|---|---|
| Login or many pages return 500 right after a deploy | Read `/health/ready`. If it reports `behind`, the code is ahead of the schema: redeploy the previous code to restore service, or run the pending migrations through steps 1 to 5. Do not edit tables by hand |
| New code is bad, schema is fine | Redeploy the previous code and **leave the new schema in place**. Additive migrations allow this, and `/health/ready` then reports `newer`, which is healthy (code from before Milestone 2 has no migration check). Check first that no migration in between renamed or removed something: code older than `f0a1b2c3d4e5` cannot use the current schema |
| One feature is bad | Switch its flag off |
| A migration failed partway | Do not downgrade, and do not retry at once. Migrations with an autocommit step commit in stages, so the database can rest at an intermediate revision. Find the cause (a lock, the wrong role, a missing privilege), fix it, rehearse, then run `alembic upgrade head` again with approval. It continues from the recorded revision |
| A migration that was applied is wrong | Write a **new** additive migration that corrects it, test it on a restored copy, and release it through this runbook. Never edit a migration that a hosted database has already run |
| Data is lost or damaged | Hosted recovery is **unverified**: read [this warning](../docs/mock-interview/runbooks/backup-restore.md#restore-disaster-new-free-project--unverified) first. The intended approach: restore the step-3 backup into a **new** database, compare, then repoint the application with approval. Everything written after the backup is missing there. Keep the damaged database for investigation; do not drop it |

## Staging migration record, December 2026

Staging went from `f3a5c7e9b1d2` to `a7c9e1f3b5d8` (12 migrations) on 2026-12-24. Times are UTC.

**What happened:** commit `b4684dc` was live while staging was still at `f3a5c7e9b1d2`. Login needs
`users.must_change_password` and other new columns, and the logins tried on staging returned 500. The restored backup reproduced the missing-column
error. The owner then ran the migrations once, as `campus_owner`, and login worked again.

| Fact | Evidence | Status |
|---|---|---|
| Two staging backups, 16:22 and 17:36, both at `f3a5c7e9b1d2` | Checksums, full read of each archive | Verified locally |
| Each backup restored into its own local Postgres 17 container with 0 differences (55 tables, 213 rows, schema, policies) | Comparison with the state recorded at backup time | Verified locally |
| All 12 migrations ran on a restored copy; no existing row changed; 55 tables became 98 (counting `alembic_version`) | Before/after comparison | Verified locally |
| Resuming after a lock failure works from each of the 3 possible resting revisions: `f3a5c7e9b1d2`, `e6f9a3b5d7c8`, `f8b2c4d6e1a3` | Forced failures on local copies | Verified locally |
| The staging run started at 18:04, after its checks against the 17:36 backup passed | Local marker file written by the script after those checks | Verified |
| Login and logout work on staging | Manual test by the owner, 2026-12-24 | Reported by the owner |
| `/health/ready` 200, `migrations: current`; `/version` shows `b4684dc` | Owner's output, 2026-12-25 | Reported by the owner |
| Staging is at `a7c9e1f3b5d8` | Head of the deployed commit, plus `migrations: current` | Follows from the row above |
| Final `RESULT:` line of the staging run, including "existing rows unchanged" and `app_user` access **on staging** | User-confirmed execution output: all 12 migrations succeeded, final revision a7c9e1f3b5d8, and the migration script reported zero missing or changed existing rows. Not independently reverified. | Reported by the owner |
| Signed-in use of the new tables, and isolation between two institutes, on staging | Not tested | **Not verified** |
| Storage bucket name, privacy and size limit on staging | The check on 2026-12-25 failed for the bucket name entered | **Not verified** |

- The staging run used a one-off script that is not in this repository. The `migrate` Compose job was not used.
- `platform_operators`: an optional `REVOKE` of `app_user`'s write privileges has **not** been applied. RLS already refuses
  those writes; the `REVOKE` would be a second layer.
- No restore into a hosted project has been done. No downgrade was run on staging.
- This applies to staging only. No production database exists in these records.

## Historical runbook (Phase 7, November 2026): do not follow

Kept as a record. It targeted head `f0a1b2c3d4e5`. Its order was: target check, backup as the owner role with a proven
restore, `migrate`, then backend, worker, ai-worker and frontend. Its rollback told the operator to downgrade to
`5e1f0a7b9c3d` before redeploying older images. **That step is withdrawn**: a downgrade on a hosted database can drop
tables and data that newer code has written. The full text is in this file's Git history (`13b5378` and earlier).
