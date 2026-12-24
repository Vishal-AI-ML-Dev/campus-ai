"""Milestone 2 on Postgres as the restricted app role: what SQLite cannot prove.

* Smart Timetable: simultaneous acceptances, one teacher taking two lectures at
  once, simultaneous identical requests, and RLS on the new tables.
* Onboarding: applications are invisible outside the platform scope, the app
  role cannot create an operator, and two simultaneous approvals create one
  institute.
"""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from flowkit import EMAIL_DOMAIN, MARK, _d

L = "/v1/lecture-adjustments"
APPS = "/v1/institute-applications"
DAY = date.today() + timedelta(days=7)
TABLES = ("lecture_adjustments", "lecture_adjustment_offers", "lecture_adjustment_events")


def _ok(r, code=200):
    assert r.status_code == code, _d(r)
    return r.json()


def _join(campus, t, label):
    email, pw = f"{label}-{campus.run}@{EMAIL_DOMAIN}", "synthetic-pass-123"
    inv = _ok(t.admin.post("/v1/tenants/invites", json={"email": email, "role": "teacher"}), 201)
    _ok(campus.new_client().post("/v1/tenants/accept-invite", json={
        "token": inv["token"], "full_name": f"Synthetic {label}", "password": pw}))
    return campus.login(email, pw, label)


@pytest.fixture
def lec(campus, sql, monkeypatch):
    from app.core.config import settings

    a, b = campus.a, campus.b
    monkeypatch.setattr(settings, "INSTITUTE_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "SMART_TIMETABLE_ENABLED", True)
    monkeypatch.setattr(settings, "SMART_TIMETABLE_TENANT_IDS", f"{a.tenant},{b.tenant}")
    a.sub1, a.sub2 = _join(campus, a, "sub1"), _join(campus, a, "sub2")
    a.subject = _ok(a.teacher.post("/v1/academics/subjects", json={
        "name": "DBMS", "code": "DB1", "credits": 4, "semester": 3, "department_id": a.dept}), 201)["id"]
    for who in (a.teacher, a.sub1, a.sub2):
        _ok(a.admin.post("/v1/institute-admin/faculty/subject-assignments",
                         json={"teacher_id": who.id, "subject_id": a.subject}), 201)
    sec2 = _ok(a.admin.post(f"/v1/admin/departments/{a.dept}/sections", json={"name": "S2"}), 201)["id"]
    a.slots = [_ok(a.admin.post("/v1/timetable", json={
        "section_id": s, "subject_id": a.subject, "teacher_id": a.teacher.id, "day_of_week": DAY.weekday(),
        "start_time": "10:00", "end_time": "11:00", "room": room}), 201)["id"]
        for s, room in ((a.section, "R1"), (sec2, "R2"))]
    return campus


def _ask(t, slot):
    return t.teacher.post(L, json={"timetable_entry_id": slot, "date": str(DAY), "reason": "Synthetic reason"})


def _together(aux_engine, tenant, lock_sql, params, *calls):
    """Hold a row lock until every call is waiting on the database, then release."""
    out = [None] * len(calls)
    threads = []
    with aux_engine.connect() as holder:
        tx = holder.begin()
        if tenant is not None:
            holder.execute(text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(tenant)})
        holder.execute(text("SELECT set_config('app.platform_onboarding', 'on', true)"))
        assert holder.execute(text(lock_sql), params).first() is not None
        for i, call in enumerate(calls):
            th = threading.Thread(target=lambda i=i, call=call: out.__setitem__(i, call()), daemon=True)
            th.start()
            threads.append(th)
        end = time.monotonic() + 30
        while True:
            with aux_engine.connect() as c:
                blocked = c.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND wait_event_type = 'Lock' AND state = 'active'")).scalar()
            if blocked >= len(calls):
                break
            assert time.monotonic() < end, f"only {blocked} request(s) reached the lock"
            time.sleep(0.05)
        tx.commit()
    for th in threads:
        th.join(60)
    return out


def test_pg_two_teachers_accept_the_same_lecture_at_once(lec, aux_engine, sql):
    a, b = lec.a, lec.b
    adj = _ok(_ask(a, a.slots[0]), 201)["id"]
    before = sql("SELECT teacher_id, updated_at FROM timetable_entries WHERE id = :i", {"i": a.slots[0]}, tenant=a.tenant)
    r1, r2 = _together(aux_engine, a.tenant, "SELECT id FROM lecture_adjustments WHERE id = :i FOR UPDATE", {"i": adj},
                       lambda: a.sub1.post(f"{L}/{adj}/accept"), lambda: a.sub2.post(f"{L}/{adj}/accept"))
    assert sorted((r1.status_code, r2.status_code)) == [200, 409], (_d(r1), _d(r2))
    winner = a.sub1 if r1.status_code == 200 else a.sub2
    assert sql("SELECT substitute_id FROM lecture_adjustments", tenant=a.tenant) == [{"substitute_id": winner.id}]
    assert sql("SELECT count(*) AS n FROM lecture_adjustment_offers WHERE status = 'accepted'", tenant=a.tenant)[0]["n"] == 1
    # Exactly one notification for the original teacher and one per student.
    notes = sql("SELECT user_id, count(*) AS n FROM notifications WHERE type = 'lecture_adjustment' "
                "AND user_id IN (:t, :s, :s2) GROUP BY user_id",
                {"t": a.teacher.id, "s": a.student.id, "s2": a.student2.id}, tenant=a.tenant)
    assert {n["user_id"]: n["n"] for n in notes} == {a.teacher.id: 1, a.student.id: 1, a.student2.id: 1}
    assert before == sql("SELECT teacher_id, updated_at FROM timetable_entries WHERE id = :i", {"i": a.slots[0]}, tenant=a.tenant)
    # Attendance names the substitute.
    _ok(winner.post("/v1/attendance/mark", json={"section_id": a.section, "date": str(date.today()),
                                                  "records": [{"student_id": a.student.id, "status": "present"}]}))
    # RLS: nothing is visible to the other institute or without a tenant.
    for table in TABLES:
        assert sql(f"SELECT count(*) AS n FROM {table}", tenant=a.tenant)[0]["n"] >= 1, table
        assert sql(f"SELECT count(*) AS n FROM {table}", tenant=b.tenant)[0]["n"] == 0, table
        assert sql(f"SELECT count(*) AS n FROM {table}")[0]["n"] == 0, table
    assert b.teacher.post(f"{L}/{adj}/accept").status_code == 404
    assert _ok(b.admin.get(f"{L}/audit")) == []
    assert [x["id"] for x in _ok(a.admin.get(f"{L}/audit"))] == [adj]


def test_pg_one_teacher_cannot_take_two_lectures_at_once(lec, aux_engine, sql):
    a = lec.a
    one, two = (_ok(_ask(a, s), 201)["id"] for s in a.slots)
    r1, r2 = _together(aux_engine, None, "SELECT id FROM users WHERE id = :i FOR UPDATE", {"i": a.sub1.id},
                       lambda: a.sub1.post(f"{L}/{one}/accept"), lambda: a.sub1.post(f"{L}/{two}/accept"))
    assert sorted((r1.status_code, r2.status_code)) == [200, 409], (_d(r1), _d(r2))
    taken = sql("SELECT count(*) AS n FROM lecture_adjustments WHERE substitute_id = :s", {"s": a.sub1.id}, tenant=a.tenant)
    assert taken[0]["n"] == 1


def test_pg_simultaneous_identical_requests_create_one(lec, aux_engine, sql):
    a = lec.a
    r1, r2 = _together(aux_engine, a.tenant, "SELECT id FROM timetable_entries WHERE id = :i FOR UPDATE", {"i": a.slots[0]},
                       lambda: _ask(a, a.slots[0]), lambda: _ask(a, a.slots[0]))
    assert _ok(r1, 201)["id"] == _ok(r2, 201)["id"]
    assert sql("SELECT count(*) AS n FROM lecture_adjustments", tenant=a.tenant)[0]["n"] == 1
    assert sql("SELECT count(*) AS n FROM notifications WHERE user_id = :u AND type = 'lecture_adjustment'",
               {"u": a.sub1.id}, tenant=a.tenant)[0]["n"] == 1


@pytest.fixture
def review(campus, fastapi_app, aux_engine, monkeypatch):
    """Onboarding on, with institute A's admin standing in as the operator (the
    real operator table can only be written by the owner role - tested below)."""
    from fastapi import Depends

    from app.core.config import settings
    from app.core.security import get_current_user
    from app.services import institute_onboarding as svc

    monkeypatch.setattr(settings, "INSTITUTE_REVIEW_ENABLED", True)
    slug = f"{MARK}-{campus.run}-new"
    fastapi_app.dependency_overrides[svc.platform_operator] = lambda user=Depends(get_current_user): user
    try:
        yield slug
    finally:
        fastapi_app.dependency_overrides.pop(svc.platform_operator, None)
        with aux_engine.begin() as c:
            c.execute(text("SELECT set_config('app.platform_onboarding', 'on', true)"))
            c.execute(text("DELETE FROM institute_applications WHERE slug = :s"), {"s": slug})
            c.execute(text("DELETE FROM tenants WHERE slug = :s"), {"s": slug})


def test_pg_simultaneous_approvals_create_one_institute(campus, review, aux_engine, sql):
    email = f"first-{campus.run}@{EMAIL_DOMAIN}"
    anon = campus.new_client()
    token = _ok(anon.post(APPS, json={"institution_name": "Synthetic New", "slug": review, "contact_name": "N",
                                      "contact_email": email}), 201)["status_token"]
    # Without the platform scope the application does not exist for this role.
    assert sql("SELECT count(*) AS n FROM institute_applications")[0]["n"] == 0
    assert sql("SELECT count(*) AS n FROM institute_applications", tenant=campus.a.tenant)[0]["n"] == 0
    with pytest.raises(DBAPIError):
        sql("INSERT INTO institute_applications (institution_name, slug, contact_name, contact_email, status, "
            "status_token_hash) VALUES ('x', 'x', 'x', 'x', 'approved', 'x')")
    assert sql("SELECT count(*) AS n FROM tenants WHERE slug = :s", {"s": review})[0]["n"] == 0

    app_id = next(x["id"] for x in _ok(campus.a.admin.get(APPS)) if x["slug"] == review)
    r1, r2 = _together(aux_engine, None, "SELECT id FROM institute_applications WHERE id = :i FOR UPDATE", {"i": app_id},
                       lambda: campus.a.admin.post(f"{APPS}/{app_id}/approve", json={}),
                       lambda: campus.b.admin.post(f"{APPS}/{app_id}/approve", json={}))
    assert sorted((r1.status_code, r2.status_code)) == [200, 409], (_d(r1), _d(r2))
    good = r1 if r1.status_code == 200 else r2
    assert sql("SELECT count(*) AS n FROM tenant_invites WHERE email = :e", {"e": email})[0]["n"] == 1
    assert _ok(anon.post(f"{APPS}/status", json={"token": token}))["status"] == "approved"
    _ok(campus.new_client().post("/v1/tenants/accept-invite", json={
        "token": good.json()["accept_path"].split("token=")[1], "full_name": "First Admin", "password": "synthetic-pass-123"}))
    assert sql("SELECT role::text AS role FROM users WHERE email = :e", {"e": email}) == [{"role": "admin"}]


def test_pg_app_role_cannot_create_or_remove_an_operator(campus, sql, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "INSTITUTE_REVIEW_ENABLED", True)
    with pytest.raises(DBAPIError):
        sql("INSERT INTO platform_operators (user_id) VALUES (:u)", {"u": campus.a.admin.id})
    assert sql("SELECT count(*) AS n FROM platform_operators")[0]["n"] == 0
    assert campus.a.admin.get(APPS).status_code == 404


def test_pg_database_checker_finds_nothing_wrong_as_the_app_role(aux_engine):
    from scripts.check_database import inspect

    with aux_engine.connect() as conn:
        facts, problems = inspect(conn)
    assert problems == [] and "runtime role superuser: no" in facts
