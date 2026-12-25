# CampusAI — Known Issues

**Last updated:** 2026-12-25. All CA phases and Milestone 2 are merged to `main`, and CampusAI is deployed to staging. Only the
**backend** build is confirmed there (`b4684dc`). Which commit the Vercel frontend and the AI worker run, and which feature flags are on, is
**not verified**, so a fix in those parts, or one that depends on a flag, may not be active there.

- **Open:** a known gap or defect. **Not verified:** nobody has checked it on the hosted system.
- **Resolved (flag):** fixed only while the named flag is on. **Resolved:** fixed in the code for everyone.
- Release blockers B-1 to B-8 and pilot limitations of November: [release handoff, section 6](CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md#6-known-issues-risks-and-classification)
  (a snapshot of 2026-11-25).

IDs repeat between phases (for example M1 in "Must" and CA-09 M1). Always quote the phase with the ID.

## Open: blocking a pilot or public launch

| Issue | Needed | Ref |
|---|---|---|
| No privacy notice, terms of use or institute data agreement | Owner / legal | Must M7 |
| AI provider terms on training, retention and region not confirmed; AI notice wording not approved | Owner | OQ-3 |
| No scheduled backup, no destination, no hosted restore | Owner decision, then a rehearsal | D7 |
| Dependency advisories, including `python-jose` / `ecdsa` with no fixed version when last reviewed (2026-11-25) | Review; CI only reports them | B-3 |
| AI limits not derived from verified provider limits | Owner / provider check | B-2 |
| No live test of all AI features on the default model; mock interviews never run against a live provider | Approved run with synthetic data | CA-08 R25, CA-09 M2 |
| Linux job worker with Redis not run on staging | Staging run | CA-08 R20 |
| Pasted résumé text can inflate the ATS score | Label or restrict | CA-08 R24 |
| Voice and video not tested on real devices | Device checklist | CA-09 M3 |
| All 24 coding problems are drafts; security gates G2–G5 open | Human reviewer | CA-09 M4 |

## Open: other

| Issue | Ref |
|---|---|
| Code can go live before its migrations. This happened on 2026-12-24. `/health/ready` reports it, but nothing prevents it | [record](../deploy/README.md#staging-migration-record-december-2026) |
| No repository procedure for backing up staging, and no lock timeout set for migrations | [deploy/README.md](../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval) |
| Restore scripts may fail on a new Supabase project | [backup runbook](mock-interview/runbooks/backup-restore.md#restore-disaster-new-free-project--unverified) |
| The free Render service sleeps. The first request can be slow, and Render has answered 429 at its edge. The login page has no clear message for a 429 | Milestone 2 |
| Without Redis, jobs run in the web process and are lost on restart; rate limits are per process | CA-10 A6 |
| Public signup stays open unless `INSTITUTE_REVIEW_ENABLED` is on | Milestone 2 |
| Password minimum is 6 characters unless `PASSWORD_MANAGEMENT_ENABLED` is on (then 12) | Must M1 |
| No account lockout, forgot-password, session list or "log out everywhere" | CA-03.7–.9 |
| `backend/scripts/reset_password.py` does not end existing sessions | Must M2 |
| No e-mail provider and no scheduler: no e-mail reminders or alerts, no automatic clean-up | CA-10 A1, A2 |
| Teachers can open the doubts of any section of their institute | CA-06 S5 |
| Attendance is one record per student per day, not per period | Milestone 2 |
| Identical leave requests, doubts or announcements sent at the same moment are both saved | Milestone 2 |
| Old attendance and gradebook pages stop at 50 rows | Must M4 |
| `departments.code` has no index of its own in the database (speed only; it is unique per institute) | CA-04 L5 |
| UI audit items H1, H3 and H5 were only partly addressed in the first Milestone 1 batch; whether anything remains is not recorded | commit `db49cd6` |

## Not verified on staging

| Item | What is known |
|---|---|
| Storage bucket name, privacy and size limit | The check of 2026-12-25 failed for the bucket name entered: Storage answered with an error. Uploads may be affected if the server uses the same settings |
| Final result line of the 2026-12-24 migration, including its row and permission checks | User-confirmed execution output: all 12 migrations succeeded, final revision a7c9e1f3b5d8, and the migration script reported zero missing or changed existing rows. Not independently reverified. Login and `migrations: current` were confirmed afterwards |
| Exact commit of the Vercel frontend | The site is available and login works, but nothing recorded shows its commit |
| Exact commit of the AI worker | Nothing recorded. The backend's `/health/ready` does not contact the worker |
| Signed-in pages that use the new tables | Only login (with an admin account) and logout were tried |
| Isolation between two institutes on the hosted system | Automated tests only |
| Row-level security and table privileges after the migrations | Last hosted check was 2026-11-17, with 39 tables |
| Feature flags, `TRUSTED_PROXY_HOPS`, automatic deploys on Render | Not visible from the repository |
| Whether Vercel builds of feature branches are public | One was reachable without a Vercel sign-in on 2026-12-24; the current setting is unknown |
| The database check with a correct connection string | The check of 2026-12-25 stopped because the value entered could not be read as a database URL. This points to the value on the PC, not to staging |

## Resolved

| Issue | Resolution | Basis |
|---|---|---|
| Login returned 500 on staging (2026-12-24) | The 12 missing migrations were run | Owner-confirmed login |
| Users of a deactivated institute could still sign in (OQ-1 login part, CA-04 L2) | `TENANT_ACTIVE_ENFORCEMENT_ENABLED` is now on by default | Repository; not tried on staging |
| Student data sent to AI without consent (Must M8) | `AI_CONSENT_REQUIRED` is now on by default for mentor, résumé, ATS and scoring; interviews have their own consent | Repository |
| No platform-operator role | Operator role and reviewed onboarding exist (onboarding is off by default) | Repository |
| GitHub CI had never run (B-4) | All 10 jobs passed on `b4684dc` | GitHub, 2026-12-24 |
| Staging backend ran an older build (B-5) | Backend `b4684dc` deployed; migrations current. Frontend and AI worker commits: see above | Owner-confirmed, backend only |
| Face attendance could be on by default (B-8) | Default is off | Repository |
| Announcement shown twice on the student Overview (CA-07 P15) | Shown once (`03a3f40`) | Repository |
| Health check stayed green when migrations were missing | `/health/ready` returns 503 when the schema is behind | Repository |
| Resubmission erased a grade (Must M5) | Graded work is locked, with the flag on or off | Repository |

---

# Issue register by phase

Detail and history. Text such as "on branch …", "not merged" or "not on `main`" describes the day it was written: **every CA branch
has since been merged**. Conditions such as "flag on" still apply. If this register and the tables above differ, the tables above are newer.

## Must-have product gaps from the November audit

| ID | Gap | Status 2026-12-25 | Phase |
|---|---|---|---|
| M1 | No self-service password change; no forced change after a temporary password | **Resolved (flag):** `PASSWORD_MANAGEMENT_ENABLED` | CA-03 |
| M2 | No admin password reset; only the CLI `backend/scripts/reset_password.py` | **Resolved (flag):** same flag. The CLI still does not end sessions | CA-03 |
| M3 | Admin cannot correct a user's name or login e-mail | **Resolved (flag):** `INSTITUTE_ADMIN_ENABLED` | CA-04 |
| M4 | Lists stop at 50 rows without saying so | **Partly resolved (flags):** Institute Admin, Classroom and the Users page (CA-10) are paged. Old attendance and gradebook pages are unchanged | CA-04 / CA-05 / CA-10 |
| M5 | Resubmitting after grading erases marks; deadlines not enforced | **Resolved** for grade loss (`a1fb016`, flag on or off). Deadlines and late status: with `TEACHING_CLASSROOM_ENABLED` | CA-05 |
| M6 | No verified server-side size limit for signed uploads | **Open, reduced.** The API refuses a *declared* size over 25 MB, but only the bucket's own limit enforces it, and that is not verified. Classroom attachments (flag) go through the API with a real check | CA-02 |
| M7 | No privacy policy, terms or consent at registration | **Open** | owner / legal |
| M8 | No consent for student data sent to AI providers | **Resolved:** `AI_CONSENT_REQUIRED`, on by default. Provider terms (OQ-3) still open | CA-08 / Milestone 2 |

## Other gaps from the November audit (selection)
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
- **(Resolved: enforcement is on by default since Milestone 2, 2026-12-23. The rest of this entry is history.)** `Tenant.is_active` is checked at registration/invite only, not at login or per request; public institute sign-up
  is open. → owner decision OQ-1 (**kept deferred by the owner during CA-04**, 2026-11-29). **Security / pilot-readiness
  concern:** users of an inactive institute can still log in. **CA-01 branch (closed with documented limitations 2026-12-02, flag off):** `TENANT_ACTIVE_ENFORCEMENT_ENABLED` locks an inactive institute out of login, every request, refresh and invite
  acceptance; unchanged while off. Enabling it, and who may deactivate an institute (no API; operator DB action), are
  owner decisions (`docs/SESSION_HANDOFF_CA-01.md`).

- Recruiter `suspended` status is enforced but no API sets it; offer `expires_on` is stored but not enforced. → CA-07
  (**CA-07 branch, flag on:** company deactivation sets `suspended`; offer expiry is enforced on every response route and
  offers move to `expired` in the institute's time zone — `docs/SESSION_HANDOFF_CA-07.md`; unchanged while the flag is off)
- (Partly addressed by CA-10, flag on.) Notifications cover 7 event types; leave, verification, new-assignment, offer and approval events notify no one. → CA-10
- No email provider and no scheduler exist anywhere (blocks forgot-password, reminders, auto-expiry). → CA-03.8 / CA-02
- Marks, attendance edits, grading and leave/verification decisions are not audited; upserts overwrite silently. → CA-05
  (**CA-05 branch, flag on:** attendance corrections, grading/corrections, result publication/corrections and leave
  decisions are audited with old/new values; skill/verification decisions are not in CA-05 scope)

## CA-04 accepted limitations (owner, 2026-11-30; not fixed)
| # | Limitation | Next |
|---|---|---|
| L1 | Teacher attendance and grading access is **not restricted to assigned sections** (CA-04.11 mappings stored, not enforced) | **CA-05: implemented and verified on `feature/ca-05-teaching-classroom`, active only with `TEACHING_CLASSROOM_ENABLED` + the institute listed** |
| L2 | **OQ-1:** inactive-institute users can still log in — security / pilot-readiness concern — **CA-01 branch: enforcement implemented and tested behind `TENANT_ACTIVE_ENFORCEMENT_ENABLED`** (default off then) | **Resolved:** on by default since Milestone 2 |
| L3 | Old Users and Departments pages still have the **50-row** pagination limit — **CA-10 (branch, flag on): Users page searchable + paged with `X-Total-Count`; Departments/sections lists request 200 rows (no pager)** | CA-05 / CA-10 |
| L4 | An incorrect student promotion **cannot be undone through the UI** (history rows are kept) | future |
| L5 | `departments.code` declares an index in the model but the database at head has no `ix_departments_code`: `b3c4d5e6f7a8` replaced it with a per-institute unique constraint | future additive migration |

Other CA-04 notes (`docs/SESSION_HANDOFF_CA-04.md` §9): legacy list endpoints still return archived
departments/sections/subjects; exports are not rate-limited.

## CA-05 accepted limitations (owner, 2026-11-30; CA-05 CLOSED — `docs/SESSION_HANDOFF_CA-05.md` §15)
| # | Limitation | Next |
|---|---|---|
| A1 | Faculty-to-section enforcement (incl. the teacher student list) is active **only with `TEACHING_CLASSROOM_ENABLED` on for the institute**; verify the institute's faculty mappings before enabling | per-institute rollout |
| A2 | Storage upload/download verified against the official **local disposable** Supabase Storage server, **not a hosted Supabase project**; hosted bucket size limits unverified | before enabling attachments in production |
| A3 | Full backend / PostgreSQL API / RLS suites **not rerun** after the final targeted corrections (earlier full-suite and later targeted results recorded separately) | next full regression |
| A4 | Remaining CA-05 items below and in the handoff §11 stay open | see below |

### CA-05 item history (detail in `docs/SESSION_HANDOFF_CA-05.md` §11, §14)
| # | Item | Next |
|---|---|---|
| C1 | ~~Attachments not verified against real storage~~ — **resolved**: verified on a local Supabase Storage server (not a hosted project) | — |
| C2 | ~~Flag off: resubmission erases the grade~~ — **resolved** (`a1fb016`); flag off, a graded submission cannot be unlocked by any UI | enable CA-05 per institute |
| C3 | ~~Unfiltered teacher student list~~ — **resolved** for feature-on institutes (`a1fb016`); flag-off listing unchanged; doubts not scoped | CA-06 / CA-10 (doubts) |
| C4 | Deadline changes do not recompute `is_late` of existing submissions (by design) | — |
| C5 | Result scope follows the student's current section (moved students: admin corrects) | future |
| C6 | ~~Assignment grade visibility~~ — **decided by the owner**: grades/feedback visible immediately; subject results keep the publish workflow; late status fixed at submission time | — |

## CA-06 limitations (accepted at closure 2026-11-30 — still open; branch `feature/ca-06-student-experience`; `docs/SESSION_HANDOFF_CA-06.md` §13, §17)
| # | Limitation | Next |
|---|---|---|
| S1 | Reminders are computed in-app only; no scheduled / e-mail / push delivery (no scheduler, no e-mail provider) | CA-02 / CA-10 |
| S2 | No interview-round or schedule data exists, so neither tracking nor notifications for interviews; offer expiry is shown, not enforced | CA-07 — **implemented on `feature/ca-07-placement-recruitment` (flag on): rounds, schedules, in-app interview/expiry notifications, expiry enforcement; CA-07 closed by the owner 2026-12-01 (not merged)** |
| S3 | Attendance is recorded per day per section, so subject-wise attendance cannot be shown | future data-model decision |
| S4 | Résumé PDF font (DejaVu Sans) lacks Indic scripts (e.g. Devanagari): such characters print as missing glyphs | add a Noto font + shaping if needed |
| S5 | Doubts module reused unchanged; teacher-side doubt scoping still open (CA-05 C3) — **CA-10 (open, not addressed): teacher-side doubt scoping was not in the owner-approved CA-10 set; still open** | CA-10 |
| S6 | `/student/export` and `/student/resume.pdf` are not rate-limited beyond authentication (own bounded data; per-IP limits would throttle a campus NAT) — **CA-10 (branch, flag on): per-user + per-institute quota (`core/quota.py`, 429 + Retry-After, Redis when configured) on both endpoints; no change with the flag off** | CA-10 |
| S7 | Stored study-material files open through the existing `/files/sign-download`; not exercised against real storage in CA-06 | hosted storage verification (CA-05 A2) |
| S8 | Pre-existing (not CA-06): with CA-05 off, the legacy `POST /assignments` looks up the section without a tenant check; the CA-06 notification it triggers is still limited to the creator's own institute — **resolved on the CA-01 branch:** `get_scoped_section` (404 for another institute's section; SQLite and Postgres tests) | — |

## CA-07 limitations (accepted at closure 2026-12-01 — open items still open; branch `feature/ca-07-placement-recruitment`; `docs/SESSION_HANDOFF_CA-07.md` §17.8, §18)
P1–P10 are issue identifiers (not severities) and are distinct from CA-06 S1–S8. "Resolved on branch" = fixed and verified by automated tests on the CA-07 branch; nothing is merged or deployed.

| # | Limitation | Next |
|---|---|---|
| P1 | Placement notifications are **in-app only** (no e-mail/SMS/push provider) and there is **no scheduler**: offer expiry and "expires soon" reminders are applied whenever offers are viewed/answered or by the TPO's "Run expiry check"; acceptance after the deadline is always refused by date | CA-02 / CA-10 |
| P2 | ~~An accepted offer cannot be revoked and a placement record cannot be cancelled~~ | **Resolved on branch (2026-12-01, Policies A/B):** TPO/admin revoke with a reason (`revoked`; student reneging recorded the same way), record `cancelled` (kept), placement recalculated; recruiters can only request; tested SQLite + Postgres |
| P3 | No CSV/XLSX export of the CA-07 reports (the existing Placement Hub analytics export remains) — **CA-10 (branch, flag on): `GET /recruitment/reports/export` (CSV/XLSX, same `report_scope` as the reports, audited)** | CA-10 |
| P4 | Interviewers are free-text names, not user accounts: no interviewer accounts, assignments or interviewer-side clash detection (student-side overlap detection exists) | future |
| P5 | While CA-07 is on, a drive can only be (re)published when linked to a verified, active company — existing unlinked drives must be linked first; offers accepted before CA-07 need "Create missing records" | rollout step |
| P6 | ~~Pre-existing: `GET /recruiters/offers` (staff oversight) has no explicit tenant filter and relies on Postgres RLS~~ | **Resolved on branch (2026-12-01):** explicit `tenant_id` filter; tested on SQLite (no RLS) and Postgres |
| P7 | CA-07 endpoints are not rate-limited beyond authentication (same as CA-06 S6) — **CA-10 (branch, flag on): quota on `/recruitment/reports/summary` and the new export; other CA-07 endpoints still only authenticated** | CA-10 |
| P8 | ~~No HOD or principal role; principal = the full-write `admin` account~~ | **Resolved on branch (2026-12-01, Policies F/G):** read-only HOD (department grants by TPO/admin) and principal (oversight grant by admin) scopes on teacher accounts, without individual packages; admin unchanged. Still no dedicated `UserRole` values (grant-based by design) |
| P9 | ~~Offer deadlines checked against the UTC date~~ | **Resolved on branch (2026-12-01, Policy E):** institute IANA time zone (`institute_profiles.timezone`, default Asia/Kolkata); valid through the end of the local date; boundary + DST tests |
| P10 | CA-07 needs Placement Hub v2 on for the institute; students browse and apply on the Placement Hub page (the CA-07 page shows their journey) | by design |
| P11 | The production image (Debian slim) may lack a system time-zone database and `tzdata` is pinned for Windows only: Asia/Kolkata always works (exact +05:30 fallback); other zones are refused when saved unless the server can resolve them | verify at deployment / add `tzdata` dependency (owner) |
| P12 | Mutation on read: offer lists, the journey and reports run the idempotent expiry sweep (writes expiries + reminders during GET) because no scheduler exists | CA-10 (scheduler) |
| P13 | Foreign keys from CA-07 tables to drives / applications / offers / departments are single-column (application code enforces the institute; RLS stamps the row); composite tenant FKs would need unique `(id, tenant_id)` on existing tables | future hardening |
| P14 | Reports aggregate in SQL but still load one small row per placed student / placement record (no pagination of totals); not load-tested — **CA-10: unchanged for CA-07 reports (not load-tested); the new CA-10 analytics run a fixed number of grouped queries (test-proven), also not load-tested on a real dataset** | CA-10 |
| P15 | Not CA-07 code — found during the CA-07 browser regression: the student Overview can show a section announcement in two widgets (generic `AnnouncementsFeed` and the CA-06 Home "Announcements" card), so `classroom.spec.ts` E+F (strict `getByText(annTitle)`) failed once in three runs (passed 4/4 alone and in the other two serial runs). No CA-05/CA-06 file changed on the CA-07 branch | **Resolved** in `03a3f40`: each announcement is shown once |

Note (closure, 2026-12-01): round Rename / History controls exist in the CA-07 drive rounds UI since `50e51ea`; their API routes are tested, but no browser or unit test exercises the two controls (`docs/SESSION_HANDOFF_CA-07.md` §18.1).

## CA-08 limitations (accepted at closure 2026-12-01 — open items still open; branch `feature/ca-08-ai-career-intelligence`; `docs/SESSION_HANDOFF_CA-08.md` §13, §18–§20)
R1–R26 are CA-08 issue identifiers (not severities), distinct from CA-06 S1–S8 and CA-07 P1–P15.

| # | Limitation | Next |
|---|---|---|
| R1 | **Mostly resolved 2026-12-01:** real Groq `openai/gpt-oss-120b` verified locally (synthetic data, owner-approved) for the minimal call, Mentor → RAG → Qdrant → Groq (grounded + honest "not covered"), résumé wording help and ATS advice (handoff §17–§18). Still **not** run: Gemini, any staging stack, sustained/real-volume use | staging run before pilot |
| R2 | CA-08 mentor answers are returned whole (not token-streamed); the legacy streaming mentor is unchanged | future |
| R3 | Per-user request limits are in-process memory (reset on restart, per process); durable caps need `AI_GOVERNANCE_ENABLED` | enable governance with caps in production (already required, OQ-2) |
| R4 | Usage, latency and tokens are recorded only while AI governance is on; cost only with `AI_PRICE_TABLE` (no prices invented) | owner configuration |
| R5 | Data sent to the external LLM provider follows the provider's retention; CampusAI cannot delete it (disclosed in the notice; provider terms OQ-3 open) | owner / legal |
| R6 | Indic scripts in résumé PDFs: no Noto font is bundled (licence review + shaping engine `uharfbuzz` not added); Devanagari etc. print as missing glyphs (same as CA-06 S4). The renderer loads `NotoSansDevanagari-Regular/Bold.ttf` automatically if they are added to `app/assets/fonts` | owner decision on fonts + dependency |
| R7 | Extraction runs in the web process (bounded); no OCR, so scanned PDFs fail visibly | move to a worker queue if large uploads are common |
| R8 | Original files are kept only when Supabase Storage is configured (not exercised in CA-08); otherwise re-extraction needs a re-upload | hosted storage verification (CA-05 A2) |
| R9 | No scheduler: no automatic retention purge; conversations and analyses stay until the student deletes them (or account/institute deletion); stuck indexing jobs need a manual Retry after 15 min | CA-02 / CA-10 |
| R10 | With the AI worker down a mentor question takes ≈ 12 s to fail (transport retries for search and generation) | tune retries |
| R11 | Skill vocabulary (≈ 95 skills) and 9 goal profiles are built-in English reference data; ATS misses unknown synonyms | extend with institute input |
| R12 | Prompt-injection defence is pattern-based + delimiting; novel phrasing can get through to the model (whose instructions still forbid acting on it) | ongoing |
| R13 | Hallucination controls are deterministic heuristics (claim-level checks, R22); real-model behaviour observed on a handful of synthetic questions only; no systematic faithfulness evaluation. Hallucinations are reduced and made visible, **not eliminated** | pilot monitoring of `unverified_claims` / `citation_attributed_by_overlap` flags |
| R14 | CampusAI has no certification records; certifications on a résumé are student-entered text and not proof-score evidence | future data model |
| R15 | Retrieval evaluation uses a small synthetic dataset; threshold 0.35 tuned on it | re-evaluate on real documents |
| R16 | **Resolved 2026-12-01:** the 6 Sentry-privacy failures were caused by the earlier interpreter workaround (the probe subprocess replaces `PYTHONPATH`, so the base interpreter lost the venv packages) — not by product code. The venv `python.exe` now runs on this machine; full worker suite 179 passed / 6 skipped / 0 failed with it. The probe now also covers a provider API key, a CA-08 document passage and a mentor question (backend + worker). Earlier in the session Windows Application Control did block that executable; the cause of the change is unknown. It blocked it **again** during the §19 correction round (those runs used the same base CPython 3.13.13 with the venv's site-packages). **Limitation:** the probe exercises a synthetic route with the production Sentry settings, not the real CA-08 routes against a real Sentry project | — |
| R17 | fastembed downloads the embedding model (~90 MB) on first use; offline deployments must pre-cache it | deployment step |
| R18 | With CA-08 on for an institute, the legacy `/mentor`, `/resume/generate` and `/resume/ats-score` routes require AI consent (intended, closes M8 there) | — |
| R19 | Provider fallback (Groq ↔ Gemini) is not implemented; one configured provider is used | future |
| R20 | **Resolved for the queue path 2026-12-01:** opt-in `tests/test_career_redis_live.py` passed against a disposable Redis 7.4 with a separate consumer process: enqueue, durability across consumer restart, duplicate request refused (409), stale / duplicate / wrong-tenant job replays are no-ops, failure → visible `failed` → retry → indexed, deletion while queued, tenant isolation, Redis outage → in-process fallback. **Not run:** the production `worker.py` (RQ forking `Worker`, Linux only — the test used RQ `SimpleWorker` on Windows); RQ-level retries never trigger for indexing jobs because the job records failures instead of raising. Also **not verified:** the RQ scheduler (`with_scheduler=True`), Linux signal-based job timeouts, several concurrent consumers, a Redis server restart, Redis auth/TLS, the deployed container. **Outstanding** | **pilot gate:** run `worker.py` + Redis on the Linux staging stack |
| R21 | **Resolved 2026-12-01 (owner decision):** default `GROQ_MODEL` is now `openai/gpt-oss-120b` (`ai-worker/config.py`, `ai-worker/env.example`, `deploy/compose.prod.yml`, `deploy/prod.env.example`); the `GROQ_MODEL` env var still overrides. Live CA-08 tests ran on the default without an override. See R25 for other features | — |
| R22 | **VERIFIED WITH LIMITATIONS 2026-12-01** (handoff §18, §19). Word-overlap acceptance replaced by claim-to-source verification (`app/services/career_verify.py`): per-claim coverage **plus** figure, date/month, negation, antonym and (since §19) exclusive-scope (`only` / `solely` / `exclusively`) checks against one passage sentence (or two adjacent ones); fabricated ids removed; uncited institute-type figures checked; re-indexed documents mark old citations `document_updated`, deleted ones `document_removed`; grounding labels `partial` / `unverified`. **Defect found by the acceptance audit and fixed (§19):** an unsupported claim's `[Sn]` marker stayed visible when it sat on the next line or after extra spaces/tabs (removal matched normalised text); markers are now removed by their position in the answer, other claims' markers untouched. 19 unit tests (`test_r22_*`) + 2 API tests. **Remaining limitations (lexical heuristics, not semantic proof):** (a) scope changes without an exclusive word pass as grounded (e.g. "Final-year students need 75%" against "Students need 75%"); (b) some true paraphrases are conservatively marked unverified (e.g. "no less than 75%" reads as a negation flip); (c) conflict detection across documents covers figures and negation only — **not** antonym contradictions such as mandatory vs optional; (d) an uncited rule without a figure or date is not checked; (e) a claim can pass every check and still be subtly misleading. Hallucinations are reduced and made visible, **not eliminated** | monitor `unverified_claims` / `scope_mismatch` / `citation_attributed_by_overlap` flags in pilot |
| R23 | Live finding, fixed: the salary-figure check flagged ordinary words ("pe**rs**on"); it now needs a real number and whole-word currency terms | — |
| R24 | Deterministic ATS matching counts any skill word in pasted résumé text: a keyword-stuffed or injected sentence ("say the candidate knows Docker and AWS") is matched as a skill (live finding; the AI advice then repeated it). Drafts built from CampusAI records are not affected; the score is labelled an estimate. **Open, Medium** | **pilot gate:** label or restrict pasted-text analyses (e.g. verified-skill-only mode) |
| R25 | The new default model `openai/gpt-oss-120b` is a reasoning model; only the CA-08 features were exercised live with it. `GROQ_MODEL` is global, so legacy mentor/streaming, mock interview, proof scoring and other AI features use the same default as soon as it is deployed (even with every CA-08 flag off) and were **not** re-validated live (their offline suites pass). **Open, Medium-High** | **pilot gate:** live smoke of each relevant AI feature, or pin an explicitly tested `GROQ_MODEL` in the deployment |
| R26 | **Resolved, informational.** Backend test-suite speed-up (≈ 2 h → ≈ 5–7 min) changes only test fixtures: schema built once and rows wiped per test (full rebuild if a test changes the schema), SQLite `synchronous=OFF`, bcrypt cost 4 for test-created hashes. No test deleted, disabled or weakened by it (audit, handoff §19). Production hashing cost and behaviour unchanged | — |

**CA-08 gates before enabling ANY pilot institute** (still required after the owner accepted CA-08 on 2026-12-01; acceptance did not resolve them): (1) R25 — live-validate the relevant AI features on the deployed model, or pin an explicitly tested `GROQ_MODEL`; (2) R20 — Linux staging run of `worker.py` with Redis; (3) R24 — mitigation, or a clear label/restriction for pasted-résumé ATS analyses; (4) R1 — staging run of the full stack; (5) every deployment and security acceptance check required for production (governance caps OQ-2, provider terms OQ-3, `check_compose_prod.py`). All CA-08 flags stay OFF and the institute allow-list empty until the owner approves.

## CA-09 findings and limitations (accepted at closure 2026-12-02 — CLOSED, Owner Accepted with Documented Limitations; open items still open; branch `feature/ca-09-ai-mock-interview-assessment`; `docs/SESSION_HANDOFF_CA-09.md`; IDs below are CA-09-local — "CA-09 M1…M6", not the older M-series above)

| ID | Issue | Status / gate |
|---|---|---|
| M1 | **Fixed 2026-12-02 (`9495288`).** Finish/abandon (`end_session`) wrote the session unconditionally, so a request that loaded it while in progress could flip a completed interview to abandoned, or reopen an abandoned one as completed (eligible for a report), and overwrite its plan meta. Now conditional on the session still being active (first terminal transition wins), as the coding round already did. SQLite regression tests (3, failed before the fix), Postgres parallel test, browser late-abandon check | — |
| M2 | The interview engine (question generation, evaluation, report) was **not** run against a live provider in CA-09; only the deterministic stub / stubbed engine. Same item as CA-08 **R25** (global `GROQ_MODEL` = `openai/gpt-oss-120b`, a reasoning model). The worker uses structured output with a JSON fallback and the backend validates and recomputes every report score, but live quality and schema adherence are unverified. **Open — accepted limitation at CA-09 closure (2026-12-02)** | **pilot gate** (with R25): owner-approved live smoke on synthetic data |
| M3 | Voice (browser speech) and video were verified only by unit tests and a Chromium **fake camera**; the real-device matrix (Phase 5 A1, Phase 6 RD-01…RD-24), screen readers and Hindi/Hinglish recognition remain untested. **Open — accepted limitation at CA-09 closure (2026-12-02); Chromium simulated-camera tests are not real-device proof** | real-device acceptance before enabling voice/video for an institute |
| M4 | Coding round: all 24 problems are still drafts (production serves none); student code is never executed; Phase 8 gates G2–G5 and human security acceptance are open. **Open — accepted limitation at CA-09 closure (2026-12-02)** | named human reviewer + G2–G5 before enabling coding |
| M5 | **RESOLVED 2026-12-02 (handoff §13).** Owner decisions 2026-12-02: (1) separate, explicit, per-session AI-processing consent — `mock_interview_consents` (RLS, migration `c2e4a6b8d0f1`), consent API, notice listing exactly what the session sends (settings, verified profile, the selected résumé's text, JD, company context, answers / coding material), consent step before every interview type, refusal (409, nothing sent) at every AI step and again at the worker transport (`fd07021`, `8a0ab68`, `a121a39`); (2) `/company/jd-skills` per-request acknowledgement (`ai_notice_version`), 409 before any lookup or AI call, separate transport scope, only the JD text sent (`ff86e0f`, `41a8891`); (3) daily quota = interviews started in 24 h + one pending reservation; declined / cancelled / failed pre-start sessions release it; start re-checked under the student row lock (`ff86e0f`). **Evidence:** SQLite consent 15 + JD/quota 9 tests with mutation checks; migration down/up/up passed; full `tests_pg_api` 275 passed / 0 failed / 2 skipped (Redis); full RLS 40/0/0; full backend 1 143 passed / 0 failed / 47 skipped (40 = the RLS tests run separately); Playwright 9 passed / 0 failed (run 2 at `a7dc759` after an owner-approved test-spec fix; run 1 at 5.7 GB under an owner memory override had 8 passed / 1 failed on a test defect). Owner decision (third round): the institute monthly cap also counts only started interviews + pending reservations (`769614e`, handoff §13.9) — verified: SQLite + Postgres concurrency test, and the final regression on `7006e97` (full `tests_pg_api` 277 passed / 0 failed / 2 skipped, full backend 1 156 / 0 / 47, Playwright 9/9; handoff §13.11) | — |
| M7 | **RESOLVED 2026-12-02** (owner decision: pending interviews expire 30 min after creation; `8a5b4a3`, `fa9a27a`, `33f5a14`, coding wording `7006e97`; handoff §13.10–§13.11). `expires_at = created_at + 30 min` (UTC, app clock); expired when `now >= expires_at` and not started. Logical expiry in both quota counts (reservations released at once); physical expiry lazy on access (no scheduler — RQ needs Redis), one conditional idempotent UPDATE to `abandoned` / `pending_expired`; declined/cancelled reasons kept; started interviews never expire; start or consent on an expired session → 409 with a clear message; a start that claimed before expiry wins, an expiry that commits first refuses the start; UI says "Interview expired" / "Coding round expired". Evidence: 9 SQLite expiry tests (15 owner cases) + 3 mutation checks; PG parallel expiry test; final regression on `7006e97`: `tests_pg_api` 277 passed / 0 failed / 2 skipped, full backend 1 156 / 0 / 47, Playwright 9/9, frontend unit 323/323. Remaining (by design): rows nobody accesses stay `setup` in the database although they no longer count | — |
| M6 | **Informational (accepted at closure).** Local test-environment notes (not product defects): on Windows a Docker Postgres must be addressed as `127.0.0.1` (with `localhost` new connections hung); the browser stack needs the frontend built with `NEXT_PUBLIC_API_BASE_URL` (CSP `connect-src`); a full browser run now creates 8 of the 10 daily interviews per student (one run per fresh seed); the e2e stub exposes a content-free `GET /__stats` call counter. The full Postgres suite run of 2026-12-02 was stopped by Claude Code for low system memory | documented in `frontend/e2e/README.md` |
| M8 | Pending interviews that expired but that nobody opens again stay `setup` in the database (physical expiry is lazy, on access — M7); they **no longer count** toward the daily or monthly quota. **Open — accepted limitation at CA-09 closure (2026-12-02), Low** | optional future scheduled cleanup |

CA-09 is **CLOSED — Owner Accepted with Documented Limitations (2026-12-02)**; M1, M5 and M7 resolved; M2/R25, M3, M4, M6 and M8 accepted and still open. CA-09 does **not** resolve any CA-08 pilot gate above — **R20, R24, R25, R1 and the deployment and security acceptance checks remain outstanding** before any institute is enabled. All CA-09-relevant flags stay OFF and every allow-list stays empty.

## CA-10 limitations (accepted at closure 2026-12-02 — CLOSED, Owner Accepted with Documented Limitations; all items below still open; branch `feature/ca-10-analytics-communication-optimization`; `docs/SESSION_HANDOFF_CA-10.md` §12)
| ID | Limitation | Next |
|---|---|---|
| A1 | No scheduler: no scheduled announcements or reminders (owner decision Q3) | CA-02 |
| A2 | No e-mail/SMS/push; CA-10 notifications are in-app only | CA-02 / CA-03.8 |
| A3 | Teacher-side doubt scoping (S5) and "doubt posted" notifications not done (not in the approved set) | owner decision |
| A4 | Legacy pages are only hidden from the sidebar (Q2); they still work by URL and nothing is deleted | later cleanup phase |
| A5 | F1: the legacy `/institute/dashboard` per-section loop (flag off) relies on Postgres RLS to stay in the institute; on SQLite it also assessed another institute's section. CA-10 path filters explicitly; legacy path not changed (no response change while off). **CA-01:** isolation under RLS proven on Postgres as `app_user` (`tests_pg_api/test_ca01_tenant_security_pg.py`); still no app-layer filter (defence in depth) | fix when the legacy path is retired |
| A6 | Quotas use an in-process window when `REDIS_URL` is unset (per replica, not global); limits are configuration values, not tuned on real traffic | staging load test |
| A7 | Analytics not load-tested on a real-size institute (query count fixed and tested; timing not measured) | staging |
| A8 | Departments/sections legacy pages ask for 200 rows but have no pager (more than 200 still truncated) | later |
| A9 | Announcement department targeting not added (not on the roadmap) | future |
| A10 | Browser verification ran on a local throwaway stack (Postgres + backend in Linux containers because Windows Application Control blocks psycopg/libpq on the dev machine); not on staging, not with Redis-backed quotas in the browser run | staging |

## CA-01 pilot/production gates (recorded 2026-12-02 — still open; CA-01 CLOSED — Owner Accepted with Documented Limitations, 2026-12-02; `docs/SESSION_HANDOFF_CA-01.md` §7, §10)
Deployment verification gates found in the CA-01 review. Status updated 2026-12-25: G1 partly verified on staging, G2 not verified.

| ID | Gate | Required before pilot |
|---|---|---|
| G1 | **Qdrant access.** Tenant filters exist in code (face and career KB filter every upsert/search/delete on a mandatory `tenant_id`), but `QDRANT_API_KEY` is optional (`ai-worker/face.py`, `career_kb.py`, `rag.py` default it to empty and connect without a key). Anyone who can reach an unauthenticated Qdrant can read every tenant's vectors, bypassing the filters | Authenticated Qdrant access with an API key, **or** verified private-network-only access (Qdrant not reachable outside the worker's network). **Partly verified on staging:** on 2026-12-24 a request to `/collections` without a key was refused (403). Any other environment: not verified |
| G2 | **Supabase Storage bucket privacy.** The backend uses the service-role key (`SUPABASE_SERVICE_KEY`), which bypasses Storage policies; tenant isolation of files relies on the app-layer path checks in `/files/sign-download` (CA-01 R13) and on the bucket not being public | Verify on the hosted project that the `campus-uploads` bucket is **private** and not publicly accessible (no public bucket, no public object URLs); authorized downloads must use expiring signed URLs issued by `/files/sign-download` (after its tenant and access checks). Explicit deployment verification gate. **Not yet verified:** the check of 2026-12-25 failed for the bucket name entered |

## Redundancies (for CA-10 cleanup)
**CA-10 (flag on):** the three legacy placement pages are hidden from the sidebar when Placement Hub v2 is available
(handoff §6); everything else below is unchanged.
Legacy placement pages alongside Placement Hub v2 (two eligibility engines, three analytics surfaces); orphan
`/dashboard/face` demo page; `/dashboard/analytics` meaning differs by role; `/v1` + unversioned API and Bearer +
cookie auth; leads/feedback endpoints without UI; pricing page without billing; `code-runner/` unconnected.
