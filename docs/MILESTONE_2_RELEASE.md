# Milestone 2 release notes

**State on 2026-12-25: on staging and usable; not production-ready.** The code was merged to `main` (pull request #4, `b4684dc`)
on 2026-12-24, and CampusAI is deployed to staging. The **backend** build is confirmed as `b4684dc`; the exact commits of the Vercel frontend
and the AI worker are not verified. The database migrations were applied that evening, and login and logout work. Several staging
checks are still open (below), and the items under "Blocked" must be closed before a pilot or public release.

## Staging outcome (2026-12-24 and 2026-12-25)

What happened: the code went live **before** its migrations, which is the wrong order. Staging was 12 migrations behind
(`f3a5c7e9b1d2`: nine from the CA phases and three from Milestone 2), and login returned 500. After two verified backups and a local rehearsal, the owner
ran the migrations once as `campus_owner`. Full record: [deploy/README.md](../deploy/README.md#staging-migration-record-december-2026).

| Result | Basis |
|---|---|
| Migration run: all 12 migrations completed; final revision `a7c9e1f3b5d8`; 98 tables, 1109 columns, 441 indexes, 547 constraints, 93 policies; 55 existing tables compared, 0 rows missing, 0 existing rows changed. Final line: "SUCCESS. All 12 migrations applied and every check passed." | **User-confirmed execution output** of the 2026-12-24 run; not independently reverified against the database |
| Login and logout work; login confirmed with an admin account | Owner, manual test, 2026-12-24; admin account stated 2026-12-25 |
| `/health/ready` 200: database ok, migrations `current`; Redis disabled and jobs in-process (neither is required) | Owner's output, 2026-12-25 |
| Its AI entry is also `ok`, but this does **not** contact the AI worker | Owner's output; code reading |
| Backend `/version` reports `b4684dc`. This covers the backend only | Owner's output, 2026-12-25 |
| Revision `a7c9e1f3b5d8` | Migration output above; consistent with `migrations: current` on `b4684dc` |
| Signed out: 16 public pages load; of 170 protected GET routes 167 answered 401 and 3 answered 404 (feature off); none answered 500; direct backend calls are refused | Read-only requests, 2026-12-24 |
| All 10 GitHub CI jobs passed on `b4684dc` | GitHub, 2026-12-24 |
| Qdrant has `career_kb` (11 points). `student_faces` and `campus_career_kb__…` do not exist; both belong to features that are off by default | Owner's output, 2026-12-25; code reading |

Still **not verified** on staging:

- the exact commits of the Vercel frontend and the AI worker (that the site is available does not show its commit);
- an independent check of the migrated database. The script's own checks passed, but they do not test every permission;
- the storage bucket: the check failed for the bucket name entered, so name, privacy and size limit are unknown;
- the database check script: it stopped because the connection value entered was not a readable database URL;
- which feature flags are on; signed-in pages for each role; isolation between two institutes; AI answers.

## New settings

| Setting | Default | Effect |
|---|---|---|
| `TENANT_ACTIVE_ENFORCEMENT_ENABLED` | on | Deactivated institute: no new sign-ins; open sessions end after 30 minutes |
| `AI_CONSENT_REQUIRED` | on | Mentor, resume, ATS and AI proof scoring need recorded consent |
| `DB_CONNECT_TIMEOUT_SECONDS` | 10 | Fails fast when the database is unreachable |
| `INSTITUTE_REVIEW_ENABLED` | off | Closes public signup; institutes apply and an operator decides |
| `SMART_TIMETABLE_ENABLED`, `SMART_TIMETABLE_TENANT_IDS` | off, none | One-date substitute lectures for the listed institutes |
| `NEXT_PUBLIC_SMART_TIMETABLE_ENABLED` (frontend build) | off | Shows the Smart Timetable screens |

## Staging order (each step needs owner approval)

Progress: steps 1, 3 and 6 were done on 2026-12-24, but **the code went out before step 3** (the frontend's exact commit was not checked). Steps 2 and 4 have no
successful run recorded. Steps 5 and 7 have no record. Step 8 is only started (login, logout). For the next release use
[deploy/README.md](../deploy/README.md#release--migration-runbook-each-step-needs-explicit-approval).

1. Take a backup (`docs/mock-interview/runbooks/backup-restore.md`) and restore it into a separate database.
2. Run the read-only checks `scripts.check_database` and `scripts.check_storage_bucket`. With real values use only the
   [approved script below](#owner-block-approved-staging-check-script-2026-12-24): run directly, an error message could show part of a mistyped URL.
3. With the owner database role, run `alembic upgrade head`. New: `e5a7c9d1f3b6`, `f6b8d0e2a4c7`, `a7c9e1f3b5d8`
   (all additive). **Migrations go first**: the new code reads the new columns at every sign-in.
4. Run the database check again (same script); it must print `OK`.
5. Set a file size limit of 25 MB or less on the storage bucket and keep it private.
6. Deploy the backend, then the frontend. `/health/ready` must show `migrations: current`.
7. With the owner role: `python -m scripts.platform_operator add <e-mail> "<name>"`. Then set
   `INSTITUTE_REVIEW_ENABLED=true`. **Until then public signup stays open**, as it is today.
8. Check on staging: sign-in for each role; a pending application has no access; approval and the first-admin link;
   deactivation and the 30-minute limit; two institutes cannot read each other's data, files or AI answers; one
   upload over the limit is refused; AI features ask for consent; the Render service answers without 429.

Rollback: redeploy the previous code. The new columns and tables can stay; do not downgrade a hosted database.
With the previous code, deactivated institutes are not blocked unless its enforcement setting was on.

## Smart Timetable: rules and open decisions

- Eligible = active teacher of the same institute, mapped to the subject for that section (or for all sections), with
  no overlapping lecture and no other substitution then. Section, room and holidays are checked too. All checks run
  again, under locks, when a teacher accepts.
- Everyone eligible is asked; the first to accept takes the lecture. **Open decision:** any ranking or fairness rule.
- Leave requests are not used as an availability signal, because teachers have none in the product.
- Attendance is one record per student per **day**, not per period. The record names the substitute who marked it, but
  two teachers marking the same section on the same day still share one record. **Open decision:** per-period attendance.
- Notifications are in-app only; there is no e-mail provider.

## Placement: existing drives or Placement Hub

| | Existing drives (default) | Placement Hub |
|---|---|---|
| Screens | `/dashboard/drives`, `/dashboard/placements` | `/dashboard/placement-hub` |
| Settings | none | `PLACEMENT_MANAGEMENT_*`; `PLACEMENT_RECRUITMENT_*` adds companies, rounds, offers and records |
| Eligibility | CGPA, attendance, verified skills, verified projects | The same four with the same formulas, plus department, graduation year, backlogs and placed status |
| Workflow | Open/close, apply, shortlist | Lifecycle, history, bulk status, withdrawal, import, campaigns, reports, exports |
| Data needed | Results, attendance, verified items | Also placement profiles; missing ones must be imported first |
| Main risk | Little history, manual shortlisting | More to configure and to train staff on |

Both use the same `drives` and `applications` tables, so an institute can be moved to the Hub by listing it, and back by
unlisting it (Hub-only records are kept but hidden).

**Recommendation:** pilot the Hub core with one institute. Keep `PLACEMENT_RECRUITMENT_*` off until one full drive has
been run on it. Leave every other institute on the existing drives. Nothing is removed or switched by this milestone.

## Blocked: content and decisions only the owner can give

1. **Privacy notice**: legal name and address of the operator, contact for privacy requests, who is responsible for
   student data (CampusAI or the institute), purposes, retention periods, processors and their regions, how to get
   data corrected, exported or deleted, rules for students under 18.
2. **Terms of use** for institutes and users, and a data-processing agreement for institutes.
3. **AI notice**: approve the wording shown before consent (version `2026-12-23`, `services/career_intelligence.py`),
   and confirm the AI provider's terms on training, retention and region. No guarantee is claimed today.
4. **Backups**: destination, retention, key custody (D7), and a restore into a hosted project. Two staging backups were restored
   locally on 2026-12-24 without differences; hosted recovery is
   [unverified](mock-interview/runbooks/backup-restore.md#restore-disaster-new-free-project--unverified).
5. **Pilot**: the institute, its contact person and the acceptance criteria.
6. The list of 14 completion conditions is not in the repository or the evidence folder.

No privacy or terms page is published, and nothing links to one, until that content is approved.

## Known limitations

- Hosted: the free Render service sleeps and has answered 429 at its edge. Uptime cannot be promised on this plan. The login
  page has no clear message for a 429.
- Background jobs run in the web process unless Redis is configured; a restart loses jobs in progress.
- `TRUSTED_PROXY_HOPS` must be measured per host. At 0 behind a proxy, rate limits are shared by all visitors.
- The password minimum is 6 characters unless `PASSWORD_MANAGEMENT_ENABLED` is on (then 12). Turn it on for the pilot.
- Two identical leave requests, doubts or announcements sent at the same moment are both saved.
- `/skills|eca|internships|projects/student/{id}` answers an empty list, not 404, for another institute's student.
- Recruiters can read the department and subject names of the institute that invited them.
- All 24 coding interview problems are drafts; coding interviews stay off.

## Final Staging Verification — Serials 1–5

> **Historical: morning of 2026-12-24, before the merge, the deployment and the migrations.** "BLOCKED" below means blocked at that time.
> For the current result see [Staging outcome](#staging-outcome-2026-12-24-and-2026-12-25).

Read-only run on this PC, branch `feature/student-approval`, code `3651373`. No secret was read or recorded, and nothing
hosted was changed. Results from before this run are marked "earlier".

### Serial 1: Python environment

| Field | Result |
|---|---|
| Serial | 1 |
| Status | COMPLETE |
| Date/time | 2026-12-24 05:41 +0530 |
| Action | Located `python`; checked `backend/.venv` with `uv sync --check --frozen --offline`; compared the Python 3.14 environment with `uv.lock`; imported both check scripts |
| Result | `python` is the system Python 3.12.10, which has no project packages: that caused the earlier `sqlalchemy` and `httpx` errors. `backend/.venv` (3.13.13) is the intended environment, but Windows Application Control blocks its `python.exe` (not bypassed). A Python 3.14.10 environment, allowed by Windows and by `requires-python >=3.13`, has all 61 locked packages at the locked versions |
| Evidence | `.venv` exit 126, os error 4551, on two attempts; 3.14 environment: 61 matching, 0 mismatched; SQLAlchemy 2.0.51, httpx 0.28.1, psycopg 3.3.4; both scripts import, exit 0 (with placeholder settings, no connection) |
| Remaining issue | The 3.14 environment is in a temporary folder, and production uses 3.13. The blocked `.venv` is unchanged |
| Next action | To rebuild it, use the commands below |

From `backend/` in PowerShell. The environment is outside the repository:

```powershell
py -3.14 -m venv "$env:LOCALAPPDATA\campusai-venv314"
uv export --frozen --no-dev --no-hashes --no-emit-project -o "$env:TEMP\campusai-req.txt"
& "$env:LOCALAPPDATA\campusai-venv314\Scripts\python.exe" -m pip install -r "$env:TEMP\campusai-req.txt"
& "$env:LOCALAPPDATA\campusai-venv314\Scripts\python.exe" -m scripts.check_database
```

### Serial 2: staging database

| Field | Result |
|---|---|
| Serial | 2 |
| Status | BLOCKED |
| Date/time | 2026-12-24 05:41 +0530 |
| Action | Read `scripts/check_database.py`: it only selects, inside a READ ONLY transaction that is rolled back. Ran `python -m scripts.check_database` once with the Serial 1 interpreter |
| Result | It stopped before connecting: required settings are missing. Connectivity, the applied migration, tables, row security and role permissions on staging are all unverified |
| Evidence | Exit 1: `DATABASE_URL` and `SECRET_KEY` "Field required". No `.env` in `backend/` and no matching user, machine or session variable. The three migrations exist in the code; whether staging has them is unknown |
| Remaining issue | `DATABASE_URL` (the restricted app role, not the owner role) and `SECRET_KEY` are not configured on this PC. The script does not list individual table grants |
| Next action | Owner sets both in a private terminal and runs the check. Before the release migrations it should report "the migration is not this code's version" |

### Serial 3: staging Storage

| Field | Result |
|---|---|
| Serial | 3 |
| Status | BLOCKED |
| Date/time | 2026-12-24 05:42 +0530 |
| Action | Read `scripts/check_storage_bucket.py` and `storage.bucket_settings()`: one GET of the bucket's settings, no writes. Ran `python -m scripts.check_storage_bucket`, then again with placeholder values for the two unrelated settings. Sent two GET requests without a key to the staging project |
| Result | The check could not run: Storage is not configured on this PC. Whether the bucket exists, is private, and has a size or type limit is unverified. A public read under the default name `campus-uploads` was refused with "Bucket not found". That fits a private bucket or one that does not exist, so it proves neither |
| Evidence | Script exit 1 (settings missing), then exit 1 `storage_not_configured`. Public object read: HTTP 400, body `NoSuchBucket`. Bucket settings without a key: HTTP 400, authorization required |
| Code reading only, not staging evidence | File types are checked per upload kind by extension; the 25 MB check uses the size the browser declares, so only the bucket limit enforces it; downloads need a path in the caller's institute and a record the caller may read |
| Remaining issue | `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` are not set (also `SUPABASE_STORAGE_BUCKET` if the name is not `campus-uploads`), plus the two settings from Serial 2. Isolation between institutes needs two staging sign-ins |
| Next action | Owner sets them in a private terminal and runs the check, or reads the bucket's Public, size limit and MIME type settings in the Supabase dashboard |

### Serial 4: Qdrant

| Field | Result |
|---|---|
| Serial | 4 |
| Status | BLOCKED |
| Date/time | 2026-12-24 05:42 +0530 |
| Action | Read the Qdrant code in `ai-worker/`; checked whether its settings are present (yes/no only) with the project's client library; sent one GET to `/collections` without a key |
| Result | No endpoint or key is configured on this PC, so no authenticated request was possible. Collections on the cluster are unverified |
| Evidence | `QDRANT_URL` set: no; `QDRANT_API_KEY` set: no; no `ai-worker/.env`. Request without a key: HTTP 403 |
| Collections the code expects (defaults) | `student_faces` (faces), `career_kb` (shared career tips, no student data), `campus_career_kb__sentence-transformers-all-minilm-l6-v2__384` (institute documents) |
| Code reading only, not staging evidence | Face matching and document search always filter by `tenant_id`, and also drop any hit from another institute. `career_kb` has no tenant filter because its content is the same for everyone |
| Remaining issue | `QDRANT_URL` and `QDRANT_API_KEY` are not configured here |
| Next action | Owner sets both in a private terminal, preferably with a read-only key, then lists the collections with a plain `QdrantClient`. Do not use the app's own helpers for this check: they create missing collections, and `rag.py` can delete and rebuild `career_kb` |

### Serial 5: Render staging API

| Field | Result |
|---|---|
| Serial | 5 |
| Status | PARTIAL |
| Date/time | 2026-12-24 05:42 +0530 |
| Action | Read the routes and `core/staging_gate.py`; sent one GET each to `/health`, `/health/ready` and `/version`, no retries; compared the reported deployed commit with the repository |
| Result | The API is up and there was no 429. `/health` returned the expected answer after a 48-second wait, which fits a sleeping free service waking up. The other two were refused by the application's own staging gate, so readiness (including its database check) is unverified |
| Evidence | `/health`: HTTP 200, `{"status":"healthy"}`, 48.1 s. `/health/ready`: HTTP 403 in 0.5 s. `/version`: HTTP 403 in 0.4 s. All three carry `x-render-origin-server: uvicorn`, so they came from the application |
| Why 403 | With `STAGING_GATE_TOKEN` set, the application refuses every request except `/health` unless it carries the `X-Staging-Gate` header, with exactly the body seen at `/`. This is intended |
| Earlier 429 | Seen at Render's edge in the earlier audit; not reproduced in this run. Cause not confirmed, because Render's logs are not accessible here |
| Deployed commit | Reported by the owner: `a1e35647`. It exists in the repository, is on `origin/main` and is an ancestor of this branch, which is 105 commits ahead. Not confirmed from the service: `/version` is gated and the dashboard is not accessible. The health-check path set in Render is also unconfirmed (no Render file in the repository) |
| Remaining issue | `STAGING_GATE_TOKEN` is not available on this PC, so readiness and an application API request could not succeed |
| Next action | Owner sends one GET each to `/health/ready` and `/version` with the `X-Staging-Gate` header from a private terminal, and reads the commit and health-check path in the Render dashboard |

### Summary of Serials 1–5

| Serial | Status | Main evidence | Still needed |
|---|---|---|---|
| 1 Python environment | COMPLETE | 61 of 61 locked packages; both scripts import | Nothing for these checks |
| 2 Staging database | BLOCKED | Exit 1, settings missing; no connection made | `DATABASE_URL`, `SECRET_KEY` |
| 3 Staging Storage | BLOCKED | Exit 1, `storage_not_configured` | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and the two above |
| 4 Qdrant | BLOCKED | No key here; HTTP 403 without one | `QDRANT_URL`, `QDRANT_API_KEY` |
| 5 Render API | PARTIAL | `/health` 200; `/health/ready` and `/version` 403 from the staging gate | `STAGING_GATE_TOKEN` |

Serial 6 and later were not started.

### Second run, Serials 2–5

Serial 1 and the Render `/health` check were not repeated. Code at `1f9d061`; the check scripts, settings and Qdrant code are
unchanged since the first run. Presence of settings was checked by name only in the session, user and machine
variables and in `.env`, `backend/.env` and `ai-worker/.env` (none of these files exists).

#### Serial 2, second run

| Field | Result |
|---|---|
| Status | BLOCKED |
| Timestamp | 2026-12-24 05:49 +0530 |
| Command | `python -m scripts.check_database` from `backend/`, Python 3.14 environment |
| Result | Stopped before connecting: `DATABASE_URL` and `SECRET_KEY` missing. Connection, migration, the three Milestone 2 revisions, tables, row security and role are unverified |
| Exit code | 1 |
| Evidence | Settings validation: 2 required fields missing. Script re-read: selects only, READ ONLY transaction, rolled back |
| Remaining issue | `DATABASE_URL` (restricted app role) and `SECRET_KEY` |
| Next action | Owner sets both, then runs this command once |

#### Serial 3, second run

| Field | Result |
|---|---|
| Status | BLOCKED |
| Timestamp | 2026-12-24 05:49 +0530 |
| Command | `python -m scripts.check_storage_bucket` from `backend/`, Python 3.14 environment |
| Result | Stopped before any request. Bucket existence, privacy, size limit, file types and isolation between institutes are unverified |
| Exit code | 1 |
| Evidence | Settings validation: `DATABASE_URL` and `SECRET_KEY` missing. `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` are also not set. Script re-read: one GET of the bucket settings |
| Remaining issue | Those four settings; `SUPABASE_STORAGE_BUCKET` only if the name is not `campus-uploads`. The earlier "Bucket not found" answer is not proof of privacy |
| Next action | Owner sets them, then runs this command once |

#### Serial 4, second run

| Field | Result |
|---|---|
| Status | BLOCKED |
| Timestamp | 2026-12-24 05:49 +0530 |
| Command | Presence check of `QDRANT_URL` and `QDRANT_API_KEY`; no request sent, because an authenticated one is impossible without the key |
| Result | Both missing. Collections and their metadata are unverified. The endpoint is known, the key is not |
| Exit code or HTTP status | None in this run; the first run got HTTP 403 without a key |
| Evidence | Neither name is set anywhere checked. Tenant filters: the first run's code reading still applies, the code is unchanged |
| Remaining issue | `QDRANT_API_KEY`, and `QDRANT_URL` set to the staging endpoint |
| Next action | Owner sets both, then `GET /collections` is sent once with the key |

#### Serial 5, second run

| Field | Result |
|---|---|
| Status | PARTIAL (`/health` passed in the first run; the gated checks are BLOCKED) |
| Timestamp | 2026-12-24 05:51 +0530 |
| Command | Presence check of `STAGING_GATE_TOKEN`; no request sent, because without the token the answer is already known (403) |
| Result | Token missing. Readiness, version and the deployed commit are unverified |
| Exit code or HTTP status | None in this run; first run: `/health` 200, `/health/ready` 403, `/version` 403 |
| Evidence | `core/staging_gate.py`: the token goes in the `X-Staging-Gate` header; normally `frontend/src/proxy.ts` adds it on the server |
| Application API request | `GET /v1/auth/me` is read-only and suitable. Success also needs an existing staging test user's sign-in; none is available here |
| Remaining issue | `STAGING_GATE_TOKEN`, and an authorized staging test user. `/version` shows the commit only if `BUILD_COMMIT` is set on Render; otherwise read it in the dashboard |
| Next action | Owner runs the block below, then signs in to the staging site with an existing test user and opens the dashboard |

### Summary of Serials 1–5 after the second run (2026-12-24, before the deployment)

| Serial | Status | Still needed |
|---|---|---|
| 1 Python environment | COMPLETE (first run) | Nothing for these checks |
| 2 Staging database | BLOCKED | `DATABASE_URL`, `SECRET_KEY` |
| 3 Staging Storage | BLOCKED | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and the two above |
| 4 Qdrant | BLOCKED | `QDRANT_URL`, `QDRANT_API_KEY` |
| 5 Render API | PARTIAL | `STAGING_GATE_TOKEN`, an existing staging test user |

### Owner block: APPROVED staging check script (2026-12-24)

> **Warning: never run the earlier version of this script.** It is in this file's history at commit `cb37b3e` and in the
> temporary file `staging_checks_old.ps1`. If `DATABASE_URL` was mistyped, it could print part of the password.
> For the same reason, do not run `scripts.check_database` or `scripts.check_storage_bucket` directly with real values,
> as the staging order and Serial 1 above suggest: use this script, which hides error details.

Status: approved by the owner for this document. **Run by the owner on 2026-12-25** with mixed results (see Staging outcome). Its functions were tested separately with
fake values and a local dummy server. SHA-256 of the approved file: `d9abb9d9976641c02c3d300b3150d2633f6ba0b49dd59b316e12817c428afc67`.
The checksum belongs to the original external script file. The embedded copy below has placeholders and therefore does not
match the original file. All five placeholders must be filled with the correct environment-specific values before the embedded
copy can be used.

- Four values are secret: `DATABASE_URL` (restricted app role), `SUPABASE_SERVICE_KEY`, `QDRANT_API_KEY` and
  `STAGING_GATE_TOKEN`. It asks for each without showing it, only reads, and clears them at the end. Enter nothing to skip a check.
- `SECRET_KEY` is needed to load the scripts but not used by them, so a placeholder is enough.
- Do not put staging values in `backend/.env`: local tests and Alembic read that file.
- Save it outside the repository as a `.ps1` file, run it in a private PowerShell window, and close the window afterwards.
- Before execution, replace all five placeholders with appropriate values: `<path-to-repository>`, `<path-to-python>`, `<QDRANT_URL>`,
  `<STAGING_API_URL>` and `<SUPABASE_URL>`. `$py` must point to the Python environment from Serial 1; rebuild it if it is gone.
- Reading the result: the migration must now be this code's version. The script does not know which features are on, so
  `student_faces` and `campus_career_kb__…` show as MISSING while face attendance and career intelligence are off. That is not a fault.
- "Stopped by ArgumentError" means the database URL entered could not be read: check for quotes, a leading `DATABASE_URL=`, a missing
  `postgresql+psycopg://` or stray characters. Never paste the value into a chat or a document.
- Not covered: a signed-in API request, isolation between institutes (data, files, AI answers), a refused oversized
  upload, and individual table grants.

```powershell
# CampusAI staging checks, Serials 2-5. Read-only: SELECTs and GET requests only.
# Run in a private PowerShell window. Enter nothing to skip a check.
# /health is not called: it already passed.

$root = "<path-to-repository>"
$py = "<path-to-python>"
$qdrant = "<QDRANT_URL>"
$api = "<STAGING_API_URL>"

function Read-Secret($name) {
  $secure = Read-Host $name -AsSecureString
  try { [Net.NetworkCredential]::new('', $secure).Password.Trim() }
  finally { $secure.Dispose() }
}

# Shows the check's own report. Error details are hidden, because a Python
# traceback can contain part of a mistyped URL or password.
function Invoke-Check($module) {
  $ErrorActionPreference = "Continue"
  $class = $null
  & $py -m $module 2>&1 | ForEach-Object {
    if ($_ -is [Management.Automation.ErrorRecord]) {
      if ("$_" -match '^([A-Za-z_][\w.]*(Error|Exception))\b') { $class = $Matches[1] }
    } else { "$_" }
  }
  $code = $LASTEXITCODE
  if ($class) { "Stopped by $class. Details hidden; check the format of the values entered." }
  "exit $code"
}

# GET only. Redirects are refused so a key is never sent to another host.
function Get-Safe($url, $headers) {
  try { Invoke-RestMethod $url -Method Get -Headers $headers -TimeoutSec 90 -MaximumRedirection 0 -ErrorAction Stop }
  catch {
    $status = $_.Exception.Response.StatusCode.value__
    if (-not $status) { $status = "no answer" }
    "failed: $status for $(([uri]$url).AbsolutePath)"
  }
}

function Get-Default($file, $name) {
  $m = Select-String -Path "$root\ai-worker\$file" -Pattern "^\s+${name}: str = `"([^`"]+)`"" | Select-Object -First 1
  if ($m) { $m.Matches[0].Groups[1].Value } else { throw "$name not found in $file" }
}

function Test-Qdrant($base, $headers) {
  # Names come from the worker's settings. Staging may override them.
  $slug = ((Get-Default "career_kb.py" "CAREER_EMBED_MODEL").ToLower() -replace '[^a-z0-9]+', '-').Trim('-')
  $expected = @(
    (Get-Default "face.py" "FACE_COLLECTION"),
    (Get-Default "rag.py" "RAG_COLLECTION"),
    "$(Get-Default "career_kb.py" "CAREER_COLLECTION_PREFIX")__${slug}__*"
  )
  $list = Get-Safe "$base/collections" $headers
  if ($list -is [string]) { $list; return }
  if ($null -eq $list.result) { "unexpected answer from /collections"; return }
  $names = @($list.result.collections | Where-Object { $_ } | ForEach-Object { $_.name })
  "collections found: $($names.Count)"
  foreach ($e in $expected) {
    $hit = @($names | Where-Object { $_ -like $e })
    if ($hit.Count) { "expected ${e}: present" } else { "expected ${e}: MISSING" }
  }
  foreach ($n in $names) {
    $i = Get-Safe "$base/collections/$([uri]::EscapeDataString($n))" $headers
    if ($i -is [string]) { $i; continue }
    $vectors = $i.result.config.params.vectors | ConvertTo-Json -Depth 4 -Compress
    $indexes = @($i.result.payload_schema.PSObject.Properties | ForEach-Object { $_.Name }) -join ','
    "$n status=$($i.result.status) points=$($i.result.points_count) indexes=[$indexes] vectors=$vectors"
  }
}

$db = $key = $bucket = $q = $g = $null
try {
  if (-not (Test-Path $py)) { throw "Python environment not found. See Serial 1 in the release document." }
  Set-Location "$root\backend" -ErrorAction Stop
  $env:PYTHONDONTWRITEBYTECODE = "1"
  $env:SECRET_KEY = "placeholder-not-used-by-these-checks"

  $db = Read-Secret "DATABASE_URL (restricted app role)"
  $key = Read-Secret "SUPABASE_SERVICE_KEY"
  $bucket = (Read-Host "SUPABASE_STORAGE_BUCKET as set on Render (not secret; Enter = campus-uploads, the code default)").Trim()
  if (-not $bucket) { $bucket = "campus-uploads" }
  $q = @{ "api-key" = (Read-Secret "QDRANT_API_KEY") }
  $g = @{ "X-Staging-Gate" = (Read-Secret "STAGING_GATE_TOKEN") }

  "== Serial 2: database"
  if ($db) { $env:DATABASE_URL = $db; Invoke-Check "scripts.check_database" } else { "skipped: nothing entered" }

  "== Serial 3: Storage bucket '$bucket'"
  if ($key) {
    $env:DATABASE_URL = "sqlite://"   # needed to load, not used; keeps the real value out of this check
    $env:SUPABASE_URL = "<SUPABASE_URL>"
    $env:SUPABASE_STORAGE_BUCKET = $bucket
    $env:SUPABASE_SERVICE_KEY = $key
    Invoke-Check "scripts.check_storage_bucket"
  } else { "skipped: nothing entered" }

  "== Serial 4: Qdrant"
  if ($q["api-key"]) { Test-Qdrant $qdrant $q } else { "skipped: nothing entered" }

  "== Serial 5: Render"
  if ($g["X-Staging-Gate"]) {
    foreach ($p in "/health/ready", "/version") {
      $r = Get-Safe "$api$p" $g
      if ($r -is [string]) { $r } else { "$p HTTP 200 $($r | ConvertTo-Json -Depth 5 -Compress)" }
    }
  } else { "skipped: nothing entered" }
} finally {
  if ($q) { $q.Clear() }
  if ($g) { $g.Clear() }
  $db = $key = $bucket = $q = $g = $null
  foreach ($n in "DATABASE_URL", "SECRET_KEY", "SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_STORAGE_BUCKET",
                 "QDRANT_URL", "QDRANT_API_KEY", "STAGING_GATE_TOKEN", "PYTHONDONTWRITEBYTECODE") {
    Remove-Item "Env:$n" -ErrorAction SilentlyContinue
  }
}
```
