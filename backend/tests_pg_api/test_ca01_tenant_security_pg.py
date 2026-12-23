"""CA-01 - tenant security through the real API on Postgres (restricted app_user).

1. Inactive-institute enforcement (TENANT_ACTIVE_ENFORCEMENT_ENABLED, on by
   default): login and invite acceptance fail closed at once for a deactivated
   institute, existing cookie sessions and refresh rotation 30 minutes later,
   while the other institute keeps working; with the flag off nothing changes. ``users``/``tenants`` have no RLS,
   so this proves the pre-tenant reads work under the real runtime role.
2. Legacy ``/institute/dashboard`` (CA-10 off; KNOWN_ISSUES A5) relies on RLS
   for most of its counts: institute A's dashboard must be byte-for-byte the
   same before and after institute B generates activity in every area it
   counts, while B's own dashboard does change (control).
"""

import pytest

from app.core.config import settings
from flowkit import _d

BAD_LOGIN = "Incorrect email or password"
BAD_INVITE = "Invalid or already-used invite"


def _set_active(sql, tenant_id, active):
    sql("UPDATE tenants SET is_active = :a WHERE id = :t", {"a": active, "t": tenant_id})


def _deactivated_ago(sql, tenant_id, minutes):
    sql("UPDATE tenants SET deactivated_at = now() - make_interval(mins => :m) WHERE id = :t",
        {"m": minutes, "t": tenant_id})


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setattr(settings, "TENANT_ACTIVE_ENFORCEMENT_ENABLED", True)


def test_flag_off_inactive_institute_unchanged(campus, sql, monkeypatch):
    a = campus.a
    monkeypatch.setattr(settings, "TENANT_ACTIVE_ENFORCEMENT_ENABLED", False)
    _set_active(sql, a.tenant, False)
    try:
        assert a.student.get("/v1/auth/me").status_code == 200
        relog = campus.new_client().post(
            "/v1/auth/login", data={"username": a.student.email, "password": a.student.password})
        assert relog.status_code == 200, _d(relog)
    finally:
        _set_active(sql, a.tenant, True)


def test_trigger_records_when_a_plain_sql_update_deactivates(campus, sql):
    a, b = campus.a, campus.b

    def at(t):
        return sql("SELECT deactivated_at AS d FROM tenants WHERE id = :t", {"t": t})[0]["d"]

    assert at(a.tenant) is None
    _set_active(sql, a.tenant, False)
    try:
        first = at(a.tenant)
        assert first is not None and at(b.tenant) is None
        _set_active(sql, a.tenant, False)  # repeating it does not restart the clock
        assert at(a.tenant) == first
    finally:
        _set_active(sql, a.tenant, True)
    assert at(a.tenant) is None


def test_existing_session_gets_thirty_minutes(campus, sql, enforce):
    a, b = campus.a, campus.b
    _set_active(sql, a.tenant, False)
    try:
        assert a.student.get("/v1/skills/me").status_code == 200
        r = campus.new_client().post(
            "/v1/auth/login", data={"username": a.student.email, "password": a.student.password})
        assert r.status_code == 401 and r.json()["detail"] == BAD_LOGIN
        _deactivated_ago(sql, a.tenant, 29)
        assert a.student.get("/v1/skills/me").status_code == 200
        _deactivated_ago(sql, a.tenant, 30)
        assert a.student.get("/v1/skills/me").status_code == 401
        assert a.student.post("/v1/auth/refresh").status_code == 401
        assert b.student.get("/v1/skills/me").status_code == 200
    finally:
        _set_active(sql, a.tenant, True)


def test_inactive_institute_is_locked_out(campus, sql, enforce):
    a, b = campus.a, campus.b
    assert a.student.get("/v1/skills/me").status_code == 200
    sessions_before = sql(
        "SELECT count(*) AS n FROM refresh_tokens WHERE user_id = :u", {"u": a.student.id})[0]["n"]

    _set_active(sql, a.tenant, False)
    _deactivated_ago(sql, a.tenant, 31)
    try:
        # After the grace period, existing cookie sessions are dead.
        assert a.student.get("/v1/auth/me").status_code == 401
        assert a.student.get("/v1/skills/me").status_code == 401
        assert a.admin.get("/v1/admin/users").status_code == 401
        # Refresh rotation (httpOnly cookie) is refused; no successor minted.
        assert a.student.post("/v1/auth/refresh").status_code == 401
        sessions_after = sql(
            "SELECT count(*) AS n FROM refresh_tokens WHERE user_id = :u", {"u": a.student.id})[0]["n"]
        assert sessions_after == sessions_before
        # A fresh password login gets the same generic 401 as a wrong password.
        r = campus.new_client().post(
            "/v1/auth/login", data={"username": a.student.email, "password": a.student.password})
        assert r.status_code == 401 and r.json()["detail"] == BAD_LOGIN
        # Institute B is unaffected.
        assert b.student.get("/v1/skills/me").status_code == 200
        assert b.admin.get("/v1/admin/users").status_code == 200
    finally:
        _set_active(sql, a.tenant, True)

    relog = campus.new_client().post(
        "/v1/auth/login", data={"username": a.student.email, "password": a.student.password})
    assert relog.status_code == 200, _d(relog)


def test_inactive_institute_invites_refused(campus, sql, enforce):
    a = campus.a
    email = f"ca01-late-{campus.run}@zz-api-iso.example.com"
    inv = a.admin.post("/v1/tenants/invites", json={"email": email, "role": "teacher"})
    assert inv.status_code == 201, _d(inv)
    body = {"token": inv.json()["token"], "full_name": "Synthetic Late", "password": "Synthetic-Pass-1234"}

    _set_active(sql, a.tenant, False)
    try:
        r = campus.new_client().post("/v1/tenants/accept-invite", json=body)
        assert r.status_code == 400 and r.json()["detail"] == BAD_INVITE
        assert sql("SELECT count(*) AS n FROM users WHERE email = :e", {"e": email})[0]["n"] == 0
        status = sql("SELECT status::text AS s FROM tenant_invites WHERE email = :e", {"e": email})[0]["s"]
        assert status == "pending"
    finally:
        _set_active(sql, a.tenant, True)
    ok = campus.new_client().post("/v1/tenants/accept-invite", json=body)
    assert ok.status_code == 200, _d(ok)


def test_legacy_institute_dashboard_never_mixes_institutes(campus, monkeypatch):
    from app.routers import skills

    monkeypatch.setattr(skills, "score_skill", lambda *a, **k: None)  # no AI worker
    a, b = campus.a, campus.b
    before_a = a.admin.get("/v1/institute/dashboard")
    before_b = b.admin.get("/v1/institute/dashboard")
    assert before_a.status_code == 200 and before_b.status_code == 200, _d(before_a)

    # Institute B generates activity in every area the dashboard counts.
    assert b.student.post("/v1/skills", json={"name": "Synthetic Skill"}).status_code == 201
    assert b.student.post("/v1/eca", json={"title": "Synthetic ECA", "category": "sports"}).status_code == 201
    assert b.student.post(
        "/v1/internships", json={"organization": "Synthetic Org", "role_title": "Intern"}).status_code == 201
    assert b.tpo.post("/v1/drives", json={"company_name": "Synthetic Co", "role_title": "Eng"}).status_code == 201
    mark = b.teacher.post("/v1/attendance/mark", json={
        "section_id": b.section, "date": "2031-03-03",
        "records": [{"student_id": b.student.id, "status": "absent"},
                    {"student_id": b.student2.id, "status": "present"}]})
    assert mark.status_code == 200, _d(mark)

    after_a = a.admin.get("/v1/institute/dashboard")
    after_b = b.admin.get("/v1/institute/dashboard")
    assert after_a.status_code == 200 and after_b.status_code == 200
    def body(r):
        return {k: v for k, v in r.json().items() if k != "generated_at"}

    # A sees nothing of B's activity; B's own dashboard does change (control).
    assert body(after_a) == body(before_a)
    assert body(after_b) != body(before_b)
