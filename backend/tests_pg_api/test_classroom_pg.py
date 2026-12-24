"""CA-05 Teaching & Classroom Management on real Postgres (FORCE RLS, NOBYPASSRLS role).

Opt-in (skipped without RLS_TEST_DATABASE_URL; see conftest.py for the
fail-closed safety gate). Mirrors the key tests/test_classroom.py guarantees
against the real database:

* the whole teacher workflow (attendance + correction, assignment lifecycle,
  submission, grading, grade correction, permitted resubmission, results
  draft -> publish -> correction, section announcement, leave decision) runs
  as app_user, and every new CA-05 row is tenant-stamped and invisible under
  another institute's GUC or with no GUC at all;
* another institute's ids are 404 and an unmapped teacher reaches nothing;
* the grading row lock: a grade request blocks while another transaction holds
  the submission row, and two graders never both succeed.

Synthetic data only; the ``campus`` fixture deletes its tenants (cascade),
which also proves the new history tables never block an institute deletion.
"""

from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from flowkit import _d

C = "/v1/classroom"
IA = "/v1/institute-admin"
NEW_TABLES = (
    "attendance_corrections", "submission_revisions", "grade_events",
    "submission_attachments", "result_events",
)


@pytest.fixture
def cls(monkeypatch, campus):
    from app.core.config import settings

    monkeypatch.setattr(settings, "INSTITUTE_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_ENABLED", True)
    monkeypatch.setattr(
        settings, "TEACHING_CLASSROOM_TENANT_IDS", f"{campus.a.tenant},{campus.b.tenant}"
    )
    for t in (campus.a, campus.b):
        subj = t.teacher.post("/v1/academics/subjects", json={
            "name": f"Subject {t.key}", "code": f"SUB{t.key.upper()}", "credits": 4,
            "semester": 3, "department_id": t.dept})
        assert subj.status_code == 201, _d(subj)
        t.subject = subj.json()["id"]
        _ok(t.admin.post(f"{IA}/faculty/section-assignments", json={
            "teacher_id": t.teacher.id, "section_id": t.section, "is_class_teacher": True}), 201)
        _ok(t.admin.post(f"{IA}/faculty/subject-assignments", json={
            "teacher_id": t.teacher.id, "subject_id": t.subject, "section_id": t.section}), 201)
    return campus


def _ok(r, code=200):
    assert r.status_code == code, _d(r)
    return r.json()


def _future(days=3) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def _assignment(t, **kw):
    return _ok(t.teacher.post(f"{C}/assignments", json={
        "section_id": t.section, "subject_id": t.subject, "title": "Lab", "due_date": _future(),
        "max_marks": 10, "publish": True, **kw}), 201)


def test_pg_full_teacher_workflow_rows_are_tenant_isolated(cls, sql):
    a, b = cls.a, cls.b
    today = str(date.today())
    # Attendance + correction.
    _ok(a.teacher.post("/v1/attendance/mark", json={"section_id": a.section, "date": today, "records": [
        {"student_id": a.student.id, "status": "absent"}, {"student_id": a.student2.id, "status": "present"}]}))
    sheet = _ok(a.teacher.get(f"{C}/sections/{a.section}/attendance-sheet?date={today}"))
    rec = next(r["record_id"] for r in sheet["rows"] if r["student_id"] == a.student.id)
    _ok(a.teacher.post(f"{C}/attendance/{rec}/correct", json={"status": "present", "reason": "Arrived late, was present"}))
    # Assignment -> submission -> grade -> correction -> permitted resubmission -> regrade.
    asg = _assignment(a)
    sub = _ok(a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v1"}))
    _ok(a.teacher.post(f"{C}/submissions/{sub['id']}/grade", json={"marks": 6, "feedback": "ok"}))
    assert a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v2"}).status_code == 409
    _ok(a.teacher.post(f"{C}/submissions/{sub['id']}/correct-grade", json={"marks": 7, "reason": "Recounted rubric"}))
    _ok(a.teacher.post(f"{C}/submissions/{sub['id']}/resubmission", json={"allow": True}))
    _ok(a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v2"}))
    detail = _ok(a.teacher.post(f"{C}/submissions/{sub['id']}/grade", json={"marks": 9}))
    assert detail["revisions"][0]["marks"] == 7 and detail["grade_events"][-1]["kind"] == "regrade"
    # Results.
    res = _ok(a.teacher.post(f"{C}/results", json={"student_id": a.student.id, "subject_id": a.subject, "marks_obtained": 70}))
    assert _ok(a.student.get("/v1/academics/me/results")) == []
    assert _ok(a.teacher.post(f"{C}/results/publish", json={"subject_id": a.subject, "section_id": a.section}))["published"] == 1
    assert len(_ok(a.student.get("/v1/academics/me/results"))) == 1
    _ok(a.teacher.post(f"{C}/results/{res['id']}/correct", json={"marks_obtained": 72, "max_marks": 100, "reason": "Re-evaluation"}))
    # Section announcement + leave decision.
    ann = _ok(a.teacher.post(f"{C}/announcements", json={"section_id": a.section, "title": "Quiz", "body": "Friday", "publish": True}), 201)
    assert any(x["id"] == ann["id"] for x in _ok(a.student.get("/v1/announcements")))
    assert all(x["id"] != ann["id"] for x in _ok(b.student.get("/v1/announcements")))
    lv = _ok(a.student.post("/v1/leave", json={"request_type": "leave", "category": "medical", "title": "Fever",
                                               "start_date": today, "end_date": today}), 201)
    _ok(a.teacher.patch(f"/v1/leave/{lv['id']}/decision", json={"status": "approved"}))

    for table in NEW_TABLES:
        if table == "submission_attachments":
            continue  # needs storage; covered on SQLite with a fake store
        under_a = sql(f'SELECT count(*) AS n FROM "{table}"', tenant=a.tenant)[0]["n"]
        under_b = sql(f'SELECT count(*) AS n FROM "{table}" WHERE tenant_id = :t', {"t": a.tenant}, tenant=b.tenant)[0]["n"]
        assert under_a >= 1, table
        assert under_b == 0, table
        assert sql(f'SELECT count(*) AS n FROM "{table}" WHERE tenant_id = :t', {"t": a.tenant})[0]["n"] == 0, table
    stamped = sql("SELECT DISTINCT tenant_id FROM grade_events", tenant=a.tenant)
    assert [r["tenant_id"] for r in stamped] == [a.tenant]
    actions = {r["action"] for r in sql("SELECT action FROM audit_logs", tenant=a.tenant)}
    assert {"attendance.correct", "submission.grade_correct", "result.publish", "result.correct",
            "announcement.create", "leave.approved"} <= actions


def test_pg_cross_institute_and_unmapped_teacher(cls):
    a, b = cls.a, cls.b
    asg = _assignment(a)
    sub = _ok(a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v1"}))
    for actor in (b.teacher, b.admin):
        assert actor.get(f"{C}/assignments/{asg['id']}").status_code == 404
        assert actor.post(f"{C}/submissions/{sub['id']}/grade", json={"marks": 1}).status_code == 404
        assert actor.get(f"{C}/sections/{a.section}/roster").status_code == 404
        mark = {"section_id": a.section, "date": str(date.today()), "records": [{"student_id": a.student.id, "status": "present"}]}
        assert actor.post("/v1/attendance/mark", json=mark).status_code == 404
    assert [c["section_id"] for c in _ok(b.teacher.get(f"{C}/classes"))] == [b.section]
    # Remove A's teacher mappings: the same teacher now reaches nothing.
    for m in _ok(a.admin.get(f"{IA}/faculty/section-assignments")):
        assert a.admin.delete(f"{IA}/faculty/section-assignments/{m['id']}").status_code == 204
    for m in _ok(a.admin.get(f"{IA}/faculty/subject-assignments")):
        assert a.admin.delete(f"{IA}/faculty/subject-assignments/{m['id']}").status_code == 204
    assert _ok(a.teacher.get(f"{C}/classes")) == []
    assert a.teacher.get(f"{C}/assignments/{asg['id']}").status_code == 404
    assert a.admin.get(f"{C}/assignments/{asg['id']}").status_code == 200  # admin unchanged


def _wait_until_blocked(aux_engine, n, deadline_s=30.0):
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        with aux_engine.connect() as c:
            got = c.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND wait_event_type = 'Lock' AND state = 'active'"
            )).scalar()
        if got >= n:
            return
        time.sleep(0.05)
    raise AssertionError(f"expected {n} request(s) blocked on the submission lock")


def _in_thread(fn):
    out = {}

    def run():
        out["r"] = fn()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, out


def test_pg_concurrent_graders_serialize_on_submission_row(cls, aux_engine, sql):
    a = cls.a
    asg = _assignment(a)
    sub = _ok(a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v1"}))
    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(a.tenant)})
        holder.execute(text("SELECT id FROM submissions WHERE id = :s FOR UPDATE"), {"s": sub["id"]})
        t1, o1 = _in_thread(lambda: a.teacher.post(f"{C}/submissions/{sub['id']}/grade", json={"marks": 5}))
        _wait_until_blocked(aux_engine, 1)
        t2, o2 = _in_thread(lambda: a.admin.post(f"{C}/submissions/{sub['id']}/grade", json={"marks": 6}))
        _wait_until_blocked(aux_engine, 2)
        assert "r" not in o1 and "r" not in o2
        tx.commit()
    t1.join(60)
    t2.join(60)
    codes = sorted([o1["r"].status_code, o2["r"].status_code])
    assert codes == [200, 409], (_d(o1["r"]), _d(o2["r"]))
    assert sql("SELECT count(*) AS n FROM grade_events WHERE submission_id = :s", {"s": sub["id"]}, tenant=a.tenant)[0]["n"] == 1


def _ids(actor, section=None):
    r = actor.get("/v1/people/students" + (f"?section_id={section}" if section else ""))
    return r.status_code, ({u["id"] for u in r.json()} if r.status_code == 200 else None)


def test_pg_teacher_student_listing_scoped_filtered_and_unfiltered(cls, sql):
    a, b = cls.a, cls.b
    sec2 = _ok(a.admin.post(f"/v1/admin/departments/{a.dept}/sections", json={"name": "S2"}), 201)["id"]
    _ok(a.admin.patch(f"/v1/admin/users/{a.student2.id}/section", json={"section_id": sec2}))
    both = {a.student.id, a.student2.id}
    assert _ids(a.teacher) == (200, {a.student.id})          # unfiltered: own section only
    assert _ids(a.teacher, a.section) == (200, {a.student.id})
    assert _ids(a.teacher, sec2)[0] == 404                    # unassigned section
    assert _ids(a.teacher, b.section)[0] == 404               # other institute
    assert _ids(a.admin) == (200, both)                       # admin keeps institute-wide
    assert _ids(a.tpo) == (200, both)                         # TPO unchanged
    assert _ids(b.teacher) == (200, {b.student.id, b.student2.id})
    # A teacher with no mapping sees nobody.
    for m in _ok(a.admin.get(f"{IA}/faculty/section-assignments")):
        assert a.admin.delete(f"{IA}/faculty/section-assignments/{m['id']}").status_code == 204
    for m in _ok(a.admin.get(f"{IA}/faculty/subject-assignments")):
        assert a.admin.delete(f"{IA}/faculty/subject-assignments/{m['id']}").status_code == 204
    assert _ids(a.teacher) == (200, set())


def test_pg_legacy_resubmission_never_erases_a_grade(campus, sql):
    """Feature OFF (legacy route) on real Postgres: graded work is locked, earlier
    versions and every grading action are kept."""
    a = campus.a
    asg = _ok(a.teacher.post("/v1/assignments", json={"section_id": a.section, "title": "Legacy", "due_date": _future(), "max_marks": 10}), 201)
    sub = _ok(a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v1"}))
    _ok(a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v2"}))
    _ok(a.teacher.patch(f"/v1/assignments/submissions/{sub['id']}/grade", json={"marks": 6, "feedback": "ok"}))
    assert a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v3"}).status_code == 409
    row = sql("SELECT marks, feedback, content, status FROM submissions WHERE id = :s", {"s": sub["id"]}, tenant=a.tenant)[0]
    assert (row["marks"], row["feedback"], row["content"], row["status"]) == (6, "ok", "v2", "graded")
    _ok(a.teacher.patch(f"/v1/assignments/submissions/{sub['id']}/grade", json={"marks": 8, "feedback": "better"}))
    revs = sql("SELECT revision_no, content FROM submission_revisions WHERE submission_id = :s", {"s": sub["id"]}, tenant=a.tenant)
    assert [(r["revision_no"], r["content"]) for r in revs] == [(1, "v1")]
    ev = sql("SELECT kind, old_marks, new_marks FROM grade_events WHERE submission_id = :s ORDER BY id", {"s": sub["id"]}, tenant=a.tenant)
    assert [(e["kind"], e["old_marks"], e["new_marks"]) for e in ev] == [("grade", None, 6), ("correction", 6, 8)]
    assert sql("SELECT count(*) AS n FROM grade_events WHERE submission_id = :s", {"s": sub["id"]}, tenant=campus.b.tenant)[0]["n"] == 0
