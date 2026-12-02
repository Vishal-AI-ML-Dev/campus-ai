"""CA-09 M5 owner decisions of 2026-12-02 (SQLite, offline; AI stubbed).

1. ``POST /mock-interview/company/jd-skills`` needs its OWN explicit, action-level
   acknowledgement (``ai_notice_version``): missing or stale -> 409 before any
   lookup or AI call; the transport sends a JD only inside the JD scope; the
   mock-interview session consent does not count; only the JD text is sent.
2. Declining consent (or cancelling / failing before the start) does NOT consume
   the student's daily interview quota: the quota counts interviews actually
   STARTED in the last 24 h plus the one pending (``setup``) reservation.
Real concurrency on Postgres: tests_pg_api/test_mock_interview_pg.py.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

import ai_client
import app.models as models
import app.services.mock_interview_ai as engine
from app.services import mock_interview_company as company_svc
from app.services import mock_interview_consent as consent
from tests import mi_consent
from tests.test_mock_interview_company import (  # noqa: F401 - fixtures
    C,
    JD,
    JD_OK,
    JD_SENTINEL,
    JDWorker,
    on,
    people,
)
from tests.test_mock_interview_quotas import (  # noqa: F401 - fixtures
    fake,
    ops,
    set_controls,
)
from tests.test_mock_interview_sessions import BASE, _create, _student

V = consent.JD_NOTICE_VERSION


# === 1. JD skills: action-level acknowledgement ==============================================
@pytest.fixture
def jd_worker(monkeypatch):
    w = JDWorker(JD_OK)
    monkeypatch.setattr(ai_client.httpx, "request", w)
    monkeypatch.setattr(company_svc, "_build_verified_profile",
                        lambda db, uid: {"verified_skills": ["Python"], "projects": [{"title": "P"}], "cgpa": 9.1})
    return w


def test_jd_without_or_with_a_stale_acknowledgement_sends_nothing(client, on, people, jd_worker):
    h = people["student"]
    for body in ({"job_description": JD},
                 {"job_description": JD, "ai_notice_version": "jd-ai-notice-v0"},
                 {"profile_id": 999_999},  # refused before the profile is even looked up (409, not 404)
                 {"drive_id": 999_999}):
        r = client.post(f"{C}/jd-skills", json=body, headers=h)
        assert r.status_code == 409, (body, r.text)
        assert "Nothing was sent" in r.json()["detail"] or "has changed" in r.json()["detail"]
    for bad in ({"job_description": JD, "ai_notice_version": ""}, {"job_description": JD, "ai_notice_version": True},
                {"job_description": JD, "ai_notice_version": V, "acknowledged": True}):
        assert client.post(f"{C}/jd-skills", json=bad, headers=h).status_code == 422, bad
    assert jd_worker.calls == []


def test_jd_with_acknowledgement_sends_only_the_jd_text(client, on, people, jd_worker, make_user, token_header):
    h = people["student"]
    r = client.post(f"{C}/jd-skills", json={"job_description": JD, "ai_notice_version": V}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["matched"] == ["Python"]  # matching happens here, against verified skills
    # Exactly the JD - no résumé, profile, verified skills, projects, CGPA or identifiers.
    assert jd_worker.calls == [{"job_description": JD}]
    # Per request: the next request needs its own acknowledgement.
    assert client.post(f"{C}/jd-skills", json={"job_description": JD}, headers=h).status_code == 409
    assert len(jd_worker.calls) == 1


def test_mock_interview_session_consent_is_not_a_jd_acknowledgement(client, on, people, jd_worker, fake):
    h = people["student"]
    sid = _create(client, h).json()["id"]
    assert mi_consent.grant(client.post, BASE, sid, headers=h).status_code == 200
    assert client.post(f"{C}/jd-skills", json={"job_description": JD}, headers=h).status_code == 409
    assert jd_worker.calls == []


def test_jd_transport_needs_the_jd_scope_and_never_accepts_a_session_proof(jd_worker, make_user):
    user = make_user("jdwire@x.edu")
    with pytest.raises(HTTPException) as err:
        engine.jd_skills({"job_description": JD})  # no scope at all
    assert err.value.status_code == 409
    with mi_consent.scope(user.tenant_id, user.id, 3):  # a consented SESSION scope
        with pytest.raises(HTTPException):
            engine.jd_skills({"job_description": JD})
    with consent.jd_ai_scope(user.tenant_id, user.id):  # and the JD scope never unlocks a session call
        with pytest.raises(HTTPException):
            engine.plan_interview({})
        assert engine.jd_skills({"job_description": JD})["skills"]
    assert jd_worker.calls == [{"job_description": JD}]


def test_jd_access_rules_still_apply_with_an_acknowledgement(client, on, people, jd_worker, make_user, make_tenant,
                                                             token_header):
    for role in ("teacher", "admin", "tpo", "recruiter"):
        r = client.post(f"{C}/jd-skills", json={"job_description": JD, "ai_notice_version": V}, headers=people[role])
        assert r.status_code == 403, role
    other = make_tenant("jd-other", name="JD Other")
    _, outsider = _student(make_user, token_header, email="jdout@y.edu", tenant=other)
    # Another institute's (or a missing) profile / drive: 404, nothing sent.
    assert client.post(f"{C}/jd-skills", json={"profile_id": 999_999, "ai_notice_version": V},
                       headers=outsider).status_code == 404
    assert jd_worker.calls == []
    assert JD_SENTINEL  # the sentinel-in-ledger check lives in test_mock_interview_company.py


# === 2. Daily quota: only STARTED interviews consume it ======================================
def _me(client, h):
    return client.get(f"{BASE}/usage/me", headers=h).json()


def _decline(client, h, sid):
    return client.post(f"{BASE}/sessions/{sid}/consent",
                       json={"decision": "declined", "notice_version": consent.NOTICE_VERSION}, headers=h)


def _start(client, h, sid):
    mi_consent.grant(client.post, BASE, sid, headers=h)
    return client.post(f"{BASE}/sessions/{sid}/start", headers=h)


def test_declining_consent_never_uses_up_the_daily_quota(client, make_user, token_header, ops, fake):
    _, h = _student(make_user, token_header, email="decliner@x.edu")
    for _ in range(12):  # more than the daily limit of 10
        r = _create(client, h)
        assert r.status_code == 201, r.text
        sid = r.json()["id"]
        assert _me(client, h)["used_today"] == 1  # the pending interview is reserved...
        assert _decline(client, h, sid).status_code == 200
        assert _decline(client, h, sid).status_code == 200  # repeated decline: idempotent
        assert _me(client, h)["used_today"] == 0  # ...and released by declining
    assert fake.plan_calls == []
    me = _me(client, h)
    assert me["available"] is True and me["remaining_today"] == 10


def test_cancel_or_failed_start_releases_and_a_real_start_consumes(client, make_user, token_header, ops, fake,
                                                                   session):
    _, h = _student(make_user, token_header, email="starter@x.edu")
    # Cancel before starting (twice: idempotent) -> released.
    sid = _create(client, h).json()["id"]
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    assert _me(client, h)["used_today"] == 0
    # Start fails (AI down): still only the reservation; then cancelled -> released.
    sid = _create(client, h).json()["id"]
    fake.fail_plan = True
    assert _start(client, h, sid).status_code == 503
    assert _me(client, h)["used_today"] == 1
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    assert _me(client, h)["used_today"] == 0
    # A pre-start session that ended as failed / expired (any non-setup state without a start) -> released.
    fake.fail_plan = False
    sid = _create(client, h).json()["id"]
    row = session.get(models.MockInterviewSession, sid)
    row.status = "failed"
    session.commit()
    assert _me(client, h)["used_today"] == 0
    # Consent + successful start -> consumed, and stays consumed after the interview ends.
    sid = _create(client, h).json()["id"]
    assert _start(client, h, sid).status_code == 200
    assert _start(client, h, sid).status_code == 200  # repeated start: counted once
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    assert _me(client, h)["used_today"] == 1
    assert len(fake.plan_calls) == 2  # the failed attempt + the real start; the repeated start adds none


def test_started_interviews_hit_the_limit_and_the_start_is_checked_again(client, make_user, token_header, ops,
                                                                         fake):
    user, h = _student(make_user, token_header, email="limit@x.edu")
    set_controls(user.tenant_id, student_sessions_per_day=2)
    for _ in range(2):
        sid = _create(client, h).json()["id"]
        assert _start(client, h, sid).status_code == 200
        client.post(f"{BASE}/sessions/{sid}/finish", headers=h)
    r = _create(client, h)
    assert r.status_code == 429 and "up to 2" in r.json()["detail"]
    # The start itself re-checks the limit: a session created while there was room
    # cannot start once the institute lowered the limit meanwhile.
    set_controls(user.tenant_id, student_sessions_per_day=3)
    sid = _create(client, h).json()["id"]
    set_controls(user.tenant_id, student_sessions_per_day=2)
    plans = len(fake.plan_calls)
    r = _start(client, h, sid)
    assert r.status_code == 429 and "up to 2" in r.json()["detail"]
    assert len(fake.plan_calls) == plans  # refused before any AI call
    assert client.get(f"{BASE}/sessions/{sid}", headers=h).json()["status"] == "setup"


def test_quota_is_per_student_and_per_institute(client, make_user, make_tenant, token_header, ops, fake):
    _, h = _student(make_user, token_header, email="q1@x.edu")
    _, mate = _student(make_user, token_header, email="q2@x.edu")
    other = make_tenant("q-other", name="Q Other")
    _, outsider = _student(make_user, token_header, email="q3@y.edu", tenant=other)
    sid = _create(client, h).json()["id"]
    assert _start(client, h, sid).status_code == 200
    assert _me(client, h)["used_today"] == 1
    assert _me(client, mate)["used_today"] == 0 and _me(client, outsider)["used_today"] == 0
    # Another student cannot decline (or otherwise release) my interview.
    assert _decline(client, mate, sid).status_code == 404
    assert _decline(client, outsider, sid).status_code == 404
    assert _me(client, h)["used_today"] == 1


# === 3. Institute monthly cap: same lifecycle (owner decision 2026-12-02, round 3) ============
from app.core.db import SessionLocal  # noqa: E402
from app.services import mock_interview_policy as policy  # noqa: E402


def _month_used(tenant_id: int) -> int:
    with SessionLocal() as db:
        return policy.tenant_sessions_this_month(db, tenant_id)


def _day_used(user) -> int:
    with SessionLocal() as db:
        return policy.student_sessions_last_day(db, db.get(models.User, user.id))


def test_declined_consent_releases_monthly_and_daily_reservations(client, make_user, token_header, ops, fake):
    a, ha = _student(make_user, token_header, email="ma@x.edu")
    _, hb = _student(make_user, token_header, email="mb@x.edu")
    set_controls(a.tenant_id, tenant_sessions_per_month=2)
    for _ in range(5):  # far more declines than the institute cap
        sid = _create(client, ha).json()["id"]
        assert (_month_used(a.tenant_id), _day_used(a)) == (1, 1)  # reserved while pending
        assert _decline(client, ha, sid).status_code == 200
        assert _decline(client, ha, sid).status_code == 200  # idempotent
        assert (_month_used(a.tenant_id), _day_used(a)) == (0, 0)  # released
    assert _me(client, ha)["available"] is True
    # The cap still holds for interviews that really start.
    for h in (ha, hb):
        sid = _create(client, h).json()["id"]
        assert _start(client, h, sid).status_code == 200
        client.post(f"{BASE}/sessions/{sid}/finish", headers=h)
    assert _month_used(a.tenant_id) == 2
    r = _create(client, ha)
    assert r.status_code == 429 and "institute" in r.json()["detail"]
    assert fake.plan_calls and len(fake.plan_calls) == 2  # only the two real starts reached the AI


def test_consent_without_start_cancel_and_failure_do_not_consume_monthly(client, make_user, token_header, ops,
                                                                          fake, session):
    a, h = _student(make_user, token_header, email="mc@x.edu")
    set_controls(a.tenant_id, tenant_sessions_per_month=5)
    # Consent accepted, never started, then cancelled (twice) -> released.
    sid = _create(client, h).json()["id"]
    mi_consent.grant(client.post, BASE, sid, headers=h)
    assert _month_used(a.tenant_id) == 1  # still only a reservation
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    assert _month_used(a.tenant_id) == 0
    # Start fails (AI down) -> reserved only; then a pre-start failure state -> released.
    sid = _create(client, h).json()["id"]
    fake.fail_plan = True
    assert _start(client, h, sid).status_code == 503
    assert _month_used(a.tenant_id) == 1
    row = session.get(models.MockInterviewSession, sid)
    row.status = "failed"
    session.commit()
    assert _month_used(a.tenant_id) == 0


def test_start_consumes_both_quotas_exactly_once(client, make_user, token_header, ops, fake):
    a, h = _student(make_user, token_header, email="md@x.edu")
    set_controls(a.tenant_id, tenant_sessions_per_month=5)
    sid = _create(client, h).json()["id"]
    for _ in range(3):  # duplicate start requests
        assert _start(client, h, sid).status_code == 200
    assert (_month_used(a.tenant_id), _day_used(a)) == (1, 1)
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    client.post(f"{BASE}/sessions/{sid}/abandon", headers=h)
    # Ended after starting: stays consumed (it really ran), still exactly once.
    assert (_month_used(a.tenant_id), _day_used(a)) == (1, 1)


def test_start_rechecks_a_lowered_monthly_cap_and_institutes_are_isolated(client, make_user, make_tenant,
                                                                          token_header, ops, fake):
    a, ha = _student(make_user, token_header, email="me@x.edu")
    _, hb = _student(make_user, token_header, email="mf@x.edu")
    other = make_tenant("m-other", name="M Other")
    c, hc = _student(make_user, token_header, email="mg@y.edu", tenant=other)
    set_controls(a.tenant_id, tenant_sessions_per_month=2)
    set_controls(c.tenant_id, tenant_sessions_per_month=1)
    sa = _create(client, ha).json()["id"]
    sb = _create(client, hb).json()["id"]
    assert _month_used(a.tenant_id) == 2 and _month_used(c.tenant_id) == 0
    # Another institute is unaffected by A's usage and keeps its own cap.
    sc = _create(client, hc).json()["id"]
    assert _start(client, hc, sc).status_code == 200
    assert _month_used(c.tenant_id) == 1 and _month_used(a.tenant_id) == 2
    # The institute lowers its cap while two interviews are pending: starts are re-checked.
    set_controls(a.tenant_id, tenant_sessions_per_month=1)
    plans = len(fake.plan_calls)
    assert _start(client, ha, sa).status_code == 429  # 1 other pending already fills the cap of 1
    assert len(fake.plan_calls) == plans  # refused before any AI call
    assert _decline(client, hb, sb).status_code == 200  # B declines -> releases
    assert _start(client, ha, sa).status_code == 200
    assert _month_used(a.tenant_id) == 1
