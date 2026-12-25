# AI Mock Interview — operations runbooks (Phase 7)

> **For any release, migration, rollback or recovery, follow [deploy/README.md](../../../deploy/README.md).** It is the only current procedure.
> The Phase 7 rollout and rollback steps, mainly runbook 9, are **historical** (November 2026). Do not follow them, and never downgrade a hosted
> database. The runbooks for daily operation (usage, alerts, limits, privacy, AI governance) still describe the current controls.

Operational guides for the AI Mock Interview production-operations foundation
(spec: `../specs/phase-7-production-operations.md`). Every procedure here is
**manual and needs an explicit, approved change** before it touches a shared
environment. When Phase 7 was written, nothing in these runbooks had been
executed against staging or production. Since then, two staging backups were
restored locally and the staging database was migrated (2026-12-24) with
one-off tools, not with runbook 9; see the
[migration record](../../../deploy/README.md#staging-migration-record-december-2026).
Live drills of the other runbooks are still not recorded.

| # | Runbook | Use it when |
|---|---|---|
| 1 | [ai-usage-monitoring.md](ai-usage-monitoring.md) | Daily/weekly checks of AI usage, failures, latency, tokens |
| 2 | [provider-outage-circuit-breaker.md](provider-outage-circuit-breaker.md) | Interviews fail with "nothing you typed was lost"; breaker open |
| 3 | [alerts.md](alerts.md) | Configuring or troubleshooting alert delivery |
| 4 | [institute-controls-quotas.md](institute-controls-quotas.md) | Pausing an institute, setting limits, quota complaints |
| 5 | [metrics-access.md](metrics-access.md) | Setting up the Prometheus scrape of `/metrics` |
| 6 | [pricing.md](pricing.md) | Supplying the approved model price table |
| 7 | [privacy-observability.md](privacy-observability.md) | What telemetry contains (and never contains) |
| 8 | [data-retention.md](data-retention.md) | The 400-day usage-ledger purge |
| 9 | [deployment-migrations.md](deployment-migrations.md) | **Historical:** how Phase 7 was rolled out. For releases use [deploy/README.md](../../../deploy/README.md) |
| 10 | [incident-investigation.md](incident-investigation.md) | Tracing one failed interview by request id; kill switch |
| 11 | [code-runner.md](code-runner.md) | Phase 8.5b gVisor code runner: host baseline, pack install, tokens, compromise (nothing executed yet) |
| 12 | [ai-governance.md](ai-governance.md) | Phase 10.3: Rs 0 AI budget - caps, kill switches, quota exhaustion, safe retries |
| 13 | [backup-restore.md](backup-restore.md) | Phase 10.6: encrypted daily backup of DB + Storage, restore to a new project, drills |
| 14 | [monitoring-email-alerts.md](monitoring-email-alerts.md) | Phase 10.5: free external monitors that e-mail the owner (D5/OQ-4) |

## Flags and settings at a glance

| Setting | Service | Default | Effect |
|---|---|---|---|
| `AI_MOCK_INTERVIEW_ENABLED` | backend | off | Master switch (unchanged) |
| `AI_MOCK_INTERVIEW_OPS_ENABLED` | backend | **off** | Institute ops API, quotas, `/usage/me` |
| `AI_MOCK_INTERVIEW_TENANT_MONTHLY_SESSION_MAX` / `…_TOKEN_MAX` | backend | empty = no cap | Platform ceilings for institute quotas |
| `AI_CIRCUIT_ENABLED` + `AI_CIRCUIT_*` | backend | **on** (approved exception P7-D4) | Circuit breaker; inert while the master switch is off |
| `AI_ALERT_THROTTLE_SECONDS` | backend | 300 | Min gap between identical alerts |
| `AI_PRICE_TABLE` | backend | empty | Approved price table; empty = cost "not configured" |
| `METRICS_TOKEN` | backend + worker | empty | Dedicated bearer token for production `/metrics` |
| `NEXT_PUBLIC_MOCK_INTERVIEW_OPS_ENABLED` | frontend build | off | Interview Ops page + nav, remaining-quota line |
| `ALERT_WEBHOOK_URL`, `SENTRY_DSN` | existing | empty | Unchanged meaning; see alerts / privacy runbooks |
| `AI_GOVERNANCE_ENABLED` + `AI_*_MAX`, `AI_KILL_SWITCH`, `AI_DISABLED_FEATURES` | backend | off in code, **required in production** (OQ-2) | Phase 10.3 AI caps and switches (ai-governance.md) |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | worker | SDK default in code, **required in production** | Provider timeout / retry budget |
| `CLIENT_ERROR_REPORTING_ENABLED` / `NEXT_PUBLIC_CLIENT_ERROR_REPORTING_ENABLED` | backend / frontend build | off | Phase 10.5 content-free browser error reports |
