"""CA-06 Student Experience & Lifecycle (flags STUDENT_EXPERIENCE_ENABLED +
STUDENT_EXPERIENCE_TENANT_IDS) - SQLite, offline.

World: institute A (admin, Teacher A of CSE-A, TPO, recruiter, students s1/s2 in
CSE-A, s3 in CSE-B) and institute B (student sb). Covers the flag gate, own
profile fields, academic profile, progress (published only), attendance,
assignment buckets, grades + grade protection (flag on/off), reminders,
notifications (incl. the new flag-gated emitters), leave history, portfolio
edits/verification, placement + offers, résumé PDF and data export, and
cross-student / cross-institute denial.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, datetime, timedelta, timezone

import pytest

import app.models as models
from app.core.config import settings
from app.services import resume_pdf

S = "/v1/student"
SK = models.SkillStatus


def _now():
    return datetime.now(timezone.utc)


@pytest.fixture
def world(session, make_tenant, make_user, token_header):
    a = make_tenant("inst-a", name="Institute A")
    b = make_tenant("inst-b", name="Institute B")
    U = models.UserRole
    admin = make_user("admin@a.dev", role=U.admin, tenant=a, full_name="Admin A")
    ta = make_user("ta@a.dev", role=U.teacher, tenant=a, full_name="Teacher A")
    tpo = make_user("tpo@a.dev", role=U.tpo, tenant=a, full_name="TPO A")
    rec_user = make_user("rec@a.dev", role=U.recruiter, tenant=a, full_name="Recruiter A")
    s1 = make_user("s1@a.dev", tenant=a, full_name="Zoë Ñúñez")
    s2 = make_user("s2@a.dev", tenant=a, full_name="Student Two")
    s3 = make_user("s3@a.dev", tenant=a, full_name="Student Three")
    sb = make_user("sb@b.dev", tenant=b, full_name="Student B")

    dept = models.Department(tenant_id=a.id, name="Computer Science", code="CSE")
    dept_b = models.Department(tenant_id=b.id, name="Mechanical", code="ME")
    session.add_all([dept, dept_b])
    session.commit()
    year = models.AcademicYear(
        tenant_id=a.id, name="2026-27", start_date=date(2026, 7, 1), end_date=date(2027, 6, 30),
        status="active", is_current=True,
    )
    session.add(year)
    session.commit()
    batch = models.Batch(tenant_id=a.id, department_id=dept.id, name="CSE 2025", program="B.Tech",
                         admission_year=2025, program_years=4)
    session.add(batch)
    session.commit()
    sec_a = models.Section(tenant_id=a.id, name="CSE-A", year=2, department_id=dept.id, batch_id=batch.id)
    sec_b = models.Section(tenant_id=a.id, name="CSE-B", year=2, department_id=dept.id)
    sec_x = models.Section(tenant_id=b.id, name="X", year=1, department_id=dept_b.id)
    session.add_all([sec_a, sec_b, sec_x])
    session.commit()
    py = models.Subject(tenant_id=a.id, name="Python", code="CS301", credits=4, semester=3, department_id=dept.id)
    dbms = models.Subject(tenant_id=a.id, name="DBMS", code="CS302", credits=3, semester=3, department_id=dept.id)
    old = models.Subject(tenant_id=a.id, name="Maths I", code="MA101", credits=4, semester=1, department_id=dept.id)
    session.add_all([py, dbms, old])
    session.commit()
    for u, sec in ((s1, sec_a), (s2, sec_a), (s3, sec_b), (sb, sec_x)):
        u.section_id = sec.id
    session.add(models.StudentEnrollment(
        tenant_id=a.id, student_id=s1.id, batch_id=batch.id, academic_year_id=year.id, section_id=sec_a.id,
        year_of_study=2, semester_number=3, status="active",
    ))
    session.add_all([
        models.FacultySectionAssignment(tenant_id=a.id, teacher_id=ta.id, section_id=sec_a.id, is_class_teacher=True),
        models.FacultySubjectAssignment(tenant_id=a.id, teacher_id=ta.id, subject_id=py.id, section_id=sec_a.id),
    ])
    session.commit()

    class W:
        pass

    w = W()
    w.a, w.b = a, b
    w.admin, w.ta, w.tpo, w.rec_user = admin, ta, tpo, rec_user
    w.s1, w.s2, w.s3, w.sb = s1, s2, s3, sb
    w.sec_a, w.sec_b, w.sec_x = sec_a, sec_b, sec_x
    w.py, w.dbms, w.old, w.batch, w.year, w.dept = py, dbms, old, batch, year, dept
    w.h = {k: token_header(e) for k, e in {
        "admin": "admin@a.dev", "ta": "ta@a.dev", "tpo": "tpo@a.dev", "rec": "rec@a.dev",
        "s1": "s1@a.dev", "s2": "s2@a.dev", "s3": "s3@a.dev", "sb": "sb@b.dev",
    }.items()}
    return w


@pytest.fixture
def on(monkeypatch, world):
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_ENABLED", True)
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_TENANT_IDS", f"{world.a.id},{world.b.id}")


@pytest.fixture
def classroom_on(monkeypatch, world):
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_ENABLED", True)
    monkeypatch.setattr(settings, "TEACHING_CLASSROOM_TENANT_IDS", f"{world.a.id}")


def _audit(session, action):
    session.expire_all()
    return session.query(models.AuditLog).filter_by(action=action).all()


def _assignment(session, w, *, section=None, due_in=timedelta(days=2), status="published", title="Lab 1",
                late_policy="allow", subject=None):
    a = models.Assignment(
        tenant_id=w.a.id, section_id=(section or w.sec_a).id, subject_id=(subject or w.py).id, title=title,
        due_date=_now() + due_in, max_marks=20, status=status, late_policy=late_policy,
    )
    session.add(a)
    session.commit()
    return a


def _submission(session, w, a, student, *, marks=None, feedback=None, is_late=False):
    sub = models.Submission(
        tenant_id=w.a.id, assignment_id=a.id, student_id=student.id, content="answer",
        status=models.SubmissionStatus.graded if marks is not None else models.SubmissionStatus.submitted,
        marks=marks, feedback=feedback, graded_at=_now() if marks is not None else None,
        graded_by_id=w.ta.id if marks is not None else None, is_late=is_late,
    )
    session.add(sub)
    session.commit()
    return sub


# --- N. feature flag -----------------------------------------------------------------------
ROUTES = [
    "/profile", "/academic-profile", "/dashboard", "/progress", "/attendance", "/attendance/overview",
    "/assignments", "/assignments/summary", "/grades", "/reminders", "/notifications", "/portfolio",
    "/placement", "/materials", "/resume/check", "/resume.pdf", "/export/categories",
]


def test_flag_off_every_route_404(client, world):
    for path in ROUTES:
        assert client.get(S + path, headers=world.h["s1"]).status_code == 404, path
    assert client.put(S + "/profile", json={"phone": "+911234567890"}, headers=world.h["s1"]).status_code == 404
    # unversioned alias is gated too
    assert client.get("/student/dashboard", headers=world.h["s1"]).status_code == 404


def test_flag_on_but_institute_not_listed(client, world, monkeypatch):
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_ENABLED", True)
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_TENANT_IDS", f"{world.b.id}")
    assert client.get(S + "/dashboard", headers=world.h["s1"]).status_code == 404
    assert client.get(S + "/dashboard", headers=world.h["sb"]).status_code == 200
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_TENANT_IDS", "abc, ,")
    assert client.get(S + "/dashboard", headers=world.h["sb"]).status_code == 404


def test_flag_on_students_only(client, world, on):
    for role in ("admin", "ta", "tpo", "rec"):
        assert client.get(S + "/dashboard", headers=world.h[role]).status_code == 403, role
    client.cookies.clear()  # token_header logs in through cookies too
    assert client.get(S + "/dashboard").status_code == 401
    for path in ROUTES:
        r = client.get(S + path, headers=world.h["s1"])  # noqa: B007
        assert r.status_code == 200, (path, r.text)


# --- A. profile --------------------------------------------------------------------------------
def test_profile_edit_own_fields_and_audit(client, world, on, session):
    r = client.get(S + "/profile", headers=world.h["s1"])
    assert r.status_code == 200
    body = r.json()
    assert body["full_name"] == "Zoë Ñúñez" and body["email"] == "s1@a.dev"
    assert body["editable"]["phone"] is None and body["placement_record"]["recorded"] is False
    payload = {
        "phone": "+91 98765 43210", "headline": "  Backend developer  ", "bio": "Line 1\nLine 2",
        "location": "Pune", "linkedin_url": "https://www.linkedin.com/in/zoe",
        "github_url": "https://github.com/zoe", "portfolio_url": "https://zoe.dev/work",
    }
    r = client.put(S + "/profile", json=payload, headers=world.h["s1"])
    assert r.status_code == 200, r.text
    ed = r.json()["editable"]
    assert ed["headline"] == "Backend developer" and ed["bio"] == "Line 1\nLine 2"
    rows = _audit(session, "student.profile_update")
    assert len(rows) == 1 and "phone" in rows[0].summary and "98765" not in rows[0].summary
    assert rows[0].tenant_id == world.a.id
    # Partial update keeps the other fields; clearing a field with "".
    r = client.put(S + "/profile", json={"location": ""}, headers=world.h["s1"])
    assert r.json()["editable"]["location"] is None and r.json()["editable"]["phone"] == "+91 98765 43210"
    # Same values again: no new audit row.
    client.put(S + "/profile", json={"phone": "+91 98765 43210"}, headers=world.h["s1"])
    assert len(_audit(session, "student.profile_update")) == 2
    # Another student sees only their own (empty) profile.
    assert client.get(S + "/profile", headers=world.h["s2"]).json()["editable"]["phone"] is None
    assert session.query(models.StudentProfile).count() == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"role": "admin"},
        {"email": "x@y.dev"},
        {"section_id": 1},
        {"tenant_id": 2},
        {"full_name": "New Name"},
        {"student_id": 99},
        {"phone": "12"},
        {"phone": "call me"},
        {"linkedin_url": "https://evil.example/in/zoe"},
        {"github_url": "javascript:alert(1)"},
        {"portfolio_url": "https://127.0.0.1/x"},
        {"portfolio_url": "https://user:pw@zoe.dev"},
        {"portfolio_url": "ftp://zoe.dev"},
        {"portfolio_url": "https://localhost/x"},
        {"headline": "a\nb"},
        {"headline": "x" * 121},
        {"bio": "bad\x00char"},
    ],
)
def test_profile_rejects_forbidden_or_invalid(client, world, on, session, payload):
    r = client.put(S + "/profile", json=payload, headers=world.h["s1"])
    assert r.status_code == 422, (payload, r.text)
    session.expire_all()
    u = session.get(models.User, world.s1.id)
    assert u.role == models.UserRole.student and u.email == "s1@a.dev" and u.full_name == "Zoë Ñúñez"
    assert u.section_id == world.sec_a.id


def test_profile_shows_staff_placement_record_read_only(client, world, on, session):
    session.add(models.StudentPlacementProfile(tenant_id=world.a.id, student_id=world.s1.id, roll_number="R1",
                                               graduation_year=2029, placement_status="active"))
    session.commit()
    body = client.get(S + "/profile", headers=world.h["s1"]).json()
    assert body["placement_record"]["recorded"] and body["placement_record"]["roll_number"] == "R1"
    assert client.put(S + "/profile", json={"roll_number": "HACK"}, headers=world.h["s1"]).status_code == 422


# --- B. academic profile, progress, attendance -------------------------------------------------------
def test_academic_profile_real_structure(client, world, on):
    body = client.get(S + "/academic-profile", headers=world.h["s1"]).json()
    assert body["institute"] == "Institute A"
    assert body["department"]["name"] == "Computer Science" and body["section"]["name"] == "CSE-A"
    assert body["batch"]["program"] == "B.Tech" and body["batch"]["admission_year"] == 2025
    assert body["current_academic_year"] == "2026-27"
    assert body["enrollment"]["semester_number"] == 3 and body["academic_status"] == "active"
    assert {s["code"] for s in body["subjects"]} == {"CS301", "CS302"}
    assert body["unavailable"] == []


def test_academic_profile_unavailable_not_faked(client, world, on):
    body = client.get(S + "/academic-profile", headers=world.h["s3"]).json()
    assert body["section"]["name"] == "CSE-B" and body["batch"] is None and body["enrollment"] is None
    assert body["subjects"] == [] and body["academic_status"] == "not_enrolled"
    assert {"batch", "enrollment", "subjects"} <= set(body["unavailable"])


def test_progress_shows_published_results_only(client, world, on, session):
    session.add_all([
        models.Result(tenant_id=world.a.id, student_id=world.s1.id, subject_id=world.py.id, marks_obtained=80,
                      max_marks=100, grade_point=9.0, status="published"),
        models.Result(tenant_id=world.a.id, student_id=world.s1.id, subject_id=world.old.id, marks_obtained=70,
                      max_marks=100, grade_point=8.0, status="published"),
        models.Result(tenant_id=world.a.id, student_id=world.s1.id, subject_id=world.dbms.id, marks_obtained=10,
                      max_marks=100, grade_point=0.0, status="draft"),
        models.Result(tenant_id=world.a.id, student_id=world.s2.id, subject_id=world.dbms.id, marks_obtained=99,
                      max_marks=100, grade_point=10.0, status="published"),
    ])
    session.commit()
    body = client.get(S + "/progress", headers=world.h["s1"]).json()
    assert body["published_subjects"] == 2 and body["cgpa"] == 8.5
    assert [s["semester"] for s in body["semesters"]] == [1, 3]
    codes = {r["subject_code"] for s in body["semesters"] for r in s["results"]}
    assert codes == {"CS301", "MA101"}  # draft DBMS and s2's result never appear
    assert client.get(S + "/progress", headers=world.h["s3"]).json()["cgpa"] is None


def test_attendance_history_paginated_filtered_and_condoned(client, world, on, session):
    base = date(2026, 11, 2)
    statuses = ["present", "absent", "late", "absent", "present"]
    for i, st in enumerate(statuses):
        session.add(models.AttendanceRecord(tenant_id=world.a.id, student_id=world.s1.id, section_id=world.sec_a.id,
                                            date=base + timedelta(days=i), status=models.AttendanceStatus(st)))
    session.add(models.AttendanceRecord(tenant_id=world.a.id, student_id=world.s2.id, section_id=world.sec_a.id,
                                        date=base, status=models.AttendanceStatus.absent))
    session.add(models.LeaveRequest(
        tenant_id=world.a.id, student_id=world.s1.id, section_id=world.sec_a.id, request_type=models.LeaveRequestType.od,
        category="event", title="Hackathon", start_date=base + timedelta(days=3), end_date=base + timedelta(days=3),
        status=models.LeaveStatus.approved,
    ))
    session.commit()
    r = client.get(S + "/attendance?limit=2", headers=world.h["s1"])
    assert r.status_code == 200 and r.headers["X-Total-Count"] == "5" and len(r.json()) == 2
    assert r.json()[0]["date"] == "2026-11-06"
    r = client.get(S + "/attendance?status=absent", headers=world.h["s1"])
    days = r.json()
    assert len(days) == 2 and {d["condoned"] for d in days} == {True, False}
    r = client.get(S + "/attendance?from=2026-11-03&to=2026-11-04", headers=world.h["s1"])
    assert r.headers["X-Total-Count"] == "2"
    assert client.get(S + "/attendance?from=2026-11-05&to=2026-11-01", headers=world.h["s1"]).status_code == 422
    ov = client.get(S + "/attendance/overview", headers=world.h["s1"]).json()
    assert (ov["total"], ov["present"], ov["late"], ov["absent"], ov["excused"]) == (5, 2, 1, 1, 1)
    assert ov["percentage"] == 75.0 and ov["raw_percentage"] == 60.0
    assert ov["subject_wise_available"] is False and ov["monthly"][0]["month"] == "2026-11"
    # no records -> no fake percentage
    assert client.get(S + "/attendance/overview", headers=world.h["s3"]).json()["percentage"] is None


# --- C. assignments & status -------------------------------------------------------------------------
def test_assignment_buckets_and_states(client, world, on, session):
    up = _assignment(session, world, title="Upcoming")
    _assignment(session, world, title="Overdue", due_in=-timedelta(days=1))
    _assignment(session, world, title="Missed", due_in=-timedelta(days=1), late_policy="reject")
    sub = _assignment(session, world, title="Submitted")
    late = _assignment(session, world, title="Late", due_in=-timedelta(days=2))
    graded = _assignment(session, world, title="Graded")
    _assignment(session, world, title="Closed", status="closed")
    _assignment(session, world, title="Draft", status="draft")
    _assignment(session, world, title="Other section", section=world.sec_b)
    _submission(session, world, sub, world.s1)
    _submission(session, world, late, world.s1, is_late=True)
    _submission(session, world, graded, world.s1, marks=15, feedback="Good")
    _submission(session, world, up, world.s2)  # another student's work does not count for s1

    def titles(bucket):
        r = client.get(f"{S}/assignments?bucket={bucket}", headers=world.h["s1"])
        assert r.status_code == 200, r.text
        return {x["title"] for x in r.json()}

    assert titles("all") == {"Upcoming", "Overdue", "Missed", "Submitted", "Late", "Graded", "Closed"}
    assert titles("pending") == {"Upcoming", "Overdue"}
    assert titles("upcoming") == {"Upcoming"} and titles("overdue") == {"Overdue"}
    assert titles("submitted") == {"Submitted", "Late"} and titles("late") == {"Late"}
    assert titles("graded") == {"Graded"} and titles("closed") == {"Missed", "Closed"}
    rows = {x["title"]: x for x in client.get(f"{S}/assignments", headers=world.h["s1"]).json()}
    assert rows["Graded"]["marks"] == 15 and rows["Graded"]["feedback"] == "Good"
    assert rows["Submitted"]["marks"] is None and rows["Overdue"]["accepting"] is True
    assert rows["Missed"]["state"] == "missed" and rows["Late"]["is_late"] is True
    summary = client.get(f"{S}/assignments/summary", headers=world.h["s1"]).json()
    assert summary["counts"]["all"] == 7 and summary["counts"]["pending"] == 2
    assert client.get(f"{S}/assignments?q=over", headers=world.h["s1"]).json()[0]["title"] == "Overdue"
    assert client.get(f"{S}/assignments?subject_id={world.dbms.id}", headers=world.h["s1"]).json() == []
    assert client.get(f"{S}/assignments?bucket=nope", headers=world.h["s1"]).status_code == 422
    r = client.get(f"{S}/assignments?limit=3", headers=world.h["s1"])
    assert r.headers["X-Total-Count"] == "7" and len(r.json()) == 3
    assert {x["title"] for x in client.get(f"{S}/assignments", headers=world.h["s3"]).json()} == {"Other section"}


# --- D. grading visibility + historical protection ---------------------------------------------------------
def test_grades_history_and_legacy_resubmission_locked(client, world, on, session):
    a = _assignment(session, world, title="Essay")
    r = client.post(f"/v1/assignments/{a.id}/submit", json={"content": "v1"}, headers=world.h["s1"])
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert client.patch(f"/v1/assignments/submissions/{sid}/grade", json={"marks": 12, "feedback": "ok"},
                        headers=world.h["ta"]).status_code == 200
    g = client.get(S + "/grades", headers=world.h["s1"]).json()
    assert len(g) == 1 and g[0]["marks"] == 12 and g[0]["max_marks"] == 20 and g[0]["feedback"] == "ok"
    assert g[0]["graded_at"] is not None and g[0]["history"][0]["kind"] == "grade"
    # Teacher regrades (legacy route): history keeps the old marks.
    client.patch(f"/v1/assignments/submissions/{sid}/grade", json={"marks": 14, "feedback": "better"},
                 headers=world.h["ta"])
    g = client.get(S + "/grades", headers=world.h["s1"]).json()[0]
    assert g["marks"] == 14 and [h["new_marks"] for h in g["history"]] == [12, 14] and g["history"][1]["old_marks"] == 12
    # Resubmission after grading never erases the grade (feature off for CA-05).
    r = client.post(f"/v1/assignments/{a.id}/submit", json={"content": "v2"}, headers=world.h["s1"])
    assert r.status_code == 409
    g = client.get(S + "/grades", headers=world.h["s1"]).json()[0]
    assert g["marks"] == 14 and g["feedback"] == "better"
    # Other students never see it.
    assert client.get(S + "/grades", headers=world.h["s2"]).json() == []
    assert client.get(S + "/grades", headers=world.h["sb"]).json() == []


def test_grades_with_classroom_resubmission_keeps_earlier_version(client, world, on, classroom_on, session):
    a = _assignment(session, world, title="Project")
    r = client.post(f"/v1/classroom/my/assignments/{a.id}/submit", data={"content": "v1"}, headers=world.h["s1"])
    assert r.status_code == 200, r.text
    sid = r.json()["submission"]["id"] if "submission" in r.json() else r.json()["id"]
    assert client.post(f"/v1/classroom/submissions/{sid}/grade", json={"marks": 10, "feedback": "first"},
                       headers=world.h["ta"]).status_code == 200
    assert client.post(f"/v1/classroom/my/assignments/{a.id}/submit", data={"content": "v2"},
                       headers=world.h["s1"]).status_code == 409
    rows = client.get(f"{S}/assignments?bucket=graded", headers=world.h["s1"]).json()
    assert rows[0]["state"] == "graded"
    assert client.post(f"/v1/classroom/submissions/{sid}/resubmission", json={"allow": True},
                       headers=world.h["ta"]).status_code == 200
    row = client.get(f"{S}/assignments?bucket=pending", headers=world.h["s1"]).json()[0]
    assert row["state"] == "resubmission_open"
    assert any(x["kind"] == "resubmission_allowed" for x in client.get(S + "/reminders", headers=world.h["s1"]).json())
    assert client.post(f"/v1/classroom/my/assignments/{a.id}/submit", data={"content": "v2"},
                       headers=world.h["s1"]).status_code == 200
    rows = client.get(f"{S}/assignments?bucket=submitted", headers=world.h["s1"]).json()
    assert rows[0]["revision_no"] == 2 and rows[0]["marks"] is None
    client.post(f"/v1/classroom/submissions/{sid}/grade", json={"marks": 18, "feedback": "second"}, headers=world.h["ta"])
    g = client.get(S + "/grades", headers=world.h["s1"]).json()[0]
    assert g["marks"] == 18 and g["revision_no"] == 2
    assert g["earlier_versions"][0]["marks"] == 10 and g["earlier_versions"][0]["feedback"] == "first"
    assert [h["kind"] for h in g["history"]] == ["grade", "regrade"]


# --- reminders -----------------------------------------------------------------------------------------------
def test_reminders_computed_deterministic(client, world, on, session):
    soon = _assignment(session, world, title="Soon", due_in=timedelta(hours=20))
    _assignment(session, world, title="Later", due_in=timedelta(days=5))
    _assignment(session, world, title="Far", due_in=timedelta(days=30))
    _assignment(session, world, title="Overdue", due_in=-timedelta(hours=5))
    fb = _assignment(session, world, title="Feedback")
    _submission(session, world, fb, world.s1, marks=18, feedback="great")
    for i, st in enumerate(["absent", "absent", "present"]):
        session.add(models.AttendanceRecord(tenant_id=world.a.id, student_id=world.s1.id, section_id=world.sec_a.id,
                                            date=date(2026, 11, 2) + timedelta(days=i), status=models.AttendanceStatus(st)))
    session.commit()
    first = client.get(S + "/reminders", headers=world.h["s1"]).json()
    second = client.get(S + "/reminders", headers=world.h["s1"]).json()
    assert [r["key"] for r in first] == [r["key"] for r in second]
    kinds = {r["key"]: r for r in first}
    assert kinds[f"assignment-due-{soon.id}"]["severity"] == "warning"
    assert {r["kind"] for r in first} >= {"assignment_due", "assignment_overdue", "new_feedback", "attendance_low"}
    assert not any("Far" in r["title"] for r in first)
    assert first[0]["severity"] == "danger"
    assert client.get(S + "/reminders", headers=world.h["s2"]).json() != first


# --- F. notifications & announcements -------------------------------------------------------------------------
def test_notification_centre_categories_and_scope(client, world, on, session):
    N = models.Notification
    session.add_all([
        N(tenant_id=world.a.id, user_id=world.s1.id, type="submission_graded", title="Graded"),
        N(tenant_id=world.a.id, user_id=world.s1.id, type="application_status", title="Shortlisted"),
        N(tenant_id=world.a.id, user_id=world.s1.id, type="generic", title="Hello", is_read=True),
        N(tenant_id=world.a.id, user_id=world.s2.id, type="submission_graded", title="Not yours"),
    ])
    session.commit()
    r = client.get(S + "/notifications", headers=world.h["s1"])
    assert r.headers["X-Total-Count"] == "3" and "Not yours" not in {n["title"] for n in r.json()}
    assert [n["title"] for n in client.get(S + "/notifications?category=academic", headers=world.h["s1"]).json()] == ["Graded"]
    assert [n["category"] for n in client.get(S + "/notifications?category=placement", headers=world.h["s1"]).json()] == ["placement"]
    assert [n["title"] for n in client.get(S + "/notifications?category=general", headers=world.h["s1"]).json()] == ["Hello"]
    assert len(client.get(S + "/notifications?unread_only=true", headers=world.h["s1"]).json()) == 2
    assert client.get(S + "/notifications?category=bad", headers=world.h["s1"]).status_code == 422
    dash = client.get(S + "/dashboard", headers=world.h["s1"]).json()
    assert dash["notifications"]["unread"] == 2


def test_assignment_published_notification_only_with_flag(client, world, session, monkeypatch):
    body = {"section_id": world.sec_a.id, "subject_id": world.py.id, "title": "Flag off",
            "due_date": (_now() + timedelta(days=3)).isoformat(), "max_marks": 10}
    assert client.post("/v1/assignments", json=body, headers=world.h["ta"]).status_code == 201
    assert session.query(models.Notification).filter_by(type="assignment_published").count() == 0
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_ENABLED", True)
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_TENANT_IDS", str(world.a.id))
    body["title"] = "Flag on"
    assert client.post("/v1/assignments", json=body, headers=world.h["ta"]).status_code == 201
    session.expire_all()
    rows = session.query(models.Notification).filter_by(type="assignment_published").all()
    assert {r.user_id for r in rows} == {world.s1.id, world.s2.id}  # section CSE-A only, not s3 / sb


def test_classroom_publish_notifies_once(client, world, on, classroom_on, session):
    body = {"section_id": world.sec_a.id, "subject_id": world.py.id, "title": "Draft first",
            "due_date": (_now() + timedelta(days=3)).isoformat(), "max_marks": 10, "publish": False}
    r = client.post("/v1/classroom/assignments", json=body, headers=world.h["ta"])
    assert r.status_code == 201, r.text
    assert session.query(models.Notification).filter_by(type="assignment_published").count() == 0
    assert client.post(f"/v1/classroom/assignments/{r.json()['id']}/publish", headers=world.h["ta"]).status_code == 200
    session.expire_all()
    assert session.query(models.Notification).filter_by(type="assignment_published").count() == 2


def test_dashboard_announcements_respect_audience(client, world, on, session):
    A = models.Announcement
    session.add_all([
        A(tenant_id=world.a.id, title="All", body="x", audience="all", status="published"),
        A(tenant_id=world.a.id, title="Teachers", body="x", audience="teacher", status="published"),
        A(tenant_id=world.a.id, title="CSE-B only", body="x", audience="all", section_id=world.sec_b.id, status="published"),
        A(tenant_id=world.a.id, title="Draft", body="x", audience="all", status="draft"),
        A(tenant_id=world.b.id, title="Other institute", body="x", audience="all", status="published"),
    ])
    session.commit()
    titles = {a["title"] for a in client.get(S + "/dashboard", headers=world.h["s1"]).json()["announcements"]}
    assert titles == {"All"}
    titles3 = {a["title"] for a in client.get(S + "/dashboard", headers=world.h["s3"]).json()["announcements"]}
    assert titles3 == {"All", "CSE-B only"}


# --- G. leave/OD -----------------------------------------------------------------------------------------------------
def test_leave_history_own_only(client, world, on, classroom_on, session):
    r = client.post("/v1/leave", json={"request_type": "leave", "category": "medical", "title": "Fever",
                                       "reason": "flu", "start_date": "2026-12-02", "end_date": "2026-12-03"},
                    headers=world.h["s1"])
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert client.patch(f"/v1/leave/{rid}/decision", json={"status": "rejected", "review_note": "Need certificate"},
                        headers=world.h["ta"]).status_code == 200
    ev = client.get(f"{S}/leave/{rid}/history", headers=world.h["s1"]).json()
    assert [e["kind"] for e in ev] == ["submitted", "rejected"]
    assert ev[1]["by"] == "Teacher A" and ev[1]["note"] == "Need certificate"
    assert client.get(f"{S}/leave/{rid}/history", headers=world.h["s2"]).status_code == 404
    assert client.get(f"{S}/leave/{rid}/history", headers=world.h["sb"]).status_code == 404
    assert client.get(f"{S}/leave/999999/history", headers=world.h["s1"]).status_code == 404
    dash = client.get(S + "/dashboard", headers=world.h["s1"]).json()
    assert dash["leave"]["rejected"] == 1 and dash["leave"]["latest"]["status"] == "rejected"


# --- H. portfolio edits ---------------------------------------------------------------------------------------------
def _skill(session, w, student, name, status=SK.pending, reviewed=False):
    s = models.Skill(tenant_id=w.a.id if student.tenant_id == w.a.id else w.b.id, student_id=student.id, name=name,
                     status=status, review_note="weak proof" if reviewed else None,
                     reviewed_by_id=w.ta.id if reviewed else None, reviewed_at=_now() if reviewed else None)
    session.add(s)
    session.commit()
    return s


def test_skill_edit_rules(client, world, on, session):
    pend = _skill(session, world, world.s1, "Python")
    flag = _skill(session, world, world.s1, "Docker", SK.flagged, reviewed=True)
    ver = _skill(session, world, world.s1, "SQL", SK.verified, reviewed=True)
    other = _skill(session, world, world.s2, "Go")
    sb_skill = _skill(session, world, world.sb, "Rust")
    r = client.patch(f"{S}/portfolio/skills/{pend.id}", json={"evidence_url": "https://github.com/zoe/py"},
                     headers=world.h["s1"])
    assert r.status_code == 200 and r.json()["evidence_url"] == "https://github.com/zoe/py" and r.json()["status"] == "pending"
    assert len(_audit(session, "portfolio.skill_edit")) == 1
    r = client.patch(f"{S}/portfolio/skills/{flag.id}", json={"evidence_note": "New certificate"}, headers=world.h["s1"])
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["review_note"] is None
    rows = _audit(session, "portfolio.skill_resubmit")
    assert len(rows) == 1 and "weak proof" in rows[0].summary and "flagged" in rows[0].summary
    r = client.patch(f"{S}/portfolio/skills/{ver.id}", json={"name": "SQL Expert"}, headers=world.h["s1"])
    assert r.status_code == 409
    session.expire_all()
    assert session.get(models.Skill, ver.id).name == "SQL" and session.get(models.Skill, ver.id).status == SK.verified
    assert client.patch(f"{S}/portfolio/skills/{other.id}", json={"name": "x"}, headers=world.h["s1"]).status_code == 404
    assert client.patch(f"{S}/portfolio/skills/{sb_skill.id}", json={"name": "x"}, headers=world.h["s1"]).status_code == 404
    assert client.patch(f"{S}/portfolio/skills/{pend.id}", json={"name": "Docker"}, headers=world.h["s1"]).status_code == 409
    assert client.patch(f"{S}/portfolio/skills/{pend.id}", json={"evidence_url": "javascript:x"},
                        headers=world.h["s1"]).status_code == 422
    assert client.patch(f"{S}/portfolio/skills/{pend.id}", json={"status": "verified"},
                        headers=world.h["s1"]).status_code == 422
    assert client.patch(f"{S}/portfolio/skills/{pend.id}", json={"name": None}, headers=world.h["s1"]).status_code == 422
    session.expire_all()
    assert session.get(models.Skill, pend.id).status == SK.pending


def test_activity_and_internship_edits(client, world, on, session):
    eca = models.ExtraCurricular(tenant_id=world.a.id, student_id=world.s1.id, title="Chess",
                                 category=models.ECACategory.sports, status=SK.verified, reviewed_at=_now())
    intern = models.Internship(tenant_id=world.a.id, student_id=world.s1.id, organization="Acme", role_title="Intern",
                               internship_type=models.InternshipType.internship, status=SK.flagged, reviewed_at=_now(),
                               start_date=date(2026, 5, 1), end_date=date(2026, 7, 1))
    session.add_all([eca, intern])
    session.commit()
    assert client.patch(f"{S}/portfolio/activities/{eca.id}", json={"title": "Chess club"},
                        headers=world.h["s1"]).status_code == 409
    assert client.patch(f"{S}/portfolio/internships/{intern.id}", json={"end_date": "2026-04-01"},
                        headers=world.h["s1"]).status_code == 422
    r = client.patch(f"{S}/portfolio/internships/{intern.id}", json={"is_ongoing": True, "location": "Remote"},
                     headers=world.h["s1"])
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["end_date"] is None
    assert len(_audit(session, "portfolio.internship_resubmit")) == 1


def test_project_edit_rules(client, world, on, session):
    p = models.Project(tenant_id=world.a.id, owner_id=world.s1.id, title="Attendance API", is_group=True)
    session.add(p)
    session.commit()
    m1 = models.ProjectMember(tenant_id=world.a.id, project_id=p.id, student_id=world.s1.id, status=SK.flagged,
                              reviewed_at=_now(), review_note="no repo")
    m2 = models.ProjectMember(tenant_id=world.a.id, project_id=p.id, student_id=world.s2.id, status=SK.pending)
    session.add_all([m1, m2])
    session.commit()
    assert client.patch(f"{S}/portfolio/projects/{p.id}", json={"title": "x"}, headers=world.h["s2"]).status_code == 403
    assert client.patch(f"{S}/portfolio/projects/{p.id}", json={"title": "x"}, headers=world.h["s3"]).status_code == 404
    assert client.patch(f"{S}/portfolio/projects/{p.id}", json={"title": "x"}, headers=world.h["sb"]).status_code == 404
    r = client.patch(f"{S}/portfolio/projects/{p.id}", json={"repo_url": "https://github.com/zoe/att"},
                     headers=world.h["s1"])
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert len(_audit(session, "portfolio.project_member_resubmit")) == 1
    m2.status = SK.verified
    session.commit()
    assert client.patch(f"{S}/portfolio/projects/{p.id}", json={"title": "y"}, headers=world.h["s1"]).status_code == 409


# --- I. verified portfolio ---------------------------------------------------------------------------------------------
def test_portfolio_verification_is_authentic(client, world, on, session):
    _skill(session, world, world.s1, "Python", SK.verified, reviewed=True)
    _skill(session, world, world.s1, "Docker")
    _skill(session, world, world.s1, "K8s", SK.flagged, reviewed=True)
    body = client.get(S + "/portfolio", headers=world.h["s1"]).json()
    by = {s["title"]: s for s in body["skills"]}
    assert by["Python"]["verified"] and by["Python"]["reviewer_name"] == "Teacher A" and not by["Python"]["editable"]
    assert not by["Docker"]["verified"] and not by["K8s"]["verified"] and by["K8s"]["status"] == "flagged"
    assert body["counts"]["skills"] == {"verified": 1, "pending": 1, "flagged": 1}
    assert body["completion"]["checks"]["verified_skill"] is True
    assert client.get(S + "/portfolio", headers=world.h["s2"]).json()["skills"] == []


# --- J. placement & offers ------------------------------------------------------------------------------------------------
def _drive(session, w, name="Acme"):
    d = models.Drive(tenant_id=w.a.id, company_name=name, role_title="SDE", package_lpa=12, is_open=True)
    session.add(d)
    session.commit()
    return d


def test_placement_tracker_scoped_with_offer_expiry(client, world, on, session):
    d1, d2 = _drive(session, world, "Acme"), _drive(session, world, "Globex")
    rec = models.Recruiter(tenant_id=world.a.id, company_name="Acme", status=models.RecruiterStatus.active)
    session.add(rec)
    session.commit()
    a1 = models.Application(tenant_id=world.a.id, drive_id=d1.id, student_id=world.s1.id,
                            status=models.ApplicationStatus.selected)
    a2 = models.Application(tenant_id=world.a.id, drive_id=d2.id, student_id=world.s1.id,
                            status=models.ApplicationStatus.rejected)
    a3 = models.Application(tenant_id=world.a.id, drive_id=d1.id, student_id=world.s2.id,
                            status=models.ApplicationStatus.applied)
    session.add_all([a1, a2, a3])
    session.commit()
    session.add(models.PlacementApplicationEvent(tenant_id=world.a.id, application_id=a1.id, from_status="applied",
                                                 to_status="selected", actor_role="tpo"))
    session.add(models.Offer(tenant_id=world.a.id, application_id=a1.id, recruiter_id=rec.id, drive_id=d1.id,
                             student_id=world.s1.id, role_title="SDE", status=models.OfferStatus.extended,
                             expires_on=date.today() - timedelta(days=1)))
    session.commit()
    body = client.get(S + "/placement", headers=world.h["s1"]).json()
    assert {a["company_name"] for a in body["applications"]} == {"Acme", "Globex"}
    acme = next(a for a in body["applications"] if a["company_name"] == "Acme")
    assert acme["history"][0]["to_status"] == "selected" and acme["offer"]["expired"] is True
    assert acme["offer"]["status"] == "extended"  # display only, not rewritten
    assert body["counts"] == {"selected": 1, "rejected": 1}
    assert body["interview_schedule_available"] is False and "CA-07" in body["interview_schedule_note"]
    assert body["final_placement"] is None
    s2 = client.get(S + "/placement", headers=world.h["s2"]).json()
    assert len(s2["applications"]) == 1 and s2["offers"] == []
    assert client.get(S + "/placement", headers=world.h["sb"]).json()["applications"] == []
    session.expire_all()
    assert session.query(models.Offer).one().status == models.OfferStatus.extended


def test_offer_extended_notification_flag_gated(client, world, session, monkeypatch):
    d = _drive(session, world, "Acme")
    rec = models.Recruiter(tenant_id=world.a.id, company_name="Acme", status=models.RecruiterStatus.active)
    session.add(rec)
    session.commit()
    session.add(models.RecruiterUser(tenant_id=world.a.id, recruiter_id=rec.id, user_id=world.rec_user.id, is_primary=True))
    d.recruiter_id = rec.id
    apps = []
    for s in (world.s1, world.s2):
        a = models.Application(tenant_id=world.a.id, drive_id=d.id, student_id=s.id,
                               status=models.ApplicationStatus.shortlisted)
        session.add(a)
        apps.append(a)
    session.commit()
    r = client.post("/v1/recruiters/me/offers", json={"application_id": apps[0].id}, headers=world.h["rec"])
    assert r.status_code == 201, r.text
    assert session.query(models.Notification).filter_by(type="offer_extended").count() == 0
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_ENABLED", True)
    monkeypatch.setattr(settings, "STUDENT_EXPERIENCE_TENANT_IDS", str(world.a.id))
    r = client.post("/v1/recruiters/me/offers", json={"application_id": apps[1].id, "expires_on": "2030-01-01"},
                    headers=world.h["rec"])
    assert r.status_code == 201, r.text
    session.expire_all()
    rows = session.query(models.Notification).filter_by(type="offer_extended").all()
    assert [n.user_id for n in rows] == [world.s2.id] and "Acme" in rows[0].title


# --- K. résumé PDF --------------------------------------------------------------------------------------------------------------
def test_resume_pdf_generated_unicode_and_verified_only(client, world, on, session):
    _skill(session, world, world.s1, "Python", SK.verified, reviewed=True)
    _skill(session, world, world.s1, "SecretPending")
    client.put(S + "/profile", json={"phone": "+911234567890", "headline": "Ingénieur — 测试"}, headers=world.h["s1"])
    r = client.get(S + "/resume.pdf", headers=world.h["s1"])
    assert r.status_code == 200 and r.content.startswith(b"%PDF-") and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == 'attachment; filename="resume-zoe-nunez.pdf"'
    assert r.headers["cache-control"] == "no-store"
    data = resume_pdf.resume_data(session, world.s1, include_unverified=False)
    assert [s["title"] for s in data["skills"]] == ["Python"] and data["skills_unverified"] == []
    data = resume_pdf.resume_data(session, world.s1, include_unverified=True)
    assert [s["title"] for s in data["skills_unverified"]] == ["SecretPending"]
    r = client.get(S + "/resume.pdf?include_unverified=true", headers=world.h["s1"])
    assert r.status_code == 200 and r.content.startswith(b"%PDF-")
    chk = client.get(S + "/resume/check", headers=world.h["s1"]).json()
    assert chk["verified_counts"]["skills"] == 1 and chk["unverified_counts"]["skills"] == 1
    # A student without any data still gets a valid PDF and helpful warnings.
    assert client.get(S + "/resume.pdf", headers=world.h["s3"]).content.startswith(b"%PDF-")
    assert len(client.get(S + "/resume/check", headers=world.h["s3"]).json()["warnings"]) >= 3


def test_resume_pdf_failure_is_handled(client, world, on, monkeypatch):
    def boom(*_a, **_k):
        raise resume_pdf.ResumeGenerationError("fonts missing")

    monkeypatch.setattr(resume_pdf, "render", boom)
    r = client.get(S + "/resume.pdf", headers=world.h["s1"])
    assert r.status_code == 503 and "could not be generated" in r.json()["detail"]


def test_resume_fonts_missing_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(resume_pdf, "FONT_REGULAR", tmp_path / "missing.ttf")
    with pytest.raises(resume_pdf.ResumeGenerationError):
        resume_pdf.render({"name": "x"}, date.today())


# --- L. data export --------------------------------------------------------------------------------------------------------------
def test_export_single_csv_own_data_formula_safe(client, world, on, session):
    client.put(S + "/profile", json={"headline": "=HYPERLINK(\"http://x\")"}, headers=world.h["s1"])
    client.put(S + "/profile", json={"headline": "Other student"}, headers=world.h["s2"])
    r = client.get(S + "/export?categories=profile&format=csv", headers=world.h["s1"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["cache-control"] == "no-store"
    text = r.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    vals = dict(rows[1:])
    assert vals["Full name"] == "Zoë Ñúñez" and vals["Headline"].startswith("'=")
    assert "Other student" not in text and "s2@a.dev" not in text and "hashed" not in text.lower()
    rows = _audit(session, "student.data_export")
    assert len(rows) == 1 and "profile" in rows[0].summary and rows[0].tenant_id == world.a.id


def test_export_zip_xlsx_and_validation(client, world, on, session):
    a = _assignment(session, world, title="Lab")
    _submission(session, world, a, world.s1, marks=9, feedback="fine")
    _submission(session, world, a, world.s2, marks=1, feedback="S2 SECRET")
    r = client.get(S + "/export?categories=grades,assignments,attendance&format=xlsx", headers=world.h["s1"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(zf.namelist())
    assert names == {"grades.xlsx", "assignments.xlsx", "attendance.xlsx", "README.txt"}
    grades_xml = zipfile.ZipFile(io.BytesIO(zf.read("grades.xlsx"))).read("xl/worksheets/sheet1.xml").decode()
    assert "fine" in grades_xml and "S2 SECRET" not in grades_xml
    assert "nothing recorded" in zf.read("README.txt").decode()
    r = client.get(S + "/export?categories=grades&format=xlsx", headers=world.h["s1"])
    assert r.content[:2] == b"PK" and "spreadsheetml" in r.headers["content-type"]
    assert client.get(S + "/export?categories=passwords", headers=world.h["s1"]).status_code == 422
    assert client.get(S + "/export?categories=", headers=world.h["s1"]).status_code == 422
    assert client.get(S + "/export?categories=profile&format=pdf", headers=world.h["s1"]).status_code == 422
    cats = {c["key"]: c for c in client.get(S + "/export/categories", headers=world.h["s1"]).json()}
    assert cats["grades"]["rows"] == 1 and cats["leave"]["available"] is False
    for key in ("profile", "academic", "attendance", "results", "assignments", "grades", "portfolio", "placement", "leave"):
        assert client.get(f"{S}/export?categories={key}", headers=world.h["s1"]).status_code == 200, key


# --- M. cross-institute -------------------------------------------------------------------------------------------------------------
def test_cross_institute_student_sees_only_own_institute(client, world, on, session):
    _assignment(session, world, title="A only")
    _skill(session, world, world.s1, "Python", SK.verified, reviewed=True)
    dash = client.get(S + "/dashboard", headers=world.h["sb"]).json()
    assert dash["assignments"]["counts"]["all"] == 0 and dash["portfolio"]["counts"]["skills"]["verified"] == 0
    assert client.get(S + "/academic-profile", headers=world.h["sb"]).json()["institute"] == "Institute B"
    r = client.get(S + "/export?categories=portfolio,assignments", headers=world.h["sb"])
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert "Python" not in zf.read("portfolio.csv").decode("utf-8-sig")
    assert "A only" not in zf.read("assignments.csv").decode("utf-8-sig")


def test_dashboard_shape_real_data(client, world, on, session):
    _assignment(session, world, title="Soon", due_in=timedelta(days=1))
    body = client.get(S + "/dashboard", headers=world.h["s1"]).json()
    for key in ("academic", "attendance", "assignments", "recent_grades", "reminders", "announcements",
                "notifications", "leave", "placement", "portfolio"):
        assert key in body
    assert body["academic"]["section"] == "CSE-A" and body["academic"]["subjects"] == 2
    assert body["attendance"]["percentage"] is None  # nothing recorded -> no invented number
    assert body["assignments"]["upcoming"][0]["title"] == "Soon"
    assert body["placement"]["applications"] == 0 and body["portfolio"]["completion"]["total"] == 6


# --- E. study materials ------------------------------------------------------------------------------------------------------------------
def test_materials_own_section_search_filter(client, world, on, session):
    M, C = models.Material, models.MaterialCategory
    session.add_all([
        M(tenant_id=world.a.id, section_id=world.sec_a.id, subject_id=world.py.id, title="Python basics",
          category=C.notes, link="https://example.org/py.pdf", uploaded_by_id=world.ta.id),
        M(tenant_id=world.a.id, section_id=world.sec_a.id, title="Week 2 slides", description="Loops",
          category=C.slides, link=f"{world.a.id}/material/{world.ta.id}/abc-slides.pdf"),
        M(tenant_id=world.a.id, section_id=world.sec_b.id, title="CSE-B only", category=C.notes),
        M(tenant_id=world.b.id, section_id=world.sec_x.id, title="Other institute", category=C.notes),
    ])
    session.commit()
    r = client.get(S + "/materials", headers=world.h["s1"])
    assert r.status_code == 200 and r.headers["X-Total-Count"] == "2"
    rows = {m["title"]: m for m in r.json()}
    assert set(rows) == {"Python basics", "Week 2 slides"}
    assert rows["Python basics"]["link_kind"] == "url" and rows["Python basics"]["uploaded_by"] == "Teacher A"
    assert rows["Week 2 slides"]["link_kind"] == "file"
    assert [m["title"] for m in client.get(S + "/materials?q=loops", headers=world.h["s1"]).json()] == ["Week 2 slides"]
    assert [m["title"] for m in client.get(S + "/materials?category=notes", headers=world.h["s1"]).json()] == ["Python basics"]
    assert client.get(f"{S}/materials?subject_id={world.py.id}", headers=world.h["s1"]).headers["X-Total-Count"] == "1"
    assert client.get(S + "/materials?category=bogus", headers=world.h["s1"]).status_code == 422
    assert {m["title"] for m in client.get(S + "/materials", headers=world.h["s3"]).json()} == {"CSE-B only"}
    assert {m["title"] for m in client.get(S + "/materials", headers=world.h["sb"]).json()} == {"Other institute"}
