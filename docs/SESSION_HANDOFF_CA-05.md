# Session Handoff — CA-05 — Teaching & Classroom Management

**Official name:** CA-05 — Teaching & Classroom Management (previous ID: Phase 14).
**Status:** **CA-05 — CLOSED — OWNER ACCEPTED WITH DOCUMENTED LIMITATIONS**, 2026-11-30 (§15). CA-05.1–.15 accepted;
CA-05.7 storage verified against the official **local disposable** Supabase Storage server only (not a hosted project).
Flags default **off**. Committed locally only: no push, no PR, no merge, no deployment.
**Session:** 2026-11-30.

> Do not silently continue into CA-06 (or CA-01/CA-02) from a CA-05 session.

---

## 1. Git and worktree
| Item | Value |
|---|---|
| Worktree | `<worktrees-dir>\Campus_Ai-ca-05` (new; `git worktree add -b feature/ca-05-teaching-classroom <worktrees-dir>\Campus_Ai-ca-05 220f987` — historical example; supply your own local path) |
| Branch | `feature/ca-05-teaching-classroom` (no upstream) |
| Base | `220f987` = HEAD of `feature/ca-04-institute-administration` ("docs: close CA-04 with verification evidence"); verified to contain CA-03 HEAD `2c6b93c` |
| Local commits | `c12fad4` backend, `9824790` tests, `41f8953` frontend, `5116370` docs, `a1fb016` acceptance corrections (§14), plus a docs commit for §14. Not pushed |
| Other worktrees | `<repo-root>`, `<worktrees-dir>\Campus_Ai-tenant-hardening`, `<worktrees-dir>\Campus_Ai-mock-interview`, `<worktrees-dir>\Campus_Ai-ca-04` — not modified. The CA-03 worktree's backend venv interpreter was *used* (read-only) to run Python from the CA-05 directory; `frontend/AGENTS.md` was read from the CA-03 worktree |
| Protected files | `backend/scripts/reset_password.py`, owner `CLAUDE.md` edit, `.claude/`, `docker-compose.override.yml`, `frontend/AGENTS.md`, Mock Interview Phase 7/8/9 handoffs, `.env*`, `ai-worker/qdrant_data/` — not touched; no `.env` value read |

## 2. Owner decisions taken in this session (2026-11-30)
1. **CA-05.11 resubmission:** a graded submission is **locked**; the teacher may allow **one** resubmission. On resubmit
   the previous version and its grade go to `submission_revisions`, and the new version waits for an explicit regrade.
2. **CA-05.12 results:** teachers assigned to the subject in the student's section prepare **draft** results (hidden
   from students); those teachers **or an institute admin** publish. Existing results count as already published.
   Changing a published result needs a reason and is audited (old/new kept).
3. **CA-05.14 leave/OD:** any teacher **assigned to the student's section** (section mapping or section-specific
   subject mapping) plus admins may decide; every decision is audited and notified.
4. **Flag:** `TEACHING_CLASSROOM_ENABLED` (off) **plus** `TEACHING_CLASSROOM_TENANT_IDS` (empty = no institute);
   frontend `NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED` (off).
5. **Deploy files:** the owner approved the additive registration of the three new settings in `deploy/compose.prod.yml`,
   `deploy/prod.env.example` and `deploy/check_compose_prod.py` (default off / empty; enabling needs `--approve`), as
   CA-04 did — required by `tests/test_deploy_policy.py`.

## 3. Initial gap analysis (from `220f987`)
| Area | What existed | Classification | Gap closed by |
|---|---|---|---|
| Teacher-to-section authorization | Mappings stored (CA-04.11) and helpers `assigned_section_ids/assigned_subject_ids`; **no route used them**; routes checked the tenant only (some not even that: `attendance/mark`, `section_attendance`, `photo`, `people` section lookup used `db.get(Section)` without tenant) | Backend-only helper, not enforced | CA-05.1 |
| Teacher dashboard | Generic role overview (user counts, announcements feed) | Partial; no teaching data | CA-05.2 |
| Attendance | `POST /attendance/mark` idempotent upsert; section view; student summary with leave/OD condonation | Partial: re-mark silently overwrote; no section-membership or duplicate check; rosters capped at 50 | CA-05.3/.4 |
| Assignments | create / list / submit / grade only | Partial: no draft/publish/close/archive/edit/delete; no deadline or late enforcement | CA-05.5/.6 |
| Attachments | Supabase signed upload/download, extension allow-list only; submissions could store a path in `link` | Partial: no server-side size or signature check (KNOWN_ISSUES M6) | CA-05.7 |
| Submissions (teacher) | Flat list of submissions | Partial: no pending/late state, no history | CA-05.8 |
| Grading | `PATCH /assignments/submissions/{id}/grade` | Partial: any teacher of the institute; overwrites; not audited | CA-05.9/.10 |
| Resubmission | `submit_assignment` reset marks/feedback/graded_at | **Broken** (M5) via API (UI hid the form once graded) | CA-05.11 |
| Results | `POST /academics/results` upsert | Partial: no draft/publish, silent overwrite, any teacher | CA-05.12 |
| Announcements | Admin-only, audience by role | Missing for teachers/sections | CA-05.13 |
| Leave/OD | Student apply, staff inbox, decide, bulk OD | Partial: any teacher decides any request; no audit/notification; reject reason via `window.prompt` | CA-05.14 |
| Reports | None at classroom level | Missing | CA-05.15 |
| Materials / timetable / doubts | Section-scoped, staff-wide | Not in the 15 steps; materials create/list and timetable create now also enforce the scope (flag on); doubts unchanged (§9) | — |

## 4. Step status (CA-05.1 – CA-05.15)
Vocabulary: VERIFIED / IMPLEMENTED — NEEDS VERIFICATION / IN PROGRESS / BLOCKED / NOT IMPLEMENTED / DEFERRED.
"VERIFIED" = implemented + automated SQLite tests + (where listed) real-Postgres tests + browser workflow (§10).

| Step | Status | What it does (flag on for the institute) |
|---|---|---|
| CA-05.1 Teacher-to-assigned-section authorization | **VERIFIED** | `services/classroom.py` scope: admin = whole institute; teacher = sections from section mappings or section-specific subject mappings; (section, subject) also needs a subject mapping for that section or subject-wide. Enforced on `/attendance/mark|photo|section/{id}`, `/assignments` (create, staff list, submissions, grade, submit), `/academics/results` + `subjects/{id}/results`, `/people/students?section_id=` (teachers), `/materials` (create, staff list), `/timetable` (create), `/leave` (list/get/decide/bulk-od), `/files/sign-download` (submission files) and every `/classroom` route. Out of scope → **404** with the missing-row body (no existence oracle); tenant always from the token; cross-institute ids 404. Resolves CA-04.11 |
| CA-05.2 Teacher workspace | **VERIFIED** | `GET /classroom/workspace`, `/classes`: assigned classes + subjects + roster sizes, today's timetable slots (teacher's own `timetable_entries`), active assignments, awaiting grading, pending leave in scope, today's attendance progress, deadlines (7 days), recent submissions. UI "Today" tab |
| CA-05.3 Attendance management | **VERIFIED** | Sheet `GET /classroom/sections/{id}/attendance-sheet?date=` (full roster + marks + historical leavers); marking via the existing `POST /attendance/mark` now requires section membership, no duplicates, no date > today+1. No new attendance table |
| CA-05.4 Attendance correction & audit | **VERIFIED** | `POST /classroom/attendance/{id}/correct` (reason 3–500 chars) and any status change on the sheet write `attendance_corrections` (old, new, reason, who, when) + `audit_logs attendance.correct`; history per record and per section (paginated) |
| CA-05.5 Assignment lifecycle | **VERIFIED** | `/classroom/assignments` create (draft or publish), edit, publish, close, reopen (window must accept work), archive (history kept), delete only without submissions (else 409 "archive instead"); max marks locked once grading started; students never see drafts (also on `/assignments/me`); every action audited |
| CA-05.6 Deadlines & late submission | **VERIFIED** | `late_policy` `allow` (default = today's behaviour; optional `late_until` cut-off) or `reject`; the **server clock** decides; `submissions.is_late` stored at submission time. Changing a deadline does **not** recompute `is_late` of existing submissions (documented in the UI) |
| CA-05.7 Submission attachments | **VERIFIED** (real local Supabase Storage, §14.3) | `POST /classroom/my/assignments/{id}/submit` (multipart, one file): extension allow-list (.pdf .docx .pptx .xlsx .zip .txt .png .jpg .jpeg), declared MIME must match, **content signature** check, **server-side size cap** `CLASSROOM_ATTACHMENT_MAX_BYTES` (10 MB), server-built path `{tenant}/submission/{student}/{uuid}-{safe name}`, upload through the API with the service key (`storage.upload_object`, never overwrites), object removed if the DB write fails (orphan cleanup), downloads via `POST /classroom/attachments/{id}/download` (owner student or authorized staff; 404 otherwise; 503/502 handled). Old versions' files kept. Verified with a fake store (SQLite suite) **and against the official Supabase Storage server running locally (§14.3)** |
| CA-05.8 Student submission management | **VERIFIED** | `GET /classroom/assignments/{id}/submissions?state=pending|submitted|late|graded` — every section student (plus leavers who submitted), paginated; detail with versions, grade history, attachments; one student never sees another's work |
| CA-05.9 Grading & feedback | **VERIFIED** | `POST /classroom/submissions/{id}/grade` (also the legacy PATCH route): marks 0..max, feedback, `grade_events`, audit, notification; row lock (`SELECT … FOR UPDATE`) — two concurrent graders: one 200, one 409 (proven on Postgres) |
| CA-05.10 Grade correction & audit | **VERIFIED** | `POST /classroom/submissions/{id}/correct-grade` with reason + optional `expected_marks` (stale edit → 409); old/new marks and feedback in `grade_events`; audited; original grading event kept |
| CA-05.11 Graded submission protection | **VERIFIED** | M5 fixed (flag on): graded submission locked (409) unless the teacher allowed one resubmission (`POST …/resubmission`); resubmission archives the version with its grade in `submission_revisions`; regrade recorded as `regrade`. Regression tests on SQLite and Postgres |
| CA-05.12 Result publishing & correction | **VERIFIED** | `results.status` draft/published (existing rows published); `/classroom/results` draft save, `/results/publish` (subject + section), `/results/{id}/correct` (reason, stale check), `/results/{id}/history` (`result_events`); students and every CGPA computation (academics summary, analytics, mentor, placement, résumé, placement management) read **published** only; publish notifies the students; legacy `POST /academics/results` saves drafts and refuses published rows (409) |
| CA-05.13 Teacher section announcements | **VERIFIED** | `announcements.section_id/status`; `/classroom/announcements` create/edit/publish/archive (author or admin, own sections), notifications to that section's students on publish; `GET /announcements` lists only published posts and section posts only to that section's students (and admins) |
| CA-05.14 Leave/OD decision workflow | **VERIFIED** | Teachers see/decide only their sections' requests (row lock; 404 otherwise); rejection needs a reason; decision audited (`leave.approved|rejected`) and notified (`leave_decision`); bulk OD skips other sections; TPO/admin access unchanged; UI reason inline (no `window.prompt`) |
| CA-05.15 Classroom reports & acceptance | **VERIFIED** | `/classroom/reports/attendance` (per student, date range), `/reports/assignments` (submitted/late/graded/awaiting/missing), `/reports/grading-queue`, `/reports/results`; all scoped and paginated with `X-Total-Count`; workflows A–I (§10) |

## 5. Backend changes
- **New:** `app/models/classroom.py` (5 models), `app/schemas/classroom.py`, `app/services/classroom.py` (flag gate,
  scope, authorization helpers, attendance change, deadline window, attachment validation, submit/grade/correct/
  resubmission, results draft/publish/correct), `app/routers/classroom.py` (38 routes under `/v1/classroom` +
  unversioned alias; router dependencies `apply_tenant_guc` + flag gate → 404 when off).
- **Changed (all behaviour changes only when the feature is on for the institute, except where noted):**
  `core/config.py` (3 settings), `models/engagement.py` / `academics.py` (additive columns), `models/enums.py`
  (2 notification-type constants), `routers/attendance.py`, `assignments.py`, `academics.py`, `leaveod.py`,
  `people.py`, `materials.py`, `timetable.py`, `files.py` (guards); `storage.py` (`upload_object`, `delete_object`,
  used only by CA-05). **Always-on but no-op for existing data:** drafts excluded from `/assignments/me`, draft results
  excluded from student results / CGPA (`analytics`, `mentor`, `placement`, `resume`, `placement_management`),
  `GET /announcements` lists `published` only and section posts only to that section (every pre-CA-05 row is
  published and institute-wide).
- No existing response schema, table, column or env var changed or removed.

## 6. Database — migration `d5e8f2a4c6b7` (revises `c4a7e1d2b3f5`; 65 revisions)
- **New tenant tables** (ENABLE + FORCE RLS, `tenant_isolation` policy; privileges via the owner's default
  privileges): `attendance_corrections`, `submission_revisions` (unique submission+revision), `grade_events`
  (CHECK kind), `submission_attachments` (unique object path), `result_events` (CHECK kind). They cascade only with
  their parent row; whole-institute deletion works.
- **New columns:** `assignments.status` ('published'), `late_policy` ('allow'), `late_until`, `published_at`,
  `closed_at`, `archived_at`, `updated_at`; `submissions.revision_no` (1), `is_late`, `resubmission_allowed` (false);
  `results.status` ('published'), `published_at`, `published_by_id`, `updated_at`; `announcements.section_id`
  (NO ACTION), `status` ('published'), `updated_at`, `published_at`, `archived_at`. Indexes on the status columns and
  `announcements.section_id`.
- Downgrade drops only the CA-05 tables/columns (verified: existing rows preserved).
- The full migration chain cannot run on SQLite (pre-existing: revision `e02c190425d7` alters constraints without batch
  mode); the CA-05 revision itself was verified down/up on SQLite (`create_all` + `stamp head`) and on PostgreSQL 16.

## 7. API endpoints (`/v1/classroom`, flag-gated; staff = teacher or admin, scoped)
Workspace `GET /workspace`, `GET /classes`, `GET /sections/{id}/roster` · Attendance `GET /sections/{id}/attendance-sheet`,
`POST /attendance/{id}/correct`, `GET /attendance/{id}/history`, `GET /sections/{id}/attendance/corrections` ·
Assignments `GET|POST /assignments`, `GET|PATCH|DELETE /assignments/{id}`, `POST /assignments/{id}/publish|close|reopen|archive`,
`GET /assignments/{id}/submissions` · Submissions `GET /submissions/{id}`, `POST /submissions/{id}/grade|correct-grade|resubmission` ·
Files `POST /attachments/{id}/download` (student owner or staff) · Student `GET /my/assignments/{id}`,
`POST /my/assignments/{id}/submit` (multipart) · Results `GET|POST /results`, `POST /results/publish`,
`POST /results/{id}/correct`, `GET /results/{id}/history` · Announcements `GET|POST /announcements`,
`PATCH /announcements/{id}`, `POST /announcements/{id}/publish|archive` · Reports `GET /reports/attendance|assignments|grading-queue|results`.

## 8. Frontend changes
- **New:** `src/app/dashboard/classroom/page.tsx` (teachers + admins; build flag; detects the server flag via 404),
  `src/components/classroom/` — `classroomCore.ts` (pure helpers), `classroomApi.ts` (types), `shared.tsx`
  (paginated hook with `X-Total-Count`, pager, pickers, signed-URL download), panels `Workspace`, `Attendance`,
  `Assignments` (lifecycle + grading + corrections + resubmission + history), `Results`, `Announcements`, `Reports`,
  and `StudentSubmitBox` (student: deadline/late state, one file, lock after grading, versions).
- **Changed:** `AppShell.tsx` ("Classroom" nav for teacher/admin with the flag), `AssignmentStudentPanel.tsx` (flag on:
  each card opens the classroom box, falls back to the old form on 404), `LeaveStaffPanel.tsx` (inline rejection
  reason, required in CA-05 builds; replaces `window.prompt`).
- Reuses the CA-04 UI kit (`components/institute-admin/ui.tsx`) and `components/ui/states.tsx`; inline confirmations
  (no `window.confirm`); no browser storage; no mock data.

## 9. Feature flags and rollout order
Backend `TEACHING_CLASSROOM_ENABLED=false`, `TEACHING_CLASSROOM_TENANT_IDS=` (empty/invalid = no institute),
`CLASSROOM_ATTACHMENT_MAX_BYTES=10485760`; frontend build `NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED=false`.
Rollout: (1) apply migration `d5e8f2a4c6b7` (additive; flag-off behaviour unchanged); (2) with `INSTITUTE_ADMIN_ENABLED`
create the institute's faculty mappings — **an institute with no mappings leaves its teachers with no classroom
access once enabled**; (3) list the institute in `TEACHING_CLASSROOM_TENANT_IDS` and turn the backend flag on;
(4) build the frontend with the flag. Flag-off and flag-on behaviour are both tested.

## 10. Test evidence (exact)
### 10.1 Targeted (during implementation)
| Command | Result |
|---|---|
| `pytest tests/test_classroom.py` (SQLite) | 25 passed (first run and after the review fixes) |
| Related regression: analytics, csrf, files, notifications, student approval, tenant/users isolation, deploy policy, versioning, rbac, rls | 98 passed |
| `test_institute_admin.py` + `test_password_management.py`; placement management ×2 | 74 passed; 58 passed |
| `tests_pg_api/test_classroom_pg.py` (real PG, app_user) | 3 passed (twice) |
| `tests/test_rls_postgres.py` with the 5 new tables | 4 passed |
| Autogenerate diff (models vs migrated PG) | 1 diff, pre-existing `ix_departments_code`; 0 CA-05 |
| SQLite CA-05 down/up with data | passed |
| `node --test tests/unit/classroom.test.mjs` | 17/17, then 18/18 after the review fixes |
| Browser dry runs of `e2e/classroom.spec.ts` | found and fixed 2 UI bugs (correction history did not refresh; submission notice lost by a list reload) + test-selector fixes; then 4/4 |

### 10.2 Final verification (queued; sequential, foreground; every exit code recorded)
Disposable PostgreSQL **16.16** container (CI-pinned `postgres:16@sha256:63e83b5a…`, `127.0.0.1:55435`, no volume,
random throwaway passwords) prepared with `scripts/ci/pg_suite_setup.sh` (`PG_DISPOSABLE=yes`, NOBYPASSRLS `app_user`,
`EXPECT_SYSID` guard). Long suites ran one whole file per pytest process (own JUnit XML), in consecutive foreground
batches; file lists came from `--collect-only`, so no file was duplicated or omitted. No application code changed
after suite 1 began.

| # | Suite | Result |
|---|---|---|
| 1 | Full backend (SQLite) — 979 collected, 68 files | **945 passed, 0 failed, 0 errors, 34 skipped**; 68/68 files exit 0. Skips = the 34 opt-in PG RLS tests (`RLS_TEST_DATABASE_URL` unset) → suite 3 |
| 2 | Complete `tests_pg_api` — 258 collected, 24 files | **256 passed, 0 failed, 2 skipped** (`test_core_flows.py` queue tests, `RQ_TEST_REDIS_URL` unset); 24/24 exit 0. **Then** the 2 skipped tests were run against a disposable Redis 7 container (`127.0.0.1:56379`, no volume): **2 passed** |
| 3 | PG RLS + tenant isolation: 6 `*_rls_postgres.py` + `test_rls.py`, `test_tenant_isolation.py`, `test_users_tenant_isolation.py` | **54 passed, 0 failed, 0 skipped**, exit 0 (the permanent catalog test now includes the 5 CA-05 tables) |
| 4 | PG migration on a fresh DB with data | upgrade to `c4a7e1d2b3f5` → seed legacy rows → upgrade head (defaults on existing rows; RLS enabled 5/5, forced 5/5, policies 5/5; CHECK enforced) → downgrade -1 (existing rows preserved, CA-05 tables/columns gone) → upgrade head; section with history not deletable (NO ACTION); whole-institute cascade succeeds — exit 0 |
| 5 | Frontend unit (`npm run test:unit`) | **264/264**, exit 0 |
| 6 | `npx tsc --noEmit` | exit 0, no output |
| 7 | `npm run lint` | exit 0 — 0 errors, 2 pre-existing warnings (`e2e/smoke.spec.ts`) |
| 8 | Playwright (1.61.1, Chromium 1228, clean `next build` with `NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED=true`) against `uvicorn` (development, random secrets, `app_user` on a separate disposable `campus_e2e` database, both flags on for the 2 synthetic institutes) | `e2e/smoke.spec.ts` **4 passed** (44 pages, 4 roles, "No JS crash / error-boundary / 4xx-5xx"); `e2e/classroom.spec.ts` **4 passed**; `e2e/institute-admin.spec.ts` (CA-04 regression) **2 passed** |

Not run: `csrf-browser`, `real-integration`, `recruiter-invite-and-offers`, `resume-file` (opt-in `E2E_REAL` specs of
other phases), `demo-capture` (documentation screenshots). All servers stopped, containers removed, throwaway
credentials deleted.

### 10.3 Manual acceptance workflows (executed as Playwright browser workflows + API probes, synthetic data)
| Workflow | Outcome |
|---|---|
| A Teacher authorization | PASSED — Teacher A sees only CSE-A; direct API calls on CSE-B → 404; Teacher B reaches CSE-B |
| B Attendance | PASSED — mark, save, correct with reason, history shows old → new and the reason |
| C Assignment lifecycle | PASSED — draft hidden from student, publish, student submits, teacher grades, student sees score, close, history kept, Teacher B 404 |
| D Submission & grading protection | PASSED — invalid file type rejected in the UI; locked after grading (API 409); audited correction; one resubmission allowed; old graded version in history; regrade. *Successful file upload/download not exercised in the browser (no storage configured) — covered by SQLite tests with a fake store* |
| E Results | PASSED — draft → publish (confirmation) → audited correction |
| F Announcements | PASSED — section post visible to CSE-A students (UI + API), not to the CSE-B student or the other institute |
| G Leave/OD | PASSED — unassigned teacher 404; assigned teacher rejects with required reason; student sees `rejected` |
| H Tenant isolation | PASSED — other institute's admin/teacher get 404 on roster, attendance, leave decision; no announcement leakage (plus suites 2/3) |
| I Legacy compatibility | PASSED — smoke 44 pages, CA-04 workflow 2/2, full backend suite incl. CA-03 password tests (CA-03 browser flows not repeated) |

## 11. Known issues and limitations
> Items 1–3 of the original list were resolved by the owner's acceptance corrections (§14). Remaining:

1. CA-05.7 was verified against the official Supabase Storage **server** run locally (`supabase/storage-api`
   v1.11.13), not a hosted Supabase project; the hosted bucket's own size limit (M6, legacy signed-URL routes) is
   still unverified.
2. Teacher-to-section scoping (including the student list) applies, like every CA-05.1 rule, only while the feature is
   on for the institute; with it off the legacy listing is unchanged (an institute without mappings would otherwise
   lock its teachers out). Doubts are not scoped (not in CA-05).
3. With the feature off a graded submission is locked and **no UI can unlock it** (the resubmission permission is a
   CA-05 route); the legacy student UI already hid the form for graded work.
4. Changing a deadline does not recompute `is_late` of existing submissions (by design; shown in the UI).
5. Result scope follows the student's **current** section: if a student moves, only an admin (or a teacher of the new
   section with that subject) can correct older results.
6. Attendance report shows raw marks; leave/OD condonation stays on the student's own summary.
7. Workspace lists at most 200 sections (admins); attendance sheet loads at most 1 000 students.
8. One file per submission version. Legacy submission rows may hold non-http links; the new UI shows them as text.
9. Inherited, unchanged: OQ-1 (inactive institute login), legacy Users/Departments 50-row pages, no promotion undo,
   missing `ix_departments_code`.

## 12. Deferred / unresolved
- Release steps (push, PR, merge, migration on real databases, per-environment flags) — not authorized.

## 13. Owner decision required
> **Resolved 2026-11-30:** the owner approved closure — see §15.

1. Approve and close CA-05 (status READY FOR OWNER APPROVAL; full suites of §10.2 predate the §14 corrections, which
   were verified with targeted tests as instructed).
2. **Next phase: CA-06 — Student Experience & Lifecycle** (not started; needs separate approval).

## 14. Final acceptance corrections (owner instruction, 2026-11-30)
### 14.1 Teacher student-list authorization (mandatory security fix)
`GET /people/students`: with the feature on, a teacher is always restricted to assigned sections — **with or without**
`?section_id`; a teacher with no assignment gets an empty list; `X-Total-Count` counts only visible students; another
teacher's section and another institute's section are 404. Admin and TPO keep the institute-wide list; students stay
403. Another institute's `section_id` is now 404 for every role (before: an empty 200), feature on or off.
### 14.2 Graded submission protection in the legacy path (mandatory data-integrity fix)
The feature-off `POST /assignments/{id}/submit` now runs through the same service in `legacy` mode: legacy validation
and response unchanged (text or link, any link format, no deadline enforcement), but a **graded submission is locked
(409; marks, feedback, grader and timestamp untouched)** and every earlier version of an ungraded resubmission is kept
in `submission_revisions`. The legacy grading route still works (including regrading by staff of the institute), but
every grade and every overwrite of an existing grade is recorded in `grade_events` (old/new marks and feedback) and in
`audit_logs`. The unreachable grade-erasing code was removed. A labelling bug found by the new tests was fixed:
`regrade` now means "graded before" (previously any later version's first grade was labelled `regrade`).
### 14.3 Real storage verification (CA-05.7)
No hosted development Supabase project was available, so the owner-permitted alternative was used: a **local, disposable
Supabase Storage stack** — official `supabase/storage-api:v1.11.13` on `supabase/postgres:15.1.1.78`, behind an
nginx gateway exposing `/storage/v1` on `127.0.0.1:54321`, private Docker network, no volumes, random throwaway JWT
secret/keys (never printed), private bucket `ca05-synthetic`, synthetic data only. Opt-in test
`backend/tests/test_classroom_storage_live.py` (skipped unless `STORAGE_LIVE_TEST_URL/_SERVICE_KEY/_BUCKET` are set;
refuses any non-localhost URL): **2 passed** — real upload (bytes and sha256 read back from storage), authorized
download via real signed URLs (owner, assigned teacher, admin), refusal for other student / other teacher / unassigned
teacher / other institute (404) and through the legacy `/files/sign-download` (403), signed URL re-pointed at another
object refused by storage, bucket not publicly readable, existing object not overwritable, MIME/extension/signature
rejections (415) and server-side size limit (413) with nothing stored, orphan removed when the DB write fails.
Storage then held exactly the 3 expected objects. All containers, the network and the keys were removed afterwards.
### 14.4 Product decisions recorded (owner)
1. Assignment grades and feedback become visible to the student **immediately after grading**.
2. Subject-level final results keep their **separate draft → publish** workflow.
3. Late status is decided **at submission time**; later deadline edits never rewrite it. There is no route that edits
   late status; any future explicit correction must be audited.
### 14.5 Targeted test evidence (corrections only; the §10.2 full-suite evidence covers the earlier code version)
| Command | Result |
|---|---|
| `pytest tests/test_classroom.py` (SQLite; +4 tests: listing flag on/off, resubmission protection flag off/on) | **29 passed**, exit 0 (first run: 2 failed on the `regrade` labelling bug → fixed → 29/29) |
| SQLite: `test_student_approval`, `test_users_tenant_isolation`, `test_tenant_isolation`, `test_rbac`, `test_files`, `test_deploy_policy` | **50 passed**, exit 0 |
| Disposable PostgreSQL 16.16 (CI-pinned image, `pg_suite_setup.sh`): `tests_pg_api/test_classroom_pg.py` (+2: listing filtered/unfiltered incl. no-mapping teacher; legacy resubmission protection), `test_core_flows.py` (assignment flow), `test_cross_tenant_parent_ids.py` | **53 passed, 0 failed, 2 skipped** (the 2 Redis queue tests, unaffected; passed on a disposable Redis in §10.2) |
| `pytest tests/test_classroom_storage_live.py` against the local Supabase Storage stack | **2 passed**, 0 skipped |
| Same file without the env vars | 2 skipped (opt-in) |
No frontend file changed in §14 (tsc/lint/unit/browser evidence of §10.2 unchanged). Full backend / PG API / RLS
suites were **not** rerun, as instructed.

## 15. Official closure (owner decision, 2026-11-30)
**CA-05 — CLOSED — OWNER ACCEPTED WITH DOCUMENTED LIMITATIONS.** All 15 steps accepted with the documented limitations
and verification boundaries below.

### 15.1 Final step status
| Step | Status |
|---|---|
| CA-05.1 Teacher-to-Assigned-Section Authorization | VERIFIED — active only while the feature flag is on for the institute |
| CA-05.2 Teacher Workspace | VERIFIED |
| CA-05.3 Attendance Management | VERIFIED |
| CA-05.4 Attendance Correction & Audit | VERIFIED |
| CA-05.5 Assignment Lifecycle Management | VERIFIED |
| CA-05.6 Assignment Deadlines & Late Submission | VERIFIED |
| CA-05.7 Submission Attachment Management | VERIFIED against the disposable **local** Supabase Storage server (`supabase/storage-api` v1.11.13); hosted Supabase not tested |
| CA-05.8 Student Submission Management | VERIFIED |
| CA-05.9 Assignment Grading & Feedback | VERIFIED |
| CA-05.10 Grade Correction & Audit | VERIFIED |
| CA-05.11 Graded Submission Protection | VERIFIED (feature on and off) |
| CA-05.12 Result Publishing & Correction | VERIFIED |
| CA-05.13 Teacher Section Announcements | VERIFIED |
| CA-05.14 Leave/OD Decision Workflow | VERIFIED |
| CA-05.15 Classroom Reports & End-to-End Acceptance | VERIFIED |

### 15.2 Implementation summary
Backend `/classroom` (38 routes) + flag-on guards on attendance, assignments, results, leave/OD, people, materials,
timetable writes and submission downloads; legacy grade protection also with the flag off; additive migration
`d5e8f2a4c6b7` (5 FORCE-RLS tables + defaulted columns); frontend Classroom workspace (6 tabs), student submission box,
inline leave rejection reason. Flags `TEACHING_CLASSROOM_ENABLED` + `TEACHING_CLASSROOM_TENANT_IDS` /
`NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED`, default off.

### 15.3 Testing chronology (separate runs — not combined)
**Before the final targeted corrections** (code at `41f8953`; §10.2): full backend 945 passed / 0 failed / 34 skipped;
PostgreSQL API 256 passed / 2 skipped (the 2 Redis tests then passed separately on a disposable Redis); PostgreSQL RLS 54
passed; PG migration up/down/up passed; frontend unit 264/264; TypeScript clean; ESLint 0 errors (2 pre-existing
warnings); browser smoke 4/4 (44 pages); CA-05 workflows 4/4; CA-04 regression workflow 2/2.
**After the final corrections** (code at `a1fb016`; §14.5): CA-05 targeted backend tests 29/29; affected existing backend
tests 50 passed; PostgreSQL API (CA-05, core flows, cross-tenant ids) 53 passed / 2 Redis skips; disposable local
Supabase Storage tests 2/2. **The full backend, full PostgreSQL API and RLS suites were NOT rerun after the final
corrections**; no frontend file changed after the earlier frontend/browser runs.

### 15.4 Approved product behaviour
1. Assignment grades and feedback are visible to students immediately after grading.
2. Final subject results keep the separate draft-then-publish workflow.
3. Late-submission status is determined at submission time.
4. Later deadline changes do not silently rewrite historical submission status.

### 15.5 Accepted limitations
1. Faculty-to-section enforcement (incl. the teacher student list) is active **only when the teaching-classroom flag
   is on** for the institute; the institute's faculty mappings must be verified before enabling it.
2. Real storage upload/download was verified against the official disposable **local** Supabase Storage server, not a
   hosted Supabase project; hosted bucket size limits remain unverified (M6 for the legacy signed-URL routes).
3. The complete backend suite (and the full PostgreSQL API / RLS suites) were **not rerun** after the final targeted
   corrections (§15.3).
4. Remaining items from §11 stay open: doubts not scoped to sections; with the flag off a graded submission cannot be
   unlocked by any UI; result scope follows the student's current section; deadline edits never recompute `is_late`;
   attendance report shows raw marks (condonation on the student summary); workspace/sheet caps (200 sections /
   1 000 students); one file per submission version; legacy non-http links shown as text; inherited OQ-1, legacy
   50-row pages, no promotion undo, missing `ix_departments_code`.

### 15.6 Commits (local, `feature/ca-05-teaching-classroom`, no upstream)
`c12fad4` backend · `9824790` tests · `41f8953` frontend · `5116370` documentation · `a1fb016` final corrections and
tests · `5f09eb7` updated documentation · plus the closure commit `docs: close CA-05 with verification evidence`
(documentation only). Not pushed, no PR, not merged, not deployed. Worktree `<worktrees-dir>\Campus_Ai-ca-05` clean after the
closure commit; other worktrees and owner files untouched.

### 15.7 Next phase
**CA-06 — Student Experience & Lifecycle: PLANNED — NOT STARTED.** Base: the latest committed CA-05 closure HEAD on
`feature/ca-05-teaching-classroom` (not `origin/main`). Proposed branch `feature/ca-06-student-experience`, proposed
worktree `<worktrees-dir>\Campus_Ai-ca-06` — **not created**. Starts only with separate owner approval. Scope: `docs/ROADMAP.md` CA-06.

