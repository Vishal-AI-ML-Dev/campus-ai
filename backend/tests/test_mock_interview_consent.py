"""CA-09 M5: separate, explicit, per-session AI-processing consent (SQLite, offline).

Owner decision 2026-12-02. Proves, on the server:
  * no consent / declined consent -> no AI worker call, no lease, no ledger row,
    no background step, for every AI path (plan, turn, report, coding hint,
    coding follow-up, coding feedback) and at the worker transport itself;
  * explicit consent -> the interview works as before (incl. retry after an outage);
  * the record is minimal and immutable (who, institute, session, decision,
    version, time - never résumé text), idempotent, and refuses a changed mind;
  * selecting a résumé is not consent; the CA-08 career consent is not consent;
  * cross-student / cross-institute / staff / flag-off access is refused.
Postgres RLS for the new table: test_mock_interview_rls_postgres.py; real
concurrency: tests_pg_api/test_mock_interview_pg.py.
"""

from __future__ import annotations

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, inspect, select

import ai_client
import app.models as models
import app.services.mock_interview_ai as engine
from app.core.db import SessionLocal
from app.models import UserRole
from app.services import mock_interview_consent as consent
from tests import mi_consent
from tests.test_mock_interview_reports import FakeReporter
from tests.test_mock_interview_sessions import (  # noqa: F401 - fixtures
    BASE,
    _answer,
    _create,
    _resume,
    _student,
    fake,
    flag,
)

RESUME_SENTINEL = "RESUME-SENTINEL-9c4e only in the résumé"


@pytest.fixture
def reporter(monkeypatch):
    r = FakeReporter()
    monkeypatch.setattr(engine, "generate_report", r)
    return r


def _consent(client, h, sid, decision="granted", version=consent.NOTICE_VERSION, **extra):
    return client.post(f"{BASE}/sessions/{sid}/consent",
                       json={"decision": decision, "notice_version": version, **extra}, headers=h)


def _rows(session, sid=None):
    session.expire_all()
    q = select(models.MockInterviewConsent)
    if sid is not None:
        q = q.where(models.MockInterviewConsent.session_id == sid)
    return session.scalars(q).all()


def _ledger_count(session) -> int:
    session.expire_all()
    return session.scalar(select(func.count(models.AIUsageEvent.id))) or 0


def _no_ai(fake, reporter=None):
    assert fake.plan_calls == [] and fake.turn_calls == []
    if reporter is not None:
        assert reporter.calls == []


# --- The notice ------------------------------------------------------------------------
def test_notice_lists_exactly_what_is_sent_and_never_copies_the_resume(client, make_user, token_header, flag,
                                                                      fake, session):
    user, h = _student(make_user, token_header)
    cv = _resume(session, user, markdown=f"# Asha\n- {RESUME_SENTINEL}")
    sid = _create(client, h, resume_id=cv.id, job_description="Build APIs in Python.").json()["id"]
    r = client.get(f"{BASE}/sessions/{sid}/consent", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["decision"] is None and body["can_decide"] is True
    assert body["notice_version"] == consent.NOTICE_VERSION
    text = " ".join(body["data_sent"])
    assert "verified skills" in text and "CGPA" in text
    assert "“My resume”" in text and "8,000 characters" in text  # the selected résumé, by title
    assert "job description" in text and "your answers" in text
    assert "Groq or Google Gemini" in body["processor"] and "practice feedback report" in body["purpose"]
    assert RESUME_SENTINEL not in r.text  # the notice names the résumé, never copies it
    # Without a résumé the notice says so.
    _consent(client, h, sid, "declined")
    sid2 = _create(client, h).json()["id"]
    text2 = " ".join(client.get(f"{BASE}/sessions/{sid2}/consent", headers=h).json()["data_sent"])
    assert "No résumé is selected" in text2
    _no_ai(fake)


# --- No consent ------------------------------------------------------------------------
def test_without_consent_nothing_is_sent_claimed_or_recorded(client, make_user, token_header, flag, fake, session):
    user, h = _student(make_user, token_header)
    cv = _resume(session, user)
    sid = _create(client, h, resume_id=cv.id).json()["id"]  # selecting a résumé is NOT consent
    ledger_before = _ledger_count(session)
    for _ in range(3):  # repeated start requests
        r = client.post(f"{BASE}/sessions/{sid}/start", headers=h)
        assert r.status_code == 409 and "Nothing is sent to the AI" in r.json()["detail"]
    _no_ai(fake)
    s = client.get(f"{BASE}/sessions/{sid}", headers=h).json()
    assert s["status"] == "setup" and s["turns"] == []
    row = session.get(models.MockInterviewSession, sid)
    session.refresh(row)
    assert "lease" not in (row.plan_json or {})  # nothing claimed
    assert _ledger_count(session) == ledger_before
    assert _rows(session, sid) == []


def test_career_intelligence_consent_is_not_mock_interview_consent(client, make_user, token_header, flag, fake,
                                                                   session):
    user, h = _student(make_user, token_header)
    session.add(models.CareerAIConsent(tenant_id=user.tenant_id, student_id=user.id,
                                       ai_processing=True, profile_context=True, notice_version="ca08-v1"))
    session.commit()
    sid = _create(client, h).json()["id"]
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).status_code == 409
    _no_ai(fake)


# --- Explicit consent ------------------------------------------------------------------
def test_explicit_consent_records_a_minimal_row_and_the_interview_works(client, make_user, token_header, flag,
                                                                       fake, session, caplog):
    user, h = _student(make_user, token_header)
    cv = _resume(session, user, markdown=f"# CV\n- {RESUME_SENTINEL}")
    sid = _create(client, h, resume_id=cv.id).json()["id"]
    r = _consent(client, h, sid)
    assert r.status_code == 200, r.text
    assert r.json()["decision"] == "granted" and r.json()["can_decide"] is False
    started = client.post(f"{BASE}/sessions/{sid}/start", headers=h)
    assert started.status_code == 200 and started.json()["status"] == "in_progress"
    assert len(fake.plan_calls) == 1 and fake.plan_calls[0]["resume_text"].endswith(RESUME_SENTINEL)
    assert _answer(client, h, sid, 1, "I built a library API.").json()["current_turn_seq"] == 2

    (row,) = _rows(session, sid)
    assert (row.tenant_id, row.session_id, row.student_id) == (user.tenant_id, sid, user.id)
    assert (row.decision, row.notice_version) == ("granted", consent.NOTICE_VERSION)
    assert row.decided_at is not None
    # Minimal by design: no content columns at all, and no résumé text anywhere in the record or log.
    cols = {c["name"] for c in inspect(session.get_bind()).get_columns("mock_interview_consents")}
    assert cols == {"id", "tenant_id", "session_id", "student_id", "decision", "notice_version", "decided_at"}
    assert RESUME_SENTINEL not in repr(row) and RESUME_SENTINEL not in caplog.text


def test_repeated_consent_is_idempotent_and_a_changed_mind_is_refused(client, make_user, token_header, flag,
                                                                      fake, session):
    _, h = _student(make_user, token_header)
    sid = _create(client, h).json()["id"]
    assert _consent(client, h, sid).status_code == 200
    assert _consent(client, h, sid).status_code == 200  # same choice again: no change
    assert len(_rows(session, sid)) == 1
    r = _consent(client, h, sid, "declined")
    assert r.status_code == 409 and "already made" in r.json()["detail"]
    (row,) = _rows(session, sid)
    assert row.decision == "granted"
    # Repeated start requests with consent: planned once.
    for _ in range(3):
        assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).status_code == 200
    assert len(fake.plan_calls) == 1


def test_stale_notice_and_malformed_requests_are_refused(client, make_user, token_header, flag, fake, session):
    _, h = _student(make_user, token_header)
    sid = _create(client, h).json()["id"]
    r = _consent(client, h, sid, version="mi-ai-consent-v0")
    assert r.status_code == 409 and "notice has changed" in r.json()["detail"]
    for bad in ({"decision": "yes", "notice_version": consent.NOTICE_VERSION},
                {"decision": "granted"},
                {"notice_version": consent.NOTICE_VERSION},
                {"decision": "granted", "notice_version": consent.NOTICE_VERSION, "student_id": 1},
                {"decision": "granted", "notice_version": consent.NOTICE_VERSION, "tenant_id": 1},
                {"decision": True, "notice_version": consent.NOTICE_VERSION}):
        assert client.post(f"{BASE}/sessions/{sid}/consent", json=bad, headers=h).status_code == 422, bad
    assert _rows(session, sid) == []
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).status_code == 409
    _no_ai(fake)


# --- Declined --------------------------------------------------------------------------
def test_declining_cancels_the_session_with_no_ai_processing(client, make_user, token_header, flag, fake,
                                                             reporter, session):
    user, h = _student(make_user, token_header)
    cv = _resume(session, user)
    sid = _create(client, h, resume_id=cv.id).json()["id"]
    r = _consent(client, h, sid, "declined")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["decision"] == "declined" and body["can_decide"] is False
    assert "Nothing from it was sent to the AI" in body["message"]
    s = client.get(f"{BASE}/sessions/{sid}", headers=h).json()
    assert s["status"] == "abandoned" and s["end_reason"] == "consent_declined"
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).status_code == 409
    assert client.post(f"{BASE}/sessions/{sid}/next", headers=h).json()["status"] == "abandoned"
    assert client.post(f"{BASE}/sessions/{sid}/report", headers=h).status_code == 409
    assert _consent(client, h, sid, "granted").status_code == 409  # no change of mind on this session
    (row,) = _rows(session, sid)
    assert row.decision == "declined"
    _no_ai(fake, reporter)
    # The student is not blocked: a new interview can be set up (and asks again).
    sid2 = _create(client, h).json()["id"]
    assert client.get(f"{BASE}/sessions/{sid2}/consent", headers=h).json()["decision"] is None


def test_consent_cannot_be_given_once_a_session_has_left_setup(client, make_user, token_header, flag, fake,
                                                                session):
    _, h = _student(make_user, token_header)
    sid = _create(client, h).json()["id"]
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    r = _consent(client, h, sid)
    assert r.status_code == 409 and "already started or ended" in r.json()["detail"]
    assert _rows(session, sid) == []


# --- Legacy sessions / bypass attempts on every AI step -----------------------------------
def _in_progress_without_consent(client, h, session, sid):
    """A session that reached in_progress without a consent row (pre-M5 data)."""
    assert _consent(client, h, sid).status_code == 200
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).status_code == 200
    for row in _rows(session, sid):
        session.delete(row)
    session.commit()


def test_every_interview_ai_step_needs_consent_not_just_start(client, make_user, token_header, flag, fake,
                                                               reporter, session):
    _, h = _student(make_user, token_header)
    sid = _create(client, h).json()["id"]
    _in_progress_without_consent(client, h, session, sid)
    plans, turns = len(fake.plan_calls), len(fake.turn_calls)
    # Answer is saved (the student's own data) but no next question is generated.
    r = _answer(client, h, sid, 1, "My answer")
    assert r.status_code == 409 and "Nothing is sent to the AI" in r.json()["detail"]
    assert client.post(f"{BASE}/sessions/{sid}/next", headers=h).status_code == 409
    assert (len(fake.plan_calls), len(fake.turn_calls)) == (plans, turns)
    # Finish works (no AI), the report does not.
    assert client.post(f"{BASE}/sessions/{sid}/finish", headers=h).json()["status"] == "completed"
    r = client.post(f"{BASE}/sessions/{sid}/report", headers=h)
    assert r.status_code == 409 and reporter.calls == []
    row = session.get(models.MockInterviewSession, sid)
    session.refresh(row)
    assert "lease" not in (row.plan_json or {})


def test_worker_retry_after_consent_needs_no_second_consent(client, make_user, token_header, flag, fake,
                                                            reporter, session):
    _, h = _student(make_user, token_header)
    sid = _create(client, h).json()["id"]
    assert _consent(client, h, sid).status_code == 200
    fake.fail_plan = True
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).status_code == 503
    fake.fail_plan = False
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).json()["status"] == "in_progress"
    fake.fail_turn = True
    assert _answer(client, h, sid, 1, "Saved before the outage").status_code == 503
    fake.fail_turn = False
    assert client.post(f"{BASE}/sessions/{sid}/next", headers=h).json()["current_turn_seq"] == 2
    client.post(f"{BASE}/sessions/{sid}/finish", headers=h)
    reporter.fail = True
    assert client.post(f"{BASE}/sessions/{sid}/report", headers=h).status_code == 503
    reporter.fail = False
    assert client.post(f"{BASE}/sessions/{sid}/report", headers=h).status_code == 200
    assert len(_rows(session, sid)) == 1


# --- The worker transport fails closed -----------------------------------------------------
class _Transport:
    def __init__(self):
        self.calls = 0

    def __call__(self, method, url, *, headers=None, json=None, timeout=None):
        self.calls += 1
        return httpx.Response(200, json={"plan": {}, "provider": "x"}, request=httpx.Request(method, url))


@pytest.fixture
def wire(monkeypatch):
    t = _Transport()
    monkeypatch.setattr(ai_client.httpx, "request", t)
    return t


def test_transport_refuses_session_calls_without_their_own_proof(wire, make_user):
    from app.services import ai_usage

    user = make_user("wire@x.edu")
    # 1. No scope at all.
    with pytest.raises(HTTPException) as err:
        engine.plan_interview({"resume_text": RESUME_SENTINEL})
    assert err.value.status_code == 409
    # 2. A usage scope for the session but no consent proof (a call site that skipped consent).
    with ai_usage.usage_context(user.tenant_id, user.id, subject_type="mock_interview_session", subject_id=5):
        with pytest.raises(HTTPException):
            engine.interview_turn({"resume_text": RESUME_SENTINEL})
    # 3. Proof for another session or another institute does not unlock this one.
    proof = consent.ConsentProof(user.tenant_id, 6, consent.NOTICE_VERSION)
    token = consent._active_proof.set(proof)
    try:
        with ai_usage.usage_context(user.tenant_id, user.id, subject_type="mock_interview_session", subject_id=5):
            with pytest.raises(HTTPException):
                engine.interview_turn({})
        other = consent.ConsentProof(user.tenant_id + 1000, 5, consent.NOTICE_VERSION)
        consent._active_proof.set(other)
        with ai_usage.usage_context(user.tenant_id, user.id, subject_type="mock_interview_session", subject_id=5):
            with pytest.raises(HTTPException):
                engine.generate_report({})
    finally:
        consent._active_proof.reset(token)
    assert wire.calls == 0  # nothing ever left the backend
    # 4. With the session's own proof the call goes out.
    with mi_consent.scope(user.tenant_id, user.id, 5):
        assert engine.plan_interview({})["plan"] == {}
    assert wire.calls == 1


# --- Access control ----------------------------------------------------------------------
def test_other_student_institute_staff_and_flag_off_cannot_touch_consent(client, make_user, make_tenant,
                                                                         token_header, flag, fake, session,
                                                                         monkeypatch):
    _, h = _student(make_user, token_header)
    sid = _create(client, h).json()["id"]
    _, mate = _student(make_user, token_header, email="mate@x.edu")
    other_tenant = make_tenant("other-inst", name="Other Institute")
    _, outsider = _student(make_user, token_header, email="out@y.edu", tenant=other_tenant)
    for who in (mate, outsider):
        assert client.get(f"{BASE}/sessions/{sid}/consent", headers=who).status_code == 404
        assert _consent(client, who, sid).status_code == 404
    # A classmate's own consent never unlocks my session.
    mate_sid = _create(client, mate).json()["id"]
    assert _consent(client, mate, mate_sid).status_code == 200
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).status_code == 409
    make_user("t@x.edu", role=UserRole.teacher)
    teacher = token_header("t@x.edu")
    assert client.get(f"{BASE}/sessions/{sid}/consent", headers=teacher).status_code == 403
    assert _consent(client, teacher, sid).status_code == 403
    assert _rows(session, sid) == []
    # Consent rows carry the session's institute.
    (row,) = _rows(session, mate_sid)
    assert row.tenant_id == session.get(models.MockInterviewSession, mate_sid).tenant_id
    from app.core.config import settings

    monkeypatch.setattr(settings, "AI_MOCK_INTERVIEW_ENABLED", False)
    assert client.get(f"{BASE}/sessions/{sid}/consent", headers=h).status_code == 404
    assert _consent(client, h, sid).status_code == 404
    _no_ai(fake)  # nothing was started anywhere


def test_a_decision_recorded_first_by_another_request_wins(client, make_user, token_header, flag, fake, session):
    """Another request (tab) recorded a decision first: one row, the first decision stays.
    (The true parallel race on the unique key is in tests_pg_api.)"""
    user, h = _student(make_user, token_header)
    sid = _create(client, h).json()["id"]
    other = SessionLocal()
    try:
        other.add(models.MockInterviewConsent(tenant_id=user.tenant_id, session_id=sid, student_id=user.id,
                                              decision="declined", notice_version=consent.NOTICE_VERSION))
        other.commit()
    finally:
        other.close()
    r = _consent(client, h, sid, "granted")
    assert r.status_code == 409
    (row,) = _rows(session, sid)
    assert row.decision == "declined"


# --- Coding rounds: the same consent step, and no AI call without it ----------------------
from tests.test_mock_interview_coding_ai import (  # noqa: E402,F401 - fixtures
    SRC,
    ai,
    done,
    four_hints,
    take_authored,
    worker,
)
from tests.test_mock_interview_coding_sessions import (  # noqa: E402,F401 - fixtures
    create_coding,
    gate,
    no_engine,
    no_rate_limit,
    started_coding,
    stu,
    submit,
)


def _drop_consent(session, sid):
    for row in _rows(session, sid):
        session.delete(row)
    session.commit()


def test_coding_round_needs_consent_to_start(client, ai, worker, session):
    _, h = ai
    sid = create_coding(client, h).json()["id"]
    r = client.post(f"{BASE}/sessions/{sid}/start", headers=h)
    assert r.status_code == 409 and "Nothing is sent to the AI" in r.json()["detail"]
    text = " ".join(client.get(f"{BASE}/sessions/{sid}/consent", headers=h).json()["data_sent"])
    assert "code you write" in text and "No résumé or profile information" in text
    assert _consent(client, h, sid, "declined").json()["decision"] == "declined"
    assert client.get(f"{BASE}/sessions/{sid}", headers=h).json()["status"] == "abandoned"
    assert worker.calls == []


def test_coding_ai_steps_without_consent_never_call_the_worker(client, ai, worker, four_hints, session):
    _, h = ai
    sid, _ = started_coding(client, h)  # consented + started
    take_authored(client, h, sid)
    _drop_consent(session, sid)  # a pre-M5 session: no consent row
    # AI hint: handled like an outage (slot given back), nothing sent.
    r = client.post(f"{BASE}/sessions/{sid}/coding/attempts/1/hints", headers=h)
    assert r.status_code == 503 and "was not used" in r.json()["detail"]
    # Explanation follow-up: the fixed fallback question, nothing sent.
    assert submit(client, h, sid, source=SRC).status_code == 202
    assert done(client, h, sid).status_code == 200
    # Feedback after the round: refused before any lease or call.
    client.post(f"{BASE}/sessions/{sid}/finish", headers=h)
    r = client.post(f"{BASE}/sessions/{sid}/coding/feedback", headers=h)
    assert r.status_code == 409 and "Nothing is sent to the AI" in r.json()["detail"]
    assert worker.calls == []
