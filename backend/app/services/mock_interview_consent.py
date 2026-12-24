"""CA-09 M5: explicit, per-session AI-processing consent for the AI Mock Interview.

Owner decision 2026-12-02: a mock interview needs its OWN consent - independent
of the CA-08 Career Intelligence consent, given actively for the specific
session before any AI processing. Selecting a résumé is not consent.

Two independent server-side layers (React only shows the notice):

1. ``require(db, s)`` - every service function that sends session data to the
   AI worker (plan + opening question, next question, report, coding hint,
   coding explanation follow-up, coding feedback) calls it first. Without a
   ``granted`` row for that session it raises 409 and nothing is called,
   claimed or recorded. It returns a ``ConsentProof``.
2. ``session_ai_scope(proof, student_id)`` is the ONLY way to open the AI usage
   scope for a session, and ``assert_transport_allowed`` (called first thing in
   ``mock_interview_ai._post``) refuses every worker call that is not inside
   such a scope for that same session and institute. A future call site that
   forgets layer 1 therefore fails closed instead of sending data.

The one worker path without a session is ``/interview/jd/skills`` (job-description
text only - no résumé, profile or answers). Owner decision 2026-12-02: it needs
its OWN explicit, action-level acknowledgement (``JD_NOTICE_VERSION`` sent with
the request; nothing stored). The transport accepts that path only inside
``jd_ai_scope`` - never with a session's consent, and a session never with it.

The record is minimal and immutable: student, institute, session, decision,
notice version, time. No résumé text or other content is copied into it.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import MockInterviewConsent, MockInterviewSession, User
from app.services import ai_usage

logger = logging.getLogger(__name__)

NOTICE_VERSION = "mi-ai-consent-v1"
SUBJECT_TYPE = "mock_interview_session"
JD_SKILLS_PATH = "/interview/jd/skills"

# --- /company/jd-skills: action-level acknowledgement (owner decision 2026-12-02) ---
JD_NOTICE_VERSION = "jd-ai-notice-v1"
JD_ACK_REQUIRED = (
    "Please confirm that the job-description text may be sent to the AI before mapping skills. "
    "Nothing was sent."
)
JD_STALE_NOTICE = "The AI notice for skill mapping has changed. Reload the page to read the current version."

CONSENT_REQUIRED = (
    "Please read the AI-processing notice for this interview and choose whether to "
    "continue. Nothing is sent to the AI until you agree."
)
_NOT_SETUP = "This interview has already started or ended, so its AI-processing choice can no longer be made."
_STALE_NOTICE = "The AI-processing notice has changed. Reload the page to read the current version."
_ALREADY = "You have already made your AI-processing choice for this interview."
DECLINED_MESSAGE = (
    "You chose not to allow AI processing, so this practice interview was cancelled. Nothing "
    "from it was sent to the AI. You can set up a new interview at any time."
)

PURPOSE = (
    "The AI interviewer uses this information to plan your practice interview, ask questions "
    "and follow-ups, evaluate your answers and write your practice feedback report."
)
PROCESSOR = (
    "It is processed by CampusAI's AI service, which sends it to the external AI model "
    "provider CampusAI is configured to use (Groq or Google Gemini)."
)
LIMITS = [
    "The feedback is practice only. It is not a hiring decision and is not shared with recruiters.",
    "Your camera video is never sent to the AI. Your name, e-mail address and attendance are not "
    "sent either, except for anything written in a résumé you select (its text is sent as it is).",
    "If you decline, this interview is cancelled and nothing from it is sent to the AI.",
    "Your choice applies to this interview only; you are asked again for every new interview.",
]


@dataclass(frozen=True)
class ConsentProof:
    """Evidence that a ``granted`` decision exists for one session."""

    tenant_id: int
    session_id: int
    notice_version: str


_active_proof: ContextVar[ConsentProof | None] = ContextVar("mi_consent_proof", default=None)
_jd_ack: ContextVar[bool] = ContextVar("mi_jd_ack", default=False)


def require_jd_ack(notice_version: str | None) -> None:
    """409 unless this request explicitly acknowledged the current JD notice."""
    if notice_version is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=JD_ACK_REQUIRED)
    if notice_version != JD_NOTICE_VERSION:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=JD_STALE_NOTICE)


@contextmanager
def jd_ai_scope(tenant_id: int, user_id: int) -> Iterator[None]:
    """The only scope in which the transport sends a job description (after ``require_jd_ack``)."""
    token = _jd_ack.set(True)
    try:
        with ai_usage.usage_context(tenant_id, user_id, subject_type="jd_skills"):
            yield
    finally:
        _jd_ack.reset(token)


def _row(db: Session, s: MockInterviewSession) -> MockInterviewConsent | None:
    return db.scalar(
        select(MockInterviewConsent).where(
            MockInterviewConsent.tenant_id == s.tenant_id,
            MockInterviewConsent.session_id == s.id,
            MockInterviewConsent.student_id == s.student_id,
        )
    )


def data_sent(db: Session, s: MockInterviewSession, user: User) -> list[str]:
    """Exactly what this session sends to the AI (see the payload builders in
    ``mock_interview.py``, ``mock_interview_report.py`` and the coding services)."""
    settings_line = (
        "Your interview settings: type, difficulty, duration, language, target role"
        + (" and company name" if s.company_name else "")
        + "."
    )
    if s.interview_type == "coding":
        return [
            settings_line,
            "The coding problems, the code you write and submit, your hint requests and your "
            "answers to the interviewer's questions about your code (only when your institute "
            "has AI hints and feedback turned on).",
            "No résumé or profile information is sent in a coding round.",
        ]
    from app.services import mock_interview as svc  # local import: avoids a cycle

    resume = svc.owned_resume(db, s.resume_id, user)
    items = [
        settings_line,
        "Your verified profile: your verified skills, the titles of up to 10 verified projects "
        "with your contribution notes, and your CGPA.",
        (
            f"The text of the résumé you selected (“{(resume.title or 'Untitled résumé')[:120]}”), "
            f"up to the first {svc.RESUME_CONTEXT_CHARS:,} characters."
            if resume is not None
            else "No résumé is selected for this interview, so no résumé text is sent."
        ),
    ]
    if (s.job_description or "").strip():
        items.append("The job description you entered for this interview.")
    if isinstance(svc._plan_meta(s).get("company"), dict):
        items.append("The published company profile you chose (institute-provided text).")
    items.append(
        "The interview questions and your answers (what you type, or the speech-to-text transcript "
        "you review before submitting)."
    )
    return items


def state(db: Session, s: MockInterviewSession, user: User) -> dict:
    from app.services import mock_interview as svc

    row = _row(db, s)
    expired = svc.ended_by_pending_expiry(s)
    return {
        "session_id": s.id,
        "notice_version": NOTICE_VERSION,
        "purpose": PURPOSE,
        "processor": PROCESSOR,
        "data_sent": data_sent(db, s, user),
        "limits": list(LIMITS),
        "decision": row.decision if row else None,
        "decided_notice_version": row.notice_version if row else None,
        "decided_at": row.decided_at if row else None,
        "message": (svc.MSG_PENDING_EXPIRED if expired
                    else DECLINED_MESSAGE if row is not None and row.decision == "declined" else None),
        "can_decide": row is None and s.status == "setup",
        "expires_at": svc.pending_expires_at(s) if s.status == "setup" else None,
    }


def record(db: Session, user: User, s: MockInterviewSession, decision: str, notice_version: str) -> dict:
    """Store the student's decision for this session (idempotent, immutable)."""
    from app.services import mock_interview as svc

    svc.refuse_if_pending_expired(s)  # CA-09 M7: an expired interview takes no decision
    existing = _row(db, s)
    if existing is not None:
        if existing.decision != decision:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_ALREADY)
        return state(db, s, user)  # same choice again: no change
    if notice_version != NOTICE_VERSION:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_STALE_NOTICE)
    if s.status != "setup":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_NOT_SETUP)

    s_id, tenant_id = s.id, s.tenant_id
    db.add(
        MockInterviewConsent(
            tenant_id=tenant_id, session_id=s_id, student_id=user.id,
            decision=decision, notice_version=NOTICE_VERSION,
        )
    )
    try:
        db.commit()
    except IntegrityError:  # a parallel request recorded first
        db.rollback()
        winner = _row(db, s)
        if winner is None or winner.decision != decision:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_ALREADY) from None
        return state(db, s, user)
    logger.info("mock interview %s: AI-processing consent %s (%s)", s_id, decision, NOTICE_VERSION)

    if decision == "declined":
        _cancel(db, s)
    from app.services import mock_interview as svc

    return state(db, svc._reload(db, s_id), user)


def _cancel(db: Session, s: MockInterviewSession) -> None:
    """Declined: the session ends without any AI processing (first end wins)."""
    from app.services import mock_interview as svc
    from app.services import mock_interview_coding as coding

    if coding.is_coding(s):
        coding.end(db, s, abandon=True)
        return
    meta = svc._plan_meta(s)
    meta.pop("lease", None)
    meta["end_reason"] = "consent_declined"
    now = svc.utcnow()
    db.execute(
        update(MockInterviewSession)
        .where(
            MockInterviewSession.id == s.id,
            MockInterviewSession.tenant_id == s.tenant_id,
            MockInterviewSession.status.in_(svc.ACTIVE_STATUSES),
        )
        .values(status="abandoned", plan_json=meta, completed_at=now, updated_at=now)
    )
    db.commit()


def require(db: Session, s: MockInterviewSession) -> ConsentProof:
    """409 unless the student granted AI processing for THIS session."""
    row = _row(db, s)
    if row is None or row.decision != "granted":
        logger.info("mock interview %s: AI step refused, no consent", s.id)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CONSENT_REQUIRED)
    return ConsentProof(tenant_id=s.tenant_id, session_id=s.id, notice_version=row.notice_version)


def proof_or_none(db: Session, s: MockInterviewSession) -> ConsentProof | None:
    """For mid-round steps whose callers already handle "AI unavailable"."""
    try:
        return require(db, s)
    except HTTPException:
        return None


@contextmanager
def session_ai_scope(proof: ConsentProof, student_id: int) -> Iterator[None]:
    """The AI usage scope for one session, opened only with that session's proof."""
    token = _active_proof.set(proof)
    try:
        with ai_usage.usage_context(
            proof.tenant_id, student_id, subject_type=SUBJECT_TYPE, subject_id=proof.session_id
        ):
            yield
    finally:
        _active_proof.reset(token)


def assert_transport_allowed(path: str) -> None:
    """Fail closed at the worker transport: a session call needs its own proof,
    a job-description call its own acknowledgement scope."""
    ctx = ai_usage.current_context()
    if path == JD_SKILLS_PATH:
        if _jd_ack.get() and ctx is not None and ctx.subject_type == "jd_skills":
            return
        logger.error("mock interview worker call %s refused: no JD acknowledgement in scope", path)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=JD_ACK_REQUIRED)
    proof = _active_proof.get()
    if (
        ctx is None
        or proof is None
        or ctx.subject_type != SUBJECT_TYPE
        or ctx.subject_id != str(proof.session_id)
        or ctx.tenant_id != proof.tenant_id
    ):
        logger.error("mock interview worker call %s refused: no consent proof in scope", path)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CONSENT_REQUIRED)
