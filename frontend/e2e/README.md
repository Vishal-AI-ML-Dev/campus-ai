# Campus AI frontend end-to-end specs (Playwright)

> Status: most of these specs **have been run and passed**, on local throwaway
> stacks with synthetic data, between 2026-11-30 and 2026-12-02 (see
> [Recorded runs](#recorded-runs-history)). Those runs are history: no run is
> recorded on the code after Milestones 1 and 2, or on staging, and CI does not
> run these specs. They do not show that the current UI works.

| Spec | Purpose |
| --- | --- |
| `smoke.spec.ts` | Logs in as each role and opens every dashboard page, recording HTTP 4xx/5xx, uncaught JS errors, `console.error` and error-boundary text. |
| `demo-capture.spec.ts` | Captures screenshots for documentation. Configured through `DEMO_*` variables (see `../demo.env.example`). |
| `student-experience.spec.ts` | CA-06 student hub workflows A-N on a local stack (backend `STUDENT_EXPERIENCE_ENABLED` + `TEACHING_CLASSROOM_ENABLED` with the institutes listed, frontend built with `NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED=true`); synthetic accounts from `E2E_*` variables listed in the spec header. |
| `placement-recruitment.spec.ts` | CA-07 workflows on a local stack (backend `PLACEMENT_MANAGEMENT_*` + `PLACEMENT_RECRUITMENT_*` with institute A listed and institute B not listed; frontend built with `NEXT_PUBLIC_PLACEMENT_MANAGEMENT_ENABLED=true` and `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED=true`); `E2E_*` accounts listed in the spec header. In Git Bash set `MSYS_NO_PATHCONV=1` (or leave `NEXT_PUBLIC_API_PREFIX` unset) when building, otherwise `/v1` is rewritten to a Windows path. |
| `mock-interview.spec.ts` | CA-09 AI Mock Interview workflows (M5 per-session AI-processing consent step: shown unticked before every start, decline = no AI call proven by the stub's `GET /__stats` counter, consent → start; text interview → report → history, cancel, early end + late-abandon guard, provider outage + retry, isolation/roles; optional `E2E_VIDEO=1` fake-camera video run) on a local stack: backend `AI_MOCK_INTERVIEW_ENABLED=true`, `AI_MOCK_INTERVIEW_TENANT_IDS=1`, `AI_WORKER_URL` = the deterministic stub `scripts/e2e/stub_interview_worker.py` (no LLM, nothing paid); frontend built with `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` (needed for the CSP `connect-src`) and `NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED=true`. Accounts from `backend/scripts/seed_ca08_e2e.py` on a fresh DB. On Windows use `127.0.0.1` (not `localhost`) in the backend `DATABASE_URL` for a Docker Postgres. A full run creates 8 interviews for student A (limit 10 per day): one full run per fresh seed. |

## Recorded runs (history)

Each result is the last one recorded for that file. The linked handoffs hold the
commands, the environment and the earlier failed attempts.

| Spec | Last recorded result | Source |
| --- | --- | --- |
| `smoke.spec.ts` | 4 of 4 passed: student, teacher, TPO and admin (no recruiter), 2026-12-01 | [CA-07](../../docs/SESSION_HANDOFF_CA-07.md) §17; also CA-04 to CA-06 |
| `institute-admin.spec.ts` | 2 of 2 passed, 2026-12-01 (changed since) | CA-07 §17; first run in [CA-04](../../docs/SESSION_HANDOFF_CA-04.md) §8.3 |
| `classroom.spec.ts` | 4 of 4 passed on a re-run, after an intermittent failure, 2026-12-01 | CA-07 §17; first run in [CA-05](../../docs/SESSION_HANDOFF_CA-05.md) §10 |
| `student-experience.spec.ts` | 3 of 3 passed, 2026-12-01 (changed since) | CA-07 §17; first run in [CA-06](../../docs/SESSION_HANDOFF_CA-06.md) §11.2 |
| `placement-recruitment.spec.ts` | 2 of 2 passed, twice, 2026-12-01 | CA-07 §17 |
| `recruiter-invite-and-offers.spec.ts` | 10 of 10 passed with a mocked backend, 2026-12-01 (changed since) | CA-07 §17 |
| `career-intelligence.spec.ts` | 4 of 4 passed, plus 1 outage test, with an offline text generator instead of a real AI provider, 2026-12-01 (changed since) | [CA-08](../../docs/SESSION_HANDOFF_CA-08.md) §18 |
| `mock-interview.spec.ts` | 9 of 9 passed on `7006e97`, 2026-12-02. The AI was a stub and the camera was simulated; no real AI, microphone or device was tested | [CA-09](../../docs/SESSION_HANDOFF_CA-09.md) §13.11; earlier runs §7, §13.8 |
| `oversight.spec.ts` | 9 of 9 passed, twice, 2026-12-02 | [CA-10](../../docs/SESSION_HANDOFF_CA-10.md) §11 |
| `landing`, `ui-remediation-batch1`, `ui-remediation-batch2`, `resume-file`, `csrf-browser`, `real-integration`, `demo-capture` | **No run found in the repository's documents** | Not verified |

"Changed since" means the spec file itself was edited after that run. The
application code has changed since every run listed here.

## Targets

No deployment URL is built in. Defaults are local:

- `FRONTEND_URL` - default `http://localhost:3000`
- `API_URL` - default `http://localhost:8000`

Use `localhost` for both (not `127.0.0.1`): auth cookies are `SameSite=Lax`.
Only point these at another environment if you own it and intend to test it.

## Credentials

There are no default accounts or passwords. Create fresh test accounts (for
example with `backend/scripts/seed_demo.py` and your own `DEMO_SEED_PASSWORD`)
and supply them through the environment:

```powershell
$env:SMOKE_PASSWORD      = "<the password you chose>"
$env:SMOKE_ADMIN_EMAIL   = "admin@demo.example.com"
$env:SMOKE_TEACHER_EMAIL = "teacher@demo.example.com"
$env:SMOKE_TPO_EMAIL     = "tpo@demo.example.com"
$env:SMOKE_STUDENT_EMAIL = "aarav@demo.example.com"
npx playwright test e2e/smoke.spec.ts
```

Never commit real values; keep them in your shell or an untracked env file.

## Known gaps (to verify before relying on these)

- `smoke.spec.ts` logs in via cookies. That worked in the recorded runs above;
  the recruiter role is not covered by them.
- `demo-capture.spec.ts` still injects a localStorage token, which the current
  cookie-based frontend no longer reads; it probably needs the same change.
- `@playwright/test` is in `package.json`, but the browser itself must be
  installed separately (`npx playwright install chromium`, a download).
