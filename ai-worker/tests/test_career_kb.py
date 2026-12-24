"""CA-08 knowledge base: tenant isolation, idempotent (re)indexing, deletion,
model/dimension collections and the /career route contract.

Runs against qdrant-client's in-process engine (real Qdrant filter semantics,
no server) with the deterministic hash embedder. The same checks run against a
REAL Qdrant server in test_career_kb_server.py (opt-in).
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from qdrant_client import QdrantClient  # noqa: E402

import career_kb  # noqa: E402

A, B = 101, 202

# Deliberately near-identical documents in two institutes.
DOC_A = [
    "Institute A placement policy: students need 75 percent attendance to register for campus drives.",
    "Institute A resume guideline: keep the resume to one page and list verified projects first.",
]
DOC_B = [
    "Institute B placement policy: students need 60 percent attendance to register for campus drives.",
    "Institute B resume guideline: a two page resume is allowed for postgraduate students.",
]


def _chunks(texts, base_id):
    return [
        {"chunk_id": base_id + i, "chunk_index": i, "page": i + 1, "section": "Policy", "title": "Handbook",
         "category": "policy", "text": t}
        for i, t in enumerate(texts)
    ]


@pytest.fixture
def kb(monkeypatch):
    monkeypatch.setenv("CAREER_EMBED_PROVIDER", "hash")
    career_kb._reset_for_tests(QdrantClient(location=":memory:"), career_kb.HashEmbedder(384))
    yield career_kb
    career_kb._reset_for_tests()


def test_search_never_crosses_tenants(kb):
    kb.index_document(A, 1, 1, _chunks(DOC_A, 10))
    kb.index_document(B, 2, 1, _chunks(DOC_B, 20))
    q = "how much attendance is needed to register for campus placement drives"
    hits_a = kb.search(A, q, 10, 0.0)
    hits_b = kb.search(B, q, 10, 0.0)
    assert hits_a and hits_b
    assert {h["document_id"] for h in hits_a} == {1}
    assert {h["document_id"] for h in hits_b} == {2}
    assert hits_a[0]["chunk_id"] == 10  # the attendance chunk ranks first
    # An institute with no documents gets nothing (never another institute's data).
    assert kb.search(303, q, 10, 0.0) == []


def test_missing_or_invalid_tenant_fails_closed(kb):
    kb.index_document(A, 1, 1, _chunks(DOC_A, 10))
    for bad in (0, -1, None, True, "101"):
        with pytest.raises(ValueError):
            kb.search(bad, "attendance", 5, 0.0)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            kb.delete_document(bad, 1)  # type: ignore[arg-type]


def test_delete_is_scoped_to_tenant_and_document(kb):
    kb.index_document(A, 1, 1, _chunks(DOC_A, 10))
    kb.index_document(B, 1, 1, _chunks(DOC_B, 20))  # same document id, other institute
    kb.delete_document(B, 1)
    assert kb.count(B) == 0
    assert kb.count(A) == 2  # institute A untouched although the document id is the same


def test_reindex_replaces_old_vectors_idempotently(kb):
    kb.index_document(A, 1, 1, _chunks(DOC_A, 10))
    kb.index_document(A, 1, 1, _chunks(DOC_A, 10))  # same job twice
    assert kb.count(A) == 2
    kb.index_document(A, 1, 2, _chunks(DOC_A[:1], 30))  # new version, fewer chunks
    assert kb.count(A) == 1
    hits = kb.search(A, "attendance campus drives", 5, 0.0)
    assert [h["processing_version"] for h in hits] == [2]


def test_min_score_filters_irrelevant_passages(kb):
    kb.index_document(A, 1, 1, _chunks(DOC_A, 10))
    assert kb.search(A, "quantum chromodynamics lattice gauge", 5, 0.3) == []


def test_collection_is_per_model_and_dimension(kb):
    name_384 = kb.collection_name(career_kb.HashEmbedder(384))
    name_128 = kb.collection_name(career_kb.HashEmbedder(128))
    assert name_384 != name_128
    assert name_384.endswith("__384") and name_128.endswith("__128")
    assert "career_kb" != name_384  # the legacy global collection is never used


def test_legacy_collection_is_not_touched(kb):
    client = career_kb.get_client()
    from qdrant_client.models import Distance, PointStruct, VectorParams

    client.create_collection("career_kb", vectors_config=VectorParams(size=4, distance=Distance.COSINE))
    client.upsert("career_kb", points=[PointStruct(id=1, vector=[1, 0, 0, 0], payload={"x": 1})])
    kb.index_document(A, 1, 1, _chunks(DOC_A, 10))
    kb.delete_document(A, 1)
    assert client.count("career_kb").count == 1


def test_production_refuses_hash_embedder(monkeypatch):
    s = career_kb.CareerKBSettings(ENVIRONMENT="production", CAREER_EMBED_PROVIDER="hash")
    assert career_kb.production_issue(s)
    s = career_kb.CareerKBSettings(ENVIRONMENT="production", CAREER_EMBED_PROVIDER="fastembed")
    assert career_kb.production_issue(s) is None


def test_routes_validate_tenant(kb):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import career

    app = FastAPI()
    app.include_router(career.router)
    c = TestClient(app)
    assert c.post("/career/kb/search", json={"tenant_id": 0, "query": "x"}).status_code == 422
    assert c.post("/career/kb/search", json={"query": "x"}).status_code == 422
    assert c.post("/career/kb/delete", json={"tenant_id": -5, "document_id": 1}).status_code == 422
    r = c.post("/career/kb/index", json={"tenant_id": A, "document_id": 1, "processing_version": 1,
                                         "chunks": _chunks(DOC_A, 10)})
    assert r.status_code == 200 and r.json()["indexed"] == 2
    r = c.post("/career/kb/search", json={"tenant_id": B, "query": "attendance campus drives", "min_score": 0})
    assert r.status_code == 200 and r.json()["hits"] == []
    r = c.post("/career/kb/search", json={"tenant_id": A, "query": "attendance campus drives", "min_score": 0})
    assert r.json()["hits"][0]["document_id"] == 1
    assert c.get("/career/kb/status", params={"tenant_id": A}).json()["points"] == 2


def test_production_refuses_test_generator():
    s = career_kb.CareerKBSettings(ENVIRONMENT="production", CAREER_EMBED_PROVIDER="fastembed", CAREER_TEST_LLM="extractive")
    assert "CAREER_TEST_LLM" in career_kb.production_issue(s)
    assert career_kb.production_issue(career_kb.CareerKBSettings(ENVIRONMENT="test", CAREER_TEST_LLM="extractive")) is None


def test_extractive_test_generator_cites_only_given_passages(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import career

    monkeypatch.setenv("CAREER_TEST_LLM", "extractive")
    monkeypatch.setenv("ENVIRONMENT", "test")
    career_kb.get_settings.cache_clear()
    app = FastAPI()
    app.include_router(career.router)
    c = TestClient(app)
    p = {"ref": "S1", "title": "Handbook", "text": "Students need 75 percent attendance. Other text."}
    r = c.post("/career/mentor/answer", json={"question": "attendance?", "passages": [p]}).json()
    assert r["used_sources"] == ["S1"] and "[S1]" in r["answer"] and "75 percent" in r["answer"]
    r = c.post("/career/mentor/answer", json={"question": "hostel?", "passages": []}).json()
    assert r["used_sources"] == [] and r["knowledge_status"] == "not_in_sources"
    r = c.post("/career/resume/rewrite", json={"kind": "description", "facts": {"title": "x"}, "text": "built an api"}).json()
    assert r["suggestion"] == "Built an api."
    # In production the switch is ignored even if set (and boot refuses it).
    monkeypatch.setenv("ENVIRONMENT", "production")
    career_kb.get_settings.cache_clear()
    assert career._test_llm() == ""
    career_kb.get_settings.cache_clear()
