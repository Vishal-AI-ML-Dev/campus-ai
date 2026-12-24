"""Milestone 2 Smart Timetable: a substitute for one lecture on one date."""

from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import pytest

from app import models
from app.core.config import Settings, settings
from app.services import lecture_adjustment as svc

L = "/v1/lecture-adjustments"
DAY = date.today() + timedelta(days=7)
R = models.UserRole


@pytest.fixture
def w(client, session, make_tenant, make_user, token_header, monkeypatch):
    a, b = make_tenant(slug="lec-a", name="Lec A"), make_tenant(slug="lec-b", name="Lec B")
    monkeypatch.setattr(settings, "SMART_TIMETABLE_ENABLED", True)
    monkeypatch.setattr(settings, "SMART_TIMETABLE_TENANT_IDS", f"{a.id},{b.id}")
    dept = models.Department(tenant_id=a.id, name="CSE", code="CSE")
    session.add(dept)
    session.flush()
    s1, s2 = (models.Section(tenant_id=a.id, department_id=dept.id, name=n) for n in ("S1", "S2"))
    dbms = models.Subject(tenant_id=a.id, department_id=dept.id, name="DBMS", code="CS1", credits=4, semester=3)
    session.add_all([s1, s2, dbms])
    session.commit()
    users, h = {}, {}
    for key, role, tenant in (("orig", R.teacher, a), ("sub1", R.teacher, a), ("sub2", R.teacher, a),
                              ("other", R.teacher, a), ("stu", R.student, a), ("stu2", R.student, a),
                              ("admin", R.admin, a), ("tpo", R.tpo, a), ("bt", R.teacher, b), ("badmin", R.admin, b)):
        users[key] = make_user(f"{key}@lec.dev", role=role, tenant=tenant, full_name=key.upper())
        h[key] = token_header(f"{key}@lec.dev")
    client.cookies.clear()
    users["stu"].section_id, users["stu2"].section_id = s1.id, s2.id
    for key in ("orig", "sub1", "sub2"):
        session.add(models.FacultySubjectAssignment(tenant_id=a.id, teacher_id=users[key].id, subject_id=dbms.id))
    entry = models.TimetableEntry(tenant_id=a.id, section_id=s1.id, subject_id=dbms.id, teacher_id=users["orig"].id,
                                  day_of_week=DAY.weekday(), start_time=time(10), end_time=time(11), room="R1")
    session.add(entry)
    session.commit()
    return SimpleNamespace(a=a, b=b, s1=s1, s2=s2, dbms=dbms, entry=entry, h=h, u=users, session=session, client=client)


def _slot(w, teacher=None, section=None, start=10, end=11, room=None):
    e = models.TimetableEntry(tenant_id=w.a.id, section_id=(section or w.s2).id, subject_id=w.dbms.id,
                              teacher_id=teacher.id if teacher else None, day_of_week=DAY.weekday(),
                              start_time=time(start), end_time=time(end), room=room)
    w.session.add(e)
    w.session.commit()
    return e


def _ask(w, who="orig", entry=None, on=DAY, reason="Medical appointment"):
    return w.client.post(L, json={"timetable_entry_id": (entry or w.entry).id, "date": str(on), "reason": reason},
                         headers=w.h[who])


def _do(w, who, adj_id, what):
    return w.client.post(f"{L}/{adj_id}/{what}", headers=w.h[who])


def _notes(w, who):
    w.session.expire_all()
    return [n.title for n in w.session.query(models.Notification).filter_by(user_id=w.u[who].id).order_by(models.Notification.id)]


def _permanent(w):
    w.session.expire_all()
    e = w.session.get(models.TimetableEntry, w.entry.id)
    f = sorted((x.teacher_id, x.subject_id) for x in w.session.query(models.FacultySubjectAssignment))
    return (e.teacher_id, e.subject_id, e.section_id, e.room, e.start_time, e.end_time, e.day_of_week, f)


def _status(w, adj_id):
    w.session.expire_all()
    return w.session.get(models.LectureAdjustment, adj_id).status


# --- access ---------------------------------------------------------------------------
def test_off_by_default_and_per_institute(w, monkeypatch):
    f = Settings.model_fields
    assert f["SMART_TIMETABLE_ENABLED"].default is False and f["SMART_TIMETABLE_TENANT_IDS"].default == ""
    assert w.client.get(f"{L}/access", headers=w.h["orig"]).status_code == 200
    monkeypatch.setattr(settings, "SMART_TIMETABLE_TENANT_IDS", str(w.b.id))
    for path in ("access", "mine", f"day?date={DAY}", "audit"):
        assert w.client.get(f"{L}/{path}", headers=w.h["admin"]).status_code == 404
    assert _ask(w).status_code == 404


def test_only_teachers_act_and_only_admins_read_the_audit(w):
    for who in ("stu", "admin", "tpo"):
        assert _ask(w, who).status_code == 403
        assert _do(w, who, 1, "accept").status_code == 403
    for who in ("orig", "stu", "tpo"):
        assert w.client.get(f"{L}/audit", headers=w.h[who]).status_code == 403


# --- request ----------------------------------------------------------------------------
def test_request_goes_to_every_eligible_free_teacher_only(w):
    before = _permanent(w)
    r = _ask(w)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "pending" and r.json()["requested_by_me"]
    offers = {o.teacher_id for o in w.session.query(models.LectureAdjustmentOffer)}
    assert offers == {w.u["sub1"].id, w.u["sub2"].id}  # not "other" (another subject), not the requester
    assert _notes(w, "sub1") == ["Can you take a lecture?"] and _notes(w, "other") == [] and _notes(w, "stu") == []
    assert _permanent(w) == before


def test_busy_inactive_and_out_of_scope_teachers_are_not_asked(w):
    _slot(w, w.u["sub1"], start=10, end=12)
    w.u["sub2"].is_active = False
    w.session.commit()
    r = _ask(w)
    assert r.status_code == 409 and "unchanged" in r.json()["detail"]
    assert w.session.query(models.LectureAdjustment).count() == 0
    # A mapping limited to another section does not make a teacher eligible.
    w.session.add(models.FacultySubjectAssignment(tenant_id=w.a.id, teacher_id=w.u["other"].id,
                                                  subject_id=w.dbms.id, section_id=w.s2.id))
    w.session.commit()
    assert _ask(w).status_code == 409


def test_back_to_back_lectures_do_not_overlap(w):
    _slot(w, w.u["sub1"], start=9, end=10)
    _slot(w, w.u["sub1"], start=11, end=12)
    assert _ask(w).status_code == 201
    assert w.session.query(models.LectureAdjustmentOffer).filter_by(teacher_id=w.u["sub1"].id).count() == 1


def test_request_validation(w):
    assert _ask(w, "sub1").status_code == 404  # not their lecture
    assert _ask(w, "bt").status_code == 404  # another institute
    assert _ask(w, on=DAY + timedelta(days=1)).status_code == 422
    assert _ask(w, on=DAY - timedelta(days=14)).status_code == 422
    assert _ask(w, reason=" ").status_code == 422
    w.session.add(models.CalendarEvent(tenant_id=w.a.id, title="Festival", event_date=DAY - timedelta(days=1),
                                       end_date=DAY, category="holiday", audience="all"))
    w.session.commit()
    assert _ask(w).status_code == 409


def test_todays_lecture_only_until_it_starts(w, monkeypatch):
    monkeypatch.setattr(svc, "now_local", lambda db, t: datetime.combine(DAY, time(9, 59)))
    adj = _ask(w).json()["id"]
    monkeypatch.setattr(svc, "now_local", lambda db, t: datetime.combine(DAY, time(10)))
    assert _do(w, "sub1", adj, "accept").status_code == 409
    assert _status(w, adj) == "closed" and "No substitute was assigned" in _notes(w, "orig")
    assert _ask(w).status_code == 422


def test_duplicate_request_returns_the_open_one(w):
    first, second = _ask(w), _ask(w)
    assert first.json()["id"] == second.json()["id"]
    assert w.session.query(models.LectureAdjustment).count() == 1
    assert _notes(w, "sub1") == ["Can you take a lecture?"]
    _do(w, "sub1", first.json()["id"], "accept")
    assert _ask(w).status_code == 409


@pytest.mark.parametrize("same_section", [True, False])
def test_section_and_room_conflicts_are_refused(w, same_section):
    _slot(w, None, section=w.s1 if same_section else w.s2, start=10 if not same_section else 9,
          end=12, room=" r1 " if not same_section else "R9")
    r = _ask(w)
    assert r.status_code == 409 and ("section" if same_section else "room") in r.json()["detail"].lower()


# --- accept ------------------------------------------------------------------------------
def test_acceptance_changes_that_date_only(w):
    before = _permanent(w)
    adj = _ask(w).json()["id"]
    r = _do(w, "sub1", adj, "accept")
    assert r.status_code == 200 and r.json()["status"] == "accepted" and r.json()["substitute_name"] == "SUB1"
    assert _permanent(w) == before

    def day(who, on=DAY):
        return w.client.get(f"{L}/day?date={on}", headers=w.h[who]).json()

    for who in ("stu", "orig", "sub1"):
        (row,) = day(who)
        assert row["teacher_name"] == "SUB1" and row["original_teacher_name"] == "ORIG" and row["adjusted"], who
    assert day("sub1")[0]["mine"] is True and day("orig")[0]["mine"] is False
    assert day("stu2") == [] and day("sub2") == []
    # The following week, and the weekly timetable, are untouched.
    (row,) = day("stu", DAY + timedelta(days=7))
    assert row["teacher_name"] == "ORIG" and row["adjusted"] is False
    assert day("sub1", DAY + timedelta(days=7)) == []
    assert w.client.get("/v1/timetable/me", headers=w.h["stu"]).json()[0]["teacher_name"] == "ORIG"
    assert _notes(w, "orig") == ["Your lecture is covered"]
    assert _notes(w, "stu") == ["Teacher change for one lecture"] and _notes(w, "stu2") == []
    assert _notes(w, "sub2") == ["Can you take a lecture?", "Lecture request closed"]


def test_accepting_again_sends_nothing_and_a_second_teacher_is_refused(w):
    adj = _ask(w).json()["id"]
    assert _do(w, "sub1", adj, "accept").status_code == 200
    counts = (w.session.query(models.Notification).count(), w.session.query(models.LectureAdjustmentEvent).count(),
              w.session.query(models.AuditLog).count())
    assert _do(w, "sub1", adj, "accept").status_code == 200
    assert _do(w, "sub2", adj, "accept").status_code == 409
    assert _do(w, "sub1", adj, "reject").status_code == 409
    assert _do(w, "orig", adj, "cancel").status_code == 409
    w.session.expire_all()
    assert counts == (w.session.query(models.Notification).count(), w.session.query(models.LectureAdjustmentEvent).count(),
                      w.session.query(models.AuditLog).count())
    assert w.session.get(models.LectureAdjustment, adj).substitute_id == w.u["sub1"].id


def test_rejections_leave_the_timetable_and_tell_the_requester(w):
    before = _permanent(w)
    adj = _ask(w).json()["id"]
    assert _do(w, "sub1", adj, "reject").status_code == 200
    assert _status(w, adj) == "pending" and _notes(w, "orig") == []
    assert _do(w, "sub1", adj, "accept").status_code == 409
    assert _do(w, "sub2", adj, "reject").json()["status"] == "declined"
    assert _notes(w, "orig") == ["No substitute accepted"] and _notes(w, "stu") == []
    assert _permanent(w) == before
    assert w.client.get(f"{L}/day?date={DAY}", headers=w.h["stu"]).json()[0]["teacher_name"] == "ORIG"
    assert _ask(w).status_code == 201  # may ask again


def test_everything_is_checked_again_when_accepting(w):
    adj = _ask(w).json()["id"]
    _slot(w, w.u["sub1"], start=10, end=11)  # became busy after being asked
    r = _do(w, "sub1", adj, "accept")
    assert r.status_code == 409 and "another lecture" in r.json()["detail"] and _status(w, adj) == "pending"
    w.session.query(models.FacultySubjectAssignment).filter_by(teacher_id=w.u["sub2"].id).delete()
    w.session.commit()
    assert _do(w, "sub2", adj, "accept").status_code == 409  # no longer eligible
    assert _status(w, adj) == "declined"


def test_a_substitute_cannot_take_two_lectures_at_once(w):
    second = _slot(w, w.u["orig"], section=w.s2, start=10, end=11, room="R2")
    one, two = _ask(w).json()["id"], _ask(w, entry=second).json()["id"]
    assert _do(w, "sub1", one, "accept").status_code == 200
    assert _do(w, "sub1", two, "accept").status_code == 409
    assert _do(w, "sub2", two, "accept").status_code == 200


def test_changed_or_deleted_lecture_closes_the_request(w):
    adj = _ask(w).json()["id"]
    w.entry.room = "R7"
    w.session.commit()
    assert _do(w, "sub1", adj, "accept").status_code == 409 and _status(w, adj) == "closed"


def test_cancel_only_by_the_requester_while_open(w):
    adj = _ask(w).json()["id"]
    assert _do(w, "sub1", adj, "cancel").status_code == 404
    assert _do(w, "orig", adj, "cancel").json()["status"] == "cancelled"
    assert _do(w, "sub1", adj, "accept").status_code == 409


def test_other_institute_and_unasked_teachers_see_nothing(w):
    adj = _ask(w).json()["id"]
    for who in ("bt", "other"):
        for what in ("accept", "reject", "cancel"):
            assert _do(w, who, adj, what).status_code == 404
        assert w.client.get(f"{L}/mine", headers=w.h[who]).json() == []
    assert w.client.get(f"{L}/audit", headers=w.h["badmin"]).json() == []
    assert _status(w, adj) == "pending"


# --- audit and attendance ------------------------------------------------------------------
def test_admin_audit_is_complete_and_read_only(w):
    adj = _ask(w).json()["id"]
    _do(w, "sub2", adj, "reject")
    _do(w, "sub1", adj, "accept")
    (row,) = w.client.get(f"{L}/audit", headers=w.h["admin"]).json()
    p, u = row["previous_state"], row["updated_state"]
    assert (p["teacher_name"], u["teacher_name"]) == ("ORIG", "SUB1")
    assert (p["section_name"], p["subject_name"], p["room"], p["date"], p["start_time"], p["end_time"]) == (
        "S1", "DBMS", "R1", str(DAY), "10:00", "11:00")
    assert row["requested_by"] == "ORIG" and row["reason"] == "Medical appointment"
    assert row["accepted_at"] and row["system_generated"] is True
    assert [(e["action"], e["system_generated"]) for e in row["events"]] == [
        ("requested", False), ("offered", True), ("rejected", False), ("accepted", False), ("applied", True)]
    actions = [a.action for a in w.session.query(models.AuditLog).order_by(models.AuditLog.id)]
    assert actions == ["timetable.adjustment.request", "timetable.adjustment.accept"]
    for method in ("post", "put", "patch", "delete"):
        assert getattr(w.client, method)(f"{L}/audit", headers=w.h["admin"]).status_code == 405


def test_attendance_records_the_actual_substitute(w):
    adj = _ask(w).json()["id"]
    _do(w, "sub1", adj, "accept")

    def mark(who, status="present"):
        r = w.client.post("/v1/attendance/mark", headers=w.h[who], json={
            "section_id": w.s1.id, "date": str(DAY), "records": [{"student_id": w.u["stu"].id, "status": status}]})
        assert r.status_code == 200, r.text
        w.session.expire_all()
        rec = w.session.query(models.AttendanceRecord).one()
        return rec.marked_by_id, rec.lecture_adjustment_id

    assert mark("admin") == (w.u["admin"].id, None)
    assert mark("sub1", "late") == (w.u["sub1"].id, adj)
    assert w.client.get(f"{L}/audit", headers=w.h["admin"]).json()[0]["attendance_records"] == 1
