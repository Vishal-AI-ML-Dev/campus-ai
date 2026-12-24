"""CA-01: inactive-institute enforcement (TENANT_ACTIVE_ENFORCEMENT_ENABLED).

ON (default since Milestone 2, owner decision B): a deactivated institute gets
no new sessions - password login (same generic 401 as a wrong password) and
tenant / recruiter invite acceptance (same 400 as a bad token; no account is
created and the invite stays pending) are refused at once. Sessions that
already exist keep working for 30 minutes after ``tenants.deactivated_at``;
from exactly 30 minutes on, access tokens and refresh rotation are 401.

OFF: ``tenants.is_active`` is only checked at self-registration. Other institutes are unaffected, and reactivating restores
access. Postgres (app_user + RLS) versions: tests_pg_api/test_tenant_active_pg.py.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app import models
from app.core.config import settings
from app.core.security import TENANT_DEACTIVATION_GRACE, tenant_access_denied

PW = "secret123"
BAD_LOGIN = "Incorrect email or password"
BAD_INVITE = "Invalid or already-used invite"


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setattr(settings, "TENANT_ACTIVE_ENFORCEMENT_ENABLED", True)


@pytest.fixture
def world(make_tenant, make_user):
    a = make_tenant(slug="ca01-act-a", name="CA-01 Active A")
    b = make_tenant(slug="ca01-act-b", name="CA-01 Active B")
    make_user("act.student.a@test.dev", role=models.UserRole.student, tenant=a)
    make_user("act.admin.a@test.dev", role=models.UserRole.admin, tenant=a)
    make_user("act.tpo.a@test.dev", role=models.UserRole.tpo, tenant=a)
    make_user("act.student.b@test.dev", role=models.UserRole.student, tenant=b)
    return {"a": a, "b": b}


def _set_active(session, tenant_id, active):
    t = session.get(models.Tenant, tenant_id)
    t.is_active = active
    session.commit()


def _deactivated_ago(session, tenant_id, ago):
    """Deactivate through the app, then move the recorded time into the past."""
    _set_active(session, tenant_id, False)
    t = session.get(models.Tenant, tenant_id)
    assert t.deactivated_at is not None  # stamped by the model, not by the test
    t.deactivated_at = datetime.now(timezone.utc) - ago
    session.commit()


def _login(client, email):
    return client.post("/auth/login", data={"username": email, "password": PW})


def _bearer(resp):
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_enforcement_is_on_by_default():
    from app.core.config import Settings

    assert Settings.model_fields["TENANT_ACTIVE_ENFORCEMENT_ENABLED"].default is True
    assert TENANT_DEACTIVATION_GRACE == timedelta(minutes=30)


def test_helper(session, world, monkeypatch):
    a = world["a"]
    _set_active(session, a.id, False)
    # Off: never denies, whatever the tenant state.
    monkeypatch.setattr(settings, "TENANT_ACTIVE_ENFORCEMENT_ENABLED", False)
    assert tenant_access_denied(session, a.id) is False
    assert tenant_access_denied(session, None) is False
    monkeypatch.setattr(settings, "TENANT_ACTIVE_ENFORCEMENT_ENABLED", True)
    assert tenant_access_denied(session, a.id) is True
    assert tenant_access_denied(session, world["b"].id) is False
    # Fail closed: a missing or unknown tenant is denied.
    assert tenant_access_denied(session, None) is True
    assert tenant_access_denied(session, 999_999) is True
    assert tenant_access_denied(session, None, existing_session=True) is True
    assert tenant_access_denied(session, 999_999, existing_session=True) is True


def test_grace_ends_at_exactly_thirty_minutes(session, world, enforce):
    a = world["a"]
    _set_active(session, a.id, False)
    at = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
    t = session.get(models.Tenant, a.id)
    t.deactivated_at = at
    session.commit()

    def denied(after, **kw):
        return tenant_access_denied(session, a.id, now=at + after, **kw)

    just_before = timedelta(minutes=30) - timedelta(microseconds=1)
    assert denied(timedelta(0), existing_session=True) is False
    assert denied(just_before, existing_session=True) is False
    assert denied(timedelta(minutes=30), existing_session=True) is True
    assert denied(timedelta(days=1), existing_session=True) is True
    # A new sign-in never gets the grace period.
    assert denied(timedelta(0)) is True
    # No recorded time: no grace.
    t.deactivated_at = None
    session.commit()
    assert denied(timedelta(0), existing_session=True) is True


def test_deactivation_time_is_kept_until_reactivation(session, world):
    a = world["a"].id
    _set_active(session, a, False)
    first = session.get(models.Tenant, a).deactivated_at
    assert first is not None
    # Unrelated edits and a repeated deactivation do not restart the clock.
    session.get(models.Tenant, a).name = "Renamed"
    session.commit()
    _set_active(session, a, False)
    assert session.get(models.Tenant, a).deactivated_at == first
    _set_active(session, a, True)
    assert session.get(models.Tenant, a).deactivated_at is None


def test_flag_off_keeps_existing_behaviour(client, session, world, monkeypatch):
    monkeypatch.setattr(settings, "TENANT_ACTIVE_ENFORCEMENT_ENABLED", False)
    _set_active(session, world["a"].id, False)
    r = _login(client, "act.student.a@test.dev")
    assert r.status_code == 200, r.text
    assert client.get("/auth/me", headers=_bearer(r)).status_code == 200
    assert client.get("/skills/me", headers=_bearer(r)).status_code == 200


def test_login_denied_with_generic_401(client, session, world, enforce):
    _set_active(session, world["a"].id, False)
    r = _login(client, "act.student.a@test.dev")
    assert r.status_code == 401
    assert r.json()["detail"] == BAD_LOGIN
    # Indistinguishable from a wrong password; no session cookies are set.
    wrong = client.post("/auth/login", data={"username": "act.student.a@test.dev", "password": "nope-nope"})
    assert wrong.status_code == 401 and wrong.json()["detail"] == BAD_LOGIN
    assert session.query(models.RefreshToken).count() == 0
    # Another institute is unaffected.
    assert _login(client, "act.student.b@test.dev").status_code == 200


def test_existing_session_works_during_grace_but_new_login_does_not(client, session, world, enforce):
    r = _login(client, "act.student.a@test.dev")
    _deactivated_ago(session, world["a"].id, timedelta(minutes=29))
    assert client.get("/skills/me", headers=_bearer(r)).status_code == 200
    refreshed = client.post("/v1/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert client.get("/auth/me", headers=_bearer(refreshed)).status_code == 200
    denied = _login(client, "act.student.a@test.dev")
    assert denied.status_code == 401 and denied.json()["detail"] == BAD_LOGIN
    # A token refreshed during the grace period does not outlive it.
    _deactivated_ago(session, world["a"].id, timedelta(minutes=30))
    assert client.get("/auth/me", headers=_bearer(refreshed)).status_code == 401
    assert client.post("/v1/auth/refresh").status_code == 401


def test_user_level_rules_still_apply_during_grace(client, session, world, enforce):
    r = _login(client, "act.student.a@test.dev")
    _deactivated_ago(session, world["a"].id, timedelta(minutes=1))
    session.query(models.User).filter_by(email="act.student.a@test.dev").one().is_active = False
    session.commit()
    assert client.get("/auth/me", headers=_bearer(r)).status_code == 401
    assert client.post("/v1/auth/refresh").status_code == 401


def test_existing_access_token_and_refresh_stop_working(client, session, world, enforce):
    r = _login(client, "act.student.a@test.dev")
    assert r.status_code == 200, r.text
    hdr = _bearer(r)
    assert client.get("/skills/me", headers=hdr).status_code == 200

    _deactivated_ago(session, world["a"].id, timedelta(minutes=30))
    assert client.get("/auth/me", headers=hdr).status_code == 401
    assert client.get("/skills/me", headers=hdr).status_code == 401
    # The refresh cookie the login set is refused too (no new access token).
    refreshed = client.post("/v1/auth/refresh")
    assert refreshed.status_code == 401, refreshed.text

    # Reactivating restores access (a fresh login; the old refresh row was
    # not consumed by the refused rotation).
    _set_active(session, world["a"].id, True)
    again = _login(client, "act.student.a@test.dev")
    assert again.status_code == 200
    assert client.get("/skills/me", headers=_bearer(again)).status_code == 200


def test_other_institute_token_keeps_working(client, session, world, enforce):
    rb = _login(client, "act.student.b@test.dev")
    _set_active(session, world["a"].id, False)
    assert client.get("/skills/me", headers=_bearer(rb)).status_code == 200


def test_tenant_invite_refused_for_inactive_institute(client, session, world, enforce, token_header):
    created = client.post(
        "/v1/tenants/invites",
        json={"email": "ca01.new.teacher@test.dev", "role": "teacher"},
        headers=token_header("act.admin.a@test.dev"),
    )
    assert created.status_code == 201, created.text
    raw = created.json()["token"]

    _set_active(session, world["a"].id, False)
    r = client.post("/v1/tenants/accept-invite", json={"token": raw, "full_name": "New", "password": PW})
    assert r.status_code == 400 and r.json()["detail"] == BAD_INVITE
    session.expire_all()
    assert session.query(models.User).filter_by(email="ca01.new.teacher@test.dev").count() == 0
    assert session.query(models.TenantInvite).one().status == models.InviteStatus.pending

    _set_active(session, world["a"].id, True)
    ok = client.post("/v1/tenants/accept-invite", json={"token": raw, "full_name": "New", "password": PW})
    assert ok.status_code == 200, ok.text


def test_recruiter_invite_refused_for_inactive_institute(client, session, world, enforce, token_header):
    created = client.post(
        "/v1/recruiters/invite",
        json={"company_name": "CA-01 Synthetic Co", "email": "ca01.hr@test.dev"},
        headers=token_header("act.tpo.a@test.dev"),
    )
    assert created.status_code == 201, created.text
    raw = created.json()["token"]

    _set_active(session, world["a"].id, False)
    r = client.post("/v1/recruiters/accept-invite", json={"token": raw, "full_name": "HR", "password": PW})
    assert r.status_code == 400 and r.json()["detail"] == BAD_INVITE
    session.expire_all()
    assert session.query(models.User).filter_by(email="ca01.hr@test.dev").count() == 0

    _set_active(session, world["a"].id, True)
    ok = client.post("/v1/recruiters/accept-invite", json={"token": raw, "full_name": "HR", "password": PW})
    assert ok.status_code == 200, ok.text
