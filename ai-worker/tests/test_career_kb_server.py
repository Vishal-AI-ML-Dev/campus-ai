"""CA-08 knowledge base against a REAL Qdrant server (opt-in).

Same isolation checks as test_career_kb.py, plus what only a server does:
payload indexes, network round-trips and a connection failure.

Gated: runs only when CAREER_QDRANT_TEST_URL is set. It uses a unique
collection prefix ``zz_test_ca08_<random>`` and deletes its own collection at
the end, so it can never touch owner collections (``career_kb``, faces, ...).
Use a disposable server, e.g.:

    docker run -d --rm --name ca08-qdrant-test -p 6343:6333 qdrant/qdrant:v1.18.3
    CAREER_QDRANT_TEST_URL=http://127.0.0.1:6343 pytest tests/test_career_kb_server.py
"""

from __future__ import annotations

import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import career_kb  # noqa: E402

TEST_URL = os.environ.get("CAREER_QDRANT_TEST_URL", "")
pytestmark = pytest.mark.skipif(not TEST_URL, reason="CAREER_QDRANT_TEST_URL not set (needs a disposable Qdrant)")

A, B = 101, 202


def _chunks(texts, base_id):
    return [{"chunk_id": base_id + i, "chunk_index": i, "page": i + 1, "section": None, "title": "Doc",
             "category": "policy", "text": t} for i, t in enumerate(texts)]


@pytest.fixture
def kb(monkeypatch):
    from qdrant_client import QdrantClient

    prefix = f"zz_test_ca08_{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("CAREER_COLLECTION_PREFIX", prefix)
    monkeypatch.setenv("QDRANT_URL", TEST_URL)
    client = QdrantClient(url=TEST_URL, timeout=10)
    career_kb._reset_for_tests(client, career_kb.HashEmbedder(384))
    name = career_kb.collection_name()
    assert name.startswith("zz_test_ca08_")
    yield career_kb
    try:
        client.delete_collection(name)
    finally:
        career_kb._reset_for_tests()


def test_server_isolation_update_delete(kb):
    kb.index_document(A, 1, 1, _chunks(["Institute A: 75 percent attendance is required for placement drives."], 10))
    kb.index_document(B, 2, 1, _chunks(["Institute B: 60 percent attendance is required for placement drives."], 20))
    q = "attendance required for placement drives"
    assert {h["document_id"] for h in kb.search(A, q, 10, 0.0)} == {1}
    assert {h["document_id"] for h in kb.search(B, q, 10, 0.0)} == {2}
    # Update: a new version replaces the old vectors.
    kb.index_document(A, 1, 2, _chunks(["Institute A: 80 percent attendance is required for placement drives."], 30))
    hits = kb.search(A, q, 10, 0.0)
    assert [h["processing_version"] for h in hits] == [2] and hits[0]["chunk_id"] == 30
    # Institute B cannot delete institute A's vectors (delete is tenant + document scoped).
    kb.delete_document(B, 1)
    assert kb.count(A) == 1
    kb.delete_document(A, 1)
    assert kb.count(A) == 0 and kb.count(B) == 1
    # Payload indexes exist on the server.
    info = kb.get_client().get_collection(kb.collection_name())
    assert {"tenant_id", "document_id"} <= set((info.payload_schema or {}).keys())


def test_connection_failure_surfaces_as_error(monkeypatch):
    from qdrant_client import QdrantClient

    career_kb._reset_for_tests(QdrantClient(url="http://127.0.0.1:9", timeout=2), career_kb.HashEmbedder(384))
    try:
        with pytest.raises(Exception):
            career_kb.search(A, "anything", 5, 0.0)
        assert career_kb.status(A)["ready"] is False
    finally:
        career_kb._reset_for_tests()
