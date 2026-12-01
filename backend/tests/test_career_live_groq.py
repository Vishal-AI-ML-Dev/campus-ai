"""CA-08 live Mentor -> RAG -> Qdrant -> Groq test (opt-in, skipped by default; 2 paid LLM calls).

Backend in-process (SQLite test DB, synthetic institute + student), REAL AI worker
started with CAREER_INTELLIGENCE_ENABLED=true, a real Groq key from a local
secret source, LLM_MAX_RETRIES=0, a throwaway Qdrant and a zz_test_* collection
prefix. Nothing is mocked; a pass-through spy only COUNTS worker requests so the
test can prove that refused consent causes zero provider calls.

    CA08_LIVE_GROQ_TEST=1 CAREER_LIVE_WORKER_URL=http://127.0.0.1:8108 \
    CAREER_LIVE_WORKER_TOKEN=<worker token> pytest tests/test_career_live_groq.py -s

Synthetic data only. Never run against production or in ordinary CI.
"""

from __future__ import annotations

import os
import re

import pytest

import ai_client
import app.models as models
import career_client
from app.core.config import settings
from app.routers import career_intelligence as career_router
from app.services import ai_governance

LIVE = os.environ.get("CAREER_LIVE_WORKER_URL", "")
pytestmark = pytest.mark.skipif(
    os.environ.get("CA08_LIVE_GROQ_TEST") != "1" or not LIVE,
    reason="CA08_LIVE_GROQ_TEST=1 and CAREER_LIVE_WORKER_URL needed (real worker, real paid Groq calls)",
)
C = "/v1/career"
NOTICE = "2026-12-01"
DOC = (b"# CampusAI CA-08 live verification guide\n"
       b"The fictional demo student should complete three portfolio projects before the demo review.\n"
       b"# Demo review format\n"
       b"The fictional demo review is a fifteen minute walkthrough of the portfolio for a mentor panel.\n")
Q_FACT = "How many portfolio projects should the fictional demo student complete before the demo review?"
Q_MISSING = "What is the hostel curfew time and the hostel fee for the fictional demo student?"


class Spy:
    """Pass-through wrapper around the real worker client that records request paths."""

    def __init__(self, real, paths):
        self.real, self.paths = real, paths

    def __call__(self, method, path, **kw):
        self.paths.append(path)
        return self.real(method, path, **kw)

    def retry_with(self, **rk):
        inner = self.real.retry_with(**rk)

        def call(method, path, **kw):
            self.paths.append(path)
            return inner(method, path, **kw)

        return call


@pytest.fixture
def live(monkeypatch, session, make_tenant, make_user, token_header):
    monkeypatch.setattr(settings, "AI_WORKER_URL", LIVE)
    monkeypatch.setattr(settings, "AI_WORKER_TOKEN", os.environ.get("CAREER_LIVE_WORKER_TOKEN", ""))
    t = make_tenant("zz-live-groq", name="ZZ Live Groq Test Institute")
    U = models.UserRole
    users = {"tpo": make_user("tpo@zz-live.dev", role=U.tpo, tenant=t),
             "s": make_user("student@zz-live.dev", tenant=t, full_name="Demo Student")}
    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_ENABLED", True)
    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_TENANT_IDS", str(t.id))
    monkeypatch.setattr(settings, "AI_GOVERNANCE_ENABLED", True)  # content-free usage ledger
    ai_governance._reset()
    career_router._reset_rate_limits()
    paths: list[str] = []
    monkeypatch.setattr(career_client, "_worker_request", Spy(career_client._worker_request, paths))
    monkeypatch.setattr(ai_client, "_worker_request", Spy(ai_client._worker_request, paths))

    class W:
        pass

    w = W()
    w.t, w.paths = t, paths
    w.h = {k: token_header(u.email) for k, u in users.items()}
    yield w
    ai_governance._reset()


def _gen_calls(paths):
    return [p for p in paths if p == "/career/mentor/answer"]


def test_live_groq_mentor_rag_citations_and_consent(client, live, session):
    h_tpo, h_s = live.h["tpo"], live.h["s"]
    # 1-3 ingestion -> worker -> embeddings -> Qdrant.
    r = client.post(f"{C}/knowledge/documents", headers=h_tpo,
                    files={"file": ("ca08-live-guide.md", DOC, "text/markdown")},
                    data={"title": "CA-08 live verification guide", "category": "policy"})
    assert r.status_code == 201, r.text
    doc = r.json()
    got = client.get(f"{C}/knowledge/documents/{doc['id']}", headers=h_tpo).json()
    assert got["status"] == "indexed", got
    st = client.get(f"{C}/knowledge/status", headers=h_tpo).json()["vector_store"]
    assert st["ready"] and st["points"] >= 1 and st["collection"].startswith("zz_test_")
    print(f"\nINDEXED: chunks={got['chunk_count']} embed_model={got['embed_model']} collection={st['collection']}")

    # 8a. No consent: refused before ANY worker request (no search, no generation).
    n = len(live.paths)
    r = client.post(f"{C}/mentor/ask", json={"question": Q_FACT}, headers=h_s)
    assert r.status_code == 403 and r.json().get("code", r.json().get("detail")), r.text
    assert live.paths[n:] == []

    # 4-6. Consent granted -> real Groq answer grounded in the document, correct citation.
    r = client.put(f"{C}/consent", json={"ai_processing": True, "notice_version": NOTICE}, headers=h_s)
    assert r.status_code == 200, r.text
    r = client.post(f"{C}/mentor/ask", json={"question": Q_FACT}, headers=h_s)
    assert r.status_code == 200, r.text
    a1 = r.json()
    print(f"ANSWER 1: grounding={a1['grounding']} provider={a1['provider']} flags={a1['quality_flags']} "
          f"citations={[(c['ref'], c['document_id'], c['title'], c['section']) for c in a1['citations']]}\n  {a1['answer']!r}")
    assert a1["provider"] == "groq"
    assert a1["grounding"] == "grounded"
    assert a1["citations"] and {c["document_id"] for c in a1["citations"]} == {doc["id"]}
    assert all(c["title"] == "CA-08 live verification guide" for c in a1["citations"])
    assert re.search(r"\b(three|3)\b", a1["answer"], re.I)
    assert "invalid_citation" not in " ".join(a1["quality_flags"])

    # 7. Not covered by the document -> honest insufficient / general answer, no invented facts.
    r = client.post(f"{C}/mentor/ask", json={"question": Q_MISSING}, headers=h_s)
    assert r.status_code == 200, r.text
    a2 = r.json()
    print(f"ANSWER 2: grounding={a2['grounding']} notes={a2['notes']} flags={a2['quality_flags']} "
          f"citations={[(c['ref'], c['document_id']) for c in a2['citations']]}\n  {a2['answer']!r}")
    assert a2["grounding"] in ("insufficient", "general")
    assert a2["citations"] == []
    assert not re.search(r"\b\d{1,2}(:\d{2})?\s*(a\.?m\.?|p\.?m\.?)\b|₹\s*\d|\brs\.?\s*\d|\binr\s*\d", a2["answer"], re.I)

    # 8b. Consent revoked: refused, zero further worker requests.
    assert client.put(f"{C}/consent", json={"ai_processing": False, "notice_version": NOTICE}, headers=h_s).status_code == 200
    n = len(live.paths)
    assert client.post(f"{C}/mentor/ask", json={"question": Q_FACT}, headers=h_s).status_code == 403
    assert live.paths[n:] == []
    assert len(_gen_calls(live.paths)) == 2  # exactly two paid generation calls, no retries

    # Usage ledger: real provider/model/tokens/latency, content-free.
    session.expire_all()
    rows = session.query(models.AIUsageEvent).filter_by(tenant_id=live.t.id, step="career_mentor").all()
    assert len(rows) == 2
    for ev in rows:
        print(f"USAGE: outcome={ev.outcome} provider={ev.provider} model={ev.model} llm_calls={ev.llm_calls} "
              f"in={ev.input_tokens} out={ev.output_tokens} unreported={ev.tokens_unreported} "
              f"fallback={ev.fallback_used} latency_ms={ev.latency_ms} llm_latency_ms={ev.llm_latency_ms} "
              f"cost_micros={ev.cost_micros}")
        assert ev.outcome == "ok" and ev.provider == "groq" and ev.model == "openai/gpt-oss-120b"
        assert ev.llm_calls == 1
        flat = str({c.name: getattr(ev, c.name) for c in ev.__table__.columns})
        assert "portfolio" not in flat.lower() and "curfew" not in flat.lower()

    # Cleanup: delete removes the vectors.
    assert client.delete(f"{C}/knowledge/documents/{doc['id']}", headers=h_tpo).status_code == 204
    assert client.get(f"{C}/knowledge/status", headers=h_tpo).json()["vector_store"]["points"] == 0
