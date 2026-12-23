"""Reviewed institute onboarding API (Milestone 2, owner decision A).

Every route except ``/config`` is a 404 while INSTITUTE_REVIEW_ENABLED is off.
While it is on, public ``POST /tenants/signup`` is closed.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.rate_limit import limiter
from app.models import InstituteApplication, Lead, Tenant, User
from app.schemas import LeadOut
from app.services import institute_onboarding as svc
from pagination import Pagination, paginate, pagination_params

router = APIRouter(prefix="/institute-applications", tags=["institute-applications"])

SLUG = r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$"


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class ApplicationIn(_In):
    institution_name: str = Field(min_length=2, max_length=255)
    slug: str = Field(min_length=2, max_length=63, pattern=SLUG)
    contact_name: str = Field(min_length=1, max_length=255)
    contact_email: EmailStr
    contact_phone: str | None = Field(default=None, max_length=30)
    website: str | None = Field(default=None, max_length=300)
    message: str | None = Field(default=None, max_length=2000)

    @field_validator("contact_email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()

    @field_validator("website")
    @classmethod
    def _http_only(cls, v: str | None) -> str | None:
        if v and not v.lower().startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return v or None


class TokenIn(_In):
    token: str = Field(min_length=20, max_length=100)


class InfoIn(TokenIn):
    message: str = Field(min_length=1, max_length=2000)


class NoteIn(_In):
    note: str = Field(min_length=3, max_length=1000)


class ApproveIn(_In):
    # Only when the requested code is taken.
    slug: str | None = Field(default=None, min_length=2, max_length=63, pattern=SLUG)


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    institution_name: str
    slug: str
    contact_name: str
    contact_email: str
    contact_phone: str | None
    website: str | None
    message: str | None
    status: str
    approved_institute_id: int | None
    reviewed_at: datetime | None
    created_at: datetime


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    action: str
    actor_id: int | None
    note: str | None
    created_at: datetime


class DetailOut(BaseModel):
    application: ApplicationOut
    events: list[EventOut]
    invite_status: str | None
    # Returned once, right after approval / re-issue.
    accept_path: str | None = None


class InstituteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    is_active: bool
    deactivated_at: datetime | None
    created_at: datetime


def _detail(d: dict, token: str | None = None) -> DetailOut:
    return DetailOut(
        application=ApplicationOut.model_validate(d["application"]),
        events=[EventOut.model_validate(e) for e in d["events"]],
        invite_status=d["invite_status"],
        accept_path=f"/accept-invite?token={token}" if token else None,
    )


# --- public ----------------------------------------------------------------------------
@router.get("/config")
def config() -> dict:
    return {"review_enabled": settings.INSTITUTE_REVIEW_ENABLED}


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(svc.review_enabled)])
@limiter.limit("5/hour")
def apply(request: Request, response: Response, payload: ApplicationIn, db: Session = Depends(get_db)) -> dict:
    token = svc.submit(db, payload.model_dump())
    return {"status": "pending_review", "status_token": token}


# Tokens travel in the body, never in a URL, so they do not reach access logs.
@router.post("/status", dependencies=[Depends(svc.review_enabled)])
@limiter.limit("30/minute")
def application_status(request: Request, response: Response, payload: TokenIn, db: Session = Depends(get_db)) -> dict:
    return svc.applicant_view(db, payload.token)


@router.post("/provide-info", dependencies=[Depends(svc.review_enabled)])
@limiter.limit("10/minute")
def provide_info(request: Request, response: Response, payload: InfoIn, db: Session = Depends(get_db)) -> dict:
    return svc.provide_info(db, payload.token, payload.message)


# --- platform operator --------------------------------------------------------------------
@router.get("", response_model=list[ApplicationOut])
def list_applications(
    response: Response,
    state: str | None = Query(default=None, max_length=30),
    _: User = Depends(svc.platform_operator),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
):
    svc.open_scope(db)
    stmt = select(InstituteApplication).order_by(InstituteApplication.id.desc())
    if state:
        stmt = stmt.where(InstituteApplication.status == state)
    return list(paginate(db, response, stmt, page))


@router.get("/institutes", response_model=list[InstituteOut])
def list_institutes(
    response: Response,
    operator: User = Depends(svc.platform_operator),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
):
    stmt = select(Tenant).where(Tenant.id != operator.tenant_id).order_by(Tenant.name, Tenant.id)
    return list(paginate(db, response, stmt, page))


@router.post("/institutes/{tenant_id}/deactivate", response_model=InstituteOut)
def deactivate(tenant_id: int, payload: NoteIn, operator: User = Depends(svc.platform_operator),
               db: Session = Depends(get_db)):
    return svc.set_institute_active(db, operator, tenant_id, False, payload.note)


@router.post("/institutes/{tenant_id}/reactivate", response_model=InstituteOut)
def reactivate(tenant_id: int, payload: NoteIn, operator: User = Depends(svc.platform_operator),
               db: Session = Depends(get_db)):
    return svc.set_institute_active(db, operator, tenant_id, True, payload.note)


# --- Website messages (POST /leads). Unclaimed leads belong to no institute, so
# only an operator can read them. ------------------------------------------------
class MessageOut(LeadOut):
    created_at: datetime


@router.get("/messages", response_model=list[MessageOut])
def list_messages(
    response: Response,
    handled: bool = Query(default=False),
    _: User = Depends(svc.platform_operator),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
):
    stmt = select(Lead).where(Lead.tenant_id.is_(None), Lead.handled == handled)
    return list(paginate(db, response, stmt.order_by(Lead.id.desc()), page))


@router.post("/messages/{lead_id}/handled", response_model=MessageOut)
def mark_message_handled(lead_id: int, _: User = Depends(svc.platform_operator), db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if lead is None or lead.tenant_id is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    lead.handled = True
    db.commit()
    db.refresh(lead)
    return lead


@router.get("/{app_id}", response_model=DetailOut)
def get_application(app_id: int, _: User = Depends(svc.platform_operator), db: Session = Depends(get_db)):
    return _detail(svc.detail(db, app_id))


@router.post("/{app_id}/approve", response_model=DetailOut)
def approve(app_id: int, payload: ApproveIn, operator: User = Depends(svc.platform_operator),
            db: Session = Depends(get_db)):
    return _detail(*svc.approve(db, operator, app_id, payload.slug))


@router.post("/{app_id}/reject", response_model=DetailOut)
def reject(app_id: int, payload: NoteIn, operator: User = Depends(svc.platform_operator),
           db: Session = Depends(get_db)):
    return _detail(svc.decide(db, operator, app_id, "rejected", payload.note))


@router.post("/{app_id}/request-info", response_model=DetailOut)
def request_info(app_id: int, payload: NoteIn, operator: User = Depends(svc.platform_operator),
                 db: Session = Depends(get_db)):
    return _detail(svc.decide(db, operator, app_id, "info_requested", payload.note))


@router.post("/{app_id}/reissue-invite", response_model=DetailOut)
def reissue_invite(app_id: int, operator: User = Depends(svc.platform_operator), db: Session = Depends(get_db)):
    return _detail(*svc.reissue_invite(db, operator, app_id))
