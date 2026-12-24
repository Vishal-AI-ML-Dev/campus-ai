"""CA-06 Student Experience & Lifecycle on real Postgres (FORCE RLS, NOBYPASSRLS role).

Opt-in (skipped without RLS_TEST_DATABASE_URL; see conftest.py for the
fail-closed safety gate). Mirrors the key tests/test_student_experience.py
guarantees against the real database, running as app_user:

* every /student read model works on Postgres (dashboard, academics,
  attendance, assignments, grades, reminders, notifications, materials,
  portfolio, placement, résumé PDF, export);
* ``student_profiles`` rows are tenant-stamped and invisible under another
  institute's GUC or with no GUC; a row pointing at another institute's
  student is refused by the database (composite FK + RLS WITH CHECK);
* portfolio edits and the flag-gated "assignment published" notification;
* another institute's student never reaches institute A's records (404).

Synthetic data only; the ``campus`` fixture deletes its tenants (cascade),
which also proves ``student_profiles`` never blocks an institute deletion.
"""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import DBAPIError

from flowkit import _d

S = "/v1/student"
C = "/v1/classroom"
IA = "/v1/institute-admin"


@pytest.fixture
def hub(monkeypatch, campus):
    from app.core.config import settings

    tenants = f"{campus.a.tenant},{campus.b.tenant}"
    monkeypatch.setattr(settings, "INSTITUTE_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_ENABLED", True)
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_TENANT_IDS", tenants)
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_ENABLED", True)
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_TENANT_IDS", tenants)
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
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else r


def _future(days=3) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def test_pg_student_hub_end_to_end_and_isolation(hub, sql):
    a, b = hub.a, hub.b
    today = str(date.today())
    # Real activity created by staff through the existing routes.
    _ok(a.teacher.post("/v1/attendance/mark", json={"section_id": a.section, "date": today, "records": [
        {"student_id": a.student.id, "status": "present"}, {"student_id": a.student2.id, "status": "absent"}]}))
    asg = _ok(a.teacher.post(f"{C}/assignments", json={
        "section_id": a.section, "subject_id": a.subject, "title": "Lab", "due_date": _future(),
        "max_marks": 10, "publish": True}), 201)
    sub = _ok(a.student.post(f"/v1/assignments/{asg['id']}/submit", json={"content": "v1"}))
    _ok(a.teacher.post(f"{C}/submissions/{sub['id']}/grade", json={"marks": 8, "feedback": "Good"}))
    res = _ok(a.teacher.post(f"{C}/results", json={"student_id": a.student.id, "subject_id": a.subject, "marks_obtained": 70}))
    assert _ok(a.student.get(f"{S}/progress"))["published_subjects"] == 0  # draft hidden
    _ok(a.teacher.post(f"{C}/results/publish", json={"subject_id": a.subject, "section_id": a.section}))
    assert _ok(a.student.get(f"{S}/progress"))["published_subjects"] == 1
    assert res["id"]

    # Notifications: the published assignment reached A's section only.
    notes = sql("SELECT user_id FROM notifications WHERE type = 'assignment_published'", tenant=a.tenant)
    assert {n["user_id"] for n in notes} == {a.student.id, a.student2.id}
    assert sql("SELECT count(*) AS n FROM notifications WHERE type = 'assignment_published'", tenant=b.tenant)[0]["n"] == 0

    # Every read model on Postgres.
    for path in ("/dashboard", "/academic-profile", "/attendance", "/attendance/overview", "/assignments",
                 "/assignments/summary", "/grades", "/reminders", "/notifications", "/materials",
                 "/portfolio", "/placement", "/resume/check", "/export/categories", "/profile"):
        _ok(a.student.get(S + path))
    dash = _ok(a.student.get(f"{S}/dashboard"))
    assert dash["attendance"]["percentage"] == 100.0 and dash["academic"]["cgpa"] is not None
    grades = _ok(a.student.get(f"{S}/grades"))
    assert grades[0]["marks"] == 8 and grades[0]["history"][0]["kind"] == "grade"
    pdf = a.student.get(f"{S}/resume.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    z = a.student.get(f"{S}/export?categories=grades,attendance,profile&format=csv")
    assert z.status_code == 200
    names = set(zipfile.ZipFile(io.BytesIO(z.content)).namelist())
    assert names == {"grades.csv", "attendance.csv", "profile.csv", "README.txt"}

    # Own profile row: tenant-stamped and isolated by RLS.
    _ok(a.student.put(f"{S}/profile", json={"phone": "+919876543210", "headline": "Backend"}))
    _ok(b.student.put(f"{S}/profile", json={"headline": "Other institute"}))
    rows_a = sql("SELECT tenant_id, student_id, headline FROM student_profiles", tenant=a.tenant)
    assert [(r["tenant_id"], r["student_id"], r["headline"]) for r in rows_a] == [(a.tenant, a.student.id, "Backend")]
    assert sql("SELECT count(*) AS n FROM student_profiles WHERE tenant_id = :t", {"t": a.tenant}, tenant=b.tenant)[0]["n"] == 0
    assert sql("SELECT count(*) AS n FROM student_profiles")[0]["n"] == 0  # no GUC -> nothing
    with pytest.raises(DBAPIError):  # a B-stamped row for an A student: refused by the FK / RLS
        sql("INSERT INTO student_profiles (tenant_id, student_id) VALUES (:t, :s)",
            {"t": b.tenant, "s": a.student2.id}, tenant=b.tenant)
    with pytest.raises(DBAPIError):  # an A-stamped row while acting as B: refused by WITH CHECK
        sql("INSERT INTO student_profiles (tenant_id, student_id) VALUES (:t, :s)",
            {"t": a.tenant, "s": a.student2.id}, tenant=b.tenant)
    actions = {r["action"] for r in sql("SELECT action FROM audit_logs", tenant=a.tenant)}
    assert {"student.profile_update", "student.data_export"} <= actions

    # Cross-institute: B's student sees nothing of A.
    assert _ok(b.student.get(f"{S}/grades")) == []
    assert _ok(b.student.get(f"{S}/assignments")) == []
    lv = _ok(a.student.post("/v1/leave", json={"request_type": "leave", "category": "medical", "title": "Fever",
                                               "start_date": today, "end_date": today}), 201)
    _ok(a.teacher.patch(f"/v1/leave/{lv['id']}/decision", json={"status": "rejected", "review_note": "Certificate needed"}))
    hist = _ok(a.student.get(f"{S}/leave/{lv['id']}/history"))
    assert [e["kind"] for e in hist] == ["submitted", "rejected"]
    assert b.student.get(f"{S}/leave/{lv['id']}/history").status_code == 404
    assert a.student2.get(f"{S}/leave/{lv['id']}/history").status_code == 404


def test_pg_portfolio_edit_and_verification(hub, sql):
    a, b = hub.a, hub.b
    sk = _ok(a.student.post("/v1/skills", json={"name": "Postgres"}), 201)
    _ok(a.student.patch(f"{S}/portfolio/skills/{sk['id']}", json={"evidence_url": "https://github.com/x/pg"}))
    _ok(a.teacher.patch(f"/v1/skills/{sk['id']}/decision", json={"status": "flagged", "review_note": "Add proof"}))
    item = _ok(a.student.patch(f"{S}/portfolio/skills/{sk['id']}", json={"evidence_note": "Certificate attached"}))
    assert item["status"] == "pending" and item["review_note"] is None
    _ok(a.teacher.patch(f"/v1/skills/{sk['id']}/decision", json={"status": "verified"}))
    assert a.student.patch(f"{S}/portfolio/skills/{sk['id']}", json={"name": "PG"}).status_code == 409
    assert b.student.patch(f"{S}/portfolio/skills/{sk['id']}", json={"name": "PG"}).status_code == 404
    assert a.student2.patch(f"{S}/portfolio/skills/{sk['id']}", json={"name": "PG"}).status_code == 404
    port = _ok(a.student.get(f"{S}/portfolio"))
    assert [s["verified"] for s in port["skills"]] == [True]
    actions = [r["action"] for r in sql("SELECT action FROM audit_logs WHERE target_type = 'skill'", tenant=a.tenant)]
    assert "portfolio.skill_edit" in actions and "portfolio.skill_resubmit" in actions


def test_pg_flag_off_is_404(campus):
    for path in ("/dashboard", "/profile", "/export/categories"):
        assert campus.a.student.get(S + path).status_code == 404
