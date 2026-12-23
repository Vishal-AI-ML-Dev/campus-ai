"""AI consent for the AI Mentor, Resume, ATS and proof scoring (owner decision D).

The same recorded, versioned, revocable consent as Career Intelligence (one row
per person, audited), reachable in every institute - also where that feature is
off. Mock interviews keep their own per-session consent.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.models import User
from app.schemas.career_intelligence import ConsentUpdate
from app.services import career_intelligence as svc

router = APIRouter(prefix="/ai-consent", tags=["ai-consent"])


@router.get("")
def get_ai_consent(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """The notice, the caller's own choice, and whether it is needed at all."""
    return {"required": svc.ai_consent_required(user), **svc.consent_state(db, user)}


@router.put("")
def put_ai_consent(
    payload: ConsentUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Record the caller's own choice (409 if the notice changed meanwhile)."""
    state = svc.set_consent(db, user, payload.ai_processing, payload.profile_context, payload.notice_version)
    return {"required": svc.ai_consent_required(user), **state}
