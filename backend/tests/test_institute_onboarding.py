"""Milestone 2, owner decision A: institutes are reviewed before they get access."""

import pytest

from app import models
from app.core.config import Settings, settings
from scripts import platform_operator as cli

A = "/v1/institute-applications"
PW = "operator-pass-123"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(settings, "INSTITUTE_REVIEW_ENABLED", True)


@pytest.fixture
def operator(on, session, client):
    cli.add(session, "Op@campus.dev", "Operator One", PW)
    r = client.post("/v1/auth/login", data={"username": "op@campus.dev", "password": PW})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _apply(client, **over):
    body = {"institution_name": "Acme Institute", "slug": "acme", "contact_name": "Asha",
            "contact_email": "Admin@acme.dev", **over}
    return client.post(A, json=body)


def _only_id(client, operator):
    rows = client.get(A, headers=operator).json()
    assert len(rows) == 1
    return rows[0]["id"]


def _nothing_created(session):
    session.expire_all()
    return (session.query(models.Tenant).filter_by(slug="acme").count() == 0
            and session.query(models.User).filter_by(email="admin@acme.dev").count() == 0
            and session.query(models.TenantInvite).count() == 0)


def test_flag_default_off_keeps_signup_and_hides_the_feature(client):
    assert Settings.model_fields["INSTITUTE_REVIEW_ENABLED"].default is False
    assert client.get(f"{A}/config").json() == {"review_enabled": False}
    assert _apply(client).status_code == 404
    assert client.get(A).status_code == 404


def test_public_signup_is_closed_while_review_is_on(client, on, session):
    r = client.post("/v1/tenants/signup", json={
        "institution_name": "Acme", "institution_slug": "acme", "admin_full_name": "A",
        "admin_email": "admin@acme.dev", "admin_password": "secret123"})
    assert r.status_code == 403 and _nothing_created(session)
    assert client.get(f"{A}/config").json() == {"review_enabled": True}


def test_pending_application_gives_no_access_of_any_kind(client, operator, session):
    r = _apply(client)
    assert r.status_code == 201, r.text
    token = r.json()["status_token"]
    assert _nothing_created(session)
    st = client.post(f"{A}/status", json={"token": token}).json()
    assert st["status"] == "pending_review" and "contact_email" not in st
    # The code is stored hashed and is not a login.
    row = session.query(models.InstituteApplication).one()
    assert token not in repr(vars(row))
    assert client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.post(f"{A}/status", json={"token": "x" * 43}).status_code == 404


def test_approval_creates_the_institute_and_a_single_use_admin_invite(client, operator, session):
    token = _apply(client).json()["status_token"]
    app_id = _only_id(client, operator)
    d = client.post(f"{A}/{app_id}/approve", json={}, headers=operator)
    assert d.status_code == 200, d.text
    invite = d.json()["accept_path"].split("token=")[1]
    # Shown once only.
    assert client.get(f"{A}/{app_id}", headers=operator).json()["accept_path"] is None
    assert client.post(f"{A}/status", json={"token": token}).json()["status"] == "approved"
    assert client.post(f"{A}/{app_id}/approve", json={}, headers=operator).status_code == 409
    assert client.post(f"{A}/{app_id}/reject", json={"note": "late"}, headers=operator).status_code == 409

    body = {"token": invite, "full_name": "Asha", "password": "secret123"}
    ok = client.post("/v1/tenants/accept-invite", json=body)
    assert ok.status_code == 200, ok.text
    h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    me = client.get("/v1/auth/me", headers=h).json()
    assert me["role"] == "admin" and me["email"] == "admin@acme.dev"
    # The first admin manages their own institute, and is not an operator.
    client.cookies.clear()
    r = client.post("/v1/tenants/invites", json={"email": "t@acme.dev", "role": "teacher"}, headers=h)
    assert r.status_code == 201, r.text
    for path in ("", f"/{app_id}", "/institutes"):
        assert client.get(f"{A}{path}", headers=h).status_code == 404
    assert client.post("/v1/tenants/accept-invite", json=body).status_code == 400  # used
    assert client.post(f"{A}/{app_id}/reissue-invite", headers=operator).status_code == 409


def test_reissued_invite_replaces_the_old_link(client, operator):
    _apply(client)
    app_id = _only_id(client, operator)
    old = client.post(f"{A}/{app_id}/approve", json={}, headers=operator).json()["accept_path"].split("token=")[1]
    new = client.post(f"{A}/{app_id}/reissue-invite", headers=operator).json()["accept_path"].split("token=")[1]
    body = {"full_name": "Asha", "password": "secret123"}
    assert client.post("/v1/tenants/accept-invite", json={**body, "token": old}).status_code == 400
    assert client.post("/v1/tenants/accept-invite", json={**body, "token": new}).status_code == 200


def test_rejection_and_information_request(client, operator, session):
    token = _apply(client).json()["status_token"]
    app_id = _only_id(client, operator)
    early = client.post(f"{A}/provide-info", json={"token": token, "message": "hi"})
    assert early.status_code == 409
    assert client.post(f"{A}/{app_id}/request-info", json={"note": ""}, headers=operator).status_code == 422
    r = client.post(f"{A}/{app_id}/request-info", json={"note": "Send the affiliation number"}, headers=operator)
    assert r.json()["application"]["status"] == "more_info_requested"
    st = client.post(f"{A}/status", json={"token": token}).json()
    assert st["note"] == "Send the affiliation number"
    st = client.post(f"{A}/provide-info", json={"token": token, "message": "It is 1234"}).json()
    assert st["status"] == "pending_review" and st["note"] is None
    r = client.post(f"{A}/{app_id}/reject", json={"note": "Could not verify"}, headers=operator).json()
    assert [e["action"] for e in r["events"]] == ["submitted", "info_requested", "info_provided", "rejected"]
    st = client.post(f"{A}/status", json={"token": token}).json()
    assert st["status"] == "rejected" and st["note"] == "Could not verify"
    assert _nothing_created(session)
    assert client.post(f"{A}/{app_id}/approve", json={}, headers=operator).status_code == 409
    assert _apply(client).status_code == 201  # a rejected institute may apply again


def test_duplicates_and_taken_codes(client, operator, session, make_user):
    assert _apply(client).status_code == 201
    assert _apply(client).status_code == 409
    assert _apply(client, slug="other").status_code == 409  # same e-mail
    assert _apply(client, slug="default-x", contact_email="b@x.dev").status_code == 201
    first = client.get(A, headers=operator).json()[-1]["id"]
    session.add(models.Tenant(name="Taken", slug="acme"))
    session.commit()
    assert client.post(f"{A}/{first}/approve", json={}, headers=operator).status_code == 409
    ok = client.post(f"{A}/{first}/approve", json={"slug": "acme-2"}, headers=operator)
    assert ok.status_code == 200 and ok.json()["application"]["slug"] == "acme-2"


@pytest.mark.parametrize("bad", [
    {"slug": "Bad Slug"}, {"slug": "-x"}, {"contact_email": "nope"}, {"website": "javascript:alert(1)"},
    {"institution_name": " "},
])
def test_invalid_applications_are_refused(client, on, bad):
    assert _apply(client, **bad).status_code == 422


@pytest.mark.parametrize("role", list(models.UserRole))
def test_no_institute_account_is_an_operator(client, on, make_user, token_header, role):
    make_user("someone@x.edu", role=role)
    h = token_header("someone@x.edu")
    for method, path in (("get", ""), ("get", "/1"), ("get", "/institutes"), ("post", "/1/approve"),
                         ("post", "/1/reject"), ("post", "/1/request-info"), ("post", "/institutes/1/deactivate")):
        body = {} if method == "get" else {"json": {"note": "abc"}}
        assert getattr(client, method)(f"{A}{path}", headers=h, **body).status_code == 404, path


def test_operator_deactivates_and_reactivates_an_institute(client, operator, session, make_tenant, make_user):
    t = make_tenant(slug="deact", name="Deact")
    make_user("adm@deact.dev", role=models.UserRole.admin, tenant=t)
    login = {"username": "adm@deact.dev", "password": "secret123"}
    h = {"Authorization": f"Bearer {client.post('/v1/auth/login', data=login).json()['access_token']}"}
    client.cookies.clear()
    r = client.post(f"{A}/institutes/{t.id}/deactivate", json={"note": "Contract ended"}, headers=operator)
    assert r.status_code == 200 and r.json()["is_active"] is False and r.json()["deactivated_at"]
    assert client.post("/v1/auth/login", data=login).status_code == 401
    assert client.get("/v1/auth/me", headers=h).status_code == 200  # 30 minutes of grace
    again = client.post(f"{A}/institutes/{t.id}/deactivate", json={"note": "Repeat"}, headers=operator)
    assert again.json()["deactivated_at"] == r.json()["deactivated_at"]
    r = client.post(f"{A}/institutes/{t.id}/reactivate", json={"note": "Renewed"}, headers=operator)
    assert r.json()["is_active"] is True and r.json()["deactivated_at"] is None
    assert client.post("/v1/auth/login", data=login).status_code == 200
    actions = [a.action for a in session.query(models.AuditLog).order_by(models.AuditLog.id)]
    assert actions == ["institute.deactivate", "institute.reactivate"]
    own = session.query(models.Tenant).filter_by(slug=cli.OPERATIONS_SLUG).one().id
    assert client.post(f"{A}/institutes/{own}/deactivate", json={"note": "oops"}, headers=operator).status_code == 409


def test_only_an_operator_reads_website_messages(client, operator, session, make_user, token_header):
    lead = {"name": "Visitor", "email": "v@x.dev", "message": "Tell me more"}
    lid = client.post("/v1/leads", json=lead).json()["id"]
    make_user("adm@x.edu", role=models.UserRole.admin)
    adm = token_header("adm@x.edu")
    client.cookies.clear()
    assert client.get(f"{A}/messages", headers=adm).status_code == 404
    assert client.post(f"{A}/messages/{lid}/handled", headers=adm).status_code == 404
    (row,) = client.get(f"{A}/messages", headers=operator).json()
    assert row["message"] == "Tell me more" and row["created_at"]
    assert client.post(f"{A}/messages/{lid}/handled", headers=operator).json()["handled"] is True
    assert client.get(f"{A}/messages", headers=operator).json() == []
    assert len(client.get(f"{A}/messages?handled=true", headers=operator).json()) == 1


def test_cli_never_promotes_an_existing_account_and_can_remove(client, operator, session, make_user):
    make_user("member@x.edu", role=models.UserRole.admin)
    with pytest.raises(SystemExit):
        cli.add(session, "member@x.edu", "Member", PW)
    with pytest.raises(SystemExit):
        cli.add(session, "short@x.edu", "Short", "short")
    with pytest.raises(SystemExit):
        cli.add(session, "not-an-email", "Bad", PW)
    assert client.get(A, headers=operator).status_code == 200
    assert cli.remove(session, "op@campus.dev") is True
    assert cli.remove(session, "member@x.edu") is False
    assert client.get(A, headers=operator).status_code == 401
