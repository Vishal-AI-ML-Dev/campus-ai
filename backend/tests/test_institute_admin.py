"""CA-04 Institute Administration & Academic Structure (flag INSTITUTE_ADMIN_ENABLED).

Covers: flag-off 404s, profile correction, institute settings, status and
session revocation, academic years/terms, batches, department/section/subject
lifecycle (archive, safe delete, history protection), faculty mappings,
enrolment, promotion (incl. bulk all-or-nothing and duplicate prevention),
graduation, reports, CSV/XLSX exports, RBAC and cross-institute isolation.
"""

import csv
import io
import zipfile
from datetime import date
from xml.etree import ElementTree as ET

import pytest

import app.models as models
from app.core.config import settings
from app.core.security import REFRESH_COOKIE_NAME, issue_refresh_token

P = "/v1/institute-admin"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(settings, "INSTITUTE_ADMIN_ENABLED", True)


@pytest.fixture
def world(session, make_tenant, make_user, token_header):
    """Two institutes: A (admin, teacher, 3 students, CSE dept + section) and B."""
    a = make_tenant("inst-a", name="Institute A")
    b = make_tenant("inst-b", name="Institute B")
    admin = make_user("admin@a.dev", role=models.UserRole.admin, tenant=a, full_name="Admin A")
    teacher = make_user("teacher@a.dev", role=models.UserRole.teacher, tenant=a, full_name="Teacher A")
    students = [
        make_user(f"s{i}@a.dev", role=models.UserRole.student, tenant=a, full_name=f"Student {i}")
        for i in range(1, 4)
    ]
    admin_b = make_user("admin@b.dev", role=models.UserRole.admin, tenant=b, full_name="Admin B")
    teacher_b = make_user("teacher@b.dev", role=models.UserRole.teacher, tenant=b)
    student_b = make_user("sb@b.dev", role=models.UserRole.student, tenant=b)
    dept = models.Department(tenant_id=a.id, name="Computer Science", code="CSE")
    dept_b = models.Department(tenant_id=b.id, name="Mechanical", code="ME")
    session.add_all([dept, dept_b])
    session.commit()
    sec = models.Section(tenant_id=a.id, name="A", year=1, department_id=dept.id)
    sec2 = models.Section(tenant_id=a.id, name="B", year=2, department_id=dept.id)
    sec_b = models.Section(tenant_id=b.id, name="X", year=1, department_id=dept_b.id)
    session.add_all([sec, sec2, sec_b])
    session.commit()
    subj = models.Subject(tenant_id=a.id, name="DBMS", code="CS501", credits=4, semester=5, department_id=dept.id)
    subj_b = models.Subject(tenant_id=b.id, name="Thermo", code="ME101", credits=3, semester=1, department_id=dept_b.id)
    session.add_all([subj, subj_b])
    session.commit()

    class W:
        pass

    w = W()
    w.a, w.b = a, b
    w.admin, w.teacher, w.students = admin, teacher, students
    w.admin_b, w.teacher_b, w.student_b = admin_b, teacher_b, student_b
    w.dept, w.dept_b, w.sec, w.sec2, w.sec_b = dept, dept_b, sec, sec2, sec_b
    w.subj, w.subj_b = subj, subj_b
    w.h = token_header("admin@a.dev")
    w.hb = token_header("admin@b.dev")
    w.ht = token_header("teacher@a.dev")
    w.hs = token_header("s1@a.dev")
    return w


def _audit(session, action):
    return session.query(models.AuditLog).filter_by(action=action).all()


def _year(client, h, name="2026-27", start="2026-07-01", end="2027-06-30", **kw):
    r = client.post(f"{P}/academic-years", json={"name": name, "start_date": start, "end_date": end, **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _batch(client, h, dept_id, name="CSE 2026-30", year=2026, program_years=2, **kw):
    r = client.post(
        f"{P}/batches",
        json={"department_id": dept_id, "name": name, "admission_year": year, "program_years": program_years, **kw},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _setup_progression(client, w):
    """Year 1 + Year 2, a 2-year batch, all three students enrolled in year 1."""
    y1 = _year(client, w.h)
    y2 = _year(client, w.h, name="2027-28", start="2027-07-01", end="2028-06-30")
    batch = _batch(client, w.h, w.dept.id)
    r = client.post(
        f"{P}/enrollments",
        json={
            "batch_id": batch["id"], "academic_year_id": y1["id"], "section_id": w.sec.id,
            "year_of_study": 1, "student_ids": [s.id for s in w.students],
        },
        headers=w.h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["processed_count"] == 3
    return y1, y2, batch


# --- flag and RBAC -------------------------------------------------------------
def test_flag_off_every_route_is_404(client, world):
    for path in ("/profile", "/academic-years", "/reports/overview", "/exports/students", "/faculty/me"):
        assert client.get(P + path, headers=world.h).status_code == 404
    assert client.patch(f"{P}/users/{world.students[0].id}/profile", json={"full_name": "X"}, headers=world.h).status_code == 404


def test_flag_off_existing_status_endpoint_unchanged(client, world, session):
    s1 = world.students[0]
    raw = issue_refresh_token(session, session.get(models.User, s1.id))
    r = client.patch(f"/admin/users/{s1.id}/status", json={"is_active": False}, headers=world.h)
    assert r.status_code == 200
    session.expire_all()
    row = session.query(models.RefreshToken).filter_by(user_id=s1.id).first()
    assert row.revoked_at is None and raw  # flag off: no extra revocation
    assert session.get(models.User, s1.id).token_version == 0


def test_unauthenticated_and_non_admin_rejected(client, world, on):
    client.cookies.clear()
    assert client.get(f"{P}/profile").status_code == 401
    assert client.get(f"{P}/profile", headers=world.ht).status_code == 403
    assert client.get(f"{P}/profile", headers=world.hs).status_code == 403
    assert client.post(f"{P}/academic-years", json={"name": "x1", "start_date": "2026-01-01", "end_date": "2026-12-31"}, headers=world.ht).status_code == 403
    assert client.post(f"{P}/promotions", json={"batch_id": 1, "from_academic_year_id": 1, "to_academic_year_id": 2}, headers=world.hs).status_code == 403
    assert client.get(f"{P}/exports/students", headers=world.ht).status_code == 403


def test_request_cannot_smuggle_tenant_id(client, world, on):
    r = client.post(
        f"{P}/academic-years",
        json={"name": "2026-27", "start_date": "2026-07-01", "end_date": "2027-06-30", "tenant_id": world.b.id},
        headers=world.h,
    )
    assert r.status_code == 422


# --- CA-04.1 profile correction ------------------------------------------------
def test_profile_correction_updates_name_and_email_and_keeps_identity(client, world, session, on):
    s1 = world.students[0]
    r = client.patch(f"{P}/users/{s1.id}/profile", json={"full_name": "Asha Verma", "email": "asha@a.dev"}, headers=world.h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == s1.id and body["full_name"] == "Asha Verma" and body["email"] == "asha@a.dev"
    session.expire_all()
    u = session.get(models.User, s1.id)
    assert u.role == models.UserRole.student and u.tenant_id == world.a.id
    # Login with the new email and the unchanged password works; the old email no longer does.
    assert client.post("/auth/login", data={"username": "asha@a.dev", "password": "secret123"}).status_code == 200
    assert client.post("/auth/login", data={"username": "s1@a.dev", "password": "secret123"}).status_code == 401
    [entry] = _audit(session, "user.profile_correct")
    assert "s1@a.dev -> asha@a.dev" in entry.summary and "secret" not in entry.summary


def test_profile_correction_email_uniqueness_is_case_insensitive_and_cross_institute(client, world, on):
    s1 = world.students[0]
    r = client.patch(f"{P}/users/{s1.id}/profile", json={"email": "S2@A.dev"}, headers=world.h)
    assert r.status_code == 409
    r = client.patch(f"{P}/users/{s1.id}/profile", json={"email": "admin@b.dev"}, headers=world.h)
    assert r.status_code == 409  # emails are unique platform-wide
    r = client.patch(f"{P}/users/{s1.id}/profile", json={"email": "not-an-email"}, headers=world.h)
    assert r.status_code == 422
    assert client.patch(f"{P}/users/{s1.id}/profile", json={}, headers=world.h).status_code == 422


def test_profile_correction_cross_institute_and_unauthorized(client, world, session, on):
    r = client.patch(f"{P}/users/{world.student_b.id}/profile", json={"full_name": "Hacked"}, headers=world.h)
    assert r.status_code == 404
    session.expire_all()
    assert session.get(models.User, world.student_b.id).full_name == "Test User"
    r = client.patch(f"{P}/users/{world.students[1].id}/profile", json={"full_name": "X"}, headers=world.ht)
    assert r.status_code == 403


def test_profile_correction_refuses_recruiter_accounts(client, world, make_user, on):
    rec = make_user("rec@a.dev", role=models.UserRole.recruiter, tenant=world.a)
    assert client.patch(f"{P}/users/{rec.id}/profile", json={"full_name": "R"}, headers=world.h).status_code == 403


def test_user_search_filters_by_text_and_status(client, world, on):
    r = client.get(f"{P}/users?q=student 2", headers=world.h)
    assert [u["email"] for u in r.json()] == ["s2@a.dev"]
    r = client.get(f"{P}/users?role=student&account_status=active", headers=world.h)
    assert r.headers["X-Total-Count"] == "3"
    assert all(u["email"].endswith("@a.dev") for u in client.get(f"{P}/users?q=dev", headers=world.h).json())
    # Additive q param on the existing list endpoint.
    assert [u["email"] for u in client.get("/admin/users?q=TEACHER", headers=world.h).json()] == ["teacher@a.dev"]


# --- CA-04.2 institute settings ---------------------------------------------------
def test_institute_profile_get_and_update(client, world, session, on):
    r = client.get(f"{P}/profile", headers=world.h)
    assert r.status_code == 200 and r.json()["name"] == "Institute A" and r.json()["slug"] == "inst-a"
    r = client.put(
        f"{P}/profile",
        json={"name": "Institute A College", "city": "Pune", "contact_email": "office@a.dev",
              "website": "https://a.dev", "default_program_years": 4, "established_year": 1990},
        headers=world.h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Institute A College" and r.json()["city"] == "Pune"
    session.expire_all()
    assert session.get(models.Tenant, world.a.id).name == "Institute A College"
    assert session.get(models.Tenant, world.a.id).slug == "inst-a"
    assert session.get(models.Tenant, world.b.id).name == "Institute B"
    assert _audit(session, "institute.profile_update")
    # Institute B sees only its own profile.
    assert client.get(f"{P}/profile", headers=world.hb).json()["city"] is None


def test_institute_profile_validation_and_slug_not_editable(client, world, on):
    assert client.put(f"{P}/profile", json={"website": "javascript:alert(1)"}, headers=world.h).status_code == 422
    assert client.put(f"{P}/profile", json={"slug": "evil"}, headers=world.h).status_code == 422
    assert client.put(f"{P}/profile", json={"default_program_years": 12}, headers=world.h).status_code == 422
    assert client.put(f"{P}/profile", json={"contact_phone": "<script>"}, headers=world.h).status_code == 422


# --- CA-04.3 status ---------------------------------------------------------------
def test_deactivation_revokes_sessions_when_flag_on(client, world, session, on):
    s1 = world.students[0]
    raw = issue_refresh_token(session, session.get(models.User, s1.id))
    old_header = world.hs
    assert client.get("/auth/me", headers=old_header).status_code == 200
    r = client.patch(f"/admin/users/{s1.id}/status", json={"is_active": False}, headers=world.h)
    assert r.status_code == 200
    session.expire_all()
    assert session.get(models.User, s1.id).token_version == 1
    assert all(t.revoked_at is not None for t in session.query(models.RefreshToken).filter_by(user_id=s1.id))
    client.cookies.clear()
    assert client.get("/auth/me", headers=old_header).status_code == 401
    client.cookies.set(REFRESH_COOKIE_NAME, raw)
    assert client.post("/auth/refresh").status_code == 401
    assert client.post("/auth/login", data={"username": "s1@a.dev", "password": "secret123"}).status_code == 401
    assert "session(s) revoked" in _audit(session, "user.status_change")[-1].summary
    # Reactivation restores login.
    assert client.patch(f"/admin/users/{s1.id}/status", json={"is_active": True}, headers=world.h).status_code == 200
    assert client.post("/auth/login", data={"username": "s1@a.dev", "password": "secret123"}).status_code == 200


def test_admin_can_disable_another_admin_but_not_self(client, world, make_user, token_header, session, on):
    second = make_user("admin2@a.dev", role=models.UserRole.admin, tenant=world.a)
    assert client.patch(f"/admin/users/{second.id}/status", json={"is_active": False}, headers=world.h).status_code == 200
    assert client.patch(f"/admin/users/{world.admin.id}/status", json={"is_active": False}, headers=world.h).status_code == 400
    assert client.patch(f"/admin/users/{world.admin.id}/role", json={"role": "teacher"}, headers=world.h).status_code == 400
    session.expire_all()
    assert session.get(models.User, world.admin.id).is_active


def test_guard_blocks_demoting_the_only_other_active_admin(client, world, make_user, token_header, on, session):
    other = make_user("admin2@a.dev", role=models.UserRole.admin, tenant=world.a)
    session.query(models.User).filter_by(id=world.admin.id).update({"is_active": False})
    session.commit()
    h_other = token_header("admin2@a.dev")
    # Inactive caller cannot act at all; the only active admin is "other".
    from app.services.institute_admin import guard_last_active_admin
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        guard_last_active_admin(session, world.a.id, session.get(models.User, other.id))
    assert exc.value.status_code == 409
    assert client.get("/auth/me", headers=h_other).status_code == 200


# --- CA-04.4 / 04.5 academic years and terms ---------------------------------------
def test_academic_year_create_validate_overlap_and_current(client, world, session, on):
    y1 = _year(client, world.h)
    assert y1["status"] == "planned" and y1["is_current"] is False
    r = client.post(f"{P}/academic-years", json={"name": "bad", "start_date": "2027-01-01", "end_date": "2026-01-01"}, headers=world.h)
    assert r.status_code == 422
    r = client.post(f"{P}/academic-years", json={"name": "2027-28", "start_date": "2027-06-01", "end_date": "2028-05-31"}, headers=world.h)
    assert r.status_code == 409 and "overlap" in r.json()["detail"]
    r = client.post(f"{P}/academic-years", json={"name": "2026-27", "start_date": "2030-07-01", "end_date": "2031-06-30"}, headers=world.h)
    assert r.status_code == 409
    y2 = _year(client, world.h, name="2027-28", start="2027-07-01", end="2028-06-30")
    assert client.post(f"{P}/academic-years/{y1['id']}/make-current", headers=world.h).json()["is_current"] is True
    assert client.post(f"{P}/academic-years/{y2['id']}/make-current", headers=world.h).json()["status"] == "active"
    years = {y["id"]: y for y in client.get(f"{P}/academic-years", headers=world.h).json()}
    assert years[y1["id"]]["is_current"] is False and years[y2["id"]]["is_current"] is True
    # Institute B has its own, independent calendar (same dates allowed there).
    assert client.post(f"{P}/academic-years", json={"name": "2026-27", "start_date": "2026-07-01", "end_date": "2027-06-30"}, headers=world.hb).status_code == 201
    assert len(client.get(f"{P}/academic-years", headers=world.hb).json()) == 1
    assert client.patch(f"{P}/academic-years/{y1['id']}", json={"name": "xx"}, headers=world.hb).status_code == 404


def test_terms_must_fit_year_and_not_overlap(client, world, on):
    y = _year(client, world.h)
    ok = client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Odd", "term_number": 1, "start_date": "2026-07-01", "end_date": "2026-12-15"}, headers=world.h)
    assert ok.status_code == 201
    out = client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Late", "term_number": 2, "start_date": "2027-01-01", "end_date": "2027-08-01"}, headers=world.h)
    assert out.status_code == 422
    clash = client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Even", "term_number": 2, "start_date": "2026-12-01", "end_date": "2027-05-01"}, headers=world.h)
    assert clash.status_code == 409
    dup = client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Other", "term_number": 1, "start_date": "2027-01-01", "end_date": "2027-05-01"}, headers=world.h)
    assert dup.status_code == 409
    assert client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Even", "term_number": 2, "start_date": "2027-01-01", "end_date": "2027-05-31"}, headers=world.h).status_code == 201
    # Shrinking the year so a term falls outside is refused.
    assert client.patch(f"{P}/academic-years/{y['id']}", json={"end_date": "2027-03-01"}, headers=world.h).status_code == 409
    # Another institute's year cannot take terms.
    assert client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Hack", "term_number": 3, "start_date": "2027-06-01", "end_date": "2027-06-20"}, headers=world.hb).status_code == 404
    # A year with terms cannot be deleted.
    assert client.delete(f"{P}/academic-years/{y['id']}", headers=world.h).status_code == 409


# --- CA-04.6 batches -----------------------------------------------------------------
def test_batches_create_duplicate_and_cross_institute(client, world, on):
    b = _batch(client, world.h, world.dept.id, program="B.Tech", program_years=4)
    assert b["expected_graduation_year"] == 2030 and b["department_code"] == "CSE"
    r = client.post(f"{P}/batches", json={"department_id": world.dept.id, "name": "Other name", "program": "B.Tech", "admission_year": 2026, "program_years": 4}, headers=world.h)
    assert r.status_code == 409
    r = client.post(f"{P}/batches", json={"department_id": world.dept.id, "name": "CSE 2026-30", "admission_year": 2027, "program_years": 4}, headers=world.h)
    assert r.status_code == 409
    r = client.post(f"{P}/batches", json={"department_id": world.dept_b.id, "name": "Steal", "admission_year": 2026, "program_years": 4}, headers=world.h)
    assert r.status_code == 404
    assert client.get(f"{P}/batches", headers=world.hb).json() == []
    assert client.delete(f"{P}/batches/{b['id']}", headers=world.hb).status_code == 404
    assert client.delete(f"{P}/batches/{b['id']}", headers=world.h).status_code == 204


# --- CA-04.7 departments ---------------------------------------------------------------
def test_department_edit_archive_and_safe_delete(client, world, session, on):
    r = client.patch(f"{P}/departments/{world.dept.id}", json={"name": "Computer Science & Engg"}, headers=world.h)
    assert r.status_code == 200 and r.json()["name"] == "Computer Science & Engg"
    # Duplicate code within the institute.
    other = client.post("/admin/departments", json={"name": "Electronics", "code": "ECE"}, headers=world.h).json()
    assert client.patch(f"{P}/departments/{other['id']}", json={"code": "CSE"}, headers=world.h).status_code == 409
    # Same code in another institute is fine.
    assert client.patch(f"{P}/departments/{world.dept_b.id}", json={"code": "CSE"}, headers=world.hb).status_code == 200
    # A department with sections/subjects cannot be deleted (would cascade into history).
    r = client.delete(f"{P}/departments/{world.dept.id}", headers=world.h)
    assert r.status_code == 409 and "Archive" in r.json()["detail"]
    assert session.query(models.Section).filter_by(department_id=world.dept.id).count() == 2
    # Archive: no new sections, subjects or batches.
    assert client.post(f"{P}/departments/{world.dept.id}/archive", headers=world.h).json()["archived_at"]
    assert client.post(f"/admin/departments/{world.dept.id}/sections", json={"name": "Z"}, headers=world.h).status_code == 409
    assert client.post(f"{P}/subjects", json={"department_id": world.dept.id, "name": "N", "code": "N1", "credits": 3, "semester": 1}, headers=world.h).status_code == 409
    assert client.post("/academics/subjects", json={"department_id": world.dept.id, "name": "N", "code": "N1", "credits": 3, "semester": 1}, headers=world.ht).status_code == 409
    assert client.post(f"{P}/batches", json={"department_id": world.dept.id, "name": "Late", "admission_year": 2026, "program_years": 4}, headers=world.h).status_code == 409
    assert client.post(f"{P}/departments/{world.dept.id}/restore", headers=world.h).json()["archived_at"] is None
    # An unused department can be deleted.
    assert client.delete(f"{P}/departments/{other['id']}", headers=world.h).status_code == 204
    assert client.delete(f"{P}/departments/{world.dept.id}", headers=world.hb).status_code == 404
    assert {a.action for a in session.query(models.AuditLog)} >= {"department.update", "department.archive", "department.restore", "department.delete"}


def test_duplicate_department_prevented_by_existing_create(client, world, on):
    assert client.post("/admin/departments", json={"name": "Computer Science", "code": "CS2"}, headers=world.h).status_code == 409


# --- CA-04.8 sections ----------------------------------------------------------------------
def test_section_link_archive_and_delete_rules(client, world, session, on):
    y = _year(client, world.h)
    b = _batch(client, world.h, world.dept.id)
    r = client.patch(f"{P}/sections/{world.sec.id}", json={"batch_id": b["id"], "academic_year_id": y["id"], "name": "A1"}, headers=world.h)
    assert r.status_code == 200 and r.json()["batch_id"] == b["id"] and r.json()["name"] == "A1"
    # Batch of another department / institute is rejected.
    other_dept = client.post("/admin/departments", json={"name": "Civil", "code": "CE"}, headers=world.h).json()
    other_b = _batch(client, world.h, other_dept["id"], name="CE 2026")
    assert client.patch(f"{P}/sections/{world.sec.id}", json={"batch_id": other_b["id"]}, headers=world.h).status_code == 422
    assert client.patch(f"{P}/sections/{world.sec_b.id}", json={"name": "Q"}, headers=world.h).status_code == 404
    hb_year = client.post(f"{P}/academic-years", json={"name": "B1", "start_date": "2026-07-01", "end_date": "2027-06-30"}, headers=world.hb).json()
    assert client.patch(f"{P}/sections/{world.sec.id}", json={"academic_year_id": hb_year["id"]}, headers=world.h).status_code == 404
    # A section with active students cannot be archived; a section with history cannot be deleted.
    session.query(models.User).filter_by(id=world.students[0].id).update({"section_id": world.sec.id})
    session.add(models.AttendanceRecord(tenant_id=world.a.id, student_id=world.students[0].id, section_id=world.sec2.id, date=date(2026, 8, 1), status=models.AttendanceStatus.present))
    session.commit()
    assert client.post(f"{P}/sections/{world.sec.id}/archive", headers=world.h).status_code == 409
    r = client.delete(f"{P}/sections/{world.sec2.id}", headers=world.h)
    assert r.status_code == 409 and "attendance records" in r.json()["detail"]
    assert session.query(models.AttendanceRecord).count() == 1
    assert client.post(f"{P}/sections/{world.sec2.id}/archive", headers=world.h).json()["archived_at"]
    assert client.post(f"{P}/sections/{world.sec2.id}/restore", headers=world.h).json()["archived_at"] is None


# --- CA-04.9 subjects -------------------------------------------------------------------------
def test_subject_admin_crud_and_historical_grade_protection(client, world, session, on):
    r = client.post(f"{P}/subjects", json={"department_id": world.dept.id, "name": "OS", "code": "CS502", "credits": 4, "semester": 5}, headers=world.h)
    assert r.status_code == 201
    assert client.post(f"{P}/subjects", json={"department_id": world.dept.id, "name": "OS2", "code": "CS502", "credits": 4, "semester": 5}, headers=world.h).status_code == 409
    assert client.post(f"{P}/subjects", json={"department_id": world.dept_b.id, "name": "x", "code": "Z1", "credits": 1, "semester": 1}, headers=world.h).status_code == 404
    session.add(models.Result(student_id=world.students[0].id, tenant_id=world.a.id, subject_id=world.subj.id, marks_obtained=80, max_marks=100, grade_point=9.0))
    session.commit()
    # Name edits are fine; credits/semester are locked once results exist.
    assert client.patch(f"{P}/subjects/{world.subj.id}", json={"name": "Database Systems"}, headers=world.h).status_code == 200
    r = client.patch(f"{P}/subjects/{world.subj.id}", json={"credits": 2}, headers=world.h)
    assert r.status_code == 409
    assert client.delete(f"{P}/subjects/{world.subj.id}", headers=world.h).status_code == 409
    assert client.post(f"{P}/subjects/{world.subj.id}/archive", headers=world.h).json()["result_count"] == 1
    session.expire_all()
    res = session.query(models.Result).one()
    assert res.grade_point == 9.0 and res.marks_obtained == 80
    # A subject without results may change credits and be deleted.
    new_id = client.get(f"{P}/subjects?q=CS502", headers=world.h).json()[0]["id"]
    assert client.patch(f"{P}/subjects/{new_id}", json={"credits": 3}, headers=world.h).json()["credits"] == 3
    assert client.delete(f"{P}/subjects/{new_id}", headers=world.h).status_code == 204
    assert client.patch(f"{P}/subjects/{world.subj_b.id}", json={"name": "x"}, headers=world.h).status_code == 404


# --- CA-04.10 / 04.11 faculty mappings --------------------------------------------------------
def test_faculty_subject_and_section_mapping(client, world, session, on):
    r = client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.teacher.id, "subject_id": world.subj.id, "section_id": world.sec.id}, headers=world.h)
    assert r.status_code == 201, r.text
    assert r.json()["subject_code"] == "CS501" and r.json()["section_name"] == "A"
    dup = client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.teacher.id, "subject_id": world.subj.id, "section_id": world.sec.id}, headers=world.h)
    assert dup.status_code == 409
    # Same subject without a section is a different (allowed) scope.
    assert client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.teacher.id, "subject_id": world.subj.id}, headers=world.h).status_code == 201
    # Invalid teacher (a student), cross-institute teacher/subject/section.
    assert client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.students[0].id, "subject_id": world.subj.id}, headers=world.h).status_code == 404
    assert client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.teacher_b.id, "subject_id": world.subj.id}, headers=world.h).status_code == 404
    assert client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.teacher.id, "subject_id": world.subj_b.id}, headers=world.h).status_code == 404
    assert client.post(f"{P}/faculty/section-assignments", json={"teacher_id": world.teacher.id, "section_id": world.sec_b.id}, headers=world.h).status_code == 404
    # Section mapping + class teacher uniqueness.
    r = client.post(f"{P}/faculty/section-assignments", json={"teacher_id": world.teacher.id, "section_id": world.sec.id, "is_class_teacher": True}, headers=world.h)
    assert r.status_code == 201
    assert client.post(f"{P}/faculty/section-assignments", json={"teacher_id": world.teacher.id, "section_id": world.sec.id}, headers=world.h).status_code == 409
    t2 = models.User(email="t2@a.dev", full_name="T2", hashed_password="x", role=models.UserRole.teacher, tenant_id=world.a.id)
    session.add(t2)
    session.commit()
    assert client.post(f"{P}/faculty/section-assignments", json={"teacher_id": t2.id, "section_id": world.sec.id, "is_class_teacher": True}, headers=world.h).status_code == 409
    assert client.post(f"{P}/faculty/section-assignments", json={"teacher_id": t2.id, "section_id": world.sec.id}, headers=world.h).status_code == 201
    # Inactive teacher cannot be newly assigned.
    session.query(models.User).filter_by(id=t2.id).update({"is_active": False})
    session.commit()
    assert client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": t2.id, "subject_id": world.subj.id}, headers=world.h).status_code == 409
    # The teacher sees exactly their own mappings; B sees none of A's.
    mine = client.get(f"{P}/faculty/me", headers=world.ht).json()
    assert len(mine["subjects"]) == 2 and len(mine["sections"]) == 1 and mine["sections"][0]["is_class_teacher"]
    assert client.get(f"{P}/faculty/subject-assignments", headers=world.hb).json() == []
    assert client.get(f"{P}/faculty/me", headers=world.hs).status_code == 403
    # CA-05 helper.
    from app.services.institute_admin import assigned_section_ids, assigned_subject_ids
    teacher = session.get(models.User, world.teacher.id)
    assert assigned_section_ids(session, teacher) == {world.sec.id}
    assert assigned_subject_ids(session, teacher) == {world.subj.id}
    # A section/subject with mappings cannot be deleted.
    assert client.delete(f"{P}/subjects/{world.subj.id}", headers=world.h).status_code == 409
    sid = mine["sections"][0]["id"]
    assert client.delete(f"{P}/faculty/section-assignments/{sid}", headers=world.hb).status_code == 404
    assert client.delete(f"{P}/faculty/section-assignments/{sid}", headers=world.h).status_code == 204


# --- CA-04.12 enrolment and promotion -------------------------------------------------------------
def test_enrollment_rules(client, world, session, on):
    y1 = _year(client, world.h)
    b = _batch(client, world.h, world.dept.id)
    body = {"batch_id": b["id"], "academic_year_id": y1["id"], "section_id": world.sec.id, "year_of_study": 1}
    # Cross-institute student -> ineligible, nothing written (all-or-nothing).
    r = client.post(f"{P}/enrollments", json={**body, "student_ids": [world.students[0].id, world.student_b.id]}, headers=world.h)
    assert r.status_code == 409
    assert r.json()["detail"]["ineligible"][0]["reason"] == "Student not found"
    assert session.query(models.StudentEnrollment).count() == 0
    # Dry run previews without writing.
    r = client.post(f"{P}/enrollments", json={**body, "student_ids": [world.students[0].id, world.teacher.id], "dry_run": True}, headers=world.h)
    assert r.status_code == 200 and len(r.json()["eligible"]) == 1 and len(r.json()["ineligible"]) == 1
    assert session.query(models.StudentEnrollment).count() == 0
    # Section of another department is rejected.
    other = client.post("/admin/departments", json={"name": "Civil", "code": "CE"}, headers=world.h).json()
    sec_ce = client.post(f"/admin/departments/{other['id']}/sections", json={"name": "C"}, headers=world.h).json()
    assert client.post(f"{P}/enrollments", json={**body, "section_id": sec_ce["id"], "student_ids": [world.students[0].id]}, headers=world.h).status_code == 422
    assert client.post(f"{P}/enrollments", json={**body, "year_of_study": 3, "student_ids": [world.students[0].id]}, headers=world.h).status_code == 422
    r = client.post(f"{P}/enrollments", json={**body, "student_ids": [s.id for s in world.students]}, headers=world.h)
    assert r.status_code == 200 and r.json()["processed_count"] == 3
    session.expire_all()
    assert session.get(models.User, world.students[0].id).section_id == world.sec.id
    # Duplicate enrolment is refused.
    r = client.post(f"{P}/enrollments", json={**body, "student_ids": [world.students[0].id]}, headers=world.h)
    assert r.status_code == 409 and r.json()["detail"]["ineligible"][0]["reason"] == "Already has an active enrolment"
    assert {a.action for a in session.query(models.AuditLog)} >= {"student.enroll"}


def test_promotion_preserves_history_and_prevents_duplicates(client, world, session, on):
    y1, y2, b = _setup_progression(client, world)
    s1 = world.students[0]
    session.add_all([
        models.Result(student_id=s1.id, tenant_id=world.a.id, subject_id=world.subj.id, marks_obtained=72, max_marks=100, grade_point=8.0),
        models.AttendanceRecord(tenant_id=world.a.id, student_id=s1.id, section_id=world.sec.id, date=date(2026, 9, 1), status=models.AttendanceStatus.present),
    ])
    session.commit()
    before = (session.query(models.Result).count(), session.query(models.AttendanceRecord).count())
    body = {"batch_id": b["id"], "from_academic_year_id": y1["id"], "to_academic_year_id": y2["id"], "to_section_id": world.sec2.id}
    preview = client.post(f"{P}/promotions", json={**body, "dry_run": True}, headers=world.h).json()
    assert len(preview["eligible"]) == 3 and preview["eligible"][0]["to_year_of_study"] == 2
    assert session.query(models.StudentEnrollment).count() == 3
    r = client.post(f"{P}/promotions", json=body, headers=world.h)
    assert r.status_code == 200, r.text
    assert r.json()["processed_count"] == 3 and r.json()["run_id"]
    session.expire_all()
    hist = session.query(models.StudentEnrollment).filter_by(student_id=s1.id).order_by(models.StudentEnrollment.id).all()
    assert [(e.status, e.year_of_study, e.academic_year_id) for e in hist] == [("promoted", 1, y1["id"]), ("active", 2, y2["id"])]
    assert hist[0].closed_by_run_id == hist[1].created_by_run_id == r.json()["run_id"]
    assert hist[0].section_id == world.sec.id and hist[1].section_id == world.sec2.id
    assert session.get(models.User, s1.id).section_id == world.sec2.id
    # Grades and attendance untouched.
    assert (session.query(models.Result).count(), session.query(models.AttendanceRecord).count()) == before
    att = session.query(models.AttendanceRecord).one()
    assert att.section_id == world.sec.id
    # Repeating the promotion is refused (no duplicate/partial promotion).
    again = client.post(f"{P}/promotions", json=body, headers=world.h)
    assert again.status_code == 409
    assert session.query(models.StudentEnrollment).count() == 6
    hist_api = client.get(f"{P}/students/{s1.id}/enrollments", headers=world.h).json()
    assert [h["status"] for h in hist_api] == ["promoted", "active"]
    assert client.get(f"{P}/students/{s1.id}/enrollments", headers=world.hb).status_code == 404
    runs = client.get(f"{P}/progression-runs", headers=world.h).json()
    assert runs[0]["kind"] == "promotion" and runs[0]["student_count"] == 3


def test_bulk_promotion_is_all_or_nothing(client, world, session, on):
    y1, y2, b = _setup_progression(client, world)
    session.query(models.User).filter_by(id=world.students[2].id).update({"is_active": False})
    session.commit()
    body = {"batch_id": b["id"], "from_academic_year_id": y1["id"], "to_academic_year_id": y2["id"]}
    r = client.post(f"{P}/promotions", json=body, headers=world.h)
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["ineligible"] == [{"student_id": world.students[2].id, "full_name": "Student 3", "reason": "Account is inactive", "from_year_of_study": 1, "to_year_of_study": None}]
    session.expire_all()
    assert session.query(models.StudentEnrollment).filter_by(status="active").count() == 3
    assert session.query(models.StudentEnrollment).count() == 3
    assert session.query(models.StudentProgressionRun).count() == 0
    # Explicit selection of the eligible students succeeds.
    r = client.post(f"{P}/promotions", json={**body, "student_ids": [world.students[0].id, world.students[1].id]}, headers=world.h)
    assert r.status_code == 200 and r.json()["processed_count"] == 2


def test_invalid_promotions_rejected(client, world, session, on):
    y1, y2, b = _setup_progression(client, world)
    base = {"batch_id": b["id"], "from_academic_year_id": y1["id"]}
    # Backwards in time.
    assert client.post(f"{P}/promotions", json={**{"batch_id": b["id"], "from_academic_year_id": y2["id"]}, "to_academic_year_id": y1["id"]}, headers=world.h).status_code == 422
    # Same year without terms.
    assert client.post(f"{P}/promotions", json={**base, "to_academic_year_id": y1["id"]}, headers=world.h).status_code == 422
    # Cross-institute ids.
    yb = client.post(f"{P}/academic-years", json={"name": "BY", "start_date": "2027-07-01", "end_date": "2028-06-30"}, headers=world.hb).json()
    assert client.post(f"{P}/promotions", json={**base, "to_academic_year_id": yb["id"]}, headers=world.h).status_code == 404
    assert client.post(f"{P}/promotions", json={**base, "to_academic_year_id": y2["id"], "to_section_id": world.sec_b.id}, headers=world.h).status_code == 404
    assert client.post(f"{P}/promotions", json={**base, "to_academic_year_id": y2["id"]}, headers=world.hb).status_code == 404
    # Final-year students must graduate, not be promoted.
    assert client.post(f"{P}/promotions", json={**base, "to_academic_year_id": y2["id"]}, headers=world.h).status_code == 200
    y3 = _year(client, world.h, name="2028-29", start="2028-07-01", end="2029-06-30")
    r = client.post(f"{P}/promotions", json={"batch_id": b["id"], "from_academic_year_id": y2["id"], "to_academic_year_id": y3["id"]}, headers=world.h)
    assert r.status_code == 409 and "graduate instead" in r.json()["detail"]["ineligible"][0]["reason"]
    # Closed target year.
    client.patch(f"{P}/academic-years/{y3['id']}", json={"status": "closed"}, headers=world.h)
    assert client.post(f"{P}/promotions", json={"batch_id": b["id"], "from_academic_year_id": y2["id"], "to_academic_year_id": y3["id"], "year_increment": 0}, headers=world.h).status_code == 409


def test_term_to_term_promotion_within_one_year(client, world, session, on):
    y = _year(client, world.h)
    t1 = client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Odd", "term_number": 1, "start_date": "2026-07-01", "end_date": "2026-12-15"}, headers=world.h).json()
    t2 = client.post(f"{P}/academic-terms", json={"academic_year_id": y["id"], "name": "Even", "term_number": 2, "start_date": "2027-01-01", "end_date": "2027-05-31"}, headers=world.h).json()
    b = _batch(client, world.h, world.dept.id)
    client.post(f"{P}/enrollments", json={"batch_id": b["id"], "academic_year_id": y["id"], "academic_term_id": t1["id"], "year_of_study": 1, "semester_number": 1, "student_ids": [world.students[0].id]}, headers=world.h)
    r = client.post(f"{P}/promotions", json={"batch_id": b["id"], "from_academic_year_id": y["id"], "from_academic_term_id": t1["id"], "to_academic_year_id": y["id"], "to_academic_term_id": t2["id"], "year_increment": 0, "to_semester_number": 2}, headers=world.h)
    assert r.status_code == 200, r.text
    session.expire_all()
    active = session.query(models.StudentEnrollment).filter_by(status="active").one()
    assert (active.academic_term_id, active.year_of_study, active.semester_number) == (t2["id"], 1, 2)


# --- CA-04.13 graduation ------------------------------------------------------------------------------
def test_graduation_eligibility_history_and_access(client, world, session, on):
    y1, y2, b = _setup_progression(client, world)
    s1 = world.students[0]
    # Not final year yet.
    r = client.post(f"{P}/graduations", json={"batch_id": b["id"], "academic_year_id": y1["id"], "graduation_date": "2027-06-30"}, headers=world.h)
    assert r.status_code == 409 and "Not in the final year" in r.json()["detail"]["ineligible"][0]["reason"]
    assert client.post(f"{P}/promotions", json={"batch_id": b["id"], "from_academic_year_id": y1["id"], "to_academic_year_id": y2["id"]}, headers=world.h).status_code == 200
    session.add(models.Result(student_id=s1.id, tenant_id=world.a.id, subject_id=world.subj.id, marks_obtained=91, max_marks=100, grade_point=10.0))
    session.commit()
    assert client.post(f"{P}/graduations", json={"batch_id": b["id"], "academic_year_id": y2["id"], "graduation_date": "2020-01-01"}, headers=world.h).status_code == 422
    assert client.post(f"{P}/graduations", json={"batch_id": b["id"], "academic_year_id": y2["id"], "graduation_date": "2030-01-01"}, headers=world.h).status_code == 422
    r = client.post(f"{P}/graduations", json={"batch_id": b["id"], "academic_year_id": y2["id"], "graduation_date": "2028-06-15", "note": "Degree awarded"}, headers=world.h)
    assert r.status_code == 200 and r.json()["processed_count"] == 3
    session.expire_all()
    rows = session.query(models.StudentEnrollment).filter_by(student_id=s1.id).order_by(models.StudentEnrollment.id).all()
    assert [r_.status for r_ in rows] == ["promoted", "graduated"]
    assert rows[1].graduated_on == date(2028, 6, 15) and rows[1].completion_note == "Degree awarded"
    assert session.get(models.Batch, b["id"]).status == "graduated"
    # Access and academic records are preserved.
    u = session.get(models.User, s1.id)
    assert u.is_active and u.section_id == world.sec.id
    assert client.post("/auth/login", data={"username": "s1@a.dev", "password": "secret123"}).status_code == 200
    assert session.query(models.Result).filter_by(student_id=s1.id).count() == 1
    # Graduating again is impossible (no active enrolment, batch graduated).
    assert client.post(f"{P}/graduations", json={"batch_id": b["id"], "academic_year_id": y2["id"], "graduation_date": "2028-06-15"}, headers=world.h).status_code == 409
    assert client.post(f"{P}/graduations", json={"batch_id": b["id"], "academic_year_id": y2["id"], "graduation_date": "2028-06-15"}, headers=world.ht).status_code == 403
    assert _audit(session, "student.graduation")
    students = client.get(f"{P}/students?enrollment_status=graduated", headers=world.h).json()
    assert len(students) == 3 and students[0]["enrollment"]["status"] == "graduated"


# --- CA-04.14 reports ------------------------------------------------------------------------------------
def test_reports_counts_and_institute_filtering(client, world, session, on):
    y1, y2, b = _setup_progression(client, world)
    client.post(f"{P}/faculty/section-assignments", json={"teacher_id": world.teacher.id, "section_id": world.sec.id, "is_class_teacher": True}, headers=world.h)
    client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.teacher.id, "subject_id": world.subj.id}, headers=world.h)
    rep = client.get(f"{P}/reports/overview", headers=world.h).json()
    assert rep["students"]["total"] == 3 and rep["students"]["currently_enrolled"] == 3
    assert rep["staff"]["admin"] == 1 and rep["staff"]["teacher"] == 1
    [cse] = rep["departments"]
    assert (cse["code"], cse["sections"], cse["subjects"], cse["batches"], cse["students"], cse["teachers_assigned"]) == ("CSE", 2, 1, 1, 3, 1)
    assert rep["batches"][0]["active_students"] == 3
    sec_a = next(s for s in rep["sections"] if s["id"] == world.sec.id)
    assert sec_a["students"] == 3 and sec_a["class_teacher"] == "Teacher A"
    assert {y["name"]: y["active_enrollments"] for y in rep["academic_years"]} == {"2026-27": 3, "2027-28": 0}
    assert rep["faculty"][0]["subjects"] == 1 and rep["faculty"][0]["class_teacher_of"] == 1
    rep_b = client.get(f"{P}/reports/overview", headers=world.hb).json()
    assert rep_b["students"]["total"] == 1 and [d["code"] for d in rep_b["departments"]] == ["ME"]
    assert rep_b["batches"] == [] and rep_b["academic_years"] == []


# --- CA-04.15 exports --------------------------------------------------------------------------------------
def _csv_rows(resp):
    text = resp.content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


def test_csv_export_scoping_privacy_and_formula_guard(client, world, session, on):
    _setup_progression(client, world)
    session.query(models.User).filter_by(id=world.students[0].id).update({"full_name": "=HYPERLINK(\"x\")"})
    session.commit()
    r = client.get(f"{P}/exports/students", headers=world.h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    rows = _csv_rows(r)
    assert "Email" not in rows[0] and len(rows) == 4
    names = {row[1] for row in rows[1:]}
    assert "'=HYPERLINK(\"x\")" in names
    assert all("@b.dev" not in ",".join(row) for row in rows)
    assert b"$2b$" not in r.content and b"hashed" not in r.content
    with_email = _csv_rows(client.get(f"{P}/exports/students?include_email=true", headers=world.h))
    assert "Email" in with_email[0] and any("s2@a.dev" in row for row in with_email)
    actions = [a.summary for a in _audit(session, "institute.export")]
    assert any("include_email" in s for s in actions)
    # Filters validated against the institute.
    assert client.get(f"{P}/exports/students?department_id={world.dept_b.id}", headers=world.h).status_code == 404
    assert client.get(f"{P}/exports/unknown", headers=world.h).status_code == 404
    assert client.get(f"{P}/exports/students?format=pdf", headers=world.h).status_code == 422
    filtered = _csv_rows(client.get(f"{P}/exports/students?section_id={world.sec2.id}", headers=world.h))
    assert len(filtered) == 1  # header only
    b_rows = _csv_rows(client.get(f"{P}/exports/students", headers=world.hb))
    assert len(b_rows) == 2


@pytest.mark.parametrize("kind", ["students", "staff", "structure", "subjects", "faculty", "enrollments"])
def test_xlsx_export_is_a_valid_workbook(client, world, on, kind):
    _setup_progression(client, world)
    client.post(f"{P}/faculty/subject-assignments", json={"teacher_id": world.teacher.id, "subject_id": world.subj.id}, headers=world.h)
    r = client.get(f"{P}/exports/{kind}?format=xlsx", headers=world.h)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"} <= set(zf.namelist())
    sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    rows = sheet.findall(".//m:row", ns)
    assert len(rows) >= 2
    texts = [t.text for t in sheet.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")]
    assert not any(t and "@b.dev" in t for t in texts)


def test_export_row_limit(client, world, on, monkeypatch):
    from app.services import institute_admin as svc
    monkeypatch.setattr(svc, "MAX_EXPORT_ROWS", 2)
    r = client.get(f"{P}/exports/students", headers=world.h)
    assert r.status_code == 422 and "Narrow" in r.json()["detail"]


def test_dependents_scan_finds_legacy_cascade_children(session, world):
    from app.services.institute_admin import dependents
    found = dependents(session, "departments", world.dept.id)
    assert found.get("sections") == 2 and found.get("subjects") == 1
    assert dependents(session, "departments", 999999) == {}
