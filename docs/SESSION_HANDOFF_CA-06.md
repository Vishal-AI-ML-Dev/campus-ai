# Session Handoff — CA-06 — Student Experience & Lifecycle

**Official name:** CA-06 — Student Experience & Lifecycle (previous ID: Phase 15).
**Status:** **CLOSED — OWNER ACCEPTED WITH DOCUMENTED LIMITATIONS** (2026-11-30, §17). Implemented and verified locally (final regression §11.2). Authorized by the owner 2026-11-30. Flags default
**off**. Committed locally only: no push, no PR, no merge, no deployment.
**Session:** 2026-11-30.

> Do not silently continue into CA-07 (or CA-01/CA-02) from a CA-06 session.

---

## 1. Git and worktree
| Item | Value |
|---|---|
| Worktree | `<worktrees-dir>\Campus_Ai-ca-06` (new; `git worktree add -b feature/ca-06-student-experience <worktrees-dir>/Campus_Ai-ca-06 8ab18ef` — historical example; supply your own local path) |
| Branch | `feature/ca-06-student-experience` (no upstream) |
| Base | `8ab18ef` = HEAD of `feature/ca-05-teaching-classroom` ("docs: close CA-05 with verification evidence"), verified as the CA-05 worktree HEAD with a clean status; verified to contain CA-03 HEAD `2c6b93c` and CA-04 HEAD `220f987` |
| Other worktrees | `<repo-root>`, `<worktrees-dir>\Campus_Ai-tenant-hardening`, `<worktrees-dir>\Campus_Ai-mock-interview`, `<worktrees-dir>\Campus_Ai-ca-04`, `<worktrees-dir>\Campus_Ai-ca-05` — not modified |
| Protected files | `backend/scripts/reset_password.py`, owner `CLAUDE.md` edit, `.claude/`, `docker-compose.override.yml`, `frontend/AGENTS.md`, Mock Interview Phase 7/8/9 handoffs, `.env*`, `ai-worker/qdrant_data/` — not touched |

## 2. Initial gap analysis (from `8ab18ef`, read-only inspection)
Legend: **FW** fully working · **P** partial · **UI** UI only · **BE** backend only · **B** broken · **M** missing ·
**C** covered by another existing feature.

| Step | Existing implementation | Class | Gap |
|---|---|---|---|
| CA-06.1 Profile editing | `users` has only `full_name`, `email` (admin-corrected via CA-04 `PATCH /institute-admin/users/{id}/profile`); `student_placement_profiles` (roll no., grad year, 10th/12th/diploma %, backlogs) is **staff-written** (`PUT /placement/students/{id}/profile`), student read-only `GET /placement/me/profile` | **M** | No student-editable field exists anywhere; needs an owner decision on which fields (§3 D2) |
| CA-06.2 Academic profile | CA-04 `batches` (program, admission year), `student_enrollments` (year of study, semester, status), `academic_years` (is_current), `sections` (dept, batch, year), `subjects` (dept, semester); `GET /auth/me` returns section only | **BE** | No student-facing read endpoint/page combining them |
| CA-06.3 Student dashboard | `/dashboard` for students = link cards + institute announcements feed + calendar events | **P** | No attendance/assignment/grade/leave/placement/portfolio summary |
| CA-06.4 Academic progress | `GET /academics/me/results`, `/me/summary` (published only since CA-05), `/dashboard/academics` page | **P** | No semester-wise grouping / historical progression view |
| CA-06.5 Attendance history | `GET /attendance/me` (list), `/me/summary` (per subject, leave/OD condonation), `/dashboard/attendance` | **P** | Lists capped at 50 rows (M4); no date filter/pagination |
| CA-06.6 Assignment dashboard | `GET /assignments/me` (+ status), student panel; CA-05 `GET /classroom/my/assignments/{id}` | **P** | No grouping by upcoming / submitted / late / graded / closed |
| CA-06.7 Submission | Legacy `POST /assignments/{id}/submit` (text/link) and CA-05 multipart submit with attachments (flag on) | **FW** (C: CA-05) | Reuse only |
| CA-06.8 Submission status | `SubmissionStatus` + CA-05 `is_late`, `revision_no`, assignment `status`/`closed_at` | **P** | No derived student-facing status vocabulary |
| CA-06.9 Marks & feedback | `submissions.marks/feedback/graded_at`, CA-05 `grade_events`, `submission_revisions`; visible immediately (CA-05 decision) | **P** | No "my grades" list with history |
| CA-06.10 Reminders | No scheduler, no email provider (`KNOWN_ISSUES`) | **M** | Only computed in-app reminders are feasible; delivery = dependency |
| CA-06.11 Study materials | `GET /materials/me` (section-scoped), Study Hub page, signed downloads | **FW** | Search/filter + pagination only |
| CA-06.12 Doubts | Section-scoped Q&A: ask, list mine, answers, accept, upvote, delete; `doubt_answer` notification | **FW** | Not section-scoped for *teachers* (CA-05 limitation, not a student gap) |
| CA-06.13 Notification centre | API: list (`unread_only`), unread count, read, read-all; UI = bell dropdown only | **P** | No full page with pagination/type filter |
| CA-06.14 Academic notifications | Emitted: `submission_graded`, `results_published`, `announcement`, `leave_decision`, `doubt_answer` | **P** | Not emitted: new/published assignment, deadline, attendance notices |
| CA-06.15 Placement notifications | Emitted: `application_status`, `drive_published`, `campaign_assigned` | **P** | Offer created / expiry not emitted; interview schedule has no data model (CA-07) |
| CA-06.16 Announcements | `GET /announcements` (published; role audience; section posts only to that section — CA-05) | **FW** | Reuse |
| CA-06.17 Leave/OD tracking | `POST /leave`, `GET /leave/me`, cancel, delete; decision fields (`status`, `review_note`, `reviewed_at`) | **FW** | History = single decision; audit trail is staff-side |
| CA-06.18 Skills | Create, list mine, delete (only never-reviewed pending); teacher decision | **P** | No edit of own pending record |
| CA-06.19 Projects | Create (group members), list mine, delete (rule as above), per-member verification | **P** | No edit |
| CA-06.20 ECA | Create, list, delete (rule), decision | **P** | No edit |
| CA-06.21 Internships | Create, list, delete (rule), decision | **P** | No edit |
| CA-06.22 Verified portfolio | Separate pages per record type; no combined view | **M** | Combined verified-vs-unverified view |
| CA-06.23 Placement tracking | Legacy `/drives/open`, `/drives/me/applications`; Placement Hub v2 `/placement/me/drives`, `/me/applications`, `/applications/{id}/history`; campaigns | **P** | No unified student timeline; **no interview schedule data** exists (CA-07) |
| CA-06.24 Offer tracking | `GET /recruiters/offers/mine`, `PATCH /recruiters/offers/{id}/respond`, `/dashboard/offers` | **P** | `expires_on` shown but not enforced (CA-07) |
| CA-06.25 Resume PDF export | AI markdown resume versions + student-uploaded PDF attachment; **no PDF generator and no PDF library** in `pyproject.toml` | **M** | Needs a dependency decision (§3 D1) |
| CA-06.26 Student data export | CA-04 CSV/XLSX writers (`services/institute_admin.to_xlsx`, `export_csv`, formula-safe `safe_cell`) are admin-only | **M** | Student-scoped export reusing the writers |

### 2.1 Dependencies
- CA-04: academic profile (batch/enrollment/year/term), subjects by department + semester.
- CA-05: assignment lifecycle (`status`, `late_policy`, `is_late`, revisions, grade events), result publication
  (`results.status`), section announcements, leave decisions, attachment upload/download.
- CA-07 (not in scope): interview rounds/schedules, offer expiry enforcement, recruiter/TPO workflows.
- CA-08 (not in scope): AI resume/ATS/proof score.
- Infrastructure not present: scheduler, email provider (reminder delivery).

## 3. Owner decisions taken in this session (2026-11-30)
1. **CA-06.25 résumé PDF:** add the `fpdf2` dependency (pure Python, LGPL-3.0; pulls `fonttools`, `defusedxml`,
   `pillow`) and bundle the **DejaVu Sans 2.37** fonts (`backend/app/assets/fonts/`, licence file included;
   downloaded from the official `dejavu-fonts` GitHub release, zip sha256 `7576310b…908b0a`).
2. **CA-06.1 profile editing:** a new additive table `student_profiles` holds the only student-editable fields — phone,
   headline, bio, location, LinkedIn/GitHub/portfolio URLs. Name, login email, roll number, marks, section and academic
   records stay staff-controlled.
3. **Flags (CA-05 pattern):** `STUDENT_EXPERIENCE_ENABLED` (off) + `STUDENT_EXPERIENCE_TENANT_IDS` (empty = no
   institute); frontend `NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED` (off); additive registration in `deploy/compose.prod.yml`,
   `deploy/prod.env.example`, `deploy/check_compose_prod.py` (default off; enabling needs `--approve`).
4. **CA-06.18–.21 edit rule:** never-reviewed pending records are editable in place; a flagged (or reviewed) record can be
   edited and goes back to **pending** — the previous status, reviewer, review time and note are kept in an audit entry;
   **verified records are locked (409)**.

## 4. Step status (CA-06.1 – CA-06.26)
Vocabulary: VERIFIED / IMPLEMENTED — NEEDS VERIFICATION / IN PROGRESS / BLOCKED / NOT IMPLEMENTED / DEFERRED.
"VERIFIED" = implemented + automated SQLite tests (`tests/test_student_experience.py`) + real-Postgres API test where
listed + browser workflow (§12). Final full-suite status: §11.2.

| Step | Status | What it does (feature on for the institute) |
|---|---|---|
| CA-06.1 Profile editing | **VERIFIED** | `GET/PUT /student/profile`: only the 7 fields of `student_profiles` (unknown fields → 422, so role/email/section/tenant/name cannot even be sent); phone pattern, https/http public-host URLs (no IPs, localhost, credentials; LinkedIn/GitHub host check), control characters refused; audit `student.profile_update` lists changed **field names only** (no personal values); staff placement record shown read-only |
| CA-06.2 Academic profile | **VERIFIED** | `GET /student/academic-profile`: institute (+code), department, section, batch/program/admission year, current academic year, enrolment (year, semester, term, status), subjects = department × enrolment semester (non-archived); missing data listed in `unavailable` — never invented |
| CA-06.3 Student dashboard | **VERIFIED** | `GET /student/dashboard` (one request): attendance, CGPA (published), assignment counts + next 5, recent grades, reminders, announcements (same audience rules as `GET /announcements`, via the extracted helper), unread notifications, leave counts + latest, placement counts/open offers/final placement, portfolio checklist. Shown in the hub and at the top of `/dashboard` for students |
| CA-06.4 Academic progress | **VERIFIED** | `GET /student/progress`: semester-wise **published** results, SGPA/CGPA (credit-weighted, same formula as `/academics/me/summary`); drafts never returned |
| CA-06.5 Attendance history | **VERIFIED** (subject-wise: data not available) | `GET /student/attendance` (date range, status filter, paginated) and `/attendance/overview` (counts, condoned leave/OD, %, monthly). `percentage` is `null` when nothing is recorded. Attendance is recorded **per day per section**, so a subject-wise breakdown does not exist — stated in the API and UI |
| CA-06.6 Assignment dashboard | **VERIFIED** | `GET /student/assignments?bucket=pending|upcoming|overdue|submitted|late|graded|closed|all&q&subject_id` + `/assignments/summary` (counts, subjects); states from the server clock and CA-05 `submission_window`; drafts and other sections never listed |
| CA-06.7 Submission | **VERIFIED** (reuse) | No second submit flow: the hub's "Open and submit" goes to the existing assignment page (legacy form, or the CA-05 submission box with validated attachments when classroom is on). Attachment storage was verified in CA-05 (§14.3 there) |
| CA-06.8 Submission status | **VERIFIED** | States `upcoming`, `overdue` (late accepted), `missed`, `submitted` (awaiting review), `resubmission_open`, `graded`, `closed`, with labels; submission time, late flag, version |
| CA-06.9 Marks & feedback | **VERIFIED** | `GET /student/grades`: marks/max/feedback/graded time immediately after grading (CA-05 decision), correction flag, `grade_events` history (old → new), earlier versions from `submission_revisions`. Resubmission after grading stays locked (409) with the CA-05 flag **off and on**; earlier grades are never erased (tests) |
| CA-06.10 Reminders | **VERIFIED (in-app) / DEFERRED (delivery)** | `GET /student/reminders`: computed on read from real deadlines (UTC server clock): due ≤ 7 days (warning ≤ 72 h), overdue-but-accepted, resubmission allowed, feedback in the last 7 days, offer response due ≤ 7 days, attendance below 75 %. Deterministic keys; nothing is stored or sent, so no duplicates. **Scheduled/e-mail reminders are not built** (no scheduler, no e-mail provider) |
| CA-06.11 Study materials | **VERIFIED** | `GET /student/materials` (own current section — same rule as `/materials/me`; search title/description, type, subject; paginated). External links rendered only if http(s); stored files open via the existing record-authorized `POST /files/sign-download` (not exercised against real storage in this session) |
| CA-06.12 Doubt management | **EXISTING — REUSED, NOT CHANGED** | The existing section-scoped Q&A (`/doubts`: ask, list mine, answers with server-side author, accept only by the asker or staff, upvote) already meets the student needs; the hub links to it. No CA-06 code change; covered by the existing tenant-isolation tests. Teacher-side section scoping of doubts remains the CA-05 open item |
| CA-06.13 Notification centre | **VERIFIED** | `GET /student/notifications?category=academic|placement|general&unread_only` (paginated); read state via the existing `/notifications/{id}/read` and `/read-all`; in-app links only (`/…`) |
| CA-06.14 Academic notifications | **VERIFIED** | Existing: graded, results published, announcement, leave decision, doubt answer. **New (flag-gated):** `assignment_published` to the section's active students on publish (classroom create-with-publish, classroom publish, legacy create). Deadline/attendance notices are delivered as computed reminders (no scheduler) |
| CA-06.15 Placement notifications | **VERIFIED (partial scope)** | Existing: application status, drive published, campaign assigned. **New (flag-gated):** `offer_extended`. Interview-schedule and offer-expiry notifications **DEFERRED to CA-07** (no interview data model, no scheduler) |
| CA-06.16 Announcements | **VERIFIED** | Existing infrastructure; the dashboard uses the exact `GET /announcements` rules (published only; institute-wide + own section; role audience) — tested against teacher-only, other-section, draft and other-institute posts |
| CA-06.17 Leave/OD tracking | **VERIFIED** | Requests via existing `/leave` + `/leave/me`; new `GET /student/leave/{id}/history`: submitted (by self or staff for bulk OD), every audited decision with decider's name, latest reason, cancellation. Own requests only (404 otherwise) |
| CA-06.18 Skills | **VERIFIED** | `PATCH /student/portfolio/skills/{id}` (rule §3.4); duplicate name → 409; stale AI score cleared on change |
| CA-06.19 Projects | **VERIFIED** | `PATCH /student/portfolio/projects/{id}`: owner only (member 403, others 404); locked once any member contribution is verified; reviewed member rows return to pending (audited) |
| CA-06.20 ECA | **VERIFIED** | `PATCH /student/portfolio/activities/{id}` (same rule; duplicate title → 409) |
| CA-06.21 Internships | **VERIFIED** | `PATCH /student/portfolio/internships/{id}` (same rule; end ≥ start; ongoing clears end date; duplicate org+role → 409). Self-approval impossible: no route sets a verification status |
| CA-06.22 Verified portfolio | **VERIFIED** | `GET /student/portfolio`: all four record types with status, reviewer name, review time/note, editability; `verified` is true **only** for server status `verified`; academic summary; 6-point completeness checklist |
| CA-06.23 Placement tracking | **VERIFIED** (interview schedules unavailable) | `GET /student/placement`: own applications (legacy + Placement Hub share `applications`), status history events, offer per application, placement status, final placement (accepted offer). Interview schedules: no data model — stated explicitly (CA-07). Eligible drives / applying stay on the existing pages (no second eligibility engine) |
| CA-06.24 Offer tracking | **VERIFIED** | Offers with package, location, joining, response deadline, response; `expired` is a **display flag only** (expiry not enforced; offer row never rewritten — CA-07). Responding stays on `/dashboard/offers` |
| CA-06.25 Résumé PDF | **VERIFIED** (Indic scripts limited) | `GET /student/resume/check` (warnings) and `GET /student/resume.pdf[?include_unverified=true]`: generated in memory with fpdf2 + DejaVu (never stored), verified items marked "✓ Verified", unverified only on request in a labelled "self-reported, not verified" form; `Content-Disposition: attachment`, ASCII-safe filename, `Cache-Control: no-store`, `nosniff`; failures → 503. Unicode (accents, Greek, Cyrillic, CJK headline test) produces a valid PDF; scripts outside DejaVu (e.g. Devanagari) show missing glyphs |
| CA-06.26 Student data export | **VERIFIED** | `GET /student/export/categories` (row counts, notes) and `GET /student/export?categories=…&format=csv|xlsx`: 9 categories; one → CSV/XLSX, several → ZIP + README (what is excluded); formula-safe CSV, inline-string XLSX; own rows only; unknown category/format 422; audit `student.data_export`. Excludes passwords, tokens, audit logs, other people's data, recruiter-internal notes, draft results |

## 5. Backend changes
- **New:** `app/models/student_experience.py` (`StudentProfile`), `app/schemas/student_experience.py`,
  `app/services/student_experience.py` (gate, read models, edits, emitters), `app/services/resume_pdf.py`,
  `app/services/student_export.py`, `app/routers/student_experience.py` (24 routes under `/v1/student` + the
  unversioned alias; router dependencies `apply_tenant_guc` + the gate), `app/assets/fonts/` (DejaVu + licence).
- **Changed:** `core/config.py` (2 settings), `models/__init__.py`, `models/enums.py` (2 notification-type constants, no
  migration), `routers/announcements.py` (audience query extracted into `visible_announcements_stmt` — same rules, same
  response), `routers/assignments.py` / `routers/classroom.py` / `routers/recruiters.py` (one flag-gated notification call
  each, before the existing commit), `main.py` (router registered), `pyproject.toml` + `uv.lock` (`fpdf2`).
- **Behaviour with the flag off:** identical to CA-05 — every `/student` route 404s and the emitters return immediately.
- No existing response schema, table, column or env var changed or removed.

## 6. Database — migration `e6f9a3b5d7c8` (revises `d5e8f2a4c6b7`; 66 revisions)
- New tenant table `student_profiles` (ENABLE + FORCE RLS, `tenant_isolation` policy): unique `student_id`, composite FK
  `(student_id, tenant_id) → users(id, tenant_id)` ON DELETE CASCADE, `ix_student_profiles_tenant_id`.
- Downgrade drops the table and policy only. Added to the permanent RLS catalog (`tests/test_rls_postgres.py`).

## 7. API (`/v1/student`, flag-gated, students only)
`GET|PUT /profile` · `GET /academic-profile` · `GET /dashboard` · `GET /progress` · `GET /attendance`,
`/attendance/overview` · `GET /assignments`, `/assignments/summary` · `GET /grades` · `GET /reminders` ·
`GET /notifications` · `GET /materials` · `GET /leave/{id}/history` · `GET /portfolio`,
`PATCH /portfolio/skills|projects|activities|internships/{id}` · `GET /placement` · `GET /resume/check`, `/resume.pdf` ·
`GET /export/categories`, `/export`. Lists use `limit/offset` + `X-Total-Count`.

## 8. Frontend changes
- **New:** `src/app/dashboard/student/page.tsx` (students only; build flag; detects the server flag via 404; tab in the
  URL `?tab=`), `src/components/student/` — `studentCore.ts` (pure helpers), `studentApi.ts` (types), `shared.tsx`
  (re-uses the CA-05 paged hook/pager; blob download), panels `HomePanel`, `ProfilePanel`, `AcademicsPanel`
  (progress + attendance), `AssignmentsPanel` (assignments + grades), `CommsPanels` (materials, notifications +
  reminders, leave), `PortfolioPanel` (inline edit), `CareerPanels` (placement, résumé & export).
- **Changed:** `AppShell.tsx` ("My Student Hub" nav for students with the flag), `app/dashboard/page.tsx` (student summary
  at the top when the flag is on; hidden if the server has it off), `e2e/README.md`.
- CA-04 UI kit + `components/ui/states.tsx`; inline confirmations only; no browser storage; no mock data; external links
  only http(s) with `noopener noreferrer`; notification links only in-app.

## 9. Feature flags and rollout order
Backend `STUDENT_EXPERIENCE_ENABLED=false`, `STUDENT_EXPERIENCE_TENANT_IDS=` (empty/invalid = no institute); frontend
build `NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED=false`. Rollout: (1) install the backend image with `fpdf2` (lockfile) and
apply migration `e6f9a3b5d7c8` (additive); (2) list the institute and turn the backend flag on; (3) build the frontend
with the flag. Works with CA-05 off or on (CA-05 on adds attachment submission and stricter classroom rules); CA-04
academic records make the academic profile complete. Flag-off and flag-on are both tested.

## 10. Security and tenant isolation
- Student identity and institute come only from the token; no route takes a student id. Foreign ids (other student or
  institute) → 404 with the same body as a missing row; staff roles → 403; flag off → 404.
- `student_profiles`: FORCE RLS + composite FK (a cross-institute row is refused by the database — PG test).
- Edits only on own, non-verified rows; no route can set a verification status; previous reviews preserved in audit.
- Exports/PDF: own data only, no secrets, formula-safe, `no-store`; audited exports.
- Notifications reach only active, approved students of the assignment's own section and institute.
- Not rate-limited beyond authentication (per-IP limits would throttle a whole campus behind NAT; exports contain only
  the caller's own bounded data) — noted in §13.

## 11. Test evidence
All runs local, sequential (never two suites at once), synthetic data only. Postgres = disposable PostgreSQL 16.16
container `ca06-pg` (`postgres:16@sha256:63e83b5a…f6eae9`, bound to `127.0.0.1:55436`), runtime role `app_user`
(NOBYPASSRLS, verified by `scripts/ci/pg_suite_setup.sh`, `EXPECT_SYSID` guard). Logs are in the session scratchpad.

### 11.1 Targeted runs during development (code at `f931406`)
| Run | Result |
|---|---|
| `pytest tests/test_student_experience.py` (SQLite) | 49 passed, exit 0 |
| `pytest tests/test_deploy_policy.py tests/test_versioning.py tests/test_rls_postgres.py` (SQLite) | 13 passed, 4 skipped (PG opt-in), exit 0 |
| Targeted regression: `test_classroom`, `test_csrf`, `test_notifications`, `test_placement_review_fixes`, `test_student_approval`, `test_tenant_isolation`, `test_rbac`, `test_users_tenant_isolation`, `test_moat` | 106 passed, exit 0 |
| PG: `tests_pg_api/test_student_experience_pg.py` | 3 passed, exit 0 |
| PG: `tests/test_rls_postgres.py` (catalog incl. `student_profiles`) | 4 passed, exit 0 |
| Frontend: `npx tsc --noEmit` / `npm run lint` / `npm run test:unit` (CA-06 file) | exit 0 / 0 errors (2 pre-existing warnings) / 21/21 |
| `next build` with `NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED` + `NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED` | exit 0 |
| Playwright `e2e/student-experience.spec.ts` | 3 passed |

### 11.2 Final full regression (sequential, code frozen at `f931406`; spec-only fix `d3f5f9c` during step 9)
| # | Command | Result |
|---|---|---|
| 1 | `cd backend && .venv/Scripts/python -m pytest -p no:cacheprovider --tb=short -rfEs --junitxml=…` (SQLite) | **1034 collected → 998 passed / 0 failed / 36 skipped**, exit 0, 1 h 22 m 50 s. Skips: 34 Postgres opt-in (run in #2/#3), 2 "live storage verification is opt-in" (verified in CA-05 §14.3) |
| 2 | `scripts/ci/pg_suite_setup.sh` (fresh `campus_rls_test`, migrated to `e6f9a3b5d7c8`) then `pytest tests_pg_api --confcutdir=tests_pg_api -p no:cacheprovider -o addopts="" -rfEs` | **263 → 261 passed / 0 failed / 2 skipped** (`RQ_TEST_REDIS_URL` not set — Redis queue path, same 2 as CA-05), exit 0, 27 m 52 s |
| 3 | `pytest tests/test_rls_postgres.py tests/test_mock_interview_rls_postgres.py tests/test_mock_interview_batch2_rls_postgres.py tests/test_mock_interview_coding_rls_postgres.py tests/test_placement_management_rls_postgres.py tests/test_placement_phase9_rls_postgres.py tests/test_rls.py tests/test_tenant_isolation.py tests/test_users_tenant_isolation.py` with `RLS_TEST_DATABASE_URL` (app_user) | **54 passed / 0 skipped**, exit 0 |
| 4 | Migration on a fresh disposable DB with data (`campus_mig_ca06`, dropped afterwards): upgrade to `d5e8f2a4c6b7` → seed 2 institutes + 2 users → upgrade head → `student_profiles` RLS on / forced / `tenant_isolation` policy 1; insert works; cross-institute row and duplicate student refused → downgrade -1 (table gone, users 2 → 2 preserved) → upgrade head (RLS/force/policy again) → institute delete cascades through `student_profiles` | **passed**, exit 0 |
| 5 | `npm run test:unit` | **285/285 passed**, 0 failed, 0 skipped, exit 0 |
| 6 | `npx tsc --noEmit` | exit 0, no output (re-run after `d3f5f9c`: exit 0) |
| 7 | `npm run lint` | exit 0 — 0 errors, 2 pre-existing warnings (`e2e/smoke.spec.ts`) (re-run after `d3f5f9c`: same) |
| 8 | Playwright 1.61.1 / Chromium: `e2e/smoke.spec.ts` (admin, teacher, TPO, student of institute A) against `next build` with the CA-04/05/06 flags + `uvicorn` (development, random secrets, `app_user` on disposable `campus_e2e`, `INSTITUTE_ADMIN_ENABLED`, classroom + student flags for the 2 synthetic institutes) | **4 passed**, 44 pages, "No JS crash / error-boundary / 4xx-5xx", exit 0 |
| 9 | `e2e/student-experience.spec.ts` (CA-06 A–N) | first run **1 failed / 2 passed**: test-repeatability bug — the student kept a "17 / 20" grade from the earlier run, so the text locator matched twice (strict mode). Fixed in the spec only (`d3f5f9c`, scoped to this run's row) → **3 passed**, exit 0 |
| 9 | `e2e/classroom.spec.ts` (CA-05 regression) | **4 passed**, exit 0 |
| 9 | `e2e/institute-admin.spec.ts` (CA-04 regression, clean institute C) | first run 1 failed / 1 passed: **seed error** — my institute C department code was `CIV`, the spec expects `CSE`; data corrected in the disposable DB → **2 passed**, exit 0 |

Not run: 2 Redis queue tests (no disposable Redis this session; passed in CA-05 on a disposable Redis, code path
unchanged), 2 live-storage tests (opt-in; CA-05 verified). Skips are not counted as passes.

## 12. Manual end-to-end acceptance (synthetic accounts, local stack of §11.2 #8)
Browser (Playwright workflows A–N, real UI): student home summary, profile edit + validation messages, academic
profile, progress (draft hidden → visible after publish), attendance with filters, assignment buckets and states,
submit via the existing route, grade + feedback visible immediately, resubmission locked (409), notification centre
filter + mark all read, leave timeline (submitted → rejected with reason), portfolio edit → flagged → resubmitted →
verified → locked, placement / offer view, résumé PDF download, export ZIP download, other student / other institute /
teacher refused. API probes (`curl`, cookie session, status codes only):

| # | Probe | Result |
|---|---|---|
| 1–2 | Student A dashboard; valid profile update | 200, 200 |
| 3 | Profile body with `role: admin` | 422 (unknown field) |
| 4–6 | `javascript:` URL, `localhost` URL, LinkedIn field with another host | 422 each |
| 7 | Profile response contains password/token keys | 0 |
| 8 | `resume.pdf` | 200, `application/pdf`, `attachment; filename="resume-zoe-nunez.pdf"` (ASCII-safe from "Zoë Ñúñez"), `no-store`, `nosniff`, body starts `%PDF-` |
| 9 | Export profile+grades+leave as XLSX | 200 ZIP: `README.txt`, `grades.xlsx`, `leave.xlsx`, `profile.xlsx` |
| 10 | Unknown export category | 422 |
| 11 | Teacher on `/student/dashboard` | 403 |
| 12 | Student of an institute not in `STUDENT_EXPERIENCE_TENANT_IDS` | 404 (feature off for them) |
| 13 | Anonymous | 401 |
| 14–15 | Unknown leave id / skill id | 404 |
| 16 | Profile update with `Origin: https://evil.example` | 403 (CSRF) |

## 13. Known issues and limitations (also `docs/KNOWN_ISSUES.md` S1–S8)
S1 reminders in-app only (no scheduler / e-mail); S2 no interview data, offer expiry display-only (CA-07); S3 no
subject-wise attendance (data model); S4 DejaVu lacks Indic scripts in the PDF; S5 doubts reused unchanged (teacher
scoping open); S6 export/PDF not rate-limited beyond auth; S7 stored study-material files not exercised against real
storage in CA-06; S8 pre-existing legacy `POST /assignments` section lookup without tenant check (CA-05 off only).
Process notes: two browser-run failures were test/seed issues (§11.2 #9), not product defects; full suites were run on
`f931406`, the later commit `d3f5f9c` changes only an e2e spec (tsc/lint re-run, spec re-run).

## 14. Deferred
- Scheduled / e-mail / push reminder delivery (CA-06.10) — needs scheduler + e-mail provider (CA-02/CA-10).
- Interview-schedule and offer-expiry notifications (part of CA-06.15), interview tracking (part of CA-06.23), offer
  expiry enforcement (CA-06.24) — CA-07.
- Subject-wise attendance (CA-06.5) — data-model decision.
- Indic-script résumé fonts (CA-06.25) — optional Noto font.

## 15. Commits (local only, branch `feature/ca-06-student-experience`)
| Commit | Content |
|---|---|
| `fec19c9` | feat(student): CA-06 student experience backend (flag off) — model, migration, schemas, services, router, emitters, fonts, `fpdf2`, deploy flag registration |
| `c41a669` | test(student): CA-06 SQLite, Postgres API and RLS catalog tests |
| `f931406` | feat(frontend): CA-06 My Student Hub (flag off) — page, panels, nav, home summary, unit tests, e2e spec |
| `d3f5f9c` | test(e2e): scope the CA-06 grade check to this run's row |
| (docs commit) | docs: CA-06 handoff, project state, roadmap, known issues and README status |

Not pushed, no PR, not merged, not deployed. No migration applied to any non-disposable database.

## 16. Owner decisions needed
1. ~~Accept or reject CA-06~~ — **decided 2026-11-30: accepted with documented limitations** (§17), including the
   deferred items in §14 and limitations S1–S8.
2. Whether the 2 Redis queue tests must be re-run on a disposable Redis — not re-run; closure accepted with them
   recorded as skipped (§11.2; code path unchanged, passed in CA-05).
3. Release path for the stacked branches CA-03 → CA-04 → CA-05 → CA-06 (push / PR / merge order, per-environment flags,
   migrations `b8d4f6a2c1e3` → `c4a7e1d2b3f5` → `d5e8f2a4c6b7` → `e6f9a3b5d7c8` on real databases) — nothing pushed.
4. Optional: add a Noto font for Indic scripts in résumés (S4).

## 17. Official closure (owner decision, 2026-11-30)
**CA-06 — CLOSED — OWNER ACCEPTED WITH DOCUMENTED LIMITATIONS.** All 26 steps accepted with the step statuses in §4
(deferred parts remain deferred, not implemented), the limitations below and the verification boundaries of §11.

### 17.1 Accepted limitations (`docs/KNOWN_ISSUES.md` S1–S8)
| # | Limitation | KNOWN_ISSUES |
|---|---|---|
| 1 | Assignment reminders are visible in the app only; scheduled / e-mail reminders are **deferred** | S1 |
| 2 | Doubt management reuses the existing module unchanged | S5 |
| 3 | Interview-scheduling and offer-expiry notifications are **deferred to CA-07** | S2 |
| 4 | Attendance has no subject-wise breakdown (recorded per day per section) | S3 |
| 5 | Placement tracking has no interview-scheduling data yet (CA-07); offer expiry shown, not enforced | S2 |
| 6 | Résumé PDF does not render Indic scripts correctly (DejaVu Sans) | S4 |
| 7 | PDF / export endpoints have no dedicated rate limiting beyond login | S6 |
| 8 | Teacher doubt visibility is not restricted to assigned sections (inherited, CA-05 C3) | S5 |
| 9 | Legacy assignment-creation route lacks an explicit institute check on the section when CA-05 is disabled (inherited) | S8 |
| 10 | Stored study-material files not exercised against real storage in CA-06 | S7 |

### 17.2 Verification record (unchanged by the closure; nothing re-run to close)
Full suites ran on code commit `f931406`: backend 1034 → **998 passed / 0 failed / 36 skipped** (34 Postgres opt-in,
run in the PG suites; 2 opt-in live storage); `tests_pg_api` 263 → **261 passed / 2 skipped** (Redis queue, no
disposable Redis); PG RLS + tenant isolation **54 passed**; PG migration upgrade / downgrade / re-upgrade with data
**passed**; frontend unit **285/285**; TypeScript clean; ESLint **0 errors, 2 existing warnings**. Browser (Playwright)
smoke **4/4** (44 pages), CA-06 workflows **3/3**, CA-05 **4/4**, CA-04 **2/2** — the CA-06 and CA-04 specs passed on
their second run after a test-only fix (`d3f5f9c`) and a seed-data correction (§11.2 #9). After `d3f5f9c` (e2e spec
only) only tsc, ESLint and the affected browser specs were re-run; the backend, Postgres and unit suites were **not**
re-run. Manual API probes **16/16** as expected (§12).

### 17.3 Closure facts
- Commits: `fec19c9`, `c41a669`, `f931406`, `d3f5f9c`, `81a1a03` + this documentation-only closure commit
  (`docs(ca-06): close student experience phase`), whose hash is the **CA-06 closure HEAD** of
  `feature/ca-06-student-experience`.
- Flags unchanged and default off; CA-06 is not enabled for any institute. Not pushed, no PR, not merged, not deployed;
  no migration applied to a non-disposable database.
- Open owner decisions that remain: §16 items 3 (release path of the stacked CA-03 → CA-06 branches) and 4 (optional
  Indic font).

## Next phase
**CA-07 — Placement & Recruitment Management** (`docs/ROADMAP.md`) — **PLANNED / NOT STARTED**. Base: the verified
CA-06 closure HEAD of `feature/ca-06-student-experience` (not `origin/main`). No CA-07 branch or worktree has been
created. Start only with separate, explicit owner approval in a new session.
