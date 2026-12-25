# Session Handoff — CA-08 — AI Career Intelligence & RAG Engineering

**Official name:** CA-08 — AI Career Intelligence & RAG Engineering (previous ID: Phase 17).
**Status:** CLOSED — Owner Accepted with Documented Limitations (2026-12-01; §20). Owner approved the start of CA-08 on 2026-12-01.
Flags default **off**; no institute enabled. Local commits only: no push, no PR, no merge, no deployment.

> Do not silently continue into CA-09 (or CA-01/CA-02) from a CA-08 session.

## 1. Git and worktree
| Item | Value |
|---|---|
| Worktree | `<worktrees-dir>\Campus_Ai-ca-08` (`git worktree add -b feature/ca-08-ai-career-intelligence <worktrees-dir>/Campus_Ai-ca-08 4bbc8eb` — historical example; supply your own local path) |
| Branch | `feature/ca-08-ai-career-intelligence` (no upstream) |
| Base | `4bbc8eb` "docs(ca-07): close placement recruitment phase" = HEAD of `feature/ca-07-placement-recruitment` (verified; the CA-07 worktree is clean at the same commit) |
| Venvs | `backend/.venv` and `ai-worker/.venv` created in this worktree with `uv sync --frozen` |
| Other worktrees | `<repo-root>`, `<worktrees-dir>\Campus_Ai-tenant-hardening`, `<worktrees-dir>\Campus_Ai-mock-interview`, `<worktrees-dir>\Campus_Ai-ca-04…07` — not modified |

## 2. Gap analysis (read-only inspection of `4bbc8eb`)
| Area | Existing before CA-08 | Gap closed by CA-08 |
|---|---|---|
| AI mentor | `/mentor/chat`, `/mentor/chat/stream`, saved conversations (`mentor_conversations` / `mentor_messages`, RLS), verified-profile context, governed calls | Consent, institute knowledge base with citations, grounding labels, post-generation citation validation, profile context only with consent |
| Knowledge base | Worker `kb.py`: 11 hard-coded paragraphs in Qdrant collection `career_kb`, **no tenant**, re-created on version change | Institute-scoped documents (upload, extract, chunk, embed, index, retry, reprocess, delete) in a **separate** collection with mandatory `tenant_id` filters. `career_kb` is not touched |
| Résumé | `/resume/generate` (LLM Markdown snapshots in `resumes`), CA-06 PDF from the verified portfolio | Structured, editable builder with sections, ordering, templates, versions, AI phrasing suggestions with a factual-claim check and student confirmation, PDF export |
| ATS | `/resume/ats-score` — LLM-only score, not explainable, not stored | Deterministic, documented scoring with visible dimensions; optional labelled AI advice; private history; placement-drive JDs as input |
| Proof score | `ai_score` per skill/project claim (LLM confidence that the proof looks real) | Per-skill evidence assessment (verified / unverified / inferred), confidence, history, no ranking |
| Roadmap, skill gap, readiness | none | Configurable goal catalogue + custom goals, skill gap, editable roadmap, transparent readiness indicators |
| Consent | none for AI (KNOWN_ISSUES M8) | Recorded, revocable, versioned consent; AI features refuse without it |

## 3. Design decisions (taken under the owner's delegation; listed for owner review)
| # | Decision |
|---|---|
| D1 | Flags: backend `AI_CAREER_INTELLIGENCE_ENABLED` + `AI_CAREER_INTELLIGENCE_TENANT_IDS` (empty = no institute); worker `CAREER_INTELLIGENCE_ENABLED` (mounts `/career/*`); frontend build `NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED`. All default off. Off = every `/career` route is a 404 and every existing route behaves exactly as before. |
| D2 | Reuse, not duplication: student data comes from the existing skills / projects / internships / ECA / CA-06 profile / results / CA-07 drives; conversations reuse `mentor_conversations` / `mentor_messages`; citations and grounding are stored in a new side table keyed by message id. All LLM calls go through the existing governed path (`ai_governance`, usage ledger, circuit breaker) under the existing feature names `mentor`, `resume`, `ats` (so caps and kill switches apply unchanged). |
| D3 | Embeddings run **locally in the AI worker** with fastembed (`sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions, the model the existing KB already uses): no embedding API key, no per-call cost, document text never leaves CampusAI for embedding. Provider is configurable (`CAREER_EMBED_PROVIDER` = `fastembed` or `hash`; `hash` is a deterministic test embedder refused in production). |
| D4 | Qdrant: one collection per embedding model and dimension, `campus_career_kb__<model-slug>__<dim>` (never mixed dimensions). Every point carries `tenant_id`, `document_id`, `chunk_id`, `chunk_index`, `page`, `section`, `title`, `category`, `processing_version`, `embed_model`. Payload indexes on `tenant_id` and `document_id`. Search, upsert and delete always apply a `tenant_id` filter supplied by the backend from the authenticated user (never from the browser); hits whose payload tenant differs are dropped again (defence in depth). The existing `career_kb` and face collections are never modified. |
| D5 | Extraction and chunking run in the backend at upload (bounded: size cap, page cap, text cap, zip-bomb guard); chunks are stored in `career_knowledge_chunks` (they are needed for citations and for re-indexing after a model change without a re-upload). The slow part — embedding + indexing — runs as a background job (`jobs.enqueue`: Redis/RQ when configured, else in-process). Original files are kept in private Supabase Storage only when storage is configured; otherwise not retained (re-extraction needs a re-upload). |
| D6 | Supported formats: PDF (new dependency `pypdf`, pure Python, BSD), DOCX and PPTX (standard-library zip + XML, with entry-count / size limits), TXT and Markdown. Everything else is refused by extension **and** content sniffing. |
| D7 | Consent (`career_ai_consents`, one row per student, versioned notice): `ai_processing` (questions and text may be sent to the configured external LLM provider) and `profile_context` (the student's own profile records may be included). Without `ai_processing`, AI generation is refused (403 `consent_required`); deterministic tools (proof score, skill gap, readiness, roadmap, ATS deterministic score, résumé editing/PDF) work without consent because no data leaves CampusAI. With CA-08 on for an institute, the legacy `/mentor/chat*`, `/resume/generate` and `/resume/ats-score` routes also require consent (closes M8 for enabled institutes; unchanged while off). |
| D8 | RAG answers: backend retrieves (tenant from the session), drops hits under `CAREER_RAG_MIN_SCORE`, sends at most `CAREER_RAG_TOP_K` numbered passages; the model must cite `[S1]`…; the backend keeps only citations that refer to passages it sent, builds citation objects from stored metadata, and labels each answer `grounded`, `general` (no relevant passage — answer labelled general guidance) or `insufficient`. Retrieved text is wrapped as untrusted data; instruction-like content is neutralised; secrets/system prompt never enter the prompt. |
| D9 | Scores are deterministic and explained (method version stored with each result): ATS = weighted dimensions shown to the student; Proof score = per-skill evidence levels, never an overall ranking, not visible to staff; Readiness = indicators met / not met, no single employability number. CA-07 eligibility stays authoritative; nothing in CA-08 blocks or ranks students. |
| D10 | Knowledge management: institute `admin` and `tpo` only (teachers, students and recruiters 403). Students never see raw chunks beyond cited snippets and never get document files. |

| D11 | (Added during implementation) Generation never retries after the worker answered with an error (a 5xx may already have cost an LLM call); it retries once only when the worker could not be reached — same rule as the governed path. |
| D12 | (Added during implementation) A résumé item keeps a "verified" / "self-reported" label only while its text still equals the underlying record; any edit turns it into "written by you". |
| D13 | (Added during implementation) `CAREER_TEST_LLM=extractive` is an offline, deterministic test generator (quotes the best passage) used for browser workflows without provider credentials; the worker refuses to start in production with it (or with the `hash` embedder). |

## 4. Module status
Vocabulary as in earlier phases: VERIFIED = implemented + automated tests (+ Postgres / real Qdrant / browser where listed);
IMPLEMENTED = built and unit/API-tested, but a dependency could not be exercised; DEFERRED = not built.

| Module | Status | What exists (CA-08 on for the institute) |
|---|---|---|
| A AI Career Mentor | **VERIFIED (offline generator) + live Groq `openai/gpt-oss-120b` end-to-end (local, synthetic; §17)** | Ask, continue, list, open, delete conversations (own only; other students / institutes 404, staff 403); consent required; profile context only with its own consent and without names, e-mails, phones, URLs or ids; RAG passages + citations; grounding label (`grounded` / `general` / `insufficient`); notes for guarantees, unsupported figures and unverified skill claims; history replay (last 10 turns); provider outage → 503 with nothing saved. Browser: grounded answer with clickable citation + snippet, honest unanswerable answer, outage message. Real Groq verified locally on 2 synthetic questions (§17); Gemini not run |
| B Document ingestion & knowledge management | **VERIFIED** | Admin/TPO upload (PDF, DOCX, PPTX, TXT, MD; extension + content sniffing; size, page, character, zip-entry and XML-DTD limits); metadata, status `uploaded → processing → indexed` / `failed` (with a user-safe reason); retry (failed or stuck > 15 min), re-index, re-index all, delete (vectors first; nothing deleted if the vector store is down); filters (status, category, title/file search) with pagination; preview of first passages; staff retrieval check; audit log for upload / failure / retry / re-index / delete. Browser: upload → indexed, isolation |
| C Chunking & embeddings | **VERIFIED** | Configurable size/overlap (`CAREER_CHUNK_SIZE` 1200 / `CAREER_CHUNK_OVERLAP` 200 characters), never across a page or section, provenance (page / slide, section heading), duplicate passages dropped, idempotent re-index (`processing_version`), local fastembed `sentence-transformers/all-MiniLM-L6-v2` (384 dims); test embedder `hash` |
| D Qdrant integration | **VERIFIED (real Qdrant 1.18.3 server + in-process engine)** | Collection per model+dimension `campus_career_kb__sentence-transformers-all-minilm-l6-v2__384`, payload indexes `tenant_id`, `document_id`, filtered search/delete, dimension check, health/status, connection failure handling. Existing `career_kb` and face collections untouched (tested) |
| E RAG pipeline | **VERIFIED** | Auth → consent → institute from session → search (tenant filter in worker) → threshold `CAREER_RAG_MIN_SCORE` 0.35, `CAREER_RAG_TOP_K` 5 → chunk text loaded from tenant-filtered tables, only current versions of `indexed` documents → injection redaction → context cap 7 000 chars → generation → citation validation → annotation stored → content-free usage row (governance on) |
| F Hallucination & quality controls | **VERIFIED (deterministic parts)** | Citations limited to passages actually sent (invented `[S7]` removed + flagged); grounding labels; guarantee / salary-figure / unverified-skill checks; retrieval evaluation (§10). Real-model faithfulness not measured (R1) |
| G Résumé builder | **VERIFIED** | Create from own records (verified only, or with self-reported items labelled), edit, reorder sections/entries, show/hide, 3 templates, versions (duplicate, ≤ 20), optimistic concurrency, server-side label integrity (D12, forged / foreign / edited labels downgraded), AI wording help (consent; never auto-saved; new numbers / skills / names / links / award words listed and must be confirmed; unconfirmed AI items excluded from PDF and ATS), preview, PDF (DejaVu; `Cache-Control: no-store`, never a public URL). Browser: create, AI suggestion applied, preview, PDF download |
| H ATS analyzer | **VERIFIED** | Résumé draft or pasted text vs pasted JD or an open placement drive of the own institute; 6 weighted dimensions (required skills 40, keywords 15, projects 15, experience 10, education 10, structure 10), matched / missing skills, keyword suggestions, project relevance, recommendations phrased "only if you genuinely have it"; repeatable (tested); labelled "CampusAI match estimate (not an employer ATS score)"; optional labelled AI advice (consent) that never changes the score; private history with delete |
| I Proof Score | **VERIFIED** | Per skill: evidence items (verified claim 3 pts, verified project/internship listing the skill 2, verified mention only 1 = inferred, unverified 0.5), score = points/6×100 (cap 100), strength and confidence (high ≥ 2 verified sources), suggestions, methodology and limits shown, history only when evidence changed; never visible to staff (403), never a ranking |
| J Roadmap | **VERIFIED** | 9 CampusAI reference goals (labelled as general guidance) + custom goals with own target skills; milestones (foundations, core, build proof, optional broaden, prepare to apply), estimates labelled, no external course promised; mark done, own tasks, remove own tasks, revise from latest evidence (keeps done + own tasks), archive / reactivate, one active roadmap, optimistic concurrency |
| K Readiness & skill gap | **VERIFIED** | Gap: evidenced / claimed / not recorded per core & supporting skill; readiness: 7 indicators (core skills, relevant verified projects, experience, résumé, job alignment, learning progress, portfolio) as met / partly / not yet / not recorded, with evidence and next step; "x of 7 indicators met", no single score; limitations shown; CA-07 eligibility untouched |
| L Provider & model management | **IMPLEMENTED** | Reuses the worker's provider factory (Groq / Gemini, timeouts/retries from `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES`), governance (kill switches `mentor`/`resume`/`ats`, caps, circuit breaker, ledger, `AI_PRICE_TABLE` cost), usage tokens reported by the worker; provider **fallback** between Groq and Gemini is **not** implemented (not claimed); real provider calls not exercised (R1) |
| M Governance, consent, retention | **VERIFIED** | Versioned notice (`2026-12-01`), consent `ai_processing` + `profile_context`, revocation, re-consent on notice change, audit rows, enforcement on CA-08 and (CA-08 on) legacy mentor/résumé/ATS routes, own-data deletion (`ai_history` / `everything`), no prompts or document text in logs (checked in worker log), CA-08 LLM calls not traced to Langfuse |
| N Background processing | **VERIFIED (in-process) / Redis path IMPLEMENTED** | `jobs.enqueue` (RQ when `REDIS_URL`, else in-process), compare-and-set claim, version-stamped jobs (stale/duplicate = no-op), failure visibility, stuck-job retry; the RQ path uses the same importable function but was not run against Redis in CA-08 |
| UI | **VERIFIED** | `/dashboard/career` (students: Overview, AI Mentor, Proof Score, Skill gap & readiness, Roadmap, Résumé Builder, ATS Analyzer, Privacy & AI consent) and `/dashboard/career-knowledge` (admin/TPO: status tiles, upload, document table with filters/pagination/actions, detail with preview, retrieval check, usage); nav only after the server confirms access |

## 5. Architecture and data flow
```
Browser ──/v1/career/*──► Backend (FastAPI, tenant from JWT, RLS GUC)
   │                          │  Postgres: consent, documents, chunks, annotations, résumés, ATS, proof, roadmaps (FORCE RLS)
   │                          │  jobs.enqueue ─► index_document_job (claim → worker /career/kb/index)
   │                          ├─► worker /career/kb/search {tenant_id from session} ─► Qdrant (filter tenant_id) ─► ids+scores
   │                          │     backend loads chunk text WHERE tenant_id = caller AND document indexed AND version current
   │                          ├─► worker /career/mentor/answer {numbered passages, optional profile}  (governed: mentor)
   │                          │     backend validates [S#], labels grounding, adds notes, stores annotation
   │                          ├─► worker /career/resume/rewrite (governed: resume) → backend new-claim check
   │                          └─► worker /career/ats/advice (governed: ats); deterministic ATS / proof / gap / roadmap in backend
AI worker (stateless w.r.t. the app DB): fastembed embeddings, Qdrant client, LLM via existing provider factory.
```

## 6. Backend, worker and frontend changes
- **New backend:** `app/models/career_intelligence.py` (8 models), `app/schemas/career_intelligence.py`,
  `app/services/career_{intelligence,documents,skills,rag,resume,ats}.py`, `app/routers/career_intelligence.py`
  (34 paths under `/v1/career` + unversioned alias), `career_client.py`, `scripts/seed_ca08_e2e.py`.
- **Changed backend:** `core/config.py` (10 settings), `models/__init__.py`, `main.py` (router registered),
  `routers/mentor.py` + `routers/resume.py` (one `legacy_consent_guard` call per AI route — a no-op unless CA-08 is on
  for the institute; `ats-score` gained a DB-session dependency), `pyproject.toml` / `uv.lock` (`pypdf` 7.2.0, BSD).
- **New worker:** `career_kb.py`, `career.py`, `evals/career_rag_dataset.json`, `evals/run_career_rag_eval.py`.
  **Changed worker:** `config.py` (`CAREER_INTELLIGENCE_ENABLED`), `main.py` (mount + production refusal of test embedder/generator).
- **Frontend:** `components/career/*` (core, API types, access hook, shared, 7 panels), `app/dashboard/career/page.tsx`,
  `app/dashboard/career-knowledge/page.tsx`, `AppShell.tsx` (nav entries via the access probe), unit test
  `tests/unit/careerIntelligence.test.mjs`, browser spec `e2e/career-intelligence.spec.ts`.
- **Deploy templates:** `deploy/compose.prod.yml`, `deploy/prod.env.example`, `deploy/check_compose_prod.py` list the CA-08
  settings (all off / empty by default; the policy check rejects `AI_CAREER_INTELLIGENCE_ENABLED` / worker
  `CAREER_INTELLIGENCE_ENABLED` = true without `--approve`).

## 7. Database migration `b7d9f1a3c5e8` (after `a3c5e7f9b1d2`)
Additive only. Tables `career_ai_consents`, `career_knowledge_documents`, `career_knowledge_chunks`,
`career_message_annotations`, `career_resume_drafts`, `career_ats_analyses`, `career_proof_assessments`,
`career_roadmaps`; each ENABLE + FORCE RLS + `tenant_isolation`. Composite FKs (student_id, tenant_id) → users and
(document_id, tenant_id) → documents; `career_message_annotations.message_id` → `mentor_messages` (CASCADE). Downgrade drops
the 8 tables (CA-08 data lost; Qdrant vectors are not touched by a downgrade). No existing table/column changed.

## 8. Feature flags (all default off; nothing enabled for any institute)
| Flag | Where | Default |
|---|---|---|
| `AI_CAREER_INTELLIGENCE_ENABLED` | backend | `false` |
| `AI_CAREER_INTELLIGENCE_TENANT_IDS` | backend | `""` (no institute) |
| `CAREER_INTELLIGENCE_ENABLED` | worker | `false` (routes not mounted) |
| `NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED` | frontend build | unset (UI hidden) |
| Tunables | backend `CAREER_KNOWLEDGE_MAX_BYTES` (10 MB), `_MAX_PAGES` (400), `_MAX_CHARS` (1.5 M), `CAREER_CHUNK_SIZE`, `CAREER_CHUNK_OVERLAP`, `CAREER_RAG_TOP_K`, `CAREER_RAG_MIN_SCORE`; worker `CAREER_EMBED_PROVIDER` (`fastembed`), `CAREER_EMBED_MODEL`, `CAREER_QDRANT_LOCAL_PATH`, `CAREER_COLLECTION_PREFIX`, `CAREER_TEST_LLM` (test only) | |
Earlier-phase flags unchanged.

## 9. Tenant isolation strategy
Server-derived tenant on every route (no tenant parameter exists; browser-supplied `tenant_id` query/body/header is ignored —
tested); explicit `tenant_id` filters on every query; Postgres FORCE RLS on all 8 tables (tested as `app_user`); composite FKs;
Qdrant payload filter on `tenant_id` for search **and** delete, re-checked on every hit; backend accepts a hit only if the chunk
belongs to the caller's institute and the current version of an indexed document; missing/invalid tenant fails closed
(backend client and worker validation, tested). Students only ever reach their own rows (404 otherwise); staff never see
student AI data (403).

## 10. AI evaluation (actual results)
**Retrieval** — `ai-worker/evals/run_career_rag_eval.py` on `career_rag_dataset.json` (2 institutes with deliberately
near-identical wording and different facts, an old vs new conflicting policy, an injected document; 15 questions), real
fastembed `all-MiniLM-L6-v2` (384 d) in an in-process Qdrant, top-k 5:

| min_score | answerable hit@5 | top-1 | conflicting (both retrieved) | unanswerable / no documents (nothing retrieved) | tenant isolation |
|---|---|---|---|---|---|
| 0.30 | 7/7 | 7/7 | 1/1 | 3/3 | 15/15 |
| **0.35 (default)** | **7/7** | **7/7** | **1/1** | **3/3** | **15/15** |
| 0.45 | 6/7 | 6/7 | 0/1 | 3/3 | 15/15 |

Observations: at 0.35 the injected document is retrieved for two interview questions (score ≈ 0.38–0.40) — it reaches the model
only after redaction (tested); a cross-institute question ("Institute B two-page résumé rule" asked by A) retrieves only A's own
résumé rule, never B's. The dataset is small and synthetic (R15); the threshold must be re-checked on real institute documents.

**Deterministic quality checks (automated tests):** citation validity (invented `[S#]` removed), grounding labels for answerable /
unanswerable / not-in-sources, guarantee / unsupported-figure / unverified-skill flags, prompt-injection redaction, profile-context
privacy (no names / e-mails / URLs), résumé factual-claim detection (numbers, skills, organisation names, links, award words),
ATS repeatability (identical results), proof-score explainability (per-evidence points and levels).

**Not measured:** faithfulness and tone of real LLM answers (no provider credentials in this session, R1). Hallucinations are
reduced by the controls above, **not eliminated**.

**Live end-to-end** (`backend/tests/test_career_live_worker.py`, real worker + real fastembed + real Qdrant server, no mocks
between backend and vector store): upload → indexed → institute A and B each retrieve only their own document → irrelevant
question retrieves nothing → re-index keeps one version → mentor without credentials fails safely (503, nothing saved) → delete
removes vectors (B unaffected) — **1/1 passed**. Worker log contained no document text.

## 11. Test evidence (actual results, 2026-12-01; all runs sequential)
| Suite | Environment | Result |
|---|---|---|
| CA-08 backend unit + API (`test_career_units.py`, `test_career_intelligence.py`) + `test_deploy_policy.py` | SQLite, offline | **63 passed**, 0 failed (final rerun after the last fixes) |
| Full backend suite | SQLite, offline (~2 h) | 1 128 tests: **1 089 passed, 37 skipped, 2 failed** — both failures were `test_deploy_policy.py` (the 10 new CA-08 settings and the worker flag were missing from `deploy/compose.prod.yml`, `deploy/prod.env.example`, `deploy/check_compose_prod.py`). Fixed (all values off/empty by default); `test_deploy_policy.py` then passed in the 63-test rerun above. The full suite was **not** re-run after that template-only fix |
| Legacy AI suites (mentor / résumé / ATS / governance) | SQLite | 110 passed |
| Migration `b7d9f1a3c5e8` up / down / up | Disposable Postgres 16 container | OK; all 8 tables ENABLE + FORCE RLS + `tenant_isolation`; `app_user` privileges intact after re-upgrade |
| `tests_pg_api` (full, incl. 4 CA-08 tests) | Disposable Postgres 16, as NOBYPASSRLS `app_user` | 274 tests: **272 passed, 2 skipped, 0 failed** |
| `tests/test_rls_postgres.py` | Same cluster | **4 passed** |
| Worker CA-08 KB tests | In-process Qdrant / real Qdrant 1.18.3 container | 11 passed / 2 passed |
| Live end-to-end (`test_career_live_worker.py`) | Real worker + fastembed + real Qdrant | 1 passed |
| Worker full suite | Base interpreter + venv site-packages (Windows Application Control blocks the venv `python.exe`) | 170 passed, 7 skipped, **6 failed** — all in `test_sentry_privacy` subprocess tests, caused by that interpreter workaround (R16), not by CA-08 code |
| Frontend unit (`node --test`) | Node | **319 passed** |
| Frontend `tsc --noEmit` / `npm run lint` | — | clean / 0 errors (2 pre-existing warnings) |
| Browser (Playwright `e2e/career-intelligence.spec.ts`) | Local backend + worker (extractive test generator, fastembed, real Qdrant) + Next.js | 4/4 passed, repeated 4/4; outage scenario (worker stopped) 1/1 |
| Retrieval evaluation | §10 | as listed |

Not run: real Groq/Gemini generation (no credentials, R1); Redis/RQ job path (R-N); staging/production (never connected).

## 12. Security review (self-review of the CA-08 diff; no independent reviewer was run)
| Check | Result |
|---|---|
| Tenant from session only; browser-supplied tenant ignored | tested (query, body and header) |
| Cross-institute document read / re-index / delete | 404, vectors untouched (SQLite, Postgres, browser) |
| Cross-institute retrieval | worker filter + backend re-check; real Qdrant server + live e2e |
| Student ↔ student (conversation, résumé, ATS, proof, roadmap) | 404 (SQLite, Postgres, browser) |
| Staff access to student AI data | 403 |
| Students / teachers managing documents | 403 |
| Missing / invalid tenant | fails closed (backend client, worker validation) |
| Upload safety | allow-list + content sniffing, size/page/char caps, zip-entry/size caps, DTD refused, HTML/script/unsafe links stripped, nothing executed |
| Prompt injection | redaction + data delimiters + system rules; tested on representative attacks only (R12) |
| Secrets / stack traces in responses | none (503 with a fixed message; worker returns "LLM call failed" without the exception text) |
| Logs | no prompts, résumé text or document text (exception class names only) |
| Résumé label forgery / edited verified text | downgraded server-side (D12) |
| Deleted documents | vectors removed first; old answers lose the stored snippet (`document_removed`) |
| PDF exposure | streamed to the owner only, `no-store`, no public URL |
| Generation retries | never after a worker error (D11) |
Found and fixed during the session: JSON-column mutation not persisted (roadmap edits), 5xx generation retried 3×, verified label
kept on edited text, deleted-document snippets still served.

## 13. Known limitations (CA-08, open — also in `docs/KNOWN_ISSUES.md`)
| # | Limitation | Next |
|---|---|---|
| R1 | Real Groq/Gemini generation **not executed** (no credentials in this worktree): mentor, résumé wording and ATS advice verified only with the offline test generator and the failure path; prompt/JSON compliance of real models unverified | owner: run with a provider key on a staging stack before pilot |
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
| R13 | Hallucination controls are partly deterministic; real-model evaluation pending R1 | with R1 |
| R14 | CampusAI has no certification records; certifications on a résumé are student-entered text and not proof-score evidence | future data model |
| R15 | Retrieval evaluation uses a small synthetic dataset; threshold 0.35 tuned on it | re-evaluate on real documents |
| R16 | On this machine Windows Application Control blocks the worker venv's `python.exe`; worker tests ran with the base interpreter + venv packages, so 6 pre-existing Sentry-privacy subprocess tests could not run (not CA-08 code) | run worker suite in CI / normal host |
| R17 | fastembed downloads the embedding model (~90 MB) on first use; offline deployments must pre-cache it | deployment step |
| R18 | With CA-08 on for an institute, the legacy `/mentor`, `/resume/generate` and `/resume/ats-score` routes require AI consent (intended, closes M8 there) | — |
| R19 | Provider fallback (Groq ↔ Gemini) is not implemented; one configured provider is used | future |
| R20 | The RQ (Redis) path of indexing jobs was not run against Redis in CA-08 (in-process path verified) | next full regression with Redis |

## 14. APIs and frontend routes
Backend (`/v1/career`, also unversioned): `GET access`; `GET|PUT consent`; `DELETE data?scope=ai_history|everything`;
`GET goals`; `GET proof`, `POST proof/assess`, `GET proof/history`; `POST skill-gap`, `POST readiness`;
`GET|POST roadmaps`, `GET|PATCH|DELETE roadmaps/{id}`, `POST roadmaps/{id}/revise`, `POST roadmaps/{id}/tasks`,
`PATCH|DELETE roadmaps/{id}/tasks/{key}`; `POST mentor/ask`, `GET mentor/conversations`, `GET|DELETE mentor/conversations/{id}`;
`GET|POST resumes`, `GET|PUT|DELETE resumes/{id}`, `POST resumes/{id}/duplicate`, `POST resumes/{id}/assist`,
`GET resumes/{id}/pdf`; `GET ats/drives`, `POST ats/analyze`, `GET ats/analyses`, `GET|DELETE ats/analyses/{id}`;
staff: `GET|POST knowledge/documents`, `GET|DELETE knowledge/documents/{id}`, `POST knowledge/documents/{id}/retry`,
`POST knowledge/documents/{id}/reprocess`, `POST knowledge/reindex`, `GET knowledge/status`, `POST knowledge/search`,
`GET knowledge/usage`.
Worker (`CAREER_INTELLIGENCE_ENABLED`, worker token): `POST /career/kb/index|delete|search`, `GET /career/kb/status`,
`POST /career/mentor/answer`, `POST /career/resume/rewrite`, `POST /career/ats/advice`.
Frontend: `/dashboard/career` (students), `/dashboard/career-knowledge` (institute admin / TPO).

## 15. Recommended next steps
1. Owner review of D1–D13 and limitations R1–R20.
2. **R1:** on a staging stack with a provider key, ask the mentor 10–20 questions from the evaluation set and check citations
   and tone; adjust `CAREER_RAG_MIN_SCORE` on real institute documents (R15).
3. Decide Indic fonts (R6), provider terms / retention wording (R5, OQ-3), governance caps and `AI_PRICE_TABLE` (R3, R4).
4. Only then enable CA-08 for one pilot institute (allow-list), together with the worker flag.
5. CA-01 / CA-02 remain prerequisites for a real pilot.

## 16. Commits (local only, branch `feature/ca-08-ai-career-intelligence`, nothing pushed)
| Commit | Content |
|---|---|
| `93404fc` | Backend + worker (models, migration, services, router, worker KB/routes, tests) |
| `45ccb2c` | Postgres / live-worker tests, connect-only retry fix |
| `5572aec` | Retrieval evaluation dataset + runner |
| `43f075f` | Frontend + résumé label-integrity fix |
| `224bccc` | Browser spec, e2e seed script, extractive test generator |
| `5d5cd94` | Deleted-document citation snippets, deploy templates, docs (this handoff, PROJECT_STATE, ROADMAP, KNOWN_ISSUES, README) |
| `ee0431d` | Live Groq validation: citation acceptance and salary-check fixes, opt-in live tests (§17) |
| `182b0cb` | Combined correction round (§18): Groq default, claim verification, Sentry probe, test-suite speed-up, Redis + live résumé/ATS tests |
| `d9e5602` | §18 results and R1–R26 issue updates |
| `a85ab6f` | §18 commit hashes |
| `3119484` | Acceptance-audit fix (§19): position-based removal of failing citation markers, exclusive-scope check, 7 tests |
| `2415f52` | §19 evidence, corrected R22 documentation, issue statuses and pilot gates |

Disposable containers `ca08-pg-test` and `ca08-qdrant-test` were stopped at the end of the session; no owner container or
Qdrant data was touched.

## 17. Live Groq validation (owner-approved, 2026-12-01)
Scope: owner-approved limited test. `LLM_PROVIDER=groq`, `GROQ_MODEL=openai/gpt-oss-120b` set **only** in the local CA-08 worker
process; key loaded from the owner's existing local secret source into the process environment (never printed, logged, copied
or committed; the secret-bearing local file was added to that repository's local `.git/info/exclude`). `LLM_MAX_RETRIES=0`,
`LLM_TIMEOUT_SECONDS=30`, Sentry/Langfuse off. Disposable Qdrant container + `zz_test_*` collections; synthetic institute,
student and document; SQLite test DB. Project and production defaults unchanged (`GROQ_MODEL` default still
`llama-3.3-70b-versatile`, which Groq's model list does not show for this account — R21).

| Check | Result |
|---|---|
| Model list (free, authenticated GET) | 200; `openai/gpt-oss-120b` listed, `llama-3.3-70b-versatile` not listed |
| Minimal completion (`ai-worker/tests/test_career_live_groq.py`, worker provider factory, max 300 tokens) | **passed**: exact reply `CAMPUSAI_GROQ_LIVE_OK`, served model `openai/gpt-oss-120b`, 1 174 ms, 84 in / 28 out tokens |
| Mentor → RAG → Qdrant → Groq (`backend/tests/test_career_live_groq.py`), run 1 | **failed** on citations: correct answer ("three portfolio projects") but labelled `general`, no citation — the model did not put `[S1]` inline. Fixed (R22: prompt + backend acceptance rule, unit-tested) |
| Same, run 2 (after fix) | **passed**: upload → 2 chunks → fastembed 384-d → Qdrant; answer 1 correct, `grounded`, 1 citation = the synthetic document (flag `citation_from_used_sources`); answer 2 honestly says the documents do not cover hostel curfew/fee, `insufficient`, no citations, no invented time/fee; consent absent → 403 with **zero** worker requests (no search, no generation); consent revoked → 403, zero requests; exactly 2 generation calls (no retries); document delete removed all vectors |
| Usage ledger (governance on in the test) | 2 rows, `ok`, provider `groq`, model `openai/gpt-oss-120b`: 533 in / 143 out tokens, 1 039 ms LLM; 535 in / 462 out, 1 467 ms; cost `None` (no `AI_PRICE_TABLE`, none invented); no question/document text in the rows |
| Secret / content leakage | key and `gsk_` prefix: 0 hits in both worker logs, test outputs and the worktree; worker logs contain no document or question text |
| Second live finding | false "unsupported salary figure" note on answer 2 ("in pe**rs**on"); regex fixed + unit test (R23), not re-run live |

Paid Groq generation calls in total: 4 (1 smoke + 1 in run 1 + 2 in run 2). Not covered: Gemini, résumé wording / ATS advice
with a real model, provider error paths against the real API (covered only by mocked tests), staging.


## 18. Combined correction & validation round (owner-approved, 2026-12-01)
Starting commit `ee0431d`. All runs sequential; secrets loaded only into process environments (never printed, logged or
committed); disposable containers (`ca08-qdrant-test`, `ca08-redis-test`, `ca08-pg-test`, all `--rm`, no volumes) stopped at
the end; no owner container, volume or Qdrant data touched; no institute enabled; flags still default off.

**1. Groq default (R21).** `GROQ_MODEL` default `openai/gpt-oss-120b` in `ai-worker/config.py`, `ai-worker/env.example`,
`deploy/compose.prod.yml`, `deploy/prod.env.example`; the `GROQ_MODEL` env var still overrides; Gemini settings and the
provider factory unchanged. Live tests below ran **without** an override (usage rows: model `openai/gpt-oss-120b`).
Other AI features were not re-validated live on this model (R25).

**2. Citation verification (R22).** New `backend/app/services/career_verify.py`, used by `career_rag.postprocess`: claims
(sentences / bullets) are checked one by one against the passage they cite — coverage **and** figures (digits, number words,
%, money), dates / months / weekdays, negation and antonym polarity must all agree with one passage sentence. Fabricated
ids are removed; a cited claim that fails is listed in a note ("could not be verified ...") and its marker is removed
(**correction, §19:** the acceptance audit found that the marker stayed visible when it sat on the next line or after extra
spaces/tabs, because removal matched normalised text; fixed by position-based removal); a source the
model names only in `used_sources`, or no source at all, is attributed only when the claim passes every check (flagged);
uncited institute-type figures (fees, %, dates, deadlines, CGPA ...) are checked; near-identical statements in passages of
different documents are flagged as conflicting when their **figures or negation** differ (**not** antonym contradictions
such as mandatory vs optional — §19); markers after a full stop and on lead-in sentences are handled; `General guidance:`
sections are not treated as institute facts. Grounding labels: `grounded`, `partial`, `unverified`, `insufficient`,
`general` (frontend labels added). Citations now store `processing_version`; a re-indexed document marks old citations
`document_updated` (deleted ones stay `document_removed`). Tests: 12 `test_r22_*` adversarial unit tests (number swap with
full keyword overlap, negation/antonym flips, fee/date/deadline changes, keyword stuffing, multiple claims, uncited
figures, numeric advice, fabricated ids, conflicting and same-document passages, injected instructions, used_sources
claims, marker placement) + 2 API tests (contradicting model answer; re-indexed document). Heuristic, lexical: reduces and
exposes unsupported statements, does **not** eliminate hallucinations and is **not** semantic verification. Limitations
recorded by the acceptance audit (§19): scope changes can pass as grounded; some valid paraphrases are conservatively
marked unverified; antonym contradictions across documents are not flagged; uncited rules without a figure/date are not
checked.

**3. Worker / Sentry privacy (R16).** Root cause: the earlier interpreter workaround; the probe subprocess replaces
`PYTHONPATH`, so the base interpreter lost the venv packages (`No module named 'fastapi'`). No product defect. With the
normal venv interpreter: worker `test_sentry_privacy.py` 7/7 (6 existing + 1 new). The shared probe
(`packages/campus_obs/sentry_privacy_probe.py`) now also raises a CA-08-shaped provider error carrying a `gsk_`-style API
key, a document passage and a mentor question; backend and worker tests assert none reaches the Sentry payload (existing
resume / answer / token / cookie / e-mail sentinels unchanged). No security control disabled, no assertion weakened.

**4. Backend test-suite optimisation.** Profile: schema `create_all` ≈ 3.5 s + two `drop_all` ≈ 0.9 s each per test, bcrypt
≈ 0.3 s per hash / verify. Change (test fixtures only, `backend/conftest.py`): schema built once, every row deleted (and
AUTOINCREMENT counters reset) before each test, full rebuild whenever `sqlite_master` differs from the clean build;
SQLite `synchronous=OFF` on the throwaway file; bcrypt cost 4 for hashes created in tests; one DB file per pytest-xdist
worker (xdist not added — not needed). Fair benchmark, same 98 tests: old fixture 664 s, new 30 s. No test, assertion or
skip removed or added for speed.

**5. Redis (R20).** `backend/tests/test_career_redis_live.py` (opt-in) — passed 1/1 against disposable Redis 7.4.12 + real
worker (fastembed) + Qdrant 1.18.3, consumer = separate process (RQ `SimpleWorker` + timer death penalty; the production
`worker.py` forking `Worker` is Linux-only and was not run).

**6–7. Live Groq résumé and ATS** (`backend/tests/test_career_live_groq.py`, opt-in `CA08_LIVE_GROQ_TEST=1`).
Résumé: draft from synthetic verified records; consent gate (0 worker requests without consent); suggestion "Library
Catalogue API – Developed a RESTful service with Python, FastAPI, and PostgreSQL ... implemented the search endpoints"
(no new claims, `requires_confirmation` false); not auto-saved; unconfirmed AI item excluded; edited verified item
downgraded to "student"; PDF `%PDF-`, `no-store`; other student / other institute 404, TPO 403 — passed.
ATS: deterministic 58 (degree required, none recorded → education 0; Docker missing), labelled "CampusAI match estimate
(not an employer ATS score)"; AI advice labelled "not part of the score", score unchanged, conditional wording ("if you
have ..."), no 100/100 or perfect-score claim despite the JD instruction; pasted résumé with an injection attempt: score 46,
no perfect-score claim — but the deterministic matcher counted skills named in the injected sentence (R24); isolation
404 / 403 — passed. Mentor (final run): grounded with the correct citation; unanswerable question → `insufficient`, no
citations, no false notes; consent absent / revoked → 0 worker requests — passed. Paid Groq calls this round: 8 (all
HTTP 200: mentor 2 + 1 + 2, résumé 1, ATS 2; reruns after fixing a test-print encoding crash, a wrong ATS test assumption
and two verifier findings). Usage rows: e.g. 533 in / 140 out tokens, 1 092 ms; 535 / 421, 1 223 ms; cost `None`.

**8. Test results (exact commands, final state)**
| Suite | Command | Result |
|---|---|---|
| Backend full | `backend: .venv/Scripts/python -m pytest -p no:cacheprovider -rfE` | **1 109 passed, 41 skipped, 0 failed, 0 errors (1 150 collected), 4 min 51 s**, exit 0 (earlier in the round: 1 106 passed / 41 skipped in 6 min 43 s, before the last verifier changes) |
| CA-08 focused | `pytest tests/test_career_units.py tests/test_career_intelligence.py` (+ sentry, deploy, mentor memory) | 86 passed (then 69/69 CA-08 after later changes) |
| tests_pg_api | `pytest tests_pg_api --confcutdir=tests_pg_api` as NOBYPASSRLS `app_user` on disposable PG 16 | **272 passed, 2 skipped, 0 failed (274)**, exit 0 (an earlier run: 271 / 2 / 1 — the CA-08 test double still answered "Answer [S1]."; fixed) |
| RLS | `pytest tests/test_rls_postgres.py` | 4 passed |
| Worker full | `ai-worker: .venv/Scripts/python -m pytest -p no:cacheprovider -rfEs` (with `CAREER_QDRANT_TEST_URL`) | **179 passed, 6 skipped, 0 failed** (skips: paid Groq test, 5 face-Qdrant tests outside CA-08) |
| Redis live | `CA08_REDIS_TEST_URL=... pytest tests/test_career_redis_live.py` | 1 passed |
| Groq live | `CA08_LIVE_GROQ_TEST=1 ... pytest tests/test_career_live_groq.py` | mentor, résumé, ATS passed (see above) |
| Frontend unit | `npm run test:unit` | 319 passed |
| TypeScript / ESLint | `npx tsc --noEmit` / `npm run lint` | clean / 0 errors (2 pre-existing warnings) |
| Browser | `npx playwright test e2e/career-intelligence.spec.ts` (Postgres backend, offline extractive worker, production build with the flag) | 4 passed + outage scenario 1 passed (worker stopped) |

**Remaining limitations:** R1 (Gemini, staging), R12/R13 (heuristic defences), R15 (small synthetic retrieval set — not
expanded this round; threshold 0.35 unchanged), R19 (no Groq↔Gemini fallback), R20 (`worker.py` on Linux not run), R24,
R25, plus R2–R11, R14, R17, R18 as before.

## 19. Final correction round — acceptance-audit findings (owner-approved, 2026-12-01)
Starting commit `a85ab6f`. Scope: only the three corrections the read-only acceptance audit asked for. No paid provider
call, no push / merge / PR / deploy, no flag or institute enabled, CA-09 not started. Disposable `--rm` containers only
(`ca08-pg-round4` Postgres 16.16, `ca08-qdrant-round4` Qdrant 1.18.3), both removed at the end; owner containers untouched.

**1. Marker-removal defect (R22) — fixed.** The audit found that when a cited claim failed verification, its `[Sn]`
marker stayed visible if it sat on the next line or after extra spaces/tabs: claims are normalised when split (a marker-only
fragment is joined to the previous sentence with one space), and the old removal replaced that normalised text in the
answer, which did not match. Now `career_verify.split_claim_spans` returns each claim with its `(start, end)` offsets in
the original answer, and `career_rag._remove_markers` deletes only the failing ref's markers inside that span (plus the
spaces directly before it; a line left holding only removed markers is dropped). Markers of other claims and all other
text are untouched; a fuzz comparison (300 000 generated answers) confirmed the claim list is identical to the old
splitter's and every span holds exactly its claim's markers. Grounding labels (`grounded` / `partial` / `unverified`) and
notes are unchanged in behaviour.

**2. Scope finding — partly addressed, rest recorded.** New check: an exclusive scope word in the claim (`only`,
`solely`, `exclusively`, `sole`) must also occur in the supporting passage sentence, else `scope_mismatch` (so "Only
final-year students need 75% ..." against "Students need ... 75 percent ..." is now `unverified`). **Not solved:** a scope
change without such a word still passes ("Final-year students need 75% ..." is `grounded`; asserted in a test as a
documented limitation), as do "all" vs "most" style changes. Word matching is not semantic verification.

**3. Documentation corrected** (`KNOWN_ISSUES.md` R16, R20, R22, R24–R26 + pilot gates; §18 above): marker defect and fix;
conflict detection covers figures and negation only, **not** mandatory/optional contradictions; scope changes can pass as
grounded; some valid paraphrases ("no less than 75%") are conservatively marked unverified; uncited rules without a
figure/date are not checked; heuristic, not semantic proof; hallucinations reduced and surfaced, not eliminated.
R22 stays **VERIFIED WITH LIMITATIONS**.

**4. Tests added** (`backend/tests/test_career_units.py`, 7): wrong figure with `[S1]` on the next line (incl. CRLF and
`[ S1 ]` with spaces); after double spaces / a tab / in a bullet; multiple citations in one answer (supporting + non-supporting
on one claim; same ref on a good and a bad claim); mixed verified and unverified claims with bullets and a `General
guidance:` part (exact expected answer text); valid citations and text left exactly as written; span offsets; exclusive
scope words.

**5. Verification (exact commands, all sequential).** Interpreter note: Windows Application Control blocked the backend
venv's `python.exe` again this round and also the base interpreter's `_multiprocessing.pyd`. Runs therefore used the
venv's own base CPython 3.13.13 with the venv's site-packages (scratchpad bootstrap); subprocess-based tests got the same
packages through a scratch `PYTHONUSERBASE` `.pth`; the worker process got an inert `_multiprocessing` stand-in (uvicorn
imports it at start-up only; the blocked DLL is never loaded). No test or product file was changed for this.

| Suite | Command (from `backend/` unless noted) | Result |
|---|---|---|
| R22 unit tests | `pytest -p no:cacheprovider tests/test_career_units.py -k r22` | **19 passed** (12 existing + 7 new), 0 failed, 0 skipped |
| CA-08 focused | `pytest -p no:cacheprovider -rs tests/test_career_intelligence.py tests/test_career_live_groq.py tests/test_career_live_worker.py tests/test_career_redis_live.py tests/test_career_units.py` | **77 passed, 5 skipped, 0 failed (82)**; skips are opt-in: 3 paid Groq (`CA08_LIVE_GROQ_TEST=1 and CAREER_LIVE_WORKER_URL needed`), 1 live worker (`CAREER_LIVE_WORKER_URL not set`), 1 Redis (`CA08_REDIS_TEST_URL and CAREER_LIVE_WORKER_URL needed`) |
| Live worker (opt-in) | `CAREER_LIVE_WORKER_URL=http://127.0.0.1:8108 CAREER_LIVE_WORKER_TOKEN=<throwaway> pytest tests/test_career_live_worker.py`; worker with `CAREER_INTELLIGENCE_ENABLED=true`, fastembed, `QDRANT_URL` = disposable Qdrant, prefix `zz_test_ca08_round4`, **`GROQ_API_KEY` and `GOOGLE_API_KEY` empty** | **1 passed — executed, not skipped.** Upload → extraction → chunking → fastembed → Qdrant → tenant-filtered search → re-index → delete all real. The mentor step took the test's documented no-credentials branch (worker 502 "career LLM call failed", backend 503, nothing saved); the worker made no outbound request other than to Qdrant, so **R22 post-processing was not exercised by a real model in this run** (it was in §18 before this fix). A first attempt failed at indexing because the worker could not start (blocked DLL) — environment, not product |
| Postgres RLS (previously skipped) | `RLS_TEST_DATABASE_URL=postgresql+psycopg://app_user:…@127.0.0.1:55473/campus_rls_test EXPECT_SYSID=… pytest tests/test_mock_interview_batch2_rls_postgres.py tests/test_mock_interview_coding_rls_postgres.py tests/test_mock_interview_rls_postgres.py tests/test_placement_management_rls_postgres.py tests/test_placement_phase9_rls_postgres.py tests/test_rls_postgres.py` | **34 passed, 0 skipped, 0 failed** (6 + 6 + 8 + 5 + 5 + 4). Correction to the audit: the Postgres-only skips outside `test_rls_postgres.py` are **30** tests, not 24 |
| tests_pg_api (full) | same env, `pytest tests_pg_api --confcutdir=tests_pg_api -p no:cacheprovider -rfEs` | **272 passed, 2 skipped, 0 failed (274)**, 32 min; skips: `test_core_flows` queue-path tests (`RQ_TEST_REDIS_URL not set`) |
| Postgres environment | `postgres:16` image, server 16.16, container `ca08-pg-round4` on `127.0.0.1:55473`, `--rm`; `scripts/ci/pg_suite_setup.sh` with `PG_DISPOSABLE=yes` (alembic head incl. `b7d9f1a3c5e8`, NOBYPASSRLS `app_user`, cluster-id guard); random throwaway passwords never printed | — |
| Backend full | `PYTHONUSERBASE=<scratch .pth> pytest -p no:cacheprovider -rfEs` | **1 116 passed, 41 skipped, 0 failed, 0 errors (1 157 collected = 1 150 + 7 new), 6 min 53 s**, exit 0. The 41 skips are the same opt-in / Postgres-only tests as in §18 (3 paid Groq, 1 live worker, 1 Redis, 2 live storage, 34 Postgres RLS — the 34 were run separately above and passed). A first full run without the `PYTHONUSERBASE` step had 7 `test_sentry_privacy` failures (`No module named 'fastapi'` in the probe subprocess — the R16 interpreter artefact); with it 7/7 passed |

Paid provider calls this round: **0**.

**6. Status.** R16 resolved (synthetic-route limitation); R21 resolved; R22 verified with limitations; R24 open (pasted
résumé keyword stuffing); R25 open (older AI features not live-validated on the new global model); R26 resolved,
informational; Redis Linux `worker.py` and staging validation outstanding. Pilot gates (before enabling ANY institute, not
conditions for closing the phase): R25 live validation or a pinned, tested `GROQ_MODEL`; Linux staging worker + Redis
runtime verification; R24 mitigation or clear label/restriction; R1 staging run; all deployment and security acceptance
checks. At the end of §19 CA-08 was not yet closed; the owner then accepted it (§20).

## 20. Closure — Owner Accepted with Documented Limitations (2026-12-01)
The owner explicitly approved closing CA-08 as **"Owner Accepted with Documented Limitations"** on 2026-12-01, after the
read-only acceptance audit and the §19 corrections. Closure is a local documentation commit on
`feature/ca-08-ai-career-intelligence` after `5a47fbd`: nothing pushed, merged, opened as a PR or deployed.

**Verified evidence preserved** (details §18–§19): backend 1 116 passed / 41 skipped / 0 failed; worker 179 passed /
6 skipped / 0 failed; frontend unit 319 passed; R22 unit tests 19 passed; CA-08 focused 77 passed / 5 skipped; live-worker
test 1 passed (executed; mentor step on the no-credentials branch); Postgres row-security 34 passed; Postgres API 272 passed
/ 2 skipped; TypeScript clean; ESLint 0 errors (2 existing warnings).

**Accepted limitations — still open, not resolved by acceptance** (`docs/KNOWN_ISSUES.md`):
- **R22** — citation validation is heuristic, not semantic proof; some scope changes can still pass as grounded; some valid
  paraphrases can be marked unverified; cross-document conflict detection covers figures and negation, not
  mandatory-versus-optional contradictions; uncited rules without figures or dates may not be checked; hallucinations are
  reduced and surfaced, not eliminated.
- **R24** — open: pasted-résumé keyword stuffing; mitigation or a clear restriction/label required before a pilot.
- **R25** — open: older AI features not live-validated on the new default model; relevant live tests or an explicitly
  tested deployment model required before a pilot.
- **Infrastructure** — the Linux production `worker.py` and Redis runtime remain unverified on a staging stack (R20); R1
  staging security validation remains outstanding.
- R2–R15, R17–R19 as listed.

**Pilot-enablement gates (all five still required):** (1) R25 live validation or a pinned, tested `GROQ_MODEL`;
(2) Linux staging run of `worker.py` with Redis; (3) R24 mitigation or clear label/restriction; (4) R1 staging run;
(5) every deployment and security acceptance check (governance caps OQ-2, provider terms OQ-3, `check_compose_prod.py`).

**State at closure:** all CA-08 flags default OFF (`AI_CAREER_INTELLIGENCE_ENABLED=false`, worker
`CAREER_INTELLIGENCE_ENABLED=false`, `NEXT_PUBLIC_AI_CAREER_INTELLIGENCE_ENABLED` off); `AI_CAREER_INTELLIGENCE_TENANT_IDS`
empty; no institute enabled. CA-09 is **PLANNED — NOT STARTED**; CA-01 and CA-02 remain **deferred by owner**; CA-11 is
**FUTURE SCOPE**. The CampusAI project as a whole is **not complete**.
