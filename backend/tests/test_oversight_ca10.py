"""CA-10 Analytics, Communication & Platform Optimization (flags
ANALYTICS_COMMUNICATION_ENABLED + ANALYTICS_COMMUNICATION_TENANT_IDS) - SQLite,
offline.

World: institute A with departments CSE (sections CSE-A, CSE-B) and ECE (section
ECE-A), an admin, a principal teacher, an HOD teacher (CSE), a plain teacher
mapped to CSE-A, an unmapped teacher, students in every section plus one without
a section; institute B with its own department/section/student/admin.

Covers: flag gate (off = 404 and no side effects), scope (admin / principal /
HOD / none; out-of-scope ids are 404), grants (admin only, validation,
duplicates, audit), metric parity with the existing section analytics and exact
calculations, cross-institute isolation, reports (groups, filters, search,
pagination), exports (same rows and scope as the report, formula injection,
XLSX, audit, size limit), audit history search/export, CA-07 report export
gate, the new notifications (audience, de-duplication, flag off) and the
heavy-request quota (user + institute limits, recovery, flag off).
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import app.models as models
from app.core import quota
from app.core.config import settings
from app.routers import analytics
from app.services import oversight

O = "/v1/oversight"
U = models.UserRole
SK = models.SkillStatus


@pytest.fixture(autouse=True)
def _fresh_quota():
    quota.reset()
    yield
    quota.reset()


@pytest.fixture
def world(session, make_tenant, make_user, token_header):
    a = make_tenant("inst-a", name="Institute A")
    b = make_tenant("inst-b", name="Institute B")
    admin = make_user("admin@a.dev", role=U.admin, tenant=a, full_name="Admin A")
    principal = make_user("principal@a.dev", role=U.teacher, tenant=a, full_name="Principal P")
    hod = make_user("hod@a.dev", role=U.teacher, tenant=a, full_name="Hod CSE")
    teacher = make_user("teacher@a.dev", role=U.teacher, tenant=a, full_name="Teacher Mapped")
    loose = make_user("loose@a.dev", role=U.teacher, tenant=a, full_name="Teacher Unmapped")
    tpo = make_user("tpo@a.dev", role=U.tpo, tenant=a, full_name="TPO A")
    s1 = make_user("s1@a.dev", tenant=a, full_name="Asha One")
    s2 = make_user("s2@a.dev", tenant=a, full_name="=HYPERLINK(evil)")
    s3 = make_user("s3@a.dev", tenant=a, full_name="Chandra Three")
    s4 = make_user("s4@a.dev", tenant=a, full_name="Divya Ece")
    s5 = make_user("s5@a.dev", tenant=a, full_name="Esha Nosection")
    off = make_user("off@a.dev", tenant=a, full_name="Disabled Student", is_active=False)
    admin_b = make_user("admin@b.dev", role=U.admin, tenant=b, full_name="Admin B")
    teacher_b = make_user("teacher@b.dev", role=U.teacher, tenant=b, full_name="Teacher B")
    sb = make_user("sb@b.dev", tenant=b, full_name="Asha Bee")

    cse = models.Department(tenant_id=a.id, name="Computer Science", code="CSE")
    ece = models.Department(tenant_id=a.id, name="Electronics", code="ECE")
    me_b = models.Department(tenant_id=b.id, name="Mechanical", code="ME")
    session.add_all([cse, ece, me_b])
    session.commit()
    cse_a = models.Section(tenant_id=a.id, name="CSE-A", year=2, department_id=cse.id)
    cse_b = models.Section(tenant_id=a.id, name="CSE-B", year=2, department_id=cse.id)
    ece_a = models.Section(tenant_id=a.id, name="ECE-A", year=2, department_id=ece.id)
    me_x = models.Section(tenant_id=b.id, name="ME-X", year=1, department_id=me_b.id)
    session.add_all([cse_a, cse_b, ece_a, me_x])
    session.commit()
    for u, sec in ((s1, cse_a), (s2, cse_a), (s3, cse_b), (s4, ece_a), (off, cse_a), (sb, me_x)):
        u.section_id = sec.id
    py = models.Subject(tenant_id=a.id, name="Python", code="CS301", credits=4, semester=3, department_id=cse.id)
    db_ = models.Subject(tenant_id=a.id, name="DBMS", code="CS302", credits=2, semester=3, department_id=cse.id)
    pb = models.Subject(tenant_id=b.id, name="Thermo", code="ME201", credits=3, semester=3, department_id=me_b.id)
    session.add_all([py, db_, pb])
    session.commit()
    session.add_all([
        models.FacultySectionAssignment(tenant_id=a.id, teacher_id=teacher.id, section_id=cse_a.id,
                                        is_class_teacher=True),
        models.OversightPrincipalGrant(tenant_id=a.id, user_id=principal.id, granted_by_id=admin.id),
        models.OversightDepartmentGrant(tenant_id=a.id, user_id=hod.id, department_id=cse.id,
                                        granted_by_id=admin.id),
    ])
    session.commit()

    d0 = date(2026, 11, 2)  # a Monday

    def att(student, sec, day, st):
        session.add(models.AttendanceRecord(tenant_id=student.tenant_id, student_id=student.id,
                                            section_id=sec.id, date=d0 + timedelta(days=day), status=st))

    P, L, A = models.AttendanceStatus.present, models.AttendanceStatus.late, models.AttendanceStatus.absent
    # s1: P P L A(condoned by approved leave) A  -> 3 / (5-1) = 75.0
    for day, st in enumerate([P, P, L, A, A]):
        att(s1, cse_a, day, st)
    # s2: A A A P -> 1/4 = 25.0
    for day, st in enumerate([A, A, A, P]):
        att(s2, cse_a, day, st)
    # s3: P P -> 100.0 ; s4: P A -> 50.0 ; sb (inst B): A
    att(s3, cse_b, 0, P)
    att(s3, cse_b, 1, P)
    att(s4, ece_a, 0, P)
    att(s4, ece_a, 1, A)
    att(sb, me_x, 0, A)
    session.add_all([
        models.LeaveRequest(tenant_id=a.id, student_id=s1.id, section_id=cse_a.id,
                            request_type=models.LeaveRequestType.leave, category="medical", title="Fever",
                            start_date=d0 + timedelta(days=3), end_date=d0 + timedelta(days=3),
                            status=models.LeaveStatus.approved, applied_by_id=s1.id),
        # rejected leave must not condone s2's absence
        models.LeaveRequest(tenant_id=a.id, student_id=s2.id, section_id=cse_a.id,
                            request_type=models.LeaveRequestType.leave, category="medical", title="Cold",
                            start_date=d0, end_date=d0, status=models.LeaveStatus.rejected, applied_by_id=s2.id),
        models.LeaveRequest(tenant_id=a.id, student_id=s3.id, section_id=cse_b.id,
                            request_type=models.LeaveRequestType.od, category="event", title="Fest",
                            start_date=d0 + timedelta(days=9), end_date=d0 + timedelta(days=9),
                            status=models.LeaveStatus.pending, applied_by_id=s3.id),
    ])
    # Results: s1 published 8 (4cr) + 6 (2cr) -> 7.33 ; draft for s2 never counts.
    session.add_all([
        models.Result(tenant_id=a.id, student_id=s1.id, subject_id=py.id, marks_obtained=80, grade_point=8,
                      status="published"),
        models.Result(tenant_id=a.id, student_id=s1.id, subject_id=db_.id, marks_obtained=60, grade_point=6,
                      status="published"),
        models.Result(tenant_id=a.id, student_id=s2.id, subject_id=py.id, marks_obtained=30, grade_point=3,
                      status="draft"),
        models.Result(tenant_id=b.id, student_id=sb.id, subject_id=pb.id, marks_obtained=90, grade_point=9,
                      status="published"),
    ])
    session.commit()
    due = datetime.now(timezone.utc) + timedelta(days=3)
    asg = [models.Assignment(tenant_id=a.id, section_id=cse_a.id, title=f"HW{i}", due_date=due,
                             created_by_id=teacher.id) for i in range(4)]
    session.add_all(asg)
    session.commit()
    # s1 submitted 3 of 4 ; s2 0 of 4
    for x in asg[:3]:
        session.add(models.Submission(tenant_id=a.id, assignment_id=x.id, student_id=s1.id, content="ok"))
    session.add(models.Skill(tenant_id=a.id, student_id=s3.id, name="Rust"))
    session.commit()

    ns = SimpleNamespace(
        a=a, b=b, admin=admin, principal=principal, hod=hod, teacher=teacher, loose=loose, tpo=tpo,
        s1=s1, s2=s2, s3=s3, s4=s4, s5=s5, off=off, admin_b=admin_b, teacher_b=teacher_b, sb=sb,
        cse=cse, ece=ece, me_b=me_b, cse_a=cse_a, cse_b=cse_b, ece_a=ece_a, me_x=me_x, py=py,
    )
    ns.h = lambda u: token_header(u.email)
    return ns


@pytest.fixture
def on(monkeypatch, world):
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_ENABLED", True)
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_TENANT_IDS", f"{world.a.id},{world.b.id}")
    return world


def _notes(session, user, type_):
    session.expire_all()
    return session.query(models.Notification).filter_by(user_id=user.id, type=type_).all()


def _csv(resp) -> list[list[str]]:
    text = resp.content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


# =============================================================================
# Gate
# =============================================================================
def test_flag_off_every_route_404(client, world):
    for path in ("/access", "/principal/dashboard", "/departments", "/reports/attendance", "/audit", "/grants"):
        assert client.get(O + path, headers=world.h(world.admin)).status_code == 404, path


def test_flag_on_but_institute_not_listed_is_404(client, world, monkeypatch):
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_ENABLED", True)
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_TENANT_IDS", f"{world.b.id}")
    assert client.get(O + "/access", headers=world.h(world.admin)).status_code == 404
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_TENANT_IDS", "")
    assert client.get(O + "/access", headers=world.h(world.admin_b)).status_code == 404
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_TENANT_IDS", "abc, ,-1")
    assert client.get(O + "/access", headers=world.h(world.admin_b)).status_code == 404


# =============================================================================
# Scope
# =============================================================================
def test_access_roles(client, on):
    w = on
    exp = {w.admin: "admin", w.principal: "principal", w.hod: "hod", w.teacher: "none", w.s1: "none",
           w.tpo: "none"}
    for user, role in exp.items():
        r = client.get(O + "/access", headers=w.h(user))
        assert r.status_code == 200 and r.json()["role"] == role, (user.email, r.text)
    hod = client.get(O + "/access", headers=w.h(w.hod)).json()
    assert [d["code"] for d in hod["departments"]] == ["CSE"] and hod["institute_wide"] is False
    assert hod["can_manage_grants"] is False
    adm = client.get(O + "/access", headers=w.h(w.admin)).json()
    assert {d["code"] for d in adm["departments"]} == {"CSE", "ECE"} and adm["can_view_audit"] is True


def test_principal_dashboard_access(client, on):
    w = on
    assert client.get(O + "/principal/dashboard", headers=w.h(w.admin)).status_code == 200
    assert client.get(O + "/principal/dashboard", headers=w.h(w.principal)).status_code == 200
    assert client.get(O + "/principal/dashboard", headers=w.h(w.hod)).status_code == 403
    for u in (w.teacher, w.s1, w.tpo):
        assert client.get(O + "/principal/dashboard", headers=w.h(u)).status_code == 403


def test_hod_sees_only_granted_department(client, on):
    w = on
    ok = client.get(O + f"/departments/{w.cse.id}/dashboard", headers=w.h(w.hod))
    assert ok.status_code == 200
    assert client.get(O + f"/departments/{w.ece.id}/dashboard", headers=w.h(w.hod)).status_code == 404
    assert client.get(O + f"/departments/{w.me_b.id}/dashboard", headers=w.h(w.hod)).status_code == 404
    assert client.get(O + "/departments/999999/dashboard", headers=w.h(w.hod)).status_code == 404
    rows = client.get(O + "/departments", headers=w.h(w.hod)).json()
    assert [r["code"] for r in rows] == ["CSE"]
    # report filters outside scope: 404, same as unknown
    assert client.get(O + f"/reports/attendance?department_id={w.ece.id}", headers=w.h(w.hod)).status_code == 404
    assert client.get(O + f"/reports/attendance?section_id={w.ece_a.id}", headers=w.h(w.hod)).status_code == 404
    names = {r[0] for r in client.get(O + "/reports/attendance?limit=200", headers=w.h(w.hod)).json()["rows"]}
    assert names == {"Asha One", "=HYPERLINK(evil)", "Chandra Three"}  # no ECE, no section-less, no B


def test_sections_filter_options_follow_scope(client, on):
    w = on
    hod = client.get(O + "/sections", headers=w.h(w.hod)).json()
    assert {s["name"] for s in hod} == {"CSE-A", "CSE-B"}
    assert client.get(O + f"/sections?department_id={w.ece.id}", headers=w.h(w.hod)).status_code == 404
    adm = client.get(O + f"/sections?department_id={w.ece.id}", headers=w.h(w.admin)).json()
    assert [s["name"] for s in adm] == ["ECE-A"]
    assert client.get(O + "/sections", headers=w.h(w.teacher)).status_code == 403
    assert {s["name"] for s in client.get(O + "/sections", headers=w.h(w.admin_b)).json()} == {"ME-X"}


def test_inactive_or_revoked_grant_loses_access(client, on, session):
    w = on
    h = w.h(w.hod)
    assert client.get(O + "/departments", headers=h).status_code == 200
    grant = session.query(models.OversightDepartmentGrant).filter_by(user_id=w.hod.id).one()
    assert client.delete(O + f"/grants/departments/{grant.id}", headers=w.h(w.admin)).status_code == 204
    assert client.get(O + "/departments", headers=h).status_code == 403


# =============================================================================
# Grants
# =============================================================================
def test_grants_admin_only_and_validation(client, on, session):
    w = on
    ha = w.h(w.admin)
    for u in (w.principal, w.hod, w.teacher, w.s1):
        assert client.get(O + "/grants", headers=w.h(u)).status_code == 403
        assert client.post(O + "/grants/principal", json={"user_id": w.loose.id},
                           headers=w.h(u)).status_code == 403
    r = client.post(O + "/grants/departments", json={"user_id": w.loose.id, "department_id": w.ece.id}, headers=ha)
    assert r.status_code == 201, r.text
    assert r.json()["department_name"] == "Electronics"
    dup = client.post(O + "/grants/departments", json={"user_id": w.loose.id, "department_id": w.ece.id}, headers=ha)
    assert dup.status_code == 409
    assert client.post(O + "/grants/principal", json={"user_id": w.principal.id}, headers=ha).status_code == 409
    # not a teacher / other institute / other institute's department
    assert client.post(O + "/grants/principal", json={"user_id": w.s1.id}, headers=ha).status_code == 422
    assert client.post(O + "/grants/principal", json={"user_id": w.tpo.id}, headers=ha).status_code == 422
    assert client.post(O + "/grants/principal", json={"user_id": w.teacher_b.id}, headers=ha).status_code == 404
    assert client.post(O + "/grants/departments", json={"user_id": w.loose.id, "department_id": w.me_b.id},
                       headers=ha).status_code == 404
    w.ece.archived_at = datetime.now(timezone.utc)
    session.commit()
    assert client.post(O + "/grants/departments", json={"user_id": w.teacher.id, "department_id": w.ece.id},
                       headers=ha).status_code == 409
    # other institute's admin cannot see or revoke A's grants
    hb = w.h(w.admin_b)
    assert client.get(O + "/grants", headers=hb).json() == {"principals": [], "departments": []}
    pg = session.query(models.OversightPrincipalGrant).filter_by(user_id=w.principal.id).one()
    assert client.delete(O + f"/grants/principal/{pg.id}", headers=hb).status_code == 404
    assert client.delete(O + f"/grants/principal/{pg.id}", headers=ha).status_code == 204
    actions = {r.action for r in session.query(models.AuditLog).filter_by(tenant_id=w.a.id)}
    assert {"oversight.department_grant", "oversight.principal_revoke"} <= actions


# =============================================================================
# Calculations
# =============================================================================
def test_metric_values_are_exact(session, on):
    w = on
    rows = {m.student_id: m for m in oversight.student_metrics(session, w.a.id)}
    assert set(rows) == {w.s1.id, w.s2.id, w.s3.id, w.s4.id, w.s5.id}  # disabled + inst B excluded
    s1 = rows[w.s1.id]
    assert (s1.present, s1.late, s1.absent, s1.excused, s1.marked) == (2, 1, 2, 1, 5)
    assert s1.attendance_pct == 75.0 and s1.cgpa == 7.33
    assert (s1.total_assignments, s1.submitted, s1.submission_rate) == (4, 3, 75.0)
    s2 = rows[w.s2.id]
    assert s2.excused == 0 and s2.attendance_pct == 25.0 and s2.cgpa is None and s2.submission_rate == 0.0
    assert rows[w.s3.id].attendance_pct == 100.0 and rows[w.s3.id].total_assignments == 0
    assert rows[w.s5.id].section_id is None and rows[w.s5.id].attendance_pct is None
    # date range restricts attendance only
    early = {m.student_id: m for m in oversight.student_metrics(
        session, w.a.id, date_from=date(2026, 11, 2), date_to=date(2026, 11, 3))}
    assert early[w.s1.id].marked == 2 and early[w.s1.id].attendance_pct == 100.0


def test_parity_with_existing_section_analytics(session, on):
    w = on
    bulk = {m.student_id: m for m in oversight.student_metrics(session, w.a.id)}
    for sec in (w.cse_a, w.cse_b, w.ece_a):
        for a in analytics._assess_section(session, sec):
            m = bulk[a.student_id]
            assert (m.attendance_pct, m.cgpa, m.submission_rate, m.risk_score, m.band, m.reasons) == (
                a.attendance_pct, a.cgpa, a.submission_rate, a.risk_score, a.band, a.reasons
            ), a.student_name


def test_institute_dashboard_same_numbers_with_flag(client, world, monkeypatch, session):
    w = world
    # Remove institute B so the legacy (RLS-reliant) loop sees only A on SQLite.
    off_numbers = client.get("/v1/institute/dashboard", headers=w.h(w.admin)).json()
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_ENABLED", True)
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_TENANT_IDS", f"{w.a.id}")
    on_numbers = client.get("/v1/institute/dashboard", headers=w.h(w.admin)).json()
    # The legacy loop (no RLS on SQLite) also assesses institute B's section;
    # the CA-10 path filters the institute explicitly.
    assert on_numbers["risk"]["assessed_students"] == 4
    assert off_numbers["risk"]["assessed_students"] == 5
    for k in ("users", "structure", "engagement"):
        assert on_numbers[k] == off_numbers[k]


def test_principal_dashboard_numbers(client, on):
    w = on
    d = client.get(O + "/principal/dashboard", headers=w.h(w.principal)).json()
    assert d["totals"]["students"] == 5 and d["totals"]["departments"] == 2
    ac = d["academics"]
    assert ac["students"] == 5 and ac["students_with_attendance"] == 4
    assert ac["avg_attendance_pct"] == round((75 + 25 + 100 + 50) / 4, 1)
    assert ac["below_threshold"] == 2 and ac["avg_cgpa"] == 7.33
    depts = {r["code"]: r for r in d["departments"]}
    assert depts["CSE"]["students"] == 3 and depts["CSE"]["sections"] == 2
    assert depts["ECE"]["students"] == 1
    assert d["no_section"]["students"] == 1
    q = d["queues"]
    assert q["leave_pending"] == 1 and q["verifications_pending"] == 1 and q["signups_pending"] == 0
    assert "cgpa" in d["definitions"]


def test_department_dashboard_sections_and_at_risk(client, on):
    w = on
    d = client.get(O + f"/departments/{w.cse.id}/dashboard", headers=w.h(w.hod)).json()
    secs = {s["name"]: s for s in d["sections"]}
    assert secs["CSE-A"]["students"] == 2 and secs["CSE-B"]["students"] == 1
    assert [r["student_name"] for r in d["top_at_risk"]][0] == "=HYPERLINK(evil)"
    assert d["queues"]["signups_pending"] is None  # institute-wide only


# =============================================================================
# Reports + exports
# =============================================================================
def test_report_groups_filters_and_pagination(client, on):
    w = on
    h = w.h(w.admin)
    r = client.get(O + "/reports/attendance?limit=2&offset=0", headers=h)
    assert r.status_code == 200 and r.headers["X-Total-Count"] == "5"
    body = r.json()
    assert body["total"] == 5 and len(body["rows"]) == 2 and body["header"][0] == "Student"
    sec = client.get(O + "/reports/attendance?group=section", headers=h).json()
    assert {row[0] for row in sec["rows"]} == {"CSE-A", "CSE-B", "ECE-A", "No section"}
    dep = client.get(O + "/reports/performance?group=department", headers=h).json()
    assert {row[0] for row in dep["rows"]} == {"Computer Science", "Electronics", "No section"}
    below = client.get(O + "/reports/attendance?below_threshold=true", headers=h).json()
    assert {row[0] for row in below["rows"]} == {"=HYPERLINK(evil)", "Divya Ece"}
    high = client.get(O + "/reports/performance?band=high", headers=h).json()
    assert all(row[8] == "high" for row in high["rows"])
    # search: name or email, literal wildcards
    assert [x[0] for x in client.get(O + "/reports/attendance?q=asha", headers=h).json()["rows"]] == ["Asha One"]
    assert client.get(O + "/reports/attendance?q=%25", headers=h).json()["total"] == 0
    assert client.get(O + "/reports/attendance?q=s3@a", headers=h).json()["total"] == 1
    # validation
    assert client.get(O + "/reports/attendance?date_from=2026-12-01&date_to=2026-11-01",
                      headers=h).status_code == 422
    assert client.get(O + "/reports/bogus", headers=h).status_code == 404
    assert client.get(O + "/reports/attendance?group=x", headers=h).status_code == 422
    assert client.get(O + f"/reports/attendance?department_id={w.ece.id}&section_id={w.cse_a.id}",
                      headers=h).status_code == 422


def test_export_matches_report_and_scope(client, on, session):
    w = on
    h = w.h(w.hod)
    rep = client.get(O + "/reports/performance?limit=200", headers=h).json()
    exp = client.get(O + "/reports/performance/export?format=csv", headers=h)
    assert exp.status_code == 200 and exp.headers["content-type"].startswith("text/csv")
    assert exp.headers["cache-control"] == "no-store"
    rows = _csv(exp)
    assert rows[0] == rep["header"] and len(rows) - 1 == rep["total"] == 3
    # formula injection neutralised
    assert "'=HYPERLINK(evil)" in [r[0] for r in rows[1:]]
    # same scope rules as the report
    assert client.get(O + f"/reports/performance/export?department_id={w.ece.id}",
                      headers=h).status_code == 404
    for u in (w.teacher, w.s1):
        assert client.get(O + "/reports/performance/export", headers=w.h(u)).status_code == 403
    x = client.get(O + "/reports/attendance/export?format=xlsx&group=section", headers=w.h(w.admin))
    assert x.status_code == 200 and zipfile.is_zipfile(io.BytesIO(x.content))
    audits = session.query(models.AuditLog).filter_by(action="oversight.export").all()
    assert len(audits) == 2 and "scope hod" in audits[0].summary


def test_export_row_limit(client, on, monkeypatch):
    monkeypatch.setattr(oversight, "MAX_EXPORT_ROWS", 2)
    r = client.get(O + "/reports/attendance/export", headers=on.h(on.admin))
    assert r.status_code == 422 and "limit 2" in r.json()["detail"]


def test_cross_institute_isolation(client, on):
    w = on
    hb = w.h(w.admin_b)
    d = client.get(O + "/principal/dashboard", headers=hb).json()
    assert d["totals"]["students"] == 1 and [x["code"] for x in d["departments"]] == ["ME"]
    names = {r[0] for r in client.get(O + "/reports/attendance", headers=hb).json()["rows"]}
    assert names == {"Asha Bee"}
    assert client.get(O + f"/departments/{w.cse.id}/dashboard", headers=hb).status_code == 404
    assert client.get(O + f"/reports/attendance?section_id={w.cse_a.id}", headers=hb).status_code == 404
    names_a = {r[0] for r in client.get(O + "/reports/attendance?q=asha", headers=w.h(w.admin)).json()["rows"]}
    assert names_a == {"Asha One"}


# =============================================================================
# Audit history
# =============================================================================
def test_audit_search_and_export(client, on, session):
    w = on
    for t, actor, action, summary in (
        (w.a, w.admin, "user.role_change", "Changed role of s1"),
        (w.a, w.teacher, "leave.approved", "Approved leave request #4"),
        (w.b, w.admin_b, "user.role_change", "Other institute s1"),
    ):
        session.add(models.AuditLog(tenant_id=t.id, actor_id=actor.id, actor_email=actor.email, action=action,
                                    summary=summary))
    session.commit()
    ha = w.h(w.admin)
    assert client.get(O + "/audit", headers=w.h(w.principal)).status_code == 403
    r = client.get(O + "/audit?q=s1", headers=ha)
    assert r.status_code == 200 and [e["summary"] for e in r.json()] == ["Changed role of s1"]
    assert len(client.get(O + "/audit?action_prefix=leave.", headers=ha).json()) == 1
    assert len(client.get(O + f"/audit?actor_id={w.teacher.id}", headers=ha).json()) == 1
    assert client.get(O + "/audit?action_prefix=%25", headers=ha).json() == []
    exp = client.get(O + "/audit/export?q=s1", headers=ha)
    rows = _csv(exp)
    assert rows[0][0] == "Time (UTC)" and len(rows) == 2 and "Other institute" not in exp.text
    assert session.query(models.AuditLog).filter_by(action="oversight.audit_export").count() == 1


# =============================================================================
# CA-07 placement report export gate
# =============================================================================
def test_recruitment_report_export_requires_both_features(client, world, monkeypatch):
    w = world
    h = w.h(w.admin)
    # CA-07 off: the whole /recruitment router is 404 regardless of CA-10
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_ENABLED", True)
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_TENANT_IDS", f"{w.a.id}")
    assert client.get("/v1/recruitment/reports/export?kind=summary", headers=h).status_code == 404


# =============================================================================
# Notifications
# =============================================================================
T = models.NotificationType


def test_no_new_notifications_while_off(client, world, session):
    w = world
    skill = session.query(models.Skill).filter_by(student_id=w.s3.id).one()
    assert client.patch(f"/v1/skills/{skill.id}/decision", json={"status": "verified"},
                        headers=w.h(w.teacher)).status_code == 200
    r = client.post("/v1/leave", json={"request_type": "leave", "category": "medical", "title": "Sick",
                                       "start_date": "2026-12-10", "end_date": "2026-12-10"},
                    headers=w.h(w.s1))
    assert r.status_code == 201
    session.expire_all()
    new_types = {T.verification_decision.value, T.leave_submitted.value, T.leave_cancelled.value,
                 T.registration_approved.value}
    assert session.query(models.Notification).filter(models.Notification.type.in_(new_types)).count() == 0


def test_verification_decision_notifies_once_per_change(client, on, session):
    w = on
    skill = session.query(models.Skill).filter_by(student_id=w.s3.id).one()
    url = f"/v1/skills/{skill.id}/decision"
    h = w.h(w.teacher)
    assert client.patch(url, json={"status": "verified", "review_note": "Good repo"}, headers=h).status_code == 200
    notes = _notes(session, w.s3, T.verification_decision.value)
    assert len(notes) == 1 and "verified" in notes[0].title and notes[0].body == "Good repo"
    assert notes[0].tenant_id == w.a.id and notes[0].link == "/skills"
    assert client.patch(url, json={"status": "verified"}, headers=h).status_code == 200  # same decision again
    assert len(_notes(session, w.s3, T.verification_decision.value)) == 1
    assert client.patch(url, json={"status": "flagged", "review_note": "No proof"}, headers=h).status_code == 200
    assert len(_notes(session, w.s3, T.verification_decision.value)) == 2
    # other institute's reviewer: 404, nothing written
    assert client.patch(url, json={"status": "verified"}, headers=w.h(w.teacher_b)).status_code == 404
    assert len(_notes(session, w.s3, T.verification_decision.value)) == 2


def test_eca_and_internship_decisions_notify(client, on, session):
    w = on
    eca = models.ExtraCurricular(tenant_id=w.a.id, student_id=w.s1.id, title="Hackathon", category="technical")
    intern = models.Internship(tenant_id=w.a.id, student_id=w.s1.id, organization="Acme", role_title="Intern",
                               start_date=date(2026, 5, 1))
    session.add_all([eca, intern])
    session.commit()
    h = w.h(w.teacher)
    assert client.patch(f"/v1/eca/{eca.id}/decision", json={"status": "verified"}, headers=h).status_code == 200
    assert client.patch(f"/v1/internships/{intern.id}/decision", json={"status": "flagged"},
                        headers=h).status_code == 200
    titles = sorted(n.title for n in _notes(session, w.s1, T.verification_decision.value))
    assert titles == ["Your activity 'Hackathon' was verified",
                      "Your internship 'Intern at Acme' was flagged for review"]


def test_leave_submitted_reaches_mapped_teachers_only(client, on, session):
    w = on
    body = {"request_type": "od", "category": "technical", "title": "Hackathon", "start_date": "2026-12-10",
            "end_date": "2026-12-11"}
    assert client.post("/v1/leave", json=body, headers=w.h(w.s1)).status_code == 201
    assert len(_notes(session, w.teacher, T.leave_submitted.value)) == 1
    for u in (w.loose, w.hod, w.admin, w.teacher_b, w.admin_b):
        assert _notes(session, u, T.leave_submitted.value) == []
    note = _notes(session, w.teacher, T.leave_submitted.value)[0]
    assert "OD" in note.title and "Asha One" in note.title and note.tenant_id == w.a.id
    # a section with no mapped teacher -> the institute's active admins
    assert client.post("/v1/leave", json=body, headers=w.h(w.s4)).status_code == 201
    assert len(_notes(session, w.admin, T.leave_submitted.value)) == 1
    assert _notes(session, w.admin_b, T.leave_submitted.value) == []


def test_leave_cancel_by_staff_notifies_student_once(client, on, session):
    w = on
    req = models.LeaveRequest(tenant_id=w.a.id, student_id=w.s2.id, section_id=w.cse_a.id,
                              request_type=models.LeaveRequestType.leave, category="medical", title="Flu",
                              start_date=date(2026, 12, 20), end_date=date(2026, 12, 21),
                              status=models.LeaveStatus.approved, applied_by_id=w.s2.id)
    own = models.LeaveRequest(tenant_id=w.a.id, student_id=w.s2.id, section_id=w.cse_a.id,
                              request_type=models.LeaveRequestType.leave, category="medical", title="Own",
                              start_date=date(2026, 12, 22), end_date=date(2026, 12, 22),
                              status=models.LeaveStatus.pending, applied_by_id=w.s2.id)
    session.add_all([req, own])
    session.commit()
    ha = w.h(w.admin)
    assert client.post(f"/v1/leave/{req.id}/cancel", headers=ha).status_code == 200
    assert client.post(f"/v1/leave/{req.id}/cancel", headers=ha).status_code == 409
    assert len(_notes(session, w.s2, T.leave_cancelled.value)) == 1
    assert client.post(f"/v1/leave/{own.id}/cancel", headers=w.h(w.s2)).status_code == 200
    assert len(_notes(session, w.s2, T.leave_cancelled.value)) == 1  # own cancel: no notification


def test_registration_approval_notifies_once(client, on, session, make_user):
    w = on
    pending = make_user("new@a.dev", tenant=w.a, full_name="New Student", is_active=False)
    pending.approval_pending = True
    session.commit()
    ha = w.h(w.admin)
    assert client.post(f"/v1/admin/users/{pending.id}/approve", headers=ha).status_code == 200
    assert client.post(f"/v1/admin/users/{pending.id}/approve", headers=ha).status_code == 409
    assert len(_notes(session, pending, T.registration_approved.value)) == 1
    # another institute's admin: 404, no notification
    other = make_user("new2@a.dev", tenant=w.a, full_name="Other New", is_active=False)
    other.approval_pending = True
    session.commit()
    assert client.post(f"/v1/admin/users/{other.id}/approve", headers=w.h(w.admin_b)).status_code == 404
    assert _notes(session, other, T.registration_approved.value) == []


def test_leave_reviewer_ids_ignore_inactive_and_foreign_teachers(session, on):
    w = on
    w.teacher.is_active = False
    session.commit()
    assert oversight.leave_reviewer_ids(session, w.a.id, w.cse_a.id) == [w.admin.id]
    assert oversight.leave_reviewer_ids(session, w.a.id, None) == [w.admin.id]


# =============================================================================
# Heavy-request quota
# =============================================================================
def test_quota_per_user_429_and_recovery(client, on, monkeypatch):
    w = on
    monkeypatch.setattr(settings, "HEAVY_REQUEST_USER_LIMIT", "2/minute")
    monkeypatch.setattr(settings, "HEAVY_REQUEST_TENANT_LIMIT", "100/minute")
    h = w.h(w.admin)
    assert client.get(O + "/departments", headers=h).status_code == 200
    assert client.get(O + "/reports/attendance", headers=h).status_code == 200
    r = client.get(O + "/reports/attendance/export", headers=h)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    assert "your account" in r.json()["detail"]
    # a different user of the same institute is not affected
    assert client.get(O + "/departments", headers=w.h(w.principal)).status_code == 200
    # cheap routes are not counted
    assert client.get(O + "/access", headers=h).status_code == 200
    # recovery: the moving window passes
    import time as _time

    real = _time.time
    monkeypatch.setattr(_time, "time", lambda: real() + 61)
    assert client.get(O + "/departments", headers=h).status_code == 200


def test_quota_per_institute(client, on, monkeypatch):
    w = on
    monkeypatch.setattr(settings, "HEAVY_REQUEST_USER_LIMIT", "100/minute")
    monkeypatch.setattr(settings, "HEAVY_REQUEST_TENANT_LIMIT", "3/minute")
    assert client.get(O + "/departments", headers=w.h(w.admin)).status_code == 200
    assert client.get(O + "/departments", headers=w.h(w.principal)).status_code == 200
    assert client.get(O + "/departments", headers=w.h(w.hod)).status_code == 200
    r = client.get(O + "/departments", headers=w.h(w.admin))
    assert r.status_code == 429 and "institute" in r.json()["detail"]
    # institute B has its own budget
    assert client.get(O + "/departments", headers=w.h(w.admin_b)).status_code == 200


def test_quota_inactive_while_off(client, world, monkeypatch):
    w = world
    monkeypatch.setattr(settings, "INSTITUTE_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "HEAVY_REQUEST_USER_LIMIT", "1/minute")
    h = w.h(w.admin)
    codes = [client.get("/v1/institute-admin/exports/students?format=csv", headers=h).status_code
             for _ in range(3)]
    assert 429 not in codes


def test_quota_applies_to_existing_exports_when_on(client, on, monkeypatch):
    w = on
    monkeypatch.setattr(settings, "INSTITUTE_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "HEAVY_REQUEST_USER_LIMIT", "1/minute")
    h = w.h(w.admin)
    first = client.get("/v1/institute-admin/exports/students?format=csv", headers=h)
    assert first.status_code == 200, first.text
    assert client.get("/v1/institute-admin/exports/students?format=csv", headers=h).status_code == 429


def test_concurrent_heavy_requests_never_exceed_quota(on, monkeypatch):
    """Threads hammering the limiter: exactly the limit is admitted."""
    from concurrent.futures import ThreadPoolExecutor

    from fastapi import HTTPException

    monkeypatch.setattr(settings, "HEAVY_REQUEST_USER_LIMIT", "5/minute")
    monkeypatch.setattr(settings, "HEAVY_REQUEST_TENANT_LIMIT", "1000/minute")

    caller = SimpleNamespace(id=on.admin.id, tenant_id=on.admin.tenant_id)  # no ORM access in threads

    def one(_):
        try:
            quota.check(caller)
            return 1
        except HTTPException:
            return 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        admitted = sum(pool.map(one, range(40)))
    assert admitted == 5


# =============================================================================
# Large datasets: fixed number of queries, whatever the size
# =============================================================================
def _count_queries(session, fn):
    from sqlalchemy import event

    engine = session.get_bind()
    seen = []

    def before(conn, cursor, statement, params, context, executemany):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", before)
    try:
        result = fn()
    finally:
        event.remove(engine, "before_cursor_execute", before)
    _count_queries.last = [x.split()[0:6] for x in seen]
    return result, len(seen)


def test_metrics_query_count_does_not_grow_with_size(session, on, make_user):
    w = on
    tid = w.a.id  # captured: reading an expired ORM attribute would itself be a query
    _, small = _count_queries(session, lambda: oversight.student_metrics(session, tid))
    # Add 12 sections with 25 students each, attendance and submissions.
    due = datetime.now(timezone.utc)
    for i in range(12):
        sec = models.Section(tenant_id=w.a.id, name=f"BULK-{i:02d}", year=1, department_id=w.ece.id)
        session.add(sec)
        session.flush()
        hw = models.Assignment(tenant_id=w.a.id, section_id=sec.id, title="HW", due_date=due)
        session.add(hw)
        session.flush()
        for j in range(25):
            u = models.User(email=f"bulk{i}-{j}@a.dev", full_name=f"Bulk {i}-{j}", hashed_password="x",
                            role=U.student, is_active=True, tenant_id=w.a.id, section_id=sec.id)
            session.add(u)
            session.flush()
            session.add(models.AttendanceRecord(tenant_id=w.a.id, student_id=u.id, section_id=sec.id,
                                                date=date(2026, 11, 2), status=models.AttendanceStatus.present))
            if j % 2:
                session.add(models.Submission(tenant_id=w.a.id, assignment_id=hw.id, student_id=u.id, content="x"))
    session.commit()
    rows, big = _count_queries(session, lambda: oversight.student_metrics(session, tid))
    assert len(rows) == 5 + 300
    assert big == small == 6, (small, big, getattr(_count_queries, "last", None))
    bulk = [r for r in rows if r.student_name.startswith("Bulk")]
    assert all(r.attendance_pct == 100.0 and r.total_assignments == 1 for r in bulk)
    assert sum(r.submitted for r in bulk) == 12 * 12


def test_report_pagination_over_large_list(client, on, session):
    w = on
    for j in range(230):
        session.add(models.User(email=f"p{j}@a.dev", full_name=f"Page {j:03d}", hashed_password="x",
                                role=U.student, is_active=True, tenant_id=w.a.id, section_id=w.cse_b.id))
    session.commit()
    h = w.h(w.admin)
    seen = []
    for off in range(0, 400, 200):
        r = client.get(O + f"/reports/attendance?limit=200&offset={off}", headers=h)
        assert r.headers["X-Total-Count"] == "235"
        seen += [row[0] for row in r.json()["rows"]]
    assert len(seen) == 235 and len(set(seen)) == 235
    assert client.get(O + "/reports/attendance?limit=201", headers=h).status_code == 422
