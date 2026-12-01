"""CA-07 Placement & Recruitment Management (flags PLACEMENT_RECRUITMENT_ENABLED +
PLACEMENT_RECRUITMENT_TENANT_IDS, plus Placement Hub v2) - SQLite, offline.

World: institute A (admin, TPO, two teachers, students s1/s2 in CSE, s3 in ME)
and institute B (TPO, student). Covers the gate, role matrix, company
verification / activation, recruiter records + invite-based login, company-
linked drives and publish rules, eligibility (incl. academic status) and the
apply-time snapshot, scenarios A-I of the phase brief (full placement,
ineligible, duplicate, deadline, interviews, offer expiry, tenant isolation,
role permissions, flag off), results publication / correction, recruiter
scope, offers, placement records, HOD-scoped reports and notification
de-duplication.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

import app.models as models
from app.core.config import settings
from app.services import placement_management as pm
from app.services import placement_recruitment as svc

R = "/v1/recruitment"
P = "/v1/placement"
U = models.UserRole


def _now():
    return datetime.now(timezone.utc)


IST = ZoneInfo("Asia/Kolkata")  # the default institute time zone (Policy E)


def ist_today() -> date:
    return datetime.now(IST).date()


def at_ist(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST).astimezone(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


@pytest.fixture
def ca07(monkeypatch):
    def _enable(*tenants, v2=True, ca07_list=True):
        ids = ",".join(str(t.id) for t in tenants)
        monkeypatch.setattr(settings, "PLACEMENT_MANAGEMENT_ENABLED", v2)
        monkeypatch.setattr(settings, "PLACEMENT_MANAGEMENT_TENANT_IDS", ids)
        monkeypatch.setattr(settings, "PLACEMENT_RECRUITMENT_ENABLED", True)
        monkeypatch.setattr(settings, "PLACEMENT_RECRUITMENT_TENANT_IDS", ids if ca07_list else "")

    return _enable


@pytest.fixture
def w(session, make_user, make_tenant, token_header):
    a = make_tenant("inst-a", name="Institute A")
    b = make_tenant("inst-b", name="Institute B")
    cse = models.Department(tenant_id=a.id, name="Computer Science", code="CSE")
    me = models.Department(tenant_id=a.id, name="Mechanical", code="ME")
    db_ = models.Department(tenant_id=b.id, name="B Dept", code="BD")
    session.add_all([cse, me, db_])
    session.commit()
    sec = models.Section(tenant_id=a.id, name="CSE-A", year=4, department_id=cse.id)
    sec2 = models.Section(tenant_id=a.id, name="ME-A", year=4, department_id=me.id)
    secb = models.Section(tenant_id=b.id, name="B-A", year=4, department_id=db_.id)
    session.add_all([sec, sec2, secb])
    session.commit()

    def user(email, role=U.student, tenant=a, section=None, name="Test User"):
        u = make_user(email, role=role, tenant=tenant, full_name=name)
        if section is not None:
            u.section_id = section.id
            session.commit()
        return u, token_header(email)

    out = dict(a=a, b=b, cse=cse, me=me, dept_b=db_, sec=sec, sec2=sec2)
    for key, email, role, tenant, section, name in (
        ("s1", "s1@a.edu", U.student, a, sec, "Asha"),
        ("s2", "s2@a.edu", U.student, a, sec, "Bala"),
        ("s3", "s3@a.edu", U.student, a, sec2, "Chitra"),
        ("tpo", "tpo@a.edu", U.tpo, a, None, "TPO A"),
        ("admin", "admin@a.edu", U.admin, a, None, "Principal A"),
        ("hod", "hod@a.edu", U.teacher, a, None, "HOD CSE"),
        ("teacher", "teacher@a.edu", U.teacher, a, None, "Teacher Two"),
        ("sb", "sb@b.edu", U.student, b, secb, "Student B"),
        ("tpo_b", "tpo@b.edu", U.tpo, b, None, "TPO B"),
    ):
        u, h = user(email, role, tenant, section, name)
        out[key] = u
        out["h_" + key] = h
    return out


# --- helpers -------------------------------------------------------------------------
def mk_company(client, h, name="Acme Corp", verify=True):
    r = client.post(f"{R}/companies", json={"company_name": name, "industry": "IT", "website": "https://acme.example.com"},
                    headers=h)
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    if verify:
        r = client.post(f"{R}/companies/{cid}/verification", json={"status": "verified"}, headers=h)
        assert r.status_code == 200, r.text
    return cid


def drive_body(cid, **kw):
    body = dict(company_id=cid, role_title="SDE", package_lpa=12.0, employment_type="full_time", vacancies=3,
                selection_process="Aptitude, technical, HR", settings={})
    body.update(kw)
    return body


def mk_drive(client, h, cid, publish=True, **kw):
    r = client.post(f"{R}/drives", json=drive_body(cid, **kw), headers=h)
    assert r.status_code == 201, r.text
    did = r.json()["id"]
    if publish:
        r = client.post(f"{R}/drives/{did}/lifecycle", json={"to": "published"}, headers=h)
        assert r.status_code == 200, r.text
    return did


def apply(client, h, did):
    return client.post(f"{P}/drives/{did}/apply", headers=h)


def shortlist(client, h, app_id):
    r = client.patch(f"{P}/applications/{app_id}/status", json={"status": "shortlisted"}, headers=h)
    assert r.status_code == 200, r.text


def mk_round(client, h, did, name="Technical", rtype="technical_interview"):
    r = client.post(f"{R}/drives/{did}/rounds", json={"name": name, "round_type": rtype}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add(client, h, rid, app_ids):
    r = client.post(f"{R}/rounds/{rid}/candidates", json={"application_ids": app_ids}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def cands(client, h, rid):
    r = client.get(f"{R}/rounds/{rid}/candidates", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def slot(start: datetime, minutes=30, mode="offline", **kw):
    body = dict(scheduled_start=iso(start), scheduled_end=iso(start + timedelta(minutes=minutes)), mode=mode)
    if mode == "offline":
        body["venue"] = "Block A, Room 101"
    else:
        body["meeting_url"] = "https://meet.example.com/abc"
    body.update(kw)
    return body


def pipeline(client, w, session):
    """Verified company, published drive, s1 applied and shortlisted."""
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid)
    r = apply(client, w["h_s1"], did)
    assert r.status_code == 201, r.text
    app_id = r.json()["id"]
    shortlist(client, h, app_id)
    return cid, did, app_id


def journey(client, h):
    r = client.get(f"{R}/me/journey", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def notifications(session, user, type_=None):
    stmt = select(models.Notification).where(models.Notification.user_id == user.id)
    if type_:
        stmt = stmt.where(models.Notification.type == type_)
    session.expire_all()
    return list(session.scalars(stmt))


def events(session, entity_type, entity_id):
    session.expire_all()
    return list(
        session.scalars(
            select(models.PlacementActivityEvent)
            .where(models.PlacementActivityEvent.entity_type == entity_type,
                   models.PlacementActivityEvent.entity_id == entity_id)
            .order_by(models.PlacementActivityEvent.id)
        )
    )


def recruiter_login(client, w, cid, email="hr@acme.example.com"):
    h = w["h_tpo"]
    r = client.post(f"{R}/companies/{cid}/recruiters",
                    json={"full_name": "Hari HR", "email": email, "designation": "Talent Lead"}, headers=h)
    assert r.status_code == 201, r.text
    contact_id = r.json()["id"]
    r = client.post(f"{R}/recruiters/{contact_id}/invite", json={"expires_in_days": 7}, headers=h)
    assert r.status_code == 201, r.text
    token = parse_qs(urlsplit(r.json()["accept_path"]).query)["token"][0]
    r = client.post("/v1/recruiters/accept-invite", json={"token": token, "full_name": "Hari HR", "password": "secret123"})
    assert r.status_code == 200, r.text
    login = client.post("/auth/login", data={"username": email, "password": "secret123"})
    assert login.status_code == 200, login.text
    return contact_id, {"Authorization": f"Bearer {login.json()['access_token']}"}


# =============================================================================
# Scenario I - flag off / gate
# =============================================================================
ROUTES = [
    ("get", "/access"), ("get", "/companies"), ("post", "/companies"), ("get", "/drives"), ("get", "/offers"),
    ("get", "/placements"), ("get", "/reports/summary"), ("get", "/me/journey"), ("get", "/recruiter/drives"),
    ("get", "/notifications/log"), ("get", "/department-access"),
]


def _call(client, method, path, h):
    return getattr(client, method)(f"{R}{path}", headers=h, **({"json": {}} if method != "get" else {}))


def test_flag_off_every_route_404(client, w, monkeypatch, ca07):
    for who in ("h_tpo", "h_s1", "h_admin", "h_hod"):
        for method, path in ROUTES:
            assert _call(client, method, path, w[who]).status_code == 404, (who, path)
    # CA-07 listed but Placement Hub v2 off -> still off (D1).
    ca07(w["a"], v2=False)
    assert client.get(f"{R}/access", headers=w["h_tpo"]).status_code == 404
    # Switch on, institute not listed -> off.
    ca07(w["a"], ca07_list=False)
    assert client.get(f"{R}/access", headers=w["h_tpo"]).status_code == 404
    ca07(w["a"])
    assert client.get(f"{R}/access", headers=w["h_tpo"]).status_code == 200
    assert client.get(f"{R}/access", headers=w["h_tpo_b"]).status_code == 404  # B not listed
    assert client.get("/recruitment/access", headers=w["h_tpo"]).status_code == 200  # unversioned alias


def test_flag_off_existing_offer_flow_unchanged(client, w, session, ca07):
    """CA-07 off: the legacy response route keeps its old behaviour (an offer past
    its date can still be answered) and no CA-07 rows are written."""
    ca07(w["a"])
    cid, did, app_id = pipeline(client, w, session)
    r = client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": ist_today().isoformat()},
                    headers=w["h_tpo"])
    assert r.status_code == 201, r.text
    offer_id = r.json()["id"]
    settings.PLACEMENT_RECRUITMENT_ENABLED = False  # monkeypatched attr; restored by the fixture
    offer = session.get(models.Offer, offer_id)
    offer.expires_on = ist_today() - timedelta(days=3)
    session.commit()
    r = client.patch(f"/v1/recruiters/offers/{offer_id}/respond", json={"accept": True}, headers=w["h_s1"])
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    session.expire_all()
    assert session.scalar(select(models.PlacementRecord).where(models.PlacementRecord.offer_id == offer_id)) is None


# =============================================================================
# Scenario H - role permissions
# =============================================================================
def test_role_matrix(client, w, ca07):
    ca07(w["a"], w["b"])
    manager_routes = [("get", "/companies"), ("post", "/companies"), ("get", "/drives"), ("post", "/drives"),
                      ("get", "/offers"), ("post", "/offers"), ("get", "/notifications/log"),
                      ("post", "/placements/sync"), ("get", "/department-access")]
    for who in ("h_s1", "h_hod", "h_teacher"):
        for method, path in manager_routes:
            assert _call(client, method, path, w[who]).status_code == 403, (who, path)
    for who in ("h_tpo", "h_admin", "h_hod"):
        assert client.get(f"{R}/me/journey", headers=w[who]).status_code == 403
        assert client.get(f"{R}/recruiter/drives", headers=w[who]).status_code == 403
    # Reports: managers yes, teacher without a grant / students no.
    assert client.get(f"{R}/reports/summary", headers=w["h_tpo"]).status_code == 200
    assert client.get(f"{R}/reports/summary", headers=w["h_admin"]).status_code == 200
    for who in ("h_teacher", "h_hod", "h_s1"):
        assert client.get(f"{R}/reports/summary", headers=w[who]).status_code == 403
    acc = client.get(f"{R}/access", headers=w["h_admin"]).json()
    # Policy G: an admin keeps full rights but is NOT the read-only principal role.
    assert acc["can_manage"] and acc["is_admin"] and not acc["is_principal"] and acc["can_see_packages"]
    acc = client.get(f"{R}/access", headers=w["h_s1"]).json()
    assert acc["is_student"] and not acc["can_manage"]
    # Students cannot set eligibility / scores: unknown fields are refused.
    assert client.post(f"{R}/me/offers/1/respond", json={"accept": True, "status": "accepted"},
                       headers=w["h_s1"]).status_code == 422


# =============================================================================
# Module A/B - companies and recruiter records
# =============================================================================
def test_company_create_search_verify_activate_history(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h, "Acme Corp", verify=False)
    assert client.post(f"{R}/companies", json={"company_name": "ACME corp"}, headers=h).status_code == 409
    mk_company(client, h, "Globex", verify=False)
    rows = client.get(f"{R}/companies?q=acm", headers=h).json()
    assert [r["company_name"] for r in rows] == ["Acme Corp"] and rows[0]["verification_status"] == "pending"
    assert client.get(f"{R}/companies?q=%25", headers=h).json() == []
    # Rejection needs a reason.
    assert client.post(f"{R}/companies/{cid}/verification", json={"status": "rejected"}, headers=h).status_code == 422
    r = client.post(f"{R}/companies/{cid}/verification", json={"status": "rejected", "note": "Unregistered"}, headers=h)
    assert r.status_code == 200 and r.json()["verification_status"] == "rejected"
    assert client.post(f"{R}/companies/{cid}/verification", json={"status": "rejected", "note": "x"},
                       headers=h).status_code == 409
    r = client.post(f"{R}/companies/{cid}/verification", json={"status": "verified"}, headers=w["h_admin"])
    assert r.status_code == 200 and r.json()["verified_by_name"] == "Principal A"
    assert [x["company_name"] for x in client.get(f"{R}/companies?verification=verified", headers=h).json()] == ["Acme Corp"]
    # Deactivate needs a reason and suspends portal access.
    assert client.post(f"{R}/companies/{cid}/active", json={"active": False}, headers=h).status_code == 422
    r = client.post(f"{R}/companies/{cid}/active", json={"active": False, "reason": "Blacklisted"}, headers=h)
    assert r.status_code == 200 and r.json()["is_active"] is False and r.json()["portal_status"] == "suspended"
    assert [x["company_name"] for x in client.get(f"{R}/companies?active=false", headers=h).json()] == ["Acme Corp"]
    r = client.post(f"{R}/companies/{cid}/active", json={"active": True}, headers=h)
    assert r.json()["is_active"] is True and r.json()["portal_status"] == "pending"
    r = client.put(f"{R}/companies/{cid}", json={"company_name": "Acme Corp", "headquarters": "Pune",
                                                 "contact_email": "HR@Acme.example.com"}, headers=h)
    assert r.status_code == 200 and r.json()["contact_email"] == "hr@acme.example.com"
    hist = client.get(f"{R}/companies/{cid}/history", headers=h).json()
    assert [e["action"] for e in hist] == ["created", "verification", "verification", "deactivated", "activated", "updated"]
    assert hist[1]["note"] == "Unregistered" and hist[2]["from_value"] == "rejected"
    # Validation: bad website, unknown field.
    assert client.post(f"{R}/companies", json={"company_name": "X", "website": "javascript:alert(1)"},
                       headers=h).status_code == 422
    assert client.post(f"{R}/companies", json={"company_name": "X", "tenant_id": 2}, headers=h).status_code == 422


def test_recruiter_records_invite_login_and_deactivation(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h, verify=False)
    r = client.post(f"{R}/companies/{cid}/recruiters", json={"full_name": "Hari HR", "email": "hr@acme.example.com"},
                    headers=h)
    assert r.status_code == 201 and r.json()["has_login"] is False  # a record never grants login (D3)
    contact_id = r.json()["id"]
    assert client.post(f"{R}/companies/{cid}/recruiters", json={"full_name": "Dup", "email": "HR@acme.example.com"},
                       headers=h).status_code == 409
    # No login invite until the company is verified.
    assert client.post(f"{R}/recruiters/{contact_id}/invite", json={}, headers=h).status_code == 409
    client.post(f"{R}/companies/{cid}/verification", json={"status": "verified"}, headers=h)
    # Full invite flow through the existing accept-invite route.
    r = client.post(f"{R}/recruiters/{contact_id}/invite", json={"expires_in_days": 7}, headers=h)
    assert r.status_code == 201, r.text
    assert client.post(f"{R}/recruiters/{contact_id}/invite", json={}, headers=h).status_code == 409  # pending invite
    token = parse_qs(urlsplit(r.json()["accept_path"]).query)["token"][0]
    assert client.post("/v1/recruiters/accept-invite",
                       json={"token": token, "full_name": "Hari HR", "password": "secret123"}).status_code == 200
    login = client.post("/auth/login", data={"username": "hr@acme.example.com", "password": "secret123"})
    h_rec = {"Authorization": f"Bearer {login.json()['access_token']}"}
    row = client.get(f"{R}/recruiters?company_id={cid}", headers=h).json()[0]
    assert row["has_login"] is True and row["login_active"] is True
    assert client.get(f"{R}/recruiter/drives", headers=h_rec).status_code == 200
    assert client.post(f"{R}/recruiters/{contact_id}/invite", json={}, headers=h).status_code == 409  # has login
    # Linked login e-mail cannot be changed here.
    assert client.put(f"{R}/recruiters/{contact_id}", json={"full_name": "Hari", "email": "new@acme.example.com"},
                      headers=h).status_code == 409
    # Deactivating the record deactivates the login immediately.
    r = client.post(f"{R}/recruiters/{contact_id}/active", json={"active": False, "reason": "Left the company"}, headers=h)
    assert r.status_code == 200 and r.json()["login_active"] is False
    assert client.get(f"{R}/recruiter/drives", headers=h_rec).status_code == 401
    client.post(f"{R}/recruiters/{contact_id}/active", json={"active": True}, headers=h)
    assert client.get(f"{R}/recruiter/drives", headers=h_rec).status_code == 200
    # Company deactivation suspends the portal for its recruiters.
    client.post(f"{R}/companies/{cid}/active", json={"active": False, "reason": "Paused"}, headers=h)
    assert client.get(f"{R}/recruiter/drives", headers=h_rec).status_code == 403
    assert client.get("/v1/recruiters/me/drives", headers=h_rec).status_code == 403
    detail = client.get(f"{R}/companies/{cid}", headers=h).json()
    assert detail["portal_accounts"] == 1 and len(detail["portal_logins"]) == 1
    assert [e["action"] for e in client.get(f"{R}/recruiters/{contact_id}/history", headers=h).json()] == [
        "created", "invited", "deactivated", "activated"]


# =============================================================================
# Module C/D - drives and eligibility (Scenarios B, C, D)
# =============================================================================
def test_drive_publish_requires_verified_active_company(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h, verify=False)
    did = mk_drive(client, h, cid, publish=False)
    r = client.post(f"{R}/drives/{did}/lifecycle", json={"to": "published"}, headers=h)
    assert r.status_code == 409 and "verified" in r.json()["detail"]
    # The v2 lifecycle route enforces the same rule (no bypass).
    assert client.post(f"{P}/drives/{did}/lifecycle", json={"to": "published"}, headers=h).status_code == 409
    # A v2 draft without a company cannot be published while CA-07 is on.
    r = client.post(f"{P}/drives", json={"company_name": "NoCo", "role_title": "X", "settings": {}}, headers=h)
    v2_id = r.json()["drive"]["id"]
    assert client.post(f"{P}/drives/{v2_id}/lifecycle", json={"to": "published"}, headers=h).status_code == 409
    client.post(f"{R}/companies/{cid}/verification", json={"status": "verified"}, headers=h)
    r = client.post(f"{R}/drives/{did}/lifecycle", json={"to": "published"}, headers=h)
    assert r.status_code == 200 and r.json()["settings"]["lifecycle"] == "published"
    d = client.get(f"{R}/drives/{did}", headers=h).json()
    assert d["company_verified"] and d["vacancies"] == 3 and d["employment_type"] == "full_time"
    # Cancel needs a reason; it is stored and in the history.
    assert client.post(f"{R}/drives/{did}/lifecycle", json={"to": "cancelled"}, headers=h).status_code == 422
    r = client.post(f"{R}/drives/{did}/lifecycle", json={"to": "cancelled", "reason": "Company withdrew"}, headers=h)
    assert r.status_code == 200 and r.json()["cancel_reason"] == "Company withdrew"
    hist = client.get(f"{R}/drives/{did}/history", headers=h).json()
    assert [(e["action"], e["to_value"]) for e in hist] == [("created", "draft"), ("lifecycle", "published"),
                                                             ("lifecycle", "cancelled")]
    assert hist[-1]["note"] == "Company withdrew"
    # Rejected company: no new drive.
    bad = mk_company(client, h, "Shady Ltd", verify=False)
    client.post(f"{R}/companies/{bad}/verification", json={"status": "rejected", "note": "Fake"}, headers=h)
    assert client.post(f"{R}/drives", json=drive_body(bad), headers=h).status_code == 409
    assert [x["id"] for x in client.get(f"{R}/drives?lifecycle=cancelled", headers=h).json()] == [did]


def test_scenario_b_ineligible_student_blocked_with_reason(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid, settings={"department_ids": [w["cse"].id]})
    elig = client.get(f"{P}/drives/{did}/my-eligibility", headers=w["h_s3"]).json()
    assert elig["eligible"] is False
    assert any(r["criterion"] == "Department" and not r["passed"] for r in elig["reasons"])
    r = apply(client, w["h_s3"], did)
    assert r.status_code == 403 and "Department" in r.json()["detail"]
    assert apply(client, w["h_s1"], did).status_code == 201
    # Client-supplied eligibility is never trusted: the apply route takes no body fields that matter.
    assert session.scalar(select(models.Application).where(models.Application.student_id == w["s3"].id)) is None


def test_academic_status_criterion_and_snapshot(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    year = models.AcademicYear(tenant_id=w["a"].id, name="2026-27", start_date=date(2026, 7, 1),
                               end_date=date(2027, 6, 30), status="active", is_current=True)
    session.add(year)
    session.commit()
    batch = models.Batch(tenant_id=w["a"].id, department_id=w["cse"].id, name="CSE 2023", program="B.Tech",
                         admission_year=2023, program_years=4)
    session.add(batch)
    session.commit()
    session.add(models.StudentEnrollment(tenant_id=w["a"].id, student_id=w["s1"].id, batch_id=batch.id,
                                         academic_year_id=year.id, section_id=w["sec"].id, year_of_study=4,
                                         semester_number=7, status="active"))
    session.commit()
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid, require_active_enrollment=True)
    r = apply(client, w["h_s2"], did)  # no enrolment recorded -> not treated as eligible
    assert r.status_code == 403 and "Academic status" in r.json()["detail"]
    r = apply(client, w["h_s1"], did)
    assert r.status_code == 201
    detail = client.get(f"{R}/applications/{r.json()['id']}", headers=h).json()
    snap = detail["snapshot"]
    assert snap["eligible"] is True and any(x["criterion"] == "Academic status" and x["passed"] for x in snap["reasons"])
    assert set(snap["metrics"]) == {"cgpa", "attendance", "verified_skills", "verified_projects"}
    # The snapshot is not rewritten when the academic record changes later.
    session.query(models.StudentEnrollment).update({"status": "graduated"})
    session.commit()
    again = client.get(f"{R}/applications/{r.json()['id']}", headers=h).json()["snapshot"]
    assert again == snap
    # The v2 TPO eligibility list shows the same criterion (one engine).
    rows = client.get(f"{P}/drives/{did}/eligibility", headers=h).json()
    s1row = next(x for x in rows if x["student_id"] == w["s1"].id)
    assert s1row["eligible"] is False and "Academic status" in [x["criterion"] for x in s1row["reasons"] if not x["passed"]]


def test_scenario_c_duplicate_application(client, w, session, ca07):
    ca07(w["a"])
    cid = mk_company(client, w["h_tpo"])
    did = mk_drive(client, w["h_tpo"], cid)
    assert apply(client, w["h_s1"], did).status_code == 201
    r = apply(client, w["h_s1"], did)
    assert r.status_code == 409
    assert client.post(f"/v1/drives/{did}/apply", headers=w["h_s1"]).status_code == 409  # legacy route too
    assert len(list(session.scalars(select(models.Application.id).where(models.Application.drive_id == did)))) == 1


def test_scenario_d_deadline_and_unpublished(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)
    draft = mk_drive(client, h, cid, publish=False)
    assert apply(client, w["h_s1"], draft).status_code == 404  # drafts are invisible
    closes = _now() + timedelta(hours=2)
    did = mk_drive(client, h, cid, settings={"applications_open_at": iso(_now() - timedelta(days=1)),
                                             "applications_close_at": iso(closes)})
    real_now = pm._now
    monkeypatch.setattr(pm, "_now", lambda: closes + timedelta(minutes=1))  # server clock past the deadline
    r = apply(client, w["h_s1"], did)
    assert r.status_code == 400 and "closed" in r.json()["detail"]
    monkeypatch.setattr(pm, "_now", real_now)
    cancelled = mk_drive(client, h, cid)
    client.post(f"{R}/drives/{cancelled}/lifecycle", json={"to": "cancelled", "reason": "x"}, headers=h)
    assert apply(client, w["h_s1"], cancelled).status_code == 400


def test_no_applications_after_company_deactivated_or_unverified(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid)
    client.post(f"{R}/companies/{cid}/active", json={"active": False, "reason": "Paused"}, headers=h)
    r = apply(client, w["h_s1"], did)
    assert r.status_code == 400 and "not accepting" in r.json()["detail"]
    client.post(f"{R}/companies/{cid}/active", json={"active": True}, headers=h)
    client.post(f"{R}/companies/{cid}/verification", json={"status": "pending"}, headers=h)
    assert apply(client, w["h_s1"], did).status_code == 400
    client.post(f"{R}/companies/{cid}/verification", json={"status": "verified"}, headers=h)
    assert apply(client, w["h_s1"], did).status_code == 201


def test_drive_edit_locks_criteria_once_applications_exist(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid)
    assert apply(client, w["h_s1"], did).status_code == 201
    r = client.put(f"{R}/drives/{did}", json=drive_body(cid, min_cgpa=8.0), headers=h)
    assert r.status_code == 409 and "min_cgpa" in r.json()["detail"]
    r = client.put(f"{R}/drives/{did}", json=drive_body(cid, settings={"department_ids": [w["me"].id]}), headers=h)
    assert r.status_code == 409 and "department_ids" in r.json()["detail"]
    other = mk_company(client, h, "Globex")
    assert client.put(f"{R}/drives/{did}", json=drive_body(other), headers=h).status_code == 409
    r = client.put(f"{R}/drives/{did}", json=drive_body(cid, description="New JD", vacancies=5), headers=h)
    assert r.status_code == 200 and r.json()["vacancies"] == 5 and r.json()["description"] == "New JD"
    assert client.get(f"{R}/drives/{did}/history", headers=h).json()[-1]["details"]["fields"] == ["description",
                                                                                                    "vacancies"]


# =============================================================================
# Modules G/H - interviews and results (Scenario E)
# =============================================================================
def test_scenario_e_schedule_reschedule_cancel_conflicts(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid, did, app_id = pipeline(client, w, session)
    r2 = apply(client, w["h_s2"], did).json()["id"]  # applied, not shortlisted
    rid = mk_round(client, h, did, "Aptitude", "aptitude")
    res = add(client, h, rid, [app_id, r2, 999999])
    assert [x["ok"] for x in res] == [True, False, False]
    assert "shortlist" in res[1]["detail"]
    cand = cands(client, h, rid)[0]
    assert client.put(f"{R}/candidates/{cand['id']}/schedule", json=slot(_now() - timedelta(hours=1)),
                      headers=h).status_code == 422  # past
    assert client.put(f"{R}/candidates/{cand['id']}/schedule", json=slot(_now() + timedelta(days=1), mode="online",
                                                                         meeting_url=None), headers=h).status_code == 422
    start = (_now() + timedelta(days=2)).replace(microsecond=0)
    r = client.put(f"{R}/candidates/{cand['id']}/schedule", json=slot(start, interviewer_names="Dr. Rao"), headers=h)
    assert r.status_code == 200 and r.json()["schedule_status"] == "scheduled" and r.json()["version"] == 2
    j = journey(client, w["h_s1"])
    assert j["upcoming_interviews"][0]["venue"] == "Block A, Room 101"
    assert j["applications"][0]["stage"] == "in_interview"
    assert "interviewer_names" not in j["upcoming_interviews"][0]
    assert len(notifications(session, w["s1"], "interview_scheduled")) == 1
    # Other students never see it.
    assert journey(client, w["h_s2"])["upcoming_interviews"] == []
    # Reschedule needs a reason; stale version refused.
    later = start + timedelta(days=1)
    assert client.put(f"{R}/candidates/{cand['id']}/schedule", json=slot(later), headers=h).status_code == 422
    assert client.put(f"{R}/candidates/{cand['id']}/schedule", json=slot(later, reason="Panel busy", expected_version=1),
                      headers=h).status_code == 409
    r = client.put(f"{R}/candidates/{cand['id']}/schedule", json=slot(later, reason="Panel busy", expected_version=2),
                   headers=h)
    assert r.status_code == 200
    assert journey(client, w["h_s1"])["upcoming_interviews"][0]["scheduled_start"].startswith(later.date().isoformat())
    assert len(notifications(session, w["s1"], "interview_rescheduled")) == 1
    hist = client.get(f"{R}/candidates/{cand['id']}/history", headers=h).json()
    assert [e["action"] for e in hist] == ["added", "scheduled", "rescheduled"]
    assert hist[-1]["details"]["old"]["start"].startswith(start.date().isoformat()) and hist[-1]["note"] == "Panel busy"
    # Conflict: another drive's interview for the same student at an overlapping time.
    did2 = mk_drive(client, h, cid, role_title="Analyst")
    app2 = apply(client, w["h_s1"], did2).json()["id"]
    shortlist(client, h, app2)
    rid2 = mk_round(client, h, did2)
    add(client, h, rid2, [app2])
    c2 = cands(client, h, rid2)[0]
    r = client.put(f"{R}/candidates/{c2['id']}/schedule", json=slot(later + timedelta(minutes=10)), headers=h)
    assert r.status_code == 409 and "already has an interview" in r.json()["detail"]
    assert client.put(f"{R}/candidates/{c2['id']}/schedule", json=slot(later + timedelta(hours=2)),
                      headers=h).status_code == 200
    # Cancel.
    r = client.post(f"{R}/candidates/{cand['id']}/cancel", json={"reason": "Drive postponed"}, headers=h)
    assert r.status_code == 200 and r.json()["schedule_status"] == "cancelled"
    assert len(notifications(session, w["s1"], "interview_cancelled")) == 1
    assert client.post(f"{R}/candidates/{cand['id']}/cancel", json={"reason": "again"}, headers=h).status_code == 409


def test_results_publish_confidentiality_correction_and_next_round(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid, did, a1 = pipeline(client, w, session)
    a2 = apply(client, w["h_s2"], did).json()["id"]
    shortlist(client, h, a2)
    r1 = mk_round(client, h, did, "Aptitude", "aptitude")
    r2 = mk_round(client, h, did, "HR", "hr_interview")
    add(client, h, r1, [a1, a2])
    c1, c2 = sorted(cands(client, h, r1), key=lambda c: c["application_id"])
    start = _now() + timedelta(days=1)
    client.put(f"{R}/candidates/{c1['id']}/schedule", json=slot(start), headers=h)
    client.put(f"{R}/candidates/{c2['id']}/schedule", json=slot(start + timedelta(hours=1)), headers=h)
    # Absent cannot pass.
    client.put(f"{R}/candidates/{c2['id']}/attendance", json={"attendance": "absent"}, headers=h)
    assert client.put(f"{R}/candidates/{c2['id']}/result", json={"outcome": "passed"}, headers=h).status_code == 409
    client.put(f"{R}/candidates/{c1['id']}/attendance", json={"attendance": "present"}, headers=h)
    r = client.put(f"{R}/candidates/{c1['id']}/result",
                   json={"outcome": "passed", "score": 78, "feedback": "Strong on SQL; weak on OS", "student_remark": "Well done"},
                   headers=h)
    assert r.status_code == 200 and r.json()["result_status"] == "draft"
    client.put(f"{R}/candidates/{c2['id']}/result", json={"outcome": "failed", "feedback": "No show"}, headers=h)
    # Draft results are invisible to the student; feedback/score never visible.
    rnd = journey(client, w["h_s1"])["applications"][0]["rounds"][0]
    assert rnd["result"] is None and rnd["remark"] is None and "score" not in rnd and "feedback" not in rnd
    # Next round only for published passes.
    res = client.post(f"{R}/rounds/{r2}/candidates", json={"application_ids": [a1]}, headers=h).json()
    assert res[0]["ok"] is False and "previous round" in res[0]["detail"]
    pub = client.post(f"{R}/rounds/{r1}/publish", headers=h).json()
    assert pub == {"round_id": r1, "published": 2, "still_pending": 0}
    rnd = journey(client, w["h_s1"])["applications"][0]["rounds"][0]
    assert rnd["result"] == "passed" and rnd["remark"] == "Well done"
    assert "Strong on SQL" not in str(journey(client, w["h_s1"]))
    assert len(notifications(session, w["s1"], "round_result")) == 1
    # Publishing again sends nothing new (dedupe).
    assert client.post(f"{R}/rounds/{r1}/publish", headers=h).json()["published"] == 0
    assert len(notifications(session, w["s1"], "round_result")) == 1
    # Published results are final: drafts edits refused, correction needs reason (TPO/admin).
    assert client.put(f"{R}/candidates/{c1['id']}/result", json={"outcome": "failed"}, headers=h).status_code == 409
    assert client.post(f"{R}/candidates/{c2['id']}/correct", json={"outcome": "passed", "reason": "x"},
                       headers=h).status_code == 409  # still absent
    assert client.post(f"{R}/candidates/{c1['id']}/correct", json={"outcome": "failed"}, headers=h).status_code == 422
    r = client.post(f"{R}/candidates/{c1['id']}/correct",
                    json={"outcome": "on_hold", "score": 60, "reason": "Re-evaluation by panel"}, headers=h)
    assert r.status_code == 200 and r.json()["outcome"] == "on_hold"
    ev = [e for e in client.get(f"{R}/candidates/{c1['id']}/history", headers=h).json() if e["action"] == "result_corrected"][0]
    assert ev["details"]["old"]["outcome"] == "passed" and ev["details"]["new"]["outcome"] == "on_hold"
    assert ev["note"] == "Re-evaluation by panel"
    assert len(notifications(session, w["s1"], "round_result")) == 2
    client.post(f"{R}/candidates/{c1['id']}/correct", json={"outcome": "passed", "reason": "Panel confirmed"}, headers=h)
    res = add(client, h, r2, [a1, a2])
    assert [x["ok"] for x in res] == [True, False]
    # Reordering is locked once results are published.
    assert client.put(f"{R}/drives/{did}/rounds/order", json={"round_ids": [r2, r1]}, headers=h).status_code == 409


def test_round_reorder_and_status(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid)
    r1, r2, r3 = (mk_round(client, h, did, n) for n in ("A", "B", "C"))
    rows = client.put(f"{R}/drives/{did}/rounds/order", json={"round_ids": [r3, r1, r2]}, headers=h).json()
    assert [(r["id"], r["sequence"]) for r in rows] == [(r3, 1), (r1, 2), (r2, 3)]
    assert client.put(f"{R}/drives/{did}/rounds/order", json={"round_ids": [r1, r2]}, headers=h).status_code == 422
    assert client.post(f"{R}/rounds/{r1}/status", json={"to": "completed"}, headers=h).status_code == 409
    assert client.post(f"{R}/rounds/{r1}/status", json={"to": "in_progress"}, headers=h).status_code == 200
    assert client.post(f"{R}/rounds/{r1}/status", json={"to": "completed"}, headers=h).status_code == 200
    assert client.put(f"{R}/rounds/{r1}", json={"name": "X", "round_type": "other"}, headers=h).status_code == 409


def test_recruiter_scope_rounds_and_results(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid, did, app_id = pipeline(client, w, session)
    other_cid = mk_company(client, h, "Globex")
    other_did = mk_drive(client, h, other_cid)
    _contact, h_rec = recruiter_login(client, w, cid)
    rid = mk_round(client, h, did)
    add(client, h, rid, [app_id])
    orid = mk_round(client, h, other_did)
    drives = client.get(f"{R}/recruiter/drives", headers=h_rec).json()
    assert [d["id"] for d in drives] == [did]
    assert client.get(f"{R}/recruiter/drives/{other_did}/rounds", headers=h_rec).status_code == 404
    assert client.get(f"{R}/recruiter/rounds/{orid}/candidates", headers=h_rec).status_code == 404
    cand = client.get(f"{R}/recruiter/rounds/{rid}/candidates", headers=h_rec).json()[0]
    r = client.put(f"{R}/recruiter/candidates/{cand['id']}/result", json={"outcome": "passed", "feedback": "Good"},
                   headers=h_rec)
    assert r.status_code == 200 and r.json()["result_status"] == "draft"
    # Recruiters cannot publish, schedule, issue offers or read other modules.
    assert client.post(f"{R}/rounds/{rid}/publish", headers=h_rec).status_code == 403
    assert client.get(f"{R}/companies", headers=h_rec).status_code == 403
    assert client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": ist_today().isoformat()},
                       headers=h_rec).status_code == 403
    # Once the TPO rejects the application, the candidate disappears for the recruiter.
    client.patch(f"{P}/applications/{app_id}/status", json={"status": "rejected", "note": "x"}, headers=h)
    assert client.get(f"{R}/recruiter/rounds/{rid}/candidates", headers=h_rec).json() == []
    assert client.put(f"{R}/recruiter/candidates/{cand['id']}/result", json={"outcome": "failed"},
                      headers=h_rec).status_code == 404


# =============================================================================
# Modules I/K - offers, expiry and placement records (Scenarios A, F)
# =============================================================================
def test_scenario_a_full_successful_placement(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)                           # company created -> verified
    did = mk_drive(client, h, cid)                        # drive published
    app_id = apply(client, w["h_s1"], did).json()["id"]   # eligible student applies
    shortlist(client, h, app_id)                          # shortlisted
    r1 = mk_round(client, h, did, "Technical")
    add(client, h, r1, [app_id])
    c = cands(client, h, r1)[0]
    client.put(f"{R}/candidates/{c['id']}/schedule", json=slot(_now() + timedelta(days=1)), headers=h)
    client.put(f"{R}/candidates/{c['id']}/attendance", json={"attendance": "present"}, headers=h)
    client.put(f"{R}/candidates/{c['id']}/result", json={"outcome": "passed"}, headers=h)
    client.post(f"{R}/rounds/{r1}/publish", headers=h)    # rounds completed
    r = client.patch(f"{P}/applications/{app_id}/status", json={"status": "selected"}, headers=h)
    assert r.status_code == 200                           # selected
    exp = ist_today() + timedelta(days=5)
    r = client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": exp.isoformat(), "package_lpa": 14.5,
                                         "joining_date": (ist_today() + timedelta(days=60)).isoformat()}, headers=h)
    assert r.status_code == 201, r.text                    # offer issued
    offer = r.json()
    assert offer["can_respond"] and offer["days_left"] == 5 and offer["company_name"] == "Acme Corp"
    assert journey(client, w["h_s1"])["applications"][0]["stage"] == "offer_received"
    r = client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True, "note": "Thank you"}, headers=w["h_s1"])
    assert r.status_code == 200 and r.json()["status"] == "accepted" and r.json()["placement_record_id"]  # accepted
    j = journey(client, w["h_s1"])
    assert j["placed"] is True and j["placements"][0]["package_lpa"] == 14.5          # final record
    assert j["placements"][0]["department_name"] == "Computer Science"
    assert client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": False}, headers=w["h_s1"]).status_code == 409
    assert len(notifications(session, w["tpo"], "offer_response")) == 1
    assert len(notifications(session, w["s1"], "placement_confirmed")) == 1
    rep = client.get(f"{R}/reports/summary", headers=h).json()
    assert rep["totals"]["placed"] == 1 and rep["totals"]["offers_accepted"] == 1
    assert rep["packages"]["highest"] == 14.5 and rep["by_company"][0]["placed_students"] == 1
    assert [e["action"] for e in client.get(f"{R}/offers/{offer['id']}/history", headers=h).json()] == ["issued", "accepted"]
    # Records are unique per offer; sync creates nothing more.
    assert client.post(f"{R}/placements/sync", headers=h).json() == {"created": 0}


def test_scenario_f_offer_expiry_enforced(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    h = w["h_tpo"]
    cid, did, app_id = pipeline(client, w, session)
    today = ist_today()
    offer = client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": (today + timedelta(days=1)).isoformat()},
                        headers=h).json()
    assert offer["timezone"] == "Asia/Kolkata"
    # Warning within EXPIRY_WARNING_DAYS, only once.
    journey(client, w["h_s1"])
    journey(client, w["h_s1"])
    assert len(notifications(session, w["s1"], "offer_expiring")) == 1
    # Last valid day (inclusive, institute-local): still acceptable at 23:59 IST.
    monkeypatch.setattr(svc, "_now", lambda: at_ist(today + timedelta(days=1), 23, 59))
    assert journey(client, w["h_s1"])["offers"][0]["can_respond"] is True
    # The next local day: expired - shown, enforced, final.
    monkeypatch.setattr(svc, "_now", lambda: at_ist(today + timedelta(days=2), 0, 0))
    r = client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}, headers=w["h_s1"])
    assert r.status_code == 409 and "expired" in r.json()["detail"]
    r = client.patch(f"/v1/recruiters/offers/{offer['id']}/respond", json={"accept": True}, headers=w["h_s1"])
    assert r.status_code == 409  # the existing response route enforces it too
    session.expire_all()
    assert session.get(models.Offer, offer["id"]).status == models.OfferStatus.expired
    card = journey(client, w["h_s1"])["offers"][0]
    assert card["status"] == "expired" and card["can_respond"] is False
    assert client.post(f"{R}/offers/expiry-check", headers=h).json() == {"expired": 0, "warned": 0}  # idempotent
    assert len(notifications(session, w["s1"], "offer_expired")) == 1
    assert len(notifications(session, w["tpo"], "offer_expired")) == 1
    assert [x["status"] for x in client.get(f"{R}/offers?status=expired", headers=h).json()] == ["expired"]
    # A new offer may be issued on the same application afterwards (row reused):
    # a reason is required and the earlier terms stay in the history (D11).
    body = {"application_id": app_id, "expires_on": (today + timedelta(days=9)).isoformat(), "package_lpa": 15.0}
    assert client.post(f"{R}/offers", json=body, headers=h).status_code == 422
    r = client.post(f"{R}/offers", json={**body, "reason": "Revised terms after expiry"}, headers=h)
    assert r.status_code == 201 and r.json()["id"] == offer["id"]
    hist = client.get(f"{R}/offers/{offer['id']}/history", headers=h).json()
    assert [e["action"] for e in hist] == ["issued", "expired", "reissued"]
    assert hist[0]["details"]["terms"]["package_lpa"] == 12.0
    assert hist[2]["details"]["previous_terms"]["package_lpa"] == 12.0
    assert hist[2]["details"]["terms"]["package_lpa"] == 15.0 and hist[2]["note"] == "Revised terms after expiry"


def test_offer_rules_and_withdrawal(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid)
    app_id = apply(client, w["h_s1"], did).json()["id"]
    exp = (ist_today() + timedelta(days=3)).isoformat()
    assert client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": exp}, headers=h).status_code == 409
    shortlist(client, h, app_id)
    past = (ist_today() - timedelta(days=1)).isoformat()
    assert client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": past}, headers=h).status_code == 422
    assert client.post(f"{R}/offers", json={"application_id": app_id}, headers=h).status_code == 422
    client.post(f"{R}/companies/{cid}/active", json={"active": False, "reason": "Paused"}, headers=h)
    assert client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": exp}, headers=h).status_code == 409
    client.post(f"{R}/companies/{cid}/active", json={"active": True}, headers=h)
    offer = client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": exp}, headers=h).json()
    assert client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": exp}, headers=h).status_code == 409
    r = client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True, "expected_status": "accepted"},
                    headers=w["h_s1"])
    assert r.status_code == 409  # stale view
    assert client.post(f"{R}/offers/{offer['id']}/withdraw", json={"reason": "Headcount frozen"}, headers=h).status_code == 200
    assert client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 409
    assert client.post(f"{R}/offers/{offer['id']}/withdraw", json={"reason": "again"}, headers=h).status_code == 409
    # Another student's offer is invisible.
    assert client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}, headers=w["h_s2"]).status_code == 404


def test_recruiter_portal_offer_rules_when_on(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid, did, app_id = pipeline(client, w, session)
    _c, h_rec = recruiter_login(client, w, cid)
    body = {"application_id": app_id}
    assert client.post("/v1/recruiters/me/offers", json=body, headers=h_rec).status_code == 422  # deadline required
    body["expires_on"] = (ist_today() + timedelta(days=4)).isoformat()
    r = client.post("/v1/recruiters/me/offers", json=body, headers=h_rec)
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    assert client.patch(f"/v1/recruiters/me/offers/{oid}/withdraw", headers=h_rec).status_code == 200
    assert [e["action"] for e in client.get(f"{R}/offers/{oid}/history", headers=h).json()] == ["issued", "withdrawn"]


def test_placement_record_correction_sync_and_double_counting(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid = mk_company(client, h)
    gid = mk_company(client, h, "Globex")
    d1 = mk_drive(client, h, cid)
    d2 = mk_drive(client, h, gid, package_lpa=20.0)
    exp = (ist_today() + timedelta(days=3)).isoformat()
    offers = []
    for did in (d1, d2):
        aid = apply(client, w["h_s1"], did).json()["id"]
        shortlist(client, h, aid)
        offers.append(client.post(f"{R}/offers", json={"application_id": aid, "expires_on": exp}, headers=h).json())
    # Policy C: one active accepted offer; the second needs an approved upgrade.
    assert client.post(f"{R}/me/offers/{offers[0]['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 200
    r = client.post(f"{R}/me/offers/{offers[1]['id']}/respond", json={"accept": True}, headers=w["h_s1"])
    assert r.status_code == 409 and "approve" in r.json()["detail"]
    r = client.post(f"{R}/offers/{offers[1]['id']}/upgrade-approval", json={"reason": "Better offer"}, headers=h)
    assert r.status_code == 200 and r.json()["upgrade_approved"] and r.json()["has_other_accepted_offer"]
    assert client.post(f"{R}/me/offers/{offers[1]['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 200
    statuses = {o["id"]: o["status"] for o in client.get(f"{R}/offers", headers=h).json()}
    assert statuses[offers[0]["id"]] == "revoked" and statuses[offers[1]["id"]] == "accepted"
    rep = client.get(f"{R}/reports/summary", headers=h).json()
    assert rep["totals"]["placed"] == 1 and rep["totals"]["offers_accepted"] == 1       # one active placement
    assert rep["packages"]["highest"] == 20.0 and rep["packages"]["students_with_package"] == 1
    recs = client.get(f"{R}/placements", headers=h).json()
    assert sorted(r["status"] for r in recs) == ["cancelled", "confirmed"]
    active = next(r for r in recs if r["status"] == "confirmed")
    rid = active["id"]
    body = {"role_title": active["role_title"], "package_lpa": 21.0, "joining_date": None, "location": None,
            "notes": None, "reason": "", "expected_version": active["version"]}
    assert client.put(f"{R}/placements/{rid}", json=body, headers=h).status_code == 422
    body["reason"] = "Revised offer letter"
    r = client.put(f"{R}/placements/{rid}", json=body, headers=h)
    assert r.status_code == 200 and r.json()["package_lpa"] == 21.0 and r.json()["version"] == active["version"] + 1
    ev = client.get(f"{R}/placements/{rid}/history", headers=h).json()[-1]
    assert ev["action"] == "corrected" and ev["details"]["old"]["package_lpa"] != 21.0
    assert client.put(f"{R}/placements/{rid}", json=body, headers=h).status_code == 409  # stale version
    body["expected_version"] = active["version"] + 1
    assert client.put(f"{R}/placements/{rid}", json=body, headers=h).status_code == 409  # nothing to correct
    # The correction reaches the report (records are the source of truth).
    assert client.get(f"{R}/reports/summary", headers=h).json()["packages"]["highest"] == 21.0
    # An offer accepted before CA-07 was enabled gets its record via sync.
    settings.PLACEMENT_RECRUITMENT_ENABLED = False
    did3 = models.Drive(tenant_id=w["a"].id, company_name="Acme Corp", role_title="Ops", is_open=True, recruiter_id=cid)
    session.add(did3)
    session.commit()
    a3 = models.Application(tenant_id=w["a"].id, drive_id=did3.id, student_id=w["s2"].id,
                            status=models.ApplicationStatus.selected)
    session.add(a3)
    session.commit()
    session.add(models.Offer(tenant_id=w["a"].id, application_id=a3.id, recruiter_id=cid, drive_id=did3.id,
                             student_id=w["s2"].id, role_title="Ops", status=models.OfferStatus.accepted))
    session.commit()
    settings.PLACEMENT_RECRUITMENT_ENABLED = True
    assert client.post(f"{R}/placements/sync", headers=h).json() == {"created": 1}
    assert client.post(f"{R}/placements/sync", headers=h).json() == {"created": 0}


# =============================================================================
# Module L - HOD / principal scope
# =============================================================================
def test_hod_department_scope(client, w, session, ca07):
    ca07(w["a"], w["b"])
    h = w["h_tpo"]
    # Policy F: TPO/admin grant; teachers and students cannot; only to an active
    # teacher; only own-institute departments.
    body = {"user_id": w["hod"].id, "department_id": w["cse"].id}
    for who in ("h_teacher", "h_s1", "h_hod"):
        assert client.post(f"{R}/department-access", json=body, headers=w[who]).status_code == 403
    assert client.post(f"{R}/department-access", json={"user_id": w["s1"].id, "department_id": w["cse"].id},
                       headers=w["h_admin"]).status_code == 422
    assert client.post(f"{R}/department-access", json={"user_id": w["hod"].id, "department_id": w["dept_b"].id},
                       headers=w["h_admin"]).status_code == 422
    assert client.post(f"{R}/department-access", json=body, headers=h).status_code == 201  # TPO grants
    assert client.post(f"{R}/department-access", json=body, headers=w["h_admin"]).status_code == 409
    cid = mk_company(client, h)
    exp = (ist_today() + timedelta(days=3)).isoformat()
    for who in ("h_s1", "h_s3"):  # CSE and ME placements
        did = mk_drive(client, h, cid, role_title=f"Role {who}")
        aid = apply(client, w[who], did).json()["id"]
        shortlist(client, h, aid)
        oid = client.post(f"{R}/offers", json={"application_id": aid, "expires_on": exp}, headers=h).json()["id"]
        client.post(f"{R}/me/offers/{oid}/respond", json={"accept": True}, headers=w[who])
    rep = client.get(f"{R}/reports/summary", headers=w["h_hod"]).json()
    assert rep["scope"]["department_ids"] == [w["cse"].id] and rep["totals"]["placed"] == 1
    assert [d["department_name"] for d in rep["by_department"]] == ["Computer Science"]
    assert client.get(f"{R}/reports/summary?department_id={w['me'].id}", headers=w["h_hod"]).status_code == 403
    recs = client.get(f"{R}/placements", headers=w["h_hod"]).json()
    assert [r["department_name"] for r in recs] == ["Computer Science"]
    assert all("package_lpa" not in r and "notes" not in r for r in recs)  # Policy F: no individual package
    me_rec = client.get(f"{R}/placements", headers=h).json()
    me_id = next(r["id"] for r in me_rec if r["department_name"] == "Mechanical")
    assert client.get(f"{R}/placements/{me_id}", headers=w["h_hod"]).status_code == 404
    assert client.put(f"{R}/placements/{me_id}", json={}, headers=w["h_hod"]).status_code in (403, 422)
    assert client.get(f"{R}/reports/summary", headers=w["h_teacher"]).status_code == 403
    full = client.get(f"{R}/reports/summary", headers=w["h_admin"]).json()  # admin keeps institute-wide access
    assert full["totals"]["placed"] == 2 and full["scope"]["institute_wide"] is True
    viewer_id = client.get(f"{R}/department-access", headers=h).json()[0]["id"]
    assert client.delete(f"{R}/department-access/{viewer_id}", headers=w["h_admin"]).status_code == 204
    assert client.get(f"{R}/reports/summary", headers=w["h_hod"]).status_code == 403


# =============================================================================
# Scenario G - tenant isolation
# =============================================================================
def test_scenario_g_tenant_isolation(client, w, session, ca07):
    ca07(w["a"], w["b"])
    h = w["h_tpo"]
    cid, did, app_id = pipeline(client, w, session)
    rid = mk_round(client, h, did)
    add(client, h, rid, [app_id])
    cand_id = cands(client, h, rid)[0]["id"]
    contact = client.post(f"{R}/companies/{cid}/recruiters", json={"full_name": "X", "email": "x@acme.example.com"},
                          headers=h).json()["id"]
    exp = (ist_today() + timedelta(days=3)).isoformat()
    oid = client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": exp}, headers=h).json()["id"]
    client.post(f"{R}/me/offers/{oid}/respond", json={"accept": True}, headers=w["h_s1"])
    rec_id = client.get(f"{R}/placements", headers=h).json()[0]["id"]
    hb = w["h_tpo_b"]
    for method, path, body in (
        ("get", f"/companies/{cid}", None), ("put", f"/companies/{cid}", {"company_name": "Hijack"}),
        ("post", f"/companies/{cid}/verification", {"status": "rejected", "note": "x"}),
        ("post", f"/companies/{cid}/active", {"active": False, "reason": "x"}),
        ("get", f"/companies/{cid}/history", None), ("get", f"/companies/{cid}/recruiters", None),
        ("put", f"/recruiters/{contact}", {"full_name": "Y", "email": "y@x.example.com"}),
        ("post", f"/recruiters/{contact}/active", {"active": False, "reason": "x"}),
        ("get", f"/drives/{did}", None), ("put", f"/drives/{did}", drive_body(cid)),
        ("post", f"/drives/{did}/lifecycle", {"to": "closed"}), ("get", f"/drives/{did}/rounds", None),
        ("post", f"/drives/{did}/rounds", {"name": "x", "round_type": "other"}),
        ("get", f"/applications/{app_id}", None), ("get", f"/rounds/{rid}/candidates", None),
        ("post", f"/rounds/{rid}/publish", None), ("put", f"/candidates/{cand_id}/result", {"outcome": "failed"}),
        ("put", f"/candidates/{cand_id}/schedule", slot(_now() + timedelta(days=1))),
        ("post", f"/offers/{oid}/withdraw", {"reason": "x"}), ("get", f"/offers/{oid}/history", None),
        ("get", f"/placements/{rec_id}", None), ("get", f"/placements/{rec_id}/history", None),
    ):
        kw = {"json": body} if body is not None else {}
        assert getattr(client, method)(f"{R}{path}", headers=hb, **kw).status_code == 404, path
    # B's own lists contain nothing of A.
    for path in ("/companies", "/drives", "/offers", "/placements", "/recruiters", "/notifications/log"):
        assert client.get(f"{R}{path}", headers=hb).json() == [], path
    assert client.get(f"{R}/reports/summary", headers=hb).json()["totals"]["placed"] == 0
    # Cross-tenant relationship manipulation.
    assert client.post(f"{R}/offers", json={"application_id": app_id, "expires_on": exp}, headers=hb).status_code == 404
    assert client.post(f"{R}/drives", json=drive_body(cid), headers=hb).status_code == 404
    b_cid = mk_company(client, hb, "B Corp")
    b_did = mk_drive(client, hb, b_cid)
    b_rid = mk_round(client, hb, b_did)
    res = client.post(f"{R}/rounds/{b_rid}/candidates", json={"application_ids": [app_id]}, headers=hb).json()
    assert res[0]["ok"] is False
    assert client.put(f"{R}/drives/{b_did}", json=drive_body(cid), headers=hb).status_code == 404
    # Student B cannot touch A's offer; student A cannot see B's things.
    assert client.post(f"{R}/me/offers/{oid}/respond", json={"accept": False}, headers=w["h_sb"]).status_code == 404
    assert journey(client, w["h_sb"])["offers"] == []
    # Invalid identifiers.
    assert client.get(f"{R}/companies/0", headers=h).status_code == 404
    assert client.get(f"{R}/drives/abc", headers=h).status_code == 422


def test_notification_log_visible_to_staff(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    cid, did, app_id = pipeline(client, w, session)
    rid = mk_round(client, h, did)
    add(client, h, rid, [app_id])
    c = cands(client, h, rid)[0]
    client.put(f"{R}/candidates/{c['id']}/schedule", json=slot(_now() + timedelta(days=1)), headers=h)
    log = client.get(f"{R}/notifications/log", headers=h).json()
    assert [(x["event_type"], x["user_name"], x["channel"], x["status"]) for x in log] == [
        ("interview_scheduled", "Asha", "in_app", "delivered")]
    assert client.get(f"{R}/notifications/log?event_type=offer_expired", headers=h).json() == []
