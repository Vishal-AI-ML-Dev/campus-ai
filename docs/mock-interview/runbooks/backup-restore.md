# 13. Backup and recovery (Phase 10.6, owner decision D6)

Targets: **daily** backups, **RPO 24 h**, **RTO 8 h**. Readiness is claimed only after a successful isolated restore
drill. **D7 (destination, retention, key custody) is PENDING** - until the owner decides, bundles are written to a
local directory only and no external destination is configured.

Status on 2026-12-25: two manual **staging** backups exist and both restored locally without differences (see
[Evidence](#drill-evidence)). There is still no scheduled backup, no approved destination and no restore into a hosted
project, so the targets above are **not met yet**. For the release procedure see
[deploy/README.md](../../../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval).

> **WARNING: hosted disaster recovery is UNVERIFIED.** The backup and restore scripts in this repository have not been
> validated against a fresh Supabase project, and may fail there. Read
> [the restore section](#restore-disaster-new-free-project--unverified) before relying on them. This stays unverified
> until a separate, controlled rehearsal has been approved and completed.

What is verified and what is missing:

| Item | Status |
|---|---|
| Repository scripts, local drill with synthetic data on Postgres 16 (2026-11-25) | Verified locally |
| The two December staging backups can be restored into local Postgres 17 | Verified locally, with one-off tools |
| A repository procedure for backing up staging | **Missing.** The scripts have not been verified against staging |
| Restore into a fresh Supabase project | **Unverified** |

## Which role

| Job | Role on staging | Why |
|---|---|---|
| Backup (`BACKUP_DATABASE_URL`) and read-only comparison | `postgres`, the administrative connection role | It has `BYPASSRLS`, so it reads every row. It does not own the application objects, so this administrative access is not enough for migrations ([details](../../../deploy/README.md#database-roles-staging)) |
| Migrations | `campus_owner`, the application object owner | It owns the tables, types and schema `app`. Forced RLS applies to it, so it cannot make a complete backup |
| The running application | `app_user` | Restricted; for neither job |

The scripts in `scripts/backup/` say "owner role" in their comments. For a staging **backup**, read that as `postgres`.

## What is backed up

| Data | How | Notes |
|---|---|---|
| Postgres (all tables, RLS policies, Alembic head) | `pg_dump --format=custom` | Needs a role with **BYPASSRLS** (tables use FORCE RLS; `pg_dump` refuses rather than dump a partial copy). On Supabase: `postgres`, the administrative connection role. It is not the owner of the application objects. |
| Uploaded files (private Storage bucket) | `scripts/backup/storage_backup.py backup` | Read-only listing + download; manifest with size and SHA-256 per object. |
| Qdrant `career_kb` | not backed up | Rebuilt from `ai-worker/kb.py` on worker start. |
| Qdrant `student_faces` | `scripts/backup/qdrant_snapshot.sh` | Only if face attendance is ever enabled (it is disabled). |
| Roles (`app_user`, `campus_owner`) | not in a dump | `app_user` is re-created from `backend/scripts/app_role.template.sql` during restore. The repository has **no** script that creates `campus_owner`. |
| Table privileges and default privileges | not in a dump (`--no-privileges`) | Granted again by the same template. |
| Supabase's own schemas (sign-in, storage records) and project settings | **not verified** | A dump by the repository scripts is not limited to the application schemas, so it may include some of these: see the restore warning. The application does not use Supabase sign-in, but a new project needs its bucket and settings set up again. |

`scripts/backup/backup_all.sh` puts `db.dump`, `storage/` and `manifest.json` (UTC time, Alembic head, exact row count
per table, checksums - never row contents) into one tar, **encrypts it to a GPG public key**, writes a `.sha256`, applies
retention (14 daily + 8 weekly, `retention.py`) and pings `BACKUP_HEARTBEAT_URL` (success) or `.../fail` (failure).
Any failing step leaves no bundle, prints a `campus.alert backup_failed` line and exits non-zero.

### Two scripts, two different deletion rules

| Script | What it deletes in `BACKUP_DIR` | December backups (`campus-staging-*.dump`) |
|---|---|---|
| `backup_all.sh` (through `retention.py`) | Only its own `campus-backup-<time>.tar.gpg` bundles and their checksum files, keeping the newest of each of the last 14 days and 8 weeks that have one | Names do not match, so not touched |
| `pg_backup.sh` | **Every** `campus-*.dump` (and its `.sha256`) older than `RETENTION_DAYS`, default 14, by file age. No weekly copies are kept, and it does not check who made the file | **Names match, so they WOULD BE DELETED** once old enough |

> **WARNING: never set `BACKUP_DIR` for `pg_backup.sh` to the private folder that holds the December backups**, or to any
> folder with dumps you want to keep. The deletion runs automatically at the end of each successful backup, without asking.

## Daily run (after D7)

Planned procedure; not yet run against staging.

```bash
BACKUP_DATABASE_URL=<postgres role URL> BACKUP_GPG_PUBLIC_KEY=keys/backup_pub.asc BACKUP_DIR=<private dir> \
SUPABASE_URL=... SUPABASE_SERVICE_KEY=... BACKUP_HEARTBEAT_URL=<heartbeat monitor URL> \
  scripts/backup/backup_all.sh
```

Owner actions (D7): choose the destination (never public), create the GPG key pair **offline** and keep the private
key offline (two copies), schedule the job (the owner's PC task scheduler, or a provider-side schedule - GitHub
scheduled workflows run only from `main`, see OQ-6), and create the heartbeat monitor that e-mails when a ping is
missed or `/fail` arrives (D5).

**Before running the scripts against staging:**

- Staging runs Postgres 17. Use Postgres 17 client tools, and set `RESTORE_PG_IMAGE` to a pinned Postgres 17 image:
  `verify_restore.sh` and `restore_drill.sh` default to Postgres 16. These scripts have not been tested with a staging
  dump; the December evidence below came from separate one-off tools.
- Check `BACKUP_DIR` against [the deletion rules](#two-scripts-two-different-deletion-rules).

## Which recovery to use

| Problem | Action |
|---|---|
| Code is ahead of its migrations, a migration stopped partway, or an applied migration is wrong | Do not restore and do not downgrade. [Fix forward](../../../deploy/README.md#recovery-and-forward-fix) |
| Data lost or damaged, project still available | **Unverified** on hosted projects; see the warning below. Intended approach: restore into a **new** database and compare. Repointing the application needs approval. Never restore over the live database; keep it for investigation |
| Project lost | The steps below, **unverified** |

A restore loses everything written after the backup. A backup taken before a migration also has the **old** schema: run
and verify the pending migrations on the restored database before pointing current code at it. The two December backups are
at `f3a5c7e9b1d2`, so current code needs the 12 migrations up to `a7c9e1f3b5d8`.

`scripts/backup/pg_restore.sh` is destructive (it drops existing objects) and by default runs `alembic upgrade head`
afterwards (`RUN_MIGRATIONS=1`). Use it only on a new or throwaway database.

## Restore (disaster: new free project) — UNVERIFIED

> **WARNING: these steps have never been performed on a hosted project. Do not treat them as a working recovery plan.**
>
> - **Possible conflict.** `backup_all.sh` and `pg_backup.sh` dump the whole database, not only the application schemas. A
>   new Supabase project already contains schemas and objects that Supabase manages. A dump that also contains them
>   may conflict with the existing ones or lack the rights to create them, and step 3 stops at the first error
>   (`--exit-on-error`). This comes from reading the scripts; it has not been tested.
> - **`pg_restore.sh` is not a way around it.** Its `--clean` option drops the objects named in the dump before recreating
>   them. On a hosted project that could include Supabase-managed objects.
> - **The December restores do not prove these steps.** They used one-off tools that dumped only selected schemas and
>   skipped the `public` schema entry, into empty local containers. Those tools are not in this repository, so that
>   restore is evidence about the two backup files, not a procedure to repeat.
> - **What is needed.** A separate, controlled rehearsal into a new project, approved by the owner (D7). Until then no
>   replacement command is given here.

1. Create a new database project; note its administrative connection. Do **not** reuse a compromised project. Decide which
   role will own the objects: with `--no-owner` they belong to the role that runs the restore. To keep the staging layout,
   that must be `campus_owner`, which has to be created first (not scripted, **not verified** on a hosted project).
2. Decrypt and verify: `scripts/backup/restore_drill.sh <bundle>` first, to prove the bundle is good (isolated).
3. `pg_restore --no-owner --no-privileges --exit-on-error -d <new object-owner URL> db.dump` (from the decrypted bundle).
   **This is the step that may fail on Supabase; see the warning above.** If it stops, do not force it or drop
   Supabase objects.
4. Create the runtime role: run `backend/scripts/app_role.template.sql` (interactive password) against the new DB.
   Pass `-v owner_role=<the role that will run migrations>`; the default is `postgres`. Otherwise `app_user` gets no
   access to tables created by later migrations.
5. Check: Alembic head equals the manifest; row counts equal the manifest (`restore_drill.sh` does both).
   If the restored revision is older than the code, run the pending migrations now and verify them.
6. Storage: `python scripts/backup/storage_backup.py restore <bundle>/storage` (dry run), then `--apply` against the
   NEW bucket (never overwrites).
7. Repoint the backend/worker env (`DATABASE_URL`, `SUPABASE_*`), redeploy, then run the staging checks (`/health/ready`,
   login, one non-AI page, one AI call within the caps).

## Drill evidence

| Date | Environment | Result |
|---|---|---|
| 2026-11-25 | Local, disposable `postgres:16` (digest-pinned) source with synthetic data (3 institutes, 60 users, 25 ledger rows; 89 rows in 55 tables) + loopback fake Storage (15 synthetic files); throwaway drill key | **PASS** - see `../specs/phase-10-production-readiness.md` §10.6 |
| 2026-12-24 | Staging backup of 16:22 UTC (Postgres 17.12, revision `f3a5c7e9b1d2`) restored into a local, isolated Postgres 17.11 container | **PASS** - 0 differences: 55 tables, 213 rows with contents, 600 columns, 250 indexes, 280 constraints, 49 policies |
| 2026-12-24 | The 12 pending migrations on that restored copy, to `a7c9e1f3b5d8` | **PASS** - no existing row changed; login queries work |
| 2026-12-24 | Staging backup of 17:36 UTC, the recovery point taken just before the staging migration, restored into a second local container | **PASS** - 0 differences, same counts; checksum matched before the restore |

Notes on the December runs:

- They used one-off tools that are not in this repository. Each backup is a plain dump of the selected schemas (`public` and
  `app`) with recorded checksums, **not** an encrypted `backup_all.sh` bundle. The files are not encrypted. The owner keeps them privately, outside the repository; preserve them.
- They cover the database only: no uploaded files, Qdrant data, roles, privileges or Supabase schemas.
- They measure a local restore. They do **not** prove the 8-hour RTO.
- What was confirmed on staging itself after the migration, and what was not, is in the
  [staging migration record](../../../deploy/README.md#staging-migration-record-december-2026).

Not yet drilled: a restore from a real Supabase backup into a new Supabase project (needs D7 + owner approval).
