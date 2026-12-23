"""Shared helpers for the API flow tests (no fixtures here; see conftest.py).

Extracted unchanged from test_core_flows.py (Phase 5J) so several test modules
can build API-driven synthetic institutes without importing each other.
"""

from __future__ import annotations

from types import SimpleNamespace

MARK = "zz-api-iso"
EMAIL_DOMAIN = "zz-api-iso.example.com"


def _d(r) -> str:
    try:
        d = r.json().get("detail")
    except Exception:  # noqa: BLE001
        d = None
    return f"http={r.status_code} detail={d!r}"


class Actor(SimpleNamespace):
    """A logged-in user: own cookie session + ids. Password never printed.

    __repr__ is overridden: SimpleNamespace's default repr would include the
    password (and pytest prints reprs in assertion failures).
    """

    def __repr__(self) -> str:
        return f"Actor(role={getattr(self, 'role', '?')!r}, id={getattr(self, 'id', '?')!r})"

    __str__ = __repr__

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, **kw):
        return self.client.post(url, **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, **kw)

    def put(self, url, **kw):
        return self.client.put(url, **kw)


def mi_grant(actor, session_id: int) -> None:
    """CA-09 M5: the student's explicit per-session AI-processing consent, through
    the real API (as the consent step in the UI does), before starting a session."""
    from app.services.mock_interview_consent import NOTICE_VERSION

    r = actor.post(f"/v1/mock-interview/sessions/{session_id}/consent",
                   json={"decision": "granted", "notice_version": NOTICE_VERSION})
    assert r.status_code == 200, _d(r)


def allow_ai(actor, profile=True, allowed=True):
    """Give ``actor``'s AI consent through the API (mentor, resume, ATS, proof scoring)."""
    from app.services.career_intelligence import NOTICE_VERSION

    r = actor.put("/v1/ai-consent", json={
        "ai_processing": allowed, "profile_context": profile and allowed, "notice_version": NOTICE_VERSION})
    assert r.status_code == 200, _d(r)
    return actor
