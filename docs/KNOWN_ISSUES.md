# CampusAI — Known Issues (product gaps)

**Last updated:** 2026-11-30 (CA-04 implemented on its branch, IN PROGRESS; CA-03 closed by the owner; notes below). Source: read-only product gap discovery audit of the release
baseline (`origin/main` `9a11af7`), checked against source code. Nothing listed here has been fixed on `main`; CA-03 branch notes are marked inline.

**Release blockers, pilot limitations and risks** (AI caps, dependency advisories, CI, staging, email alerts, backups,
Mock Interview subsystem Phase 8 gates) are tracked in `docs/CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md` §6 and are not
repeated here. Phase IDs below use the official CampusAI `CA-` scheme (`docs/ROADMAP.md`).

## Pilot-blocking product gaps (MUST)

| ID | Gap | Evidence | CA phase |
|---|---|---|---|
| M1 | No self-service password change; no forced change after a temporary password — **addressed by CA-03 (closed; committed locally on `feature/ca-03-account-password`, flag off, not on `main`)** | `backend/app/routers/auth.py` (register, login, refresh, logout, me only) | CA-03 |
| M2 | No admin "reset password" action (only the CLI `backend/scripts/reset_password.py`, which needs DB access and does not end sessions) — **addressed by CA-03 (closed; committed locally, flag off, not on `main`); the CLI still does not end sessions** | `backend/app/routers/admin.py` | CA-03 |
| M3 | Admin cannot correct a user's name or login email — **addressed by CA-04 (`PATCH /institute-admin/users/{id}/profile`; branch `feature/ca-04-institute-administration`, flag off, not on `main`)** | `admin.py` has only role/status/section/approve updates | CA-04 |
| M4 | Lists silently stop at 50 rows: Users page, attendance and gradebook rosters, other lists (API pages at 50 by default; these pages send no `limit` and ignore `X-Total-Count`) — **CA-04 branch: the Institute Control Center Users tab paginates with `X-Total-Count`; legacy pages and rosters unchanged (CA-05)** | `backend/pagination.py`; `frontend/src/app/dashboard/users/page.tsx`, `attendance/page.tsx`, `gradebook/page.tsx` | CA-04 / CA-05 |
| M5 | Resubmitting an assignment after grading erases marks and feedback; deadlines not enforced or flagged | `backend/app/routers/assignments.py` `submit_assignment` | CA-05 |
| M6 | No verified server-side size limit for signed uploads (extension allow-list only) — bucket setting **needs verification** | `backend/app/routers/files.py`; `README.md` §7 | CA-02 / CA-10 |
| M7 | No privacy policy, terms or consent at registration | no such routes under `frontend/src/app/` | not yet assigned |
| M8 | No notice/consent for student data sent to third-party LLMs (mentor, résumé, ATS, proof score); only a video privacy notice exists | `VideoPrivacyNotice.tsx` only; provider terms OQ-3 open | CA-08 |

## Other confirmed gaps (selection; full list in the audit report)
- Password minimum is 6 characters; bcrypt silently ignores bytes beyond 72 (`backend/app/core/security.py`). → CA-03
  (CA-03 branch: 12 characters / 72-byte rejection on new passwords **only while `PASSWORD_MANAGEMENT_ENABLED` is on**)
- No per-account login throttling (per-IP only); no logout-everywhere or session list. → CA-03.7 / CA-03.9 (deferred)
- CA-03 branch: refresh-token rotation now serializes with password change / admin reset on the user's row
  (race found in the final review, fixed and tested — `docs/SESSION_HANDOFF_CA-03.md` §16). Login now takes the
  same lock and re-checks the verified hash (§17); no residual known race between login, refresh, change and reset.
- CA-03 closure verification limitations (accepted by the owner, `docs/SESSION_HANDOFF_CA-03.md` §18.5): the full
  backend, PostgreSQL API and RLS suites were not rerun after the final login-vs-reset fix (targeted regression only);
  Playwright smoke test not run; 2 Redis queue tests skipped; browser workflows not repeated after the final
  backend-only concurrency fixes.
- CA-03 deferred: CA-03.7 account lockout, CA-03.8 forgot-password email (no email provider), CA-03.9 session list /
  logout everywhere.
- `Tenant.is_active` is checked at registration/invite only, not at login or per request; public institute sign-up
  is open. → owner decision OQ-1 (**kept deferred by the owner during CA-04**, 2026-11-29)
- CA-04 branch notes (`docs/SESSION_HANDOFF_CA-04.md` §9): teacher routes are not yet restricted to the CA-04 faculty
  mappings (CA-04.11 enforcement → CA-05); legacy list endpoints still return archived departments/sections/subjects;
  no enrolment correction/undo; exports not rate-limited; pre-existing drift — `departments.code` is `index=True` in the
  model but no `ix_departments_code` index exists in the migrations.
- Recruiter `suspended` status is enforced but no API sets it; offer `expires_on` is stored but not enforced. → CA-07
- Notifications cover 7 event types; leave, verification, new-assignment, offer and approval events notify no one. → CA-10
- No email provider and no scheduler exist anywhere (blocks forgot-password, reminders, auto-expiry). → CA-03.8 / CA-02
- Marks, attendance edits, grading and leave/verification decisions are not audited; upserts overwrite silently. → CA-05

## Redundancies (for CA-10 cleanup)
Legacy placement pages alongside Placement Hub v2 (two eligibility engines, three analytics surfaces); orphan
`/dashboard/face` demo page; `/dashboard/analytics` meaning differs by role; `/v1` + unversioned API and Bearer +
cookie auth; leads/feedback endpoints without UI; pricing page without billing; `code-runner/` unconnected.
