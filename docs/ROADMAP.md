# CampusAI — Master Roadmap (CA phases)

**Approved by the owner:** 2026-11-29. **Status updated:** 2026-12-25.
**Current authorization:** no phase is in execution. Nothing is committed, pushed, merged or deployed without the
owner's explicit approval.

CA-01 and CA-03 to CA-10, Milestone 1 and Milestone 2 are built and merged to `main`, and CampusAI is usable on staging. What is
confirmed there differs by part: the **backend** runs `b4684dc`; the **Vercel frontend** is available, but its exact commit is not verified;
the exact commit of the **AI worker** is not verified. CampusAI is **not production-ready**. Current status: [PROJECT_STATE.md](PROJECT_STATE.md). Issues:
[KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Next priorities (proposed; each needs the owner's approval)

In order. Most of steps 3 to 6 is the scope of CA-02, which is **still deferred**; listing it here does not start it.

1. **Finish checking staging:** signed-in pages for each role, Institute Admin and Classroom, the storage bucket, isolation
   between two institutes, and which flags are on.
2. **Make releases safe:** a repeatable staging backup, a lock timeout for migrations, and no automatic deploy before
   migrations. Procedure: [deploy/README.md](../deploy/README.md).
3. **Prove recovery:** decide D7 (backup destination, retention, key), then rehearse a restore into a new hosted project.
4. **Close the content blockers:** privacy notice, terms, institute agreement, AI notice, provider terms.
5. **Close the technical pilot gates:** live AI check on the default model, Linux worker with Redis, dependency review,
   e-mail alerts, real microphone and camera tests.
6. **Pilot with one institute:** name it, agree the acceptance criteria, turn on only the flags it needs. Recommendation on
   placement screens: [Milestone 2](MILESTONE_2_RELEASE.md#placement-existing-drives-or-placement-hub).

Not planned until the owner decides: CA-11, student code execution, face attendance.

## Milestones after the CA phases

| Milestone | Content | Status |
|---|---|---|
| Milestone 1 (2026-12-23) | User-interface and security fixes (`db49cd6`, `4a215f3`) | Merged |
| Milestone 2 (2026-12-23) | Institute deactivation, AI consent, wider teacher attendance, reviewed onboarding, Smart Timetable, public website, readiness check for migrations | Merged; on staging since 2026-12-24. Onboarding and Smart Timetable are off by default. [Record](MILESTONE_2_RELEASE.md) |

## Official naming convention
Every CampusAI-wide phase uses the permanent **`CA-` prefix** (`CA-00` … `CA-11`). New project-wide phases always get
a `CA-` identifier. The earlier "Phase 0 / 10–20" numbers below are recorded only for traceability.

> **Numbering collision.** The AI Mock Interview subsystem has its own historical numbering in `docs/mock-interview/`
> (Phases 1–10, where *its* "Phase 10" = Production Readiness, `docs/mock-interview/specs/phase-10-production-readiness.md`).
> That track is a separate, subsystem-specific scheme and is not renamed. **`CA-10` always means CampusAI Analytics,
> Communication & Platform Optimization**, never Mock Interview Phase 10. Release blockers, gates and the release step
> list of November remain in `docs/CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md` (§6–§8); the current release procedure is in `deploy/README.md`.

## Phases, mapping and status

| Official ID | Official phase name | Previous ID | Status |
|---|---|---|---|
| CA-00 | Project Foundation & Documentation | Phase 0 | Existing baseline and documentation audit available |
| CA-01 | Multi-Tenant Security & Isolation | Phase 10 | **CLOSED — Owner Accepted with Documented Limitations** (2026-12-02) |
| CA-02 | Pilot Readiness & Release Acceptance | Phase 11 | **DEFERRED BY OWNER** (scope preserved; not cancelled, not completed) |
| CA-03 | Account & Password Management | Phase 12 | **CLOSED (Owner Accepted with Documented Limitations)** — CA-03.1–.6 accepted; CA-03.7–.9 deferred |
| CA-04 | Institute Administration & Academic Structure | Phase 13 | **CLOSED (Owner Accepted with Documented Limitations)** — CA-04.11 enforcement transferred to CA-05 |
| CA-05 | Teaching & Classroom Management | Phase 14 | **CLOSED (Owner Accepted with Documented Limitations)** — storage verified on a local Supabase Storage server only; enforcement only with the flag on |
| CA-06 | Student Experience & Lifecycle | Phase 15 | **CLOSED (Owner Accepted with Documented Limitations)** — reminder delivery deferred; interview/offer-expiry items deferred to CA-07 |
| CA-07 | Placement & Recruitment Management | Phase 16 | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-12-01 — flags off; P2/P6/P8/P9 resolved, P15 since fixed in Milestone 2; open P1, P3–P5, P7, P10–P14 |
| CA-08 | AI Career Intelligence & RAG Engineering | Phase 17 | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-12-01 — flags off; open accepted limitations R22 (heuristic), R24, R25, R20/R1 staging; pilot gates in KNOWN_ISSUES |
| CA-09 | AI Mock Interview & Assessment Platform | Phase 18 | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-12-02 — flags off; M1, M5, M7 resolved; open accepted limitations M2/R25, M3, M4, M6, M8; CA-08 pilot gates still outstanding |
| CA-10 | Analytics, Communication & Platform Optimization | Phase 19 | **CLOSED — Owner Accepted with Documented Limitations** (2026-12-02) |
| CA-11 | Extended College Department Management | Phase 20 | **FUTURE SCOPE** (not started) |

---

> **Reading the phase records below.** Status, commits and test counts were written when each phase closed. Branch and worktree
> names, "local commits only" and "no institute enabled" describe that day. All these branches have since been merged and are
> on staging. Accepted limitations are still open unless [KNOWN_ISSUES.md](KNOWN_ISSUES.md) says otherwise.

## CA-00 — Project Foundation & Documentation
- Project inventory
- Git and worktree baseline
- API and database inventory
- Feature status audit
- Test evidence
- Known issues and protected resources
- Documentation source of truth

**Status:** existing baseline and documentation audit available (feature inventory & test-coverage audit and product
gap discovery audit, 2026-11-29; summarized in `docs/PROJECT_STATE.md` and `docs/KNOWN_ISSUES.md`).

## CA-01 — Multi-Tenant Security & Isolation
- Section-level tenant isolation
- Scoped section access
- Cross-tenant API tests
- PostgreSQL catalog-wide RLS verification
- SQLite/PostgreSQL test evidence
- Review, approval, merge and handoff

**STATUS: CA-01 CLOSED — Owner Accepted with Documented Limitations (2026-12-02).** Previously: OPEN — implemented
and verified, awaiting owner review (resumed by the owner 2026-12-02). Worktree
`<worktrees-dir>\Campus_Ai-ca-01`, branch `feature/ca-01-multi-tenant-security-isolation` from CA-10 tip `acec1a7` (owner choice);
the deferred `fix/tenant-section-hardening` work was ported by hand (that worktree is preserved, untouched). Scoped
section lookups, catalog-wide Postgres RLS guard, cross-tenant API tests, inactive-institute lock-out behind
`TENANT_ACTIVE_ENFORCEMENT_ENABLED` (default off). No migration. At closure: local commits only.
Record: `docs/SESSION_HANDOFF_CA-01.md`.
Review documentation corrections recorded, then closed by the owner (2026-12-02; local closure only — not production
readiness or pilot acceptance). Outstanding at closure: GitHub Actions remote CI (since then passed on `b4684dc`, 2026-12-24), the
hosted Qdrant access and `campus-uploads` bucket privacy gates (KNOWN_ISSUES G1 — partly verified on staging, G2 — not verified), worker/Linux/Redis,
Playwright and the other checks in the handoff §7. `TENANT_ACTIVE_ENFORCEMENT_ENABLED` was OFF by default at closure; **since Milestone 2 it is ON by default**.

## CA-02 — Pilot Readiness & Release Acceptance
- AI provider limits
- Email alerts
- Backup and restore
- Controlled onboarding up to 100 students
- Load testing for 3 concurrent AI interviews
- Security dependency review
- Real microphone and camera verification
- Documentation and pilot acceptance

**STATUS: DEFERRED BY OWNER.** Preserve this agreed scope. Do not begin it until the owner resumes CA-02.

## CA-03 — Account & Password Management
- CA-03.1 Self-service password change.
- CA-03.2 Admin password reset.
- CA-03.3 Temporary password and forced first-login change.
- CA-03.4 Password strength and validation.
- CA-03.5 Old access/refresh session invalidation.
- CA-03.6 Password security audit events.
- CA-03.7 Account lockout and login security improvements.
- CA-03.8 Forgot-password through email, dependent on an email provider.
- CA-03.9 Logout everywhere and account session management.
- CA-03.10 Complete API, frontend, integration and security testing.

**STATUS: CLOSED (Owner Accepted with Documented Limitations), 2026-11-29.** CA-03.1–CA-03.6 accepted as
implemented with their CA-03.10 automated tests (flags `PASSWORD_MANAGEMENT_ENABLED` /
`NEXT_PUBLIC_PASSWORD_MANAGEMENT_ENABLED` default off), including the refresh and login concurrency fixes.
**DEFERRED:** CA-03.7 Account Lockout Improvements; CA-03.8 Forgot Password via Email (pending an email provider);
CA-03.9 Active Session Management / Logout Everywhere. Built on `feature/ca-03-account-password`. The full backend / PostgreSQL suites were last run before the final login-vs-reset
fix (targeted regression after it) — accepted limitation. Record: `docs/SESSION_HANDOFF_CA-03.md` §18.

## CA-04 — Institute Administration & Academic Structure
- User name/email correction
- Institute settings
- Academic years and semesters
- Batches and promotion
- Department, section and subject management
- Faculty-to-subject and section mapping
- Institute reports and exports

**STATUS: CLOSED (Owner Accepted with Documented Limitations), 2026-11-30.** Implemented on `feature/ca-04-institute-administration` (worktree
`<worktrees-dir>\Campus_Ai-ca-04`, based on CA-03 HEAD `2c6b93c`), flags `INSTITUTE_ADMIN_ENABLED` /
`NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED` default off. CA-04.1–.10 and .12–.15 VERIFIED; CA-04.11 IMPLEMENTED —
ENFORCEMENT DEFERRED TO CA-05. Final regression recorded (backend 920/0/34, PG API 253/2 skipped, RLS 54 + 4, migration
passed, frontend 246/246, browser 4/4 + 2/2). Committed locally (`d8dadb1`, `e4c1b1e`, `5ff244f`, `c8568c4` + closure
docs commit). Accepted limitations: `docs/KNOWN_ISSUES.md`. Record:
`docs/SESSION_HANDOFF_CA-04.md` §11.

## CA-05 — Teaching & Classroom Management
**STATUS: CLOSED (Owner Accepted with Documented Limitations), 2026-11-30.** Record: `docs/SESSION_HANDOFF_CA-05.md` §15. Acceptance corrections (`a1fb016`): teacher student list
always scoped, legacy resubmission grade protection, CA-05.7 verified on a local Supabase Storage server; see handoff §14.
Authorized by the owner 2026-11-30; worktree `<worktrees-dir>\Campus_Ai-ca-05`, branch `feature/ca-05-teaching-classroom` from CA-04
HEAD `220f987`; local commits `c12fad4` backend, `9824790` tests, `41f8953` frontend + docs commit. Flags
`TEACHING_CLASSROOM_ENABLED` + `TEACHING_CLASSROOM_TENANT_IDS` / `NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED` default off;
migration `d5e8f2a4c6b7` (5 RLS tables + defaulted columns). CA-05.1–.6 and .8–.15 VERIFIED (CA-04.11 enforcement
done); CA-05.7 attachments VERIFIED against a local disposable Supabase Storage server (not hosted). Pre-correction final regression: backend 945/0/34
skipped, PG API 256 + 2 skipped (both then passed on a disposable Redis), RLS 54, migration up/down/up passed, frontend
264/264, tsc clean, ESLint 0 errors, browser smoke 4/4 + CA-05 4/4 + CA-04 2/2. After the corrections (targeted only):
29/29 + 50 backend, PG 53 / 2 Redis skips, local storage 2/2; full suites not rerun. Commits `c12fad4`, `9824790`,
`41f8953`, `5116370`, `a1fb016`, `5f09eb7` + closure docs commit. Record:
`docs/SESSION_HANDOFF_CA-05.md`.
- Assigned subject/section permissions (enforce the CA-04 faculty mappings: `services.institute_admin.assigned_section_ids` / `assigned_subject_ids`)
- Attendance correction and audit
- Complete assignment lifecycle
- Deadlines and late submissions
- Submission attachments
- Grade correction and protection
- Result publication
- Teacher announcements

## CA-06 — Student Experience & Lifecycle
**STATUS: CLOSED (Owner Accepted with Documented Limitations), 2026-11-30.** Record: `docs/SESSION_HANDOFF_CA-06.md` §17;
accepted limitations S1–S8 in `docs/KNOWN_ISSUES.md`. Worktree `<worktrees-dir>\Campus_Ai-ca-06`,
branch `feature/ca-06-student-experience` from CA-05 closure HEAD `8ab18ef`; local commits `fec19c9`, `c41a669`,
`f931406`, `d3f5f9c`, `81a1a03` + closure docs commit; flags off by default; migration `e6f9a3b5d7c8` (`student_profiles`, RLS). Final regression:
backend 998/0/36 skipped, PG API 261/2 skipped (Redis), RLS 54, migration up/down/up passed, frontend unit 285/285, tsc
clean, ESLint 0 errors, browser smoke 4/4 + CA-06 3/3 + CA-05 4/4 + CA-04 2/2. Deferred: scheduled/e-mail reminders,
interview schedules and offer-expiry notifications/enforcement (CA-07), subject-wise attendance. Record:
`docs/SESSION_HANDOFF_CA-06.md`. Full suites ran on `f931406`; not re-run after the e2e-only `d3f5f9c`.
- Student profile and academic dashboard
- Academic progress and attendance history
- Assignment dashboard and submissions
- Marks and feedback visibility (approved CA-05 behaviour: assignment grades visible immediately; subject results via publication)
- Assignment reminders
- Study materials and doubt management (doubts are not yet section-scoped — CA-05 limitation)
- Notifications and announcements
- Leave/OD tracking
- Student skills, projects, ECA and internships
- Verified portfolio
- Placement and offer tracking
- Resume PDF export
- Student data export

## CA-07 — Placement & Recruitment Management
**STATUS: CLOSED (Owner Accepted with Documented Limitations), 2026-12-01.** Record: `docs/SESSION_HANDOFF_CA-07.md` §18 (owner policies A–G applied in the correction round, §17). Branch
`feature/ca-07-placement-recruitment` from `85d9f7e`; modules A–L behind `PLACEMENT_RECRUITMENT_ENABLED` + tenant allow-list (default off).
Covers the CA-06 deferrals (interview rounds/schedules, interview and offer-expiry notifications, offer-expiry enforcement — in-app,
no scheduler). Correction round: offer revocation/reneging, one accepted offer + approved upgrade, rejection guard, institute time zone, read-only HOD/principal, record-based reports. Limitations (`docs/KNOWN_ISSUES.md`): P2/P6/P8/P9 resolved; P1, P3–P5, P7, P10–P15 open and accepted; evidence: `docs/SESSION_HANDOFF_CA-07.md` §17.6, §18.3 (full backend
suite ran at `50e51ea`; later commits frontend-only / docs-only).
- Company verification
- Recruiter management
- Placement drives
- Eligibility validation
- Applications and shortlisting
- Interview rounds and scheduling
- Feedback and selection
- Offers and expiry enforcement
- Final placement records and reports

## CA-08 — AI Career Intelligence & RAG Engineering
**STATUS: CLOSED — Owner Accepted with Documented Limitations (2026-12-01).** Started with owner approval 2026-12-01. Worktree `<worktrees-dir>\Campus_Ai-ca-08`, branch `feature/ca-08-ai-career-intelligence` from CA-07 closure `4bbc8eb`; flags `AI_CAREER_INTELLIGENCE_ENABLED` + `AI_CAREER_INTELLIGENCE_TENANT_IDS`, worker `CAREER_INTELLIGENCE_ENABLED`, `NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED` (all off); migration `b7d9f1a3c5e8` (8 RLS tables). Real Groq (`openai/gpt-oss-120b`, now the default model) validated locally on synthetic data for mentor, résumé and ATS (handoff §17–§18); Gemini and staging not verified (R1). Accepted limitations stay open (R22 heuristic citation checks, R24, R25, Linux `worker.py` + Redis on staging, R1 staging); five pilot gates in `docs/KNOWN_ISSUES.md`. Record: `docs/SESSION_HANDOFF_CA-08.md`.
- AI Career Mentor
- Document ingestion
- Chunking and embeddings
- Qdrant retrieval
- Institute-scoped retrieval
- Grounded answers and citations
- Hallucination handling
- Evaluation dataset and metrics
- Resume, ATS and Proof Score quality
- AI consent, provider failures, latency and cost

## CA-09 — AI Mock Interview & Assessment Platform
**STATUS: CLOSED — Owner Accepted with Documented Limitations (2026-12-02).** Started with owner approval 2026-12-02. Worktree `<worktrees-dir>\Campus_Ai-ca-09`, branch `feature/ca-09-ai-mock-interview-assessment` from CA-08 closure `420ac89`; final code `7006e97`. The ten items below were already implemented by the Mock Interview subsystem (historical Phases 3–9); CA-09 verified them on the integrated baseline, fixed M1 and resolved the owner-ordered corrections M5 (per-session AI-processing consent, JD-skills acknowledgement, quota only for started interviews) and M7 (30-minute pending-interview expiry); migration `c2e4a6b8d0f1` (additive, RLS). Final evidence on `7006e97`: `tests_pg_api` 277 passed / 2 skipped (Redis), full backend 1 156 passed / 47 skipped, Playwright 9/9, frontend unit 323, tsc clean, ESLint 0 errors; RLS 40/40 from the earlier recorded run. Accepted limitations still open: M2/R25, M3, M4, M6, M8; CA-08 pilot gates still outstanding. Flags off by default. Record: `docs/SESSION_HANDOFF_CA-09.md` §14.
- Text interview
- Question generation
- Evaluation
- Voice workflow
- Video workflow
- Microphone/camera verification
- Coding review workflow
- Company profiles
- Feedback and interview history
- Operations and concurrency tests

## CA-10 — Analytics, Communication & Platform Optimization
**STATUS: CLOSED — Owner Accepted with Documented Limitations** (2026-12-02; limitations A1–A10 open in `docs/KNOWN_ISSUES.md`). Started 2026-12-02 with owner approval; worktree `<worktrees-dir>\Campus_Ai-ca-10`, branch
`feature/ca-10-analytics-communication-optimization` from `045d118`; local commits + a docs-only closure commit. Flags off by default, allow-list empty, no institute enabled. Details: `docs/SESSION_HANDOFF_CA-10.md`.
- Principal dashboard — implemented (principal = teacher with an institute-wide read-only grant; admins)
- HOD dashboard — implemented (HOD = teacher with department grants)
- Department analytics — implemented (sections, at-risk students, queues)
- Attendance/performance reports — implemented (+ CSV/XLSX export with identical scope, audited)
- Placement analytics — CA-07 report export added (P3); placement blocks on the CA-10 dashboards
- Audit history — implemented (search, filters, export; admins)
- Missing notifications — verification decisions, leave/OD submitted + staff cancellation, sign-up approved (owner set)
- Search and filtering — reports/audit paged + searchable; legacy Users page paged + searchable
- Legacy and duplicate workflow cleanup — hide + document (deprecation list); nothing deleted
- Regression testing — handoff §8 and §11 (Playwright 9/9, twice on fresh databases)
- Not in CA-10 (owner decisions): scheduler / scheduled announcements (CA-02), doubt notifications, e-mail/SMS

## CA-11 — Extended College Department Management
- Admissions
- Fees and finance
- Examination management
- Grievance/helpdesk
- Library
- Hostel
- Transport
- Parent/guardian portal

These are future expansion modules. Do not start any of them without the owner's approval.

---

## New-session startup procedure (every CA phase session)
1. Read `CLAUDE.md`.
2. Read `docs/PROJECT_STATE.md`.
3. Read `docs/ROADMAP.md` (this file).
4. Read `docs/KNOWN_ISSUES.md` and the relevant phase handoff (`docs/SESSION_HANDOFF_CA-xx.md`).
5. Inspect Git branch, worktree list, `git status` and latest commit.
6. Confirm the exact authorized phase and scope with the owner.
7. Work on only one approved phase per session.
8. Update the documentation and the handoff before ending the session.

One dedicated session focuses on one phase. Never silently start the following phase.

## Rules that apply to every phase
- One phase at a time, only after explicit owner approval, in an isolated worktree/branch based on the verified
  release baseline (never on unmerged work of another phase).
- No commit, push, PR, merge or deployment without explicit owner authorization; never push `main` (Vercel deploys it).
- New behaviour behind a flag that defaults OFF (owner-approved safety gates are the exception); migrations additive only.
  Sessions run them only against throwaway databases; hosted migrations follow `deploy/README.md` and run before the code.
- A phase closes only with recorded evidence (exact commands and results) and the owner's approval.
