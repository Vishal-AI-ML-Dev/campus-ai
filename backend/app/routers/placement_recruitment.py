"""CA-07 Placement & Recruitment Management API (/v1/recruitment).

Gate (D1): PLACEMENT_RECRUITMENT_ENABLED + PLACEMENT_RECRUITMENT_TENANT_IDS and
Placement Hub v2 on for the institute; off = every route here is a 404.

Roles (checked on the server for every route, never only in the UI):
* TPO / admin ("managers"; admin = principal, D4): companies, recruiter records,
  drives, rounds, schedules, results, offers, placement records, reports.
* Teacher with a department grant (HOD, Policy F) or the principal oversight
  grant (Policy G): read-only reports and placement records (granted
  departments / whole institute) WITHOUT individual packages; without a grant
  403. Admin keeps its full rights; a principal grant never adds any.
* Student: ``/me/...`` only - own journey, own offers; never feedback or scores.
* Recruiter: ``/recruiter/...`` only - own company's drives and the
  shortlisted/selected candidates in their rounds; draft results only.

Shortlisting itself stays on the Placement Hub v2 routes (``/placement/...``:
applicants, single and bulk status, history), which CA-07 reuses.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.quota import heavy_request
from app.core.security import apply_tenant_guc
from app.models import Drive, Offer, User, UserRole
from app.schemas.placement_recruitment import (
    AccessOut,
    ActiveIn,
    AddCandidatesIn,
    ApplicationDetailOut,
    AttendanceIn,
    CancelIn,
    CandidateOut,
    CompanyDetailOut,
    CompanyIn,
    CompanyOut,
    CorrectionIn,
    DriveDetailsFields,
    DriveLifecycleIn,
    EventOut,
    ExpirySweepOut,
    ItemResultOut,
    JourneyOut,
    NotificationLogOut,
    OfferIssueIn,
    OfferRevokeIn,
    OfferUpgradeIn,
    OfferRespondIn,
    OfferWithdrawIn,
    PlacementRecordOut,
    PlacementRecordReadOut,
    PlacementRecordUpdateIn,
    PrincipalViewerIn,
    PrincipalViewerOut,
    PublishOut,
    RecruiterContactIn,
    RecruiterContactOut,
    RecruiterInviteIn,
    RecruiterInviteOut,
    RevocationRequestIn,
    RecruitmentDriveOut,
    RecruitmentOfferOut,
    ReportOut,
    ResultIn,
    RoundIn,
    RoundOrderIn,
    RoundOut,
    RoundStatusIn,
    ScheduleIn,
    SettingsIn,
    SettingsOut,
    SyncOut,
    VerificationIn,
    ViewerIn,
    ViewerOut,
)
from app.routers.audit import record_audit
from app.services import institute_admin as writers
from app.services import oversight
from app.services import placement_recruitment as svc
from pagination import Pagination, paginate, paginate_rows, pagination_params

router = APIRouter(
    prefix="/recruitment",
    tags=["placement-recruitment"],
    dependencies=[Depends(apply_tenant_guc), Depends(svc.require_recruitment)],
)


def manager(current_user: User = Depends(svc.require_recruitment)) -> User:
    svc.require_manager(current_user)
    return current_user


def student(current_user: User = Depends(svc.require_recruitment)) -> User:
    if current_user.role != UserRole.student:
        raise svc.forbidden()
    return current_user


def recruiter(current_user: User = Depends(svc.require_recruitment)) -> User:
    if current_user.role != UserRole.recruiter:
        raise svc.forbidden()
    return current_user


def any_user(current_user: User = Depends(svc.require_recruitment)) -> User:
    return current_user


def _drive(db: Session, user: User, drive_id: int) -> Drive:
    drive = db.get(Drive, drive_id)
    if drive is None or drive.tenant_id != user.tenant_id:
        raise svc.not_found("Drive")
    return drive


# --- Access ------------------------------------------------------------------------
@router.get("/access", response_model=AccessOut)
def my_access(user: User = Depends(any_user), db: Session = Depends(get_db)) -> dict:
    return svc.access(db, user)


@router.get("/options")
def form_options(user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    """Departments, companies and teachers for the staff forms (own institute only)."""
    return svc.options(db, user)


# --- Companies ---------------------------------------------------------------------
@router.get("/companies", response_model=list[CompanyOut])
def list_companies(
    response: Response,
    q: str | None = Query(default=None, max_length=100),
    verification: Literal["pending", "verified", "rejected"] | None = None,
    active: bool | None = None,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    rows = paginate_rows(db, response, svc.companies_stmt(user.tenant_id, q, verification, active), page)
    return svc.company_out_many(db, user.tenant_id, [(c, p) for c, p in rows])


@router.post("/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def create_company(data: CompanyIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    return svc.company_out(db, svc.create_company(db, user, data))


@router.get("/companies/{company_id}", response_model=CompanyDetailOut)
def get_company(company_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    return svc.company_detail(db, svc.require_company(db, user.tenant_id, company_id))


@router.put("/companies/{company_id}", response_model=CompanyOut)
def update_company(company_id: int, data: CompanyIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    company = svc.require_company(db, user.tenant_id, company_id)
    return svc.company_out(db, svc.update_company(db, user, company, data))


@router.post("/companies/{company_id}/verification", response_model=CompanyOut)
def verify_company(company_id: int, data: VerificationIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    company = svc.require_company(db, user.tenant_id, company_id)
    return svc.company_out(db, svc.set_verification(db, user, company, data))


@router.post("/companies/{company_id}/active", response_model=CompanyOut)
def activate_company(company_id: int, data: ActiveIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    company = svc.require_company(db, user.tenant_id, company_id)
    return svc.company_out(db, svc.set_company_active(db, user, company, data.active, data.reason))


@router.get("/companies/{company_id}/history", response_model=list[EventOut])
def company_history(company_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    company = svc.require_company(db, user.tenant_id, company_id)
    return svc.list_events(db, user.tenant_id, "company", company.id)


@router.get("/companies/{company_id}/recruiters", response_model=list[RecruiterContactOut])
def company_recruiters(company_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    company = svc.require_company(db, user.tenant_id, company_id)
    contacts = list(db.scalars(svc.contacts_stmt(user.tenant_id, company.id, None)))
    return svc.contacts_out(db, user.tenant_id, contacts)


@router.post("/companies/{company_id}/recruiters", response_model=RecruiterContactOut, status_code=status.HTTP_201_CREATED)
def add_recruiter(company_id: int, data: RecruiterContactIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    company = svc.require_company(db, user.tenant_id, company_id)
    contact = svc.create_contact(db, user, company, data)
    return svc.contacts_out(db, user.tenant_id, [contact])[0]


# --- Recruiter records -------------------------------------------------------------
@router.get("/recruiters", response_model=list[RecruiterContactOut])
def list_recruiters(
    response: Response,
    company_id: int | None = None,
    q: str | None = Query(default=None, max_length=100),
    user: User = Depends(manager),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    contacts = list(paginate(db, response, svc.contacts_stmt(user.tenant_id, company_id, q), page))
    return svc.contacts_out(db, user.tenant_id, contacts)


@router.put("/recruiters/{contact_id}", response_model=RecruiterContactOut)
def update_recruiter(contact_id: int, data: RecruiterContactIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    contact = svc.update_contact(db, user, svc.require_contact(db, user.tenant_id, contact_id), data)
    return svc.contacts_out(db, user.tenant_id, [contact])[0]


@router.post("/recruiters/{contact_id}/active", response_model=RecruiterContactOut)
def activate_recruiter(contact_id: int, data: ActiveIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    contact = svc.require_contact(db, user.tenant_id, contact_id)
    contact = svc.set_contact_active(db, user, contact, data.active, data.reason)
    return svc.contacts_out(db, user.tenant_id, [contact])[0]


@router.post("/recruiters/{contact_id}/invite", response_model=RecruiterInviteOut, status_code=status.HTTP_201_CREATED)
def invite_recruiter(contact_id: int, data: RecruiterInviteIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    return svc.invite_contact(db, user, svc.require_contact(db, user.tenant_id, contact_id), data.expires_in_days)


@router.get("/recruiters/{contact_id}/history", response_model=list[EventOut])
def recruiter_history(contact_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    contact = svc.require_contact(db, user.tenant_id, contact_id)
    return svc.list_events(db, user.tenant_id, "recruiter", contact.id)


# --- Drives ------------------------------------------------------------------------
@router.get("/drives", response_model=list[RecruitmentDriveOut])
def list_drives(
    response: Response,
    q: str | None = Query(default=None, max_length=100),
    lifecycle: Literal["draft", "published", "closed", "completed", "cancelled"] | None = None,
    company_id: int | None = None,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    drives = list(paginate(db, response, svc.drives_stmt(user.tenant_id, q, lifecycle, company_id), page))
    return svc.drives_out(db, user.tenant_id, drives)


@router.post("/drives", response_model=RecruitmentDriveOut, status_code=status.HTTP_201_CREATED)
def create_drive(data: DriveDetailsFields, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    drive = svc.create_drive(db, user, data)
    return svc.drives_out(db, user.tenant_id, [drive])[0]


@router.get("/drives/{drive_id}", response_model=RecruitmentDriveOut)
def get_drive(drive_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    return svc.drives_out(db, user.tenant_id, [_drive(db, user, drive_id)])[0]


@router.put("/drives/{drive_id}", response_model=RecruitmentDriveOut)
def update_drive(drive_id: int, data: DriveDetailsFields, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    drive = svc.update_drive(db, user, _drive(db, user, drive_id), data)
    return svc.drives_out(db, user.tenant_id, [drive])[0]


@router.post("/drives/{drive_id}/lifecycle", response_model=RecruitmentDriveOut)
def drive_lifecycle(drive_id: int, data: DriveLifecycleIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    drive = _drive(db, user, drive_id)
    svc.transition(db, user, drive, data.to, data.reason)
    db.refresh(drive)
    return svc.drives_out(db, user.tenant_id, [drive])[0]


@router.get("/drives/{drive_id}/history", response_model=list[EventOut])
def drive_history(drive_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    drive = _drive(db, user, drive_id)
    return svc.list_events(db, user.tenant_id, "drive", drive.id)


@router.get("/drives/{drive_id}/rounds", response_model=list[RoundOut])
def drive_rounds(drive_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    drive = _drive(db, user, drive_id)
    return svc.rounds_out(db, user.tenant_id, svc.list_rounds(db, drive))


@router.post("/drives/{drive_id}/rounds", response_model=RoundOut, status_code=status.HTTP_201_CREATED)
def create_round(drive_id: int, data: RoundIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    rnd = svc.create_round(db, user, _drive(db, user, drive_id), data)
    return svc.rounds_out(db, user.tenant_id, [rnd])[0]


@router.put("/drives/{drive_id}/rounds/order", response_model=list[RoundOut])
def reorder_rounds(drive_id: int, data: RoundOrderIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    rounds = svc.reorder_rounds(db, user, _drive(db, user, drive_id), data.round_ids)
    return svc.rounds_out(db, user.tenant_id, rounds)


# --- Applications ------------------------------------------------------------------
@router.get("/applications/{application_id}", response_model=ApplicationDetailOut)
def application_detail(application_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    return svc.application_detail(db, user.tenant_id, application_id)


# --- Rounds ------------------------------------------------------------------------
@router.put("/rounds/{round_id}", response_model=RoundOut)
def update_round(round_id: int, data: RoundIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    rnd, drive = svc.require_round(db, user.tenant_id, round_id)
    return svc.rounds_out(db, user.tenant_id, [svc.update_round(db, user, rnd, drive, data)])[0]


@router.post("/rounds/{round_id}/status", response_model=RoundOut)
def round_status(round_id: int, data: RoundStatusIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    rnd, drive = svc.require_round(db, user.tenant_id, round_id)
    return svc.rounds_out(db, user.tenant_id, [svc.set_round_status(db, user, rnd, drive, data.to, data.reason)])[0]


@router.get("/rounds/{round_id}/candidates", response_model=list[CandidateOut])
def round_candidates(
    round_id: int,
    response: Response,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    rnd, _drive_ = svc.require_round(db, user.tenant_id, round_id)
    rows = paginate_rows(db, response, svc.candidates_stmt(user.tenant_id, rnd.id), page)
    return svc.candidates_out(db, user.tenant_id, rows)


@router.post("/rounds/{round_id}/candidates", response_model=list[ItemResultOut])
def add_candidates(round_id: int, data: AddCandidatesIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    rnd, drive = svc.require_round(db, user.tenant_id, round_id)
    return svc.add_candidates(db, user, rnd, drive, data.application_ids)


@router.post("/rounds/{round_id}/publish", response_model=PublishOut)
def publish_results(round_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    rnd, drive = svc.require_round(db, user.tenant_id, round_id)
    return svc.publish_results(db, user, rnd, drive)


@router.get("/rounds/{round_id}/history", response_model=list[EventOut])
def round_history(round_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    rnd, _d = svc.require_round(db, user.tenant_id, round_id)
    return svc.list_events(db, user.tenant_id, "round", rnd.id)


# --- Round candidates --------------------------------------------------------------
def _cand_out(db: Session, user: User, cand_id: int) -> dict:
    rows = db.execute(svc.candidates_stmt(user.tenant_id, db.get(svc.PlacementRoundCandidate, cand_id).round_id)
                      .where(svc.PlacementRoundCandidate.id == cand_id)).all()
    return svc.candidates_out(db, user.tenant_id, rows)[0]


@router.put("/candidates/{candidate_id}/schedule", response_model=CandidateOut)
def schedule(candidate_id: int, data: ScheduleIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    cand, rnd, drive = svc.require_candidate(db, user.tenant_id, candidate_id)
    svc.schedule(db, user, cand, rnd, drive, data)
    return _cand_out(db, user, candidate_id)


@router.post("/candidates/{candidate_id}/cancel", response_model=CandidateOut)
def cancel(candidate_id: int, data: CancelIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    cand, rnd, drive = svc.require_candidate(db, user.tenant_id, candidate_id)
    svc.cancel_schedule(db, user, cand, rnd, drive, data)
    return _cand_out(db, user, candidate_id)


@router.put("/candidates/{candidate_id}/attendance", response_model=CandidateOut)
def attendance(candidate_id: int, data: AttendanceIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    cand, rnd, drive = svc.require_candidate(db, user.tenant_id, candidate_id)
    svc.set_attendance(db, user, cand, rnd, drive, data)
    return _cand_out(db, user, candidate_id)


@router.put("/candidates/{candidate_id}/result", response_model=CandidateOut)
def result(candidate_id: int, data: ResultIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    cand, rnd, drive = svc.require_candidate(db, user.tenant_id, candidate_id)
    svc.record_result(db, user, cand, rnd, drive, data)
    return _cand_out(db, user, candidate_id)


@router.post("/candidates/{candidate_id}/correct", response_model=CandidateOut)
def correct(candidate_id: int, data: CorrectionIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    cand, rnd, drive = svc.require_candidate(db, user.tenant_id, candidate_id)
    svc.correct_result(db, user, cand, rnd, drive, data)
    return _cand_out(db, user, candidate_id)


@router.delete("/candidates/{candidate_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_candidate(candidate_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> Response:
    cand, rnd, _drive_ = svc.require_candidate(db, user.tenant_id, candidate_id)
    svc.remove_candidate(db, user, cand, rnd)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/candidates/{candidate_id}/history", response_model=list[EventOut])
def candidate_history(candidate_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    cand, _r, _d = svc.require_candidate(db, user.tenant_id, candidate_id)
    return svc.list_events(db, user.tenant_id, "round_candidate", cand.id)


# --- Offers ------------------------------------------------------------------------
@router.get("/offers", response_model=list[RecruitmentOfferOut])
def list_offers(
    response: Response,
    status_filter: Literal["extended", "accepted", "declined", "withdrawn", "expired", "revoked"] | None = Query(default=None, alias="status"),
    drive_id: int | None = None,
    company_id: int | None = None,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    svc.sweep_expiry(db, user.tenant_id)
    offers = list(paginate(db, response, svc.offers_stmt(user.tenant_id, status_filter, drive_id, company_id), page))
    return svc.offers_out(db, user.tenant_id, offers)


@router.post("/offers", response_model=RecruitmentOfferOut, status_code=status.HTTP_201_CREATED)
def issue_offer(data: OfferIssueIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    offer = svc.issue_offer(db, user, data)
    return svc.offers_out(db, user.tenant_id, [offer])[0]


@router.post("/offers/expiry-check", response_model=ExpirySweepOut)
def expiry_check(user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    return svc.sweep_expiry(db, user.tenant_id)


@router.post("/offers/{offer_id}/withdraw", response_model=RecruitmentOfferOut)
def withdraw_offer(offer_id: int, data: OfferWithdrawIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    offer = svc.withdraw_offer(db, user, offer_id, data.reason)
    return svc.offers_out(db, user.tenant_id, [offer])[0]


@router.post("/offers/{offer_id}/revoke", response_model=RecruitmentOfferOut)
def revoke_offer(offer_id: int, data: OfferRevokeIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    """Policy A/B: revoke an ACCEPTED offer (or record the student reneging);
    its placement record is cancelled in the same transaction."""
    offer = svc.revoke_offer(db, user, offer_id, data.reason, data.kind)
    return svc.offers_out(db, user.tenant_id, [offer])[0]


@router.post("/offers/{offer_id}/upgrade-approval", response_model=RecruitmentOfferOut)
def approve_upgrade(offer_id: int, data: OfferUpgradeIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    """Policy C: let a student who already accepted an offer accept this one."""
    offer = svc.approve_upgrade(db, user, offer_id, data.reason)
    return svc.offers_out(db, user.tenant_id, [offer])[0]


@router.get("/offers/{offer_id}/history", response_model=list[EventOut])
def offer_history(offer_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    offer = db.get(Offer, offer_id)
    if offer is None or offer.tenant_id != user.tenant_id:
        raise svc.not_found("Offer")
    return svc.list_events(db, user.tenant_id, "offer", offer.id)


# --- Final placement records -------------------------------------------------------
def _records_json(rows, scope: svc.ReadScope) -> list:
    """Managers get the full record; HOD / principal the package-free view."""
    model = PlacementRecordOut if scope.can_see_packages else PlacementRecordReadOut
    return [jsonable_encoder(model(**svc.record_out(r, name, scope.can_see_packages))) for r, name in rows]


@router.get("/placements", response_model=None, responses={200: {"model": list[PlacementRecordOut]}})
def list_placements(
    response: Response,
    department_id: int | None = None,
    graduation_year: int | None = Query(default=None, ge=2000, le=2100),
    company_id: int | None = None,
    record_status: Literal["confirmed", "cancelled"] | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=100),
    user: User = Depends(any_user),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list:
    scope = svc.report_scope(db, user)
    if scope.departments is not None and department_id is not None and department_id not in scope.departments:
        raise svc.forbidden()
    stmt = svc.records_stmt(user.tenant_id, scope.departments, department_id, graduation_year, company_id, q, record_status)
    return _records_json(paginate_rows(db, response, stmt, page), scope)


@router.post("/placements/sync", response_model=SyncOut)
def sync_placements(user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    return dict(created=svc.sync_records(db, user))


@router.get("/placements/{record_id}", response_model=None, responses={200: {"model": PlacementRecordOut}})
def get_placement(record_id: int, user: User = Depends(any_user), db: Session = Depends(get_db)):
    scope = svc.report_scope(db, user)
    record = svc.require_record(db, user.tenant_id, record_id, scope)
    student = db.get(User, record.student_id)
    return _records_json([(record, student.full_name if student else "(unknown)")], scope)[0]


@router.put("/placements/{record_id}", response_model=PlacementRecordOut)
def correct_placement(record_id: int, data: PlacementRecordUpdateIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    record = svc.correct_record(db, user, svc.require_record(db, user.tenant_id, record_id, None), data)
    student = db.get(User, record.student_id)
    return svc.record_out(record, student.full_name if student else "(unknown)")


@router.get("/placements/{record_id}/history", response_model=list[EventOut])
def placement_history(record_id: int, user: User = Depends(any_user), db: Session = Depends(get_db)) -> list[dict]:
    scope = svc.report_scope(db, user)
    record = svc.require_record(db, user.tenant_id, record_id, scope)
    events = svc.list_events(db, user.tenant_id, "placement_record", record.id)
    return events if scope.can_see_packages else svc.redact_history(events)


# --- Reports -----------------------------------------------------------------------
@router.get("/reports/summary", response_model=ReportOut)
def report_summary(
    department_id: int | None = None,
    graduation_year: int | None = Query(default=None, ge=2000, le=2100),
    company_id: int | None = None,
    user: User = Depends(any_user),
    _quota: User = Depends(heavy_request),  # CA-10 quota (no-op while CA-10 is off)
    db: Session = Depends(get_db),
) -> dict:
    scope = svc.report_scope(db, user)
    return svc.report(db, user.tenant_id, scope, department_id, graduation_year, company_id)


# CA-10 (KNOWN_ISSUES P3): CSV/XLSX export of the report above. Same builder,
# same scope and filters, so an export never holds a row the report would not
# show (HOD: own departments; read-only viewers: no individual packages and
# package aggregates suppressed below the minimum group). 404 unless CA-10 is
# also on for the institute. Audited; counts against the heavy-request quota.
REPORT_EXPORT_KINDS = {
    "summary": None,
    "departments": "by_department",
    "companies": "by_company",
    "batches": "by_batch",
    "drives": "by_drive",
    "offers": "offers_by_status",
}


def _report_table(data: dict, kind: str) -> tuple[list[str], list[list]]:
    if kind == "summary":
        rows = [["totals", k, v] for k, v in data["totals"].items()]
        rows += [["packages", k, v] for k, v in data["packages"].items()]
        return ["Section", "Metric", "Value"], rows
    if kind == "offers":
        return ["Offer status", "Offers"], [[k, v] for k, v in data["offers_by_status"].items()]
    items = data[REPORT_EXPORT_KINDS[kind]]
    header: list[str] = []
    for item in items:
        header += [k for k in item if k not in header]
    return header, [[item.get(k) for k in header] for item in items]


@router.get("/reports/export")
def report_export(
    kind: str = Query(pattern="^(summary|departments|companies|batches|drives|offers)$"),
    export_format: str = Query(default="csv", alias="format", pattern="^(csv|xlsx)$"),
    department_id: int | None = None,
    graduation_year: int | None = Query(default=None, ge=2000, le=2100),
    company_id: int | None = None,
    user: User = Depends(any_user),
    _quota: User = Depends(heavy_request),
    db: Session = Depends(get_db),
) -> Response:
    if not oversight.enabled_for(user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    scope = svc.report_scope(db, user)
    data = svc.report(db, user.tenant_id, scope, department_id, graduation_year, company_id)
    header, rows = _report_table(data, kind)
    filters = [f"{k}={v}" for k, v in (("department_id", department_id), ("graduation_year", graduation_year),
                                      ("company_id", company_id)) if v is not None]
    record_audit(
        db, user, "recruitment.report_export",
        f"Placement report export '{kind}' ({export_format}, viewer {scope.kind}): {len(rows)} rows; "
        f"filters: {', '.join(filters) or 'none'}",
        target_type="tenant", target_id=user.tenant_id,
    )
    db.commit()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    filename = f"placement_report_{kind}_{stamp}.{export_format}"
    if export_format == "xlsx":
        body = writers.to_xlsx(header, rows, sheet_name=kind.capitalize())
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body, media = writers.export_csv(header, rows), "text/csv; charset=utf-8"
    return Response(
        content=body, media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store",
                 "X-Content-Type-Options": "nosniff"},
    )


# --- Institute placement settings (Policy E) ----------------------------------------
@router.get("/settings", response_model=SettingsOut)
def get_settings_(user: User = Depends(any_user), db: Session = Depends(get_db)) -> dict:
    return dict(timezone=svc.institute_timezone(db, user.tenant_id)[0], default_timezone=svc.DEFAULT_TIMEZONE)


@router.put("/settings", response_model=SettingsOut)
def put_settings(data: SettingsIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> dict:
    """Admin only (checked in the service): the institute's IANA time zone."""
    return dict(timezone=svc.set_timezone(db, user, data.timezone.strip()), default_timezone=svc.DEFAULT_TIMEZONE)


# --- Notifications log (delivery observability) ------------------------------------
@router.get("/notifications/log", response_model=list[NotificationLogOut])
def notifications_log(
    response: Response,
    event_type: str | None = Query(default=None, max_length=40),
    user: User = Depends(manager),
    db: Session = Depends(get_db),
    page: Pagination = Depends(pagination_params),
) -> list[dict]:
    rows = paginate_rows(db, response, svc.notification_log(db, user.tenant_id, event_type), page)
    return [
        dict(id=log.id, event_type=log.event_type, user_id=log.user_id, user_name=name, channel=log.channel,
             status=log.status, created_at=log.created_at)
        for log, name in rows
    ]


# --- Read-only oversight grants (Policies F/G) --------------------------------------
@router.get("/department-access", response_model=list[ViewerOut])
def list_viewers(user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    return svc.viewers_out(db, user.tenant_id)


@router.post("/department-access", response_model=list[ViewerOut], status_code=status.HTTP_201_CREATED)
def grant_viewer(data: ViewerIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    svc.grant_viewer(db, user, data)
    return svc.viewers_out(db, user.tenant_id)


@router.delete("/department-access/{viewer_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_viewer(viewer_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> Response:
    svc.revoke_viewer(db, user, viewer_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/principal-access", response_model=list[PrincipalViewerOut])
def list_principals(user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    return svc.principals_out(db, user.tenant_id)


@router.post("/principal-access", response_model=list[PrincipalViewerOut], status_code=status.HTTP_201_CREATED)
def grant_principal(data: PrincipalViewerIn, user: User = Depends(manager), db: Session = Depends(get_db)) -> list[dict]:
    svc.grant_principal(db, user, data.user_id)
    return svc.principals_out(db, user.tenant_id)


@router.delete("/principal-access/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_principal(grant_id: int, user: User = Depends(manager), db: Session = Depends(get_db)) -> Response:
    svc.revoke_principal(db, user, grant_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Student -----------------------------------------------------------------------
@router.get("/me/journey", response_model=JourneyOut)
def my_journey(user: User = Depends(student), db: Session = Depends(get_db)) -> dict:
    return svc.journey(db, user)


@router.post("/me/offers/{offer_id}/respond", response_model=RecruitmentOfferOut)
def respond(offer_id: int, data: OfferRespondIn, user: User = Depends(student), db: Session = Depends(get_db)) -> dict:
    offer = svc.respond_to_offer(db, user, offer_id, data.accept, data.note, data.expected_status)
    return svc.offers_out(db, user.tenant_id, [offer])[0]


# --- Recruiter (own company only) --------------------------------------------------
@router.get("/recruiter/drives", response_model=list[RecruitmentDriveOut])
def recruiter_drives(user: User = Depends(recruiter), db: Session = Depends(get_db)) -> list[dict]:
    company = svc.recruiter_company(db, user)
    drives = list(db.scalars(svc.drives_stmt(user.tenant_id, None, None, company.id)))
    visible = [d for d in svc.drives_out(db, user.tenant_id, drives) if d["settings"]["lifecycle"] != "draft"]
    return visible


@router.get("/recruiter/offers", response_model=list[RecruitmentOfferOut])
def recruiter_offers(user: User = Depends(recruiter), db: Session = Depends(get_db)) -> list[dict]:
    """The company's accepted offers (to request a revocation, Policy A)."""
    company = svc.recruiter_company(db, user)
    offers = list(db.scalars(
        svc.offers_stmt(user.tenant_id, "accepted", None, company.id).limit(500)
    ))
    return svc.offers_out(db, user.tenant_id, offers)


@router.post("/recruiter/offers/{offer_id}/revocation-request", response_model=RecruitmentOfferOut)
def recruiter_revocation_request(offer_id: int, data: RevocationRequestIn, user: User = Depends(recruiter),
                                 db: Session = Depends(get_db)) -> dict:
    offer = svc.request_revocation(db, user, offer_id, data.reason)
    return svc.offers_out(db, user.tenant_id, [offer])[0]


@router.get("/recruiter/drives/{drive_id}/rounds", response_model=list[RoundOut])
def recruiter_rounds(drive_id: int, user: User = Depends(recruiter), db: Session = Depends(get_db)) -> list[dict]:
    _company, drive = svc.recruiter_drive(db, user, drive_id)
    return svc.rounds_out(db, user.tenant_id, svc.list_rounds(db, drive))


@router.get("/recruiter/rounds/{round_id}/candidates", response_model=list[CandidateOut])
def recruiter_candidates(round_id: int, user: User = Depends(recruiter), db: Session = Depends(get_db)) -> list[dict]:
    company = svc.recruiter_company(db, user)
    rnd, drive = svc.require_round(db, user.tenant_id, round_id)
    if drive.recruiter_id != company.id:
        raise svc.not_found("Round")
    rows = db.execute(svc.candidates_stmt(user.tenant_id, rnd.id, svc.VISIBLE_TO_RECRUITER).limit(500)).all()
    return svc.candidates_out(db, user.tenant_id, rows)


@router.put("/recruiter/candidates/{candidate_id}/result", response_model=CandidateOut)
def recruiter_result(candidate_id: int, data: ResultIn, user: User = Depends(recruiter), db: Session = Depends(get_db)) -> dict:
    cand, rnd, drive = svc.recruiter_candidate(db, user, candidate_id)
    svc.record_result(db, user, cand, rnd, drive, data)
    return _cand_out(db, user, candidate_id)
