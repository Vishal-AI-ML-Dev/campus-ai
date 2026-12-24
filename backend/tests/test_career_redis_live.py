"""CA-08 indexing through a REAL Redis/RQ queue (opt-in, skipped by default).

Backend in-process (SQLite test DB) with REDIS_URL pointing at a DISPOSABLE
Redis; jobs are consumed by a SEPARATE Python process (RQ SimpleWorker with the
timer-based timeout, because RQ's forking Worker used by ``worker.py`` cannot run
on Windows) that talks to a real AI worker (fastembed) and a disposable Qdrant.
No LLM call is made.

    CA08_REDIS_TEST_URL=redis://127.0.0.1:6393/0 CAREER_LIVE_WORKER_URL=http://127.0.0.1:8108 \
    CAREER_LIVE_WORKER_TOKEN=<token> pytest tests/test_career_redis_live.py

The Redis database is FLUSHED: only a throwaway local instance is accepted.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

import app.models as models
import jobs
from app.core.config import settings
from app.routers import career_intelligence as career_router
from app.services import career_rag

REDIS_T = os.environ.get("CA08_REDIS_TEST_URL", "")
LIVE = os.environ.get("CAREER_LIVE_WORKER_URL", "")
pytestmark = pytest.mark.skipif(not (REDIS_T and LIVE),
                                reason="CA08_REDIS_TEST_URL and CAREER_LIVE_WORKER_URL needed (disposable Redis + worker)")
C = "/v1/career"
BACKEND = Path(__file__).resolve().parents[1]
DEAD = "http://127.0.0.1:9"

CONSUMER = """
import jobs
from rq import SimpleWorker
from rq.timeouts import TimerDeathPenalty

class W(SimpleWorker):
    death_penalty_class = TimerDeathPenalty

ok = W([jobs.QUEUE_NAME], connection=jobs.get_redis()).work(burst=True, with_scheduler=False)
print("CONSUMER_DONE", ok)
"""


def _doc(i):
    return (f"# Placement rule {i}\nInstitute rule {i}: students in zz redis test {i} need {60 + i} percent "
            f"attendance to register for drives.\n").encode()


@pytest.fixture
def env(monkeypatch, session, make_tenant, make_user, token_header):
    from redis import Redis

    u = urlparse(REDIS_T)
    assert u.hostname in ("127.0.0.1", "localhost") and u.port and u.port != 6379, "disposable local Redis only"
    r = Redis.from_url(REDIS_T)
    foreign = [k for k in r.scan_iter(count=500) if not k.startswith(b"rq:")]
    assert not foreign, "Redis DB holds non-RQ keys - refusing to flush it"
    r.flushdb()
    monkeypatch.setattr(settings, "REDIS_URL", REDIS_T)
    monkeypatch.setattr(settings, "AI_WORKER_URL", LIVE)
    monkeypatch.setattr(settings, "AI_WORKER_TOKEN", os.environ.get("CAREER_LIVE_WORKER_TOKEN", ""))
    a, b = make_tenant("zz-redis-a", name="ZZ Redis A"), make_tenant("zz-redis-b", name="ZZ Redis B")
    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_ENABLED", True)
    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_TENANT_IDS", f"{a.id},{b.id}")
    U = models.UserRole
    make_user("tpo@zz-redis-a.dev", role=U.tpo, tenant=a)
    make_user("tpo@zz-redis-b.dev", role=U.tpo, tenant=b)
    career_router._reset_rate_limits()
    jobs._reset()

    class E:
        pass

    e = E()
    e.r, e.a, e.b = r, a, b
    e.ha, e.hb = token_header("tpo@zz-redis-a.dev"), token_header("tpo@zz-redis-b.dev")
    yield e
    jobs._reset()
    r.flushdb()


def _queue():
    from rq import Queue

    return Queue(jobs.QUEUE_NAME, connection=jobs.get_redis())


def _drain(worker_url: str = LIVE) -> None:
    """Run a separate consumer process until the queue is empty."""
    env = {**os.environ, "REDIS_URL": REDIS_T, "AI_WORKER_URL": worker_url,
           "AI_WORKER_TOKEN": os.environ.get("CAREER_LIVE_WORKER_TOKEN", ""), "ENVIRONMENT": "test",
           "AI_GOVERNANCE_ENABLED": "false", "PYTHONPATH": str(BACKEND)}
    proc = subprocess.run([sys.executable, "-c", CONSUMER], cwd=BACKEND, env=env, capture_output=True, text=True,
                          timeout=300)
    assert proc.returncode == 0 and "CONSUMER_DONE" in proc.stdout, proc.stdout[-1500:] + proc.stderr[-3000:]


def _upload(client, h, name, data):
    r = client.post(f"{C}/knowledge/documents", headers=h, files={"file": (name, data, "text/markdown")},
                    data={"title": name, "category": "policy"})
    assert r.status_code == 201, r.text
    return r.json()


def _get(client, h, doc_id):
    return client.get(f"{C}/knowledge/documents/{doc_id}", headers=h).json()


def _search(client, h, q):
    return client.post(f"{C}/knowledge/search", json={"query": q}, headers=h).json()["passages"]


def test_redis_queue_indexing_lifecycle(client, env, session):
    q = _queue()
    # 1. Enqueue: upload returns at once, nothing runs in the web process.
    da = _upload(client, env.ha, "a.md", _doc(1))
    db_ = _upload(client, env.hb, "b.md", _doc(2))
    assert _get(client, env.ha, da["id"])["status"] == "uploaded"
    assert q.count == 2
    assert q.jobs[0].func_name == "app.services.career_rag.index_document_job"
    assert q.jobs[0].retries_left == 3  # RQ retry policy attached (jobs._retry)
    assert _search(client, env.ha, "attendance to register for drives") == []
    # 2. Duplicate request while queued is refused by the API (no second job).
    assert client.post(f"{C}/knowledge/documents/{da['id']}/reprocess", headers=env.ha).status_code == 409
    assert q.count == 2
    # 3. Durable across a consumer restart: a fresh connection still sees every job.
    from redis import Redis
    from rq import Queue

    assert Queue(jobs.QUEUE_NAME, connection=Redis.from_url(REDIS_T)).count == 2
    _drain()
    assert q.count == 0
    a = _get(client, env.ha, da["id"])
    b = _get(client, env.hb, db_["id"])
    assert (a["status"], a["processing_version"], a["attempts"]) == ("indexed", 1, 1)
    assert (b["status"], b["attempts"]) == ("indexed", 1)
    # 4. Tenant isolation through the queue path.
    pa = _search(client, env.ha, "attendance to register for drives")
    pb = _search(client, env.hb, "attendance to register for drives")
    assert pa and {p["document_id"] for p in pa} == {da["id"]}
    assert pb and {p["document_id"] for p in pb} == {db_["id"]}
    points_a = client.get(f"{C}/knowledge/status", headers=env.ha).json()["vector_store"]["points"]
    # 5. Re-index: version 2 queued; a second request while queued is refused; replayed
    #    stale (v1), duplicate (v2) and wrong-tenant jobs are no-ops.
    assert client.post(f"{C}/knowledge/documents/{da['id']}/reprocess", headers=env.ha).status_code == 200
    assert client.post(f"{C}/knowledge/documents/{da['id']}/reprocess", headers=env.ha).status_code == 409
    assert q.count == 1
    for _ in range(2):
        q.enqueue(career_rag.index_document_job, args=(da["id"], env.a.id, 1))  # stale version
    q.enqueue(career_rag.index_document_job, args=(da["id"], env.b.id, 2))  # wrong tenant
    _drain()
    a = _get(client, env.ha, da["id"])
    assert (a["status"], a["processing_version"], a["attempts"]) == ("indexed", 2, 2)  # one claim per version
    q.enqueue(career_rag.index_document_job, args=(da["id"], env.a.id, 2))  # duplicate of the done job
    _drain()
    assert _get(client, env.ha, da["id"])["attempts"] == 2
    assert client.get(f"{C}/knowledge/status", headers=env.ha).json()["vector_store"]["points"] == points_a
    # 6. Failure is visible and retryable: consumer cannot reach the AI worker.
    dc = _upload(client, env.ha, "c.md", _doc(3))
    _drain(worker_url=DEAD)
    c = _get(client, env.ha, dc["id"])
    assert c["status"] == "failed" and "unavailable" in (c["error_message"] or "").lower() and c["can_retry"]
    assert client.post(f"{C}/knowledge/documents/{dc['id']}/retry", headers=env.ha).status_code == 200
    assert q.count == 1
    _drain()
    c = _get(client, env.ha, dc["id"])
    assert c["status"] == "indexed" and c["attempts"] == 2
    # 7. Deleted while a job is queued: the job is a no-op, no vectors come back.
    assert client.post(f"{C}/knowledge/documents/{db_['id']}/reprocess", headers=env.hb).status_code == 200
    assert client.delete(f"{C}/knowledge/documents/{db_['id']}", headers=env.hb).status_code == 204
    assert q.count == 1
    _drain()
    assert client.get(f"{C}/knowledge/status", headers=env.hb).json()["vector_store"]["points"] == 0
    assert _search(client, env.hb, "attendance to register for drives") == []
    # 8. Queue outage: Redis unreachable -> enqueue falls back to in-process, nothing is lost.
    jobs._reset()
    from app.core.config import settings as s

    s.REDIS_URL = "redis://127.0.0.1:6399/0"  # nothing listens there (restored by monkeypatch)
    dd = _upload(client, env.ha, "d.md", _doc(4))
    assert _get(client, env.ha, dd["id"])["status"] == "indexed"
    # Cleanup of vectors for this test's tenants.
    for d in (da, dc, dd):
        assert client.delete(f"{C}/knowledge/documents/{d['id']}", headers=env.ha).status_code == 204
    assert client.get(f"{C}/knowledge/status", headers=env.ha).json()["vector_store"]["points"] == 0
