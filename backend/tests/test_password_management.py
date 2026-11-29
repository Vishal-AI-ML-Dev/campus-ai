"""CA-03 Account & Password Management (CA-03.1 - CA-03.6).

PASSWORD_MANAGEMENT_ENABLED (default OFF) gates:
  * POST /auth/change-password            (CA-03.1, 404 when off)
  * POST /admin/users/{id}/reset-password  (CA-03.2, 404 when off)
  * must_change_password for admin-created / bulk-imported / reset accounts and
    the 403 ``password_change_required`` gate in get_current_user (CA-03.3)
  * the new-password policy, 12 characters .. 72 UTF-8 bytes (CA-03.4)
Session versions (``tv`` claim vs users.token_version, CA-03.5) are always
checked; they only change through the flag-gated routes. Audit events
``user.password_change`` / ``user.password_reset`` never hold secrets (CA-03.6).
"""

import pytest

import app.models as models
from app.core.config import settings
from app.core.security import (
    ACCESS_COOKIE_NAME,
    PASSWORD_CHANGE_REQUIRED,
    REFRESH_COOKIE_NAME,
    create_access_token,
    generate_temporary_password,
    issue_refresh_token,
    password_policy_error,
)

OLD_PW = "secret123"  # legacy 9-character password (pre-CA-03 accounts)
NEW_PW = "correct-horse-battery"  # 21 characters
LONG_OK = "a" * 72
TOO_LONG = "a" * 73
TOO_LONG_UTF8 = "é" * 37  # 37 characters, 74 UTF-8 bytes


@pytest.fixture
def pm_on(monkeypatch):
    monkeypatch.setattr(settings, "PASSWORD_MANAGEMENT_ENABLED", True)


def _login(client, email, password):
    return client.post("/auth/login", data={"username": email, "password": password})


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _login_token(client, email, password):
    r = _login(client, email, password)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _change(client, token, current, new, prefix=""):
    return client.post(
        f"{prefix}/auth/change-password",
        json={"current_password": current, "new_password": new},
        headers=_bearer(token),
    )


def _set_cookie_names(resp):
    return {h.split("=", 1)[0].strip() for h in resp.headers.get_list("set-cookie")}


def _active_refresh_rows(session, user_id):
    session.expire_all()
    return (
        session.query(models.RefreshToken)
        .filter_by(user_id=user_id, revoked_at=None)
        .count()
    )


def _user(session, email):
    session.expire_all()
    return session.query(models.User).filter_by(email=email).one()


def _audits(session, action):
    session.expire_all()
    return session.query(models.AuditLog).filter_by(action=action).all()


@pytest.fixture
def admin_and_student(make_user, make_tenant):
    acme = make_tenant(slug="acme")
    admin = make_user("admin@acme.dev", role=models.UserRole.admin, tenant=acme)
    student = make_user("stud@acme.dev", tenant=acme)
    return acme, admin, student


# ---------------------------------------------------------------------------
# CA-03.4 policy helpers
# ---------------------------------------------------------------------------
def test_policy_helper_limits():
    assert password_policy_error("a" * 11)
    assert password_policy_error("a" * 12) is None
    assert password_policy_error(LONG_OK) is None
    assert password_policy_error(TOO_LONG)
    assert password_policy_error(TOO_LONG_UTF8)
    # Spaces are kept and count; nothing is trimmed.
    assert password_policy_error("  short    ") is not None
    assert password_policy_error("   twelve   ") is None


def test_generated_temporary_passwords_meet_policy_and_differ():
    seen = {generate_temporary_password() for _ in range(50)}
    assert len(seen) == 50
    assert all(password_policy_error(p) is None for p in seen)


# ---------------------------------------------------------------------------
# Flag OFF: behaviour unchanged
# ---------------------------------------------------------------------------
def test_flag_off_routes_404_and_no_policy_or_gate(client, admin_and_student, token_header, session):
    _, admin, student = admin_and_student
    tok = _login_token(client, "stud@acme.dev", OLD_PW)
    assert _change(client, tok, OLD_PW, NEW_PW).status_code == 404
    assert _change(client, tok, OLD_PW, NEW_PW, "/v1").status_code == 404
    ah = token_header("admin@acme.dev")
    assert client.post(f"/admin/users/{student.id}/reset-password", headers=ah).status_code == 404
    assert client.post(f"/v1/admin/users/{student.id}/reset-password", headers=ah).status_code == 404

    # Old 6-character minimum still applies; admin-created users are not flagged.
    made = client.post(
        "/admin/users",
        json={"email": "made@acme.dev", "full_name": "Made", "password": OLD_PW},
        headers=ah,
    )
    assert made.status_code == 201, made.text
    assert _user(session, "made@acme.dev").must_change_password is False
    me = client.get("/auth/me", headers=_bearer(_login_token(client, "made@acme.dev", OLD_PW)))
    assert me.status_code == 200 and me.json()["must_change_password"] is False


def test_flag_off_existing_must_change_row_is_not_enforced(client, admin_and_student, session):
    _, _, student = admin_and_student
    row = session.get(models.User, student.id)
    row.must_change_password = True
    session.commit()
    tok = _login_token(client, "stud@acme.dev", OLD_PW)
    assert client.get("/announcements", headers=_bearer(tok)).status_code == 200
    assert client.get("/auth/me", headers=_bearer(tok)).json()["must_change_password"] is False


# ---------------------------------------------------------------------------
# CA-03.1 self-service change
# ---------------------------------------------------------------------------
def test_change_password_success_keeps_current_session(client, admin_and_student, session, pm_on):
    _, _, student = admin_and_student
    old_tok = _login_token(client, "stud@acme.dev", OLD_PW)  # legacy short password still works
    old_refresh = issue_refresh_token(session, session.get(models.User, student.id))
    assert _active_refresh_rows(session, student.id) == 2

    r = _change(client, old_tok, OLD_PW, NEW_PW)
    assert r.status_code == 200, r.text
    new_tok = r.json()["access_token"]
    assert {ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME} <= _set_cookie_names(r)

    # Current session continues with the fresh token...
    assert client.get("/auth/me", headers=_bearer(new_tok)).status_code == 200
    assert client.get("/announcements", headers=_bearer(new_tok)).status_code == 200
    # ...the old access token and old refresh tokens are dead.
    assert client.get("/auth/me", headers=_bearer(old_tok)).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401
    # Exactly one live session (the fresh one), and its cookie refreshes fine.
    assert _active_refresh_rows(session, student.id) == 1
    assert client.post("/v1/auth/refresh").status_code == 200

    row = _user(session, "stud@acme.dev")
    assert row.token_version == 1
    assert row.password_changed_at is not None
    assert row.must_change_password is False
    assert _login(client, "stud@acme.dev", OLD_PW).status_code == 401
    assert _login(client, "stud@acme.dev", NEW_PW).status_code == 200


def test_change_password_wrong_current_is_400_not_401(client, admin_and_student, pm_on):
    tok = _login_token(client, "stud@acme.dev", OLD_PW)
    r = _change(client, tok, "not-the-password", NEW_PW)
    assert r.status_code == 400
    # Session is untouched.
    assert client.get("/auth/me", headers=_bearer(tok)).status_code == 200


@pytest.mark.parametrize("bad", ["short-pw", "a" * 11, TOO_LONG, TOO_LONG_UTF8])
def test_change_password_policy_rejections(client, admin_and_student, session, pm_on, bad):
    tok = _login_token(client, "stud@acme.dev", OLD_PW)
    r = _change(client, tok, OLD_PW, bad)
    assert r.status_code == 422, r.text
    assert _login(client, "stud@acme.dev", OLD_PW).status_code == 200
    assert _user(session, "stud@acme.dev").token_version == 0


def test_change_password_accepts_exactly_72_bytes(client, admin_and_student, pm_on):
    tok = _login_token(client, "stud@acme.dev", OLD_PW)
    assert _change(client, tok, OLD_PW, LONG_OK).status_code == 200
    assert _login(client, "stud@acme.dev", LONG_OK).status_code == 200


def test_change_password_same_password_rejected(client, make_user, pm_on):
    make_user("same@test.dev", password=NEW_PW)
    tok = _login_token(client, "same@test.dev", NEW_PW)
    assert _change(client, tok, NEW_PW, NEW_PW).status_code == 400


def test_change_password_unauthenticated_401(pm_on, client):
    r = client.post(
        "/auth/change-password",
        json={"current_password": OLD_PW, "new_password": NEW_PW},
    )
    assert r.status_code == 401


def test_change_password_v1_mount_and_cookie_auth(client, admin_and_student, pm_on):
    # Browser flow: cookies from login, no Authorization header.
    assert _login(client, "stud@acme.dev", OLD_PW).status_code == 200
    r = client.post(
        "/v1/auth/change-password",
        json={"current_password": OLD_PW, "new_password": NEW_PW},
    )
    assert r.status_code == 200, r.text
    # The cookie jar now holds the fresh access cookie: still signed in.
    assert client.get("/v1/auth/me").status_code == 200


def test_change_password_rate_limited(client, admin_and_student, pm_on):
    tok = _login_token(client, "stud@acme.dev", OLD_PW)
    statuses = [_change(client, tok, "wrong-current", NEW_PW).status_code for _ in range(12)]
    assert statuses[0] == 400
    assert 429 in statuses


def test_change_password_audit_has_no_secret(client, admin_and_student, session, pm_on):
    _, _, student = admin_and_student
    tok = _login_token(client, "stud@acme.dev", OLD_PW)
    assert _change(client, tok, OLD_PW, NEW_PW).status_code == 200
    rows = _audits(session, "user.password_change")
    assert len(rows) == 1
    row = rows[0]
    assert (row.actor_id, row.target_type, row.target_id) == (student.id, "user", str(student.id))
    hashed = _user(session, "stud@acme.dev").hashed_password
    blob = " ".join(str(v) for v in vars(row).values())
    for secret in (OLD_PW, NEW_PW, hashed, tok):
        assert secret not in blob


# ---------------------------------------------------------------------------
# CA-03.2 admin reset
# ---------------------------------------------------------------------------
def test_admin_reset_success(client, admin_and_student, session, token_header, pm_on):
    _, admin, student = admin_and_student
    stud_tok = _login_token(client, "stud@acme.dev", OLD_PW)
    stud_refresh = issue_refresh_token(session, session.get(models.User, student.id))

    r = client.post(f"/admin/users/{student.id}/reset-password", headers=token_header("admin@acme.dev"))
    assert r.status_code == 200, r.text
    body = r.json()
    temp = body["temporary_password"]
    assert password_policy_error(temp) is None
    assert body["must_change_password"] is True
    assert body["sessions_revoked"] == 2
    assert body["user"]["id"] == student.id
    assert "hashed_password" not in r.text and "$2b$" not in r.text

    # Every old session is dead.
    assert client.get("/auth/me", headers=_bearer(stud_tok)).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": stud_refresh}).status_code == 401
    assert _active_refresh_rows(session, student.id) == 0

    row = _user(session, "stud@acme.dev")
    assert row.must_change_password is True
    assert row.token_version == 1
    assert temp not in row.hashed_password
    assert _login(client, "stud@acme.dev", OLD_PW).status_code == 401
    assert _login(client, "stud@acme.dev", temp).status_code == 200

    # Shown once: the password is nowhere in the audit trail or later listings.
    audit = _audits(session, "user.password_reset")
    assert len(audit) == 1
    assert (audit[0].actor_id, audit[0].target_id) == (admin.id, str(student.id))
    blob = " ".join(str(v) for v in vars(audit[0]).values())
    assert temp not in blob and row.hashed_password not in blob
    listing = client.get("/admin/users", headers=token_header("admin@acme.dev"))
    assert temp not in listing.text and "temporary_password" not in listing.text


def test_admin_reset_non_admin_403(client, admin_and_student, make_user, token_header, pm_on):
    acme, _, student = admin_and_student
    make_user("tpo@acme.dev", role=models.UserRole.tpo, tenant=acme)
    for email in ("tpo@acme.dev", "stud@acme.dev"):
        r = client.post(f"/admin/users/{student.id}/reset-password", headers=token_header(email))
        assert r.status_code == 403


def test_admin_reset_cross_institute_404_and_no_change(
    client, admin_and_student, make_user, make_tenant, token_header, session, pm_on
):
    other = make_tenant(slug="other", name="Other")
    make_user("admin@other.dev", role=models.UserRole.admin, tenant=other)
    _, _, student = admin_and_student
    before = _user(session, "stud@acme.dev").hashed_password
    r = client.post(f"/admin/users/{student.id}/reset-password", headers=token_header("admin@other.dev"))
    assert r.status_code == 404
    assert "stud@acme.dev" not in r.text
    # Same answer as an unknown id.
    unknown = client.post("/admin/users/999999/reset-password", headers=token_header("admin@other.dev"))
    assert unknown.status_code == 404 and unknown.json()["detail"] == r.json()["detail"]
    row = _user(session, "stud@acme.dev")
    assert (row.hashed_password, row.must_change_password, row.token_version) == (before, False, 0)
    assert _audits(session, "user.password_reset") == []


def test_admin_reset_self_400(client, admin_and_student, token_header, pm_on):
    _, admin, _ = admin_and_student
    r = client.post(f"/admin/users/{admin.id}/reset-password", headers=token_header("admin@acme.dev"))
    assert r.status_code == 400


def test_admin_reset_pending_signup_409(client, admin_and_student, token_header, session, pm_on):
    reg = client.post(
        "/auth/register",
        json={"email": "pend@acme.dev", "full_name": "Pending", "password": NEW_PW, "tenant_slug": "acme"},
    )
    assert reg.status_code == 201, reg.text
    r = client.post(f"/admin/users/{reg.json()['id']}/reset-password", headers=token_header("admin@acme.dev"))
    assert r.status_code == 409
    assert _user(session, "pend@acme.dev").must_change_password is False


# ---------------------------------------------------------------------------
# CA-03.3 forced change
# ---------------------------------------------------------------------------
def _forced_student(client, session, token_header):
    """Admin-created account (flag on) -> logged-in token with a pending forced change."""
    r = client.post(
        "/admin/users",
        json={"email": "new@acme.dev", "full_name": "New", "password": "initial-password-1"},
        headers=token_header("admin@acme.dev"),
    )
    assert r.status_code == 201, r.text
    assert _user(session, "new@acme.dev").must_change_password is True
    return _login(client, "new@acme.dev", "initial-password-1")


def test_forced_change_gate_and_allowed_routes(client, admin_and_student, session, token_header, pm_on):
    login = _forced_student(client, session, token_header)
    assert login.status_code == 200  # login itself is unchanged
    tok = login.json()["access_token"]
    h = _bearer(tok)

    for path in ("/announcements", "/v1/announcements", "/notifications"):
        r = client.get(path, headers=h)
        assert r.status_code == 403, (path, r.text)
        assert r.json()["detail"] == PASSWORD_CHANGE_REQUIRED
    # Writes are gated too.
    assert client.post("/admin/users", json={}, headers=h).status_code == 403

    for path in ("/auth/me", "/v1/auth/me"):
        me = client.get(path, headers=h)
        assert me.status_code == 200 and me.json()["must_change_password"] is True
    # Refresh (approved exception) works from the login cookie.
    assert client.post("/v1/auth/refresh").status_code == 200

    r = _change(client, tok, "initial-password-1", NEW_PW)
    assert r.status_code == 200, r.text
    nh = _bearer(r.json()["access_token"])
    assert client.get("/announcements", headers=nh).status_code == 200
    assert client.get("/auth/me", headers=nh).json()["must_change_password"] is False


def test_forced_change_logout_allowed(client, admin_and_student, session, token_header, pm_on):
    _forced_student(client, session, token_header)
    user = _user(session, "new@acme.dev")
    out = client.post("/v1/auth/logout")
    assert out.status_code == 204
    assert _active_refresh_rows(session, user.id) == 0


def test_reset_then_login_forced_then_normal(client, admin_and_student, session, token_header, pm_on):
    _, _, student = admin_and_student
    temp = client.post(
        f"/admin/users/{student.id}/reset-password", headers=token_header("admin@acme.dev")
    ).json()["temporary_password"]
    tok = _login_token(client, "stud@acme.dev", temp)
    assert client.get("/announcements", headers=_bearer(tok)).status_code == 403
    r = _change(client, tok, temp, NEW_PW)
    assert r.status_code == 200
    assert client.get("/announcements", headers=_bearer(r.json()["access_token"])).status_code == 200
    assert _login(client, "stud@acme.dev", temp).status_code == 401


def test_existing_users_not_forced_with_flag_on(client, admin_and_student, pm_on):
    tok = _login_token(client, "stud@acme.dev", OLD_PW)  # legacy short password still logs in
    assert client.get("/announcements", headers=_bearer(tok)).status_code == 200
    assert client.get("/auth/me", headers=_bearer(tok)).json()["must_change_password"] is False


# ---------------------------------------------------------------------------
# CA-03.3/.4 account-creation flows
# ---------------------------------------------------------------------------
def test_admin_create_policy(client, admin_and_student, token_header, pm_on):
    ah = token_header("admin@acme.dev")
    for bad in ("short-pw11", TOO_LONG):
        r = client.post("/admin/users", json={"email": "x@acme.dev", "full_name": "X", "password": bad}, headers=ah)
        assert r.status_code == 422


def _bulk(client, headers, csv_text):
    return client.post(
        "/admin/users/bulk-import",
        files={"file": ("users.csv", csv_text.encode(), "text/csv")},
        headers=headers,
    )


def test_bulk_import_flags_users_and_applies_policy(client, admin_and_student, session, token_header, pm_on):
    csv_text = (
        "full_name,email,role,password,section_id\n"
        "Gen One,gen1@acme.dev,student,,\n"
        f"Own Pw,own@acme.dev,student,{NEW_PW},\n"
        "Weak Pw,weak@acme.dev,student,Secret123,\n"
    )
    r = _bulk(client, token_header("admin@acme.dev"), csv_text)
    assert r.status_code == 200, r.text
    rows = {x["email"]: x for x in r.json()["results"]}
    assert rows["gen1@acme.dev"]["status"] == "created"
    assert password_policy_error(rows["gen1@acme.dev"]["temp_password"]) is None
    assert rows["own@acme.dev"]["status"] == "created"
    assert rows["weak@acme.dev"]["status"] == "skipped"
    assert _user(session, "gen1@acme.dev").must_change_password is True
    assert _user(session, "own@acme.dev").must_change_password is True
    tok = _login_token(client, "own@acme.dev", NEW_PW)
    assert client.get("/announcements", headers=_bearer(tok)).status_code == 403


def test_bulk_import_flag_off_unchanged(client, admin_and_student, session, token_header):
    r = _bulk(
        client,
        token_header("admin@acme.dev"),
        "full_name,email,role,password,section_id\nWeak Pw,weak@acme.dev,student,Secret123,\n",
    )
    assert r.json()["created"] == 1
    assert _user(session, "weak@acme.dev").must_change_password is False


def test_register_policy_and_not_forced(client, make_tenant, token_header, make_user, session, pm_on):
    acme = make_tenant(slug="acme")
    make_user("admin@acme.dev", role=models.UserRole.admin, tenant=acme)
    body = {"email": "self@acme.dev", "full_name": "Self", "tenant_slug": "acme"}
    assert client.post("/auth/register", json={**body, "password": OLD_PW}).status_code == 422
    reg = client.post("/auth/register", json={**body, "password": NEW_PW})
    assert reg.status_code == 201
    assert client.post(f"/admin/users/{reg.json()['id']}/approve", headers=token_header("admin@acme.dev")).status_code == 200
    row = _user(session, "self@acme.dev")
    assert row.must_change_password is False


def test_tenant_signup_policy_and_not_forced(client, session, pm_on):
    body = {
        "institution_name": "New U",
        "institution_slug": "new-u",
        "admin_full_name": "Founder",
        "admin_email": "founder@new-u.dev",
    }
    assert client.post("/tenants/signup", json={**body, "admin_password": OLD_PW}).status_code == 422
    ok = client.post("/tenants/signup", json={**body, "admin_password": NEW_PW})
    assert ok.status_code == 201, ok.text
    assert client.get("/auth/me", headers=_bearer(ok.json()["access_token"])).json()["must_change_password"] is False


def test_invite_accept_policy_and_not_forced(client, make_user, token_header, pm_on):
    make_user("admin@acme.dev", role=models.UserRole.admin)
    inv = client.post(
        "/v1/tenants/invites",
        json={"email": "t@acme.dev", "role": "teacher"},
        headers=token_header("admin@acme.dev"),
    )
    assert inv.status_code == 201, inv.text
    raw = inv.json()["token"]
    weak = client.post("/v1/tenants/accept-invite", json={"token": raw, "full_name": "T", "password": OLD_PW})
    assert weak.status_code == 422
    ok = client.post("/v1/tenants/accept-invite", json={"token": raw, "full_name": "T", "password": NEW_PW})
    assert ok.status_code == 200, ok.text
    me = client.get("/auth/me", headers=_bearer(ok.json()["access_token"]))
    assert me.json()["must_change_password"] is False


def test_recruiter_accept_policy(client, pm_on):
    r = client.post(
        "/v1/recruiters/accept-invite",
        json={"token": "x" * 20, "full_name": "R", "password": OLD_PW},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# CA-03.5 session versions
# ---------------------------------------------------------------------------
def test_token_version_mismatch_rejected(client, make_user, session):
    user = make_user("tv@test.dev")
    legacy = create_access_token(subject=str(user.id))  # pre-CA-03 style: tv=0
    assert client.get("/auth/me", headers=_bearer(legacy)).status_code == 200
    row = session.get(models.User, user.id)
    row.token_version = 3
    session.commit()
    assert client.get("/auth/me", headers=_bearer(legacy)).status_code == 401
    assert client.get("/auth/me", headers=_bearer(create_access_token(str(user.id), 2))).status_code == 401
    assert client.get("/auth/me", headers=_bearer(create_access_token(str(user.id), 3))).status_code == 200


def test_token_without_tv_claim_is_version_zero(client, make_user):
    from jose import jwt
    from datetime import datetime, timedelta, timezone

    user = make_user("old@test.dev")
    token = jwt.encode(
        {"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert client.get("/auth/me", headers=_bearer(token)).status_code == 200


def test_refresh_mints_current_version(client, make_user, session):
    user = make_user("rv@test.dev")
    row = session.get(models.User, user.id)
    row.token_version = 5
    session.commit()
    raw = issue_refresh_token(session, session.get(models.User, user.id))
    r = client.post("/auth/refresh", json={"refresh_token": raw})
    assert r.status_code == 200
    assert client.get("/auth/me", headers=_bearer(r.json()["access_token"])).status_code == 200


def test_me_never_exposes_hash(client, make_user):
    make_user("h@test.dev")
    me = client.get("/auth/me", headers=_bearer(_login_token(client, "h@test.dev", OLD_PW)))
    assert "hashed_password" not in me.text and "token_version" not in me.text
