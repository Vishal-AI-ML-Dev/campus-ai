"""CA-03.5 race fix: refresh-token rotation vs password change / admin reset.

Deterministic interleavings, no timing assumptions: one request is PAUSED
exactly where it is about to take the users-row lock (``lock_user_row``) using
``threading.Event``s; the competing operation then runs to completion on the
main thread; the paused request is released. Both orderings are covered for
both the self-service change and the admin reset:

  * refresh completes first  -> the later change/reset revokes the rotated
    session (successor refresh token AND its access token are dead);
  * change/reset completes first -> the waiting refresh, which had already
    looked up its (then still valid) token, re-checks after the lock and is
    refused; no successor session is created.

SQLite has no row locks (``FOR NO KEY UPDATE`` is not emitted there), so these
tests prove the *re-check after lock* logic. The real Postgres blocking is
covered by ``tests_pg_api/test_password_session_lock_pg.py`` (opt-in).
"""

import threading

import pytest
from fastapi.testclient import TestClient

import app.core.security as security_mod
import app.models as models
import app.routers.admin as admin_mod
import app.routers.auth as auth_mod
from app.core.config import settings
from app.core.security import issue_refresh_token
from main import app

OLD_PW = "secret123"
NEW_PW = "correct-horse-battery"
ORIGIN = {"Origin": "http://testserver"}
_REAL_LOCK = security_mod.lock_user_row


@pytest.fixture(autouse=True)
def pm_on(monkeypatch):
    monkeypatch.setattr(settings, "PASSWORD_MANAGEMENT_ENABLED", True)


@pytest.fixture
def people(make_user, make_tenant):
    acme = make_tenant(slug="acme")
    admin = make_user("admin@acme.dev", role=models.UserRole.admin, tenant=acme)
    student = make_user("stud@acme.dev", tenant=acme)
    return admin, student


def _bearer(token):
    return {"Authorization": f"Bearer {token}", **ORIGIN}


def _login_token(client, email, password=OLD_PW):
    r = client.post("/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _live_rows(session, user_id):
    session.expire_all()
    return session.query(models.RefreshToken).filter_by(user_id=user_id, revoked_at=None).all()


def _pause_first_lock(monkeypatch, module):
    """Make ``module.lock_user_row`` stop (once) right before taking the lock."""
    reached, release = threading.Event(), threading.Event()
    state = {"paused": False}

    def gated(db, user_id):
        if not state["paused"]:
            state["paused"] = True
            reached.set()
            assert release.wait(60), "test never released the paused request"
        return _REAL_LOCK(db, user_id)

    monkeypatch.setattr(module, "lock_user_row", gated)
    return reached, release


def _in_thread(fn):
    out = {}

    def run():
        try:
            out["r"] = fn()
        except BaseException as exc:  # surfaced by the assertion below
            out["error"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, out


def _other_client():
    # A second client (no lifespan) so two requests can be in flight at once.
    return TestClient(app, headers=ORIGIN)


# ---------------------------------------------------------------------------
# Self-service password change
# ---------------------------------------------------------------------------
def test_refresh_first_then_change_revokes_rotated_session(client, people, session, monkeypatch):
    _, student = people
    t0 = _login_token(client, "stud@acme.dev")
    r0 = issue_refresh_token(session, session.get(models.User, student.id))

    reached, release = _pause_first_lock(monkeypatch, auth_mod)  # pause the CHANGE
    thread, out = _in_thread(lambda: _other_client().post(
        "/auth/change-password",
        json={"current_password": OLD_PW, "new_password": NEW_PW},
        headers=_bearer(t0),
    ))
    assert reached.wait(60)
    # While the change waits for the lock, a refresh completes.
    rotated = client.post("/auth/refresh", json={"refresh_token": r0})
    assert rotated.status_code == 200, rotated.text
    t1 = rotated.json()["access_token"]
    r1 = rotated.cookies.get(security_mod.REFRESH_COOKIE_NAME)
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    changed = out["r"]
    assert changed.status_code == 200, changed.text

    # The rotated session (successor refresh token + its access token) is dead.
    assert client.get("/auth/me", headers=_bearer(t1)).status_code == 401
    if r1:
        assert client.post("/auth/refresh", json={"refresh_token": r1}).status_code == 401
    live = _live_rows(session, student.id)
    assert len(live) == 1  # only the changer's fresh session
    # The changer's own new session works (current-session reauthentication).
    assert client.get("/auth/me", headers=_bearer(changed.json()["access_token"])).status_code == 200


def test_change_first_then_waiting_refresh_is_refused(client, people, session, monkeypatch):
    _, student = people
    t0 = _login_token(client, "stud@acme.dev")
    r0 = issue_refresh_token(session, session.get(models.User, student.id))
    family = session.query(models.RefreshToken).filter_by(
        token_hash=security_mod._hash_refresh_token(r0)
    ).one().family_id

    reached, release = _pause_first_lock(monkeypatch, security_mod)  # pause the REFRESH
    thread, out = _in_thread(lambda: _other_client().post("/auth/refresh", json={"refresh_token": r0}))
    assert reached.wait(60)  # the refresh has looked up r0 (still valid) and waits for the lock
    changed = client.post(
        "/auth/change-password",
        json={"current_password": OLD_PW, "new_password": NEW_PW},
        headers=_bearer(t0),
    )
    assert changed.status_code == 200, changed.text
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 401, out["r"].text  # re-checked after the lock

    session.expire_all()
    assert session.query(models.RefreshToken).filter_by(family_id=family).count() == 1  # no successor
    live = _live_rows(session, student.id)
    assert len(live) == 1 and live[0].family_id != family
    assert client.get("/auth/me", headers=_bearer(changed.json()["access_token"])).status_code == 200


# ---------------------------------------------------------------------------
# Admin reset
# ---------------------------------------------------------------------------
def test_refresh_first_then_reset_revokes_rotated_session(client, people, session, monkeypatch, token_header):
    _, student = people
    admin_h = {**token_header("admin@acme.dev"), **ORIGIN}
    r0 = issue_refresh_token(session, session.get(models.User, student.id))

    reached, release = _pause_first_lock(monkeypatch, admin_mod)  # pause the RESET
    thread, out = _in_thread(lambda: _other_client().post(
        f"/admin/users/{student.id}/reset-password", headers=admin_h
    ))
    assert reached.wait(60)
    rotated = client.post("/auth/refresh", json={"refresh_token": r0})
    assert rotated.status_code == 200, rotated.text
    t1 = rotated.json()["access_token"]
    r1 = rotated.cookies.get(security_mod.REFRESH_COOKIE_NAME)
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 200, out["r"].text
    assert out["r"].json()["sessions_revoked"] == 1  # the successor minted by the refresh

    assert client.get("/auth/me", headers=_bearer(t1)).status_code == 401
    if r1:
        assert client.post("/auth/refresh", json={"refresh_token": r1}).status_code == 401
    assert _live_rows(session, student.id) == []


def test_reset_first_then_waiting_refresh_is_refused(client, people, session, monkeypatch, token_header):
    _, student = people
    admin_h = {**token_header("admin@acme.dev"), **ORIGIN}
    r0 = issue_refresh_token(session, session.get(models.User, student.id))

    reached, release = _pause_first_lock(monkeypatch, security_mod)  # pause the REFRESH
    thread, out = _in_thread(lambda: _other_client().post("/auth/refresh", json={"refresh_token": r0}))
    assert reached.wait(60)
    reset = client.post(f"/admin/users/{student.id}/reset-password", headers=admin_h)
    assert reset.status_code == 200, reset.text
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 401, out["r"].text
    assert _live_rows(session, student.id) == []


# ---------------------------------------------------------------------------
# Access token minted from the version read under the lock
# ---------------------------------------------------------------------------
def test_refresh_access_token_uses_locked_version(client, people, session, monkeypatch, token_header):
    """A reset committing between rotation and access-token minting must not
    hand the refreshed session the new version."""
    _, student = people
    admin_h = {**token_header("admin@acme.dev"), **ORIGIN}
    r0 = issue_refresh_token(session, session.get(models.User, student.id))
    real_rotate = auth_mod.rotate_refresh_session

    def rotate_then_reset(db, raw, **kw):
        result = real_rotate(db, raw, **kw)  # committed: successor exists
        reset = _other_client().post(f"/admin/users/{student.id}/reset-password", headers=admin_h)
        assert reset.status_code == 200, reset.text
        return result

    monkeypatch.setattr(auth_mod, "rotate_refresh_session", rotate_then_reset)
    rotated = client.post("/auth/refresh", json={"refresh_token": r0})
    assert rotated.status_code == 200, rotated.text
    assert client.get("/auth/me", headers=_bearer(rotated.json()["access_token"])).status_code == 401
    assert _live_rows(session, student.id) == []


def test_change_refused_when_version_moved_after_authentication(client, people, session, monkeypatch, token_header):
    """A reset committing while a change waits for the lock: the change re-checks
    the session version under the lock and refuses (401), password untouched."""
    _, student = people
    admin_h = {**token_header("admin@acme.dev"), **ORIGIN}
    t0 = _login_token(client, "stud@acme.dev")

    reached, release = _pause_first_lock(monkeypatch, auth_mod)  # pause the CHANGE
    thread, out = _in_thread(lambda: _other_client().post(
        "/auth/change-password",
        json={"current_password": OLD_PW, "new_password": NEW_PW},
        headers=_bearer(t0),
    ))
    assert reached.wait(60)
    reset = client.post(f"/admin/users/{student.id}/reset-password", headers=admin_h)
    assert reset.status_code == 200
    temp = reset.json()["temporary_password"]
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 401
    session.expire_all()
    row = session.get(models.User, student.id)
    assert (row.must_change_password, row.token_version) == (True, 1)
    assert client.post("/auth/login", data={"username": "stud@acme.dev", "password": temp}).status_code == 200
    assert _live_rows(session, student.id) != []  # only the login just made


def test_lock_helper_returns_fresh_row(people, session):
    _, student = people
    stale = session.get(models.User, student.id)
    other = security_mod.lock_user_row  # same function, separate session below
    import app.core.db as dbm

    s2 = dbm.SessionLocal()
    try:
        row = s2.get(models.User, student.id)
        row.token_version = 7
        s2.commit()
    finally:
        s2.close()
    assert stale.token_version == 0  # stale identity-map copy
    fresh = other(session, student.id)
    assert fresh is stale and fresh.token_version == 7  # populate_existing refreshed it
    session.rollback()


# ---------------------------------------------------------------------------
# Login vs admin reset / self-service change (login verifies bcrypt OUTSIDE the
# lock, then re-checks the verified hash under it)
# ---------------------------------------------------------------------------
def _login_in_thread(email, password=OLD_PW):
    return _in_thread(lambda: _other_client().post(
        "/auth/login", data={"username": email, "password": password}
    ))


def test_reset_first_then_waiting_login_is_refused(client, people, session, monkeypatch, token_header):
    _, student = people
    admin_h = {**token_header("admin@acme.dev"), **ORIGIN}

    reached, release = _pause_first_lock(monkeypatch, auth_mod)  # pause the LOGIN
    thread, out = _login_in_thread("stud@acme.dev")
    assert reached.wait(60)  # old password already verified; waiting for the lock
    reset = client.post(f"/admin/users/{student.id}/reset-password", headers=admin_h)
    assert reset.status_code == 200, reset.text
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 401, out["r"].text
    assert out["r"].json()["detail"] == "Incorrect email or password"  # same generic error
    assert _live_rows(session, student.id) == []  # no session created
    temp = reset.json()["temporary_password"]
    assert client.post("/auth/login", data={"username": "stud@acme.dev", "password": temp}).status_code == 200


def test_login_first_then_reset_revokes_login_session(client, people, session, monkeypatch, token_header):
    _, student = people
    admin_h = {**token_header("admin@acme.dev"), **ORIGIN}

    reached, release = _pause_first_lock(monkeypatch, admin_mod)  # pause the RESET
    thread, out = _in_thread(lambda: _other_client().post(
        f"/admin/users/{student.id}/reset-password", headers=admin_h
    ))
    assert reached.wait(60)
    logged = client.post("/auth/login", data={"username": "stud@acme.dev", "password": OLD_PW})
    assert logged.status_code == 200, logged.text
    t1 = logged.json()["access_token"]
    r1 = logged.cookies.get(security_mod.REFRESH_COOKIE_NAME)
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 200, out["r"].text
    assert out["r"].json()["sessions_revoked"] == 1  # the login's session
    assert client.get("/auth/me", headers=_bearer(t1)).status_code == 401
    if r1:
        assert client.post("/auth/refresh", json={"refresh_token": r1}).status_code == 401
    assert _live_rows(session, student.id) == []


def test_change_first_then_waiting_login_with_old_password_is_refused(client, people, session, monkeypatch):
    _, student = people
    t0 = _login_token(client, "stud@acme.dev")

    reached, release = _pause_first_lock(monkeypatch, auth_mod)  # first lock = the LOGIN below
    thread, out = _login_in_thread("stud@acme.dev")
    assert reached.wait(60)
    changed = client.post(
        "/auth/change-password",
        json={"current_password": OLD_PW, "new_password": NEW_PW},
        headers=_bearer(t0),
    )
    assert changed.status_code == 200, changed.text
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 401, out["r"].text
    assert len(_live_rows(session, student.id)) == 1  # only the changer's fresh session


def test_waiting_login_succeeds_when_password_unchanged(client, people, session, monkeypatch):
    """The re-check refuses only a replaced hash: a refresh running meanwhile
    (same lock, no password change) does not cost the login its session."""
    _, student = people
    r0 = issue_refresh_token(session, session.get(models.User, student.id))

    reached, release = _pause_first_lock(monkeypatch, auth_mod)  # pause the LOGIN
    thread, out = _login_in_thread("stud@acme.dev")
    assert reached.wait(60)
    assert client.post("/auth/refresh", json={"refresh_token": r0}).status_code == 200
    release.set()
    thread.join(60)
    assert "error" not in out, out.get("error")
    assert out["r"].status_code == 200, out["r"].text
    assert client.get("/auth/me", headers=_bearer(out["r"].json()["access_token"])).status_code == 200
    assert len(_live_rows(session, student.id)) == 2  # the rotated session + the login
