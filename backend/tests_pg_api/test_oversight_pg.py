"""CA-10 Oversight & Reports on real Postgres (FORCE RLS, NOBYPASSRLS role).

Opt-in (skipped without RLS_TEST_DATABASE_URL; see conftest.py for the
fail-closed safety gate). Mirrors the key tests/test_oversight_ca10.py
guarantees against the real database, running as app_user:

* grants are tenant-stamped and invisible under another institute's GUC or
  with no GUC; a row pointing at another institute's teacher is refused;
* HOD scope: dashboards, reports and exports stay inside the granted
  department; another institute's department is 404;
* the report and its export return the same rows; exports are audited;
* a verification decision taken under the row lock notifies exactly once;
* the flag off -> every /oversight route 404.

Synthetic data only; the ``campus`` fixture deletes its tenants (cascade).
"""

from __future__ import annotations

import csv
import io
import threading

import pytest
from sqlalchemy.exc import DBAPIError

from flowkit import _d

O = "/v1/oversight"


@pytest.fixture
def ca10(monkeypatch, campus):
    from app.core.config import settings

    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_ENABLED", True)
    monkeypatch.setattr(settings, "ANALYTICS_COMMUNICATION_TENANT_IDS", f"{campus.a.tenant},{campus.b.tenant}")
    return campus


def _ok(r, code=200):
    assert r.status_code == code, _d(r)
    return r


def test_pg_oversight_off_is_404(campus):
    for path in ("/access", "/principal/dashboard", "/reports/attendance", "/audit"):
        assert campus.a.admin.get(O + path).status_code == 404


def test_pg_grants_rls_and_hod_scope(ca10, sql):
    a, b = ca10.a, ca10.b
    # A second department in A that the HOD must not see.
    other = _ok(a.admin.post("/v1/admin/departments", json={"name": "Other A", "code": "OTA"}), 201).json()["id"]
    _ok(a.admin.post(f"/v1/admin/departments/{other}/sections", json={"name": "S9"}), 201)

    assert a.teacher.get(O + "/access").json()["role"] == "none"
    g = _ok(a.admin.post(O + "/grants/departments", json={"user_id": a.teacher.id, "department_id": a.dept}), 201).json()
    assert a.admin.post(O + "/grants/departments", json={"user_id": a.teacher.id, "department_id": a.dept}).status_code == 409
    # Another institute's teacher / department: 404.
    assert a.admin.post(O + "/grants/departments", json={"user_id": b.teacher.id, "department_id": a.dept}).status_code == 404
    assert a.admin.post(O + "/grants/departments", json={"user_id": a.teacher.id, "department_id": b.dept}).status_code == 404

    acc = a.teacher.get(O + "/access").json()
    assert acc["role"] == "hod" and [d["id"] for d in acc["departments"]] == [a.dept]
    _ok(a.teacher.get(O + f"/departments/{a.dept}/dashboard"))
    assert a.teacher.get(O + f"/departments/{other}/dashboard").status_code == 404
    assert a.teacher.get(O + f"/departments/{b.dept}/dashboard").status_code == 404
    assert a.teacher.get(O + "/principal/dashboard").status_code == 403
    assert a.teacher.get(O + "/audit").status_code == 403
    assert a.teacher.get(O + "/grants").status_code == 403

    rep = _ok(a.teacher.get(O + "/reports/attendance?group=department")).json()
    assert [r[0] for r in rep["rows"]] == ["Dept a"]
    students = _ok(a.teacher.get(O + "/reports/performance?group=student")).json()
    exp = _ok(a.teacher.get(O + "/reports/performance/export?group=student&format=csv"))
    rows = list(csv.reader(io.StringIO(exp.content.decode("utf-8-sig"))))
    assert rows[0] == students["header"] and len(rows) - 1 == students["total"] == 2
    assert a.teacher.get(O + f"/reports/attendance/export?department_id={other}&format=csv").status_code == 404

    # RLS: rows stamped with A, invisible as B and with no GUC.
    rows_a = sql("SELECT tenant_id, user_id FROM oversight_department_grants", tenant=a.tenant)
    assert [(r["tenant_id"], r["user_id"]) for r in rows_a] == [(a.tenant, a.teacher.id)]
    assert sql("SELECT count(*) AS n FROM oversight_department_grants", tenant=b.tenant)[0]["n"] == 0
    assert sql("SELECT count(*) AS n FROM oversight_department_grants")[0]["n"] == 0
    with pytest.raises(DBAPIError):  # A-stamped row while acting as B: WITH CHECK
        sql("INSERT INTO oversight_department_grants (tenant_id, user_id, department_id, created_at) "
            "VALUES (:t, :u, :d, now())", {"t": a.tenant, "u": a.teacher.id, "d": other}, tenant=b.tenant)
    with pytest.raises(DBAPIError):  # B-stamped row for an A teacher: composite FK
        sql("INSERT INTO oversight_principal_grants (tenant_id, user_id, created_at) "
            "VALUES (:t, :u, now())", {"t": b.tenant, "u": a.teacher.id}, tenant=b.tenant)

    actions = {r["action"] for r in sql("SELECT action FROM audit_logs", tenant=a.tenant)}
    assert {"oversight.department_grant", "oversight.export"} <= actions
    assert "oversight.export" not in {r["action"] for r in sql("SELECT action FROM audit_logs", tenant=b.tenant)}

    _ok(a.admin.delete(O + f"/grants/departments/{g['id']}"), 204)
    assert a.teacher.get(O + "/access").json()["role"] == "none"
    assert a.teacher.get(O + "/reports/attendance").status_code == 403


def test_pg_principal_and_admin_see_only_their_institute(ca10, sql):
    a, b = ca10.a, ca10.b
    _ok(a.admin.post(O + "/grants/principal", json={"user_id": a.teacher.id}), 201)
    dash = _ok(a.teacher.get(O + "/principal/dashboard")).json()
    assert dash["academics"]["students"] == 2
    assert {d["department_id"] for d in dash["departments"]} == {a.dept}
    assert sql("SELECT count(*) AS n FROM oversight_principal_grants", tenant=b.tenant)[0]["n"] == 0
    adm_b = _ok(b.admin.get(O + "/reports/attendance?group=student")).json()
    assert adm_b["total"] == 2
    names = {r[0] for r in adm_b["rows"]}
    assert names == {"Synthetic student-b", "Synthetic student2 b"}, names  # never A's students
    audit_b = _ok(b.admin.get(O + "/audit?action_prefix=oversight.")).json()
    assert all(e["action"] != "oversight.principal_grant" for e in audit_b)


def test_pg_verification_decision_notifies_once_under_parallel_requests(ca10, sql):
    a = ca10.a
    sk = _ok(a.student.post("/v1/skills", json={"name": "Postgres"}), 201).json()
    out: list = []

    def decide():
        out.append(a.teacher.patch(f"/v1/skills/{sk['id']}/decision", json={"status": "verified"}))

    threads = [threading.Thread(target=decide) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert all(r.status_code in (200, 409) for r in out), [_d(r) for r in out]
    n = sql("SELECT count(*) AS n FROM notifications WHERE type = 'verification_decision' AND user_id = :u",
            {"u": a.student.id}, tenant=a.tenant)[0]["n"]
    assert n == 1
