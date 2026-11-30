"""CA-07 Placement & Recruitment Management on real Postgres (FORCE RLS, NOBYPASSRLS role).

Opt-in (skipped without RLS_TEST_DATABASE_URL; see conftest.py for the
fail-closed safety gate). Mirrors the key tests/test_placement_recruitment.py
guarantees against the real database, running as app_user:

* the full placement flow (company -> verification -> drive -> apply ->
  shortlist -> round -> schedule -> result -> offer -> acceptance -> record)
  works on Postgres, including the additive ``offer_status`` value ``expired``;
* every CA-07 table is tenant-stamped and invisible under another institute's
  GUC or with no GUC; cross-institute rows are refused by the database
  (composite FKs + RLS WITH CHECK);
* institute B never reaches institute A's records through the API (404);
* an offer response blocks on the shared per-student lock and re-checks after
  it (a withdrawal committed meanwhile wins; the response gets 409).

Synthetic data only; the ``campus`` fixture deletes its tenants (cascade), which
also proves the CA-07 tables never block an institute deletion.
"""

from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from flowkit import _d

R = "/v1/recruitment"
P = "/v1/placement"
TABLES = (
    "placement_company_profiles", "placement_recruiter_contacts", "placement_drive_details",
    "placement_application_snapshots", "placement_rounds", "placement_round_candidates",
    "placement_activity_events", "placement_records", "placement_notification_log",
)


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


def _pipeline(t, name="Acme"):
    cid = _ok(t.tpo.post(f"{R}/companies", json={"company_name": f"{name} {t.key}", "industry": "IT"}), 201)["id"]
    _ok(t.tpo.post(f"{R}/companies/{cid}/verification", json={"status": "verified"}))
    did = _ok(t.tpo.post(f"{R}/drives", json={"company_id": cid, "role_title": "SDE", "package_lpa": 10.0,
                                             "settings": {}}), 201)["id"]
    _ok(t.tpo.post(f"{R}/drives/{did}/lifecycle", json={"to": "published"}))
    aid = _ok(t.student.post(f"{P}/drives/{did}/apply"), 201)["id"]
    _ok(t.tpo.patch(f"{P}/applications/{aid}/status", json={"status": "shortlisted"}))
    return cid, did, aid


def test_pg_full_flow_rls_and_isolation(on, sql):
    a, b = on.a, on.b
    cid, did, aid = _pipeline(a)
    rid = _ok(a.tpo.post(f"{R}/drives/{did}/rounds", json={"name": "Technical", "round_type": "technical_interview"}), 201)["id"]
    assert _ok(a.tpo.post(f"{R}/rounds/{rid}/candidates", json={"application_ids": [aid]}))[0]["ok"] is True
    cand = _ok(a.tpo.get(f"{R}/rounds/{rid}/candidates"))[0]
    start = datetime.now(timezone.utc) + timedelta(days=1)
    _ok(a.tpo.put(f"{R}/candidates/{cand['id']}/schedule", json={
        "scheduled_start": start.isoformat(), "scheduled_end": (start + timedelta(minutes=45)).isoformat(),
        "mode": "online", "meeting_url": "https://meet.example.com/x"}))
    _ok(a.tpo.put(f"{R}/candidates/{cand['id']}/attendance", json={"attendance": "present"}))
    _ok(a.tpo.put(f"{R}/candidates/{cand['id']}/result", json={"outcome": "passed", "feedback": "Confidential"}))
    assert _ok(a.tpo.post(f"{R}/rounds/{rid}/publish"))["published"] == 1
    _ok(a.tpo.patch(f"{P}/applications/{aid}/status", json={"status": "selected"}))
    offer = _ok(a.tpo.post(f"{R}/offers", json={"application_id": aid, "package_lpa": 11.5,
                                               "expires_on": (date.today() + timedelta(days=3)).isoformat()}), 201)
    accepted = _ok(a.student.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True}))
    assert accepted["status"] == "accepted" and accepted["placement_record_id"]
    journey = _ok(a.student.get(f"{R}/me/journey"))
    assert journey["placed"] is True and "Confidential" not in str(journey)
    rep = _ok(a.tpo.get(f"{R}/reports/summary"))
    assert rep["totals"]["placed"] == 1 and rep["packages"]["highest"] == 11.5

    # The additive enum value works on Postgres.
    _c2, _d2, aid2 = _pipeline(a, "Globex")
    o2 = _ok(a.tpo.post(f"{R}/offers", json={"application_id": aid2, "expires_on": date.today().isoformat()}), 201)
    sql("UPDATE offers SET expires_on = :d WHERE id = :o", {"d": date.today() - timedelta(days=1), "o": o2["id"]},
        tenant=a.tenant)
    r = a.student.post(f"{R}/me/offers/{o2['id']}/respond", json={"accept": True})
    assert r.status_code == 409, _d(r)
    st = sql("SELECT status::text AS s FROM offers WHERE id = :o", {"o": o2["id"]}, tenant=a.tenant)[0]["s"]
    assert st == "expired"

    # B creates its own rows, so every table has rows of both institutes.
    _pipeline(b)
    for table in TABLES:
        mine = sql(f"SELECT DISTINCT tenant_id FROM {table}", tenant=a.tenant)
        assert {r["tenant_id"] for r in mine} <= {a.tenant}, table
        assert sql(f"SELECT count(*) AS n FROM {table} WHERE tenant_id = :t", {"t": a.tenant},
                   tenant=b.tenant)[0]["n"] == 0, table
        assert sql(f"SELECT count(*) AS n FROM {table}")[0]["n"] == 0, table  # no GUC -> nothing
    assert sql("SELECT count(*) AS n FROM placement_records", tenant=a.tenant)[0]["n"] == 1

    # Database-level refusals of cross-institute rows.
    with pytest.raises(DBAPIError):  # B-stamped candidate in A's round (composite FK)
        sql("INSERT INTO placement_round_candidates (tenant_id, round_id, application_id, student_id) "
            "VALUES (:t, :r, :a, :s)", {"t": b.tenant, "r": rid, "a": aid, "s": b.student.id}, tenant=b.tenant)
    with pytest.raises(DBAPIError):  # A-stamped row written while acting as B (WITH CHECK)
        sql("INSERT INTO placement_activity_events (tenant_id, entity_type, entity_id, action) "
            "VALUES (:t, 'company', 1, 'x')", {"t": a.tenant}, tenant=b.tenant)
    with pytest.raises(DBAPIError):  # company profile pointing at another institute's company
        sql("INSERT INTO placement_company_profiles (tenant_id, company_id) VALUES (:t, :c)",
            {"t": b.tenant, "c": cid}, tenant=b.tenant)

    # API: B never reaches A's records.
    for path in (f"/companies/{cid}", f"/drives/{did}", f"/applications/{aid}", f"/rounds/{rid}/candidates",
                 f"/offers/{offer['id']}/history", f"/placements/{accepted['placement_record_id']}"):
        assert b.tpo.get(R + path).status_code == 404, path
    assert b.student.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": False}).status_code == 404
    assert _ok(b.tpo.get(f"{R}/reports/summary"))["totals"]["placed"] == 0
    actions = {r["action"] for r in sql("SELECT action FROM audit_logs", tenant=a.tenant)}
    assert {"recruitment.company_create", "recruitment.offer_issue", "recruitment.offer_response"} <= actions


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
    raise AssertionError("the offer response never blocked on the student lock")


def test_pg_offer_response_waits_for_student_lock(on, aux_engine, sql):
    a = on.a
    _cid, _did, aid = _pipeline(a, "LockCo")
    offer = _ok(a.tpo.post(f"{R}/offers", json={"application_id": aid,
                                               "expires_on": (date.today() + timedelta(days=3)).isoformat()}), 201)
    out: dict = {}
    with aux_engine.connect() as holder:
        tx = holder.begin()
        holder.execute(text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(a.tenant)})
        holder.execute(text("SELECT id FROM users WHERE id = :s FOR UPDATE"), {"s": a.student.id})
        th = threading.Thread(target=lambda: out.setdefault(
            "r", a.student.post(f"{R}/me/offers/{offer['id']}/respond", json={"accept": True})))
        th.start()
        _wait_until_blocked(aux_engine)
        assert "r" not in out  # still waiting
        holder.execute(text("UPDATE offers SET status = 'withdrawn' WHERE id = :o"), {"o": offer["id"]})
        tx.commit()
    th.join(60)
    assert out["r"].status_code == 409, _d(out["r"])
    assert sql("SELECT count(*) AS n FROM placement_records WHERE offer_id = :o", {"o": offer["id"]},
               tenant=a.tenant)[0]["n"] == 0
