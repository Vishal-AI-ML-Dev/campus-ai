"""CA-07 correction round (owner-approved Policies A-G) - SQLite, offline.

Covers: the legacy recruiter withdraw/accept race (lock + write-time
compare-and-set), the explicit tenant filter on GET /recruiters/offers,
accepted-offer revocation and student reneging (record cancelled, never
deleted; placement recalculated), one accepted offer per student with
TPO-approved upgrades, rejection blocked while an offer is accepted,
institute-local deadlines (Asia/Kolkata boundaries, a DST zone, placed_on),
HOD / principal read-only scopes without individual packages, report source
of truth (records, corrections, snapshot department, deactivated students),
record versioning and re-issue history.

Real Postgres row-lock behaviour is covered separately in
``tests_pg_api/test_placement_recruitment_corrections_pg.py``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import select

import app.models as models
import app.routers.recruiters as legacy
from app.core import db as core_db
from app.services import placement_management as pm
from app.services import placement_recruitment as svc
from tests.test_placement_recruitment import (  # noqa: F401 - fixtures
    IST,
    P,
    R,
    apply,
    at_ist,
    ca07,
    events,
    ist_today,
    journey,
    mk_company,
    mk_drive,
    notifications,
    recruiter_login,
    shortlist,
    w,
)

L = "/v1/recruiters"


def exp(days=5) -> str:
    return (ist_today() + timedelta(days=days)).isoformat()


def placed_offer(client, w, who="s1", company="Acme Corp", package=12.0, accept=True, cid=None):
    """Company (verified), published drive, application shortlisted, TPO offer
    issued (and accepted). Returns (company_id, drive_id, application_id, offer)."""
    h = w["h_tpo"]
    cid = cid or mk_company(client, h, company)
    did = mk_drive(client, h, cid, role_title=f"Role {who} {company}", package_lpa=package)
    aid = apply(client, w["h_" + who], did).json()["id"]
    shortlist(client, h, aid)
    r = client.post(f"{R}/offers", json={"application_id": aid, "expires_on": exp()}, headers=h)
    assert r.status_code == 201, r.text
    offer = r.json()
    if accept:
        r = client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}, headers=w["h_" + who])
        assert r.status_code == 200, r.text
    return cid, did, aid, offer


def offer_status(session, offer_id):
    session.expire_all()
    return session.get(models.Offer, offer_id).status


def records_of(session, offer_id):
    session.expire_all()
    return list(session.scalars(select(models.PlacementRecord).where(models.PlacementRecord.offer_id == offer_id)))


def other_session_accept(w, offer_id):
    """Commit a student acceptance from a separate session (a concurrent request)."""
    other = core_db.SessionLocal()
    try:
        student = other.get(models.User, w["s1"].id)
        svc.respond_to_offer(other, student, offer_id, True, None)
    finally:
        other.close()


def recruiter_offer(client, w, session):
    """Recruiter-portal offer (legacy route) on s1's shortlisted application."""
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid)
    aid = apply(client, w["h_s1"], did).json()["id"]
    shortlist(client, h, aid)
    _contact, hr = recruiter_login(client, w, cid)
    r = client.post(f"{L}/me/offers", json={"application_id": aid, "expires_on": exp()}, headers=hr)
    assert r.status_code in (200, 201), r.text
    return cid, aid, r.json()["id"], hr


# =============================================================================
# P1 - legacy recruiter withdraw / student accept race
# =============================================================================
def test_legacy_withdraw_before_and_after_acceptance(client, w, session, ca07):
    ca07(w["a"])
    _cid, aid, oid, hr = recruiter_offer(client, w, session)
    # 1. Withdraw first: the student can no longer accept.
    assert client.patch(f"{L}/me/offers/{oid}/withdraw", headers=hr).status_code == 200
    assert client.patch(f"{L}/offers/{oid}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 409
    assert offer_status(session, oid) == models.OfferStatus.withdrawn
    # 2. Re-extended and accepted first: the withdraw is refused, nothing overwritten.
    r = client.post(f"{L}/me/offers", json={"application_id": aid, "expires_on": exp()}, headers=hr)
    assert r.status_code in (200, 201) and r.json()["id"] == oid
    assert client.patch(f"{L}/offers/{oid}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 200
    r = client.patch(f"{L}/me/offers/{oid}/withdraw", headers=hr)
    assert r.status_code == 409 and "accepted" in r.json()["detail"]
    assert offer_status(session, oid) == models.OfferStatus.accepted
    assert [x.status for x in records_of(session, oid)] == ["confirmed"]
    # Re-issue from the portal kept the earlier terms in the history (D11).
    assert "reissued" in [e.action for e in events(session, "offer", oid)]


def test_legacy_withdraw_sees_acceptance_committed_while_it_waited(client, w, session, ca07, monkeypatch):
    """Acceptance commits between the recruiter's first read and the lock."""
    ca07(w["a"])
    _cid, _aid, oid, hr = recruiter_offer(client, w, session)
    real_lock = pm.lock_student_for_placement
    fired = []

    def lock_after_concurrent_accept(db, tenant_id, student_id):
        if not fired:
            fired.append(1)
            other_session_accept(w, oid)
        return real_lock(db, tenant_id, student_id)

    monkeypatch.setattr(pm, "lock_student_for_placement", lock_after_concurrent_accept)
    r = client.patch(f"{L}/me/offers/{oid}/withdraw", headers=hr)
    assert fired and r.status_code == 409
    assert offer_status(session, oid) == models.OfferStatus.accepted
    assert [x.status for x in records_of(session, oid)] == ["confirmed"]


def test_legacy_withdraw_write_is_compare_and_set(client, w, session, ca07, monkeypatch):
    """Acceptance commits after the Python status check, right before the
    UPDATE: the write-time condition ``status = extended`` refuses it."""
    ca07(w["a"])
    _cid, _aid, oid, hr = recruiter_offer(client, w, session)
    real_update = legacy.update
    fired = []

    def racing_update(*args, **kwargs):
        if not fired:
            fired.append(1)
            other_session_accept(w, oid)
        return real_update(*args, **kwargs)

    monkeypatch.setattr(legacy, "update", racing_update)
    r = client.patch(f"{L}/me/offers/{oid}/withdraw", headers=hr)
    assert fired and r.status_code == 409
    assert offer_status(session, oid) == models.OfferStatus.accepted
    assert [x.status for x in records_of(session, oid)] == ["confirmed"]


def test_withdraw_refuses_final_states_and_foreign_offers(client, w, session, ca07, monkeypatch):
    ca07(w["a"], w["b"])
    h = w["h_tpo"]
    cid, aid, oid, hr = recruiter_offer(client, w, session)
    # Another company's recruiter (same institute): not found.
    other_cid = mk_company(client, h, "Globex")
    _c2, hr2 = recruiter_login(client, w, other_cid, email="hr@globex.example.com")
    assert client.patch(f"{L}/me/offers/{oid}/withdraw", headers=hr2).status_code == 404
    # Accepted -> revoked: neither the portal nor the TPO can "withdraw" it again.
    assert client.patch(f"{L}/offers/{oid}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 200
    r = client.post(f"{R}/offers/{oid}/withdraw", json={"reason": "x"}, headers=h)
    assert r.status_code == 409 and "Revoke" in r.json()["detail"]
    assert client.post(f"{R}/offers/{oid}/revoke", json={"reason": "Company closed the role"}, headers=h).status_code == 200
    assert client.patch(f"{L}/me/offers/{oid}/withdraw", headers=hr).status_code == 409
    assert offer_status(session, oid) == models.OfferStatus.revoked
    # Expired offers are final too.
    _c, _d, _a, off2 = placed_offer(client, w, who="s2", company="Initech", accept=False)
    monkeypatch.setattr(svc, "_now", lambda: at_ist(ist_today() + timedelta(days=30), 9))
    assert client.get(f"{R}/offers", headers=h).status_code == 200  # sweep marks it expired
    assert offer_status(session, off2["id"]) == models.OfferStatus.expired
    assert client.post(f"{R}/offers/{off2['id']}/withdraw", json={"reason": "late"}, headers=h).status_code == 409
    # Cross-institute: a recruiter / TPO of institute B gets 404.
    assert client.post(f"{R}/offers/{oid}/revoke", json={"reason": "nope"}, headers=w["h_tpo_b"]).status_code == 404


def test_legacy_staff_offer_list_has_explicit_tenant_filter(client, w, session, ca07):
    """SQLite has no RLS: this proves the explicit filter on its own."""
    ca07(w["a"], w["b"])
    _c, _d, _a, offer_a = placed_offer(client, w, accept=False)
    hb = w["h_tpo_b"]
    cid_b = mk_company(client, hb, "B Corp")
    did_b = mk_drive(client, hb, cid_b)
    aid_b = apply(client, w["h_sb"], did_b).json()["id"]
    shortlist(client, hb, aid_b)
    offer_b = client.post(f"{R}/offers", json={"application_id": aid_b, "expires_on": exp()}, headers=hb).json()
    ids_a = [o["id"] for o in client.get(f"{L}/offers", headers=w["h_tpo"]).json()]
    ids_b = [o["id"] for o in client.get(f"{L}/offers", headers=hb).json()]
    assert ids_a == [offer_a["id"]] and ids_b == [offer_b["id"]]
    assert client.get(f"{L}/offers", headers=w["h_s1"]).status_code == 403


# =============================================================================
# Policies A/B - revocation and student reneging
# =============================================================================
def test_revocation_cancels_record_and_recalculates_placement(client, w, session, ca07):
    ca07(w["a"], w["b"])
    h = w["h_tpo"]
    cid, did, aid, offer = placed_offer(client, w)
    oid = offer["id"]
    rec = records_of(session, oid)[0]
    assert journey(client, w["h_s1"])["placed"] is True
    # Authorisation: reason required; only TPO/admin; other institute 404.
    assert client.post(f"{R}/offers/{oid}/revoke", json={"reason": ""}, headers=h).status_code == 422
    for who in ("h_s1", "h_teacher", "h_hod"):
        assert client.post(f"{R}/offers/{oid}/revoke", json={"reason": "abc"}, headers=w[who]).status_code == 403
    _contact, hr = recruiter_login(client, w, cid)
    assert client.post(f"{R}/offers/{oid}/revoke", json={"reason": "abc"}, headers=hr).status_code == 403
    assert client.post(f"{R}/offers/{oid}/revoke", json={"reason": "abc"}, headers=w["h_tpo_b"]).status_code == 404
    # Recruiter may only REQUEST it.
    r = client.post(f"{R}/recruiter/offers/{oid}/revocation-request", json={"reason": "Role closed"}, headers=hr)
    assert r.status_code == 200 and r.json()["revocation_requested"] is True
    assert notifications(session, w["tpo"], "offer_revocation_requested")
    assert offer_status(session, oid) == models.OfferStatus.accepted
    # TPO revokes.
    r = client.post(f"{R}/offers/{oid}/revoke", json={"reason": "Company withdrew the role"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "revoked" and r.json()["revocation_requested"] is False
    assert client.post(f"{R}/offers/{oid}/revoke", json={"reason": "again"}, headers=h).status_code == 409  # once
    session.expire_all()
    rec = session.get(models.PlacementRecord, rec.id)
    assert rec is not None and rec.status == "cancelled" and rec.version == 2      # kept, never deleted
    ev = [e for e in events(session, "offer", oid) if e.action == "revoked"][0]
    assert ev.from_value == "accepted" and ev.to_value == "revoked" and ev.note == "Company withdrew the role"
    assert ev.actor_id == w["tpo"].id and ev.details_json["cancelled_records"] == [rec.id]
    assert ev.details_json["student_id"] == w["s1"].id and ev.details_json["application_id"] == aid
    assert [e.action for e in events(session, "placement_record", rec.id)][-1] == "cancelled"
    assert session.scalar(select(models.AuditLog).where(models.AuditLog.action == "recruitment.offer_revoke"))
    assert notifications(session, w["s1"], "offer_revoked")
    # Placement recalculated; the application is NOT changed automatically (Policy D).
    assert journey(client, w["h_s1"])["placed"] is False
    assert pm.placed_student_ids(session, w["a"].id, [w["s1"].id]) == set()
    session.expire_all()
    assert session.get(models.Application, aid).status == models.ApplicationStatus.shortlisted
    rep = client.get(f"{R}/reports/summary", headers=h).json()
    assert rep["totals"]["placed"] == 0 and rep["totals"]["offers_accepted"] == 0
    assert rep["offers_by_status"]["revoked"] == 1
    # History stays inspectable by staff.
    assert [e["action"] for e in client.get(f"{R}/offers/{oid}/history", headers=h).json()][:3] == [
        "issued", "accepted", "revocation_requested"]


def test_student_reneging_and_still_placed_elsewhere(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    _cid, _did, _aid, offer = placed_offer(client, w)
    # s1 is also selected on another drive (P9-D4: selected = placed).
    cid2 = mk_company(client, h, "Globex")
    did2 = mk_drive(client, h, cid2)
    aid2 = apply(client, w["h_s1"], did2).json()["id"]
    shortlist(client, h, aid2)
    assert client.patch(f"{P}/applications/{aid2}/status", json={"status": "selected"}, headers=h).status_code == 200
    r = client.post(f"{R}/offers/{offer['id']}/revoke",
                    json={"reason": "Student joined higher studies", "kind": "student_reneged"}, headers=h)
    assert r.status_code == 200
    actions = [e.action for e in events(session, "offer", offer["id"])]
    assert "student_reneged" in actions
    recalculated = [e for e in events(session, "offer", offer["id"]) if e.action == "placement_recalculated"][-1]
    assert recalculated.details_json == {"student_still_placed": True}
    assert journey(client, w["h_s1"])["placed"] is True       # the other valid placement remains
    assert "reneged" in notifications(session, w["s1"], "offer_revoked")[-1].body


# =============================================================================
# Policy C - one accepted offer, approved upgrades
# =============================================================================
def test_upgrade_rules_and_atomicity(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    h = w["h_tpo"]
    _c1, _d1, _a1, first = placed_offer(client, w, company="Acme Corp", package=10.0)
    _c2, _d2, _a2, second = placed_offer(client, w, company="Globex", package=20.0, accept=False)
    _c3, _d3, _a3, third = placed_offer(client, w, company="Initech", package=30.0, accept=False)
    # Unauthorised second acceptance (also via the legacy route).
    assert client.post(f"{R}/me/offers/{second['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 409
    assert client.patch(f"{L}/offers/{second['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 409
    # Only managers approve; a reason is required.
    for who in ("h_s1", "h_hod"):
        assert client.post(f"{R}/offers/{second['id']}/upgrade-approval", json={"reason": "abc"},
                           headers=w[who]).status_code == 403
    assert client.post(f"{R}/offers/{second['id']}/upgrade-approval", json={"reason": ""}, headers=h).status_code == 422
    for o in (second, third):
        r = client.post(f"{R}/offers/{o['id']}/upgrade-approval", json={"reason": "Dream company"}, headers=h)
        assert r.status_code == 200, r.text
    assert client.post(f"{R}/offers/{second['id']}/upgrade-approval", json={"reason": "again"}, headers=h).status_code == 409
    # A failing acceptance (expired) leaves the first offer accepted.
    monkeypatch.setattr(svc, "_now", lambda: at_ist(ist_today() + timedelta(days=30), 9))
    assert client.post(f"{R}/me/offers/{second['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 409
    monkeypatch.undo()
    ca07(w["a"])
    assert offer_status(session, first["id"]) == models.OfferStatus.accepted
    # Fresh offer on the expired application, approved and accepted.
    r = client.post(f"{R}/offers", json={"application_id": second["application_id"], "expires_on": exp(), "reason": "Extended"},
                    headers=h)
    assert r.status_code == 201
    assert client.post(f"{R}/offers/{second['id']}/upgrade-approval", json={"reason": "Dream company"},
                       headers=h).status_code == 200
    assert client.post(f"{R}/me/offers/{second['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 200
    assert offer_status(session, first["id"]) == models.OfferStatus.revoked
    assert offer_status(session, second["id"]) == models.OfferStatus.accepted
    sup = [e for e in events(session, "offer", first["id"]) if e.action == "superseded"][0]
    assert sup.details_json["replaced_by_offer_id"] == second["id"] and "Dream company" in sup.note
    assert [x.status for x in records_of(session, first["id"])] == ["cancelled"]
    assert [x.status for x in records_of(session, second["id"])] == ["confirmed"]
    # The third approval was made against the first offer, which is no longer
    # accepted: it was cancelled, so accepting the third is refused.
    r = client.post(f"{R}/me/offers/{third['id']}/respond", json={"accept": True}, headers=w["h_s1"])
    assert r.status_code == 409
    session.expire_all()
    accepted = session.scalars(select(models.Offer).where(models.Offer.student_id == w["s1"].id,
                                                          models.Offer.status == models.OfferStatus.accepted)).all()
    assert len(accepted) == 1
    rep = client.get(f"{R}/reports/summary", headers=h).json()
    assert rep["totals"]["placed"] == 1 and rep["packages"]["highest"] == 20.0
    # No accepted offer -> no approval needed (409).
    _cx, _dx, _ax, lone = placed_offer(client, w, who="s2", company="Hooli", accept=False)
    assert client.post(f"{R}/offers/{lone['id']}/upgrade-approval", json={"reason": "abc"}, headers=h).status_code == 409


# =============================================================================
# Policy D - rejection blocked while an offer is accepted
# =============================================================================
def test_rejection_blocked_until_revoked(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    h = w["h_tpo"]
    _cid, did, aid, offer = placed_offer(client, w)
    assert client.patch(f"{P}/applications/{aid}/status", json={"status": "selected"}, headers=h).status_code == 200
    r = client.patch(f"{P}/applications/{aid}/status", json={"status": "rejected", "note": "x"}, headers=h)
    assert r.status_code == 409 and "Revoke the offer first" in r.json()["detail"]
    bulk = client.post(f"{P}/drives/{did}/applications/bulk-status",
                       json={"items": [{"application_id": aid, "expected_status": "selected"}], "to_status": "rejected",
                             "note": "x", "dry_run": False}, headers=h)
    assert bulk.status_code == 200, bulk.text
    item = bulk.json()["results"][0]
    assert item["ok"] is False and item["error_code"] == "invalid_transition" and "Revoke the offer first" in item["detail"]
    assert client.patch(f"{P}/applications/{aid}/status", json={"status": "rejected"}, headers=w["h_s1"]).status_code == 403
    session.expire_all()
    assert session.get(models.Application, aid).status == models.ApplicationStatus.selected
    assert client.post(f"{R}/offers/{offer['id']}/revoke", json={"reason": "Background check failed"},
                       headers=h).status_code == 200
    r = client.patch(f"{P}/applications/{aid}/status", json={"status": "rejected", "note": "After revocation"}, headers=h)
    assert r.status_code == 200
    # A rejected application cannot accept an offer afterwards either.
    _c2, did2, aid2, off2 = placed_offer(client, w, who="s2", company="Globex", accept=False)
    assert client.patch(f"{P}/applications/{aid2}/status", json={"status": "rejected"}, headers=h).status_code == 200
    r = client.post(f"{R}/me/offers/{off2['id']}/respond", json={"accept": True}, headers=w["h_s2"])
    assert r.status_code == 409 and "rejected" in r.json()["detail"]


def test_rejection_waits_for_concurrent_acceptance(client, w, session, ca07, monkeypatch):
    """The acceptance commits while the rejection waits for the student lock:
    the rejection then sees the accepted offer and is refused."""
    ca07(w["a"])
    h = w["h_tpo"]
    _cid, _did, aid, offer = placed_offer(client, w, accept=False)
    real_lock = pm.lock_student_for_placement
    fired = []

    def lock_after_accept(db, tenant_id, student_id):
        if not fired:
            fired.append(1)
            other_session_accept(w, offer["id"])
        return real_lock(db, tenant_id, student_id)

    monkeypatch.setattr(pm, "lock_student_for_placement", lock_after_accept)
    r = client.patch(f"{P}/applications/{aid}/status", json={"status": "rejected"}, headers=h)
    assert fired and r.status_code == 409
    session.expire_all()
    assert session.get(models.Application, aid).status == models.ApplicationStatus.shortlisted
    assert offer_status(session, offer["id"]) == models.OfferStatus.accepted


# =============================================================================
# Policy E - institute-local deadlines
# =============================================================================
def _offer_card(client, h, oid):
    return next(o for o in client.get(f"{R}/offers", headers=h).json() if o["id"] == oid)


def test_kolkata_deadline_boundaries(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    h = w["h_tpo"]
    _c, _d, _a, offer = placed_offer(client, w, accept=False)
    d = date.fromisoformat(offer["expires_on"])
    assert offer["timezone"] == "Asia/Kolkata"
    assert datetime.fromisoformat(offer["deadline_at"]) == datetime(d.year, d.month, d.day, tzinfo=IST).astimezone(
        timezone.utc) + timedelta(days=1)
    for moment, open_ in ((at_ist(d, 23, 59), True), (at_ist(d + timedelta(days=1), 0, 0), False)):
        monkeypatch.setattr(svc, "_now", lambda m=moment: m)
        # Read-only check without persisting (the GET /offers sweep would persist the expiry).
        assert svc.offer_expired(session.get(models.Offer, offer["id"]), IST) is (not open_)
    for hh, mm in ((5, 29), (5, 31)):  # the old UTC rule kept the offer open until 05:30 IST
        assert svc.offer_expired(session.get(models.Offer, offer["id"]), IST, at_ist(d + timedelta(days=1), hh, mm))
    # 23:59 IST: the student can still accept.
    monkeypatch.setattr(svc, "_now", lambda: at_ist(d, 23, 59))
    assert _offer_card(client, h, offer["id"])["can_respond"] is True
    # 00:00 IST next day: expired and refused, with the time zone in the message.
    monkeypatch.setattr(svc, "_now", lambda: at_ist(d + timedelta(days=1), 0, 0))
    r = client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}, headers=w["h_s1"])
    assert r.status_code == 409 and "Asia/Kolkata" in r.json()["detail"]
    assert offer_status(session, offer["id"]) == models.OfferStatus.expired


def test_deadline_validation_and_placed_on_use_local_date(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    x = ist_today() + timedelta(days=2)
    # 02:00 IST on day x = 20:30 UTC on x-1: "x-1" is already in the past locally.
    monkeypatch.setattr(svc, "_now", lambda: at_ist(x, 2, 0))
    with pytest.raises(HTTPException) as err:
        svc.validate_expiry_date(session, w["a"].id, x - timedelta(days=1))
    assert err.value.status_code == 422 and "Asia/Kolkata" in err.value.detail
    svc.validate_expiry_date(session, w["a"].id, x)  # today locally: fine
    monkeypatch.undo()
    ca07(w["a"])
    _c, _d, _a, offer = placed_offer(client, w, accept=False)
    # Accept at 03:00 IST on day x (still x-1 in UTC): placed_on = x.
    monkeypatch.setattr(svc, "_now", lambda: at_ist(x, 3, 0))
    assert client.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}, headers=w["h_s1"]).status_code == 200
    assert records_of(session, offer["id"])[0].placed_on == x
    # The client cannot supply a time zone.
    r = client.post(f"{R}/offers", json={"application_id": offer["application_id"], "expires_on": exp(), "timezone": "UTC"},
                    headers=w["h_tpo"])
    assert r.status_code == 422


def test_institute_timezone_setting_and_dst_zone(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    ny = ZoneInfo("America/New_York")
    # DST starts 2027-03-14 in New York: the next local midnight is EDT, the one before EST.
    assert svc.deadline_utc(date(2027, 3, 13), ny) == datetime(2027, 3, 14, 5, 0, tzinfo=timezone.utc)
    assert svc.deadline_utc(date(2027, 3, 14), ny) == datetime(2027, 3, 15, 4, 0, tzinfo=timezone.utc)
    assert svc.deadline_utc(date(2026, 12, 5), IST) == datetime(2026, 12, 5, 18, 30, tzinfo=timezone.utc)
    # Only an admin sets the zone; it must be a real IANA name.
    for who in ("h_tpo", "h_teacher", "h_s1"):
        assert client.put(f"{R}/settings", json={"timezone": "America/New_York"}, headers=w[who]).status_code == 403
    assert client.put(f"{R}/settings", json={"timezone": "Mars/Olympus"}, headers=w["h_admin"]).status_code == 422
    assert client.put(f"{R}/settings", json={"timezone": "America/New_York"}, headers=w["h_admin"]).json()["timezone"] == \
        "America/New_York"
    assert client.get(f"{R}/access", headers=w["h_s1"]).json()["timezone"] == "America/New_York"
    h = w["h_tpo"]
    cid = mk_company(client, h)
    did = mk_drive(client, h, cid)
    aid = apply(client, w["h_s1"], did).json()["id"]
    shortlist(client, h, aid)
    offer = client.post(f"{R}/offers", json={"application_id": aid, "expires_on": "2027-03-14"}, headers=h).json()
    assert offer["timezone"] == "America/New_York"
    assert datetime.fromisoformat(offer["deadline_at"]) == datetime(2027, 3, 15, 4, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(svc, "_now", lambda: datetime(2027, 3, 15, 3, 59, tzinfo=timezone.utc))
    assert _offer_card(client, h, offer["id"])["can_respond"] is True
    monkeypatch.setattr(svc, "_now", lambda: datetime(2027, 3, 15, 4, 0, tzinfo=timezone.utc))
    assert _offer_card(client, h, offer["id"])["status"] == "expired"
    # An unusable stored value falls back to the default, never to the client.
    session.expire_all()
    prof = session.scalar(select(models.InstituteProfile).where(models.InstituteProfile.tenant_id == w["a"].id))
    prof.timezone = "Not/AZone"
    session.commit()
    assert client.get(f"{R}/access", headers=w["h_s1"]).json()["timezone"] == "Asia/Kolkata"


# =============================================================================
# Policies F/G - HOD and principal read-only scopes
# =============================================================================
WRITES = [
    ("post", "/companies", {"company_name": "X"}), ("post", "/offers", {"application_id": 1, "expires_on": "2030-01-01"}),
    ("post", "/offers/1/revoke", {"reason": "abc"}), ("post", "/offers/1/upgrade-approval", {"reason": "abc"}),
    ("post", "/offers/1/withdraw", {"reason": "abc"}), ("post", "/companies/1/verification", {"status": "verified"}),
    ("post", "/drives", {"company_id": 1, "role_title": "x"}), ("post", "/placements/sync", None),
    ("put", "/placements/1", {}), ("post", "/department-access", {"user_id": 1, "department_id": 1}),
    ("post", "/principal-access", {"user_id": 1}), ("put", "/settings", {"timezone": "UTC"}),
    ("post", "/candidates/1/correct", {"outcome": "passed", "reason": "x"}), ("post", "/rounds/1/publish", None),
]


def test_principal_is_read_only_institute_wide_without_packages(client, w, session, ca07):
    ca07(w["a"], w["b"])
    h = w["h_tpo"]
    _c, _d, _a, offer = placed_offer(client, w, package=14.0)
    # Admin only grants; only to an active teacher of the same institute.
    assert client.post(f"{R}/principal-access", json={"user_id": w["teacher"].id}, headers=h).status_code == 403
    assert client.post(f"{R}/principal-access", json={"user_id": w["s1"].id}, headers=w["h_admin"]).status_code == 422
    assert client.post(f"{R}/principal-access", json={"user_id": w["tpo_b"].id}, headers=w["h_admin"]).status_code == 422
    assert client.get(f"{R}/reports/summary", headers=w["h_teacher"]).status_code == 403  # role alone: nothing
    r = client.post(f"{R}/principal-access", json={"user_id": w["teacher"].id}, headers=w["h_admin"])
    assert r.status_code == 201
    hp = w["h_teacher"]
    acc = client.get(f"{R}/access", headers=hp).json()
    assert acc["is_principal"] and not acc["can_manage"] and not acc["can_see_packages"]
    rep = client.get(f"{R}/reports/summary", headers=hp).json()
    assert rep["scope"]["institute_wide"] and rep["scope"]["viewer"] == "principal"
    assert rep["totals"]["placed"] == 1
    assert rep["packages"]["highest"] is None and rep["packages"]["suppressed"] is True   # 1 < 5 students
    assert all(d["highest_package"] is None for d in rep["by_department"])
    recs = client.get(f"{R}/placements", headers=hp).json()
    assert len(recs) == 1 and "package_lpa" not in recs[0] and "notes" not in recs[0]
    rid = recs[0]["id"]
    assert "package_lpa" not in client.get(f"{R}/placements/{rid}", headers=hp).json()
    # Corrections in history are redacted for the principal, not for the TPO.
    rec = client.get(f"{R}/placements", headers=h).json()[0]
    client.put(f"{R}/placements/{rid}", json={"role_title": rec["role_title"], "package_lpa": 15.0, "joining_date": None,
                                              "location": None, "notes": None, "reason": "Letter",
                                              "expected_version": rec["version"]}, headers=h)
    hist = client.get(f"{R}/placements/{rid}/history", headers=hp).json()[-1]
    assert hist["details"]["new"]["package_lpa"] == "(hidden)"
    assert client.get(f"{R}/placements/{rid}/history", headers=h).json()[-1]["details"]["new"]["package_lpa"] == 15.0
    # No write API, no offers, no grants.
    for method, path, body in WRITES:
        kwargs = {"json": body} if body is not None else {}
        assert getattr(client, method)(f"{R}{path}", headers=hp, **kwargs).status_code == 403, path
    assert client.get(f"{R}/offers", headers=hp).status_code == 403
    assert client.get(f"{R}/offers/{offer['id']}/history", headers=hp).status_code == 403
    # Admin keeps full rights.
    assert client.post(f"{R}/companies", json={"company_name": "Admin Co"}, headers=w["h_admin"]).status_code == 201
    gid = client.get(f"{R}/principal-access", headers=w["h_admin"]).json()[0]["id"]
    assert client.delete(f"{R}/principal-access/{gid}", headers=h).status_code == 403
    assert client.delete(f"{R}/principal-access/{gid}", headers=w["h_admin"]).status_code == 204
    assert client.get(f"{R}/reports/summary", headers=hp).status_code == 403


def test_hod_scope_snapshot_department_and_inactive_students(client, w, session, ca07):
    ca07(w["a"])
    h = w["h_tpo"]
    client.post(f"{R}/department-access", json={"user_id": w["hod"].id, "department_id": w["cse"].id}, headers=h)
    # s1 (CSE) placed at Acme; s3 (ME) applied to Globex only.
    _c, _d, _a, offer = placed_offer(client, w, company="Acme Corp", package=11.0)
    gid = mk_company(client, h, "Globex")
    gdid = mk_drive(client, h, gid)
    assert apply(client, w["h_s3"], gdid).status_code == 201
    hod = client.get(f"{R}/reports/summary", headers=w["h_hod"]).json()
    assert hod["totals"]["companies"] == 1 and hod["totals"]["active_drives"] is None   # only CSE-engaged companies
    assert hod["totals"]["placed"] == 1 and hod["packages"]["highest"] is None
    for method, path, body in WRITES:
        kwargs = {"json": body} if body is not None else {}
        assert getattr(client, method)(f"{R}{path}", headers=w["h_hod"], **kwargs).status_code == 403, path
    full = client.get(f"{R}/reports/summary", headers=h).json()
    assert full["totals"]["companies"] == 2 and full["packages"]["highest"] == 11.0
    # s1 moves to ME afterwards: the placement stays attributed to CSE (snapshot).
    session.expire_all()
    s1 = session.get(models.User, w["s1"].id)
    s1.section_id = w["sec2"].id
    session.commit()
    hod = client.get(f"{R}/reports/summary", headers=w["h_hod"]).json()
    assert hod["totals"]["placed"] == 1
    full = client.get(f"{R}/reports/summary", headers=h).json()
    cse_row = next(d for d in full["by_department"] if d["department_id"] == w["cse"].id)
    assert cse_row["placed"] == 1
    # Deactivated later: still in historical placement counts (not in current pipeline).
    session.expire_all()
    s1 = session.get(models.User, w["s1"].id)
    s1.is_active = False
    session.commit()
    full = client.get(f"{R}/reports/summary", headers=h).json()
    assert full["totals"]["placed"] == 1 and full["packages"]["highest"] == 11.0
    assert full["totals"]["registered_students"] == 2       # current: s2 and s3 only
    assert len(client.get(f"{R}/placements", headers=w["h_hod"]).json()) == 1


def test_new_routes_flag_off_and_existing_behaviour_unchanged(client, w, session, ca07, monkeypatch):
    ca07(w["a"])
    _c, _d, aid, offer = placed_offer(client, w)
    monkeypatch.setattr(svc.settings, "PLACEMENT_RECRUITMENT_ENABLED", False)
    for method, path in (("post", f"/offers/{offer['id']}/revoke"), ("post", f"/offers/{offer['id']}/upgrade-approval"),
                         ("get", "/settings"), ("get", "/principal-access"), ("get", "/recruiter/offers")):
        kwargs = {"json": {"reason": "abc"}} if method == "post" else {}
        assert getattr(client, method)(f"{R}{path}", headers=w["h_admin"], **kwargs).status_code == 404
    # CA-07 off: Placement Hub v2 behaves as before (no CA-07 rejection guard).
    h = w["h_tpo"]
    assert client.patch(f"{P}/applications/{aid}/status", json={"status": "rejected"}, headers=h).status_code == 200
