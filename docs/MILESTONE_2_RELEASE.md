# Milestone 2 release notes

State: implemented and tested locally on `feature/student-approval`. **Not released.** Nothing here has been
pushed, deployed or applied to a hosted database. CampusAI is not production-ready until the items under
"Blocked" are closed and the owner approves the release.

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

1. Take a backup (`docs/mock-interview/runbooks/backup-restore.md`) and restore it into a separate database.
2. With the staging settings loaded, run from `backend/`. Both are read-only and print no secrets:
   `python -m scripts.check_database` and `python -m scripts.check_storage_bucket`.
3. With the owner database role, run `alembic upgrade head`. New: `e5a7c9d1f3b6`, `f6b8d0e2a4c7`, `a7c9e1f3b5d8`
   (all additive). **Migrations go first**: the new code reads the new columns at every sign-in.
4. Run `python -m scripts.check_database` again; it must print `OK`.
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
4. **Backups**: destination, retention, key custody (D7), and a restore drill from the hosted project.
5. **Pilot**: the institute, its contact person and the acceptance criteria.
6. The list of 14 completion conditions is not in the repository or the evidence folder.

No privacy or terms page is published, and nothing links to one, until that content is approved.

## Known limitations

- Hosted: the free Render service sleeps and has answered 429 at its edge. Uptime cannot be promised on this plan.
- Background jobs run in the web process unless Redis is configured; a restart loses jobs in progress.
- `TRUSTED_PROXY_HOPS` must be measured per host. At 0 behind a proxy, rate limits are shared by all visitors.
- The password minimum is 6 characters unless `PASSWORD_MANAGEMENT_ENABLED` is on (then 12). Turn it on for the pilot.
- Two identical leave requests, doubts or announcements sent at the same moment are both saved.
- `/skills|eca|internships|projects/student/{id}` answers an empty list, not 404, for another institute's student.
- Recruiters can read the department and subject names of the institute that invited them.
- All 24 coding interview problems are drafts; coding interviews stay off.
