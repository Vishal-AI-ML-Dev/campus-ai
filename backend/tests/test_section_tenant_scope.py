"""CA-01: app-layer tenant check for caller-supplied section ids (get_scoped_section).

The SQLite test DB has no Row-Level Security, so before CA-01 a section id from
another institute passed a plain ``db.get(Section, id)`` on these legacy routes
(e.g. ``POST /assignments`` with CA-05 off - KNOWN_ISSUES S8). These tests prove
the application-layer check on its own; the real-Postgres versions (RLS + this
check, as the restricted ``app_user``) live in
``tests_pg_api/test_cross_tenant_sections.py``.

Every case pairs the cross-tenant request with an own-tenant control of the same
shape, so a 404 cannot come from a broken request, and asserts that nothing was
written against the other institute's section.
"""

import pytest

from app import models
from app.core.security import get_scoped_section

SECTION_404 = "Section not found"


@pytest.fixture
def two_institutes(session, make_tenant, make_user):
    a = make_tenant(slug="ca01-sec-a", name="CA-01 Section Scope A")
    b = make_tenant(slug="ca01-sec-b", name="CA-01 Section Scope B")
    sections = {}
    for t in (a, b):
        dept = models.Department(tenant_id=t.id, name=f"Dept {t.slug}", code="CSE")
        session.add(dept)
        session.flush()
        sec = models.Section(tenant_id=t.id, name="A", year=1, department_id=dept.id)
        session.add(sec)
        session.commit()
        sections[t.slug] = sec.id
    make_user("sec.teacher.a@test.dev", role=models.UserRole.teacher, tenant=a)
    make_user("sec.tpo.a@test.dev", role=models.UserRole.tpo, tenant=a)
    make_user("sec.admin.a@test.dev", role=models.UserRole.admin, tenant=a)
    student = make_user("sec.student.a@test.dev", role=models.UserRole.student, tenant=a)
    student_b = make_user("sec.student.b@test.dev", role=models.UserRole.student, tenant=b)
    return {
        "a": a, "b": b, "sec_a": sections[a.slug], "sec_b": sections[b.slug],
        "student": student, "student_b": student_b,
    }


def _section_404(r):
    return r.status_code == 404 and r.json().get("detail") == SECTION_404


def _rows_for_section(session, model, section_id):
    session.expire_all()
    return session.query(model).filter(model.section_id == section_id).count()


def test_helper_returns_only_own_tenant_sections(session, two_institutes):
    w = two_institutes
    assert get_scoped_section(session, w["sec_a"], w["a"].id).id == w["sec_a"]
    assert get_scoped_section(session, w["sec_b"], w["a"].id) is None
    assert get_scoped_section(session, w["sec_a"], w["b"].id) is None
    assert get_scoped_section(session, 999_999, w["a"].id) is None
    assert get_scoped_section(session, None, w["a"].id) is None


@pytest.mark.parametrize(
    "path, body, model",
    [
        ("/materials", {"title": "m", "content": "x"}, models.Material),
        ("/doubts", {"title": "d", "body": "x"}, models.Doubt),
        ("/assignments", {"title": "a", "due_date": "2030-01-01T00:00:00Z"}, models.Assignment),
    ],
)
def test_create_routes_reject_other_tenant_section(
    client, session, token_header, two_institutes, path, body, model
):
    w = two_institutes
    teacher = token_header("sec.teacher.a@test.dev")
    foreign = client.post(path, json={**body, "section_id": w["sec_b"]}, headers=teacher)
    assert _section_404(foreign), (path, foreign.text)
    assert _rows_for_section(session, model, w["sec_b"]) == 0
    own = client.post(path, json={**body, "section_id": w["sec_a"]}, headers=teacher)
    assert own.status_code == 201, (path, own.text)
    assert _rows_for_section(session, model, w["sec_a"]) == 1


def test_roster_filters_reject_other_tenant_section(client, token_header, two_institutes):
    w = two_institutes
    for email in ("sec.teacher.a@test.dev", "sec.tpo.a@test.dev"):
        hdr = token_header(email)
        r = client.get("/people/students", params={"section_id": w["sec_b"]}, headers=hdr)
        assert _section_404(r), (email, r.text)
    teacher = token_header("sec.teacher.a@test.dev")
    r = client.get("/face/enrollments", params={"section_id": w["sec_b"]}, headers=teacher)
    assert _section_404(r), r.text
    ok = client.get("/face/enrollments", params={"section_id": w["sec_a"]}, headers=teacher)
    assert ok.status_code == 200, ok.text


def test_attendance_routes_reject_other_tenant_section(
    client, session, token_header, two_institutes
):
    w = two_institutes
    teacher = token_header("sec.teacher.a@test.dev")

    assert _section_404(client.get(f"/attendance/section/{w['sec_b']}", headers=teacher))
    assert client.get(f"/attendance/section/{w['sec_a']}", headers=teacher).status_code == 200

    # Marking attendance in B's section (even for B's own student) is refused
    # before anything is written.
    foreign = client.post(
        "/attendance/mark",
        json={"section_id": w["sec_b"], "date": "2030-01-02",
              "records": [{"student_id": w["student_b"].id, "status": "present"}]},
        headers=teacher,
    )
    assert _section_404(foreign), foreign.text
    session.expire_all()
    assert session.query(models.AttendanceRecord).count() == 0

    # Class-photo matching: refused at the section check, before the image is
    # validated or anything reaches the AI worker.
    photo = client.post(
        "/attendance/photo",
        json={"section_id": w["sec_b"], "image_base64": "aGVsbG8="},
        headers=teacher,
    )
    assert _section_404(photo), photo.text
    own_photo = client.post(
        "/attendance/photo",
        json={"section_id": w["sec_a"], "image_base64": "aGVsbG8="},
        headers=teacher,
    )
    assert not _section_404(own_photo), own_photo.text


def test_admin_cannot_assign_user_to_other_tenant_section(
    client, session, token_header, two_institutes
):
    w = two_institutes
    admin = token_header("sec.admin.a@test.dev")
    sid = w["student"].id
    foreign = client.patch(f"/admin/users/{sid}/section", json={"section_id": w["sec_b"]}, headers=admin)
    assert _section_404(foreign), foreign.text
    session.expire_all()
    assert session.get(models.User, sid).section_id is None
    own = client.patch(f"/admin/users/{sid}/section", json={"section_id": w["sec_a"]}, headers=admin)
    assert own.status_code == 200, own.text
    session.expire_all()
    assert session.get(models.User, sid).section_id == w["sec_a"]
