"""CA-03.5 race fix on real Postgres: refresh rotation, password change and
admin reset serialize on the user's ``users`` row (opt-in; skipped without
RLS_TEST_DATABASE_URL - see conftest.py for the fail-closed safety gate).

A second connection holds ``SELECT ... FOR UPDATE`` on the student's users row.
Requests run in threads and must BLOCK on it - detected from
``pg_stat_activity`` (a state condition, not a timing assumption). The holder
then either commits a competing change itself or just releases, and the
blocked requests resume in lock order. Synthetic data only; the campus
fixture removes its tenants.
"""

from __future__ import annotations

import secrets
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text


@pytest.fixture
def pm(monkeypatch, campus):
    from app.core.config import settings  # imported lazily, like the other files here

    monkeypatch.setattr(settings, "PASSWORD_MANAGEMENT_ENABLED", True)
    return campus


def _wait_until_blocked(aux_engine, n, deadline_s=30.0):
    """Wait until at least ``n`` backends of this database wait on a lock."""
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
    raise AssertionError(f"expected {n} request(s) blocked on the user lock")


def _in_thread(fn):
    out = {}

    def run():
        out["r"] = fn()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, out


def _live(sql, uid):
    return sql("SELECT count(*) AS n FROM refresh_tokens WHERE user_id = :u AND revoked_at IS NULL",
               {"u": uid})[0]["n"]


def _me_status(fastapi_app, token):
    with TestClient(fastapi_app, headers={"Origin": "http://testserver"}) as c:
        return c.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code


def test_refresh_blocks_on_user_lock_and_rechecks_after_it(pm, aux_engine, sql):
    """Change/reset committed while the refresh waited -> the refresh is refused."""
    a = pm.a
    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT id FROM users WHERE id = :s FOR UPDATE"), {"s": a.student.id})
        t, out = _in_thread(lambda: a.student.post("/v1/auth/refresh"))
        _wait_until_blocked(aux_engine, 1)
        assert "r" not in out  # still waiting for the lock
        # What a password change / reset commits: new version + every session revoked.
        holder.execute(text("UPDATE users SET token_version = token_version + 1, "
                            "password_changed_at = now() WHERE id = :s"), {"s": a.student.id})
        holder.execute(text("UPDATE refresh_tokens SET revoked_at = now() "
                            "WHERE user_id = :s AND revoked_at IS NULL"), {"s": a.student.id})
        tx.commit()
    t.join(60)
    assert out["r"].status_code == 401, out["r"].text
    assert _live(sql, a.student.id) == 0  # no successor session was created


def test_refresh_and_self_change_serialize(pm, aux_engine, sql, fastapi_app):
    """Refresh and change queue on the same lock; whichever runs first, no session
    other than the changer's fresh one survives."""
    a = pm.a
    changer = pm.login(a.student.email, a.student.password, "student-changer")
    new_pw = secrets.token_urlsafe(16)
    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT id FROM users WHERE id = :s FOR UPDATE"), {"s": a.student.id})
        tr, rout = _in_thread(lambda: a.student.post("/v1/auth/refresh"))
        _wait_until_blocked(aux_engine, 1)
        tc, cout = _in_thread(lambda: changer.post(
            "/v1/auth/change-password",
            json={"current_password": a.student.password, "new_password": new_pw}))
        _wait_until_blocked(aux_engine, 2)
        assert "r" not in rout and "r" not in cout
        tx.commit()  # release without changes: the two requests now run in lock order
    tr.join(60)
    tc.join(60)
    changed, refreshed = cout["r"], rout["r"]
    assert changed.status_code == 200, changed.text
    assert refreshed.status_code in (200, 401), refreshed.text
    if refreshed.status_code == 200:  # ran first: its new session must be dead now
        assert _me_status(fastapi_app, refreshed.json()["access_token"]) == 401
    assert _live(sql, a.student.id) == 1  # only the changer's fresh session
    assert _me_status(fastapi_app, changed.json()["access_token"]) == 200
    assert changer.post("/v1/auth/refresh").status_code == 200  # its new session refreshes


def test_refresh_and_admin_reset_serialize(pm, aux_engine, sql, fastapi_app):
    a = pm.a
    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT id FROM users WHERE id = :s FOR UPDATE"), {"s": a.student.id})
        tr, rout = _in_thread(lambda: a.student.post("/v1/auth/refresh"))
        _wait_until_blocked(aux_engine, 1)
        ta, aout = _in_thread(lambda: a.admin.post(f"/v1/admin/users/{a.student.id}/reset-password"))
        _wait_until_blocked(aux_engine, 2)
        tx.commit()
    tr.join(60)
    ta.join(60)
    reset, refreshed = aout["r"], rout["r"]
    assert reset.status_code == 200, reset.text
    assert refreshed.status_code in (200, 401), refreshed.text
    if refreshed.status_code == 200:
        assert _me_status(fastapi_app, refreshed.json()["access_token"]) == 401
    assert _live(sql, a.student.id) == 0
    row = sql("SELECT must_change_password AS m, token_version AS v FROM users WHERE id = :s",
              {"s": a.student.id})[0]
    assert row["m"] is True and row["v"] == 1


def test_lock_does_not_block_other_users(pm, aux_engine):
    """Holding one student's row lock never delays another user's refresh."""
    a = pm.a
    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT id FROM users WHERE id = :s FOR UPDATE"), {"s": a.student.id})
        t, out = _in_thread(lambda: a.student2.post("/v1/auth/refresh"))
        t.join(30)  # completes while the other student's row is still locked
        assert not t.is_alive(), "another user's refresh was blocked by this lock"
        assert out["r"].status_code == 200, out["r"].text
        tx.rollback()


def test_login_blocks_on_user_lock_and_rechecks_hash(pm, aux_engine, sql, fastapi_app):
    """Password already verified, then a reset/change commits while the login
    waits for the lock -> the login is refused and creates no session."""
    a = pm.a
    def do_login():
        with TestClient(fastapi_app, headers={"Origin": "http://testserver"}) as c:
            return c.post("/v1/auth/login",
                          data={"username": a.student.email, "password": a.student.password})

    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT id FROM users WHERE id = :s FOR UPDATE"), {"s": a.student.id})
        t, out = _in_thread(do_login)
        _wait_until_blocked(aux_engine, 1)
        assert "r" not in out
        # What a reset commits: new hash, new version, every session revoked.
        holder.execute(text("UPDATE users SET hashed_password = 'x' || hashed_password, "
                            "token_version = token_version + 1 WHERE id = :s"), {"s": a.student.id})
        holder.execute(text("UPDATE refresh_tokens SET revoked_at = now() "
                            "WHERE user_id = :s AND revoked_at IS NULL"), {"s": a.student.id})
        tx.commit()
    t.join(60)
    assert out["r"].status_code == 401, out["r"].text
    assert _live(sql, a.student.id) == 0
