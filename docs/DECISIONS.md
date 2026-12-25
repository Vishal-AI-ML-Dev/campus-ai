# CampusAI — Decisions

**Written:** 2026-12-25, from the code at `13b5378` and the recorded documents. This is a register: what was decided, why, and where the evidence is.

Related: [ARCHITECTURE.md](ARCHITECTURE.md) · [DATABASE.md](DATABASE.md) · [SECURITY.md](SECURITY.md) · [MODULES.md](MODULES.md) ·
[PROJECT_STATE.md](PROJECT_STATE.md) · [ROADMAP.md](ROADMAP.md)

## How to read and extend this register

| Status | Meaning |
|---|---|
| **Accepted** | An owner decision, or a rule in the project's instructions, is on record |
| **Needs confirmation** | The code works this way, but no recorded decision was found |
| **Proposed** | Suggested, not approved |
| **Superseded** | Replaced; the entry names the new one |

- **Dates.** "Decided" is a recorded date. "In place by" is only the first Git commit that shows it. The public history starts on **2026-11-16**
  with one large commit, so older choices have no known date.
- **Context and trade-offs** come from the linked evidence where it states them. Otherwise they are read from the code; the entry says when
  the original reason is not recorded.
- **Alternatives** appear only if a document names them. "Not documented" means exactly that.
- "Accepted" does not mean proven on staging. See [PROJECT_STATE.md](PROJECT_STATE.md).
- **To add one:** take the next free number and copy the format. Do not rewrite an old decision: mark it Superseded and link the new one.
- `DEC-…` numbers belong to this file. Owner IDs such as D4 or OQ-2 come from the
  [Phase 10 record](mock-interview/specs/phase-10-production-readiness.md); other documents reuse letters such as D1 for other things.

## Overview

| ID | Decision | Status |
|---|---|---|
| [DEC-001](#dec-001-separate-frontend-backend-and-ai-worker) | Separate frontend, backend and AI worker | Accepted |
| [DEC-002](#dec-002-one-postgresql-database-for-all-institutes-with-row-level-security) | One PostgreSQL database for all institutes, with row-level security | Accepted |
| [DEC-003](#dec-003-supabase-for-the-hosted-database-and-files) | Supabase for the hosted database and files | Needs confirmation |
| [DEC-004](#dec-004-three-database-roles-with-separate-jobs) | Three database roles with separate jobs | Accepted |
| [DEC-005](#dec-005-migrations-run-before-the-code-by-hand) | Migrations run before the code, by hand | Accepted |
| [DEC-006](#dec-006-forward-fix-instead-of-a-hosted-downgrade) | Forward fix instead of a hosted downgrade | Accepted |
| [DEC-007](#dec-007-redis-is-optional-jobs-can-run-in-the-web-process) | Redis is optional; jobs can run in the web process | Accepted |
| [DEC-008](#dec-008-qdrant-and-local-embeddings-for-document-search) | Qdrant and local embeddings for document search | Accepted |
| [DEC-009](#dec-009-ai-limits-are-required-in-production) | AI limits are required in production | Accepted |
| [DEC-010](#dec-010-recorded-consent-before-ai-use) | Recorded consent before AI use | Accepted |
| [DEC-011](#dec-011-new-features-are-off-by-default-with-institute-lists) | New features are off by default, with institute lists | Accepted |
| [DEC-012](#dec-012-free-hosting-only) | Free hosting only | Accepted |
| [DEC-013](#dec-013-mock-interviews-an-empty-institute-list-means-everybody) | Mock interviews: an empty institute list means everybody | Needs confirmation |
| [DEC-014](#dec-014-face-recognition-stays-disabled) | Face recognition stays disabled | Accepted |
| [DEC-015](#dec-015-backup-targets-and-their-limits) | Backup targets and their limits | Accepted |
| [DEC-016](#dec-016-the-coding-round-reviews-code-and-never-runs-it) | The coding round reviews code and never runs it | Accepted |
| [DEC-017](#dec-017-access-of-deactivated-institutes-ends) | Access of deactivated institutes ends | Accepted |
| [DEC-018](#dec-018-downgrade-as-part-of-a-rollback) | Downgrade as part of a rollback | Superseded |

## DEC-001: Separate frontend, backend and AI worker

| | |
|---|---|
| Status | **Accepted** |
| Date | In place by 2026-11-16; decision date not recorded |
| Decision | Three separately deployed parts: Next.js frontend, FastAPI backend, FastAPI AI worker. |
| Context | AI work is heavy, starts slowly and needs other libraries than the main API. |
| Approach | The backend is one application. It calls a stateless worker over HTTP with a shared token. The worker has no database access. |
| Reason and trade-offs | Libraries and failures stay apart. In return there is one more network step and one more secret. |
| Alternatives | Not documented |
| Evidence | [README, Engineering Decisions](../README.md#3-engineering-decisions); [ARCHITECTURE.md](ARCHITECTURE.md#1-system-overview) |

## DEC-002: One PostgreSQL database for all institutes, with row-level security

| | |
|---|---|
| Status | **Accepted** |
| Date | In place by 2026-11-16; decision date not recorded |
| Decision | All institutes share one database. Row-level security keeps them apart, in addition to filters in the code. |
| Context | Isolation must not depend on every query remembering a filter. |
| Approach | `tenant_id` on institute tables, forced policies, the institute set in each transaction, and a restricted runtime role. |
| Reason and trade-offs | Mistakes in a query are caught by the database. In return, connection pooling needs care, all institutes share one database, and SQLite tests cannot prove isolation. |
| Alternatives | Filtering only in the application |
| Evidence | [README, Engineering Decisions](../README.md#3-engineering-decisions); [DATABASE.md](DATABASE.md#5-institute-isolation); `backend/alembic/versions/b1c2d3e4f5a6_phase4_rls_foundation.py` |

## DEC-003: Supabase for the hosted database and files

| | |
|---|---|
| Status | **Needs confirmation** |
| Date | In place by 2026-11-16; decision date not recorded |
| Decision | Staging uses Supabase for PostgreSQL and private file storage. |
| Context | A hosted database and file store are needed on a free plan (DEC-012). |
| Approach | Plain PostgreSQL through SQLAlchemy, plus Supabase's storage API. The application does not use Supabase sign-in. |
| Reason and trade-offs | The reason for choosing Supabase is not recorded. The database code is standard PostgreSQL; file access depends on Supabase. |
| Alternatives | Not documented |
| Evidence | `backend/storage.py`; [ARCHITECTURE.md](ARCHITECTURE.md#9-local-staging-and-production) |

## DEC-004: Three database roles with separate jobs

| | |
|---|---|
| Status | **Accepted** |
| Date | Restricted role in place by 2026-11-16; `campus_owner` recorded by 2026-11-17; roles for migration and backup clarified 2026-12-24 |
| Decision | `app_user` runs the application, `campus_owner` owns and migrates, `postgres` administers and backs up. |
| Context | The application must not be able to bypass isolation. The December check showed that `postgres` lacks the ownership needed to migrate, and that `campus_owner` cannot read every row for a backup. |
| Approach | Separate connection settings for the application and migrations. In production the backend refuses a role that bypasses row-level security. |
| Reason and trade-offs | A fault in the application has limited reach. In return, operators must pick the right role for each task, and no script creates `campus_owner`. |
| Alternatives | Not documented |
| Evidence | [deploy/README.md](../deploy/README.md#database-roles-staging); [DATABASE.md](DATABASE.md#4-database-roles) |

## DEC-005: Migrations run before the code, by hand

| | |
|---|---|
| Status | **Accepted** |
| Date | Decided 2026-12-23; the rule was not met in the staging release of 2026-12-24 |
| Decision | Database changes are applied before the code that needs them, never at startup. |
| Context | New code reads new columns at every sign-in. On 2026-12-24 code went live first and login failed until the migrations ran. |
| Approach | The owner takes a verified backup, rehearses on a local copy, migrates once, then deploys. Migrations only add. Readiness reports a database that is behind. |
| Reason and trade-offs | Old code keeps working during the change. It takes more steps, and nothing technical stops a wrong order yet. |
| Alternatives | Not documented |
| Evidence | `CLAUDE.md`, Milestone 2 section; [deploy/README.md](../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval) |

## DEC-006: Forward fix instead of a hosted downgrade

| | |
|---|---|
| Status | **Accepted** |
| Date | Written down 2026-12-23; extended to a full procedure in December 2026 |
| Decision | A hosted database is never downgraded. A mistake is corrected with a new migration. |
| Context | A downgrade can delete new columns and tables together with their data. |
| Approach | Redeploy the previous code if needed; additions can stay. Write, rehearse and release a corrective migration. |
| Reason and trade-offs | Data is safer. In return, a fix takes longer, and code must tolerate a newer database. |
| Alternatives | The November runbook used a downgrade. That step is withdrawn (DEC-018) |
| Evidence | [Recovery and forward fix](../deploy/README.md#recovery-and-forward-fix); [Milestone 2](MILESTONE_2_RELEASE.md#staging-order-each-step-needs-owner-approval) |

## DEC-007: Redis is optional; jobs can run in the web process

| | |
|---|---|
| Status | **Accepted** |
| Date | In place by 2026-11-16; decision date not recorded |
| Decision | Background jobs use a Redis queue if one is configured, otherwise the web process. |
| Context | Development, tests and a simple free deployment should work without another service. |
| Approach | `backend/jobs.py` selects the way. Staging has no Redis (owner-confirmed 2026-12-25). |
| Reason and trade-offs | Easy to run. Without Redis, a job can be lost on a restart, and rate limits count per process. The effect is limited, because AI scores only advise a teacher. |
| Alternatives | Not documented |
| Evidence | `backend/jobs.py`; [ARCHITECTURE.md](ARCHITECTURE.md#8-background-jobs-and-redis) |

## DEC-008: Qdrant and local embeddings for document search

| | |
|---|---|
| Status | **Accepted** |
| Date | General collection in place by 2026-11-16; institute documents decided 2026-12-01 |
| Decision | Vectors are stored in Qdrant. Embeddings are calculated inside the AI worker. |
| Context | AI answers need suitable sources, and institute documents must stay apart. |
| Approach | One collection for general advice, another for institute documents with a required institute filter. Passages are also kept in PostgreSQL, so that the index can be rebuilt. |
| Reason and trade-offs | No embedding costs, and no text leaves CampusAI for embedding. In return the worker needs more memory and there is a second store to protect. Why Qdrant was chosen is not recorded. |
| Alternatives | Not documented |
| Evidence | [CA-08 record, section 3](SESSION_HANDOFF_CA-08.md) (taken under the owner's delegation; phase accepted 2026-12-01); [ARCHITECTURE.md](ARCHITECTURE.md#6-ai-and-document-search) |

## DEC-009: AI limits are required in production

| | |
|---|---|
| Status | **Accepted** |
| Date | Decided 2026-11-25 (D4, OQ-2) |
| Decision | AI spending is zero. AI governance is off in code, but a production backend refuses to start without it. |
| Context | Free AI plans have limits, and an unlimited feature could cause costs or stop the service. |
| Approach | Daily limits, a usage ledger and kill switches for every AI path. No paid provider as a fallback. |
| Reason and trade-offs | Costs stay under control and the rest works without AI. In return, students may be refused when a limit is reached. The current limits are not based on verified provider limits. |
| Alternatives | Limits on by default in code (a documented exception) |
| Evidence | [Phase 10 record](mock-interview/specs/phase-10-production-readiness.md), D4 and OQ-2; [AI governance](mock-interview/runbooks/ai-governance.md) |

## DEC-010: Recorded consent before AI use

| | |
|---|---|
| Status | **Accepted** |
| Date | Interviews: decided 2026-12-02. Other AI features: decided 2026-12-23 |
| Decision | No student data goes to an AI provider without the student's recorded consent. |
| Context | Before this, some AI features sent student data without a recorded choice. |
| Approach | `AI_CONSENT_REQUIRED` is on by default, an approved exception to DEC-011. Each interview asks separately. |
| Reason and trade-offs | Students keep control. In return there is one more step before first use. The notice text and provider terms are still open (OQ-3). |
| Alternatives | Not documented |
| Evidence | [CA-09 record, section 13](SESSION_HANDOFF_CA-09.md); `CLAUDE.md`, Milestone 2 section; [SECURITY.md](SECURITY.md#8-ai-consent-governance-and-privacy) |

## DEC-011: New features are off by default, with institute lists

| | |
|---|---|
| Status | **Accepted** |
| Date | In place by 2026-11-18; used for each CA phase from 2026-11-29 |
| Decision | New features start behind a flag that is off. Many also need the institute on a list. |
| Context | Code is merged before a feature is approved for real use, and institutes should receive it one at a time. |
| Approach | Backend flag, institute list, and a frontend build flag for the screens. An empty list means nobody. Safety controls may be on by default (DEC-009, DEC-010, DEC-017). |
| Reason and trade-offs | Safe releases and an easy way to switch off. In return there are many combinations, and frontend flags need a new build. |
| Alternatives | Not documented |
| Evidence | `CLAUDE.md`, hard rules; [MODULES.md](MODULES.md#3-flags-that-are-easy-to-misread) |

## DEC-012: Free hosting only

| | |
|---|---|
| Status | **Accepted** |
| Date | Decided 2026-11-25 (D1, D2) |
| Decision | Only free plans for hosting, with the free frontend address and no bought domain. |
| Context | No budget for hosting at this stage. |
| Approach | Vercel, Render, Supabase and hosted Qdrant on free plans. If a plan cannot meet a security need, production is blocked instead of the control being weakened. |
| Reason and trade-offs | No cost. In return services sleep, there is no Redis, and terms of use need checking (OQ-5). |
| Alternatives | Paid plans; self-hosting with the production template |
| Evidence | [Phase 10 record](mock-interview/specs/phase-10-production-readiness.md), D1, D2 and section 3.1 |

## DEC-013: Mock interviews: an empty institute list means everybody

| | |
|---|---|
| Status | **Needs confirmation** |
| Date | In place by 2026-11-18; decision not found |
| Decision | `AI_MOCK_INTERVIEW_TENANT_IDS` works the other way round from all other institute lists. |
| Context | It was the first list. Later lists were built so that empty means nobody. |
| Approach | The code comment states it, and the owner asked on 2026-12-25 to document and preserve it. The original reason is not recorded. |
| Reason and trade-offs | It keeps existing behaviour. In return it is easy to misread: fill in the list before switching interviews on. |
| Alternatives | Not documented |
| Evidence | `backend/app/core/config.py`; [README, section 4](../README.md#4-feature-status); [MODULES.md](MODULES.md#3-flags-that-are-easy-to-misread) |

## DEC-014: Face recognition stays disabled

| | |
|---|---|
| Status | **Accepted** |
| Date | Decided 2026-11-25 (B-8) |
| Decision | Face recognition is off for the pilot and production. |
| Context | It was on by default. It uses biometric data, and consent, retention and legal questions are open. |
| Approach | Off by default; the worker refuses to start in production with it on; the deployment check needs an explicit approval. |
| Reason and trade-offs | No biometric risk. In return attendance is marked by hand. |
| Alternatives | Not documented |
| Evidence | [Release handoff, B-8](CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md#61-release-blockers-must-close-before-release); [SECURITY.md](SECURITY.md#9-face-recognition) |

## DEC-015: Backup targets and their limits

| | |
|---|---|
| Status | **Accepted** |
| Date | Targets decided 2026-11-25 (D6); destination open (D7) |
| Decision | Daily backups, at most 24 hours of lost data, and recovery within 8 hours. |
| Context | Data must survive a mistake or the loss of a project, without extra cost. |
| Approach | Backup scripts exist and passed a local drill. The two staging backups of 2026-12-24 were made with one-off tools and restored locally. |
| Reason and trade-offs | **The targets are not met yet.** There is no schedule and no destination, and no restore into a hosted project has been tried. |
| Alternatives | For the destination, four options are compared in the record; none is chosen |
| Evidence | [Phase 10 record](mock-interview/specs/phase-10-production-readiness.md), D6 and D7; [backup and recovery](mock-interview/runbooks/backup-restore.md) |

## DEC-016: The coding round reviews code and never runs it

| | |
|---|---|
| Status | **Accepted** |
| Date | In place by 2026-11-23; decision date not recorded |
| Decision | Student code is read by AI and never executed. |
| Context | Running unknown code safely needs a specially protected host. |
| Approach | AI hints and feedback without a score. A separate runner exists but is not connected. |
| Reason and trade-offs | No risk from running code. In return there is no automatic check that a solution is correct. |
| Alternatives | Not documented |
| Evidence | [README, Engineering Decisions](../README.md#3-engineering-decisions); [code runner runbook](mock-interview/runbooks/code-runner.md) |

## DEC-017: Access of deactivated institutes ends

| | |
|---|---|
| Status | **Accepted** |
| Date | Off by default 2026-12-02; on by default since 2026-12-23 |
| Decision | A deactivated institute gets no new sign-ins, and open sessions end after 30 minutes. |
| Context | Users of an inactive institute could still sign in. |
| Approach | `TENANT_ACTIVE_ENFORCEMENT_ENABLED` is on by default. A CampusAI operator deactivates an institute when reviewed onboarding is on. |
| Reason and trade-offs | Access ends at a clear time. In return every request also checks the institute. |
| Alternatives | First built as off by default (CA-01) |
| Evidence | [CA-01 record, section 4](SESSION_HANDOFF_CA-01.md); `CLAUDE.md`, Milestone 2 section |

## DEC-018: Downgrade as part of a rollback

| | |
|---|---|
| Status | **Superseded** |
| Date | November 2026 runbook; withdrawn in December 2026 |
| Decision | The earlier runbook downgraded the database before older code was deployed again. |
| Context | Old code was to meet the database it knew. |
| Approach | Replaced by DEC-006. |
| Reason and trade-offs | It could delete data, so it was withdrawn. |
| Alternatives | Not documented |
| Evidence | [Historical runbook](../deploy/README.md#historical-runbook-phase-7-november-2026-do-not-follow) |

## Open decisions

These are **not** decided. Do not treat a suggestion in another document as an approval.

| Topic | Question | Source |
|---|---|---|
| D7 | Backup destination, retention, key custody ("decide later", 2026-11-25) | [Phase 10 record](mock-interview/specs/phase-10-production-readiness.md) |
| D9 | Tracing of AI features other than interviews in production | Same |
| OQ-3 | Are the AI providers' data terms acceptable for student data? | Same |
| OQ-5 | Do the free hosting plans allow the intended use? | Same |
| OQ-6 | How should changes reach `main`, since every push deploys the frontend? | Same |
| Placement | Which of the two placement workflows stays? | [Milestone 2](MILESTONE_2_RELEASE.md#placement-existing-drives-or-placement-hub) |
| Timetable | A fairness rule for substitutes; attendance per lecture instead of per day | [Milestone 2](MILESTONE_2_RELEASE.md#smart-timetable-rules-and-open-decisions) |
| Onboarding | When should reviewed onboarding replace open sign-up? | [Milestone 2](MILESTONE_2_RELEASE.md) |
| Migrations | A lock timeout, and a repeatable staging backup method | [deploy/README.md](../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval) |
| Incidents | Contacts, response times, who must be told | [SECURITY.md](SECURITY.md#16-incidents-and-recovery) |
