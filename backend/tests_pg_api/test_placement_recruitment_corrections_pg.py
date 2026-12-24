"""CA-07 correction round on real Postgres (FORCE RLS, NOBYPASSRLS app_user).

Opt-in (skipped without RLS_TEST_DATABASE_URL; fail-closed gate in conftest).
Real row-lock / transaction behaviour that SQLite cannot show:

* the LEGACY recruiter withdraw (PATCH /recruiters/me/offers/{id}/withdraw)
  waits on the per-student lock and then refuses an offer accepted meanwhile;
  truly concurrent withdraw + accept end consistent (never accepted->withdrawn);
* a staff rejection waits on the same lock and refuses once an offer is accepted;
* two simultaneous approved-upgrade acceptances: exactly one wins, the student
  ends with exactly one accepted offer and one active placement record;
* revocation cancels the record (kept); the two new tables
  (placement_principal_viewers, placement_offer_upgrades) are tenant-stamped,
  invisible under another institute's GUC / no GUC, and refuse cross-institute
  rows; GET /recruiters/offers is tenant-filtered; principal access is read-only.

Synthetic data only; ``campus`` deletes its tenants afterwards, which also
proves the non-cascading placement_records foreign keys never block an
institute deletion.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from flowkit import _d

R = "/v1/recruitment"
P = "/v1/placement"
L = "/v1/recruiters"


@pytest.fixture
def on(monkeypatch, campus):
    from app.core.config import settings

    tenants = f"{campus.a.tenant},{campus.b.tenant}"
    monkeypatch.setattr(settings, "PLACEMENT_MANAGEMENT_ENABLED", True)
    monkeypatch.setattr(settings, "PLACEMENT_MANAGEMENT_TENANT_IDS", tenants)
    monkeypatch.setattr(settings, "PLACEMENT_RECRUITMENT_ENABLED", True)
    monkeypatch.setattr(settings, "PLACEMENT_RECRUITMENT_TENANT_IDS", tenants)
    return campus


def _ok(r, code=200):
    assert r.status_code == code, _d(r)
    return r.json()


def _exp(days=5) -> str:
    return (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=days)).isoformat()


def _company(t, name):
    cid = _ok(t.tpo.post(f"{R}/companies", json={"company_name": f"{name} {t.key}", "industry": "IT"}), 201)["id"]
    _ok(t.tpo.post(f"{R}/companies/{cid}/verification", json={"status": "verified"}))
    return cid


def _application(t, cid, student=None, title="SDE"):
    student = student or t.student
    did = _ok(t.tpo.post(f"{R}/drives", json={"company_id": cid, "role_title": title, "package_lpa": 10.0,
                                             "settings": {}}), 201)["id"]
    _ok(t.tpo.post(f"{R}/drives/{did}/lifecycle", json={"to": "published"}))
    aid = _ok(student.post(f"{P}/drives/{did}/apply"), 201)["id"]
    _ok(t.tpo.patch(f"{P}/applications/{aid}/status", json={"status": "shortlisted"}))
    return did, aid


def _offer(t, aid):
    return _ok(t.tpo.post(f"{R}/offers", json={"application_id": aid, "expires_on": _exp()}), 201)


def _recruiter(on, t, cid, tag):
    email = f"hr-{tag}-{on.run}@example.com"
    contact = _ok(t.tpo.post(f"{R}/companies/{cid}/recruiters", json={"full_name": "HR", "email": email}), 201)["id"]
    inv = _ok(t.tpo.post(f"{R}/recruiters/{contact}/invite", json={"expires_in_days": 7}), 201)
    token = parse_qs(urlsplit(inv["accept_path"]).query)["token"][0]
    _ok(on.new_client().post(f"{L}/accept-invite", json={"token": token, "full_name": "HR", "password": "Secret-12345"}))
    return on.login(email, "Secret-12345", f"hr-{tag}")


def _wait_until_blocked(aux_engine, deadline_s=30.0):
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        with aux_engine.connect() as c:
            n = c.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND wait_event_type = 'Lock' AND state = 'active'"
            )).scalar()
        if n:
            return
        time.sleep(0.05)
    raise AssertionError("the request never blocked on the student lock")


def _hold_student_lock_then(aux_engine, tenant, student_id, start_request, while_blocked_sql, params):
    """Lock the student row, start the request (it must block), run a write as
    'the other request', commit, and return the request's response."""
    out: dict = {}
    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(tenant)})
        holder.execute(text("SELECT id FROM users WHERE id = :s FOR UPDATE"), {"s": student_id})
        th = threading.Thread(target=lambda: out.setdefault("r", start_request()))
        th.start()
        _wait_until_blocked(aux_engine)
        assert "r" not in out
        holder.execute(text(while_blocked_sql), params)
        tx.commit()
    th.join(60)
    return out["r"]


def test_pg_legacy_withdraw_waits_for_lock_and_never_overwrites_acceptance(on, aux_engine, sql):
    a = on.a
    cid = _company(a, "RaceCo")
    _did, aid = _application(a, cid)
    hr = _recruiter(on, a, cid, "race")
    oid = _ok(hr.post(f"{L}/me/offers", json={"application_id": aid, "expires_on": _exp()}), 201)["id"]
    # The acceptance commits while the withdraw waits on the student lock.
    r = _hold_student_lock_then(
        aux_engine, a.tenant, a.student.id,
        lambda: hr.patch(f"{L}/me/offers/{oid}/withdraw"),
        "UPDATE offers SET status = 'accepted', responded_at = now() WHERE id = :o", {"o": oid})
    assert r.status_code == 409, _d(r)
    assert sql("SELECT status::text AS s FROM offers WHERE id = :o", {"o": oid}, tenant=a.tenant)[0]["s"] == "accepted"


def test_pg_truly_concurrent_withdraw_and_accept_end_consistent(on, sql):
    a = on.a
    cid = _company(a, "BothCo")
    _did, aid = _application(a, cid)
    hr = _recruiter(on, a, cid, "both")
    oid = _ok(hr.post(f"{L}/me/offers", json={"application_id": aid, "expires_on": _exp()}), 201)["id"]
    out: dict = {}
    barrier = threading.Barrier(2)

    def run(key, call):
        barrier.wait()
        out[key] = call()

    t1 = threading.Thread(target=run, args=("w", lambda: hr.patch(f"{L}/me/offers/{oid}/withdraw")))
    t2 = threading.Thread(target=run, args=("a", lambda: a.student.post(f"{R}/me/offers/{oid}/respond",
                                                                         json={"accept": True})))
    t1.start(), t2.start()
    t1.join(60), t2.join(60)
    codes = sorted((out["w"].status_code, out["a"].status_code))
    assert codes == [200, 409], (out["w"].text, out["a"].text)
    status = sql("SELECT status::text AS s FROM offers WHERE id = :o", {"o": oid}, tenant=a.tenant)[0]["s"]
    records = sql("SELECT status FROM placement_records WHERE offer_id = :o", {"o": oid}, tenant=a.tenant)
    if status == "accepted":
        assert out["a"].status_code == 200 and [x["status"] for x in records] == ["confirmed"]
    else:
        assert status == "withdrawn" and out["w"].status_code == 200 and records == []


def test_pg_rejection_waits_for_lock_and_refuses_after_acceptance(on, aux_engine, sql):
    a = on.a
    cid = _company(a, "RejCo")
    _did, aid = _application(a, cid)
    offer = _offer(a, aid)
    r = _hold_student_lock_then(
        aux_engine, a.tenant, a.student.id,
        lambda: a.tpo.patch(f"{P}/applications/{aid}/status", json={"status": "rejected"}),
        "UPDATE offers SET status = 'accepted', responded_at = now() WHERE id = :o", {"o": offer["id"]})
    assert r.status_code == 409 and "Revoke the offer first" in r.text, _d(r)
    assert sql("SELECT status::text AS s FROM applications WHERE id = :a", {"a": aid},
               tenant=a.tenant)[0]["s"] == "shortlisted"


def test_pg_concurrent_upgrade_acceptances_leave_one_active_offer(on, sql):
    a = on.a
    cid = _company(a, "UpCo")
    offers = []
    for title in ("First", "Second", "Third"):
        _did, aid = _application(a, cid, title=title)
        offers.append(_offer(a, aid))
    first, second, third = offers
    _ok(a.student.post(f"{R}/me/offers/{first['id']}/respond", json={"accept": True}))
    assert a.student.post(f"{R}/me/offers/{second['id']}/respond", json={"accept": True}).status_code == 409
    for o in (second, third):
        _ok(a.tpo.post(f"{R}/offers/{o['id']}/upgrade-approval", json={"reason": "Better role"}))
    out: dict = {}
    barrier = threading.Barrier(2)

    def accept(o):
        barrier.wait()
        out[o["id"]] = a.student.post(f"{R}/me/offers/{o['id']}/respond", json={"accept": True})

    threads = [threading.Thread(target=accept, args=(o,)) for o in (second, third)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(60)
    codes = sorted(r.status_code for r in out.values())
    assert codes == [200, 409], [r.text for r in out.values()]
    accepted = sql("SELECT id FROM offers WHERE student_id = :s AND status = 'accepted'", {"s": a.student.id},
                   tenant=a.tenant)
    assert len(accepted) == 1 and accepted[0]["id"] in (second["id"], third["id"])
    assert sql("SELECT status::text AS s FROM offers WHERE id = :o", {"o": first["id"]}, tenant=a.tenant)[0]["s"] == "revoked"
    active = sql("SELECT offer_id FROM placement_records WHERE student_id = :s AND status = 'confirmed'",
                 {"s": a.student.id}, tenant=a.tenant)
    assert [x["offer_id"] for x in active] == [accepted[0]["id"]]
    assert sql("SELECT status FROM placement_records WHERE offer_id = :o", {"o": first["id"]},
               tenant=a.tenant)[0]["status"] == "cancelled"


def test_pg_revocation_new_tables_rls_and_read_only_roles(on, sql):
    a, b = on.a, on.b
    cid = _company(a, "RevCo")
    _did, aid = _application(a, cid)
    offer = _offer(a, aid)
    _ok(a.student.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}))
    # Institute B cannot revoke / approve / see A's offer.
    assert b.tpo.post(f"{R}/offers/{offer['id']}/revoke", json={"reason": "nope"}).status_code == 404
    assert b.tpo.post(f"{R}/offers/{offer['id']}/upgrade-approval", json={"reason": "nope"}).status_code == 404
    assert offer["id"] not in [o["id"] for o in _ok(b.tpo.get(f"{L}/offers"))]
    assert offer["id"] in [o["id"] for o in _ok(a.tpo.get(f"{L}/offers"))]
    _ok(a.tpo.post(f"{R}/offers/{offer['id']}/revoke", json={"reason": "Role closed", "kind": "revoked"}))
    rec = sql("SELECT status, version FROM placement_records WHERE offer_id = :o", {"o": offer["id"]}, tenant=a.tenant)
    assert [dict(x) for x in rec] == [{"status": "cancelled", "version": 2}]
    # Principal oversight: admin grants to A's teacher only; read-only on Postgres too.
    assert a.admin.post(f"{R}/principal-access", json={"user_id": b.teacher.id}).status_code == 422
    assert a.tpo.post(f"{R}/principal-access", json={"user_id": a.teacher.id}).status_code == 403
    _ok(a.admin.post(f"{R}/principal-access", json={"user_id": a.teacher.id}), 201)
    rep = _ok(a.teacher.get(f"{R}/reports/summary"))
    assert rep["scope"]["viewer"] == "principal" and rep["packages"]["highest"] is None
    assert a.teacher.post(f"{R}/offers/{offer['id']}/revoke", json={"reason": "x y z"}).status_code == 403
    assert a.teacher.post(f"{R}/companies", json={"company_name": "Nope"}).status_code == 403
    assert all("package_lpa" not in r for r in _ok(a.teacher.get(f"{R}/placements")))
    assert b.teacher.get(f"{R}/reports/summary").status_code == 403
    # An upgrade approval row exists for RLS checks.
    _d2, aid2 = _application(a, cid, title="Two")
    o2 = _offer(a, aid2)
    _d3, aid3 = _application(a, cid, title="Three")
    o3 = _offer(a, aid3)
    _ok(a.student.post(f"{R}/me/offers/{o2['id']}/respond", json={"accept": True}))
    _ok(a.tpo.post(f"{R}/offers/{o3['id']}/upgrade-approval", json={"reason": "Better"}))
    for table in ("placement_principal_viewers", "placement_offer_upgrades"):
        mine = sql(f"SELECT count(*) AS n FROM {table} WHERE tenant_id = :t", {"t": a.tenant}, tenant=a.tenant)[0]["n"]
        assert mine >= 1, table
        assert sql(f"SELECT count(*) AS n FROM {table} WHERE tenant_id = :t", {"t": a.tenant}, tenant=b.tenant)[0]["n"] == 0
        assert sql(f"SELECT count(*) AS n FROM {table}", None, tenant=None)[0]["n"] == 0
    # Cross-institute rows are refused by RLS WITH CHECK.
    for stmt, params in (
        ("INSERT INTO placement_principal_viewers (tenant_id, user_id) VALUES (:t, :u)", {"t": a.tenant, "u": a.teacher.id}),
        ("INSERT INTO placement_offer_upgrades (tenant_id, student_id, offer_id, replaces_offer_id, reason) "
         "VALUES (:t, :s, :o, :o, 'x')", {"t": a.tenant, "s": a.student.id, "o": o3["id"]}),
    ):
        with pytest.raises(DBAPIError):
            sql(stmt, params, tenant=b.tenant)
