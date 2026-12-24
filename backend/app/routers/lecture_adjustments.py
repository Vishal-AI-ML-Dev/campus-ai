"""Smart Timetable API: one-day substitute lectures (Milestone 2).

404 unless SMART_TIMETABLE_ENABLED is on and the institute is listed. The admin
routes are read-only: no admin or TPO approves anything.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import apply_tenant_guc
from app.models import LectureAdjustment, User
from app.services import lecture_adjustment as svc
from pagination import Pagination, paginate, pagination_params

router = APIRouter(
    prefix="/lecture-adjustments", tags=["lecture-adjustments"], dependencies=[Depends(apply_tenant_guc)]
)


class AdjustmentRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    timetable_entry_id: int
    date: date
    reason: str = Field(min_length=3, max_length=500)


@router.get("/access")
def access(user: User = Depends(svc.require_enabled)) -> dict:
    return {"enabled": True}


@router.get("/day")
def day(on: date = Query(alias="date"), user: User = Depends(svc.require_enabled), db: Session = Depends(get_db)):
    """The caller's own lectures on one date, substitutes included."""
    return svc.day_schedule(db, user, on)


@router.get("/mine")
def mine(user: User = Depends(svc.require_teacher), db: Session = Depends(get_db)):
    return svc.mine(db, user)


@router.post("", status_code=201)
def request_adjustment(payload: AdjustmentRequest, user: User = Depends(svc.require_teacher),
                       db: Session = Depends(get_db)):
    adj = svc.request(db, user, payload.timetable_entry_id, payload.date, payload.reason)
    return svc.out(db, adj, user)


@router.post("/{adj_id}/accept")
def accept(adj_id: int, user: User = Depends(svc.require_teacher), db: Session = Depends(get_db)):
    return svc.out(db, svc.accept(db, user, adj_id), user)


@router.post("/{adj_id}/reject")
def reject(adj_id: int, user: User = Depends(svc.require_teacher), db: Session = Depends(get_db)):
    return svc.out(db, svc.reject(db, user, adj_id), user)


@router.post("/{adj_id}/cancel")
def cancel(adj_id: int, user: User = Depends(svc.require_teacher), db: Session = Depends(get_db)):
    return svc.out(db, svc.cancel(db, user, adj_id), user)


@router.get("/audit")
def audit(
    response: Response,
    user: User = Depends(svc.require_admin),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
):
    """Every adjustment of the admin's institute with its full history (read-only)."""
    stmt = (select(LectureAdjustment).where(LectureAdjustment.tenant_id == user.tenant_id)
            .order_by(LectureAdjustment.id.desc()))
    return [svc.audit_row(db, a) for a in paginate(db, response, stmt, page)]
