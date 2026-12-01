"""CA-08 end-to-end with a REAL AI worker + REAL Qdrant (opt-in, skipped by default).

Runs the backend API in-process (SQLite test DB) against a running worker
started with CAREER_INTELLIGENCE_ENABLED=true and a disposable Qdrant server.
Nothing is mocked between the backend and the vector store: upload ->
extraction -> chunking -> worker embedding -> Qdrant upsert -> tenant-filtered
search -> citation construction -> deletion.

    CAREER_LIVE_WORKER_URL=http://127.0.0.1:8108 CAREER_LIVE_WORKER_TOKEN=<token> \
    pytest tests/test_career_live_worker.py

The worker must use a throwaway collection prefix (zz_test_*) on a disposable
Qdrant. Generation needs LLM credentials; without them the mentor must fail
safely (503, nothing saved), which this test then asserts instead.
"""

from __future__ import annotations

import os

import pytest

import app.models as models
from app.core.config import settings
from app.routers import career_intelligence as career_router

LIVE = os.environ.get("CAREER_LIVE_WORKER_URL", "")
pytestmark = pytest.mark.skipif(not LIVE, reason="CAREER_LIVE_WORKER_URL not set (needs a running worker + Qdrant)")
C = "/v1/career"

DOC_A = (b"# Placement registration\nInstitute A: students need at least 75 percent attendance to register for campus "
         b"placement drives.\n# Resume policy\nInstitute A resumes must fit on one page.\n")
DOC_B = (b"# Placement registration\nInstitute B: students need at least 60 percent attendance to register for campus "
         b"placement drives.\n# Resume policy\nInstitute B allows two-page resumes.\n")


@pytest.fixture
def live(monkeypatch, session, make_tenant, make_user, token_header):
    monkeypatch.setattr(settings, "AI_WORKER_URL", LIVE)
    monkeypatch.setattr(settings, "AI_WORKER_TOKEN", os.environ.get("CAREER_LIVE_WORKER_TOKEN", ""))
    a, b = make_tenant("live-a", name="Live A"), make_tenant("live-b", name="Live B")
    U = models.UserRole
    users = {"tpo_a": make_user("tpo@la.dev", role=U.tpo, tenant=a), "tpo_b": make_user("tpo@lb.dev", role=U.tpo, tenant=b),
             "s_a": make_user("s@la.dev", tenant=a)}
    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_ENABLED", True)
    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_TENANT_IDS", f"{a.id},{b.id}")
    career_router._reset_rate_limits()

    class W:
        pass

    w = W()
    w.a, w.b = a, b
    w.h = {k: token_header(u.email) for k, u in users.items()}
    return w


def _upload(client, h, name, data):
    r = client.post(f"{C}/knowledge/documents", headers=h, files={"file": (name, data, "text/markdown")},
                    data={"title": name, "category": "policy"})
    assert r.status_code == 201, r.text
    return r.json()


def test_live_rag_isolation_and_lifecycle(client, live):
    da = _upload(client, live.h["tpo_a"], "a.md", DOC_A)
    db_ = _upload(client, live.h["tpo_b"], "b.md", DOC_B)
    for h, d in ((live.h["tpo_a"], da), (live.h["tpo_b"], db_)):
        got = client.get(f"{C}/knowledge/documents/{d['id']}", headers=h).json()
        assert got["status"] == "indexed", got
        assert got["embed_model"]
    status = client.get(f"{C}/knowledge/status", headers=live.h["tpo_a"]).json()
    assert status["vector_store"]["ready"] and status["vector_store"]["points"] >= 1
    assert status["vector_store"]["collection"].startswith("zz_test_")
    q = {"query": "What attendance do I need to register for campus placement drives?"}
    ra = client.post(f"{C}/knowledge/search", json=q, headers=live.h["tpo_a"]).json()
    rb = client.post(f"{C}/knowledge/search", json=q, headers=live.h["tpo_b"]).json()
    assert ra["passages"] and {p["document_id"] for p in ra["passages"]} == {da["id"]}
    assert rb["passages"] and {p["document_id"] for p in rb["passages"]} == {db_["id"]}
    assert "75 percent" in ra["passages"][0]["snippet"] and "60 percent" in rb["passages"][0]["snippet"]
    # Irrelevant question: nothing passes the relevance threshold.
    none = client.post(f"{C}/knowledge/search", json={"query": "lattice quantum chromodynamics gluon"}, headers=live.h["tpo_a"]).json()
    assert none["passages"] == []
    # Re-index keeps exactly one current version.
    assert client.post(f"{C}/knowledge/documents/{da['id']}/reprocess", headers=live.h["tpo_a"]).status_code == 200
    again = client.post(f"{C}/knowledge/search", json=q, headers=live.h["tpo_a"]).json()
    assert {p["document_id"] for p in again["passages"]} == {da["id"]}
    # Mentor: grounded answer with credentials, otherwise a safe 503 with nothing saved.
    client.put(f"{C}/consent", json={"ai_processing": True, "notice_version": "2026-12-01"}, headers=live.h["s_a"])
    r = client.post(f"{C}/mentor/ask", json=q | {"question": q["query"]}, headers=live.h["s_a"])
    if r.status_code == 200:
        assert {c["document_id"] for c in r.json()["citations"]} <= {da["id"]}
    else:
        assert r.status_code == 503 and "unavailable" in r.json()["detail"].lower()
        assert client.get(f"{C}/mentor/conversations", headers=live.h["s_a"]).json() == []
    # Delete removes the vectors: B's search unaffected, A's empty.
    assert client.delete(f"{C}/knowledge/documents/{da['id']}", headers=live.h["tpo_a"]).status_code == 204
    assert client.post(f"{C}/knowledge/search", json=q, headers=live.h["tpo_a"]).json()["passages"] == []
    assert client.post(f"{C}/knowledge/search", json=q, headers=live.h["tpo_b"]).json()["passages"]
    assert client.delete(f"{C}/knowledge/documents/{db_['id']}", headers=live.h["tpo_b"]).status_code == 204
    assert client.get(f"{C}/knowledge/status", headers=live.h["tpo_b"]).json()["vector_store"]["points"] == 0
