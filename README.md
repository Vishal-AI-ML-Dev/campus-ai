<div align="center">

# Campus AI

**One multi-tenant campus and placement platform with governed AI career tools, including an AI Mock Interview.**

One deployment serves many institutes, with each institute's data isolated inside PostgreSQL by Row-Level Security. FastAPI backend, separate FastAPI AI service (LangGraph mentor, RAG over Qdrant, résumé/ATS, evidence scoring, mock-interview engine), Next.js frontend, automated tests and a public free-tier staging demo.

[![Live Demo](https://img.shields.io/badge/Live_Demo-Public_staging-6D28D9?style=flat-square)](https://campus-ai-staging.vercel.app)
![Status](https://img.shields.io/badge/status-on_staging_%C2%B7_not_production--ready-F59E0B?style=flat-square)
![CI](https://img.shields.io/badge/CI-10_of_10_jobs_passed_(b4684dc,_2026--12--24)-22C55E?style=flat-square)
![License](https://img.shields.io/badge/license-not_yet_chosen-lightgrey?style=flat-square)

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-009688?style=flat-square)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=nextdotjs&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-RLS-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-DC244C?style=flat-square&logo=qdrant&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)

</div>

> **Status (2026-12-25): on staging and usable, NOT production-ready.** The
> code through Milestone 2 is merged to `main` (`b4684dc`). The staging backend
> runs that commit, and its database migrations are current. Login and logout
> were confirmed there. Many signed-in workflows, isolation between two
> institutes on the hosted system, file storage and live AI are **not yet
> verified** on staging. Current status:
> [`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md).

> **Reviewer TL;DR:** Five role dashboards (student, teacher, TPO, admin,
> recruiter) in one multi-tenant app. Tenant isolation is enforced **by
> PostgreSQL RLS** under a `NOBYPASSRLS` runtime role. A separate stateless AI
> service runs a **LangGraph `retrieve → generate` mentor** over a Qdrant
> knowledge base (it only sees a student's **teacher-verified** profile),
> résumé/ATS, evidence scoring and an **AI Mock Interview** engine. **Every AI
> path checks the kill switches**. Shared quotas, usage ledger, request limits
> and token caps apply when `AI_GOVERNANCE_ENABLED=true`, which **production
> startup requires**. All of this sits under a **₹0/month, free-tier-only** AI
> policy. New features ship
> behind flags that default **off**; three safety gates default **on**: institute
> deactivation, AI consent and the AI circuit breaker.

---

## Table of Contents

1. [Product Overview](#1-product-overview)
2. [System Design](#2-system-design)
3. [Engineering Decisions](#3-engineering-decisions)
4. [Feature Status](#4-feature-status)
5. [Verified Test Evidence](#5-verified-test-evidence)
6. [Live Staging Demo](#6-live-staging-demo)
7. [Limitations, Disabled Features & Open Work](#7-limitations-disabled-features--open-work)
8. [Local Setup, Migrations & Tests](#8-local-setup-migrations--tests)
9. [Deployment](#9-deployment)
10. [Repository Layout & Further Documentation](#10-repository-layout--further-documentation)

---

## 1. Product Overview

**User problem.** Campuses run on disconnected tools: one for attendance,
another for placements, spreadsheets for verifying student skills, and little
in the way of personal career guidance or interview practice. Institutes also
need their data kept strictly apart when they share one platform.

**Why a general chatbot alone is insufficient.** It has no access to a
student's real record, and it will confidently describe skills or projects the
student never had. For career advice, a confident wrong answer is worse than no
answer.

**The approach.** CampusAI is **one codebase and one product**. The AI Mock
Interview was built *into* the existing platform: it uses the same users, roles,
tenants, database, AI worker and AI governance. It is not a separate service. Four rules apply:

- **Retrieval (RAG):** mentor answers draw on a curated career knowledge base
  in a vector database, not only on the model's training data.
- **A verified-data boundary:** the mentor receives only skills and projects a
  teacher has **verified**. Unverified claims never enter the model's context.
- **Database-level tenancy:** every tenant-scoped query runs under PostgreSQL
  RLS, so a missing `WHERE tenant_id = …` cannot leak another institute's rows.
- **Governed AI:** every AI path (mentor, mentor streaming, résumé, ATS, proof
  scoring, mock interview, coding review, company profiles) calls
  `backend/app/services/ai_governance.py`. The kill switches are always
  checked. The shared quotas, usage ledger, request limits and token caps
  apply only when `AI_GOVERNANCE_ENABLED=true`. That flag is off in code but
  required for a production start.

### Roles and workflows

The five roles are defined in `backend/app/models/enums.py`.

| Role | Main workflows |
|---|---|
| **Student** | Timetable, assignments, attendance, study hub, doubts, leave/OD, ECA, skill/project claims with evidence, AI mentor, résumé builder + ATS, placement drives/applications/offers, internships, AI Mock Interview *(flagged)* |
| **Teacher** | Assignments, gradebook, attendance, study materials, doubts, **verifying** student skills and projects, faculty placement campaigns *(flagged)* |
| **TPO** | Placement drives, applications, offers, internships, placement analytics, recruiter invites; Placement Hub, campaigns, filtered analytics and CSV export *(flagged)*; interview company profiles *(flagged)* |
| **Admin** | Institute setup *(full version flagged)*, departments, users and roles, bulk CSV import, invitations, audit log, analytics; AI Mock Interview operations console and company profiles *(flagged; admin edits, TPO can view)* |
| **Recruiter** | Invited access to candidates and offers for their institute |

*(flagged)* = behind a feature flag that defaults **off** (Section 4).

A **CampusAI operator** is separate from these roles. Operators review institute
applications *(flagged)* and read website messages. They can be created only
with a server script that uses the database owner role.

---

## 2. System Design

### High-Level Architecture

```mermaid
flowchart LR
    U([User]) --> FE["Frontend — Next.js 16"]
    FE -->|"same-origin /v1 proxy<br/>+ server-side gate header"| API["Backend — FastAPI<br/>auth, RBAC, CSRF, tenancy"]
    API --> PG[("PostgreSQL<br/>RLS per tenant")]
    API --> ST[("Object storage — Supabase<br/>private, signed URLs")]
    API --> GOV{{"ai_governance<br/>quotas · kill switch · circuit · ledger"}}
    GOV -->|"httpx + X-Worker-Token<br/>timeout + retry"| AIW["AI service — FastAPI (stateless)"]
    API --> JOB{{"jobs.py enqueue()"}}
    JOB -->|"REDIS_URL set"| RQ["Redis + RQ worker"]
    JOB -.->|"no Redis"| BG["in-process task"]
    AIW --> MEN["LangGraph mentor"]
    AIW --> RES["Résumé / ATS"]
    AIW --> SCO["Evidence scoring"]
    AIW --> INT["Mock interview engine<br/>(text/voice/video, review-only coding, company)"]
    MEN --> QD[("Qdrant — career_kb")]
    MEN --> LLM["LLM — Groq (default) or Gemini<br/>free tier, no paid fallback"]
    RES --> LLM
    SCO --> LLM
    INT --> LLM
    style GOV fill:#6D28D9,color:#fff
```

| Layer | Implementation |
|---|---|
| **Frontend** | `frontend/` Next.js 16 / React 19 / TypeScript. Pages in `src/app/dashboard/<feature>/page.tsx`, panels and API helpers in `src/components/<feature>/`. Same-origin `/v1` proxy in `src/proxy.ts`. Feature build flags `NEXT_PUBLIC_*`, all default off |
| **Backend** | `backend/` FastAPI, SQLAlchemy 2, Alembic. 46 router modules in `backend/app/routers/`, registered once in `FEATURE_ROUTERS` (`backend/main.py`) and mounted at `/v1` plus deprecated unversioned aliases. Tenant routers use `Depends(apply_tenant_guc)` |
| **AI service** | `ai-worker/` FastAPI + LangChain/LangGraph; one provider factory `ai-worker/llm.py`; interview engine in `ai-worker/interview/`. **Stateless**: only the backend calls it (`X-Worker-Token`, via `backend/ai_client.py`); the backend owns all persistence |
| **Database** | PostgreSQL with RLS: tenant tables carry `tenant_id` + `ENABLE/FORCE ROW LEVEL SECURITY` + a `tenant_isolation` policy on `app.current_tenant_id`; runtime role `app_user` is `NOBYPASSRLS` (production refuses a bypassing role). Models also run on SQLite for the offline test suite |
| **Auth** | JWT access + rotating single-use refresh tokens (stored as SHA-256 digests; reuse revokes the family) in `httpOnly` cookies or Bearer; bcrypt; CSRF origin check on every unsafe method; staging gate token |
| **Jobs** | `backend/jobs.py`: RQ on Redis when `REDIS_URL` is set (`backend/worker.py`), else in-process `BackgroundTasks` (lost on restart) |
| **Observability** | JSON logs with request IDs, Prometheus `/metrics` (token-protected; 404 in production without `METRICS_TOKEN`), Sentry with privacy scrubbing, `/health` + `/health/ready`. Interview LLM calls never reach Langfuse/LangSmith/Sentry AI integrations. `observability.py`/`errors.py`/`metrics.py` are synced from `packages/campus_obs/` |

The backend owns identity, tenancy and stored data. If the AI service or the
LLM is unavailable, AI features return errors and the rest of the platform keeps
working.

### Mentor Request Flow

```mermaid
flowchart TD
    Q["POST /v1/mentor/chat/stream"] --> AUTH["httpOnly cookie auth + CSRF"]
    AUTH --> TEN["set tenant for RLS<br/>(set_config, transaction-scoped)"]
    TEN --> BRK["read-only circuit-breaker check"]
    BRK --> PROF["build VERIFIED-ONLY profile<br/>_build_verified_profile"]
    PROF --> HIST["load recent turns, store user message"]
    HIST --> GOV["ai_governance → ai_client → AI service"]
    GOV --> G{{"LangGraph: START → retrieve → generate → END"}}
    G --> R["retrieve: top-3 chunks from Qdrant"]
    R --> GEN["generate: LLM call with profile + chunks"]
    GEN --> SSE["tokens streamed back (SSE)"]
    SSE --> SAVE["reply stored on a fresh<br/>tenant-scoped session"]
    style G fill:#6D28D9,color:#fff
```

The prompt asks the model to label sources (`[source: verified profile]`,
`[source: career knowledge]`). That labelling is **requested in the prompt, not
machine-enforced**.

### RAG Architecture

| Stage | Implementation | Boundary / trade-off |
|---|---|---|
| **Content** | Curated career knowledge base (`ai-worker/kb.py`, versioned) | Small, hand-written corpus. Institute documents are indexed only by the flagged AI career intelligence module, in a separate collection |
| **Indexing** | Re-indexed only when `KB_VERSION` changes | Document-level chunks, not token windows |
| **Embeddings** | fastembed `all-MiniLM-L6-v2` (ONNX, 384 dimensions) inside the AI service | No external embedding API |
| **Vector store** | Qdrant collection `career_kb`, cosine similarity | Required for the mentor |
| **Retrieval** | Top 3 chunks per question | No reranking, hybrid search or query rewriting |

This table describes the default mentor. The flagged AI career intelligence
module adds document upload, institute-scoped search and citation checks
([CA-08 record](docs/SESSION_HANDOFF_CA-08.md)). Its retrieval was evaluated only
on a small synthetic dataset; there is no systematic hallucination benchmark.

### AI Governance (shared by every AI path)

- **Consent:** mentor, résumé, ATS and evidence scoring need the student's
  recorded, revocable consent (`AI_CONSENT_REQUIRED`, on by default). Interviews
  ask for their own consent per session.

- **Kill switches, always checked:** `AI_KILL_SWITCH` and per-feature
  `AI_DISABLED_FEATURES` are checked on every AI path, even when governance is
  off. By default nothing is killed.
- **Governance layer, only when `AI_GOVERNANCE_ENABLED=true`:** shared
  platform daily request/token caps (`AI_PLATFORM_DAILY_REQUEST_MAX`,
  `…_TOKEN_MAX`), institute/user request limits, provider-quota cooldown, the
  concurrency limit and the usage ledger (migration `f3a5c7e9b1d2`). With the
  flag **off** (the code default) none of these apply. The flag is **required
  in production**: a production backend refuses to start without it and its
  caps.
- **Circuit breaker** `AI_CIRCUIT_ENABLED` is on by default (approved exception)
  and stays inert while the mock interview is off. Its refusals do not consume
  AI budget.
- **Worker limits:** `LLM_TIMEOUT_SECONDS` and `LLM_MAX_RETRIES` are required in
  production.
- **Budget policy:** **₹0/month**, free tiers only, no paid fallback, no automatic
  billing. `AI_PRICE_TABLE` is empty by design ("cost not configured"), so prices
  are never invented.

### Skill Verification and Background Jobs

```mermaid
flowchart LR
    S["Student submits skill + evidence"] --> DB[("claim saved: pending")]
    DB --> E{{"enqueue scoring job"}}
    E --> AI["AI service scores evidence<br/>(advisory score)"]
    AI --> DB
    DB --> T["Teacher reviews and decides<br/>verified / rejected"]
    T --> M["Only verified items reach the mentor"]
```

With Redis, jobs go to an RQ queue with retries and a separate worker process.
Without Redis, they run in the API process and are **lost** if it restarts
mid-job. The claim then stays `pending`; the teacher's decision is unaffected.

### Tenant Isolation & Security

- **RLS:** each request sets `app.current_tenant_id` with `set_config(..., true)`.
  A SQLAlchemy `after_begin` listener (`_reapply_tenant_guc` in
  `backend/app/core/db.py`) re-applies it on every transaction, so pooled
  connections never run without it. Objects outside the caller's tenant or
  ownership return **404**.
- **Roles:** the app connects as a `NOSUPERUSER NOBYPASSRLS` role; only one-off
  migrations use the owner role. In production the API refuses to start with a
  superuser or `BYPASSRLS` role, a weak `SECRET_KEY`, a missing worker token or
  missing AI-governance settings.
- **Hardening:** RBAC on feature routes, security headers and CSP, `/docs`
  `/openapi.json` closed in production, constant-time worker-token check,
  non-root containers.
- **Uploads:** files sent to the backend are size-checked in
  `backend/uploads.py`: CSV import is limited to **2 MB** and images (face
  enrolment, class photo) to **8 MB**. Résumé and other files go **directly to
  storage through signed upload URLs** (`backend/app/routers/files.py`). Those
  have an extension allow-list, and the API refuses a declared size over **25 MB**.
  Only the storage bucket's own limit can enforce the real size, and that limit is
  **not verified** on staging.
- **Known gap (staging schema, read-only check, November 2026):** 8 of 39
  tables there lacked forced RLS; for those, isolation depends on application
  filtering. Tables added since follow the RLS template. The hosted check has not
  been repeated since the December migrations.

There has been **no independent external audit or penetration test**.

---

## 3. Engineering Decisions

<details open>
<summary><b>Why a separate AI service?</b></summary>

**Need:** model and embedding work is heavy, has cold starts and needs different dependencies from a CRUD API.<br>
**Approach:** a second, stateless FastAPI app (`ai-worker/`) called over httpx with a shared token, explicit timeouts and retries.<br>
**Trade-off:** an extra network hop and a secret to manage, in exchange for dependency isolation and a clean failure boundary.
</details>

<details>
<summary><b>Why build the Mock Interview into the platform instead of a separate product?</b></summary>

**Need:** interview practice must use the same students, institutes, permissions and AI budget as everything else.<br>
**Approach:** new tenant tables with RLS, new routers under `/v1/mock-interview`, an interview engine in the existing worker, and the shared governance layer, all behind default-off flags.<br>
**Trade-off:** a larger single codebase; every interview feature must respect platform-wide rules (tenancy, governance, privacy).
</details>

<details>
<summary><b>Why RLS in one shared database instead of app-level filtering?</b></summary>

**Need:** institute isolation must be guaranteed, not left to every query remembering a `WHERE` clause.<br>
**Approach:** RLS policies keyed on a transaction-scoped setting, a `NOBYPASSRLS` runtime role, and a listener that re-applies the tenant on every transaction.<br>
**Trade-off:** RLS plus connection pooling has sharp edges, and all tenants share one database.
</details>

<details>
<summary><b>Why is the coding round review-only?</b></summary>

**Need:** running untrusted student code safely requires a hardened sandbox host.<br>
**Approach:** the coding round offers an editor plus AI *review* (hints, explanation turns, feedback, never a score) and executes **nothing**. A standalone gVisor runner (`code-runner/`) exists but is **not connected** to the backend. Hidden tests and reference solutions live in a separate private repository.<br>
**Trade-off:** no automated correctness checking until security gates G2–G5 pass.
</details>

<details>
<summary><b>Why only teacher-verified data in the mentor's context?</b></summary>

**Need:** the mentor must not "confirm" skills a student merely claimed.<br>
**Approach:** `_build_verified_profile` selects only `verified` skills and projects.<br>
**Trade-off:** the mentor knows less about new students until a teacher reviews their claims.
</details>

<details>
<summary><b>Why a same-origin <code>/v1</code> proxy with a gate header?</b></summary>

**Need:** first-party auth cookies, and a backend that only answers the frontend on free hosting without private networking.<br>
**Approach:** the frontend's server-side proxy forwards `/v1/*` and adds a secret header visitors cannot set; the backend rejects requests without it.<br>
**Trade-off:** the frontend host must hold that secret.
</details>

---

## 4. Feature Status

**Active** = works without a flag. **Off by default** = built, with automated
tests, behind a flag that defaults off. **Disabled** = deliberately not
available. "Built" does not mean proven on staging: which flags are on there is
not verified. What is and is not confirmed:
[`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md).

Backend flags ending in `_ENABLED` usually have a matching `…_TENANT_IDS`
allow-list and a frontend build flag `NEXT_PUBLIC_…`. An empty allow-list means
**no institutes** are enabled, with one exception:

> **Exception: `AI_MOCK_INTERVIEW_TENANT_IDS`.** When mock interviews are enabled
> (`AI_MOCK_INTERVIEW_ENABLED`), an empty list makes the feature available to
> **all institutes**. Preserve this exception when configuring or changing feature
> flags: to limit mock interviews to some institutes, fill in the list before
> switching the feature on.

### Campus management

| Feature | Flag | Status |
|---|---|---|
| Academics, departments, timetable, calendar, announcements, assignments, gradebook, attendance, study materials, doubts, ECA, leave/OD, internships, notifications, users, audit, analytics | none | Active |
| Bulk CSV user import, invitations (hashed tokens), student self-registration with admin approval | none | Active |
| Deactivated institute: no new sign-ins, open sessions end after 30 minutes | `TENANT_ACTIVE_ENFORCEMENT_ENABLED` | **On by default** (safety gate) |
| Password change, admin reset, forced first change, 12-character minimum | `PASSWORD_MANAGEMENT_ENABLED` | Off by default ([CA-03](docs/SESSION_HANDOFF_CA-03.md)) |
| Institute administration: profile corrections, years and terms, batches, faculty mapping, promotion, reports and exports | `INSTITUTE_ADMIN_ENABLED` (no allow-list) | Off by default ([CA-04](docs/SESSION_HANDOFF_CA-04.md)) |
| Teaching and classroom: assigned sections, attendance correction, deadlines, attachments, grade protection, result publication | `TEACHING_CLASSROOM_ENABLED` | Off by default ([CA-05](docs/SESSION_HANDOFF_CA-05.md)) |
| Student experience: academic progress, reminders in the app, portfolio, résumé PDF, data export | `STUDENT_EXPERIENCE_ENABLED` | Off by default ([CA-06](docs/SESSION_HANDOFF_CA-06.md)) |
| Oversight: read-only HOD and principal dashboards, reports, exports, audit search, quotas | `ANALYTICS_COMMUNICATION_ENABLED` | Off by default ([CA-10](docs/SESSION_HANDOFF_CA-10.md)) |
| Reviewed onboarding: institutes apply, a CampusAI operator decides | `INSTITUTE_REVIEW_ENABLED` (no allow-list, no build flag) | Off by default; public signup stays open until it is on ([Milestone 2](docs/MILESTONE_2_RELEASE.md)) |
| Smart Timetable: a substitute teacher for one lecture on one date | `SMART_TIMETABLE_ENABLED` | Off by default ([Milestone 2](docs/MILESTONE_2_RELEASE.md)) |
| Face attendance | worker `FACE_ENABLED` | **Disabled.** Access control and institute separation have automated tests; face recognition itself (real model, real photos) is not verified |

### AI career tools

| Feature | Flag | Status |
|---|---|---|
| AI mentor, résumé builder, ATS score, skill/project evidence scoring (advisory; the teacher decides) | `AI_CONSENT_REQUIRED` (on by default) | Active; consent needed; governed |
| AI career intelligence: institute documents, grounded mentor with citations, readiness, roadmaps, structured résumé | `AI_CAREER_INTELLIGENCE_ENABLED`; worker `CAREER_INTELLIGENCE_ENABLED` | Off by default. Groq tried locally on synthetic data; staging and Gemini not verified ([CA-08](docs/SESSION_HANDOFF_CA-08.md)) |

### AI Mock Interview

| Feature | Flag(s) | Status |
|---|---|---|
| Text HR + technical interview, evaluation report, history | backend `AI_MOCK_INTERVIEW_ENABLED` + `AI_MOCK_INTERVIEW_TENANT_IDS`; worker `MOCK_INTERVIEW_ENABLED`; frontend `NEXT_PUBLIC_MOCK_INTERVIEW_ENABLED` | Off by default; never run against a live AI provider |
| Voice interview (browser Web Speech; no server audio) | `AI_MOCK_INTERVIEW_VOICE_ENABLED` | Off by default; real devices not tested |
| Video interview (browser-only camera preview; no recording, upload or storage) | `AI_MOCK_INTERVIEW_VIDEO_ENABLED` + `…_VIDEO_TENANT_IDS`; `NEXT_PUBLIC_MOCK_INTERVIEW_VIDEO_ENABLED` | Off by default; real devices not tested |
| Coding round, **review-only** (AI hints and feedback, never a score; **no code executed**) | `AI_MOCK_INTERVIEW_CODING_ENABLED` + `…_CODING_TENANT_IDS`, `AI_MOCK_INTERVIEW_CODING_AI_ENABLED`; worker `MOCK_INTERVIEW_CODING_ENABLED`; `NEXT_PUBLIC_MOCK_INTERVIEW_CODING_ENABLED` | Off by default; all 24 problems are drafts awaiting human review |
| Company interview profiles | `AI_MOCK_INTERVIEW_COMPANY_ENABLED`; worker `MOCK_INTERVIEW_COMPANY_ENABLED` | Off by default |
| Operations console, quotas, usage ledger, alerts | `AI_MOCK_INTERVIEW_OPS_ENABLED`; `NEXT_PUBLIC_MOCK_INTERVIEW_OPS_ENABLED` | Off by default |
| Student code execution (`code-runner/`, Docker + gVisor) | none (not connected) | **Disabled**; security gates G2–G5 not passed |

### Placement and recruiter workflows

| Feature | Flag | Status |
|---|---|---|
| Placement drives, applications, offers, recruiter invites and views, placement analytics | none | Active |
| Placement Hub: bulk actions, withdrawal, academic import, faculty campaigns, dashboards, audited export | `PLACEMENT_MANAGEMENT_ENABLED` | Off by default. [Comparison with the existing drives](docs/MILESTONE_2_RELEASE.md#placement-existing-drives-or-placement-hub) |
| Recruitment: verified companies, interview rounds, offers with expiry, placement records, read-only HOD and principal reports | `PLACEMENT_RECRUITMENT_ENABLED` (needs the Hub) | Off by default ([CA-07](docs/SESSION_HANDOFF_CA-07.md)) |

### Platform operations

| Feature | Flag | Status |
|---|---|---|
| AI governance on every AI path | `AI_GOVERNANCE_ENABLED` (+ platform caps) | Off in code; **required in production** |
| Kill switch / per-feature disable | `AI_KILL_SWITCH`, `AI_DISABLED_FEATURES` | Default: nothing killed |
| Content-free client error reports | `CLIENT_ERROR_REPORTING_ENABLED`, `NEXT_PUBLIC_CLIENT_ERROR_REPORTING_ENABLED` | Off by default |
| Database + Storage backup and restore scripts | n/a (`scripts/backup/`) | Local drill only; hosted recovery [unverified](docs/mock-interview/runbooks/backup-restore.md) |

Not implemented: e-mail or SMS delivery, a scheduler, enterprise integrations,
true multimodal AI.

---

## 5. Verified Test Evidence

> Each row is a **separate run**; do not add the counts together. None of these
> runs used a live AI provider.

| Check | Result | Date / code | Limits |
|---|---|---|---|
| GitHub Actions CI | **10 of 10 jobs passed**: backend, frontend, AI worker, Postgres RLS + API, Compose policy, image builds, dependency audit, secret scan, sandbox scope, sandbox suite | 2026-12-24, `b4684dc` | The dependency audit only reports. Browser tests are not in CI |
| Full backend suite (SQLite, offline) | **1,326 passed, 0 failed** | 2026-12-23, local, Milestone 2 code | Before the 2026-12-24 observability fix |
| Frontend | 422 unit tests passed; types clean; 0 lint errors | 2026-12-23, local | Same |
| Migration rehearsal | 12 migrations on a restored staging copy; no existing row changed | 2026-12-24, local | Not a hosted test |
| Backup restore | Two staging backups restored with no differences | 2026-12-24, local | One-off tools; not a repository procedure |
| Load, failure and backup drills | Passed with synthetic data and a **stand-in AI worker** | 2026-11-25, local, older code | Simulation only |

**Not tested:** live AI on the current staging build, real devices and screen
readers, e-mail alerts, load on hosted services. Evidence per phase is in the
`docs/SESSION_HANDOFF_CA-*.md` files. The November results that used to be
listed here are in the
[release handoff](docs/CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md).

### Repository facts (counted 2026-12-25)

| Metric | Value |
|---|---|
| Backend router modules | 46 (`backend/app/routers/*.py`, excluding `__init__.py`) |
| Alembic migrations | **74** revisions, single head **`a7c9e1f3b5d8`** |
| Career knowledge base | Curated, versioned (`ai-worker/kb.py`) |

No production load, latency-percentile, cost or answer-quality figures are claimed.

---

## 6. Live Staging Demo

**URL:** <https://campus-ai-staging.vercel.app>. This is public staging on free
plans with **synthetic data only**. Do not enter real or personal data.

The first request after a quiet period can be slow, because the free backend
sleeps. If login answers 429, wait a minute and try once more.

**Checked on the current build (2026-12-24 and 2026-12-25)**

- Confirmed by the project owner: login and logout work; the backend reports
  commit `b4684dc` with migrations current.
- Checked without signing in: public pages load; protected routes refuse unsigned
  requests; direct backend calls without the gate header get **403**.
- Staging runs with `ENVIRONMENT=production`, so API docs, the OpenAPI schema and
  open `/metrics` are not served and cookies are `Secure`.

**Not verified on the current build:** signed-in pages beyond login, each role's
workflow, isolation between two institutes, file upload and storage, AI features,
and which feature flags are on.

<details>
<summary>History: checks on the older build (November 2026)</summary>

Frontend and proxy, login with a seeded synthetic account, one skill claim scored
and left `pending`, one mentor question (only verified items named), one résumé
version and one PDF upload via a signed URL, private storage and tampered-link
refusal, access checks (403/401/404), face routes returning **503** (disabled).
The AI service returned **401** without its token on every route except `/` and
`/health`. The first mentor answer after an idle wake took about **49 s** (backend
timeout 60 s). Not repeated since.
</details>

---

## 7. Limitations, Disabled Features & Open Work

The full, current list is in [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) and the
priorities are in [`docs/ROADMAP.md`](docs/ROADMAP.md). The main points:

**Blocking a pilot or public launch**

- No privacy notice, terms of use or institute data agreement.
- AI provider terms and free-tier limits not confirmed; AI features not checked
  live on staging.
- No scheduled backup or approved destination; restoring into a new hosted
  project is unverified.
- Dependency advisories (including `python-jose`/`ecdsa`) await review.
- No pilot institute or acceptance criteria.

**Deliberately disabled**

- **Student code execution:** no code is executed anywhere.
- **Face recognition:** `FACE_ENABLED=false`. Face embeddings are biometric data
  and would need consent, retention rules and legal review.
- **New feature flags** default off; enabling one for an institute is an owner
  decision.

**Limits of the free hosting**

- Services sleep when idle; Render has answered 429 at its edge.
- Without Redis, jobs run in the web process and are lost on restart. The
  concurrency limit, replay cache and rate limits are per process.
- Mentor streaming counts requests only, not tokens.

**Public signup** stays open unless `INSTITUTE_REVIEW_ENABLED` is on. It has not
been tested for public use on staging. Student self-registration needs admin
approval.

**Uploads:** CSV import (2 MB) and images (8 MB) are limited on the server. For
signed-URL uploads the API refuses a declared size over 25 MB, but only the
bucket's own limit enforces it, and that is not verified. A signed download link
stays valid until it expires (default 10 minutes, at most 24 hours), even if the
file is deleted in the meantime.

**Other:** 24-hour access tokens (sign-out ends them early); `ENVIRONMENT`
defaults to `development`, so deployments must set it; no license has been chosen
yet (default copyright applies).

---

## 8. Local Setup, Migrations & Tests

> ⚠️ **The root `docker-compose.yml` is for local development only.** It uses
> throwaway, publicly visible credentials, connects to Postgres as the
> superuser (so **RLS is not enforced** there), sets
> `ENVIRONMENT=development`, and binds ports to `127.0.0.1`. Never deploy it;
> see `deploy/` for the hardened template.

### Prerequisites

- Docker with Compose v2
- For running services outside Docker: Python 3.13 with
  [uv](https://docs.astral.sh/uv/), and Node.js
- Optional: a free-tier Groq or Gemini API key for AI features (the stack starts
  without one; AI calls fail). Under the ₹0 policy, never configure a paid key or
  billing.

### Environment configuration (templates only)

Copy a template and fill in **your own** values. Never commit real `.env` files
or paste their values into issues or logs.

| Template | For |
|---|---|
| `.env.example` | Root Compose stack (local development) |
| `backend/.env.example` | Backend run outside Docker |
| `ai-worker/env.example` | AI service |
| `frontend/demo.env.example` | Frontend demo settings |
| `deploy/prod.env.example` | Production key list (names only; checked by `deploy/check_compose_prod.py`) |

Leave feature flags (Section 4) at their defaults unless you are deliberately
testing a feature locally.

### Run locally

```bash
cp .env.example .env        # optional: add your own free-tier GROQ_API_KEY or GOOGLE_API_KEY
docker compose up --build
```

- Frontend: <http://localhost:3000>
- API docs: <http://localhost:8000/docs> (development only)

Demo data: `backend/scripts/seed_demo.py` needs your own `DEMO_SEED_PASSWORD`
(at least 12 characters) and has no built-in accounts; see
`backend/scripts/README.md`.

### Database migrations

The API does **not** run migrations on startup. The current chain has 74
revisions with a single head, `a7c9e1f3b5d8`. Migrations are **additive only**.

```bash
# Local development database (throwaway) only:
docker compose run --rm backend alembic upgrade head
```

Run Alembic only against a throwaway local database. Hosted migrations need
explicit authorization, run **before** the code is deployed, and follow
[`deploy/README.md`](deploy/README.md). Never downgrade a hosted database.

### Running tests

```bash
# Backend — full offline suite (SQLite throwaway DB, AI calls stubbed; about 7 minutes when last recorded).
# All runs share %TEMP%\campus_ai_test.db: never run two backend pytest processes at once.
cd backend && uv sync --frozen && uv run pytest
#   (Windows venv equivalent: .venv/Scripts/python -m pytest)

# AI service. Without a disposable Qdrant server, exclude the two Qdrant-server test files:
cd ai-worker && uv run pytest --ignore=tests/test_face_qdrant_server.py --ignore=tests/test_face_tenant_filter.py

# Frontend
cd frontend && npm ci && npx tsc --noEmit && npm run lint && npm run test:unit && npm run build

# PostgreSQL API + RLS suites: disposable Postgres cluster ONLY
#   scripts/ci/pg_suite_setup.sh, then backend/tests_pg_api/ and the RLS test files
#   with RLS_TEST_DATABASE_URL set to the app-role URL of that disposable database.
```

| Suite | Location | In CI workflow? |
|---|---|---|
| Backend unit/API (offline) | `backend/tests/` | Yes (`backend` job) |
| Backup tools | `scripts/backup/` | Yes |
| Observability sync check | `scripts/sync_observability.py --check` | Yes |
| Frontend typecheck, lint, unit, build | `frontend/` | Yes (`frontend` job) |
| AI service (with a Qdrant service container) | `ai-worker/tests/` | Yes (`ai-worker` job) |
| PostgreSQL API + RLS suites | `backend/tests_pg_api/`, `backend/tests/test_*rls_postgres.py` (6 files) | Yes (`backend-postgres` job) |
| Playwright E2E | `frontend/e2e/` | No (needs a running stack and test accounts) |

CI runs on pull requests and on pushes to the branches listed in
`.github/workflows/ci.yml`; other branches are not checked until a pull request
is open. Last recorded result: Section 5.

---

## 9. Deployment

Staging uses Vercel (frontend), Render (backend and AI service), Supabase
(Postgres and file storage) and Qdrant Cloud. The **backend** runs `b4684dc`
(owner-confirmed, 2026-12-25). Which commit the Vercel frontend and the AI service
serve is **not verified**. There is no production environment. The Compose template in `deploy/` has not been used for a deployment.

**The only current release and recovery procedure is
[`deploy/README.md`](deploy/README.md).** Every step needs explicit owner
authorization. In short:

1. Set new mandatory settings first. Production mode refuses to start without
   `AI_GOVERNANCE_ENABLED` and its platform caps (backend) and
   `LLM_TIMEOUT_SECONDS` and `LLM_MAX_RETRIES` (worker).
2. Back up, and prove that the backup restores.
3. Run the migrations and verify them.
4. **Only then** deploy the code. `/health/ready` must answer 200; 503 with
   `migrations: behind` means step 3 was missed. On 2026-12-24 the code went first
   and login failed until the migrations had run.
5. Smoke-test, then turn features on per institute after their gates pass.

If something fails, fix forward or redeploy the previous code. **Never downgrade a
hosted database.**

**Vercel deploys every push to `main`.** Nothing is pushed to `main` without
explicit owner approval.

---

## 10. Repository Layout & Further Documentation

```
frontend/             Next.js app (src/app/dashboard/*: role dashboards; src/proxy.ts: /v1 proxy)
backend/              FastAPI API (app/routers, models, services, core), Alembic migrations, tests, tests_pg_api, scripts
ai-worker/            AI service (mentor + RAG, résumé/ATS, scoring, face, interview/ engine), tests
code-runner/          Standalone Docker + gVisor runner (NOT connected to the backend)
packages/campus_obs/  Canonical observability modules synced into backend and ai-worker
deploy/               Production Compose template, env key template, policy checker
scripts/              Backup/restore, CI Postgres setup, load harness, ops verification, observability sync
docs/                 Status, issues, roadmap, phase records, Mock Interview specs and runbooks
.github/workflows/    CI workflow
docker-compose.yml    Local development stack (development only)
```

### Documentation index

**Start here**

| Document | Purpose |
|---|---|
| [`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md) | Current status: completed, partially verified, pending, blocked |
| [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md) | Open, unverified and resolved issues |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Next priorities, phases and their scope |
| [`CLAUDE.md`](CLAUDE.md) | Rules, commands and conventions for working in this repository |

**Architecture and reference**

| Document | Purpose |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System parts, request and sign-in flow, AI, files, jobs, local and deployed setup |
| [`docs/MODULES.md`](docs/MODULES.md) | Every module: pages, code, tables, roles, flags, tests, staging status, limits |
| [`docs/DATABASE.md`](docs/DATABASE.md) | Tables, migrations, database roles, institute isolation, backup limits |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Security controls, how each is proven, known gaps, incident principles |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Decision register: what was decided, why, and the evidence |

**Release and operations**

| Document | Purpose |
|---|---|
| [`deploy/README.md`](deploy/README.md) | The current release, migration and recovery procedure; staging facts and database roles |
| [`docs/MILESTONE_2_RELEASE.md`](docs/MILESTONE_2_RELEASE.md) | Milestone 2 settings, staging outcome, open decisions, staging check script |
| [`docs/mock-interview/runbooks/`](docs/mock-interview/runbooks/README.md) | Runbooks, including [backup and restore](docs/mock-interview/runbooks/backup-restore.md), [AI governance](docs/mock-interview/runbooks/ai-governance.md), alerts and incidents |

**Modules and components**

| Document | Purpose |
|---|---|
| Phase records: [CA-01](docs/SESSION_HANDOFF_CA-01.md), [CA-03](docs/SESSION_HANDOFF_CA-03.md), [CA-04](docs/SESSION_HANDOFF_CA-04.md), [CA-05](docs/SESSION_HANDOFF_CA-05.md), [CA-06](docs/SESSION_HANDOFF_CA-06.md), [CA-07](docs/SESSION_HANDOFF_CA-07.md), [CA-08](docs/SESSION_HANDOFF_CA-08.md), [CA-09](docs/SESSION_HANDOFF_CA-09.md), [CA-10](docs/SESSION_HANDOFF_CA-10.md) | How each module was built, decided and tested |
| Mock Interview: [architecture](docs/mock-interview/AI_INTERVIEW_ARCHITECTURE.md), [API](docs/mock-interview/API.md), [plan](docs/mock-interview/IMPLEMENTATION_PLAN.md), [specs](docs/mock-interview/specs/) | Design and contracts of the interview module |
| [`ai-worker/README.md`](ai-worker/README.md), [`backend/scripts/README.md`](backend/scripts/README.md), [`code-runner/README.md`](code-runner/README.md), [`frontend/e2e/README.md`](frontend/e2e/README.md), [`packages/campus_obs/README.md`](packages/campus_obs/README.md) | Component notes (some are older than this page) |

**History:** [release handoff of 2026-11-25](docs/CAMPUSAI_UNIFIED_RELEASE_HANDOFF.md) (owner
decisions, blockers, gates) and the
[Mock Interview state document](docs/mock-interview/PROJECT_STATE.md).

---

<div align="center">

**Author: Vishal Shivhare** · GenAI / Backend Engineer

[![GitHub](https://img.shields.io/badge/GitHub-Vishal--AI--ML--Dev-181717?style=flat-square&logo=github&logoColor=white)](https://github.com/Vishal-AI-ML-Dev)

No license has been chosen yet; default copyright applies.

</div>
