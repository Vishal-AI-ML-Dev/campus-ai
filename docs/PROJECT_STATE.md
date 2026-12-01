# CampusAI — Project State (product level)

**Last updated:** 2026-12-01 (CA-07 closed by the owner with documented limitations — `docs/SESSION_HANDOFF_CA-07.md` §18; CA-08 planned, not started; CA-06 closed by the owner with documented limitations — `docs/SESSION_HANDOFF_CA-06.md` §17; CA-05 closed by the owner — `docs/SESSION_HANDOFF_CA-05.md` §15; CA-04 closed 2026-11-30; CA-03 closed 2026-11-29).

This file records the **phase execution status** of the master roadmap (`docs/ROADMAP.md`). It does not repeat other
documents:
- Release source of truth (Git history, test evidence, blockers B-1…B-8, owner decisions, gates):
  `docs/CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md` — its "Last verified 2026-11-25" Git and test facts are historical
  (see "Baseline" below for what changed since).
- AI Mock Interview subsystem state (its own historical Phases 1–10): `docs/mock-interview/PROJECT_STATE.md`.
- Feature status by module and flag: root `README.md` §4. Known gaps: `docs/KNOWN_ISSUES.md`.

## Official phase naming
All CampusAI-wide phases use the permanent `CA-` prefix, **CA-00 … CA-11** (mapping from the earlier "Phase 0 /
10–20" numbers in `docs/ROADMAP.md`). The Mock Interview subsystem's historical "Phase 1–10" numbering is a separate
scheme and is not renamed; **`CA-10` = Analytics, Communication & Platform Optimization**, not Mock Interview Phase 10.

## Execution status

| Phase | Status |
|---|---|
| CA-00 — Project Foundation & Documentation | Existing baseline and documentation audit available (two read-only audits, 2026-11-29) |
| CA-01 — Multi-Tenant Security & Isolation | **Deferred by owner** (uncommitted work preserved in `D:\Campus_Ai-tenant-hardening`) |
| CA-02 — Pilot Readiness & Release Acceptance | **Deferred by owner** |
| CA-03 — Account & Password Management | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-11-29. CA-03.1–CA-03.6 accepted; CA-03.7 lockout, CA-03.8 forgot-password email (pending an email provider), CA-03.9 session management / logout everywhere DEFERRED. Flags default off. Committed locally on `feature/ca-03-account-password` (`8155947` backend, `ffaf9c7` tests, `3b78b4b` frontend, `a5fb4fc` docs, plus a docs-only closure commit); not pushed, no PR, not merged, not deployed. Evidence (chronology): full backend suite 878 passed / 0 failed / 34 skipped, `tests_pg_api` 247 passed / 2 skipped, Postgres RLS 34 passed — all **before** the final login-vs-reset fix; **after** it: targeted backend regression 85 passed, SQLite concurrency 11 passed, Postgres lock 5 passed. Migration up/down/up on disposable PostgreSQL 16 passed; frontend unit 230 passed, tsc passed, lint 0 errors (2 existing warnings); browser workflows A–D 40/40 and E 12/12 before the final fixes. Not rerun after the final fix: full backend / Postgres API / RLS suites, browser workflows; Playwright smoke not run; 2 Redis tests skipped — accepted by the owner. `docs/SESSION_HANDOFF_CA-03.md` §18 |
| CA-04 — Institute Administration & Academic Structure | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-11-30. Worktree `D:\Campus_Ai-ca-04`, branch `feature/ca-04-institute-administration` from CA-03 HEAD `2c6b93c`, local commits `d8dadb1` backend, `e4c1b1e` tests, `5ff244f` frontend, `c8568c4` docs + a docs-only closure commit. CA-04.1–.10 and .12–.15 VERIFIED; CA-04.11 IMPLEMENTED — ENFORCEMENT DEFERRED TO CA-05. Accepted limitations: teacher access not yet restricted to assigned sections (→ CA-05), OQ-1 inactive-institute login (security / pilot-readiness concern), legacy Users/Departments pages 50-row limit, no UI undo for a wrong promotion, pre-existing missing `ix_departments_code`. Flags `INSTITUTE_ADMIN_ENABLED` / `NEXT_PUBLIC_INSTITUTE_ADMIN_ENABLED` default off. Migration `c4a7e1d2b3f5` (8 RLS tables + nullable columns). Final suites: backend 920 passed / 0 failed / 34 skipped; `tests_pg_api` 253 passed / 2 skipped; PG RLS + isolation 54 passed (+4 rerun); PG migration up/down/up passed; frontend unit 246/246, tsc clean, ESLint 0 errors (2 existing warnings); browser smoke 4/4 (44 pages) + CA-04 browser workflow 2/2; long suites run sequentially in chunks, every chunk exit 0. Not pushed, no PR, not merged, not deployed. `docs/SESSION_HANDOFF_CA-04.md` |
| CA-05 — Teaching & Classroom Management | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-11-30 (`docs/SESSION_HANDOFF_CA-05.md` §15). Accepted limitations: enforcement only with the flag on (mappings must be verified first); storage verified on a local disposable Supabase Storage server, not hosted; full suites not rerun after the final corrections. Commits `c12fad4`, `9824790`, `41f8953`, `5116370`, `a1fb016`, `5f09eb7` + closure docs commit; not pushed/merged/deployed. History: after the owner's acceptance corrections (commit `a1fb016`): teacher student list always scoped to assigned sections (feature on), legacy resubmission never erases a grade (feature off too; history + audited grade events), CA-05.7 verified against a local disposable Supabase Storage server (live test 2/2); targeted tests SQLite 29 + 50, PG 53 passed / 2 skipped (Redis); full suites not rerun (instructed). Original record: Worktree `D:\Campus_Ai-ca-05`, branch `feature/ca-05-teaching-classroom` from CA-04 HEAD `220f987`, local commits `c12fad4` backend, `9824790` tests, `41f8953` frontend + a docs commit. CA-05.1–.6 and .8–.15 VERIFIED (CA-04.11 teacher-to-section authorization now enforced); CA-05.7 attachments IMPLEMENTED (verification later done, see above). Owner decisions: graded submissions locked unless the teacher allows one resubmission (history kept); results draft → published by assigned teacher or admin; leave/OD decided by teachers of the student's section; flags `TEACHING_CLASSROOM_ENABLED` + `TEACHING_CLASSROOM_TENANT_IDS` (empty = no institute) / `NEXT_PUBLIC_TEACHING_CLASSROOM_ENABLED`, default off; deploy files registered (approved). Migration `d5e8f2a4c6b7` (5 RLS tables + defaulted columns). Final suites: backend 979 collected → 945 passed / 0 failed / 34 skipped; `tests_pg_api` 258 → 256 passed / 2 skipped (both passed afterwards on a disposable Redis); PG RLS + isolation 54 passed; PG migration up/down/up with data passed; frontend unit 264/264, tsc clean, ESLint 0 errors (2 existing warnings); browser smoke 4/4 (44 pages) + CA-05 workflows 4/4 + CA-04 workflow 2/2. Not pushed, no PR, not merged, not deployed. `docs/SESSION_HANDOFF_CA-05.md` |
| CA-06 — Student Experience & Lifecycle | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-11-30 (`docs/SESSION_HANDOFF_CA-06.md` §17). Accepted limitations S1–S8 (`docs/KNOWN_ISSUES.md`): in-app reminders only, doubts reused (teacher scoping open), interview/offer-expiry items deferred to CA-07, no subject-wise attendance, no Indic résumé fonts, no dedicated export/PDF rate limit, inherited legacy assignment-route institute check; full suites not re-run after the e2e-only commit `d3f5f9c`. Worktree `D:\Campus_Ai-ca-06`, branch `feature/ca-06-student-experience` from CA-05 closure HEAD `8ab18ef`; local commits `fec19c9` backend, `c41a669` tests, `f931406` frontend, `d3f5f9c` e2e spec fix, `81a1a03` docs + a docs-only closure commit. CA-06.1–.26 VERIFIED except: .10 delivery (scheduled/e-mail) DEFERRED (in-app reminders verified), .12 doubts reused unchanged, .15 interview/offer-expiry notifications DEFERRED to CA-07, .5 subject-wise attendance not available (data model), .23 interview schedules not available (CA-07). Owner decisions: `fpdf2` + bundled DejaVu fonts; new RLS table `student_profiles` for the only student-editable fields; flags `STUDENT_EXPERIENCE_ENABLED` + `STUDENT_EXPERIENCE_TENANT_IDS` (empty = no institute) / `NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED`, default off; flagged portfolio records editable back to pending, verified locked. Migration `e6f9a3b5d7c8` (1 RLS table). Final suites (sequential): backend 1034 → 998 passed / 0 failed / 36 skipped; `tests_pg_api` 263 → 261 passed / 2 skipped (Redis); PG RLS + isolation 54 passed; PG migration up/down/up with data passed; frontend unit 285/285, tsc clean, ESLint 0 errors (2 existing warnings); browser smoke 4/4 (44 pages), CA-06 workflows 3/3, CA-05 4/4, CA-04 2/2 (two first-run failures were a test-repeatability bug and a seed error, §11.2); manual API acceptance 16/16. Limitations S1–S8 (`docs/KNOWN_ISSUES.md`). Not pushed, no PR, not merged, not deployed. `docs/SESSION_HANDOFF_CA-06.md` |
| CA-07 — Placement & Recruitment Management | **CLOSED (Owner Accepted with Documented Limitations)**, 2026-12-01 (`docs/SESSION_HANDOFF_CA-07.md` §18). 12 modules (companies, recruiters, drives, eligibility, applications, shortlisting, interview rounds, feedback/results, offers + expiry, in-app notifications, placement records, dashboards/reports). Worktree `D:\Campus_Ai-ca-07`, branch `feature/ca-07-placement-recruitment` from CA-06 closure HEAD `85d9f7e`; first submission `441e96c`…`b451bff`; owner-approved correction round (policies A–G: TPO/admin revocation with reason, cancelled records, one accepted offer + TPO-approved upgrade, rejection guard, institute time zone default Asia/Kolkata, read-only HOD and principal without packages) in `8c8ebfd` backend, `d647b71` tests, `50e51ea` frontend, `45465f7` access guard + spec fixes, + docs. Migration `a3c5e7f9b1d2` (additive; after `f8b2c4d6e1a3`). Flags unchanged, default off (`PLACEMENT_RECRUITMENT_ENABLED` + `PLACEMENT_RECRUITMENT_TENANT_IDS` empty / `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED`; needs Placement Hub v2). Evidence (handoff §17.6): one clean full backend run at `50e51ea` **1038 passed / 0 failed / 0 errors / 36 skipped** (1074 collected, 1:52:11) — the earlier "1022 passed" figure combined re-runs and is withdrawn; `tests_pg_api` 268 passed / 2 skipped (Redis); PG RLS + isolation 55 passed; migration check passed; frontend unit 304/304, tsc clean, ESLint 0 errors; browser smoke 4/4, CA-07 2/2 (×2), CA-04 2/2, CA-05 4/4 on re-run (one intermittent failure, P15, not CA-07 code), CA-06 3/3, mocked recruiter/offers 10/10. Full backend run was at `50e51ea`; `45465f7` is frontend-only and later commits are docs-only (not re-run on the final HEAD). Resolved during CA-07: P2, P6, P8, P9; accepted open limitations P1, P3–P5, P7, P10–P15 (`docs/KNOWN_ISSUES.md`). Flags off by default, allow-list empty, no institute enabled. Not pushed, no PR, not merged, not deployed. `docs/SESSION_HANDOFF_CA-07.md` §17–§18 |
| CA-08 — AI Career Intelligence & RAG Engineering | **PLANNED / NOT STARTED** — needs separate, explicit owner approval; no branch or worktree |
| CA-09 … CA-11 | Future planned phases |

## Next-session starting point
**CA-07 is CLOSED — Owner Accepted with Documented Limitations** (2026-12-01, `docs/SESSION_HANDOFF_CA-07.md` §18). Next phase in
the roadmap: **CA-08 — AI Career Intelligence & RAG Engineering — PLANNED / NOT STARTED**; it needs separate, explicit owner approval
(no CA-08 branch or worktree exists). **CA-01 and CA-02 remain deferred by the owner** and must be addressed before a real college
pilot or production readiness. Separately, the CA-03 release (push of `feature/ca-03-account-password`, PR, merge, per-environment flag decision, migration on
real databases) awaits owner approval; nothing has been pushed.

## Baseline (inspected 2026-11-29)
- **Release baseline:** `origin/main` = `9a11af7` (merge of PR #3, `fix/frontend-ui-stability`; PRs #1–#3 merged
  2026-11-26 … 2026-11-28). GitHub CI results not verified locally (`gh` CLI unavailable).
- **Worktrees (all preserved):**
  - `D:\Campus_Ai-mock-interview` — was `fix/frontend-ui-stability` @ `e9a34de`; since the CA-03 session on
    **`feature/ca-03-account-password`** from `origin/main` `9a11af7` (CA-03 committed locally in 5 commits, no upstream; owner files uncommitted). Owner
    changes: modified `backend/scripts/reset_password.py`; untracked `.claude/`, `docker-compose.override.yml`,
    `docs/mock-interview/PHASE_7/8/9_MASTER_HANDOFF.md`, `frontend/AGENTS.md`. The 2026-11-29 docs (`docs/ROADMAP.md`,
    `docs/PROJECT_STATE.md`, `docs/KNOWN_ISSUES.md`, `docs/SESSION_HANDOFF_CA-03.md`) are now committed on the CA-03
    branch; the `CLAUDE.md` edit stays uncommitted.
  - `D:\Campus_Ai-tenant-hardening` — `fix/tenant-section-hardening` @ `9a11af7`, uncommitted CA-01 work.
  - `D:\Campus_Ai` — original protected checkout, `feature/student-approval` @ `7f99e0b`.
- **Alembic:** 62 revisions, head `f3a5c7e9b1d2` on `origin/main`. CA-03 branch (local): 63 revisions, head
  `b8d4f6a2c1e3` (`users.must_change_password`, `password_changed_at`, `token_version`). CA-04 branch (local): 64
  revisions, head `c4a7e1d2b3f5`.
- **CA-04 worktree:** `D:\Campus_Ai-ca-04` — `feature/ca-04-institute-administration` from `2c6b93c` (CA-03 HEAD).
- **CA-05 worktree:** `D:\Campus_Ai-ca-05` — `feature/ca-05-teaching-classroom` from `220f987` (CA-04 HEAD). Alembic:
  65 revisions, head `d5e8f2a4c6b7`. It has no backend venv of its own (Python ran from the CA-03 worktree's venv) and
  its own `frontend/node_modules` (`npm ci`).
- **Last recorded full backend run:** 835 passed / 0 failed / 34 skipped (2026-11-25, release handoff §4). PostgreSQL
  and RLS suite results are historical runs only.

## CA-00 audit outputs (delivered in session, 2026-11-29, read-only)
1. Feature inventory & test-coverage audit.
2. Product gap discovery audit: 72 gaps (8 MUST, 27 SHOULD, 26 NICE, 11 FUTURE) plus 9 redundancy findings. The MUST
   items are listed in `docs/KNOWN_ISSUES.md`. Both audits were delivered as chat reports; this file and
   `KNOWN_ISSUES.md` are their only repository record.

## Protected resources
`.env` files (values never read), `docker-compose.override.yml` (never opened), `ai-worker/qdrant_data/` (never
touched), `backend/scripts/reset_password.py` (owner changes), `D:\Campus_Ai`, `D:\Campus_Ai-tenant-hardening`.
