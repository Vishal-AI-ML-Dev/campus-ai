# CampusAI — Architecture

**Written:** 2026-12-25, from the code at `13b5378`. It describes how the system is built, not how far each feature has been tested.

| For | Read |
|---|---|
| Features, routes, roles, flags and tests per module | [MODULES.md](MODULES.md) |
| Tables, migrations, roles and row-level security | [DATABASE.md](DATABASE.md) |
| Current status and open issues | [PROJECT_STATE.md](PROJECT_STATE.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |
| Release and recovery procedure | [deploy/README.md](../deploy/README.md) |

## How statements are labelled

| Label | Meaning |
|---|---|
| **REPO** | VERIFIED FROM REPOSITORY: read in the code, migrations or configuration |
| **STAGING** | USER-CONFIRMED STAGING EVIDENCE: seen by the owner or shown in output the owner supplied. "Signed-out check" marks read-only requests sent on 2026-12-24 without signing in |
| **TEST** | AUTOMATED TEST COVERAGE: tests exist in the repository. Results are in [PROJECT_STATE.md](PROJECT_STATE.md#recorded-test-evidence) |
| **NOT VERIFIED** | Nobody has confirmed it |
| **INFERRED** | A conclusion drawn from other facts, not observed directly |

A label on a heading or table applies to everything under it, unless a line says otherwise.

## 1. System overview

**REPO**, except the hosting names, which come from the recorded staging setup.

```mermaid
flowchart LR
    B[Browser]
    subgraph V[Vercel]
        F["Next.js frontend<br/>+ /v1 proxy"]
    end
    subgraph R[Render]
        A["Backend API<br/>FastAPI"]
        W["AI worker<br/>FastAPI + LangGraph"]
    end
    subgraph S[Supabase]
        P[("PostgreSQL<br/>row-level security")]
        O[("Storage bucket")]
    end
    Q[("Qdrant")]
    L["LLM provider<br/>Groq or Gemini"]
    J["Job worker<br/>RQ"]
    D[("Redis<br/>optional")]

    B -->|pages, /v1 calls| F
    F -->|"/v1 + gate header"| A
    B -->|"signed upload / download"| O
    A --> P
    A -->|sign URLs, some uploads| O
    A -->|X-Worker-Token| W
    W --> Q
    W --> L
    A -.->|cache, limits, jobs| D
    D -.-> J
    J -.-> P
    J -.-> W
```

Dotted lines exist only when `REDIS_URL` is set. On staging Redis is disabled (**STAGING**, 2026-12-25), so there is no job worker.

| Part | Directory | Responsibility | Does not do |
|---|---|---|---|
| Frontend | `frontend/` | Pages, navigation per role, session refresh, direct file transfer to Storage | Decide access. Its role map is a convenience; the API checks again |
| Backend API | `backend/` | Sign-in, permissions, tenancy, business rules, all database writes, AI limits and usage ledger | Call an LLM directly |
| AI worker | `ai-worker/` | Prompts, LLM calls, embeddings, vector search | Touch PostgreSQL. It has no database connection |
| Job worker | `backend/worker.py` | Runs queued jobs with the backend's code | Serve requests |
| Code runner | `code-runner/` | Isolated code execution (Docker + gVisor) | **Not connected to anything** |

The backend is a single application (a modular monolith), not a set of services.

## 2. Technology and entry points

**REPO**

| Part | Main technology | Entry point |
|---|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4 | `frontend/src/app/`, `frontend/src/proxy.ts`, `frontend/next.config.ts` |
| Backend | FastAPI, SQLAlchemy 2, Alembic, psycopg | `backend/main.py` |
| Job worker | Redis Queue (RQ) | `backend/worker.py`; queue code in `backend/jobs.py` |
| AI worker | FastAPI, LangChain, LangGraph, fastembed | `ai-worker/main.py` |

### Source map

| Path | Contents |
|---|---|
| `backend/app/routers/` | 46 router modules: HTTP routes, role checks |
| `backend/app/services/` | Business rules used by the routers |
| `backend/app/models/` | SQLAlchemy tables, one file per area |
| `backend/app/core/` | Settings, database session, security, CSRF, rate limits, quotas, cache, staging gate |
| `backend/app/observability/` | Logs, metrics, alerts, readiness, error format |
| `backend/ai_client.py`, `backend/career_client.py` | The only callers of the AI worker (mock interview calls go through `mock_interview_ai.py` and the shared client) |
| `backend/storage.py` | Supabase Storage calls |
| `backend/alembic/versions/` | Migrations |
| `ai-worker/mentor.py`, `resume.py`, `scoring.py`, `career.py`, `face.py`, `interview/` | AI features |
| `ai-worker/rag.py`, `career_kb.py` | Vector search |
| `frontend/src/app/dashboard/<feature>/page.tsx` | One page per feature |
| `frontend/src/components/<feature>/` | Panels and API helpers |
| `frontend/src/lib/` | `api.ts` (API client), `auth.tsx` (session, menu), `routeAccess.ts` (roles per page) |
| `packages/campus_obs/` | Source of the shared observability files; copied by `scripts/sync_observability.py` |
| `deploy/` | Self-hosted production template and the release runbook |

## 3. Request flow

**REPO**

1. A page calls `frontend/src/lib/api.ts`. It adds the prefix `/v1`, sends cookies, and turns errors into readable messages.
2. The base address comes from `NEXT_PUBLIC_API_BASE_URL`, fixed when the frontend is built. If it is empty, calls go to
   the frontend's own address.
3. In that case `frontend/src/proxy.ts` forwards `/v1/*` to the backend and adds the staging-gate header. It works only when
   the server variables `STAGING_API_ORIGIN` and `STAGING_GATE_TOKEN` are both set; otherwise it does nothing.
4. The backend runs its middleware, outermost first:

   | Order | Middleware | Purpose |
   |---|---|---|
   | 1 | CORS | Only the origins in `CORS_ORIGINS` (local origins are added outside production) |
   | 2 | Security headers | On every response, including refusals |
   | 3 | Staging gate | Only if `STAGING_GATE_TOKEN` is set: 403 without the header. `GET /health` is exempt |
   | 4 | CSRF | Unsafe methods must come from an allowed origin |
   | 5 | Metrics | Not in production, unless `METRICS_TOKEN` is valid |
   | 6 | Request log | One JSON line per request, with a request ID |

5. The router checks sign-in, role and feature flag; a service applies the rules; the database applies row-level security.
6. Errors use one JSON format with a request ID, which also appears in the logs.

### API routing

- Every router is mounted twice: at `/v1/...` (use this) and at the old unversioned path (deprecated). Together the routers define
  516 operations, before this doubling.
- New routers are added once, to `FEATURE_ROUTERS` in `backend/main.py`.
- Routes outside the routers: `/`, `/version`, `/health` (process is alive), `/health/ready` (database reachable and migrated).
- `/docs`, `/openapi.json` and `/db-check` exist only outside production.
- Most feature routers answer 404 when their flag is off or the institute is not listed. The exact rule per module is in [MODULES.md](MODULES.md).
- Lists return 50 rows by default and at most 200, with the total in `X-Total-Count` where the route supports it.

**TEST:** `test_versioning`, `test_csrf`, `test_staging_gate`, `test_security_headers`, `test_error_handler`, `test_role_route_matrix`.

## 4. Authentication and sessions

**REPO**

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as Backend
    participant P as PostgreSQL
    B->>A: POST /v1/auth/login (e-mail, password)
    A->>P: Find user, check password, user and institute active
    A->>P: Lock the user row, save a hashed refresh token
    A-->>B: Two httpOnly cookies
    B->>A: API call with the access cookie
    A->>P: Check user, session version, logout, institute
    A->>P: Set the tenant for this transaction
    A-->>B: Data
    Note over B,A: On 401 the client refreshes once, then repeats the call
    B->>A: POST /v1/auth/refresh
    A->>P: Consume the old refresh token, save a new one
    A-->>B: New cookies
```

| Topic | Rule |
|---|---|
| Access token | Signed JWT, 1 day by default. Sent as a cookie or as a Bearer header |
| Refresh token | Random value, 30 days, single use. Only its SHA-256 hash is stored. Reusing an old one ends that whole session |
| Logout | Ends the session's refresh tokens, and its access token stops working too |
| Password change or admin reset | Raises the user's session version, so every earlier access token fails. Both need `PASSWORD_MANAGEMENT_ENABLED` |
| Deactivated institute | No new sign-ins; open sessions end after 30 minutes (`TENANT_ACTIVE_ENFORCEMENT_ENABLED`, on by default) |
| New student sign-up | The account is inactive until an admin of that institute approves it |
| Staff and recruiters | Created by an admin or through an invitation. Invitation tokens are stored only as hashes |
| Roles | `student`, `teacher`, `tpo`, `admin`, `recruiter`. A CampusAI operator is a separate record, not a sixth role |
| CSRF | A write that carries an auth cookie must prove its origin |
| Limits | Per IP address on login, sign-up and other public routes. No account lockout |

**TEST:** `test_auth`, `test_auth_refresh`, `test_password_management`, `test_password_session_race`, `test_tenant_active_ca01`,
`test_student_approval`; on Postgres `test_auth_session`, `test_password_session_lock_pg`.
**STAGING:** login and logout work (2026-12-24). Everything else in this table is **NOT VERIFIED** on staging.

## 5. Tenancy

**REPO.** One database serves all institutes. An institute is a row in `tenants`. Two layers keep data apart:

1. **Application:** queries filter by the signed-in user's `tenant_id`. An object of another institute is normally answered with 404.
2. **Database:** row-level security compares each row with `app.current_tenant_id`, which the backend sets at the start of every
   transaction.

Details and exceptions: [DATABASE.md](DATABASE.md#5-institute-isolation). Files and vectors have their own checks (sections 6 and 7).

## 6. AI and document search

**REPO**

```mermaid
flowchart TD
    U[Student request] --> C{Consent recorded?}
    C -->|no| X[Refused]
    C -->|yes| G{"Kill switch, limits,<br/>circuit breaker"}
    G -->|refused| Y[429 or 503]
    G -->|allowed| W[AI worker]
    W --> V[("Qdrant search")]
    V --> M[LLM]
    W --> M
    M --> K[Backend checks and stores the answer]
    K --> N[Usage ledger, without content]
```

### Common rules

- Consent (`AI_CONSENT_REQUIRED`, on by default) covers the mentor, résumé, ATS and evidence scoring. Mock interviews have
  their own consent for each session.
- Every AI call passes `ai_governance`. The kill switches always apply. Limits, concurrency and the ledger apply when
  `AI_GOVERNANCE_ENABLED` is on; a production backend refuses to start without it.
- The backend proves its identity to the worker with `X-Worker-Token`. In production the worker refuses to start with a weak token.
- One provider is active at a time (`LLM_PROVIDER`: `groq` by default, or `gemini`). There is no automatic fallback.
- AI scores are advisory. A teacher decides whether a skill or project is verified.

### Two separate knowledge bases

| | General career advice | Institute documents |
|---|---|---|
| Used by | The original mentor (`/mentor`) | Career Intelligence (`/career`), flag off by default |
| Content | A fixed list in `ai-worker/kb.py` | Files uploaded by an admin or TPO |
| Collection | `career_kb` | `campus_career_kb__<model>__<dimension>` |
| Tenant filter | None: the content is the same for everyone | Required on every write, search and delete |
| Embeddings | Local fastembed model `all-MiniLM-L6-v2`. No text goes to an external embedding service | Same |

**Original mentor:** verified skills and projects, attendance and grade average are sent with the question. LangGraph runs two steps:
retrieve, then generate. The answer is streamed, and the conversation is stored in PostgreSQL.

**Institute documents:** upload → text extraction in the web process → passages saved in PostgreSQL → a background job
sends them to the worker → vectors in Qdrant. For a question, the worker returns matching passages, the model answers from
them, and `career_verify.py` removes citations that the passages do not support. This reduces invented statements; it does not
eliminate them.

**Face attendance** would use a third collection, `student_faces`. The worker refuses to start in production with `FACE_ENABLED=true`.

**TEST:** `test_ai_governance`, `test_ai_circuit`, `test_mentor_memory`, `test_career_*`; worker `test_career_kb`, `test_interview_*`.
**STAGING:** `career_kb` exists with 11 points and refuses requests without a key; the other two collections do not exist (2026-12-25).
**NOT VERIFIED:** AI answers on the current staging build.

## 7. Files

**REPO.** There are two ways to store a file.

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as Backend
    participant S as Supabase Storage
    B->>A: POST /v1/files/sign-upload (name, kind, size)
    A->>S: Ask for a one-time upload address
    A-->>B: Address and path
    B->>S: PUT file
    B->>A: Save the path in a record
    B->>A: POST /v1/files/sign-download (path)
    A->>A: Is the path in a record this user may read?
    A->>S: Ask for a temporary address
    A-->>B: Address, 10 minutes by default
    B->>S: GET file
```

| | Direct upload | Upload through the API |
|---|---|---|
| Used for | Certificates, proofs, résumés, study material | Classroom attachments, institute AI documents (both behind flags) |
| Size limit | 25 MB **as declared by the client**. Only the bucket's own limit is a real barrier | 10 MB, checked on the received file |
| Type check | File extension per kind | Checked by the server |

- Path format: `{institute}/{kind}/{uploader}/{random}-{name}`. The institute number in the path is not enough for access: a record in
  the user's institute must contain that exact path, and the user must be allowed to read that record. Otherwise the answer is 403.
- The backend uses Supabase's service key, which bypasses Storage policies. So the bucket must be private.
- Without the `SUPABASE_*` settings, the file routes answer 503 and the rest of the application works.
- The browser may contact Storage only if its address was listed in `CSP_CONNECT_SRC_EXTRA` when the frontend was built.
- CSV imports and face images are sent to the API and are not kept in Storage.

**TEST:** `test_files`, `test_classroom`, `test_policies_5r`, `test_policies_5s`; `test_classroom_storage_live` is opt-in.
**NOT VERIFIED on staging:** bucket name, privacy and size limit. The check of 2026-12-25 failed for the name entered.

## 8. Background jobs and Redis

**REPO**

| Job | Started by | Without Redis |
|---|---|---|
| Score a skill or project | A student adds a claim | Runs in the web process; lost if it restarts |
| Index an institute document | Upload, retry, re-index | Same; a stuck document can be retried by hand after 15 minutes |
| Repeat a failed write to the AI usage ledger | `ai_usage.py`; the first attempt is always direct | Not queued |

With Redis, jobs go to the queue `campus-ai` and `backend/worker.py` runs them, with up to 3 retries and a 10-minute limit. If Redis cannot be
reached when a job is added, the job runs in the web process instead.

Redis also holds a short cache and shared rate-limit counters. Without it, counters are kept per process and reset on restart.
**There is no scheduler**: nothing runs at a fixed time. Expiry is applied when somebody opens the data.

**TEST:** `test_jobs_queue`, `test_rate_limit`; the Postgres CI job includes the Redis queue path.
**NOT VERIFIED:** the job worker on a hosted Linux system.

## 9. Local, staging and production

| | Local (`docker-compose.yml`) | Staging | Production template (`deploy/compose.prod.yml`) |
|---|---|---|---|
| Basis | **REPO** | **STAGING** and recorded checks | **REPO**; never run against a hosted database |
| Frontend | Container, port 3000 | Vercel | Container |
| Backend | Container, port 8000 | Render, free plan | Container |
| AI worker | Container, port 7860 | Render, public address protected by its token | Container, no published port |
| Database | Postgres 16 | Supabase PostgreSQL 17 | External |
| Database role | **Superuser: row-level security is not applied** | `app_user` | A restricted role is required |
| Redis and job worker | Yes | No | Job worker included; Redis external |
| Qdrant | Container | Hosted, needs a key | External, address required |
| `/v1` proxy and gate | Off; the browser calls port 8000 | On | Off by default |
| `ENVIRONMENT` | `development` | `production` | `production` |
| Migrations | By hand | By hand, by the owner | Separate `migrate` job |

- With `ENVIRONMENT=production` the backend refuses to start with weak secrets, without AI governance and its limits, or with
  a database role that bypasses row-level security.
- Vercel deploys every push to `main`. Whether Render also does is **NOT VERIFIED**.
- Migrations never run at startup. Code that goes live first can break login, as on 2026-12-24.
- Free Render services sleep when idle, so the first request can be slow.
- **No production environment is recorded.** Staging is usable, but CampusAI is not production-ready.

**STAGING:** the backend ran commit `b4684dc` with migrations `current` (2026-12-25). In the signed-out check, 16 public pages loaded, and
167 of 170 protected GET routes answered 401.

## 10. Observability

**REPO**

- JSON request logs with request IDs. Sentry is active only with `SENTRY_DSN`. Interview calls are kept out of Langfuse and other AI tracing.
- The AI usage ledger records counts, timing and outcome, never prompts or answers.
- Alerts can go to a webhook. There is no e-mail provider.
- `/health/ready` reports the state of the database, migrations, Redis, queue and AI switches. It does **not** contact the AI worker.

## 11. Open technical questions

| Question | How to settle it |
|---|---|
| Which feature flags are on in staging? | Owner reads the setting names and values on the hosts |
| Does Render deploy automatically from `main`? | Owner checks the Render service setting |
| How many proxies add to `X-Forwarded-For` (`TRUSTED_PROXY_HOPS`)? | Measure on the host. A wrong value weakens the per-IP limits |
| Is the Storage bucket private, with a size limit? | Run the bucket check with the correct name |
| Does staging's frontend allow the Storage address in its security policy? | Try one signed-in upload |
| Which commit does Vercel serve? | Owner checks the deployment |
| Are Vercel branch builds public? | Owner checks deployment protection |

The older design of the interview engine: [AI_INTERVIEW_ARCHITECTURE.md](mock-interview/AI_INTERVIEW_ARCHITECTURE.md).
