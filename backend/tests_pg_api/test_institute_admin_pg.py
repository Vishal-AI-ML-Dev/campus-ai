"""CA-04 Institute Administration on real Postgres (FORCE RLS, NOBYPASSRLS role).

Mirrors the key tests/test_institute_admin.py guarantees against the real
database: every CA-04 row carries the caller's tenant and is invisible under
another institute's GUC; another institute's ids are 404; promotion keeps the
history and refuses duplicates; deactivation (tenant row lock as app_user)
ends sessions; exports are scoped. The ``campus`` fixture's tenant-cascade
cleanup also proves that the new NO ACTION keys never block deleting a whole
synthetic institute. All data is synthetic.
"""

from __future__ import annotations

import csv
import io

import pytest

from flowkit import _d

P = "/v1/institute-admin"
NEW_TABLES = (
    "institute_profiles", "academic_years", "academic_terms", "batches",
    "faculty_subject_assignments", "faculty_section_assignments",
    "student_progression_runs", "student_enrollments",
)


@pytest.fixture
def on(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "INSTITUTE_ADMIN_ENABLED", True)


def _ok(r, code=200):
    assert r.status_code == code, _d(r)
    return r.json()


def _structure(t):
    """Two years, one 2-year batch, both students enrolled in year 1."""
    adm = t.admin
    y1 = _ok(adm.post(f"{P}/academic-years", json={"name": "2026-27", "start_date": "2026-07-01", "end_date": "2027-06-30"}), 201)
    y2 = _ok(adm.post(f"{P}/academic-years", json={"name": "2027-28", "start_date": "2027-07-01", "end_date": "2028-06-30"}), 201)
    b = _ok(adm.post(f"{P}/batches", json={"department_id": t.dept, "name": f"Batch {t.key}", "admission_year": 2026, "program_years": 2}), 201)
    res = _ok(adm.post(f"{P}/enrollments", json={
        "batch_id": b["id"], "academic_year_id": y1["id"], "section_id": t.section,
        "year_of_study": 1, "student_ids": [t.student.id, t.student2.id]}))
    assert res["processed_count"] == 2
    return y1, y2, b


def test_pg_ca04_rows_are_tenant_stamped_and_rls_isolated(campus, sql, on):
    a, b = campus.a, campus.b
    y1, y2, batch = _structure(a)
    _ok(a.admin.put(f"{P}/profile", json={"city": "Pune"}))
    _ok(a.admin.post(f"{P}/faculty/section-assignments", json={"teacher_id": a.teacher.id, "section_id": a.section, "is_class_teacher": True}), 201)
    _ok(a.admin.post(f"{P}/promotions", json={"batch_id": batch["id"], "from_academic_year_id": y1["id"], "to_academic_year_id": y2["id"]}))
    for table in NEW_TABLES:
        if table in ("academic_terms", "faculty_subject_assignments"):
            continue
        under_a = sql(f'SELECT count(*) AS n FROM "{table}"', tenant=a.tenant)[0]["n"]
        under_b = sql(f'SELECT count(*) AS n FROM "{table}" WHERE tenant_id = :t', {"t": a.tenant}, tenant=b.tenant)[0]["n"]
        assert under_a >= 1, table
        assert under_b == 0, table
    # Without any tenant GUC nothing is visible (FORCE RLS).
    assert sql("SELECT count(*) AS n FROM student_enrollments WHERE tenant_id = :t", {"t": a.tenant})[0]["n"] == 0
    assert sql("SELECT count(*) AS n FROM student_enrollments", tenant=a.tenant)[0]["n"] == 4


def test_pg_cross_institute_ids_are_404_and_lists_are_scoped(campus, on):
    a, b = campus.a, campus.b
    y1, y2, batch = _structure(a)
    assert _ok(b.admin.get(f"{P}/academic-years")) == []
    assert _ok(b.admin.get(f"{P}/batches")) == []
    for method, path, body in (
        ("patch", f"{P}/academic-years/{y1['id']}", {"name": "hijack"}),
        ("delete", f"{P}/batches/{batch['id']}", None),
        ("patch", f"{P}/users/{a.student.id}/profile", {"full_name": "Hijacked"}),
        ("post", f"{P}/promotions", {"batch_id": batch["id"], "from_academic_year_id": y1["id"], "to_academic_year_id": y2["id"]}),
        ("post", f"{P}/faculty/subject-assignments", {"teacher_id": a.teacher.id, "subject_id": 1}),
        ("get", f"{P}/students/{a.student.id}/enrollments", None),
    ):
        fn = getattr(b.admin, method)
        r = fn(path, json=body) if body is not None else fn(path)
        assert r.status_code == 404, (method, path, _d(r))
    # B enrolling A's student is refused without writing anything.
    yb = _ok(b.admin.post(f"{P}/academic-years", json={"name": "2026-27", "start_date": "2026-07-01", "end_date": "2027-06-30"}), 201)
    bb = _ok(b.admin.post(f"{P}/batches", json={"department_id": b.dept, "name": "B batch", "admission_year": 2026, "program_years": 4}), 201)
    r = b.admin.post(f"{P}/enrollments", json={"batch_id": bb["id"], "academic_year_id": yb["id"], "year_of_study": 1, "student_ids": [a.student.id]})
    assert r.status_code == 409 and r.json()["detail"]["ineligible"][0]["reason"] == "Student not found", _d(r)
    rep = _ok(b.admin.get(f"{P}/reports/overview"))
    assert rep["students"]["currently_enrolled"] == 0 and len(rep["batches"]) == 1


def test_pg_promotion_history_and_duplicate_refusal(campus, sql, on):
    a = campus.a
    y1, y2, batch = _structure(a)
    body = {"batch_id": batch["id"], "from_academic_year_id": y1["id"], "to_academic_year_id": y2["id"]}
    assert _ok(a.admin.post(f"{P}/promotions", json=body))["processed_count"] == 2
    assert a.admin.post(f"{P}/promotions", json=body).status_code == 409
    rows = sql(
        "SELECT status, year_of_study FROM student_enrollments WHERE student_id = :s ORDER BY id",
        {"s": a.student.id}, tenant=a.tenant)
    assert rows == [{"status": "promoted", "year_of_study": 1}, {"status": "active", "year_of_study": 2}]
    grad = _ok(a.admin.post(f"{P}/graduations", json={"batch_id": batch["id"], "academic_year_id": y2["id"], "graduation_date": "2028-06-15"}))
    assert grad["processed_count"] == 2
    assert sql("SELECT status FROM batches WHERE id = :b", {"b": batch["id"]}, tenant=a.tenant) == [{"status": "graduated"}]
    # Graduated students keep their accounts.
    assert campus.new_client().post("/v1/auth/login", data={"username": a.student.email, "password": a.student.password}).status_code == 200


def test_pg_deactivation_takes_tenant_lock_and_ends_sessions(campus, sql, on):
    a = campus.a
    assert a.teacher.get("/v1/auth/me").status_code == 200
    _ok(a.admin.patch(f"/v1/admin/users/{a.teacher.id}/status", json={"is_active": False}))
    assert sql("SELECT token_version FROM users WHERE id = :i", {"i": a.teacher.id}) == [{"token_version": 1}]
    assert a.teacher.get("/v1/auth/me").status_code == 401
    assert sql(
        "SELECT count(*) AS n FROM refresh_tokens WHERE user_id = :i AND revoked_at IS NULL",
        {"i": a.teacher.id})[0]["n"] == 0


def test_pg_exports_are_scoped(campus, on):
    a, b = campus.a, campus.b
    _structure(a)
    r = a.admin.get(f"{P}/exports/students?include_email=true")
    assert r.status_code == 200, _d(r)
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    emails = {row[2] for row in rows[1:]}
    assert {a.student.email, a.student2.email} <= emails
    assert not ({b.student.email, b.student2.email} & emails)
    assert b.admin.get(f"{P}/exports/students?department_id={a.dept}").status_code == 404
