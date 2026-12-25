# CampusAI — Frontend

The web interface of CampusAI: public pages, sign-in, and one dashboard per role (student, teacher, TPO, admin, recruiter).
Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4.

**Before you change code:** this Next.js version differs from older ones. Read `AGENTS.md` in this folder (`next dev` creates it if it is
missing) and the guides in `node_modules/next/dist/docs/`. Project rules are in [CLAUDE.md](../CLAUDE.md).

## Run it locally

You need Node.js (CI uses version 24) and a running backend on port 8000; see [local setup](../README.md#8-local-setup-migrations--tests).

```bash
npm ci
npm run dev        # http://localhost:3000
```

- Use `localhost`, not `127.0.0.1`, for both frontend and backend. Otherwise the browser does not send the sign-in cookies.
- The backend address is `NEXT_PUBLIC_API_BASE_URL`; without it, `http://localhost:8000` is used.
- `NEXT_PUBLIC_…` values are fixed when the app is built and visible to every visitor. Never put a secret in one.

## Commands

| Command | Purpose |
|---|---|
| `npm run dev` | Development server |
| `npx tsc --noEmit` | Type check |
| `npm run lint` | ESLint |
| `npm run test:unit` | Unit tests (Node's test runner, `tests/unit/`) |
| `node --test tests/unit/classroom.test.mjs` | One unit test file |
| `npm run build` | Production build |
| `npm run start` | Serve the production build |
| `npx playwright test e2e/smoke.spec.ts` | One browser test. It needs the full local stack and test accounts; not part of CI. See [e2e/README.md](e2e/README.md) |

CI runs the type check, lint, unit tests and build. `npm run demo:capture` takes screenshots for documentation.

## Where things are

| Path | Content |
|---|---|
| `src/app/` | Public pages; `src/app/dashboard/<feature>/page.tsx` for signed-in pages |
| `src/components/<feature>/` | Panels and API helpers of a feature |
| `src/components/ui/states.tsx` | Shared loading, empty and error states |
| `src/lib/api.ts` | API client: cookies, `/v1` prefix, one refresh and retry after a 401 |
| `src/lib/auth.tsx` | Session and navigation per role |
| `src/lib/routeAccess.ts` | Which roles may open each dashboard page |
| `src/proxy.ts` | Forwards `/v1/*` to the backend where the server settings for it are present |
| `next.config.ts` | Build settings and security headers |

## Rules

- **Every new dashboard page needs an entry in `src/lib/routeAccess.ts`.** Without it the page is refused and a unit test fails.
- That map only helps the user. The backend checks every permission again.
- A feature behind a flag needs the backend flag and its `NEXT_PUBLIC_…` build flag. Changing a build flag needs a new build.
- Vercel deploys every push to `main`. Do not push there without the owner's approval.

## More

| Topic | Document |
|---|---|
| Request and sign-in flow, proxy, files | [ARCHITECTURE.md](../docs/ARCHITECTURE.md) |
| Pages, roles and flags of each feature | [MODULES.md](../docs/MODULES.md) |
| Security controls | [SECURITY.md](../docs/SECURITY.md) |
| Current status | [PROJECT_STATE.md](../docs/PROJECT_STATE.md) |
| Release procedure | [deploy/README.md](../deploy/README.md) |
