# CampusAI — Security

**Written:** 2026-12-25, from the code at `13b5378`. It describes the controls that exist, how each one is proven, and what is still open.

| For | Read |
|---|---|
| Request, sign-in, file and AI flows | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Row-level security, exceptions, roles | [DATABASE.md](DATABASE.md) |
| Roles and flags of each feature | [MODULES.md](MODULES.md) |
| Why it was built this way | [DECISIONS.md](DECISIONS.md) |
| Open issues | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |

**This repository is public.** Never add secret values, connection strings, private addresses, personal data, or steps for misusing a
weakness to this file. Report a suspected vulnerability privately to the repository owner, not in a public issue.

## 1. Status and labels

| Label | Meaning |
|---|---|
| **CODE** | Implemented in the repository |
| **TEST** | Automated tests exist. That does not mean every case is covered |
| **STAGING** | Seen working on the hosted system, with a date |
| **NOT VERIFIED** | Nobody has confirmed it. Do not treat it as true or false |
| **PLANNED** | Recommended or decided, not built |

Unless a line says otherwise, statements here are **CODE**.

**Overall:** the controls are built and widely tested. CampusAI is **not** approved for a pilot or production.

- Confirmed on staging: signed-out requests to protected routes are refused, and login and logout work (2026-12-24).
- **NOT VERIFIED** on staging: isolation between two real institutes, every role's permissions, file storage settings.
- There has been no external security audit or penetration test.

### Overview

| Control | Code | Tests | Staging |
|---|---|---|---|
| Sign-in, logout | Yes | Yes | Verified 2026-12-24 |
| Session refresh and early session ending | Yes | Yes | NOT VERIFIED |
| Protected routes refuse signed-out requests | Yes | Yes | 167 of 170 GET routes answered 401, 3 answered 404 (2026-12-24) |
| Role and ownership checks | Yes | Yes | NOT VERIFIED |
| Institute isolation in the application and database | Yes | Yes, on PostgreSQL in CI | NOT VERIFIED with two institutes |
| Restricted database role | Yes | Yes | Owner's check of 2026-12-24; full privilege list NOT VERIFIED |
| Signed file access | Yes | Yes | One upload on an older build; bucket settings NOT VERIFIED |
| AI consent and limits | Yes | Yes | NOT VERIFIED |
| Face recognition disabled | Yes | Yes | Routes were off in November 2026; current state INFERRED from the production start check |
| Audit log | Yes | Partly | NOT VERIFIED |
| Backup and recovery | Partly | Local drill | Two staging backups restored locally; hosted restore NOT VERIFIED |

## 2. Authentication and sessions

The full flow and token lifetimes: [ARCHITECTURE.md, section 4](ARCHITECTURE.md#4-authentication-and-sessions).

| Topic | Control |
|---|---|
| Passwords | Stored only as bcrypt hashes. A failed login gives one general message |
| Access token | A signed JWT in an httpOnly cookie. It holds the user ID, a session version, a session ID and an expiry; no role and no personal data |
| Each request | The user, account status, session version, logout state and institute are read again from the database. So a role change or a deactivation applies at once |
| Refresh token | Random, single use, stored only as a hash. Using an old one again ends the whole session |
| Logout | Ends the refresh token and the access token of that session |
| Password change or reset | Ends all earlier sessions of that user (`PASSWORD_MANAGEMENT_ENABLED`, off by default) |
| Deactivated institute | No new sign-ins; open sessions end after 30 minutes (on by default) |
| Racing requests | Login, refresh, password change and reset lock the user row in the same order |
| Cookies | httpOnly; `Secure` by default in production. The refresh cookie is sent only to the authentication routes |

**Joining an institute:** a student sign-up stays inactive until an admin approves it. Staff and recruiters are created by an admin or
invited with a token that is stored as a hash. Reviewed onboarding of institutes exists but is off by default (`INSTITUTE_REVIEW_ENABLED`).

**TEST:** `test_auth`, `test_auth_refresh`, `test_password_management`, `test_password_session_race`, `test_tenant_active_ca01`,
`test_student_approval`, `test_invite_token_hashing`; on PostgreSQL `test_auth_session`, `test_password_session_lock_pg`.

## 3. Roles and authorization

| Who | May do |
|---|---|
| Student | Own records and what is addressed to their section or institute |
| Teacher | Teaching work. With the Classroom module on, only assigned sections; attendance is allowed for every section of their own institute (owner decision) |
| TPO | Placement work |
| Admin | Their own institute |
| Recruiter | Their own company's shared candidates and offers |
| HOD, principal | Teacher accounts with a read-only grant from an admin |
| CampusAI operator | Applications and activation of institutes. Not a sixth role: a separate record that the running application cannot write |

Rules for every new route:
1. **The backend decides.** Page rules in the frontend are only a convenience.
2. Check the role with `require_roles`, then the ownership of the object, then the feature flag and institute.
3. Answer **404** for an object of another institute or owner, so that its existence is not revealed.
4. Look users up by ID only through `get_scoped_user`, and sections through `get_scoped_section`.
5. An AI score never grants anything. A teacher verifies skills and projects.

**TEST:** `test_role_route_matrix`, `test_rbac`, `test_section_tenant_scope`, `test_users_tenant_isolation`, `test_oversight_ca10`.
**NOT VERIFIED:** each role's permissions on staging.

## 4. Institute isolation

| Layer | How |
|---|---|
| Application | Queries filter by the signed-in user's `tenant_id` |
| PostgreSQL | Forced row-level security compares every row with the institute set for the current transaction. If none is set, no row is visible |
| Files | A file opens only through a record that the user may read |
| AI documents | Every search, write and delete in the institute collection needs an institute filter from the backend |
| Background jobs | The job receives the institute ID and sets it before reading data |

Both the application and the database layer are needed. SQLite tests and the local Docker stack do **not** apply row-level security.

### Reviewed exceptions

86 of 97 model tables follow the standard policy. The other 11 are listed, with the reason and the protection used instead, in
[DATABASE.md, section 5](DATABASE.md#5-institute-isolation). They fall into three groups: data needed before the institute is known, platform
tables, and `tenants` with `face_enrollments`. For the tables without a restricting policy, isolation depends on application code. Review
every change to that code with extra care.

**TEST:** `test_rls_catalog_ca01` fails for a table or policy that nobody has reviewed. Also `test_rls_postgres`,
`test_ca01_tenant_security_pg`, `test_cross_tenant_sections`, `test_cross_tenant_parent_ids`, `test_tenant_context`, and worker `test_career_kb`.
**NOT VERIFIED:** live isolation between two institutes on staging, for data, files and AI answers.

## 5. Database roles

| Role | Job | Must not |
|---|---|---|
| `app_user` | Runs the application: reads and writes rows | Migrate, back up, or receive more rights |
| `campus_owner` | Owns the application objects; runs migrations | Run the application |
| `postgres` | Administration, backups, read-only checks | Run the application or migrations |

In production mode the backend refuses to start with a role that can bypass row-level security (**TEST:** `test_runtime_role`).
Privileges and open points: [DATABASE.md, section 4](DATABASE.md#4-database-roles). An independent privilege report after the December migrations is **NOT VERIFIED**.

## 6. API protection

| Control | Detail | Test |
|---|---|---|
| Allowed origins | Cross-origin calls only from configured addresses | `test_config_hardening` |
| CSRF | A write that uses an auth cookie must come from an allowed origin | `test_csrf` |
| Rate limits | On sign-in, public forms, AI and heavy routes. Shared between processes only with Redis | `test_rate_limit` |
| Security headers | Set by the backend and the frontend, including a content security policy | `test_security_headers` |
| Staging gate | Staging's API answers only requests that pass through the frontend, apart from the basic health check | `test_staging_gate` |
| API documentation | `/docs` and `/openapi.json` do not exist in production | `test_security_headers` |
| Metrics | Hidden in production unless a separate token is set | `test_metrics_token` |
| Errors | One format with a request ID; internal details are not returned | `test_error_handler` |
| Links entered by users | Unsafe kinds are refused when they are saved | `test_safe_links` |
| AI worker | Accepts only the backend, which proves itself with a shared token | worker `test_worker_security` |

The staging gate is an extra barrier. It never replaces sign-in and permission checks.

## 7. Files

Flow and formats: [ARCHITECTURE.md, section 7](ARCHITECTURE.md#7-files).

- **Upload:** signed-in users get a one-time address for one path. The kind of file and its extension are checked.
- **Download:** the user must be allowed to read a record in their institute that holds exactly this file. The address expires after a short time.
- Classroom attachments and institute documents pass through the API, which checks the received size and type.
- The storage key gives wide access. It belongs only on the backend, never in the frontend.
- **The bucket must be private and needs its own size limit.** Both are **NOT VERIFIED** on staging.
- **PLANNED:** a malware scan of uploads is recommended; the repository has none.

**TEST:** `test_files`, `test_policies_5r`, `test_policies_5s`, `test_classroom`.

## 8. AI consent, governance and privacy

| Control | Rule | Default |
|---|---|---|
| Consent | Mentor, résumé, ATS and evidence scoring need recorded consent, which can be withdrawn. Each mock interview asks separately | On |
| Kill switches | Stop all AI, or one feature. They always work | Nothing stopped |
| Limits and usage ledger | Daily limits for the platform, institute and user. If the counter cannot be read, AI is refused | Off in code; **a production backend refuses to start without them** |
| Circuit breaker | Pauses calls to a failing service | On |
| Verified data only | The original mentor receives only skills and projects a teacher verified | Always |
| Untrusted text | Career intelligence and interviews mark résumés, documents and answers as data, not instructions. This lowers the risk; it does not remove it | Always |
| Ledger content | Counts, timing and outcome. Never questions or answers | Always |
| Interview privacy | Interview content is kept out of tracing and error reports. Voice becomes text in the browser; video is never uploaded | Always |

- Every new AI path must pass `ai_governance` and the consent check.
- The AI worker has no database access.
- Procedures: [AI governance](mock-interview/runbooks/ai-governance.md), [privacy and logs](mock-interview/runbooks/privacy-observability.md),
  [data retention](mock-interview/runbooks/data-retention.md).
- **Oversight:** HOD and principal access is read-only, given by an admin and audited (`ANALYTICS_COMMUNICATION_ENABLED`, off by default).

**TEST:** `test_ai_governance`, `test_ai_circuit`, `test_ai_usage_ledger`, `test_milestone2_foundations`, `test_mock_interview_consent`,
`test_mock_interview_privacy`, `test_sentry_privacy`; worker `test_interview_no_langfuse`.
**Open, owner:** provider terms on data use, retention and region; wording of the AI notice; tracing of AI features other than interviews (D9).

## 9. Face recognition

- `FACE_ENABLED` is off by default, and the worker refuses to start in production when it is on.
- The production template has its own check, which fails if somebody switches it on without explicit approval.
- Biometric data needs consent, a retention rule and a legal review first. None of these is done.
- **Do not enable it to try it out with real people.**

**TEST:** `test_recruiter_face_authz`, `test_deploy_policy`; worker `test_face_config`, `test_face_tenant_filter`.

## 10. Audit log

- `record_audit` saves who did what and when, in the same transaction as the change. If the change fails, there is no entry.
- Covered: users and roles, academic structure, grades and results, leave, placement, AI consent, grants, institute activation.
- Only an admin reads it, and only for their own institute. Search and export belong to the Oversight module.
- Never write passwords, tokens or AI content into an entry.
- **Limits:** not every action is recorded, and entries are protected by the application, not by the database. A stricter database rule is **recommended**.

**TEST:** `test_oversight_ca10`, `test_mock_interview_admin`, `test_campus_features`.

## 11. Secrets and settings

1. Secrets live in the host's settings, never in Git, documents, chat or screenshots. Only `*.example` templates are committed.
2. Anything starting with `NEXT_PUBLIC_` is readable by every visitor. Never put a secret there.
3. Use a different secret for each purpose and environment.
4. In production mode the backend and the worker check their settings and refuse to start with weak or missing ones. Messages name the setting, never its value.
5. New backend settings must be registered in the `deploy/` files; `test_deploy_policy` checks this.
6. Read setting **names** only. Do not print values, not even while looking for a fault.
7. Migrations use a separate connection setting from the running application.
8. If a secret may have been seen, replace it. Deleting the text is not enough.

CI scans the whole Git history for secrets. Reviewed false alarms are listed one by one in `.gitleaksignore`.
**PLANNED:** no regular schedule for replacing secrets is recorded.

## 12. Background jobs

- A job receives record IDs and the institute ID, not document text or passwords.
- It opens its own database session, sets the institute first, and runs with the application's restricted role.
- Consent is checked again before evidence is scored.
- Without Redis, jobs run in the web process and can be lost on a restart. The user's record stays; only the AI result is missing.
- If Redis is used, it needs its own password and must not be reachable from the internet.
- **NOT VERIFIED:** the separate job worker on a hosted system.

**TEST:** `test_jobs_queue`, `test_moat`, `test_career_intelligence`.

## 13. Student code

No student code is ever executed. The coding round only reads it. `code-runner/` is a separate project, not connected, and must stay off until
its security gates pass: [runbook](mock-interview/runbooks/code-runner.md). Run its escape tests only on a host that meets the runbook's conditions.

## 14. Security testing

| Check | Where | Blocks a merge? |
|---|---|---|
| Backend, worker and frontend tests | CI | Fails the run |
| Row-level security and API tests on PostgreSQL | CI | Fails the run |
| Production template rules | CI | Fails the run |
| Secret scan of the full history | CI | Fails the run |
| Dependency audit | CI | **Report only** |
| Browser tests | By hand, local stack | No |
| Live AI, live Storage, hosted system | By hand, with approval | No |

"Fails the run" stops a merge only if GitHub's branch rules require it. That setting is **NOT VERIFIED**.
Results and dates: [PROJECT_STATE.md](PROJECT_STATE.md#recorded-test-evidence).

## 15. Known gaps

Described by area on purpose. Status: [KNOWN_ISSUES.md](KNOWN_ISSUES.md); order of work: [ROADMAP.md](ROADMAP.md).

| Area | Gap | Kind |
|---|---|---|
| Hosted checks | Two-institute isolation, role permissions, privileges, Storage settings and feature flags | NOT VERIFIED |
| Accounts | Stronger sign-in protection, password recovery and session management; the newer password rules are behind a flag | PLANNED |
| Institute sign-up | Reviewed onboarding is built but off by default | Owner decision |
| Dependencies | Reported advisories need review, including the JWT library | PLANNED |
| Files | Size limit in the bucket, malware scan | NOT VERIFIED / PLANNED |
| Rate limits | Shared limits need Redis; proxy settings to be measured on the host | NOT VERIFIED |
| Doubts forum | Teachers see all sections of their institute | Open |
| Audit log | Coverage, and protection inside the database | PLANNED |
| Alerts | No e-mail alerts are set up | PLANNED |
| Privacy | Privacy notice, terms, institute data agreement, AI provider terms | Owner / legal |
| Independent review | No external audit or penetration test | PLANNED |

## 16. Incidents and recovery

No contact list, response times or legal notification process is recorded. The owner must decide these before a pilot.

| Step | Principle |
|---|---|
| 1. Limit the damage | Use the smallest switch that works: one AI feature, one module, one user, one institute. A redeploy is needed for `NEXT_PUBLIC_` flags |
| 2. Keep the evidence | Note times, request IDs and the deployed commit. Do not delete logs or rows |
| 3. Protect people's data | Do not copy personal data, passwords or AI content into tickets or chat |
| 4. Replace secrets | Replace any secret that may be exposed, at its source. Changing the token signing key signs everybody out |
| 5. Correct | Write a tested fix. For the database, add a new migration; never downgrade a hosted database |
| 6. Recover data | Restore into a **new** database and compare. Never over a live one |
| 7. Tell people | The owner decides who must be told, with legal advice where personal data is involved |
| 8. Learn | Record the cause and add a test |

| Situation | Procedure |
|---|---|
| Failed AI interview, worker down | [Incident investigation](mock-interview/runbooks/incident-investigation.md) |
| AI provider failure | [Provider outage](mock-interview/runbooks/provider-outage-circuit-breaker.md) |
| Failed release or migration | [Recovery and forward fix](../deploy/README.md#recovery-and-forward-fix) |
| Data loss | [Backup and recovery](mock-interview/runbooks/backup-restore.md). Restoring into a hosted project is **NOT VERIFIED** |

## 17. Checklist for a change

- [ ] Role, ownership, institute and flag are checked in the backend, and another institute gets 404.
- [ ] A new institute table follows [the table rules](DATABASE.md#8-migration-rules); PostgreSQL tests cover it.
- [ ] Code that opens its own database session sets the institute first.
- [ ] A new AI call passes consent and `ai_governance`.
- [ ] A sensitive change writes an audit entry in the same commit to the database.
- [ ] Logs, errors, tests and documents hold no secrets or personal data.
- [ ] New features are off by default. Mind the [exception for mock interviews](MODULES.md#3-flags-that-are-easy-to-misread).
