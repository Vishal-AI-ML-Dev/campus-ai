"""CA-09 M5 test helper: record the student's explicit AI-processing consent for a
session through the real API, as the consent step in the UI does.

No assertion here on purpose: callers that start an already-ended session expect
start's own 409, and consent is (correctly) refused for such sessions too.
"""

from app.services.mock_interview_consent import NOTICE_VERSION

GRANT = {"decision": "granted", "notice_version": NOTICE_VERSION}
DECLINE = {"decision": "declined", "notice_version": NOTICE_VERSION}


def grant(post, base: str, session_id: int, **kwargs):
    """``post`` is ``client.post`` or a pg-suite actor's ``post``."""
    return post(f"{base}/sessions/{session_id}/consent", json=GRANT, **kwargs)


def scope(tenant_id: int, user_id: int, session_id: int = 1):
    """TRANSPORT-LEVEL UNIT TESTS ONLY: the AI scope a consented session would
    open, without going through the API (the consent gate itself is tested in
    ``test_mock_interview_consent.py``)."""
    from app.services.mock_interview_consent import ConsentProof, session_ai_scope

    return session_ai_scope(ConsentProof(tenant_id, session_id, NOTICE_VERSION), user_id)
