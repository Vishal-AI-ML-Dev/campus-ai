# CampusAI — Project State (product level)

**Last updated:** 2026-11-29 (CA-03 implementation session; local, uncommitted — see `docs/SESSION_HANDOFF_CA-03.md`).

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
| CA-03 — Account & Password Management | **READY FOR OWNER APPROVAL** — CA-03.1–CA-03.6 implemented on the local branch `feature/ca-03-account-password` (uncommitted, flags off). Verified 2026-11-29: full backend suite 871 passed / 0 failed / 34 skipped (opt-in Postgres RLS suites); Alembic upgrade/downgrade on a disposable PostgreSQL 16; browser workflows A–D (flags ON) 40/40 and E (flags OFF) 12/12; frontend tsc/lint/unit (230/230) clean. CA-03.7–CA-03.9 deferred. Security correction 2026-11-29: refresh rotation now serializes with password change / admin reset on the `users` row lock (re-check after lock); re-verified: full backend suite 878 passed / 0 failed / 34 skipped, `tests_pg_api` 247 passed / 2 skipped (Redis), Postgres RLS 34 passed, frontend unit 230/230. Login-vs-reset race also fixed (same lock + hash re-check); targeted regression only (full suite not re-run): 85 passed (auth, refresh, password, race, GUC, RBAC, tenant isolation) and Postgres lock tests 5 passed. Evidence: `docs/SESSION_HANDOFF_CA-03.md` §15–§17 |
| CA-04 … CA-11 | Future planned phases |

## Next-session starting point
**CA-03 owner approval** of the local branch `feature/ca-03-account-password` in `D:\Campus_Ai-mock-interview`
(`docs/SESSION_HANDOFF_CA-03.md` §14–§17): review, commit decision (explicit paths), flag decision per environment.
No release action and no CA-04 without explicit authorization.

## Baseline (inspected 2026-11-29)
- **Release baseline:** `origin/main` = `9a11af7` (merge of PR #3, `fix/frontend-ui-stability`; PRs #1–#3 merged
  2026-11-26 … 2026-11-28). GitHub CI results not verified locally (`gh` CLI unavailable).
- **Worktrees (all preserved):**
  - `D:\Campus_Ai-mock-interview` — was `fix/frontend-ui-stability` @ `e9a34de`; since the CA-03 session on
    **`feature/ca-03-account-password`** from `origin/main` `9a11af7` (same tree; uncommitted CA-03 work + owner files). Owner
    changes: modified `backend/scripts/reset_password.py`; untracked `.claude/`, `docker-compose.override.yml`,
    `docs/mock-interview/PHASE_7/8/9_MASTER_HANDOFF.md`, `frontend/AGENTS.md`. Uncommitted documentation from
    2026-11-29: `docs/ROADMAP.md`, `docs/PROJECT_STATE.md`, `docs/KNOWN_ISSUES.md`, `docs/SESSION_HANDOFF_CA-03.md`,
    edit to `CLAUDE.md`.
  - `D:\Campus_Ai-tenant-hardening` — `fix/tenant-section-hardening` @ `9a11af7`, uncommitted CA-01 work.
  - `D:\Campus_Ai` — original protected checkout, `feature/student-approval` @ `7f99e0b`.
- **Alembic:** 62 revisions, head `f3a5c7e9b1d2` on `origin/main`. CA-03 branch (local): 63 revisions, head
  `b8d4f6a2c1e3` (`users.must_change_password`, `password_changed_at`, `token_version`).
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
