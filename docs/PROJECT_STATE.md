# CampusAI — Project State

**Snapshot date:** 2026-12-25. **Code:** `feature/student-approval` at `13b5378`; `main` at `b4684dc` has the same content.

**In one line:** the code through Milestone 2 is merged to `main`; CampusAI is deployed to staging and usable there. The backend build is
confirmed as `b4684dc`; the exact commits of the Vercel frontend and the AI worker are **not verified**.
**CampusAI is not production-ready**, and no institute pilot has been approved.

This page is the short current status. Update it at the end of each session. Related documents:

| For | Read |
|---|---|
| Open, resolved and unverified issues | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |
| Phases, scope and next priorities | [ROADMAP.md](ROADMAP.md) |
| Milestone 2 settings, staging evidence, decisions | [MILESTONE_2_RELEASE.md](MILESTONE_2_RELEASE.md) |
| Release, migration and recovery procedure | [deploy/README.md](../deploy/README.md) |
| Feature flags by module | [README.md, section 4](../README.md#4-feature-status) |

**How facts are labelled**
- **Repository:** checked in the code, migrations or Git history.
- **Staging, owner-confirmed:** seen by the owner on staging, or shown in output the owner supplied.
- **Staging, checked:** read-only requests sent to staging without signing in, 2026-12-24.
- **Recorded:** a test result written down when it was run; not repeated for this snapshot.
- **Not verified:** nobody has confirmed it. Do not treat it as true or false.

## Current facts

| Fact | Value | Basis |
|---|---|---|
| Migrations in the code | 74 revisions, one head: `a7c9e1f3b5d8` | Repository |
| Backend | 46 router modules; 5 user roles, plus a separate CampusAI operator | Repository |
| Local branches | CA-01 and CA-03 to CA-10 are all merged into this code | Repository |
| CI on `b4684dc` | All 10 jobs passed. The dependency audit job only reports; it does not fail on advisories | Recorded, GitHub, 2026-12-24 |
| Deployed backend commit | `b4684dc` (reported by `/version`) | Staging, owner-confirmed, 2026-12-25 |
| Vercel frontend | Available: public pages load and login works. Exact deployed commit: **not verified** | Staging, checked and owner-confirmed, 2026-12-24; no commit evidence |
| AI worker | Exact deployed commit: **not verified**. The backend's readiness check does not contact it | No evidence |
| Staging migrations | `current` for that commit, so `a7c9e1f3b5d8` | Staging, owner-confirmed, 2026-12-25 |
| Staging migration run, 2026-12-24 | All 12 migrations applied; 55 existing tables compared, 0 rows missing, 0 changed; final result SUCCESS ([details](MILESTONE_2_RELEASE.md#staging-outcome-2026-12-24-and-2026-12-25)) | User-confirmed execution output; not independently reverified |
| Login and logout on staging | Work; login confirmed with an admin account. Other roles: not recorded | Staging, owner-confirmed, 2026-12-24 and 2026-12-25 |
| Redis on staging | Disabled; jobs run inside the web process | Staging, owner-confirmed, 2026-12-25 |
| Which feature flags are on in staging | — | **Not verified** |
| Production environment | None recorded | Repository |

## Completed

"Completed" means built, with automated tests, and merged. It does **not** mean proven on staging or approved for a pilot.

**On by default**
- Core campus work: academics, attendance, assignments, gradebook, timetable, leave, doubts, announcements, notifications.
- Existing placement drives, applications, offers and recruiter access.
- AI mentor, résumé, ATS and evidence scoring, behind recorded AI consent.
- Sign-out ends the access token. A deactivated institute gets no new sign-ins, and open sessions end after 30 minutes.

**Built, off by default** (most also need the institute on an allow-list)

| Module | Phase record |
|---|---|
| Password management | [CA-03](SESSION_HANDOFF_CA-03.md) |
| Institute administration | [CA-04](SESSION_HANDOFF_CA-04.md) |
| Teaching and classroom | [CA-05](SESSION_HANDOFF_CA-05.md) |
| Student experience | [CA-06](SESSION_HANDOFF_CA-06.md) |
| Placement Hub and recruitment | [CA-07](SESSION_HANDOFF_CA-07.md) |
| AI career intelligence and document search | [CA-08](SESSION_HANDOFF_CA-08.md) |
| AI mock interview | [CA-09](SESSION_HANDOFF_CA-09.md) |
| Oversight, reports and quotas | [CA-10](SESSION_HANDOFF_CA-10.md) |
| Reviewed institute onboarding, Smart Timetable | [Milestone 2](MILESTONE_2_RELEASE.md) |

Institute isolation work: [CA-01](SESSION_HANDOFF_CA-01.md).

## Partially verified

| Area | Confirmed | Still not verified |
|---|---|---|
| Staging as a whole | Public pages load; routes refuse unsigned requests; login and logout work | Signed-in pages, including those that use the new tables; each role's workflow |
| Staging migration | User-confirmed execution output: SUCCESS, and every check in the script passed. Login works; readiness reports `current` | An independent check of the staging database; all table permissions; the new tables in signed-in use |
| Institute isolation | Automated tests, including Postgres suites in CI | Two real institutes on staging (data, files, AI answers) |
| Qdrant | A request without a key was refused; `career_kb` exists | Search for institute documents on staging; its collection does not exist yet |
| AI features | Groq mentor, résumé and ATS wording, locally on synthetic data (CA-08) | Live AI on the current staging build; live mock interviews; Gemini |
| Backup | Two staging backups restored locally with no differences | A backup procedure in this repository tested against staging; any restore into a hosted project |
| Mock interview voice and video | Unit tests and a simulated camera | Real devices, screen readers, Hindi/Hinglish speech |

## Pending

- Storage bucket on staging: the check failed for the bucket name entered. Name, privacy and size limit are unknown.
- A repeatable staging backup method, and a lock timeout for migrations.
- Confirm whether Render deploys automatically, so that code cannot go live before its migrations again.
- Linux job worker with Redis on staging; `TRUSTED_PROXY_HOPS` measured on the host.
- Clear message on the login page for a 429 answer.
- Account lockout, forgot-password e-mail, session list and "log out everywhere" (deferred in CA-03).
- CA-02 (pilot readiness) is **deferred by the owner**; CA-11 is future scope.

## Blocked

| Item | Waiting for |
|---|---|
| Public launch or pilot | Privacy notice, terms of use, institute data agreement |
| AI for real students | Approved AI notice wording; provider terms on data use, retention and region; verified free-tier limits |
| Scheduled backups | Owner decision D7: destination, retention, key custody |
| E-mail alerts, reminders, forgot-password | An e-mail provider; there is also no scheduler |
| Coding interviews | Human review of all 24 draft problems; security gates G2–G5 |
| Student code execution | The same security gates. `code-runner/` is not connected |
| Face attendance | Disabled; consent, retention and legal review not done |
| Pilot | Named institute, contact person and acceptance criteria |

## Recorded test evidence

Separate runs; do not add them together.

| Run | Result | Limits |
|---|---|---|
| GitHub CI, `b4684dc`, 2026-12-24 | 10 of 10 jobs passed | Browser tests are not in CI |
| Backend full suite, local, 2026-12-23 | 1,326 passed, 0 failed | Milestone 2 code, before the 2026-12-24 observability fix |
| Frontend unit tests, local, 2026-12-23 | 422 passed; types clean; 0 lint errors | Same |
| Browser tests (Playwright), local, 2026-11-30 to 2026-12-02 | Passed in the CA-04 to CA-10 phases ([runs per file](../frontend/e2e/README.md#recorded-runs-history)) | Older code, before Milestones 1 and 2; not on staging |
| Migration rehearsal on a restored staging copy, 2026-12-24 | 12 migrations; no existing row changed | Local database |

Not run on the current code: the older browser suites, live AI, load tests on hosted services, real devices. Evidence for
each phase is in its handoff.

## Next session: start here

1. Read, in this order: [CLAUDE.md](../CLAUDE.md), this page, and the entry of the module you work on in [MODULES.md](MODULES.md).
   Before changing a subsystem, also read the documents that `CLAUDE.md` lists for it under "What to read". For a release:
   [deploy/README.md](../deploy/README.md), this page and [KNOWN_ISSUES.md](KNOWN_ISSUES.md).
2. Check `git status`, the branch and the worktrees. Do not touch uncommitted owner files.
3. Confirm the exact task with the owner. **No next phase has been authorized.**

**Protected:** `.env` files and any `docker-compose.override.yml` (never open), `ai-worker/qdrant_data/` (never touch), the
other `<worktrees-dir>\Campus_Ai-*` worktrees, and the two private staging backups.

## History

- **2026-11-25:** release candidate frozen; its [release handoff](CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md) is a snapshot of that day.
- **2026-11-29 to 2026-12-02:** CA-03 to CA-10 and CA-01 closed, each "Owner Accepted with Documented Limitations".
- **2026-12-23:** Milestones 1 and 2 committed.
- **2026-12-24:** merged to `main` (pull request #4) and deployed; login failed because the migrations had not run; the owner
  ran the 12 migrations and login worked again.

The CA-00 audits of 2026-11-29 found 72 product gaps; the 8 "must" items are tracked in [KNOWN_ISSUES.md](KNOWN_ISSUES.md).
The earlier version of this page, with full per-phase commits, worktrees and test counts, is in Git: `git show 13b5378:docs/PROJECT_STATE.md`.
The Mock Interview's own Phases 1–10 are a separate numbering: [its state document](mock-interview/PROJECT_STATE.md).
