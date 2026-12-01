"""CA-08 AI Career Intelligence on real Postgres (FORCE RLS, NOBYPASSRLS role).

Opt-in (skipped without RLS_TEST_DATABASE_URL; see conftest.py for the
fail-closed safety gate). Proves against the real database, as app_user:

* knowledge documents and chunks are tenant-stamped; another institute's GUC
  (or no GUC) sees none of them; institute B cannot read, re-index or delete
  institute A's document through the API (404);
* the mentor stores citations under RLS; another student / institute gets 404;
* consent, résumé drafts, ATS analyses, proof history and roadmaps work on
  Postgres JSON columns and are invisible to other institutes;
* the composite (student_id, tenant_id) FK refuses a row that points at another
  institute's student, and RLS WITH CHECK refuses a row stamped for another
  institute;
* deleting a document removes its chunks; deleting the tenants (fixture
  teardown) cascades every CA-08 row.

The AI worker is a fake (tenant-filtered in-memory vectors + scripted LLM);
real Qdrant isolation is tested in ai-worker/tests/test_career_kb*.py.
"""

from __future__ import annotations

import math
import re
from collections import Counter

import pytest
from sqlalchemy.exc import DBAPIError

from flowkit import _d

CA = "/v1/career"
NOTICE = "2026-12-01"
TABLES = ("career_ai_consents", "career_knowledge_documents", "career_knowledge_chunks", "career_message_annotations",
          "career_resume_drafts", "career_ats_analyses", "career_proof_assessments", "career_roadmaps")


class _Resp:
    def __init__(self, data):
        self._data, self.status_code = data, 200

    def json(self):
        return self._data


def _vec(t):
    return Counter(w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2)


class FakeWorker:
    def __init__(self):
        self.points = {}
        self.calls = []

    def retry_with(self, **_):
        return self

    def __call__(self, method, path, *, timeout=None, json=None, headers=None):
        self.calls.append((path, json))
        if path == "/career/kb/index":
            self.points[(json["tenant_id"], json["document_id"])] = [dict(c, v=json["processing_version"]) for c in json["chunks"]]
            return _Resp({"indexed": len(json["chunks"]), "collection": "fake", "embed_model": "fake"})
        if path == "/career/kb/delete":
            self.points.pop((json["tenant_id"], json["document_id"]), None)
            return _Resp({"deleted": True})
        if path == "/career/kb/search":
            q, hits = _vec(json["query"]), []
            for (t, d), chunks in self.points.items():
                if t != json["tenant_id"]:
                    continue
                for c in chunks:
                    v = _vec(c["text"])
                    s = sum(q[k] * v[k] for k in q) / (math.sqrt(sum(x * x for x in q.values())) * math.sqrt(sum(x * x for x in v.values())) or 1)
                    if s >= json["min_score"]:
                        hits.append({"document_id": d, "chunk_id": c["chunk_id"], "chunk_index": c["chunk_index"],
                                     "processing_version": c["v"], "score": s})
            return _Resp({"hits": sorted(hits, key=lambda h: -h["score"])[: json["top_k"]]})
        if path.startswith("/career/kb/status"):
            return _Resp({"ready": True})
        if path == "/career/mentor/answer":
            refs = [p["ref"] for p in json["passages"]]
            # R22: a cited sentence must restate what the passage says (a bare "Answer [S1]." is rejected).
            first = json["passages"][0]["text"].split("\n")[-1].strip() if refs else ""
            return _Resp({"answer": f"{first} [{refs[0]}]." if refs else "General guidance: practise.",
                          "used_sources": refs[:1], "knowledge_status": "answered_from_sources", "provider": "fake",
                          "format": "json"})
        if path == "/career/resume/rewrite":
            return _Resp({"suggestion": "Built a library API.", "provider": "fake"})
        raise AssertionError(f"unexpected worker call {path}")


@pytest.fixture
def career(monkeypatch, campus):
    import ai_client
    import career_client
    from app.core.config import settings
    from app.routers import career_intelligence as router

    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_ENABLED", True)
    monkeypatch.setattr(settings, "AI_CAREER_INTELLIGENCE_TENANT_IDS", f"{campus.a.tenant},{campus.b.tenant}")
    fake = FakeWorker()
    monkeypatch.setattr(career_client, "_worker_request", fake)
    monkeypatch.setattr(ai_client, "_worker_request", fake)
    router._reset_rate_limits()
    campus.fake = fake
    return campus


def _ok(r, code=200):
    assert r.status_code == code, _d(r)
    return r.json() if r.content else None


def _upload(actor, name, text, title):
    return actor.client.post(f"{CA}/knowledge/documents", files={"file": (name, text.encode(), "text/markdown")},
                             data={"title": title, "category": "policy"})


def test_knowledge_documents_are_tenant_isolated_under_rls(career, sql):
    a, b = career.a, career.b
    da = _ok(_upload(a.tpo, "a.md", "# Policy\nInstitute A requires 75 percent attendance for placement drives.", "A rules"), 201)
    db_ = _ok(_upload(b.tpo, "b.md", "# Policy\nInstitute B requires 60 percent attendance for placement drives.", "B rules"), 201)
    assert _ok(a.tpo.client.get(f"{CA}/knowledge/documents/{da['id']}"))["status"] == "indexed"
    # Database: rows stamped with the owning tenant; invisible to the other tenant and without a GUC.
    assert sql("SELECT tenant_id FROM career_knowledge_documents", tenant=a.tenant) == [{"tenant_id": a.tenant}]
    assert sql("SELECT count(*) AS n FROM career_knowledge_chunks WHERE document_id = :d", {"d": da["id"]}, tenant=b.tenant)[0]["n"] == 0
    assert sql("SELECT count(*) AS n FROM career_knowledge_documents")[0]["n"] == 0
    assert sql("SELECT count(*) AS n FROM career_knowledge_chunks", tenant=a.tenant)[0]["n"] >= 1
    # API: B cannot touch A's document; vectors untouched.
    for r in (b.tpo.client.get(f"{CA}/knowledge/documents/{da['id']}"),
              b.tpo.client.post(f"{CA}/knowledge/documents/{da['id']}/reprocess"),
              b.tpo.client.delete(f"{CA}/knowledge/documents/{da['id']}")):
        assert r.status_code == 404, _d(r)
    assert (a.tenant, da["id"]) in career.fake.points
    assert [d["id"] for d in _ok(b.tpo.client.get(f"{CA}/knowledge/documents"))] == [db_["id"]]
    # Students and teachers cannot manage documents.
    assert a.student.client.get(f"{CA}/knowledge/documents").status_code == 403
    assert _upload(a.teacher, "t.md", "# x\nteacher upload attempt text", "t").status_code == 403
    # RLS WITH CHECK: a row stamped for institute B cannot be written under A's GUC.
    with pytest.raises(DBAPIError):
        sql("INSERT INTO career_knowledge_documents (tenant_id, title, category, filename, file_type, size_bytes, sha256) "
            "VALUES (:t, 'x', 'policy', 'x.md', 'md', 1, 'abc')", {"t": b.tenant}, tenant=a.tenant)
    # Delete removes chunks too.
    assert a.tpo.client.delete(f"{CA}/knowledge/documents/{da['id']}").status_code == 204
    assert sql("SELECT count(*) AS n FROM career_knowledge_chunks WHERE document_id = :d", {"d": da["id"]}, tenant=a.tenant)[0]["n"] == 0


def test_mentor_citations_and_conversation_isolation(career, sql):
    a, b = career.a, career.b
    da = _ok(_upload(a.tpo, "a.md", "# Policy\nInstitute A requires 75 percent attendance for placement drives.", "A rules"), 201)
    _ok(_upload(b.tpo, "b.md", "# Policy\nInstitute B requires 60 percent attendance for placement drives.", "B rules"), 201)
    s = a.student.client
    assert s.post(f"{CA}/mentor/ask", json={"question": "attendance?"}).status_code == 403  # no consent
    _ok(s.put(f"{CA}/consent", json={"ai_processing": True, "notice_version": NOTICE}))
    ans = _ok(s.post(f"{CA}/mentor/ask", json={"question": "how much attendance for placement drives"}))
    assert ans["grounding"] == "grounded" and [c["document_id"] for c in ans["citations"]] == [da["id"]]
    assert sql("SELECT grounding FROM career_message_annotations", tenant=a.tenant) == [{"grounding": "grounded"}]
    assert sql("SELECT count(*) AS n FROM career_message_annotations", tenant=b.tenant)[0]["n"] == 0
    cid = ans["conversation_id"]
    for other in (a.student2, b.student):
        assert other.client.get(f"{CA}/mentor/conversations/{cid}").status_code == 404
    assert a.tpo.client.get(f"{CA}/mentor/conversations/{cid}").status_code == 403
    _ok(s.delete(f"{CA}/mentor/conversations/{cid}"), 204)
    assert sql("SELECT count(*) AS n FROM career_message_annotations", tenant=a.tenant)[0]["n"] == 0


def test_student_tools_on_postgres_and_composite_fk(career, sql):
    a, b = career.a, career.b
    s = a.student.client
    _ok(a.student.client.post("/v1/skills", json={"name": "Python"}), 201)
    proof = _ok(s.get(f"{CA}/proof"))
    assert proof["skills"][0]["skill"] == "Python" and proof["skills"][0]["strength"] == "weak"
    assert _ok(s.post(f"{CA}/proof/assess"))["saved"] is True
    cv = _ok(s.post(f"{CA}/resumes", json={"title": "CV"}), 201)
    upd = _ok(s.put(f"{CA}/resumes/{cv['id']}", json={"version": 1, "title": "CV 2", "template": "modern",
                                                       "sections": cv["sections"]}))
    assert upd["version"] == 2
    pdf = s.get(f"{CA}/resumes/{cv['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    jd = "Backend developer. Requirements: Python and SQL are required. Must know Git and REST APIs."
    an = _ok(s.post(f"{CA}/ats/analyze", json={"resume_draft_id": cv["id"], "job_description": jd}), 201)
    rm = _ok(s.post(f"{CA}/roadmaps", json={"goal_key": "backend"}), 201)
    _ok(s.patch(f"{CA}/roadmaps/{rm['id']}/tasks/learn:sql", json={"done": True, "version": rm["version"]}))
    assert _ok(s.get(f"{CA}/roadmaps/{rm['id']}"))["progress"]["done"] == 1
    # Other institute / other student never see these rows.
    for t in TABLES:
        assert sql(f"SELECT count(*) AS n FROM {t}", tenant=b.tenant)[0]["n"] == 0, t
    assert b.student.client.get(f"{CA}/resumes/{cv['id']}").status_code == 404
    assert a.student2.client.get(f"{CA}/ats/analyses/{an['id']}").status_code == 404
    assert a.student2.client.get(f"{CA}/roadmaps/{rm['id']}").status_code == 404
    # Composite FK: institute A's row for institute B's student is refused by the database.
    with pytest.raises(DBAPIError):
        sql("INSERT INTO career_resume_drafts (tenant_id, student_id, title, template, sections, version) "
            "VALUES (:t, :s, 'x', 'classic', '[]', 1)", {"t": a.tenant, "s": b.student.id}, tenant=a.tenant)
    # Students' AI data is deletable and only their own.
    out = _ok(s.delete(f"{CA}/data?scope=everything"))
    assert out["deleted"]["resume_drafts"] == 1 and out["deleted"]["roadmaps"] == 1
    assert sql("SELECT count(*) AS n FROM career_resume_drafts", tenant=a.tenant)[0]["n"] == 0


def test_flag_off_is_404_on_postgres(campus):
    for actor in (campus.a.student, campus.a.tpo):
        assert actor.client.get(f"{CA}/access").status_code == 404
