# CampusAI — Database

**Written:** 2026-12-25, from the models and migrations at `13b5378`. No database was contacted to write this page.

| For | Read |
|---|---|
| System parts and request flow | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Which module uses which table | [MODULES.md](MODULES.md) |
| Releasing a migration, and recovering | [deploy/README.md](../deploy/README.md) |
| Backup and restore steps | [backup-restore.md](mock-interview/runbooks/backup-restore.md) |

Labels: **REPO** (verified from repository), **STAGING** (user-confirmed staging evidence), **TEST** (automated test coverage),
**NOT VERIFIED**, **INFERRED**. They are defined in [ARCHITECTURE.md](ARCHITECTURE.md#how-statements-are-labelled).

## 1. Key facts

| Fact | Value | Label |
|---|---|---|
| Engine | PostgreSQL. Local and CI images use 16; staging is Supabase PostgreSQL 17 | **REPO**; staging version as recorded |
| Access layer | SQLAlchemy 2 (synchronous) with psycopg | **REPO** |
| Migrations in the code | 74, one unbroken chain, one head: `a7c9e1f3b5d8` | **REPO** |
| Tables defined by the models | 97, of which 91 have `tenant_id` | **REPO** |
| Staging revision | `a7c9e1f3b5d8` | **STAGING**: migration output, 2026-12-24 |
| Staging objects | 98 tables, 1109 columns, 441 indexes, 547 constraints, 93 policies | **STAGING**: same output |
| Staging data after the migration | 55 existing tables compared, 0 rows missing, 0 changed | **STAGING**: same output |
| Independent check of the staging database since then | — | **NOT VERIFIED** |

### Why 97 and 98?

The two numbers count different things, and the difference has **not been checked on staging**.

- **97** is the number of tables in the SQLAlchemy models (**REPO**).
- **98** is the number of tables in the database that the staging run printed (**STAGING**).
- **What is known:** Alembic keeps its own table, `alembic_version`, which has no model. In the local rehearsal, the 98 tables included it
  ([record](../deploy/README.md#staging-migration-record-december-2026)).
- **What is only INFERRED:** that `alembic_version` is also the one extra table on staging. The output gave a count, not names.
- **To verify:** list the table names in staging's `public` schema (read-only, by the owner) and compare them with the 97 model tables.
  Expect exactly one extra name. Any other result needs investigation.

## 2. Table groups

**REPO.** Each group is one file in `backend/app/models/`. A star marks a table without `tenant_id`.

| Model file | Count | Tables |
|---|---|---|
| `identity` | 4 | `tenants`*, `users`, `refresh_tokens`, `tenant_invites` |
| `academics` | 6 | `departments`, `sections`, `subjects`, `results`, `attendance_records`, `face_enrollments`* |
| `engagement` | 8 | `announcements`, `assignments`, `submissions`, `materials`, `doubts`, `doubt_answers`, `answer_votes`, `calendar_events` |
| `operations` | 5 | `audit_logs`, `leave_requests`, `timetable_entries`, `leads`, `feedback` |
| `careers` | 6 | `skills`, `projects`, `project_members`, `internships`, `extracurriculars`, `resumes` |
| `notifications` | 1 | `notifications` |
| `mentor` | 2 | `mentor_conversations`, `mentor_messages` |
| `placement` | 6 | `drives`, `applications`, `offers`, `recruiters`, `recruiter_users`, `recruiter_invites` |
| `placement_management` | 4 | `student_placement_profiles`, `placement_drive_settings`, `placement_drive_departments`, `placement_application_events` |
| `placement_campaigns` | 2 | `placement_campaigns`, `placement_campaign_students` |
| `placement_recruitment` | 12 | `placement_company_profiles`, `placement_recruiter_contacts`, `placement_drive_details`, `placement_application_snapshots`, `placement_rounds`, `placement_round_candidates`, `placement_activity_events`, `placement_records`, `placement_notification_log`, `placement_offer_upgrades`, `placement_department_viewers`, `placement_principal_viewers` |
| `institute_admin` | 8 | `institute_profiles`, `academic_years`, `academic_terms`, `batches`, `faculty_subject_assignments`, `faculty_section_assignments`, `student_enrollments`, `student_progression_runs` |
| `classroom` | 5 | `attendance_corrections`, `submission_revisions`, `submission_attachments`, `grade_events`, `result_events` |
| `student_experience` | 1 | `student_profiles` |
| `lecture_adjustment` | 3 | `lecture_adjustments`, `lecture_adjustment_offers`, `lecture_adjustment_events` |
| `career_intelligence` | 8 | `career_ai_consents`, `career_knowledge_documents`, `career_knowledge_chunks`, `career_message_annotations`, `career_resume_drafts`, `career_ats_analyses`, `career_proof_assessments`, `career_roadmaps` |
| `mock_interview` | 4 | `mock_interview_sessions`, `mock_interview_turns`, `mock_interview_reports`, `mock_interview_consents` |
| `mock_interview_coding` | 3 | `mock_interview_code_submissions`, `mock_interview_code_attempts`, `mock_interview_code_reviews` |
| `mock_interview_company` | 1 | `mock_interview_company_profiles` |
| `ai_operations` | 3 | `ai_usage_events`, `ai_feature_controls`, `ai_platform_usage_daily`* |
| `oversight` | 2 | `oversight_principal_grants`, `oversight_department_grants` |
| `platform` | 3 | `platform_operators`*, `institute_applications`*, `institute_application_events`* |

Outside the tables, the migrations also create:
- the schema `app` with the function `app.current_tenant_id()`, which the tenant policies call;
- a trigger on `tenants` that records when an institute was deactivated (`app.stamp_tenant_deactivation()`).

Vectors are in Qdrant and files are in Supabase Storage, not in PostgreSQL.

## 3. Migration chain

**REPO.** Every migration has one parent; there are no branches or merges.

| Group | Count | From → to | Content |
|---|---|---|---|
| Core campus | 26 | `e40f52fb6405` → `b2c3d4e5f6a7` | Users, academics, attendance, skills, drives, forum, timetable, leave, recruiters, résumés |
| Several institutes | 14 | `6357ee539628` → `a9b0c1d2e3f4` | `tenants`, invitations, `tenant_id` on existing tables |
| Row-level security | 4 | `b1c2d3e4f5a6` → `d4e5f6a7b8c9` | Tenant function and the first policies |
| Sessions, mentor, notifications, hardening | 8 | `f9a1b2c3d4e5` → `a7c3e9d2b4f1` | Refresh tokens, hashed invitations, student approval |
| Mock interview and AI ledger | 6 | `b4d8f2a6c9e1` → `b6d8f0a2c4e3` | Interviews, usage, controls, coding, company profiles |
| Placement Hub, AI platform limits | 4 | `c8e2a4f6b1d9` → `f3a5c7e9b1d2` | Placement management, campaigns, daily platform counter |
| CA phases | 9 | `b8d4f6a2c1e3` → `d4f6a8c0e2b3` | Passwords, administration, classroom, student, recruitment, career AI, consent, oversight |
| Milestone 2 | 3 | `e5a7c9d1f3b6` → `a7c9e1f3b5d8` | Session and institute lifecycle, onboarding, lecture adjustments |

Staging moved from `f3a5c7e9b1d2` to the head with the last 12 migrations (**STAGING**).

Three migrations commit part of their work separately: `d9f1a3c5e7b2`, `f8b2c4d6e1a3` and `a3c5e7f9b1d2`. So a failed run can stop at a
revision in between; it is not always all or nothing.

## 4. Database roles

| Role | Purpose | Limits | Label |
|---|---|---|---|
| `postgres` | Supabase administration: backups, read-only checks | Bypasses row-level security. Does not own the application tables, so it is not used for migrations | **STAGING**, recorded in [deploy/README.md](../deploy/README.md#database-roles-staging) |
| `campus_owner` | Owns the tables, types and schema `app`; runs migrations | Row-level security is forced on it too, so it cannot make a full backup | Same |
| `app_user` | The running application | Reads and writes rows only. Not a superuser, no bypass, owns nothing | Same; the rule is also in **REPO** |

- The application uses `DATABASE_URL`; Alembic uses `MIGRATION_DATABASE_URL`. If the second is missing, Alembic falls back to the first.
- In production mode the backend refuses to start if its role is a superuser or bypasses row-level security (**REPO**, **TEST** `test_runtime_role`).
- `campus_owner` exists only on staging. No script in this repository creates it. CI uses `postgres` as the owner.

### Default privileges and sequences

**REPO** (`backend/scripts/app_role.template.sql`; its own header calls it an unverified draft, but CI uses it to build the test role):

| Object | `app_user` receives |
|---|---|
| Schemas `public` and `app` | `USAGE` |
| Tables | `SELECT`, `INSERT`, `UPDATE`, `DELETE` |
| Sequences (automatic IDs) | `USAGE`, `SELECT` |
| `alembic_version` | `SELECT` only |
| `app.current_tenant_id()` | `EXECUTE` |

- **Migrations contain no `GRANT` statements.** New tables and sequences are usable only because of the owner's default privileges.
- Default privileges belong to the role that creates the object. If another role runs a migration, `app_user` gets no access to the new tables.
- The template assumes the owner is `postgres`. Where `campus_owner` exists, pass `owner_role=campus_owner`.
- **STAGING:** the owner's check of 2026-12-24 reported that `campus_owner`'s default privileges were ready, and the migration
  script's own checks passed. **NOT VERIFIED:** an independent list of every table and sequence privilege after the migration.

## 5. Institute isolation

**REPO**

1. `get_current_user` finds the user and calls `set_current_tenant` for the request's session.
2. The value `app.current_tenant_id` is set for the current transaction only, so it cannot leak through the connection pool.
3. An `after_begin` listener sets it again for each new transaction, because a commit may switch the connection.
4. Each policy allows a row only if `tenant_id = app.current_tenant_id()`, for reading and for writing. With no institute set, no
   row is visible.

Queries also filter by `tenant_id` in the code. Keep both: SQLite tests and the local Docker stack do not apply row-level security.

### Policies

**REPO**, from the models and the reviewed lists in `backend/tests/test_rls_catalog_ca01.py`:

| Group | Tables | Protection |
|---|---|---|
| Standard | 86 | `ENABLE` + `FORCE` row-level security and one `tenant_isolation` policy |
| Reviewed: has `tenant_id`, no standard policy | 5 | `users`, `refresh_tokens`, `tenant_invites`, `leads`, `feedback` |
| Reviewed: platform tables with their own policy | 4 | `ai_platform_usage_daily`, `institute_applications`, `institute_application_events`, `platform_operators` |
| Reviewed: no row-level security | 2 | `tenants`, `face_enrollments` |
| Migration bookkeeping | 1 | `alembic_version` |

The first four rows add up to the 97 model tables.

| Exception | Why | What protects it instead |
|---|---|---|
| `users` | Login must find an e-mail before the institute is known | Look users up by ID only through `get_scoped_user` |
| `refresh_tokens` | Refresh happens before the institute is known. The policy is open, and security is enabled but not forced | Rows are found by the hash of a secret token |
| `tenant_invites` | Accepted before sign-in | Token hash; staff routes filter by institute |
| `leads`, `feedback` | Public forms have no institute | Admin routes filter by institute |
| `tenants` | The list of institutes itself | Code only |
| `face_enrollments` | Belongs to a student, no `tenant_id` | Code checks the student's institute |
| `ai_platform_usage_daily` | One counter for the whole platform | Visible only while the AI limits code sets `app.ai_platform_counter` |
| `institute_applications` and its events | Applicants have no institute yet | Visible only while the onboarding service sets `app.platform_onboarding` |
| `platform_operators` | Decides who runs the platform | Everyone may read; only the role that ran the migration may write |
| `recruiter_invites` (extra policy) | A recruiter opens an invitation before sign-in | Shows only the pending invitation whose hash is supplied |

**93 policies** = 86 standard + 7 special ones (`platform_operators` has two; `refresh_tokens`, `ai_platform_usage_daily`, both application
tables and `recruiter_invites` have one each). This equals the count that staging printed. Equal counts do not prove equal content.

**TEST:** `test_rls_catalog_ca01` reads the whole catalogue and fails for any unreviewed table or policy. Further suites:
`test_rls_postgres`, the `*_rls_postgres` files and `tests_pg_api/`. They run on PostgreSQL in CI.
**NOT VERIFIED:** isolation between two real institutes on staging, for data, files and AI answers.

An optional extra step, removing `app_user`'s write privileges on `platform_operators`, has **not** been applied. The policy already refuses those writes.

## 6. Access and transaction rules

**REPO**

- One session per request, from `get_db`. It is closed when the request ends.
- Code that opens `SessionLocal()` itself (jobs, streamed answers, AI ledger) must call `set_current_tenant` before it reads tenant data.
  A scoring job without an institute does nothing.
- Services commit explicitly. Related changes, such as a new password, ended sessions and the audit entry, belong in one commit.
- Where two people may act at once, the code locks the row or updates it conditionally: password and session changes, last admin,
  offers, grading, promotions, lecture adjustments.
- For one user, take the lock through `lock_user_row` first. Login, refresh, password change and reset all follow this order.
- The database gives up connecting after 10 seconds by default (`DB_CONNECT_TIMEOUT_SECONDS`). There is **no** general limit on query time.
- Lists must use the shared paging helper (50 rows, at most 200).

## 7. Integrity and security rules

**REPO**

| Rule | How it is kept |
|---|---|
| Unique values belong to one institute | Unique constraints that include `tenant_id`, for example the department code. A user's e-mail is unique for the whole platform |
| A record cannot point to another institute | Many newer tables use foreign keys on `(id, tenant_id)`. **Not everywhere:** several placement tables use one column and rely on code and row-level security (CA-07 P13) |
| Allowed states | 15 PostgreSQL enum types, plus check constraints |
| Tokens are not readable | Refresh, invitation and application tokens are stored as SHA-256 hashes; passwords as bcrypt |
| History is kept | Audit log and event tables. The application writes them only by adding rows, but `app_user` still has the privilege to change them, so this is not enforced by the database |
| AI ledger holds no content | Counts, timing and outcome only |

Known gaps: `departments.code` has no index of its own (CA-04 L5), and attendance is one record per student per **day**, not per lecture.

## 8. Migration rules

The full procedure is in [deploy/README.md](../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval). In short:

1. Developers run Alembic only on a throwaway local database. Hosted migrations need the owner's approval and are run by the owner.
2. Migrate as `campus_owner`, on a session connection, **before** the code that needs the change is deployed.
3. Take a verified backup first, and rehearse on a local restored copy.
4. Only add: new tables, columns, indexes. Do not rename or remove what running code uses.
5. Never downgrade a hosted database. Correct a mistake with a new migration.
6. If a run fails, stop, find the current revision, and do not retry automatically.
7. A new institute table needs `tenant_id`, `ENABLE` and `FORCE` row-level security, a `tenant_isolation` policy, and types that also work on SQLite.

Migrations do not run at startup. `/health/ready` answers 503 while the database is behind the code. If the database is ahead, it reports `newer`,
which is healthy.
**Missing:** nothing in the repository sets a lock timeout for migrations.

## 9. Backup and restore limits

Source: [backup-restore.md](mock-interview/runbooks/backup-restore.md).

| Item | Status |
|---|---|
| Two staging backups (2026-12-24), each restored into a local PostgreSQL 17 without differences | Done with one-off tools that are not in this repository |
| Repository backup scripts | Drill passed locally with synthetic data. **NOT VERIFIED** against staging |
| Restore into a new hosted Supabase project | **NOT VERIFIED**; it may fail |
| Scheduled backups, destination, retention | None; owner decision D7 is open |
| Roles and privileges | Not in a dump. `app_user` can be rebuilt from the template; `campus_owner` has no script |

- Make a full backup as `postgres`. Forced row-level security stops the other roles from reading every row.
- Files in Storage are backed up separately from the database. The `career_kb` vectors are rebuilt from the code; institute document
  vectors are rebuilt by re-indexing the passages stored in PostgreSQL (**REPO**; the rebuild on a hosted system is **NOT VERIFIED**).
- Never point `pg_backup.sh` at the folder with the December backups. Its automatic clean-up would delete them once they are old enough.

## 10. Open questions

| Question | How to settle it |
|---|---|
| Is `alembic_version` the only extra table on staging? | Compare table names (section 1) |
| Do all tables and sequences on staging give `app_user` exactly the expected privileges? | Read-only privilege report, run by the owner |
| Do the policies on staging match the reviewed ones in content, not only in number? | Compare with a database built from the migrations |
| Can Supabase's `anon` and `authenticated` roles reach any application table? | Same report. Last hosted check: 2026-11-17, with 39 tables |
| What created the function `public.rls_auto_enable()`? | The local copy restored from the staging backup contains it, but no migration does. The owner checks its origin and purpose in Supabase |
| How is `postgres` related to `campus_owner`? | Two recorded observations differ; see the roles section in [deploy/README.md](../deploy/README.md#database-roles-staging) |
| Which backup method and lock timeout will the next release use? | Owner decision, then a rehearsal |
