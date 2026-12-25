# Session Handoff — CA-07 — Placement & Recruitment Management

**Official name:** CA-07 — Placement & Recruitment Management (previous ID: Phase 16).
**Status:** **CLOSED — OWNER ACCEPTED WITH DOCUMENTED LIMITATIONS** (2026-12-01, §18). Implementation authorized
2026-11-30; owner audit → owner-approved correction round 2026-12-01 (§17) → owner acceptance 2026-12-01 (§18). Flags default
**off**; no institute enabled. Local commits only: no push, no PR, no merge, no deployment.
**Sessions:** 2026-11-30 (implementation), 2026-12-01 (correction round, §17; documentation-only closure, §18).

> Do not silently continue into CA-08 (or CA-01/CA-02) from a CA-07 session.

## 1. Git and worktree
| Item | Value |
|---|---|
| Worktree | `<worktrees-dir>\Campus_Ai-ca-07` (new; `git worktree add -b feature/ca-07-placement-recruitment <worktrees-dir>/Campus_Ai-ca-07 85d9f7e` — historical example; supply your own local path) |
| Branch | `feature/ca-07-placement-recruitment` (no upstream) |
| Base | `85d9f7e` "docs(ca-06): close student experience phase" = HEAD of `feature/ca-06-student-experience` (verified; the CA-06 worktree is at the same commit) |
| Backend venv | `backend/.venv` created in this worktree with `uv sync --frozen` (lockfile unchanged) |
| Other worktrees | `<repo-root>`, `<worktrees-dir>\Campus_Ai-tenant-hardening`, `<worktrees-dir>\Campus_Ai-mock-interview`, `<worktrees-dir>\Campus_Ai-ca-04/05/06` — not modified |

## 2. Initial gap analysis (read-only inspection of `85d9f7e`)
CampusAI already contains three placement layers. CA-07 **extends** them; it does not add a fourth drive model or a
third eligibility engine (`docs/KNOWN_ISSUES.md` already lists "two eligibility engines" as a redundancy).

| Area | Existing | Gap closed by CA-07 |
|---|---|---|
| Companies | `recruiters` row per company (name, website, about, status pending/active/suspended); created only by inviting an HR (P9-D10 deferred "company without HR") | Company profile (industry, HQ, contact), verification `pending → verified / rejected`, activate/deactivate (sets the existing `suspended` status, which no API set before), search, history, placement history |
| Recruiters | `recruiter_users` login links + single-use invites (`/recruiters/invite`, `/accept-invite`) | Recruiter **records** (name, official e-mail, phone, designation, active) separate from logins; login access only via the existing invite flow, now also for an existing company |
| Drives | Legacy `drives` + Placement Hub v2 `placement_drive_settings` (draft → published → closed → completed, cancelled; window; departments; graduation years; 10th/12th; backlogs; one-offer policy) | Company-linked drives with employment type, drive date, vacancies, selection process; verified/active company required to publish; cancellation reason; edit rules once applications exist; drive history |
| Eligibility | v2 engine with reasons, missing data = "not recorded" = fails | Academic status criterion (CA-04 enrolment `active`), snapshot of the evaluation at application time |
| Applications / shortlisting | v2 apply (unique per drive+student, window, compare-and-set status, history events, bulk ≤ 200, withdrawal) | Reused unchanged; CA-07 adds the eligibility snapshot and a derived "in interview" stage |
| Interview rounds | **none** (CA-06 S2) | Rounds, ordering, per-student schedules, reschedule/cancel, attendance, results, publication, corrections, history |
| Offers | `offers` (extended/accepted/declined/withdrawn), recruiter-issued only, `expires_on` stored but **not enforced** | TPO-issued offers, expiry enforced server-side (`expired` status), status history, conflict-safe responses |
| Final placement records | none (placed is derived, P9-D4) | `placement_records` per accepted offer, corrections audited |
| Notifications | in-app only (`notifications`), no e-mail provider, no scheduler | Interview, result, offer and expiry notifications (in-app), de-duplicated and logged |
| Reports | v2 analytics/dashboard (TPO/admin) | CA-07 funnel/package/department/company/batch reports incl. HOD scope |
| HOD / Principal | **no such roles** exist | see D4 |

## 3. Design decisions (taken in this session under the owner's delegation; listed for owner review)
| # | Decision |
|---|---|
| D1 | CA-07 builds on Placement Hub v2. Gate: `PLACEMENT_RECRUITMENT_ENABLED` + `PLACEMENT_RECRUITMENT_TENANT_IDS` (empty = no institute) **and** Placement Hub v2 enabled for the institute (so legacy routes cannot bypass the v2 rules, P9-D6). Frontend `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED`. All default off. |
| D2 | A company is the existing `recruiters` row; CA-07 adds a 1:1 `placement_company_profiles` row. Only a **verified and active** company can have a drive published or an offer issued (CA-07 on). Students cannot create companies. |
| D3 | Recruiter records (`placement_recruiter_contacts`) never grant login. Login access is only through the existing single-use invite flow. Deactivating a record that is linked to a login also deactivates that login account (`users.is_active`, checked on every request). |
| D4 | No new roles. **Principal = the institute `admin` role** (institute-wide view). **HOD = a teacher granted read-only placement access to a department** by an admin (`placement_department_viewers`). Teachers without a grant get 403. **Changed 2026-12-01 (Policies F/G, §17.1):** HOD = teacher with department grants by TPO/admin; principal = teacher with an admin-granted read-only oversight grant; admin keeps full rights; neither reader sees individual packages. |
| D5 | No new application status: "in interview" is derived (shortlisted + scheduled in a round). The v2 status rules and P9-D8 withdrawal stay unchanged. |
| D6 | Offer expiry: `expires_on` is inclusive; an offer expires when the UTC date is after `expires_on` (same UTC server-clock convention as CA-06). New `offer_status` value `expired` (additive enum migration, P9-D8 precedent). Expiry is applied by an idempotent sweep run on every CA-07 offer read/response and by a TPO "run expiry check" action — **no scheduler exists**, so nothing runs while nobody uses the system; acceptance is still refused by date even if the sweep has not run. **Changed 2026-12-01 (Policy E, §17.1):** deadlines use the institute's IANA time zone (default Asia/Kolkata); valid through the end of the local date. |
| D7 | A final placement record is created for every accepted offer (unique per offer). "Placed students" keeps the approved P9-D4 definition (selected application OR accepted offer); package statistics use each placed student's **best accepted** package so a student with several offers is counted once. **Changed 2026-12-01 (Policies B/C, §17.1):** one active accepted offer per student; a second only through a TPO/admin-approved upgrade; reports use active placement records. |
| D8 | Interviewer feedback and scores are confidential (staff/recruiter only). Students see their schedule, attendance and the outcome only after the TPO publishes the round's results, plus an optional student-visible remark. |
| D9 | Published results are final; a TPO/admin correction requires a reason and keeps old/new values in the history. **Extended 2026-12-01:** corrections are versioned (optimistic concurrency) and reach the reports. |
| D10 | Notifications are in-app only (no e-mail/SMS provider exists). Each placement notification is written once per event key (`placement_notification_log`, unique per institute) — retries cannot duplicate it; the log is the observable delivery record. |
| D11 | The TPO/admin can issue an offer directly (company of the drive must be verified and active); the recruiter-portal offer flow stays. **Extended 2026-12-01:** a re-issue needs a reason and keeps the earlier terms in the offer history. |
| D12 | (Added during implementation) With CA-07 on, a published drive whose company is later deactivated or loses verification takes **no new applications** (existing applications, rounds and offers are kept). |

## 4. Module status
Vocabulary: VERIFIED (implemented + automated SQLite tests + real-Postgres test where listed + browser workflow where
listed) / IMPLEMENTED / DEFERRED / NOT IMPLEMENTED.

| Module | Status | What exists (CA-07 on for the institute) |
|---|---|---|
| A Company management | **VERIFIED** | Create (duplicate name per institute → 409), view (profile, contacts, portal logins, drive history with applications / selected / accepted offers, placed students), edit (audited field names), verification `pending → verified / rejected` (reason required to reject; reopen to pending), activate / deactivate (reason required; suspends the recruiter portal via the existing `suspended` status), search (name / industry / HQ, literal wildcards) + filters, append-only history. Students cannot reach any of it (403) |
| B Recruiter management | **VERIFIED** | Recruiter records (name, official e-mail unique per institute, phone, designation, active) per company; edit (linked login's e-mail locked); activate / deactivate (also deactivates the linked login immediately — `users.is_active`); single-use login invite only for an active record of a verified, active company, through the existing hashed-token accept-invite route, which links the record to the new login; recruiter sees only its company's drives |
| C Drive management | **VERIFIED** | Company-linked drives with title, JD, location, CTC + details, employment type, drive date, vacancies, selection process, criteria and window (Placement Hub v2 settings reused); draft → published → closed → completed, cancelled (reason required, stored); publish only for a verified, active company (also enforced on the v2 lifecycle route); edits: everything while draft; once students applied, criteria and company are locked (409, field list); search / filters; history |
| D Eligibility engine | **VERIFIED** | The existing v2 engine (one engine, not a third one) + CA-07 criterion **Academic status** (CA-04 enrolment `active`; missing = fails, never assumed). Reasons per criterion; missing student data fails with "not recorded" (existing v2 rule). Snapshot (eligible, reasons, metrics) stored at application time and never rewritten (tested after the enrolment changes) |
| E Student applications | **VERIFIED** (reused) | Apply / withdraw / status history stay on Placement Hub v2 (unique per drive + student → 409; window / lifecycle / deadline from the server clock; legacy route delegates); CA-07 adds the snapshot, the company check (D12) and a derived stage (`in_interview`, `offer_received`, `offer_accepted`) in the student journey |
| F Shortlisting | **VERIFIED** (reused + UI) | v2 single and bulk status with compare-and-set, notes, history and audit; CA-07 UI: applicants with current eligibility, shortlist / select / reject (optional internal remark), application detail with snapshot + history + rounds |
| G Interview rounds | **VERIFIED** | Rounds (type, order, rename, reorder — locked once results are published, planned → in progress → completed, cancel with notification of scheduled students); candidates: round 1 = shortlisted / selected applications, later rounds = published "passed" in the previous non-cancelled round; schedule (future only, ≤ 12 h, online needs an http(s) link, offline a venue; per-student overlap detection across all drives → 409), reschedule (reason required, old/new kept), cancel (reason), attendance, interviewer names (free text — interviewers are not user accounts); optimistic `version` on every write |
| H Feedback and results | **VERIFIED** | Draft result (outcome, score 0-100, confidential feedback, student remark) by staff or the drive's recruiter; absent cannot pass; publish (TPO/admin) makes pass/fail final and visible; correction only by TPO/admin with reason, old/new kept, student notified; students never receive feedback or scores (schema has no such field) |
| I Offers | **VERIFIED** | TPO/admin issue (shortlisted/selected application, verified active company, deadline required, not in the past, ≤ 1 year), withdraw (reason), history; student accept / decline once (compare-and-set under the per-student lock; expected-status check); **expiry enforced** by date on both the new and the existing response route; `expired` status set by the idempotent sweep (D6); recruiter-portal offers follow the same company/deadline rules with CA-07 on |
| J Notifications | **VERIFIED (in-app only)** | New in-app events: interview scheduled / rescheduled / cancelled, round result (+ correction), offer extended (TPO path), offer expiring (≤ 2 days, once per deadline), offer expired (student + issuer), offer response (to the issuer), placement confirmed. Existing: drive published, application status. One delivery per event key; log visible to staff. **E-mail / SMS / push and scheduled delivery are not built** (no provider, no scheduler) |
| K Final placement records | **VERIFIED** | One record per accepted offer (unique), snapshot of company, role, package, joining, department, batch; corrections by TPO/admin with reason (old/new in history); "create missing records" for offers accepted before CA-07 (idempotent). Multiple offers: one record each; the student counts once (D7). Revoking an accepted offer is **not** supported (see §13) — *first submission; added in the correction round (§17.1, Policies A/B)* |
| L Dashboards and reports | **VERIFIED** | Overview (companies, verifications pending, drives, applications, shortlisted, in interview, selected, open/accepted offers, placed, packages); reports by department / batch / company / drive (conversion), offers by status, with the written definitions (`REPORT_DEFINITIONS`); TPO/admin institute-wide (admin = principal), HOD = granted departments only (403 otherwise); students: own journey; recruiters: own company. CSV export of the CA-07 reports is **not** built (the existing Placement Hub analytics export remains) |

## 5. Backend changes
- **New:** `app/models/placement_recruitment.py` (10 models), `app/schemas/placement_recruitment.py`,
  `app/services/placement_recruitment.py` (gate, roles, history, notifications, companies, recruiter records, drives,
  rounds, results, offers + expiry, records, journey, recruiter scope, HOD grants, reports),
  `app/routers/placement_recruitment.py` (60 routes under `/v1/recruitment` + the unversioned alias; router
  dependencies `apply_tenant_guc` + the gate).
- **Changed (all hooks are no-ops while CA-07 is off):** `core/config.py` (2 settings), `models/enums.py`
  (`OfferStatus.expired`; 8 notification-type constants, plain strings), `models/__init__.py`,
  `services/placement_management.py` (academic-status criterion in `DriveContext`/`evaluate` via an optional
  `student_id`; apply snapshot + company check; publish check + lifecycle history), `routers/placement.py`,
  `routers/placement_management.py`, `services/placement_insights.py` (pass `student_id` to `evaluate`),
  `routers/recruiters.py` (accept-invite links the record; extend/withdraw history + rules; offer lists run the expiry
  sweep; student response delegates to CA-07), `services/student_experience.py` (new types in the "placement"
  notification category), `main.py` (router), `deploy/compose.prod.yml`, `deploy/prod.env.example`,
  `deploy/check_compose_prod.py` (flag registration, default off; enabling needs `--approve`).
- No existing response schema, table, column or env var changed or removed. `OfferStatus` gains a value that only CA-07
  writes.

## 6. Database — migration `f8b2c4d6e1a3` (revises `e6f9a3b5d7c8`; 67 revisions)
Ten tenant tables, each ENABLE + FORCE RLS + `tenant_isolation`: `placement_company_profiles` (1:1 company),
`placement_recruiter_contacts`, `placement_drive_details` (1:1 drive), `placement_application_snapshots` (1:1
application), `placement_rounds` (`uq (drive_id, sequence)`, `uq (id, tenant_id)`), `placement_round_candidates`
(`uq (round_id, application_id)`, composite FK to the round of the same institute, window/score checks),
`placement_activity_events` (append-only history), `placement_records` (`uq offer_id`), `placement_notification_log`
(`uq (tenant_id, dedupe_key)`), `placement_department_viewers` (`uq (user_id, department_id)`). Composite
`(id, tenant_id)` FKs to `users` / `recruiters` / `placement_rounds`; FKs to drives / applications / offers / departments
are single-column and checked in the application (as for the v2 tables). Postgres: `ALTER TYPE offer_status ADD VALUE
'expired'`. Downgrade refuses while an offer is `expired`; otherwise drops the ten tables (the enum value stays,
unused). Added to the permanent RLS catalog test.

## 7. API (`/v1/recruitment`, flag-gated)
Access `GET /access`, `GET /options` · Companies `GET|POST /companies`, `GET|PUT /companies/{id}`,
`POST /companies/{id}/verification|active`, `GET /companies/{id}/history`, `GET|POST /companies/{id}/recruiters` ·
Recruiters `GET /recruiters`, `PUT /recruiters/{id}`, `POST /recruiters/{id}/active|invite`,
`GET /recruiters/{id}/history` · Drives `GET|POST /drives`, `GET|PUT /drives/{id}`, `POST /drives/{id}/lifecycle`,
`GET /drives/{id}/history`, `GET|POST /drives/{id}/rounds`, `PUT /drives/{id}/rounds/order` · `GET /applications/{id}` ·
Rounds `PUT /rounds/{id}`, `POST /rounds/{id}/status|publish`, `GET|POST /rounds/{id}/candidates`,
`GET /rounds/{id}/history` · Candidates `PUT /candidates/{id}/schedule|attendance|result`,
`POST /candidates/{id}/cancel|correct`, `DELETE /candidates/{id}` (untouched only), `GET /candidates/{id}/history` ·
Offers `GET|POST /offers`, `POST /offers/expiry-check`, `POST /offers/{id}/withdraw`, `GET /offers/{id}/history` ·
Records `GET /placements`, `POST /placements/sync`, `GET|PUT /placements/{id}`, `GET /placements/{id}/history` ·
`GET /reports/summary` · `GET /notifications/log` · `GET|POST /department-access`, `DELETE /department-access/{id}` ·
Student `GET /me/journey`, `POST /me/offers/{id}/respond` · Recruiter `GET /recruiter/drives`,
`GET /recruiter/drives/{id}/rounds`, `GET /recruiter/rounds/{id}/candidates`, `PUT /recruiter/candidates/{id}/result`.
Lists use `limit/offset` + `X-Total-Count`. Unknown body fields → 422.

## 8. Frontend
- **New:** `src/app/dashboard/placement-recruitment/page.tsx` (tabs from the server-reported role; `?tab=`; a tab the
  role lacks falls back), `src/components/placement-recruitment/` — `recruitmentCore.ts` (pure helpers),
  `recruitmentApi.ts` (types), `useRecruitmentAccess.ts` (one probe; nav entry), `shared.tsx` (CA-05 pager reused,
  history list, reason prompt), `CompaniesPanel.tsx` (companies + recruiters), `DrivesPanel.tsx` (drives, applicants,
  rounds, schedule/result forms), `OutcomesPanels.tsx` (offers, records), `InsightPanels.tsx` (overview, reports,
  HOD access, notification log), `PortalPanels.tsx` (student journey, recruiter rounds); unit tests
  `tests/unit/placementRecruitment.test.mjs`; browser spec `e2e/placement-recruitment.spec.ts`.
- **Changed:** `AppShell.tsx` ("Placements & Recruitment" nav only when the build flag is on AND the server reports
  the feature on with a tab for the role), `e2e/README.md`.
- CA-04 UI kit + `components/ui/states.tsx`; inline confirmations (with reason where required); no browser storage; no
  mock data; external links only http(s) with `noopener noreferrer`; deadlines from the server's `days_left`.
- Students apply through the existing Placement Hub page (linked from the journey).

## 9. Feature flags and rollout order
Backend `PLACEMENT_RECRUITMENT_ENABLED=false`, `PLACEMENT_RECRUITMENT_TENANT_IDS=` (empty/invalid = no institute;
the institute must also be in `PLACEMENT_MANAGEMENT_TENANT_IDS` with `PLACEMENT_MANAGEMENT_ENABLED=true`); frontend
build `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED=false`. Rollout: (1) apply migration `f8b2c4d6e1a3` (additive); (2)
verify the institute's companies (existing drives without a verified company cannot be re-published while CA-07 is
on); (3) optionally run "create missing records"; (4) list the institute and switch the backend flag on; (5) build the
frontend with the flag. Rollback = flag off (data kept; existing routes behave as before, `expired` offers stay
expired).

## 10. Security and tenant isolation
- Every lookup filters by the caller's institute; foreign ids = the same 404 as missing ids; FORCE RLS on all ten tables
  (Postgres test: rows invisible under another GUC and with no GUC; cross-institute inserts refused by composite FK /
  WITH CHECK).
- Server-side roles on every route; students: own journey/offers only (other student's offer → 404); recruiters: own
  company's drives and only shortlisted/selected candidates (rejected → disappears), draft results only; HOD: granted
  departments only; admin-only grants.
- Students cannot set eligibility, scores, statuses, offers or records (no route; unknown fields → 422).
- Concurrency: compare-and-set on offers, company verification, rounds and round candidates (`version`); offer
  responses under the shared per-student lock (Postgres test: a response waiting on the lock sees a withdrawal committed
  meanwhile and gets 409); unique constraints for records, candidates and notification keys.
- Audit: `audit_logs` (ids/statuses/field names only) + `placement_activity_events` (who, when, old/new values,
  reasons).
- Not rate-limited beyond authentication (same as CA-06 S6).

## 11. Test evidence (all runs sequential; output in the session scratchpad)
| Suite | Result |
|---|---|
| Backend SQLite, full (`pytest`, run on `9d8e90c`) | **1005 passed, 2 failed, 36 skipped, 15 errors** in 1 h 35 min. The 15 errors were caused by the run options: I passed `-p no:logging`, which removes the `caplog` fixture, so every test that uses it errors before starting (`test_ai_circuit` 1, `test_ai_pricing` 11, `test_mock_interview_coding_privacy` 1, `test_monitoring_phase10` 2 = 15). The 2 failures (`test_staging_gate`: `test_gate_value_never_logged`, `test_production_refuses_short_gate_token`) were subprocesses that exited with Windows `0xC0000142` (DLL init failed) while the machine was critically low on memory. The 5 affected files were re-run separately with default options: **64/64 passed**. **This was NOT a clean full run.** An earlier version of this handoff (and PROJECT_STATE / ROADMAP) reported "1022 passed / 0 failed / 36 skipped"; that number was an arithmetic aggregate of two separate invocations, not one execution, and is **withdrawn** (owner audit, 2026-12-01). The clean full run is in §17.6. |
| CA-07 SQLite (`test_placement_recruitment.py`) | 24 passed |
| `tests_pg_api` (fresh `campus_rls_test`, NOBYPASSRLS `app_user`) | **263 passed, 2 skipped** (Redis queue path; no isolated Redis) — includes the 2 CA-07 Postgres tests |
| PG RLS + isolation list (9 files incl. `test_rls_postgres.py` with the 10 CA-07 tables) | **54 passed** |
| Migration `f8b2c4d6e1a3` (fresh DB): up with pre-existing data / downgrade refused while an offer is `expired` / down / re-up / institute delete cascades | **PASSED** (8 steps) |
| Frontend `tsc --noEmit` | clean |
| Frontend ESLint | 0 errors, 2 pre-existing warnings |
| Frontend unit (`npm run test:unit`) | **303/303** (18 CA-07) |
| Playwright CA-07 workflows (`e2e/placement-recruitment.spec.ts`) | **2/2**, repeated 2/2 |
| Playwright smoke (student, teacher, TPO, admin) | **4/4** |

Not run: CA-04/CA-05/CA-06-specific browser specs (only smoke); e-mail/SMS (no provider — none claimed);
production-like load. Tenant isolation is verified on a real Postgres (RLS forced, app role without BYPASSRLS) only
locally on a disposable container.

## 12. Manual / browser verification
Local stack: backend on Postgres `campus_e2e` (disposable container, institute 1 listed in
`PLACEMENT_RECRUITMENT_TENANT_IDS`), `next build` + `next start` with `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED=true`.
The spec drives, in a real browser: company create → verify → recruiter record + invite; drive create → publish;
student applies in the Placement Hub; TPO shortlists, plans a round, schedules (clash refused), marks attendance,
records and publishes the result; offer issued; student sees the journey (no feedback/scores) and accepts; placement
record appears; recruiter sees only their company's candidates and saves a draft result. Fixed during this pass:
lost success messages after form close, lower-case verification label, rejected company shown as "Not selected".
Scenarios A–I (`tests/test_placement_recruitment.py`, plus `tests_pg_api/test_placement_recruitment_pg.py` for G):
A full placement, B ineligible, C duplicate, D deadline, E interview scheduling, F offer expiry, G tenant isolation,
H role permissions, I flag off / gate — all passing.

## 13. Known limitations
As of the first submission: P1–P10 in `docs/KNOWN_ISSUES.md`. **Current status after the correction round: §17.8**
(P2, P6, P8, P9 resolved on this branch; P1, P3, P4, P5, P7, P10 remain; new P11–P14).

## 14. Commits (branch `feature/ca-07-placement-recruitment`, base `85d9f7e`; local only)
`441e96c` backend · `c5a2e12` tests · `e77532f` frontend · `cc79e15` frontend fixes + browser spec ·
`9d8e90c` D12 (no applications once the company is inactive/unverified) · docs commit (this handoff, PROJECT_STATE,
ROADMAP, KNOWN_ISSUES, README). Not pushed, no PR, not merged, not deployed.

## 15. Risks and owner decisions needed (first submission — answered by the owner on 2026-12-01, see §17.1)
- **P2:** revoking an accepted offer / cancelling a placement — wanted, and does the student stay "placed"?
- **P8:** real HOD / principal roles, or keep teacher-with-department-grant and admin?
- **P9:** offer deadlines in UTC or an institute time zone?
- **D1–D12** (§3) were taken under delegation and need confirmation.
- Rollout (P5): existing drives must be linked to verified companies before republishing; run "Create missing records"
  for offers accepted before CA-07.
- Risk: the `offer_status` enum gains `expired`; downgrade refuses while such offers exist (by design).
- Decide whether to accept CA-07 (with limitations) or request changes.

## 16. Recommended next step
Superseded by §17.11.

## 17. Correction round (owner-approved, 2026-12-01)
Status at submission: correction round implemented and verified locally, submitted for owner review. **Superseded: CA-07 CLOSED —
Owner Accepted with Documented Limitations, 2026-12-01 (§18).**
Same branch/worktree; base of this round `b451bff`; HEAD `45465f7` + this docs commit.

### 17.1 Owner decisions (policies A–G, D1–D12)
- **A — Revocation:** only TPO/admin revoke an accepted offer, with a mandatory reason (≥ 3 chars) and full audit
  (`POST /recruitment/offers/{id}/revoke`, `kind` = `revoked` | `student_reneged`). Recruiters can only *request* it
  (`POST /recruitment/recruiter/offers/{id}/revocation-request`, notifies TPOs). Student reneging is recorded by TPO/admin.
- **B — Placement after revocation:** the placement record becomes `cancelled` (never deleted, kept in history); the student
  stays placed only if another valid placement exists (`placement_recalculated` event with `student_still_placed`). One
  transaction under the per-student lock.
- **C — One accepted offer:** a student holds one active accepted offer by default. A TPO/admin-approved upgrade
  (`POST /recruitment/offers/{id}/upgrade-approval`, table `placement_offer_upgrades`) lets the student accept one named new
  offer; the old offer stays accepted until the new one is accepted, then the old offer is superseded (revoked) and its record
  cancelled in the same transaction. Re-issuing the offer cancels the approval.
- **D — Rejection guard:** an application with an accepted offer or active placement record cannot be rejected (single and
  bulk, 409 `invalid_transition`); revoke first, then reject as a separate action.
- **E — Time zone:** institute IANA zone in `institute_profiles.timezone` (NULL = `Asia/Kolkata`; admin sets it via
  `PUT /recruitment/settings`; a client-sent zone never overrides it). An offer is valid through the end of its local
  `expires_on` date (expired from local midnight); `placed_on` uses the local date; the UI shows the zone.
- **F — HOD:** read-only, explicit department grant (TPO/admin), reports + records of granted departments only, no individual
  packages, no write routes. **G — Principal:** read-only institute-wide oversight grant on a teacher account (admin only;
  table `placement_principal_viewers`), separate from admin, no individual packages. Package aggregates are hidden for groups
  smaller than 5.
- **D1–D12:** D1/D2/D3/D5/D8/D10/D12 kept; D4/D6/D7 changed (as above); D9 reporting fixed (§17.4); D11 re-issue keeps the
  terms immutable and records previous terms in history (re-issue needs a reason). The service docstring now lists D1–D12.

### 17.2 What changed (27 files, +2647 / −392 vs `b451bff`)
Backend: `models/{enums,placement_recruitment,institute_admin,__init__}.py`, `services/{placement_recruitment,
placement_management,student_experience}.py`, `routers/{placement_recruitment,recruiters}.py`,
`schemas/placement_recruitment.py`, migration `a3c5e7f9b1d2`. Tests: `tests/test_placement_recruitment.py` (updated),
`tests/test_placement_recruitment_corrections.py` (new, 16), `tests_pg_api/test_placement_recruitment_corrections_pg.py`
(new, 5), `tests/test_rls_postgres.py` (2 new tables). Frontend: `components/placement-recruitment/*` (Outcomes, Insight,
Portal, Drives panels, `recruitmentApi.ts`, `recruitmentCore.ts`, `useRecruitmentAccess.ts`), `app/dashboard/placement-recruitment/page.tsx`,
`components/offers/StudentOffersPanel.tsx`, `components/recruiter/recruiterApi.ts`, unit tests, `e2e/placement-recruitment.spec.ts`.
- **Legacy recruiter withdraw race (P1 fix):** `POST /recruiters/offers/{id}/withdraw` takes the per-student lock, re-reads, and
  writes with compare-and-set (`WHERE status='extended'`); 409 if the offer was answered meanwhile. Never overwrites an acceptance.
- **Tenant filter (P6):** `GET /recruiters/offers` filters `Offer.tenant_id == current_user.tenant_id` explicitly.
- **Record correction versioning:** `placement_records.version`; `PUT` requires `expected_version` (409 on a stale version);
  only `confirmed` records can be corrected; history keeps every version.
- **FKs:** placement records → offers/applications/drives no longer `ON DELETE CASCADE` (NO ACTION) — deleting an offer that has a
  record is refused; institute deletion still cascades.
- **Robustness:** a non-object `/recruitment/access` response no longer crashes the dashboard shell (`isAccess` guard).

### 17.3 Migration `a3c5e7f9b1d2` (revises `f8b2c4d6e1a3`; additive)
`offer_status` + `revoked` (Postgres, autocommit); `institute_profiles.timezone` (nullable); `placement_records.version`
(default 1); tables `placement_principal_viewers`, `placement_offer_upgrades` (tenant FK, RLS ENABLE+FORCE, `tenant_isolation`
policy); record FKs recreated without CASCADE. Downgrade refuses while any offer is `revoked`. Checked on a fresh throwaway DB
(`mig_check2.py`): upgrade with existing data, RLS/policies, enum, defaults, NO ACTION FKs, refused offer delete, refused
downgrade, downgrade, re-upgrade, institute-delete cascade — **PASSED**.

### 17.4 Reports (D9)
Source of truth = confirmed placement records (cancelled/revoked excluded); a student counts once (`placed_student_ids`
ignores selected applications whose offer is revoked); department/batch attribution uses the record's snapshot (current section
as fallback); inactive students stay in historical counts; corrected packages flow into package statistics; HOD sees only
granted departments and scoped company counts; HOD/principal never see individual packages (aggregates suppressed below 5).
`REPORT_DEFINITIONS` documents every figure (current vs historical).

### 17.5 Scenarios 1–12 (where verified)
| # | Scenario | Backend (SQLite) | Postgres | Browser |
|---|---|---|---|---|
| 1 | Revocation | `test_revocation_cancels_record_and_recalculates_placement` | `test_pg_revocation_new_tables_rls_and_read_only_roles` | CA-07 spec A (revoke → record cancelled → student told) |
| 2 | Reneging | `test_student_reneging_and_still_placed_elsewhere` | — | — |
| 3 | Approved upgrade | `test_upgrade_rules_and_atomicity`, `test_placement_record_correction_sync_and_double_counting` | `test_pg_concurrent_upgrade_acceptances_leave_one_active_offer` | — |
| 4 | Unauthorised upgrade | `test_upgrade_rules_and_atomicity` | (same) | — |
| 5 | Concurrent accept/withdraw | `test_legacy_withdraw_*` (lock + CAS simulated with a second session) | `test_pg_truly_concurrent_withdraw_and_accept_end_consistent`, `test_pg_legacy_withdraw_waits_for_lock_…` | — |
| 6 | Report correction | `test_placement_record_correction_sync_and_double_counting` | — | — |
| 7 | Rejection protection | `test_rejection_blocked_until_revoked`, `test_rejection_waits_for_concurrent_acceptance` | `test_pg_rejection_waits_for_lock_and_refuses_after_acceptance` | — |
| 8 | Time-zone boundary | `test_kolkata_deadline_boundaries` (23:59/00:00/05:29/05:31 IST), `test_deadline_validation_and_placed_on_use_local_date`, `test_institute_timezone_setting_and_dst_zone` (New York DST), `test_scenario_f_offer_expiry_enforced` | — | CA-07 spec A shows the zone |
| 9 | HOD scope | `test_hod_department_scope`, `test_hod_scope_snapshot_department_and_inactive_students` | read-only roles in `test_pg_revocation_…` | CA-07 spec B/H |
| 10 | Principal scope | `test_principal_is_read_only_institute_wide_without_packages`, `test_role_matrix` | read-only roles in `test_pg_revocation_…` | CA-07 spec B/H |
| 11 | Tenant isolation | `test_scenario_g_tenant_isolation`, `test_legacy_staff_offer_list_has_explicit_tenant_filter`, `test_withdraw_refuses_final_states_and_foreign_offers` | RLS on new tables + tenant filter (`test_pg_revocation_…`), RLS suite | CA-07 spec B/H (institute B switched off) |
| 12 | Feature flags | `test_flag_off_every_route_404`, `test_flag_off_existing_offer_flow_unchanged`, `test_new_routes_flag_off_and_existing_behaviour_unchanged` | — | — |
Scenarios 2–7 and 12 are verified at API level only (no browser test).

### 17.6 Test evidence (sequential; exact context; output in the session scratchpad)
**Full backend run (the only full-suite figure):** HEAD `50e51ea`, started 2026-12-01 09:30:08 +05:30, worktree
`<worktrees-dir>\Campus_Ai-ca-07\backend`, command
`env -u RLS_TEST_DATABASE_URL .venv/Scripts/python -m pytest -p no:cacheprovider -rfEs --tb=short --junitxml=…`
(normal capture/logging; nothing else running) → **1074 collected: 1038 passed, 0 failed, 0 errors, 36 skipped**, 15 warnings,
6731.5 s (1:52:11), exit 0. The 36 skips are the opt-in Postgres RLS files (no `RLS_TEST_DATABASE_URL`) and the 2 opt-in live
storage tests. `45465f7` changes frontend files only.
**Focused runs (not added to the above):** `test_placement_recruitment.py` 24 passed; `test_placement_recruitment_corrections.py`
16 passed; 12 related placement/offer/recruiter/student-experience files 232 passed / 0 failed.
**Postgres (fresh throwaway `campus_rls_test` on a disposable `postgres:16` container, app role NOBYPASSRLS):**
`tests_pg_api` **268 passed, 2 skipped** (Redis not configured); RLS + isolation files **55 passed**.
**Frontend:** `tsc --noEmit` clean; ESLint 0 errors (2 pre-existing warnings); unit **304/304**.
**Browser (Playwright, serial, production build with all CA-04…CA-07 build flags on, backend on a throwaway Postgres as
`app_user`, fresh seed):** smoke **4/4**; CA-07 **2/2**, repeated on the same data **2/2**; CA-04 **2/2**; CA-05 **2 passed, 1 failed,
1 not run** in the final serial pass, then **4/4** on an immediate re-run (intermittent, not CA-07 code — KNOWN_ISSUES P15;
it also passed 4/4 in the earlier pass of this session); CA-06 **3/3**; mocked `recruiter-invite-and-offers.spec.ts` **10/10**
(6/10 before the `isAccess` fix in `45465f7`). Spec fixes made in this round were test-selector races only (row-scoped
"Open", role-based locators, exact text).

### 17.7 Withdrawn claim
The earlier "backend 1022 passed / 0 failed / 36 skipped" (§11, PROJECT_STATE) combined one run with re-runs of 5 files and
is **withdrawn**; §17.6 is the only full-suite result.

### 17.8 Limitations after the correction round (`docs/KNOWN_ISSUES.md`)
Resolved on the branch: **P2, P6, P8, P9**. Still open: **P1** (in-app notifications only, no scheduler), **P3** (no CSV/XLSX
export of CA-07 reports), **P4** (interviewers are free-text), **P5** (rollout: link drives, create missing records), **P7** (no
extra rate limiting), **P10** (needs Placement Hub v2). New: **P11** (time-zone database in the production image — Asia/Kolkata
always works), **P12** (expiry sweep writes during GET, no scheduler), **P13** (single-column FKs to existing tables), **P14**
(reports not load-tested), **P15** (CA-05/CA-06 announcement double render makes a CA-05 browser assertion flaky — not CA-07).
No e-mail/SMS provider is configured or tested; nothing claims it is.

### 17.9 Risks
- Rollout order: migrate (`a3c5e7f9b1d2` after `f8b2c4d6e1a3`), keep flags off, then enable one pilot institute only.
- Downgrade refuses while revoked offers exist (by design).
- P11: confirm the production image resolves non-default zones (or add `tzdata`) before an institute picks another zone.

### 17.10 Commits (local only)
`8c8ebfd` backend · `d647b71` tests · `50e51ea` frontend · `45465f7` access guard + spec stabilisation · docs commit.
Not pushed, no PR, not merged, not deployed. Flags unchanged and default off; no institute enabled.

### 17.11 Recommendation
Every approved P0/P1/P2 item is implemented and verified; no open item blocks acceptance.
Recommendation: **ACCEPT** (with documented limitations P1, P3–P5, P7, P10–P15). **Owner decision 2026-12-01: accepted
with documented limitations — see §18.** Do not start CA-08 without separate approval.

## 18. Official closure (owner decision, 2026-12-01)
**CA-07 — Placement & Recruitment Management — CLOSED — OWNER ACCEPTED WITH DOCUMENTED LIMITATIONS.** Owner acceptance is
final. Closure is documentation-only: no code, test, migration or flag changed, and nothing was re-run to close (§18.3).

### 18.1 Accepted scope — 12 modules (statuses in §4 as amended by §17)
1 Companies (A) · 2 Recruiters (B) · 3 Placement drives (C) · 4 Eligibility (D) · 5 Student applications (E, reused Placement
Hub v2) · 6 Shortlisting (F) · 7 Interview rounds (G) · 8 Feedback and results (H) · 9 Offers and expiry (I, incl. the correction
round's revocation, reneging, one accepted offer + approved upgrade, institute time zone) · 10 Notifications (J, **in-app only**)
· 11 Placement records (K, incl. cancellation and versioned corrections) · 12 Dashboards and reports (L, incl. read-only HOD and
principal scopes without individual packages). Nothing beyond §4/§17 is claimed.
Frontend notes kept with the closure:
- No CSV/XLSX export of CA-07 reports (P3).
- Round **Rename** and **History** controls were added to the drive rounds table in `50e51ea` (the earlier owner audit noted
  them as missing). Their backend routes (`PUT /recruitment/rounds/{id}`, `GET /recruitment/rounds/{id}/history`) are covered
  by API tests, but **no browser or unit test exercises these two controls** — they are type-checked, linted and built only.

### 18.2 Accepted limitations (`docs/KNOWN_ISSUES.md`)
Resolved during CA-07 (entries and resolution history kept): **P2** accepted-offer revocation · **P6** explicit tenant filter
on `GET /recruiters/offers` · **P8** read-only HOD / principal scopes · **P9** institute-time-zone expiry.
Open and accepted: **P1** in-app notifications only, no scheduler / e-mail / SMS · **P3** no CA-07 report export · **P4**
interviewers are free-text names · **P5** rollout steps (link existing drives to verified companies; create missing records) ·
**P7** no additional CA-07 rate limiting · **P10** Placement Hub v2 dependency · **P11** production time-zone database to be
verified for non-default zones · **P12** expiry writes can happen on offer reads (no scheduler) · **P13** some relationships
lack composite tenant keys · **P14** reports not load-tested · **P15** CA-05/CA-06 announcement duplication makes a CA-05
browser assertion flaky (not CA-07 code).

### 18.3 Verification record (unchanged by the closure; nothing re-run to close — details §17.6)
- **Full backend:** 1,074 collected → **1,038 passed, 0 failed, 0 errors, 36 skipped**, exit code 0; executed at commit
  **`50e51ea`** with normal pytest capture and no other heavy suite running. The later `45465f7` changed frontend files only and
  `b25cec4` / the closure commit are documentation only; the full backend suite was **not** run on the final HEAD.
- PostgreSQL API **268 passed, 2 skipped** (Redis not configured) · PostgreSQL RLS + tenant isolation **55 passed** · migration
  check **passed**.
- Frontend unit **304/304** · TypeScript clean · ESLint **0 errors**.
- Browser: smoke **4/4** · CA-07 **2/2**, repeated **2/2** · CA-04 **2/2** · CA-05: first serial run 2 passed, 1 failed (the
  announcement-duplication check, P15), 1 not run; immediate re-run **4/4** · CA-06 **3/3** · mocked recruiter/offers **10/10**.
- The earlier "1022 passed" figure remains withdrawn (§17.7).

### 18.4 Flags, Git and next phase
- `PLACEMENT_RECRUITMENT_ENABLED` off by default, `PLACEMENT_RECRUITMENT_TENANT_IDS` empty, `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED`
  off; Placement Hub v2 requirement/gate unchanged. No real institute enabled.
- Branch `feature/ca-07-placement-recruitment` (worktree `<worktrees-dir>\Campus_Ai-ca-07`, from `85d9f7e`); commits `441e96c` … `b25cec4`
  + closure commit. Not pushed, no PR, not merged, not deployed.
- **CA-08 — AI Career Intelligence & RAG Engineering: PLANNED / NOT STARTED.** No CA-08 branch or worktree; it needs separate,
  explicit owner approval.
- **CA-01 and CA-02 remain DEFERRED BY OWNER** and outstanding; both must be addressed before a real college pilot or
  production readiness.
