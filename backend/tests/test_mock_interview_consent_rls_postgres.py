"""CA-09 M5: real-Postgres RLS and tenant-key checks for ``mock_interview_consents``.

Same gate and safety model as ``test_mock_interview_rls_postgres.py`` (whose
fixtures and seed helpers it reuses): SKIPPED unless ``RLS_TEST_DATABASE_URL``
points at Postgres connected as the NOBYPASSRLS app role; every write happens
inside one transaction that is always rolled back.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.test_mock_interview_rls_postgres import (  # noqa: F401 - fixtures
    _insert_session,
    _set_tenant,
    _tenant_with_student,
    conn,
    engine,
    pytestmark,
)

TABLE = "mock_interview_consents"


def _insert_consent(conn, tenant_id, session_id, student_id, decision="granted"):
    conn.execute(
        text(
            f"INSERT INTO {TABLE} (tenant_id, session_id, student_id, decision, notice_version) "
            "VALUES (:t, :s, :u, :d, 'mi-ai-consent-v1')"
        ),
        {"t": tenant_id, "s": session_id, "u": student_id, "d": decision},
    )


def _count(conn):
    return conn.execute(text(f"SELECT count(*) FROM {TABLE}")).scalar()


def test_consents_table_has_forced_rls_and_the_standard_policy(engine):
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
            {"t": TABLE},
        ).one()
    assert row == (True, True, 1)


def test_consents_visible_only_to_own_tenant(conn):
    tenant_a, student_a = _tenant_with_student(conn, "ca")
    tenant_b, _ = _tenant_with_student(conn, "cb")
    _set_tenant(conn, tenant_a)
    session_a = _insert_session(conn, tenant_a, student_a)
    _insert_consent(conn, tenant_a, session_a, student_a)
    assert _count(conn) == 1
    _set_tenant(conn, tenant_b)
    assert _count(conn) == 0
    # Tenant B can neither change nor delete A's decision (rows are invisible).
    assert conn.execute(text(f"UPDATE {TABLE} SET decision = 'declined'")).rowcount == 0
    assert conn.execute(text(f"DELETE FROM {TABLE}")).rowcount == 0
    _set_tenant(conn, None)
    assert _count(conn) == 0  # no tenant set: default deny
    _set_tenant(conn, tenant_a)
    assert conn.execute(text(f"SELECT decision FROM {TABLE}")).scalar() == "granted"


def test_with_check_blocks_writing_a_consent_for_another_tenant(conn):
    tenant_a, _ = _tenant_with_student(conn, "ca")
    tenant_b, student_b = _tenant_with_student(conn, "cb")
    _set_tenant(conn, tenant_b)
    session_b = _insert_session(conn, tenant_b, student_b)
    _set_tenant(conn, tenant_a)
    with pytest.raises(DBAPIError) as exc:
        _insert_consent(conn, tenant_b, session_b, student_b)
    assert exc.value.orig.sqlstate == "42501"
    assert "row-level security" in str(exc.value.orig)


def test_consent_cannot_point_at_another_tenants_session_or_student(conn):
    """FK checks ignore RLS: the composite keys stop cross-institute references."""
    tenant_a, student_a = _tenant_with_student(conn, "ca")
    tenant_b, student_b = _tenant_with_student(conn, "cb")
    _set_tenant(conn, tenant_a)
    session_a = _insert_session(conn, tenant_a, student_a)
    _set_tenant(conn, tenant_b)
    session_b = _insert_session(conn, tenant_b, student_b)
    for args in ((tenant_b, session_a, student_b), (tenant_b, session_b, student_a)):
        savepoint = conn.begin_nested()
        with pytest.raises(IntegrityError):
            _insert_consent(conn, *args)
        savepoint.rollback()


def test_one_decision_per_session_and_only_known_decisions(conn):
    tenant_a, student_a = _tenant_with_student(conn, "ca")
    _set_tenant(conn, tenant_a)
    session_a = _insert_session(conn, tenant_a, student_a)
    _insert_consent(conn, tenant_a, session_a, student_a)
    for decision in ("declined", "maybe"):
        savepoint = conn.begin_nested()
        with pytest.raises(IntegrityError):
            _insert_consent(conn, tenant_a, session_a, student_a, decision)
        savepoint.rollback()
    assert _count(conn) == 1


def test_deleting_the_session_removes_its_consent(conn):
    tenant_a, student_a = _tenant_with_student(conn, "ca")
    _set_tenant(conn, tenant_a)
    session_a = _insert_session(conn, tenant_a, student_a)
    _insert_consent(conn, tenant_a, session_a, student_a)
    conn.execute(text("DELETE FROM mock_interview_sessions WHERE id = :i"), {"i": session_a})
    assert _count(conn) == 0
