---
title: Campus AI Worker
emoji: 🤖
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# Campus AI — AI Worker

A FastAPI microservice that powers Campus AI's AI features:

- **Proof scoring** for skills & project contributions (LLM)
- **AI Career Mentor** — grounded chat over the student's verified profile (RAG, persistent Qdrant + local fastembed embeddings)
- **AI Resume builder** + ATS scoring vs a job description
- **Face attendance** — **disabled by default, not production-verified.** Code to detect/embed faces (InsightFace) and match
  against enrolled students (Qdrant)

### Face attendance is off

- `FACE_ENABLED` defaults to `false`; the face routes then refuse every request. With `ENVIRONMENT=production` the worker **refuses to start** if
  it is `true`.
- Tests cover the switch, access rules and institute separation. **Recognition with a real model and real photos has not been verified**,
  neither for accuracy nor in production.
- Do not enable it for real people: consent, retention rules and legal review for biometric data are open. See
  [SECURITY.md](../docs/SECURITY.md#9-face-recognition).

## Configuration (Space Secrets)

Set these under **Settings → Variables and secrets** (never commit keys):

| Name | Type | Required |
|------|------|----------|
| `GROQ_API_KEY` | secret | yes (if `LLM_PROVIDER=groq`) |
| `QDRANT_URL` | secret | yes (mentor RAG; also face attendance, which is disabled) |
| `QDRANT_API_KEY` | secret | yes (mentor RAG; also face attendance, which is disabled) |
| `LLM_PROVIDER` | variable | optional (default `groq`) |
| `GROQ_MODEL` | variable | optional |
| `GOOGLE_API_KEY` | secret | optional (if using Gemini) |
| `GEMINI_MODEL` | variable | optional |

Health check: `GET /health`. API docs: `/docs`.
