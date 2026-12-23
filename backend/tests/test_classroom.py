"""CA-05 Teaching & Classroom Management (flags TEACHING_CLASSROOM_ENABLED +
TEACHING_CLASSROOM_TENANT_IDS).

World: institute A with an admin, Teacher A (CSE-A + Python, class teacher of
CSE-A), Teacher B (CSE-B + DBMS), an unassigned teacher, students s1/s2 in
CSE-A and s3 in CSE-B; institute B with its own admin/teacher/student/section.

Covers: flag off = legacy behaviour + 404 /classroom; CA-05.1 authorization on
legacy and new routes (assigned, unassigned, cross-teacher, cross-institute,
IDOR, subject/section mismatch, admin, student); attendance marking,
correction and history; assignment lifecycle and deadlines/late policy;
attachments (type, signature, size, cross-user download, orphan cleanup);
grading, correction, resubmission protection (M5 regression), revisions;
results draft/publish/correct and student visibility; section announcements;
leave/OD authority; reports and pagination.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

import app.models as models
import storage
from app.core.config import settings

C = "/v1/classroom"
PDF = b"%PDF-1.4\n% test\n"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _future(days=3) -> str:
    return _iso(datetime.now(timezone.utc) + timedelta(days=days))


@pytest.fixture
def world(session, make_tenant, make_user, token_header):
    a = make_tenant("inst-a", name="Institute A")
    b = make_tenant("inst-b", name="Institute B")
    U = models.UserRole
    admin = make_user("admin@a.dev", role=U.admin, tenant=a, full_name="Admin A")
    ta = make_user("ta@a.dev", role=U.teacher, tenant=a, full_name="Teacher A")
    tb = make_user("tb@a.dev", role=U.teacher, tenant=a, full_name="Teacher B")
    tu = make_user("tu@a.dev", role=U.teacher, tenant=a, full_name="Unassigned")
    tpo = make_user("tpo@a.dev", role=U.tpo, tenant=a, full_name="TPO A")
    s1 = make_user("s1@a.dev", tenant=a, full_name="Student One")
    s2 = make_user("s2@a.dev", tenant=a, full_name="Student Two")
    s3 = make_user("s3@a.dev", tenant=a, full_name="Student Three")
    admin_b = make_user("admin@b.dev", role=U.admin, tenant=b)
    teacher_b = make_user("teacher@b.dev", role=U.teacher, tenant=b)
    student_b = make_user("sb@b.dev", tenant=b, full_name="Student B")

    dept = models.Department(tenant_id=a.id, name="Computer Science", code="CSE")
    dept2 = models.Department(tenant_id=a.id, name="Electrical", code="EEE")
    dept_b = models.Department(tenant_id=b.id, name="Mechanical", code="ME")
    session.add_all([dept, dept2, dept_b])
    session.commit()
    sec_a = models.Section(tenant_id=a.id, name="CSE-A", year=2, department_id=dept.id)
    sec_b = models.Section(tenant_id=a.id, name="CSE-B", year=2, department_id=dept.id)
    sec_x = models.Section(tenant_id=b.id, name="X", year=1, department_id=dept_b.id)
    session.add_all([sec_a, sec_b, sec_x])
    session.commit()
    py = models.Subject(tenant_id=a.id, name="Python", code="CS201", credits=4, semester=3, department_id=dept.id)
    dbms = models.Subject(tenant_id=a.id, name="DBMS", code="CS202", credits=4, semester=3, department_id=dept.id)
    eee = models.Subject(tenant_id=a.id, name="Circuits", code="EE101", credits=3, semester=3, department_id=dept2.id)
    thermo = models.Subject(tenant_id=b.id, name="Thermo", code="ME101", credits=3, semester=1, department_id=dept_b.id)
    session.add_all([py, dbms, eee, thermo])
    session.commit()
    for u, sec in ((s1, sec_a), (s2, sec_a), (s3, sec_b), (student_b, sec_x)):
        u.section_id = sec.id
    FSec, FSub = models.FacultySectionAssignment, models.FacultySubjectAssignment
    session.add_all(
        [
            FSec(tenant_id=a.id, teacher_id=ta.id, section_id=sec_a.id, is_class_teacher=True),
            FSub(tenant_id=a.id, teacher_id=ta.id, subject_id=py.id, section_id=sec_a.id),
            FSec(tenant_id=a.id, teacher_id=tb.id, section_id=sec_b.id),
            FSub(tenant_id=a.id, teacher_id=tb.id, subject_id=dbms.id, section_id=sec_b.id),
            FSec(tenant_id=b.id, teacher_id=teacher_b.id, section_id=sec_x.id),
            FSub(tenant_id=b.id, teacher_id=teacher_b.id, subject_id=thermo.id, section_id=sec_x.id),
        ]
    )
    session.commit()

    class W:
        pass

    w = W()
    w.a, w.b = a, b
    w.admin, w.ta, w.tb, w.tu, w.tpo = admin, ta, tb, tu, tpo
    w.s1, w.s2, w.s3, w.student_b, w.teacher_b, w.admin_b = s1, s2, s3, student_b, teacher_b, admin_b
    w.sec_a, w.sec_b, w.sec_x = sec_a, sec_b, sec_x
    w.py, w.dbms, w.eee, w.thermo = py, dbms, eee, thermo
    w.h = {k: token_header(e) for k, e in {
        "admin": "admin@a.dev", "ta": "ta@a.dev", "tb": "tb@a.dev", "tu": "tu@a.dev", "tpo": "tpo@a.dev",
        "s1": "s1@a.dev", "s2": "s2@a.dev", "s3": "s3@a.dev", "tbx": "teacher@b.dev", "sb": "sb@b.dev",
        "admin_b": "admin@b.dev",
    }.items()}
    return w


@pytest.fixture
def on(monkeypatch, world):
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_ENABLED", True)
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_TENANT_IDS", f"{world.a.id},{world.b.id}")


@pytest.fixture
def fake_storage(monkeypatch):
    store: dict[str, bytes] = {}
    deleted: list[str] = []
    monkeypatch.setattr(storage, "storage_enabled", lambda: True)

    def _up(path, data, content_type):
        assert path not in store
        store[path] = data

    def _del(path):
        deleted.append(path)
        store.pop(path, None)
        return True

    monkeypatch.setattr(storage, "upload_object", _up)
    monkeypatch.setattr(storage, "delete_object", _del)
    monkeypatch.setattr(storage, "create_signed_download_url", lambda path, exp=600: f"https://storage.test/{path}?sig=1")
    return {"store": store, "deleted": deleted}


def _audit(session, action):
    session.expire_all()
    return session.query(models.AuditLog).filter_by(action=action).all()


def _assignment(client, h, w, *, section=None, subject="py", publish=True, due=None, **kw):
    body = {
        "section_id": (section or w.sec_a).id,
        "subject_id": getattr(w, subject).id if subject else None,
        "title": kw.pop("title", "Lab 1"),
        "due_date": due or _future(),
        "max_marks": kw.pop("max_marks", 10),
        "publish": publish,
        **kw,
    }
    r = client.post(f"{C}/assignments", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _force_due(session, assignment_id, when: datetime, **cols):
    a = session.get(models.Assignment, assignment_id)
    a.due_date = when
    for k, v in cols.items():
        setattr(a, k, v)
    session.commit()


# --- flags -------------------------------------------------------------------------
def test_flag_off_classroom_404_and_legacy_unchanged(client, world):
    w = world
    for path in ("/workspace", "/classes", f"/sections/{w.sec_a.id}/roster", "/assignments", "/reports/grading-queue"):
        assert client.get(C + path, headers=w.h["ta"]).status_code == 404
    # Legacy: an unassigned teacher can still mark any section of the institute.
    r = client.post("/v1/attendance/mark", json={"section_id": w.sec_b.id, "date": str(date.today()), "records": [{"student_id": w.s3.id, "status": "present"}]}, headers=w.h["ta"])
    assert r.status_code == 200, r.text


def test_flag_requires_institute_in_list(client, world, monkeypatch):
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_ENABLED", True)
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_TENANT_IDS", "")
    assert client.get(f"{C}/workspace", headers=world.h["ta"]).status_code == 404
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_TENANT_IDS", f"{world.b.id}")
    assert client.get(f"{C}/workspace", headers=world.h["ta"]).status_code == 404  # A not listed
    assert client.get(f"{C}/workspace", headers=world.h["tbx"]).status_code == 200
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_TENANT_IDS", "abc, ²")
    assert client.get(f"{C}/workspace", headers=world.h["tbx"]).status_code == 404


# --- CA-05.1 authorization -----------------------------------------------------------
def test_assigned_teacher_sees_only_own_classes(client, world, on):
    w = world
    r = client.get(f"{C}/classes", headers=w.h["ta"])
    assert r.status_code == 200
    assert [c["section_id"] for c in r.json()] == [w.sec_a.id]
    assert r.json()[0]["subjects"][0]["code"] == "CS201" and r.json()[0]["is_class_teacher"] is True
    assert r.json()[0]["student_count"] == 2
    assert client.get(f"{C}/classes", headers=w.h["tu"]).json() == []
    admin = client.get(f"{C}/classes", headers=w.h["admin"]).json()
    assert {c["section_id"] for c in admin} == {w.sec_a.id, w.sec_b.id}


def test_teacher_cannot_reach_other_teachers_section_anywhere(client, world, on):
    w = world
    assert client.get(f"/v1/people/students?section_id={w.sec_b.id}", headers=w.h["ta"]).status_code == 404
    assert client.get(f"{C}/sections/{w.sec_b.id}/roster", headers=w.h["ta"]).status_code == 404
    # Legacy assignment create into B's section / subject.
    legacy = {"section_id": w.sec_b.id, "subject_id": w.dbms.id, "title": "x", "due_date": _future(), "max_marks": 10}
    assert client.post("/v1/assignments", json=legacy, headers=w.h["ta"]).status_code == 404
    assert client.post(f"{C}/assignments", json={**legacy, "publish": True}, headers=w.h["ta"]).status_code == 404
    # TPO keeps the people roster (not a teacher route restriction).
    assert client.get(f"/v1/people/students?section_id={w.sec_b.id}", headers=w.h["tpo"]).status_code == 200
    # Admin keeps institute-wide access.
    assert client.get(f"/v1/attendance/section/{w.sec_b.id}", headers=w.h["admin"]).status_code == 200


def test_teacher_marks_attendance_for_every_section_of_own_institute_only(client, world, on, session):
    """Milestone 2, owner decision C: attendance is not tied to assigned sections."""
    w = world
    today = str(date.today())
    mark_b = {"section_id": w.sec_b.id, "date": today, "records": [{"student_id": w.s3.id, "status": "present"}]}
    # tb is assigned to section B; ta to another section; tu to none at all.
    for who in ("tb", "ta", "tu"):
        assert client.post("/v1/attendance/mark", json=mark_b, headers=w.h[who]).status_code == 200, who
        assert client.get(f"/v1/attendance/section/{w.sec_b.id}", headers=w.h[who]).status_code == 200, who
        assert client.get(f"{C}/sections/{w.sec_b.id}/attendance-sheet?date={today}", headers=w.h[who]).status_code == 200
        ids = {s["section_id"] for s in client.get(f"{C}/attendance/sections", headers=w.h[who]).json()}
        assert ids == {w.sec_a.id, w.sec_b.id}
    # The section's own students only, still.
    wrong = {**mark_b, "records": [{"student_id": w.s1.id, "status": "present"}]}
    assert client.post("/v1/attendance/mark", json=wrong, headers=w.h["ta"]).status_code == 400
    # Another institute's teacher: 404 everywhere, and nothing is written.
    before = session.query(models.AttendanceRecord).count()
    assert client.post("/v1/attendance/mark", json=mark_b, headers=w.h["tbx"]).status_code == 404
    assert client.get(f"/v1/attendance/section/{w.sec_b.id}", headers=w.h["tbx"]).status_code == 404
    assert client.get(f"{C}/sections/{w.sec_b.id}/attendance-sheet?date={today}", headers=w.h["tbx"]).status_code == 404
    assert client.get(f"{C}/sections/{w.sec_b.id}/attendance/corrections", headers=w.h["tbx"]).status_code == 404
    other = {s["section_id"] for s in client.get(f"{C}/attendance/sections", headers=w.h["tbx"]).json()}
    assert w.sec_x.id in other and not other & {w.sec_a.id, w.sec_b.id}
    session.expire_all()
    assert session.query(models.AttendanceRecord).count() == before
    # Students cannot use any of it.
    assert client.get(f"{C}/attendance/sections", headers=w.h["s1"]).status_code == 403


def test_cross_institute_ids_rejected(client, world, on):
    w = world
    mark = {"section_id": w.sec_x.id, "date": str(date.today()), "records": [{"student_id": w.student_b.id, "status": "present"}]}
    assert client.post("/v1/attendance/mark", json=mark, headers=w.h["ta"]).status_code == 404
    assert client.post("/v1/attendance/mark", json=mark, headers=w.h["admin"]).status_code == 404
    assert client.get(f"{C}/sections/{w.sec_x.id}/roster", headers=w.h["admin"]).status_code == 404
    # A student id of institute B inside A's section payload.
    bad = {"section_id": w.sec_a.id, "date": str(date.today()), "records": [{"student_id": w.student_b.id, "status": "present"}]}
    assert client.post("/v1/attendance/mark", json=bad, headers=w.h["ta"]).status_code == 400
    a = _assignment(client, w.h["tbx"], w, section=w.sec_x, subject="thermo")
    for path in (f"/assignments/{a['id']}", f"/assignments/{a['id']}/submissions"):
        r = client.get(C + path, headers=w.h["admin"])
        assert r.status_code == 404 and r.json()["detail"] == "Assignment not found"


def test_subject_section_mismatch_rejected(client, world, on):
    w = world
    # Teacher A teaches Python only in CSE-A, not DBMS.
    body = {"section_id": w.sec_a.id, "subject_id": w.dbms.id, "title": "x", "due_date": _future(), "publish": True}
    assert client.post(f"{C}/assignments", json=body, headers=w.h["ta"]).status_code == 404
    # Admin: subject of another department is an invalid combination.
    body = {"section_id": w.sec_a.id, "subject_id": w.eee.id, "title": "x", "due_date": _future(), "publish": True}
    assert client.post(f"{C}/assignments", json=body, headers=w.h["admin"]).status_code == 422


def test_teacher_cannot_modify_other_teachers_records(client, world, on, session):
    w = world
    a = _assignment(client, w.h["tb"], w, section=w.sec_b, subject="dbms")
    r = client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "work"}, headers=w.h["s3"])
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    for method, path, body in (
        ("patch", f"/v1/assignments/submissions/{sid}/grade", {"marks": 5}),
        ("post", f"{C}/submissions/{sid}/grade", {"marks": 5}),
        ("patch", f"{C}/assignments/{a['id']}", {"title": "hijack"}),
        ("post", f"{C}/assignments/{a['id']}/close", None),
        ("delete", f"{C}/assignments/{a['id']}", None),
        ("get", f"/v1/assignments/{a['id']}/submissions", None),
    ):
        kwargs = {"headers": w.h["ta"]}
        if body is not None:
            kwargs["json"] = body
        assert getattr(client, method)(path, **kwargs).status_code == 404, (method, path)
    session.expire_all()
    assert session.get(models.Submission, sid).marks is None
    assert session.get(models.Assignment, a["id"]).title == "Lab 1"
    # Legacy staff list shows only own sections.
    assert [x["id"] for x in client.get("/v1/assignments", headers=w.h["ta"]).json()] == []
    assert [x["id"] for x in client.get("/v1/assignments", headers=w.h["tb"]).json()] == [a["id"]]


def test_results_scope_and_legacy_route(client, world, on):
    w = world
    body = {"student_id": w.s3.id, "subject_id": w.py.id, "marks_obtained": 50, "max_marks": 100}
    assert client.post("/v1/academics/results", json=body, headers=w.h["ta"]).status_code == 404  # s3 not in CSE-A
    body["student_id"] = w.s1.id
    r = client.post("/v1/academics/results", json=body, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["marks_obtained"] == 50
    assert client.post("/v1/academics/results", json=body, headers=w.h["tb"]).status_code == 404
    assert client.get(f"/v1/academics/subjects/{w.py.id}/results", headers=w.h["tb"]).status_code == 404
    assert len(client.get(f"/v1/academics/subjects/{w.py.id}/results", headers=w.h["ta"]).json()) == 1


# --- CA-05.3 / 05.4 attendance ---------------------------------------------------------
def test_attendance_mark_correct_and_history(client, world, on, session):
    w = world
    day = str(date.today())
    recs = [{"student_id": w.s1.id, "status": "present"}, {"student_id": w.s2.id, "status": "absent"}]
    r = client.post("/v1/attendance/mark", json={"section_id": w.sec_a.id, "date": day, "records": recs}, headers=w.h["ta"])
    assert r.status_code == 200, r.text
    # Student of another section is refused (membership).
    bad = {"section_id": w.sec_a.id, "date": day, "records": [{"student_id": w.s3.id, "status": "present"}]}
    assert client.post("/v1/attendance/mark", json=bad, headers=w.h["ta"]).status_code == 400
    dup = {"section_id": w.sec_a.id, "date": day, "records": [recs[0], recs[0]]}
    assert client.post("/v1/attendance/mark", json=dup, headers=w.h["ta"]).status_code == 422
    future = {"section_id": w.sec_a.id, "date": str(date.today() + timedelta(days=5)), "records": recs}
    assert client.post("/v1/attendance/mark", json=future, headers=w.h["ta"]).status_code == 422

    sheet = client.get(f"{C}/sections/{w.sec_a.id}/attendance-sheet?date={day}", headers=w.h["ta"]).json()
    assert sheet["marked"] == 2 and sheet["total"] == 2
    rec_id = next(x["record_id"] for x in sheet["rows"] if x["student_id"] == w.s2.id)

    r = client.post(f"{C}/attendance/{rec_id}/correct", json={"status": "present", "reason": "Was in the lab"}, headers=w.h["ta"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "present" and r.json()["correction"]["old_status"] == "absent"
    assert client.post(f"{C}/attendance/{rec_id}/correct", json={"status": "present", "reason": "again"}, headers=w.h["ta"]).status_code == 409
    assert client.post(f"{C}/attendance/{rec_id}/correct", json={"status": "absent", "reason": "x"}, headers=w.h["ta"]).status_code == 422
    # Cross-institute correction and history.
    assert client.get(f"{C}/attendance/{rec_id}/history", headers=w.h["tbx"]).status_code == 404
    assert client.post(f"{C}/attendance/{rec_id}/correct", json={"status": "late", "reason": "nope!"}, headers=w.h["tbx"]).status_code == 404
    # Re-marking through the sheet keeps the old value too.
    recs2 = [{"student_id": w.s2.id, "status": "late"}]
    assert client.post("/v1/attendance/mark", json={"section_id": w.sec_a.id, "date": day, "records": recs2}, headers=w.h["ta"]).status_code == 200
    hist = client.get(f"{C}/attendance/{rec_id}/history", headers=w.h["ta"]).json()
    assert [(h["old_status"], h["new_status"]) for h in hist] == [("absent", "present"), ("present", "late")]
    assert hist[0]["reason"] == "Was in the lab" and hist[0]["corrected_by_name"] == "Teacher A"
    # Any teacher of this institute may read and correct attendance (decision C).
    assert client.get(f"{C}/attendance/{rec_id}/history", headers=w.h["tb"]).status_code == 200
    assert len(client.get(f"{C}/sections/{w.sec_a.id}/attendance/corrections", headers=w.h["admin"]).json()) == 2
    assert len(_audit(session, "attendance.correct")) == 2
    # Students' own view reflects the corrected value.
    mine = client.get("/v1/attendance/me", headers=w.h["s2"]).json()
    assert mine[0]["status"] == "late"


# --- CA-05.5 / 05.6 assignment lifecycle --------------------------------------------------
def test_assignment_lifecycle(client, world, on, session):
    w = world
    blank = {"section_id": w.sec_a.id, "title": "   ", "due_date": _future()}
    assert client.post(f"{C}/assignments", json=blank, headers=w.h["ta"]).status_code == 422
    a = _assignment(client, w.h["ta"], w, publish=False)
    assert a["status"] == "draft" and a["accepting_submissions"] is False
    assert client.patch(f"{C}/assignments/{a['id']}", json={"title": "  "}, headers=w.h["ta"]).status_code == 422
    # Students never see drafts.
    assert client.get("/v1/assignments/me", headers=w.h["s1"]).json() == []
    assert client.get(f"{C}/my/assignments/{a['id']}", headers=w.h["s1"]).status_code == 404
    assert client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "x"}, headers=w.h["s1"]).status_code == 404
    r = client.patch(f"{C}/assignments/{a['id']}", json={"title": "Lab 1 (final)", "max_marks": 20}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["max_marks"] == 20
    assert client.patch(f"{C}/assignments/{a['id']}", json={"due_date": _iso(datetime.now(timezone.utc) - timedelta(days=1))}, headers=w.h["ta"]).status_code == 422
    r = client.post(f"{C}/assignments/{a['id']}/publish", headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["status"] == "published"
    assert client.post(f"{C}/assignments/{a['id']}/publish", headers=w.h["ta"]).status_code == 409
    assert [x["id"] for x in client.get("/v1/assignments/me", headers=w.h["s1"]).json()] == [a["id"]]
    sub = client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "answer"}, headers=w.h["s1"])
    assert sub.status_code == 200, sub.text
    # Delete is refused once work exists; archive keeps it.
    assert client.delete(f"{C}/assignments/{a['id']}", headers=w.h["ta"]).status_code == 409
    r = client.post(f"{C}/assignments/{a['id']}/close", headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["status"] == "closed"
    assert client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "late"}, headers=w.h["s2"]).status_code == 409
    r = client.post(f"{C}/assignments/{a['id']}/reopen", json={}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["status"] == "published"
    r = client.post(f"{C}/assignments/{a['id']}/archive", headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["status"] == "archived"
    assert client.patch(f"{C}/assignments/{a['id']}", json={"title": "z"}, headers=w.h["ta"]).status_code == 409
    rows = client.get(f"{C}/assignments/{a['id']}/submissions", headers=w.h["ta"]).json()
    assert {r["student_id"]: r["state"] for r in rows} == {w.s1.id: "submitted", w.s2.id: "pending"}
    session.expire_all()
    assert session.query(models.Submission).count() == 1
    # An assignment without submissions can be deleted.
    b = _assignment(client, w.h["ta"], w, title="Throwaway")
    assert client.delete(f"{C}/assignments/{b['id']}", headers=w.h["ta"]).status_code == 204
    assert {x.action for x in session.query(models.AuditLog).all()} >= {
        "assignment.create", "assignment.update", "assignment.publish", "assignment.close",
        "assignment.reopen", "assignment.archive", "assignment.delete",
    }


def test_max_marks_locked_after_grading(client, world, on):
    w = world
    a = _assignment(client, w.h["ta"], w)
    sid = client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "x"}, headers=w.h["s1"]).json()["id"]
    assert client.post(f"{C}/submissions/{sid}/grade", json={"marks": 8}, headers=w.h["ta"]).status_code == 200
    assert client.patch(f"{C}/assignments/{a['id']}", json={"max_marks": 5}, headers=w.h["ta"]).status_code == 409


def test_deadline_and_late_policy(client, world, on, session):
    w = world
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    # Validation.
    body = {"section_id": w.sec_a.id, "subject_id": w.py.id, "title": "x", "due_date": _iso(past), "publish": True}
    assert client.post(f"{C}/assignments", json=body, headers=w.h["ta"]).status_code == 422
    body = {"section_id": w.sec_a.id, "title": "x", "due_date": _future(2), "late_policy": "reject", "late_until": _future(3)}
    assert client.post(f"{C}/assignments", json=body, headers=w.h["ta"]).status_code == 422
    body = {"section_id": w.sec_a.id, "title": "x", "due_date": _future(2), "late_until": _future(1)}
    assert client.post(f"{C}/assignments", json=body, headers=w.h["ta"]).status_code == 422

    allow = _assignment(client, w.h["ta"], w, title="Allow")
    reject = _assignment(client, w.h["ta"], w, title="Reject", late_policy="reject")
    window = _assignment(client, w.h["ta"], w, title="Window", late_until=_future(5))
    _force_due(session, allow["id"], past)
    _force_due(session, reject["id"], past)
    _force_due(session, window["id"], past - timedelta(days=1), late_until=past)
    r = client.post(f"/v1/assignments/{allow['id']}/submit", json={"content": "late work"}, headers=w.h["s1"])
    assert r.status_code == 200
    assert client.get(f"{C}/my/assignments/{allow['id']}", headers=w.h["s1"]).json()["submission"]["is_late"] is True
    r = client.post(f"/v1/assignments/{reject['id']}/submit", json={"content": "late"}, headers=w.h["s1"])
    assert r.status_code == 409 and "deadline" in r.json()["detail"].lower()
    assert client.post(f"/v1/assignments/{window['id']}/submit", json={"content": "late"}, headers=w.h["s1"]).status_code == 409
    rows = client.get(f"{C}/assignments/{allow['id']}/submissions?state=late", headers=w.h["ta"]).json()
    assert [r["student_id"] for r in rows] == [w.s1.id]
    assert client.get(f"{C}/assignments/{allow['id']}/submissions?state=submitted", headers=w.h["ta"]).json() == []
    assert len(client.get(f"{C}/assignments/{allow['id']}/submissions?state=pending", headers=w.h["ta"]).json()) == 1
    # Reopen a closed, past-due 'reject' assignment needs a new due date.
    client.post(f"{C}/assignments/{reject['id']}/close", headers=w.h["ta"])
    assert client.post(f"{C}/assignments/{reject['id']}/reopen", json={}, headers=w.h["ta"]).status_code == 422
    r = client.post(f"{C}/assignments/{reject['id']}/reopen", json={"due_date": _future(1)}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["accepting_submissions"] is True
    # The client clock is irrelevant: on-time submission recorded as not late.
    ok = client.post(f"/v1/assignments/{reject['id']}/submit", json={"content": "on time"}, headers=w.h["s1"])
    assert ok.status_code == 200
    session.expire_all()
    assert session.get(models.Submission, ok.json()["id"]).is_late is False


def test_link_must_be_http(client, world, on):
    w = world
    a = _assignment(client, w.h["ta"], w)
    r = client.post(f"/v1/assignments/{a['id']}/submit", json={"link": "javascript:alert(1)"}, headers=w.h["s1"])
    assert r.status_code == 422
    assert client.post(f"/v1/assignments/{a['id']}/submit", json={"link": "https://github.com/x/y"}, headers=w.h["s1"]).status_code == 200


# --- CA-05.7 attachments -----------------------------------------------------------------
def test_attachment_upload_validation_and_download(client, world, on, fake_storage):
    w = world
    a = _assignment(client, w.h["ta"], w)
    url = f"{C}/my/assignments/{a['id']}/submit"
    # Wrong extension / mismatched signature / mismatched MIME / empty / oversized.
    assert client.post(url, files={"file": ("run.exe", b"MZ\x90", "application/octet-stream")}, headers=w.h["s1"]).status_code == 415
    assert client.post(url, files={"file": ("fake.pdf", b"MZ\x90\x00", "application/pdf")}, headers=w.h["s1"]).status_code == 415
    assert client.post(url, files={"file": ("a.pdf", PDF, "image/png")}, headers=w.h["s1"]).status_code == 415
    assert client.post(url, files={"file": ("a.txt", b"ab\x00cd", "text/plain")}, headers=w.h["s1"]).status_code == 415
    assert client.post(url, files={"file": ("a.pdf", b"", "application/pdf")}, headers=w.h["s1"]).status_code == 422
    settings_cap = settings.CLASSROOM_ATTACHMENT_MAX_BYTES
    try:
        settings.CLASSROOM_ATTACHMENT_MAX_BYTES = 64
        big = PDF + b"0" * 100
        assert client.post(url, files={"file": ("big.pdf", big, "application/pdf")}, headers=w.h["s1"]).status_code == 413
    finally:
        settings.CLASSROOM_ATTACHMENT_MAX_BYTES = settings_cap
    assert fake_storage["store"] == {}
    # Valid upload with a hostile filename: the server builds the path.
    r = client.post(url, data={"content": "see file"}, files={"file": ("../../etc/My Report.PDF", PDF, "application/pdf")}, headers=w.h["s1"])
    assert r.status_code == 200, r.text
    att = r.json()["attachment"]
    assert att["filename"] == "My-Report.pdf" and att["size_bytes"] == len(PDF)
    (path,) = fake_storage["store"]
    assert path.startswith(f"{w.a.id}/submission/{w.s1.id}/") and ".." not in path
    # Download: owner + assigned teacher + admin yes; others no.
    dl = f"{C}/attachments/{att['id']}/download"
    for who in ("s1", "ta", "admin"):
        r = client.post(dl, headers=w.h[who])
        assert r.status_code == 200 and path in r.json()["download_url"], who
    for who in ("s2", "tb", "tu", "tbx", "sb"):
        assert client.post(dl, headers=w.h[who]).status_code == 404, who
    # Another student cannot replace s1's file: s2 submits its own row.
    r2 = client.post(url, files={"file": ("x.png", b"\x89PNG\r\n\x1a\n....", "image/png")}, headers=w.h["s2"])
    assert r2.status_code == 200
    assert len(fake_storage["store"]) == 2


def test_attachment_storage_off_and_orphan_cleanup(client, world, on, fake_storage, monkeypatch):
    w = world
    a = _assignment(client, w.h["ta"], w)
    url = f"{C}/my/assignments/{a['id']}/submit"
    from app.services import classroom as svc

    # DB failure after the upload -> uploaded object removed (no orphan).
    real_add = svc.SubmissionAttachment

    class Boom(Exception):
        pass

    def _explode(*args, **kwargs):
        raise Boom("db down")

    monkeypatch.setattr(svc, "SubmissionAttachment", _explode)
    with pytest.raises(Boom):
        client.post(url, files={"file": ("a.pdf", PDF, "application/pdf")}, headers=w.h["s1"])
    monkeypatch.setattr(svc, "SubmissionAttachment", real_add)
    assert fake_storage["store"] == {} and len(fake_storage["deleted"]) == 1
    monkeypatch.setattr(storage, "storage_enabled", lambda: False)
    assert client.post(url, files={"file": ("a.pdf", PDF, "application/pdf")}, headers=w.h["s1"]).status_code == 503


def test_old_attachments_kept_after_resubmission(client, world, on, fake_storage):
    w = world
    a = _assignment(client, w.h["ta"], w)
    url = f"{C}/my/assignments/{a['id']}/submit"
    r1 = client.post(url, files={"file": ("v1.pdf", PDF, "application/pdf")}, headers=w.h["s1"])
    sid = r1.json()["id"]
    r2 = client.post(url, files={"file": ("v2.pdf", PDF + b"2", "application/pdf")}, headers=w.h["s1"])
    assert r2.json()["revision_no"] == 2 and r2.json()["attachment"]["filename"] == "v2.pdf"
    detail = client.get(f"{C}/submissions/{sid}", headers=w.h["ta"]).json()
    assert [x["filename"] for x in detail["attachments"]] == ["v1.pdf", "v2.pdf"]
    assert len(fake_storage["store"]) == 2 and fake_storage["deleted"] == []


# --- CA-05.9 / .10 / .11 grading ---------------------------------------------------------
def test_grading_correction_and_resubmission_protection(client, world, on, session):
    w = world
    a = _assignment(client, w.h["ta"], w)
    sid = client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "v1"}, headers=w.h["s1"]).json()["id"]
    assert client.post(f"{C}/submissions/{sid}/grade", json={"marks": 11}, headers=w.h["ta"]).status_code == 400
    assert client.post(f"{C}/submissions/{sid}/grade", json={"marks": -1}, headers=w.h["ta"]).status_code == 422
    r = client.post(f"{C}/submissions/{sid}/grade", json={"marks": 7, "feedback": "Good"}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["status"] == "graded"
    assert client.post(f"{C}/submissions/{sid}/grade", json={"marks": 9}, headers=w.h["ta"]).status_code == 409
    assert client.patch(f"/v1/assignments/submissions/{sid}/grade", json={"marks": 9}, headers=w.h["ta"]).status_code == 409
    # Student sees the grade.
    me = client.get("/v1/assignments/me", headers=w.h["s1"]).json()[0]
    assert me["marks"] == 7 and me["submission_status"] == "graded"

    # M5 regression: resubmitting a graded submission is refused - nothing erased.
    r = client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "v2"}, headers=w.h["s1"])
    assert r.status_code == 409
    session.expire_all()
    s = session.get(models.Submission, sid)
    assert (s.marks, s.feedback, s.content, s.status.value) == (7, "Good", "v1", "graded")

    # Correction: reason required, stale edit refused, unauthorized refused.
    assert client.post(f"{C}/submissions/{sid}/correct-grade", json={"marks": 8, "reason": ""}, headers=w.h["ta"]).status_code == 422
    assert client.post(f"{C}/submissions/{sid}/correct-grade", json={"marks": 8, "reason": "Recount", "expected_marks": 6}, headers=w.h["ta"]).status_code == 409
    assert client.post(f"{C}/submissions/{sid}/correct-grade", json={"marks": 8, "reason": "Recount"}, headers=w.h["tb"]).status_code == 404
    r = client.post(f"{C}/submissions/{sid}/correct-grade", json={"marks": 8, "feedback": "Good+", "reason": "Recount", "expected_marks": 7}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["marks"] == 8

    # Teacher allows ONE resubmission; the graded version is kept in history.
    assert client.post(f"{C}/submissions/{sid}/resubmission", json={"allow": True}, headers=w.h["tb"]).status_code == 404
    assert client.post(f"{C}/submissions/{sid}/resubmission", json={"allow": True}, headers=w.h["ta"]).json()["resubmission_allowed"] is True
    my = client.get(f"{C}/my/assignments/{a['id']}", headers=w.h["s1"]).json()
    assert my["can_submit"] is True
    r = client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "v2"}, headers=w.h["s1"])
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    assert client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "v3"}, headers=w.h["s1"]).status_code == 200  # ungraded -> free
    detail = client.get(f"{C}/submissions/{sid}", headers=w.h["ta"]).json()
    assert detail["revision_no"] == 3 and detail["resubmission_allowed"] is False
    assert [(v["revision_no"], v["marks"], v["feedback"], v["content"]) for v in detail["revisions"]] == [
        (1, 8, "Good+", "v1"), (2, None, None, "v2"),
    ]
    assert [(e["kind"], e["old_marks"], e["new_marks"]) for e in detail["grade_events"]] == [
        ("grade", None, 7), ("correction", 7, 8),
    ]
    # Regrade of the new version.
    r = client.post(f"{C}/submissions/{sid}/grade", json={"marks": 9, "feedback": "Better"}, headers=w.h["ta"])
    assert r.status_code == 200
    assert r.json()["grade_events"][-1]["kind"] == "regrade"
    # The student's own history keeps the earlier graded version.
    mine = client.get(f"{C}/my/assignments/{a['id']}", headers=w.h["s1"]).json()
    assert mine["submission"]["marks"] == 9 and mine["revisions"][0]["marks"] == 8
    assert client.get(f"{C}/my/assignments/{a['id']}", headers=w.h["s2"]).json()["submission"] is None
    assert len(_audit(session, "submission.grade_correct")) == 1
    assert len(_audit(session, "submission.resubmit_after_grade")) == 1


def test_concurrent_first_grade_is_single(client, world, on, session):
    """Two graders: the second sees 'already graded' (row lock on Postgres;
    the state check makes it deterministic on SQLite too)."""
    w = world
    a = _assignment(client, w.h["ta"], w)
    sid = client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "v1"}, headers=w.h["s1"]).json()["id"]
    first = client.post(f"{C}/submissions/{sid}/grade", json={"marks": 5}, headers=w.h["ta"])
    second = client.post(f"{C}/submissions/{sid}/grade", json={"marks": 6}, headers=w.h["admin"])
    assert (first.status_code, second.status_code) == (200, 409)
    session.expire_all()
    assert session.query(models.GradeEvent).count() == 1


def test_student_isolation_of_submissions(client, world, on):
    w = world
    a = _assignment(client, w.h["ta"], w)
    client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "secret answer"}, headers=w.h["s1"])
    assert client.get(f"{C}/my/assignments/{a['id']}", headers=w.h["s2"]).json()["submission"] is None
    assert client.get(f"{C}/my/assignments/{a['id']}", headers=w.h["s3"]).status_code == 404
    assert client.get(f"{C}/assignments/{a['id']}/submissions", headers=w.h["s1"]).status_code == 403
    assert client.get(f"{C}/workspace", headers=w.h["s1"]).status_code == 403


# --- CA-05.12 results ---------------------------------------------------------------------
def test_results_draft_publish_correct(client, world, on, session):
    w = world
    # A pre-CA-05 result (published by default) stays visible.
    session.add(models.Result(tenant_id=w.a.id, student_id=w.s2.id, subject_id=w.py.id, marks_obtained=60, max_marks=100, grade_point=7))
    session.commit()
    r = client.post(f"{C}/results", json={"student_id": w.s1.id, "subject_id": w.py.id, "marks_obtained": 81, "max_marks": 100}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["grade_point"] == 9.0
    rid = r.json()["id"]
    assert client.get("/v1/academics/me/results", headers=w.h["s1"]).json() == []
    assert client.get("/v1/academics/me/summary", headers=w.h["s1"]).json()["cgpa"] == 0.0
    assert len(client.get("/v1/academics/me/results", headers=w.h["s2"]).json()) == 1
    # Draft edits overwrite (logged); unauthorized teachers / institutes cannot touch it.
    assert client.post(f"{C}/results", json={"student_id": w.s1.id, "subject_id": w.py.id, "marks_obtained": 85}, headers=w.h["ta"]).json()["marks_obtained"] == 85
    assert client.post(f"{C}/results", json={"student_id": w.s1.id, "subject_id": w.py.id, "marks_obtained": 1}, headers=w.h["tb"]).status_code == 404
    assert client.post(f"{C}/results/publish", json={"subject_id": w.py.id, "section_id": w.sec_a.id}, headers=w.h["tb"]).status_code == 404
    assert client.post(f"{C}/results/publish", json={"subject_id": w.py.id, "section_id": w.sec_a.id}, headers=w.h["tbx"]).status_code == 404
    r = client.post(f"{C}/results/publish", json={"subject_id": w.py.id, "section_id": w.sec_a.id}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["published"] == 1
    assert client.post(f"{C}/results/publish", json={"subject_id": w.py.id, "section_id": w.sec_a.id}, headers=w.h["ta"]).status_code == 409
    mine = client.get("/v1/academics/me/results", headers=w.h["s1"]).json()
    assert mine[0]["marks_obtained"] == 85
    # A published result is not silently overwritten.
    assert client.post(f"{C}/results", json={"student_id": w.s1.id, "subject_id": w.py.id, "marks_obtained": 10}, headers=w.h["ta"]).status_code == 409
    assert client.post("/v1/academics/results", json={"student_id": w.s1.id, "subject_id": w.py.id, "marks_obtained": 10, "max_marks": 100}, headers=w.h["ta"]).status_code == 409
    body = {"marks_obtained": 88, "max_marks": 100, "reason": "Re-evaluation", "expected_marks": 85}
    assert client.post(f"{C}/results/{rid}/correct", json={**body, "reason": "x"}, headers=w.h["ta"]).status_code == 422
    assert client.post(f"{C}/results/{rid}/correct", json=body, headers=w.h["tb"]).status_code == 404
    r = client.post(f"{C}/results/{rid}/correct", json=body, headers=w.h["admin"])
    assert r.status_code == 200 and r.json()["marks_obtained"] == 88
    assert client.post(f"{C}/results/{rid}/correct", json=body, headers=w.h["ta"]).status_code == 409  # stale
    hist = client.get(f"{C}/results/{rid}/history", headers=w.h["ta"]).json()
    assert [h["kind"] for h in hist] == ["draft_save", "draft_save", "publish", "correction"]
    assert hist[-1]["old_marks"] == 85 and hist[-1]["new_marks"] == 88 and hist[-1]["actor_name"] == "Admin A"
    rows = client.get(f"{C}/results?subject_id={w.py.id}&section_id={w.sec_a.id}", headers=w.h["ta"]).json()
    assert {x["student_id"]: (x["result"] or {}).get("status") for x in rows} == {w.s1.id: "published", w.s2.id: "published"}
    rep = client.get(f"{C}/reports/results?subject_id={w.py.id}&section_id={w.sec_a.id}", headers=w.h["ta"]).json()
    assert (rep["roster"], rep["published"], rep["draft"], rep["missing"]) == (2, 2, 0, 0)
    assert len(_audit(session, "result.publish")) == 1 and len(_audit(session, "result.correct")) == 1
    session.expire_all()
    assert session.query(models.Notification).filter_by(type="results_published", user_id=w.s1.id).count() == 1


# --- CA-05.13 announcements -----------------------------------------------------------------
def test_section_announcements(client, world, on, session):
    w = world
    assert client.post(f"{C}/announcements", json={"section_id": w.sec_b.id, "title": "t", "body": "b"}, headers=w.h["ta"]).status_code == 404
    assert client.post(f"{C}/announcements", json={"section_id": w.sec_x.id, "title": "t", "body": "b"}, headers=w.h["ta"]).status_code == 404
    r = client.post(f"{C}/announcements", json={"section_id": w.sec_a.id, "title": "Quiz Friday", "body": "Chapter 3"}, headers=w.h["ta"])
    assert r.status_code == 201 and r.json()["status"] == "draft"
    aid = r.json()["id"]
    titles = lambda who: [x["title"] for x in client.get("/v1/announcements", headers=w.h[who]).json()]  # noqa: E731
    assert "Quiz Friday" not in titles("s1")
    assert client.patch(f"{C}/announcements/{aid}", json={"body": "Chapter 3 and 4"}, headers=w.h["ta"]).status_code == 200
    assert client.patch(f"{C}/announcements/{aid}", json={"body": "x"}, headers=w.h["tb"]).status_code == 404
    assert client.post(f"{C}/announcements/{aid}/publish", headers=w.h["ta"]).json()["status"] == "published"
    assert "Quiz Friday" in titles("s1") and "Quiz Friday" in titles("s2")
    assert "Quiz Friday" not in titles("s3") and "Quiz Friday" not in titles("tb") and "Quiz Friday" not in titles("sb")
    assert "Quiz Friday" in titles("admin")
    session.expire_all()
    assert session.query(models.Notification).filter_by(type="announcement").count() == 2
    assert client.post(f"{C}/announcements/{aid}/archive", headers=w.h["ta"]).json()["status"] == "archived"
    assert "Quiz Friday" not in titles("s1")
    assert client.patch(f"{C}/announcements/{aid}", json={"body": "x"}, headers=w.h["ta"]).status_code == 409
    lst = client.get(f"{C}/announcements", headers=w.h["ta"]).json()
    assert [x["id"] for x in lst] == [aid] and client.get(f"{C}/announcements", headers=w.h["tb"]).json() == []
    # Legacy institute-wide posts unchanged.
    client.post("/v1/announcements", json={"title": "Holiday", "body": "Monday"}, headers=w.h["admin"])
    assert "Holiday" in titles("s3") and "Holiday" in titles("tb")
    assert len(_audit(session, "announcement.publish")) == 1


# --- CA-05.14 leave / OD ------------------------------------------------------------------------
def test_leave_decision_authority(client, world, on, session):
    w = world
    body = {"request_type": "leave", "category": "medical", "title": "Fever", "start_date": str(date.today()), "end_date": str(date.today())}
    r1 = client.post("/v1/leave", json=body, headers=w.h["s1"])
    r3 = client.post("/v1/leave", json=body, headers=w.h["s3"])
    assert r1.status_code == 201 and r3.status_code == 201
    q1, q3 = r1.json()["id"], r3.json()["id"]
    assert [x["id"] for x in client.get("/v1/leave", headers=w.h["ta"]).json()] == [q1]
    assert {x["id"] for x in client.get("/v1/leave", headers=w.h["admin"]).json()} == {q1, q3}
    assert client.get(f"/v1/leave/{q3}", headers=w.h["ta"]).status_code == 404
    assert client.get(f"/v1/leave/{q3}", headers=w.h["tpo"]).status_code == 200  # TPO unchanged
    assert client.patch(f"/v1/leave/{q3}/decision", json={"status": "approved"}, headers=w.h["ta"]).status_code == 404
    assert client.patch(f"/v1/leave/{q3}/decision", json={"status": "approved"}, headers=w.h["tu"]).status_code == 404
    assert client.patch(f"/v1/leave/{q1}/decision", json={"status": "rejected"}, headers=w.h["ta"]).status_code == 422
    r = client.patch(f"/v1/leave/{q1}/decision", json={"status": "rejected", "review_note": "No certificate"}, headers=w.h["ta"])
    assert r.status_code == 200 and r.json()["status"] == "rejected" and r.json()["reviewer_name"] == "Teacher A"
    assert client.patch(f"/v1/leave/{q1}/decision", json={"status": "approved"}, headers=w.h["admin"]).status_code == 409
    assert client.get("/v1/leave/me", headers=w.h["s1"]).json()[0]["status"] == "rejected"
    assert client.patch(f"/v1/leave/{q3}/decision", json={"status": "approved"}, headers=w.h["tb"]).status_code == 200
    assert len(_audit(session, "leave.rejected")) == 1 and len(_audit(session, "leave.approved")) == 1
    session.expire_all()
    assert session.query(models.Notification).filter_by(type="leave_decision").count() == 2
    # Bulk OD by a teacher: other sections' students are skipped.
    od = {"student_ids": [w.s1.id, w.s3.id], "category": "fest", "title": "Fest", "start_date": str(date.today()), "end_date": str(date.today())}
    r = client.post("/v1/leave/bulk-od", json=od, headers=w.h["ta"])
    assert r.status_code == 201 and r.json()["created"] == 1 and r.json()["skipped"] == [w.s3.id]


def test_leave_flag_off_any_teacher_decides(client, world):
    w = world
    body = {"request_type": "leave", "category": "medical", "title": "Fever", "start_date": str(date.today()), "end_date": str(date.today())}
    q3 = client.post("/v1/leave", json=body, headers=w.h["s3"]).json()["id"]
    assert client.patch(f"/v1/leave/{q3}/decision", json={"status": "rejected"}, headers=w.h["tu"]).status_code == 200


# --- CA-05.2 / 05.15 workspace, reports, pagination -----------------------------------------------
def test_workspace_and_reports(client, world, on, session):
    w = world
    a = _assignment(client, w.h["ta"], w, due=_future(2))
    _assignment(client, w.h["tb"], w, section=w.sec_b, subject="dbms")
    client.post(f"/v1/assignments/{a['id']}/submit", json={"content": "x"}, headers=w.h["s1"])
    day = str(date.today())
    client.post("/v1/attendance/mark", json={"section_id": w.sec_a.id, "date": day, "records": [{"student_id": w.s1.id, "status": "present"}, {"student_id": w.s2.id, "status": "absent"}]}, headers=w.h["ta"])
    ws = client.get(f"{C}/workspace?on_date={day}", headers=w.h["ta"]).json()
    assert (ws["class_count"], ws["student_count"], ws["active_assignments"], ws["pending_grading"]) == (1, 2, 1, 1)
    assert ws["attendance_today_marked"] == 1 and ws["upcoming_deadlines"][0]["assignment_id"] == a["id"]
    assert ws["recent_activity"][0]["summary"].startswith("Student One")
    assert client.get(f"{C}/workspace", headers=w.h["tu"]).json()["class_count"] == 0

    rep = client.get(f"{C}/reports/attendance?section_id={w.sec_a.id}", headers=w.h["ta"]).json()
    assert {r["student_id"]: r["percentage"] for r in rep} == {w.s1.id: 100.0, w.s2.id: 0.0}
    assert client.get(f"{C}/reports/attendance?section_id={w.sec_b.id}", headers=w.h["ta"]).status_code == 404
    rows = client.get(f"{C}/reports/assignments", headers=w.h["ta"]).json()
    assert [(r["assignment_id"], r["submitted"], r["not_submitted"]) for r in rows] == [(a["id"], 1, 1)]
    q = client.get(f"{C}/reports/grading-queue", headers=w.h["ta"])
    assert q.headers["X-Total-Count"] == "1" and q.json()[0]["student_name"] == "Student One"
    assert client.get(f"{C}/reports/grading-queue", headers=w.h["tb"]).json() == []

    # Pagination with X-Total-Count beyond the default 50.
    extra = [models.User(email=f"p{i}@a.dev", full_name=f"P{i:03d}", hashed_password="x", role=models.UserRole.student, tenant_id=w.a.id, section_id=w.sec_a.id) for i in range(60)]
    session.add_all(extra)
    session.commit()
    r = client.get(f"{C}/sections/{w.sec_a.id}/roster?limit=50&offset=50", headers=w.h["ta"])
    assert r.headers["X-Total-Count"] == "62" and len(r.json()) == 12
    r = client.get(f"{C}/assignments/{a['id']}/submissions?limit=10", headers=w.h["ta"])
    assert r.headers["X-Total-Count"] == "62" and len(r.json()) == 10


def test_materials_and_timetable_writes_scoped(client, world, on):
    w = world
    m = {"section_id": w.sec_b.id, "title": "Notes", "content": "x", "category": "notes"}
    assert client.post("/v1/materials", json=m, headers=w.h["ta"]).status_code == 404
    m["section_id"] = w.sec_a.id
    assert client.post("/v1/materials", json=m, headers=w.h["ta"]).status_code == 201
    assert len(client.get("/v1/materials", headers=w.h["tb"]).json()) == 0
    t = {"section_id": w.sec_b.id, "day_of_week": 0, "start_time": "09:00", "end_time": "10:00"}
    assert client.post("/v1/timetable", json=t, headers=w.h["ta"]).status_code == 404


# --- final-acceptance corrections (2026-11-30) ------------------------------------
def _student_ids(client, h, section_id=None):
    url = "/v1/people/students" + (f"?section_id={section_id}" if section_id else "")
    r = client.get(url, headers=h)
    return r.status_code, ({u["id"] for u in r.json()} if r.status_code == 200 else None)


def test_student_listing_scoped_with_and_without_section_filter(client, world, on):
    w = world
    assert _student_ids(client, w.h["ta"]) == (200, {w.s1.id, w.s2.id})  # unfiltered: own section only
    assert _student_ids(client, w.h["tb"]) == (200, {w.s3.id})
    assert _student_ids(client, w.h["tu"]) == (200, set())  # no assignment -> nobody
    assert _student_ids(client, w.h["ta"], w.sec_a.id) == (200, {w.s1.id, w.s2.id})
    assert _student_ids(client, w.h["ta"], w.sec_b.id)[0] == 404  # other teacher's section
    assert _student_ids(client, w.h["ta"], w.sec_x.id)[0] == 404  # other institute
    assert _student_ids(client, w.h["admin"]) == (200, {w.s1.id, w.s2.id, w.s3.id})
    assert _student_ids(client, w.h["tpo"]) == (200, {w.s1.id, w.s2.id, w.s3.id})
    assert _student_ids(client, w.h["tbx"]) == (200, {w.student_b.id})
    r = client.get("/v1/people/students?limit=1", headers=w.h["ta"])
    assert r.headers["X-Total-Count"] == "2"  # the total never counts other sections
    assert client.get("/v1/people/students", headers=w.h["s1"]).status_code == 403


def test_student_listing_flag_off_unchanged_but_cross_institute_section_404(client, world):
    w = world
    assert _student_ids(client, w.h["tu"]) == (200, {w.s1.id, w.s2.id, w.s3.id})  # legacy behaviour
    assert _student_ids(client, w.h["ta"], w.sec_b.id) == (200, {w.s3.id})
    assert _student_ids(client, w.h["ta"], w.sec_x.id)[0] == 404


def _legacy_assignment(client, w):
    body = {"section_id": w.sec_a.id, "subject_id": w.py.id, "title": "Legacy", "due_date": _future(), "max_marks": 10}
    r = client.post("/v1/assignments", json=body, headers=w.h["ta"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.mark.parametrize("flag", ["off", "on"])
def test_resubmission_never_erases_a_grade(client, world, session, monkeypatch, flag):
    """M5 regression with the feature OFF (legacy route) and ON."""
    w = world
    if flag == "on":
        monkeypatch.setattr(settings, "TEACHING_CLASSROOM_ENABLED", True)
        monkeypatch.setattr(settings, "TEACHING_CLASSROOM_TENANT_IDS", str(w.a.id))
    aid = _legacy_assignment(client, w)
    r1 = client.post(f"/v1/assignments/{aid}/submit", json={"content": "v1"}, headers=w.h["s1"])
    assert r1.status_code == 200
    sid = r1.json()["id"]
    # An ungraded resubmission replaces the work but keeps the earlier version.
    r2 = client.post(f"/v1/assignments/{aid}/submit", json={"content": "v2", "link": None}, headers=w.h["s1"])
    assert r2.status_code == 200 and r2.json()["content"] == "v2"
    g = client.patch(f"/v1/assignments/submissions/{sid}/grade", json={"marks": 7, "feedback": "Good"}, headers=w.h["ta"])
    assert g.status_code == 200 and g.json()["status"] == "graded"
    # Resubmitting a graded submission is refused; nothing is erased.
    r3 = client.post(f"/v1/assignments/{aid}/submit", json={"content": "v3"}, headers=w.h["s1"])
    assert r3.status_code == 409
    session.expire_all()
    s = session.get(models.Submission, sid)
    assert (s.marks, s.feedback, s.content, s.status.value, s.graded_by_id) == (7, "Good", "v2", "graded", w.ta.id)
    assert s.graded_at is not None
    revs = session.query(models.SubmissionRevision).filter_by(submission_id=sid).all()
    assert [(r.revision_no, r.content) for r in revs] == [(1, "v1")]
    mine = client.get(f"/v1/assignments/{aid}/my-submission", headers=w.h["s1"]).json()
    assert (mine["marks"], mine["feedback"]) == (7, "Good")
    events = session.query(models.GradeEvent).filter_by(submission_id=sid).order_by(models.GradeEvent.id).all()
    assert [(e.kind, e.new_marks) for e in events] == [("grade", 7)]
    if flag == "off":
        # Legacy regrade still works, and the old grade is kept in history + audit.
        g2 = client.patch(f"/v1/assignments/submissions/{sid}/grade", json={"marks": 9, "feedback": "Better"}, headers=w.h["ta"])
        assert g2.status_code == 200 and g2.json()["marks"] == 9
        session.expire_all()
        events = session.query(models.GradeEvent).filter_by(submission_id=sid).order_by(models.GradeEvent.id).all()
        last = events[-1]
        assert (last.kind, last.old_marks, last.new_marks, last.old_feedback, last.new_feedback) == ("correction", 7, 9, "Good", "Better")
        assert len(_audit(session, "submission.grade_correct")) == 1
        # Legacy validation unchanged: non-http links and no-deadline behaviour.
        assert client.post(f"/v1/assignments/{aid}/submit", json={}, headers=w.h["s2"]).status_code == 400
        assert client.post(f"/v1/assignments/{aid}/submit", json={"link": "drive-folder-name"}, headers=w.h["s2"]).status_code == 200
    else:
        # Feature on: regrade only via the audited correction route.
        assert client.patch(f"/v1/assignments/submissions/{sid}/grade", json={"marks": 9}, headers=w.h["ta"]).status_code == 409
        r = client.post(f"{C}/submissions/{sid}/correct-grade", json={"marks": 9, "reason": "Recount"}, headers=w.h["ta"])
        assert r.status_code == 200
