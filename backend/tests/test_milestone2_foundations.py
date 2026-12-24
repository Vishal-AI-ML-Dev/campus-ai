"""Milestone 2, batch 1: logout, AI consent, database outages, migration readiness."""

import httpx
import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

import ai_client
from app import models
from app.core.config import Settings, settings
from app.core.db import _connect_args
from app.core.security import create_access_token
from app.observability import health
from app.observability.db_errors import _is_database_outage, register_database_exception_handlers
from app.services import career_intelligence as ci

PW = "secret123"


def _login(client, email):
    r = client.post("/auth/login", data={"username": email, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# --- logout ends the access token ----------------------------------------------------
def test_logout_stops_the_access_token_of_that_login_only(client, make_user):
    make_user("out@x.edu")
    phone = _login(client, "out@x.edu")
    client.cookies.clear()
    laptop = _login(client, "out@x.edu")
    refreshed = client.post("/v1/auth/refresh")  # rotation keeps the same login session
    laptop2 = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}

    assert client.post("/v1/auth/logout").status_code in (200, 204)
    client.cookies.clear()
    assert client.get("/auth/me", headers=laptop).status_code == 401
    assert client.get("/auth/me", headers=laptop2).status_code == 401
    assert client.get("/auth/me", headers=phone).status_code == 200


def test_token_without_a_session_id_still_works(client, make_user):
    user = make_user("legacy@x.edu")
    h = {"Authorization": f"Bearer {create_access_token(str(user.id), 0)}"}
    assert client.get("/auth/me", headers=h).status_code == 200


# --- AI consent ----------------------------------------------------------------------
AI_CALLS = (
    ("/mentor/chat", {"question": "hello"}),
    ("/mentor/chat/stream", {"question": "hello"}),
    ("/resume/generate", {}),
    ("/resume/ats-score", {"resume_text": "x" * 60, "job_description": "y" * 60}),
)


@pytest.fixture
def no_worker(monkeypatch):
    """Any call to the AI worker is recorded; it must not happen without consent."""
    calls = []

    def _refuse(*a, **k):
        calls.append(a)
        raise httpx.ConnectError("test: no worker")

    monkeypatch.setattr(httpx, "request", _refuse)
    monkeypatch.setattr(httpx, "stream", _refuse)
    return calls


def test_consent_gate_is_on_by_default():
    assert Settings.model_fields["AI_CONSENT_REQUIRED"].default is True


@pytest.mark.parametrize("path,body", AI_CALLS)
def test_every_ai_route_refuses_without_consent_and_sends_nothing(
    client, make_user, token_header, no_worker, session, path, body
):
    make_user("nc@x.edu")
    r = client.post(path, json=body, headers=token_header("nc@x.edu"))
    assert r.status_code == 403 and "AI consent required" in r.json()["detail"]
    assert no_worker == []
    assert session.query(models.MentorMessage).count() == 0


def test_consent_can_be_given_and_withdrawn_in_any_institute(client, make_user, token_header, session):
    make_user("c@x.edu")
    make_user("other@x.edu")
    h = token_header("c@x.edu")
    client.cookies.clear()
    assert client.get("/ai-consent").status_code == 401
    state = client.get("/ai-consent", headers=h).json()
    assert state["required"] is True and state["ai_processing"] is False
    body = {"ai_processing": True, "profile_context": True, "notice_version": state["notice"]["version"]}
    assert client.put("/ai-consent", json={**body, "notice_version": "old"}, headers=h).status_code == 409
    given = client.put("/ai-consent", json=body, headers=h).json()
    assert given["ai_processing"] and given["profile_context"]
    # It is the caller's own choice only.
    assert client.get("/ai-consent", headers=token_header("other@x.edu")).json()["ai_processing"] is False
    off = client.put("/ai-consent", json={**body, "ai_processing": False, "profile_context": False}, headers=h).json()
    assert off["ai_processing"] is False
    assert client.post("/mentor/chat", json={"question": "hi"}, headers=h).status_code == 403
    assert session.query(models.AuditLog).filter_by(action="career.consent").count() == 2


def test_profile_is_sent_only_when_allowed(client, make_user, token_header, allow_ai, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.routers.mentor.ask_mentor",
        lambda profile, q, h: sent.append(profile) or {"answer": "ok", "provider": "fake"},
    )
    user = make_user("p@x.edu")
    h = token_header("p@x.edu")
    allow_ai(user, profile=False)
    assert client.post("/mentor/chat", json={"question": "hi"}, headers=h).status_code == 200
    assert sent == [{}]
    # The résumé builder is nothing but the profile, so it refuses.
    assert client.post("/resume/generate", json={}, headers=h).status_code == 403
    allow_ai(user, profile=True)
    assert client.post("/mentor/chat", json={"question": "hi"}, headers=h).status_code == 200
    assert "verified_skills" in sent[1]


def test_resume_email_is_added_locally_not_sent(client, make_user, token_header, allow_ai, monkeypatch, session):
    sent = []

    def fake(profile):
        sent.append(profile)
        return {"markdown": "# Test User\n\n## Skills\n- Python", "provider": "fake"}

    monkeypatch.setattr("app.routers.resume.generate_resume", fake)
    user = allow_ai(make_user("mail@x.edu"))
    session.add(models.Skill(student_id=user.id, tenant_id=user.tenant_id, name="Python",
                             status=models.SkillStatus.verified))
    session.commit()
    r = client.post("/resume/generate", json={}, headers=token_header("mail@x.edu"))
    assert r.status_code == 200, r.text
    assert "mail@x.edu" not in repr(sent)
    assert r.json()["markdown"] == "# Test User\n\nmail@x.edu\n\n## Skills\n- Python"


def test_proof_scoring_only_with_consent(make_user, allow_ai, session, monkeypatch):
    asked = []
    monkeypatch.setattr(ai_client, "_request_score", lambda *a, **k: asked.append(k["user_id"]) or 77)
    yes, no = allow_ai(make_user("yes@x.edu")), make_user("no@x.edu")
    ids = {}
    for u in (yes, no):
        s = models.Skill(student_id=u.id, tenant_id=u.tenant_id, name="Docker")
        session.add(s)
        session.commit()
        ids[u.id] = s.id
    project = models.Project(title="P", owner_id=yes.id, tenant_id=yes.tenant_id)
    session.add(project)
    session.flush()
    for u in (yes, no):
        session.add(models.ProjectMember(project_id=project.id, student_id=u.id, tenant_id=u.tenant_id))
    session.commit()

    for u in (yes, no):
        _REAL_SCORE_SKILL(ids[u.id], tenant_id=u.tenant_id)
    ai_client.score_project_members(project.id, tenant_id=yes.tenant_id)
    assert set(asked) == {yes.id}
    session.expire_all()
    assert session.get(models.Skill, ids[yes.id]).ai_score == 77
    assert session.get(models.Skill, ids[no.id]).ai_score is None
    members = {m.student_id: m.ai_score for m in session.query(models.ProjectMember)}
    assert members == {yes.id: 77, no.id: None}
    # A job stamped with another institute never counts as consent.
    assert ci.may_score_proof(session, yes.id, yes.tenant_id + 1) is False


_REAL_SCORE_SKILL = ai_client.score_skill


# --- database outage -> 503, real faults stay 500 -------------------------------------
class _PsycopgError(Exception):
    sqlstate = None


_PsycopgError.__module__ = "psycopg.errors"


def _db_error(state=None, cls=OperationalError, orig=_PsycopgError):
    e = orig("connection to db.internal failed")
    if state:
        e.sqlstate = state
    return cls("SELECT 1", {}, e)


def test_only_connection_failures_count_as_an_outage():
    for state in (None, "08006", "57P01", "57P03"):
        assert _is_database_outage(_db_error(state)) is True, state
    for state in ("40P01", "55P03", "57014", "53100"):
        assert _is_database_outage(_db_error(state)) is False, state
    assert _is_database_outage(_db_error("42P01", ProgrammingError)) is False
    assert _is_database_outage(_db_error(orig=RuntimeError)) is False


@pytest.mark.parametrize("error,status", [
    (_db_error(), 503), (PoolTimeoutError("pool"), 503), (_db_error("40P01"), 500),
])
def test_outage_response(error, status):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.observability.errors import register_exception_handlers

    app = FastAPI()
    register_exception_handlers(app)
    register_database_exception_handlers(app)

    @app.get("/x")
    def _x():
        raise error

    r = TestClient(app, raise_server_exceptions=False).get("/x")
    assert r.status_code == status and "db.internal" not in r.text
    assert (r.headers.get("Retry-After") == "10") is (status == 503)


def test_postgres_connections_have_a_timeout(monkeypatch):
    assert _connect_args("sqlite:///x.db") == {}
    args = _connect_args("postgresql+psycopg://u@h/d")
    assert args["connect_timeout"] == settings.DB_CONNECT_TIMEOUT_SECONDS
    monkeypatch.setattr(settings, "DB_CONNECT_TIMEOUT_SECONDS", 0)  # 0 would mean "wait forever"
    assert _connect_args("postgresql+psycopg://u@h/d")["connect_timeout"] == 2


# --- readiness knows about migrations --------------------------------------------------
class _FakePg:
    """Answers the two queries of the migration check."""

    class dialect:
        name = "postgresql"

    def __init__(self, revisions):
        self.revisions = revisions

    def connect(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, statement):
        table = "to_regclass" in str(statement)
        revisions = self.revisions

        class _R:
            def scalar(self):
                return "alembic_version" if table and revisions is not None else None

            def scalars(self):
                return iter(revisions)

        return _R()


HEAD, KNOWN = health._known_revisions()


@pytest.mark.parametrize("revisions,status,state", [
    ([HEAD], "ok", "current"),
    (["d4f6a8c0e2b3"], "behind", "behind"),
    ([], "behind", "no_migrations"),
    (None, "behind", "no_migrations"),
    (["ffffffffffff"], "ok", "newer"),
])
def test_migration_check(monkeypatch, revisions, status, state):
    monkeypatch.setattr(health, "engine", _FakePg(revisions))
    got = health._check_migrations()
    assert (got["status"], got["state"], got["required"]) == (status, state, True)


def test_not_ready_while_migrations_are_missing(client, monkeypatch):
    monkeypatch.setattr(health, "_check_migrations",
                        lambda: {"status": "behind", "required": True, "state": "behind"})
    r = client.get("/health/ready")
    assert r.status_code == 503 and r.json()["checks"]["migrations"]["status"] == "behind"


def test_unreadable_version_table_does_not_fail_readiness(monkeypatch):
    class _Denied(_FakePg):
        def connect(self):
            raise ProgrammingError("SELECT", {}, Exception("permission denied for db.internal"))

    monkeypatch.setattr(health, "engine", _Denied([]))
    assert health._check_migrations() == {
        "status": "unknown", "required": False, "error": "ProgrammingError"}


# --- storage limits ---------------------------------------------------------------------
def test_signed_upload_refuses_a_file_over_the_limit(client, make_user, token_header, monkeypatch):
    import storage
    from app.routers.files import MAX_UPLOAD_BYTES

    signed = []
    monkeypatch.setattr(storage, "storage_enabled", lambda: True)
    monkeypatch.setattr(storage, "create_signed_upload_url",
                        lambda path: signed.append(path) or {"path": path, "upload_url": "https://s/x", "token": "t"})
    make_user("up@x.edu")
    h = token_header("up@x.edu")
    body = {"filename": "a.pdf", "kind": "proof"}
    too_big = client.post("/files/sign-upload", json={**body, "size_bytes": MAX_UPLOAD_BYTES + 1}, headers=h)
    assert too_big.status_code == 413 and signed == []
    assert client.post("/files/sign-upload", json={**body, "size_bytes": MAX_UPLOAD_BYTES}, headers=h).status_code == 200
    assert client.post("/files/sign-upload", json=body, headers=h).status_code == 200  # older clients


def test_bucket_check_reports_unsafe_settings():
    from app.routers.files import MAX_UPLOAD_BYTES
    from scripts.check_storage_bucket import problems

    assert problems({"public": False, "file_size_limit": MAX_UPLOAD_BYTES}) == []
    assert len(problems({"public": True, "file_size_limit": None})) == 2
    assert len(problems({"file_size_limit": MAX_UPLOAD_BYTES * 2})) == 2  # unknown privacy = unsafe
