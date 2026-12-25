# 9. Deployment and migration considerations (Phase 7)

> **Historical, Phase 7 only.** For any release, migration or recovery today, follow
> [deploy/README.md](../../../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval).
> The current migration head is `a7c9e1f3b5d8`, not the one below. This page stays useful for the Phase 7 flags.
>
> **Corrected 2026-12-25:** this page used to list the code deployment before the migrations. That order is unsafe: on
> 2026-12-24 staging ran code ahead of its migrations, and login returned 500 until they were applied
> ([record](../../../deploy/README.md#staging-migration-record-december-2026)).

**Status when written (November 2026):** documentation only; nothing here had been run against staging or production.
**Since then:** both Phase 7 revisions are part of the chain below `f3a5c7e9b1d2`, the revision staging was already at
before the December migration. When they were applied there is not recorded here. Whether the Phase 7 flags are on in
staging is not verified. Each step needs explicit approval. No push, merge or deploy is implied.

## Phase 7 migrations (historical, additive only)

| Revision | Adds | What a downgrade would do (throwaway local databases only) |
|---|---|---|
| `c5e9a3b7d2f4` | `ai_usage_events` (+ indexes, unique `event_id`, RLS enabled + forced, `tenant_isolation`) | drops the ledger (usage history only) |
| `d6f0b4c8e3a5` | `ai_feature_controls` (+ RLS) and index `ix_mock_interview_sessions_tenant_created` on the existing sessions table | drops controls (institutes fall back to defaults) and the index |

- Head before Phase 7: `b4d8f2a6c9e1`; after: `d6f0b4c8e3a5` (single head at that time; historical).
- Verified on a throwaway Postgres 16 (full chain from empty, `downgrade -2`, `upgrade head`) and on SQLite for
  the two new revisions (spec §15). Never run Alembic against anything else without approval.
- Run with the role that **owns the application objects** (`MIGRATION_DATABASE_URL`, existing `migrate` profile). On
  staging that is `campus_owner`; `postgres` is the administrative connection role and is not used for them
  ([roles](../../../deploy/README.md#database-roles-staging)). The runtime role gets privileges on the new tables through the owner's `ALTER DEFAULT PRIVILEGES` (`scripts/app_role.template.sql`);
  confirm `app_user` can SELECT/INSERT on both tables afterwards.

## Phase 7 rollout order (historical)

Not the current release procedure: use
[deploy/README.md](../../../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval). Steps 1 and 2 were
put in the safe order on 2026-12-25; the original text is in this file's Git history.

1. Back up, then run the migrations as `campus_owner` and **verify the revision and `app_user`'s access** before any
   code is deployed. (The Phase 7 backend tolerates a missing ledger table: writes fail and are counted as `lost`. Later
   code does not tolerate missing columns, so never rely on this.)
2. Deploy backend + worker + frontend with all new flags at defaults → no behaviour change except:
   the circuit breaker (inert while the master switch is off), ledger writes and metrics while the feature runs,
   and production `/metrics` stays 404 until `METRICS_TOKEN` is set. `/health/ready` must report `migrations` as `current`.
3. Optional: set `METRICS_TOKEN` (backend and worker) and configure Prometheus (`metrics-access.md`).
4. Optional: `AI_PRICE_TABLE` once an approved table exists (`pricing.md`).
5. Enable institute operations for a pilot: `AI_MOCK_INTERVIEW_OPS_ENABLED=true` (backend) and build the frontend
   with `NEXT_PUBLIC_MOCK_INTERVIEW_OPS_ENABLED=true`.
   **Docker note:** `frontend/Dockerfile` declares `ARG NEXT_PUBLIC_MOCK_INTERVIEW_OPS_ENABLED=false` in the builder
   stage (added 2026-11-23). Build with `--build-arg NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED=true --build-arg
   NEXT_PUBLIC_MOCK_INTERVIEW_OPS_ENABLED=true`; the UI needs both, and the values are inlined at build time.
6. Watch `ai-usage-monitoring.md` checks; widen.

## Phase 7 rollback (historical)

The flags below still exist. For anything involving code or schema, use
[Recovery and forward fix](../../../deploy/README.md#recovery-and-forward-fix).

| Problem | Rollback |
|---|---|
| Ops UI/API | `AI_MOCK_INTERVIEW_OPS_ENABLED=false` (routes 404, quotas off); frontend flag off |
| Breaker misbehaving | `AI_CIRCUIT_ENABLED=false` |
| Whole feature | `AI_MOCK_INTERVIEW_ENABLED=false` (unchanged kill switch) |
| Schema | Never downgrade a hosted database. Leave the additive schema in place and [fix forward](../../../deploy/README.md#recovery-and-forward-fix) |

## Worker

The worker gained the additive `usage` block on `/interview/*` responses and `METRICS_TOKEN`. An older backend
ignores the `usage` field; a newer backend works with an older worker (ledger rows then have unknown usage).
