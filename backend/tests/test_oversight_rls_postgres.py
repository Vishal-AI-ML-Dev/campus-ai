"""CA-10: real-Postgres RLS and tenant-key checks for the oversight grant tables.

Same gate and safety model as ``test_mock_interview_rls_postgres.py`` (whose
fixtures and seed helpers it reuses): SKIPPED unless ``RLS_TEST_DATABASE_URL``
points at Postgres connected as the NOBYPASSRLS app role; every write happens
inside one transaction that is always rolled back.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.test_mock_interview_rls_postgres import (  # noqa: F401 - fixtures
    _set_tenant,
    _tenant_with_student,
    conn,
    engine,
    pytestmark,
)

TABLES = ("oversight_department_grants", "oversight_principal_grants")


def _department(conn, tenant_id, code):
    _set_tenant(conn, tenant_id)
    return conn.execute(
        text("INSERT INTO departments (tenant_id, name, code) VALUES (:t, :n, :c) RETURNING id"),
        {"t": tenant_id, "n": f"Dept {code}", "c": code},
    ).scalar()


@pytest.mark.parametrize("table", TABLES)
def test_grant_tables_have_forced_rls_and_the_standard_policy(engine, table):
    with engine.connect() as c:
        row = c.execute(
            text(
                "SELECT c.relrowsecurity, c.relforcerowsecurity, "
                "  (SELECT count(*) FROM pg_policies p "
                "   WHERE p.tablename = c.relname AND p.policyname = 'tenant_isolation' "
                "     AND p.cmd = 'ALL' "
                "     AND p.qual = '(tenant_id = app.current_tenant_id())' "
                "     AND p.with_check = '(tenant_id = app.current_tenant_id())') "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = :t"
            ),
            {"t": table},
        ).one()
    assert row == (True, True, 1)


def test_grants_visible_only_to_own_tenant(conn):
    ta, ua = _tenant_with_student(conn, "oa")
    tb, ub = _tenant_with_student(conn, "ob")
    da = _department(conn, ta, "OA")
    _set_tenant(conn, ta)
    conn.execute(text("INSERT INTO oversight_principal_grants (tenant_id, user_id) VALUES (:t, :u)"),
                 {"t": ta, "u": ua})
    conn.execute(
        text("INSERT INTO oversight_department_grants (tenant_id, user_id, department_id) VALUES (:t, :u, :d)"),
        {"t": ta, "u": ua, "d": da},
    )
    for table in TABLES:
        assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 1
    _set_tenant(conn, tb)
    for table in TABLES:
        assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
    _set_tenant(conn, None)
    for table in TABLES:
        assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0


def test_cannot_write_a_row_for_another_tenant(conn):
    ta, ua = _tenant_with_student(conn, "oc")
    tb, _ = _tenant_with_student(conn, "od")
    _set_tenant(conn, tb)
    nested = conn.begin_nested()
    with pytest.raises(DBAPIError):
        conn.execute(text("INSERT INTO oversight_principal_grants (tenant_id, user_id) VALUES (:t, :u)"),
                     {"t": ta, "u": ua})
    nested.rollback()


def test_grantee_must_belong_to_the_same_tenant(conn):
    """Composite (user_id, tenant_id) key: a grant cannot name another
    institute's user even when written under that row's own tenant."""
    ta, _ = _tenant_with_student(conn, "oe")
    _, ub = _tenant_with_student(conn, "of")
    _set_tenant(conn, ta)
    nested = conn.begin_nested()
    with pytest.raises(DBAPIError):
        conn.execute(text("INSERT INTO oversight_principal_grants (tenant_id, user_id) VALUES (:t, :u)"),
                     {"t": ta, "u": ub})
    nested.rollback()
