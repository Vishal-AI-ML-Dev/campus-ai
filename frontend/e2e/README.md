# Campus AI frontend end-to-end specs (Playwright)

> Status: these specs were carried over / restored during the Phase 3 security
> cleanup and have **not been run** in this repository yet. Nothing here is a
> claim that the UI works.

| Spec | Purpose |
| --- | --- |
| `smoke.spec.ts` | Logs in as each role and opens every dashboard page, recording HTTP 4xx/5xx, uncaught JS errors, `console.error` and error-boundary text. |
| `demo-capture.spec.ts` | Captures screenshots for documentation. Configured through `DEMO_*` variables (see `../demo.env.example`). |
| `student-experience.spec.ts` | CA-06 student hub workflows A-N on a local stack (backend `STUDENT_EXPERIENCE_ENABLED` + `TEACHING_CLASSROOM_ENABLED` with the institutes listed, frontend built with `NEXT_PUBLIC_STUDENT_EXPERIENCE_ENABLED=true`); synthetic accounts from `E2E_*` variables listed in the spec header. |
| `placement-recruitment.spec.ts` | CA-07 workflows on a local stack (backend `PLACEMENT_MANAGEMENT_*` + `PLACEMENT_RECRUITMENT_*` with institute A listed and institute B not listed; frontend built with `NEXT_PUBLIC_PLACEMENT_MANAGEMENT_ENABLED=true` and `NEXT_PUBLIC_PLACEMENT_RECRUITMENT_ENABLED=true`); `E2E_*` accounts listed in the spec header. In Git Bash set `MSYS_NO_PATHCONV=1` (or leave `NEXT_PUBLIC_API_PREFIX` unset) when building, otherwise `/v1` is rewritten to a Windows path. |
| `mock-interview.spec.ts` | CA-09 AI Mock Interview workflows (M5 per-session AI-processing consent step: shown unticked before every start, decline = no AI call proven by the stub's `GET /__stats` counter, consent → start; text interview → report → history, cancel, early end + late-abandon guard, provider outage + retry, isolation/roles; optional `E2E_VIDEO=1` fake-camera video run) on a local stack: backend `AI_MOCK_INTERVIEW_ENABLED=true`, `AI_MOCK_INTERVIEW_TENANT_IDS=1`, `AI_WORKER_URL` = the deterministic stub `scripts/e2e/stub_interview_worker.py` (no LLM, nothing paid); frontend built with `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` (needed for the CSP `connect-src`) and `NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED=true`. Accounts from `backend/scripts/seed_ca08_e2e.py` on a fresh DB. On Windows use `127.0.0.1` (not `localhost`) in the backend `DATABASE_URL` for a Docker Postgres. A full run creates 8 interviews for student A (limit 10 per day): one full run per fresh seed. |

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

- `smoke.spec.ts` now logs in via cookies instead of the old localStorage
  token. That change is untested.
- `demo-capture.spec.ts` still injects a localStorage token, which the current
  cookie-based frontend no longer reads; it probably needs the same change.
- `@playwright/test` is not listed in `package.json`; adding it (and its
  lockfile entry) is deferred to the dependency-pinning review.
