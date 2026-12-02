"""CA-09 M7 (owner decision 2026-12-02): a pending mock interview expires 30 minutes
after creation if it has not started (SQLite, offline, AI stubbed, pinned clock).

Expiry is LOGICAL for quota (a timed-out pending session stops reserving at once)
and PHYSICAL on access (the row becomes ``abandoned`` / ``pending_expired`` by one
conditional, idempotent UPDATE). Started interviews are never touched.
Real parallel requests on Postgres: tests_pg_api/test_mock_interview_pg.py.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

import app.models as models
import app.services.mock_interview as svc
from app.core.db import SessionLocal
from app.services import mock_interview_policy as policy
from tests import mi_consent
from tests.test_mock_interview_quotas import fake, ops, set_controls  # noqa: F401 - fixtures
from tests.test_mock_interview_sessions import BASE, _create, _student

T0 = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
EXPIRED_TEXT = "not started within 30 minutes"


class Clock:
    """One authoritative instant for the service and the quota policy."""

    def __init__(self, monkeypatch):
        self.now = T0
        monkeypatch.setattr(svc, "utcnow", lambda: self.now)
        monkeypatch.setattr(policy, "_utcnow", lambda: self.now)

    def at(self, delta: timedelta):
        self.now = T0 + delta


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


def _detail(client, h, sid):
    return client.get(f"{BASE}/sessions/{sid}", headers=h).json()


def _consent(client, h, sid, decision="granted"):
    from app.services.mock_interview_consent import NOTICE_VERSION

    return client.post(f"{BASE}/sessions/{sid}/consent",
                       json={"decision": decision, "notice_version": NOTICE_VERSION}, headers=h)


def _month_used(tenant_id):
    with SessionLocal() as db:
        return policy.tenant_sessions_this_month(db, tenant_id)


def _day_used(user):
    with SessionLocal() as db:
        return policy.student_sessions_last_day(db, db.get(models.User, user.id))


def _row(session, sid):
    session.expire_all()
    return session.get(models.MockInterviewSession, sid)


# 1-3: boundary ---------------------------------------------------------------------------
def test_valid_before_30_minutes_and_expired_exactly_at_and_after(client, make_user, token_header, ops, fake,
                                                                  clock):
    _, h = _student(make_user, token_header, email="e1@x.edu")
    sid = _create(client, h).json()["id"]
    exp = client.get(f"{BASE}/sessions/{sid}/consent", headers=h).json()["expires_at"]
    assert datetime.fromisoformat(exp.replace("Z", "+00:00")) == T0 + timedelta(minutes=30)
    clock.at(timedelta(minutes=29, seconds=59))
    assert _detail(client, h, sid)["status"] == "setup"
    clock.at(timedelta(minutes=30))  # exactly expires_at -> expired
    s = _detail(client, h, sid)
    assert (s["status"], s["end_reason"]) == ("abandoned", "pending_expired")
    # After 30 minutes: a second pending interview expires too.
    clock.at(timedelta(minutes=31))
    sid2 = _create(client, h).json()["id"]  # the student can set up a fresh interview
    clock.at(timedelta(minutes=31 + 45))
    assert _detail(client, h, sid2)["end_reason"] == "pending_expired"
    assert fake.plan_calls == []


# 4-5, 8-9: consent pending / accepted, no start, no consent afterwards -----------------------
def test_expired_session_refuses_consent_and_start(client, make_user, token_header, ops, fake, clock, session):
    _, h = _student(make_user, token_header, email="e2@x.edu")
    pending = _create(client, h).json()["id"]  # consent still pending
    clock.at(timedelta(minutes=30))
    r = _consent(client, h, pending)
    assert r.status_code == 409 and EXPIRED_TEXT in r.json()["detail"]
    assert session.query(models.MockInterviewConsent).filter_by(session_id=pending).count() == 0
    r = client.post(f"{BASE}/sessions/{pending}/start", headers=h)
    assert r.status_code == 409 and EXPIRED_TEXT in r.json()["detail"]
    state = client.get(f"{BASE}/sessions/{pending}/consent", headers=h).json()
    assert state["can_decide"] is False and EXPIRED_TEXT in state["message"] and state["expires_at"] is None

    clock.at(timedelta(hours=1))
    accepted = _create(client, h).json()["id"]
    assert _consent(client, h, accepted).status_code == 200  # consent accepted, never started
    clock.at(timedelta(hours=1, minutes=30))
    r = client.post(f"{BASE}/sessions/{accepted}/start", headers=h)
    assert r.status_code == 409 and EXPIRED_TEXT in r.json()["detail"]
    assert _consent(client, h, accepted).status_code == 409  # no re-acceptance either
    assert _detail(client, h, accepted)["end_reason"] == "pending_expired"
    assert fake.plan_calls == []  # no AI call for either session


# 6-7: quota release (logical at once, physical on access) ----------------------------------
def test_expiry_releases_daily_and_monthly_reservations(client, make_user, token_header, ops, fake, clock):
    a, h = _student(make_user, token_header, email="e3@x.edu")
    set_controls(a.tenant_id, tenant_sessions_per_month=1)
    sid = _create(client, h).json()["id"]
    assert (_day_used(a), _month_used(a.tenant_id)) == (1, 1)
    clock.at(timedelta(minutes=30))
    # Logical: released immediately, before anyone touches the row.
    assert (_day_used(a), _month_used(a.tenant_id)) == (0, 0)
    assert client.get(f"{BASE}/usage/me", headers=h).json()["used_today"] == 0
    # Physical: the next access marks it; usage stays released, and the cap of 1 is free again.
    assert _detail(client, h, sid)["status"] == "abandoned"
    assert (_day_used(a), _month_used(a.tenant_id)) == (0, 0)
    new = _create(client, h)
    assert new.status_code == 201, new.text
    mi_consent.grant(client.post, BASE, new.json()["id"], headers=h)
    assert client.post(f"{BASE}/sessions/{new.json()['id']}/start", headers=h).status_code == 200
    assert (_day_used(a), _month_used(a.tenant_id)) == (1, 1)


# 10: started interviews are exempt ------------------------------------------------------------
def test_started_interview_never_expires_by_this_rule(client, make_user, token_header, ops, fake, clock):
    _, h = _student(make_user, token_header, email="e4@x.edu")
    sid = _create(client, h, duration_minutes=45).json()["id"]
    clock.at(timedelta(minutes=29))
    mi_consent.grant(client.post, BASE, sid, headers=h)
    assert client.post(f"{BASE}/sessions/{sid}/start", headers=h).json()["status"] == "in_progress"
    clock.at(timedelta(minutes=45))  # 45 min after creation, 16 min into the interview
    s = _detail(client, h, sid)
    assert s["status"] == "in_progress"
    clock.at(timedelta(hours=6))  # much later: the separate time-out rule may close it, never M7
    assert _detail(client, h, sid)["end_reason"] != "pending_expired"


# 11: terminal reasons are preserved -------------------------------------------------------------
def test_declined_and_cancelled_keep_their_reason(client, make_user, token_header, ops, fake, clock, session):
    _, h = _student(make_user, token_header, email="e5@x.edu")
    declined = _create(client, h).json()["id"]
    assert _consent(client, h, declined, "declined").status_code == 200
    cancelled = _create(client, h).json()["id"]
    client.post(f"{BASE}/sessions/{cancelled}/abandon", headers=h)
    clock.at(timedelta(hours=2))
    assert _detail(client, h, declined)["end_reason"] == "consent_declined"
    assert _detail(client, h, cancelled)["end_reason"] == "abandoned"
    for sid in (declined, cancelled):
        assert svc.expire_if_pending_timed_out(session, _row(session, sid)).status == "abandoned"
    assert _detail(client, h, declined)["end_reason"] == "consent_declined"


# 12, 14: idempotent, duplicate expiry -----------------------------------------------------------
def test_repeated_and_duplicate_expiry_change_the_row_once(client, make_user, token_header, ops, fake, clock):
    _, h = _student(make_user, token_header, email="e6@x.edu")
    sid = _create(client, h).json()["id"]
    db1, db2 = SessionLocal(), SessionLocal()
    try:
        stale1, stale2 = db1.get(models.MockInterviewSession, sid), db2.get(models.MockInterviewSession, sid)
        clock.at(timedelta(minutes=40))
        first = svc.expire_if_pending_timed_out(db1, stale1)
        clock.at(timedelta(minutes=41))
        second = svc.expire_if_pending_timed_out(db2, stale2)  # a parallel cleanup with a stale copy
        assert first.status == second.status == "abandoned"
        assert svc._aware(second.completed_at) == T0 + timedelta(minutes=40)  # not rewritten
        third = svc.expire_if_pending_timed_out(db1, first)  # repeated
        assert svc._aware(third.updated_at) == T0 + timedelta(minutes=40)
    finally:
        db1.close()
        db2.close()
    for _ in range(3):
        assert _detail(client, h, sid)["end_reason"] == "pending_expired"


# 13: start versus expiry --------------------------------------------------------------------------
def test_start_that_began_before_expiry_wins(client, make_user, token_header, ops, fake, clock, monkeypatch):
    _, h = _student(make_user, token_header, email="e7@x.edu")
    sid = _create(client, h).json()["id"]
    mi_consent.grant(client.post, BASE, sid, headers=h)
    clock.at(timedelta(minutes=29, seconds=50))
    real_plan = fake.plan

    def slow_plan(payload):
        # While the start (holding the lease) talks to the AI, the clock passes 30:00 and
        # another request tries to expire the session: it must stand aside.
        clock.at(timedelta(minutes=30, seconds=20))
        other = SessionLocal()
        try:
            row = other.get(models.MockInterviewSession, sid)
            assert svc.expire_if_pending_timed_out(other, row).status == "setup"
        finally:
            other.close()
        return real_plan(payload)

    monkeypatch.setattr(svc.engine, "plan_interview", slow_plan)
    r = client.post(f"{BASE}/sessions/{sid}/start", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "in_progress"
    clock.at(timedelta(hours=1))
    assert _detail(client, h, sid)["end_reason"] != "pending_expired"


def test_expiry_that_wins_rejects_a_later_or_stale_start(client, make_user, token_header, ops, fake, clock):
    user, h = _student(make_user, token_header, email="e8@x.edu")
    sid = _create(client, h).json()["id"]
    mi_consent.grant(client.post, BASE, sid, headers=h)
    db = SessionLocal()
    try:
        stale = db.get(models.MockInterviewSession, sid)  # a start request that loaded the row earlier
        clock.at(timedelta(minutes=30))
        assert _detail(client, h, sid)["status"] == "abandoned"  # expiry commits first
        with pytest.raises(HTTPException) as err:
            svc.start_session(db, db.get(models.User, user.id), stale)
        assert err.value.status_code == 409 and EXPIRED_TEXT in err.value.detail
    finally:
        db.close()
    assert fake.plan_calls == []
    assert _detail(client, h, sid)["status"] == "abandoned"


# 15: isolation ----------------------------------------------------------------------------------
def test_expiry_is_per_student_and_per_institute(client, make_user, make_tenant, token_header, ops, fake, clock):
    a, ha = _student(make_user, token_header, email="e9@x.edu")
    b, hb = _student(make_user, token_header, email="e10@x.edu")
    other = make_tenant("exp-other", name="Exp Other")
    c, hc = _student(make_user, token_header, email="e11@y.edu", tenant=other)
    sa = _create(client, ha).json()["id"]
    clock.at(timedelta(minutes=20))
    sb = _create(client, hb).json()["id"]
    sc = _create(client, hc).json()["id"]
    clock.at(timedelta(minutes=35))  # A's expired; B's and C's (created at 20 min) are still valid
    for who in (hb, hc):
        assert client.get(f"{BASE}/sessions/{sa}", headers=who).status_code == 404
    assert _detail(client, hb, sb)["status"] == "setup" and _detail(client, hc, sc)["status"] == "setup"
    assert (_day_used(a), _day_used(b), _day_used(c)) == (0, 1, 1)
    assert _month_used(a.tenant_id) == 1 and _month_used(c.tenant_id) == 1  # only B's / C's reservation
    assert _detail(client, ha, sa)["end_reason"] == "pending_expired"
