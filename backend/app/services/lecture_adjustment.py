"""Smart Timetable: a substitute for one lecture on one date (Milestone 2).

Flow: the teacher of a lecture asks for an adjustment -> every teacher who is
mapped to the same subject and free at that time is asked -> the first to accept
takes that ONE lecture, automatically and without an admin/TPO approval. A
refusal or a conflict leaves the timetable as it was.

Choosing between several eligible teachers is an OPEN OWNER DECISION. Nothing
here ranks people: all of them are asked at the same moment.

Safety: accepting locks the adjustment, the timetable slot and the accepting
teacher's account row, then repeats every check, so two teachers cannot take the
same lecture and one teacher cannot take two lectures at the same time.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone

from fastapi import Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user, lock_user_row
from app.models import (
    AcademicTerm,
    AttendanceRecord,
    CalendarEvent,
    FacultySubjectAssignment,
    LectureAdjustment,
    LectureAdjustmentEvent,
    LectureAdjustmentOffer,
    Section,
    Subject,
    TimetableEntry,
    User,
    UserRole,
)
from app.routers.audit import record_audit
from app.services.classroom import _allowed_tenant_ids
from app.services.notifications import notify, notify_many
from app.services.placement_recruitment import institute_timezone

NOTE_TYPE = "lecture_adjustment"
LINK = "/dashboard/timetable"


def enabled_for(user: User | None) -> bool:
    """Master switch on AND the institute explicitly listed."""
    return bool(
        user is not None
        and settings.SMART_TIMETABLE_ENABLED
        and user.tenant_id in _allowed_tenant_ids(settings.SMART_TIMETABLE_TENANT_IDS)
    )


def require_enabled(user: User = Depends(get_current_user)) -> User:
    if not enabled_for(user):
        raise not_found()
    return user


def require_teacher(user: User = Depends(require_enabled)) -> User:
    if user.role != UserRole.teacher:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only teachers can do this.")
    return user


def require_admin(user: User = Depends(require_enabled)) -> User:
    if user.role != UserRole.admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only institute admins can see this.")
    return user


def not_found(what: str = "") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found".strip().capitalize())


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _invalid(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


# --- facts about a date ------------------------------------------------------------------
def now_local(db: Session, tenant_id: int) -> datetime:
    """Wall-clock time at the institute (timetable times have no zone)."""
    return datetime.now(institute_timezone(db, tenant_id)[1]).replace(tzinfo=None)


def _started(db: Session, tenant_id: int, on: date, start: time) -> bool:
    return now_local(db, tenant_id) >= datetime.combine(on, start)


def _overlapping_entries(tenant_id: int, on: date, start: time, end: time, exclude_entry: int):
    return select(TimetableEntry).where(
        TimetableEntry.tenant_id == tenant_id,
        TimetableEntry.day_of_week == on.weekday(),
        TimetableEntry.start_time < end,
        TimetableEntry.end_time > start,
        TimetableEntry.id != exclude_entry,
    )


def _teacher_busy(db: Session, tenant_id: int, teacher_id: int, on: date, start: time, end: time, entry_id: int) -> bool:
    """Teaching then - by the weekly timetable or as an accepted substitute."""
    entry_ids = set(db.scalars(
        _overlapping_entries(tenant_id, on, start, end, entry_id)
        .where(TimetableEntry.teacher_id == teacher_id).with_only_columns(TimetableEntry.id)
    ))
    if entry_ids:
        # A lecture someone else already took over on this date does not count.
        entry_ids -= set(db.scalars(
            select(LectureAdjustment.timetable_entry_id).where(
                LectureAdjustment.tenant_id == tenant_id, LectureAdjustment.date == on,
                LectureAdjustment.status == "accepted", LectureAdjustment.timetable_entry_id.in_(entry_ids),
            )
        ))
    if entry_ids:
        return True
    return db.scalar(
        select(LectureAdjustment.id).where(
            LectureAdjustment.tenant_id == tenant_id, LectureAdjustment.date == on,
            LectureAdjustment.status == "accepted", LectureAdjustment.substitute_id == teacher_id,
            LectureAdjustment.start_time < end, LectureAdjustment.end_time > start,
        ).limit(1)
    ) is not None


def _place_conflict(db: Session, tenant_id: int, on: date, start: time, end: time,
                    section_id: int, room: str | None, entry_id: int) -> str | None:
    """Section or room needed by another lecture at the same time."""
    others = _overlapping_entries(tenant_id, on, start, end, entry_id)
    if db.scalar(others.where(TimetableEntry.section_id == section_id).limit(1)) is not None:
        return "The section has another lecture at this time."
    name = (room or "").strip().lower()
    if name and db.scalar(others.where(func.lower(func.trim(TimetableEntry.room)) == name).limit(1)) is not None:
        return "The room is used by another lecture at this time."
    return None


def _holiday(db: Session, tenant_id: int, on: date) -> bool:
    return db.scalar(
        select(CalendarEvent.id).where(
            CalendarEvent.tenant_id == tenant_id, CalendarEvent.category == "holiday",
            CalendarEvent.audience == "all", CalendarEvent.event_date <= on,
            func.coalesce(CalendarEvent.end_date, CalendarEvent.event_date) >= on,
        ).limit(1)
    ) is not None


def _eligible_ids(db: Session, tenant_id: int, subject_id: int, section_id: int, on: date) -> list[int]:
    """Active teachers mapped to the subject (for this or every section, this or
    every term) in the institute's existing faculty assignments."""
    f = FacultySubjectAssignment
    return list(db.scalars(
        select(f.teacher_id).distinct()
        .join(User, User.id == f.teacher_id)
        .outerjoin(AcademicTerm, AcademicTerm.id == f.academic_term_id)
        .where(
            f.tenant_id == tenant_id, f.subject_id == subject_id,
            or_(f.section_id.is_(None), f.section_id == section_id),
            or_(f.academic_term_id.is_(None), (AcademicTerm.start_date <= on) & (AcademicTerm.end_date >= on)),
            User.tenant_id == tenant_id, User.role == UserRole.teacher, User.is_active.is_(True),
        )
        .order_by(f.teacher_id)
    ))


def _name(db: Session, user_id: int | None) -> str | None:
    user = db.get(User, user_id) if user_id else None
    return user.full_name if user else None


def _state(db: Session, adj: LectureAdjustment, teacher_id: int | None) -> dict:
    section = db.get(Section, adj.section_id) if adj.section_id else None
    subject = db.get(Subject, adj.subject_id) if adj.subject_id else None
    return {
        "teacher_id": teacher_id, "teacher_name": _name(db, teacher_id),
        "section_id": adj.section_id, "section_name": section.name if section else None,
        "subject_id": adj.subject_id, "subject_name": subject.name if subject else None,
        "room": adj.room, "date": adj.date.isoformat(),
        "start_time": adj.start_time.strftime("%H:%M"), "end_time": adj.end_time.strftime("%H:%M"),
    }


def _label(state: dict) -> str:
    return f"{state['subject_name']}, {state['section_name']}, {state['date']} {state['start_time']}-{state['end_time']}"


def _event(db: Session, adj: LectureAdjustment, action: str, actor: User | None, detail: str | None = None) -> None:
    db.add(LectureAdjustmentEvent(
        tenant_id=adj.tenant_id, adjustment_id=adj.id, action=action,
        actor_id=actor.id if actor else None, actor_name=actor.full_name if actor else None,
        system_generated=actor is None, detail=detail,
    ))


def _notify(db: Session, adj: LectureAdjustment, user_id: int | None, title: str, body: str) -> None:
    if user_id:
        notify(db, tenant_id=adj.tenant_id, user_id=user_id, type=NOTE_TYPE, title=title, body=body, link=LINK)


# --- request -------------------------------------------------------------------------------
def _active(db: Session, tenant_id: int, entry_id: int, on: date) -> LectureAdjustment | None:
    return db.scalar(select(LectureAdjustment).where(
        LectureAdjustment.tenant_id == tenant_id, LectureAdjustment.timetable_entry_id == entry_id,
        LectureAdjustment.date == on, LectureAdjustment.status.in_(("pending", "accepted")),
    ))


def _existing(adj: LectureAdjustment) -> LectureAdjustment:
    """A repeated request returns the open one instead of creating another."""
    if adj.status == "accepted":
        raise _conflict("A substitute has already accepted this lecture.")
    return adj


def request(db: Session, teacher: User, entry_id: int, on: date, reason: str) -> LectureAdjustment:
    tenant_id = teacher.tenant_id
    # Serializes requests and timetable edits of this slot.
    entry = db.scalar(select(TimetableEntry).where(TimetableEntry.id == entry_id).with_for_update())
    if entry is None or entry.tenant_id != tenant_id or entry.teacher_id != teacher.id:
        raise not_found("Lecture")
    if entry.day_of_week != on.weekday():
        raise _invalid("This lecture does not take place on that weekday.")
    if entry.subject_id is None:
        raise _invalid("This lecture has no subject, so an eligible substitute cannot be found.")
    if _started(db, tenant_id, on, entry.start_time):
        raise _invalid("This lecture has already started or is in the past.")
    if _holiday(db, tenant_id, on):
        raise _conflict("That date is a holiday in the institute calendar.")
    current = _active(db, tenant_id, entry_id, on)
    if current is not None:
        return _existing(current)
    clash = _place_conflict(db, tenant_id, on, entry.start_time, entry.end_time, entry.section_id, entry.room, entry.id)
    if clash:
        raise _conflict(clash)
    free = [
        t for t in _eligible_ids(db, tenant_id, entry.subject_id, entry.section_id, on)
        if t != teacher.id and not _teacher_busy(db, tenant_id, t, on, entry.start_time, entry.end_time, entry.id)
    ]
    if not free:
        raise _conflict("No other teacher of this subject is free at this time. The timetable is unchanged.")

    adj = LectureAdjustment(
        tenant_id=tenant_id, timetable_entry_id=entry.id, date=on, start_time=entry.start_time,
        end_time=entry.end_time, section_id=entry.section_id, subject_id=entry.subject_id, room=entry.room,
        original_teacher_id=teacher.id, requested_by_id=teacher.id, reason=reason, status="pending",
    )
    adj.previous_state = _state(db, adj, teacher.id)
    db.add(adj)
    try:
        db.flush()
    except IntegrityError:  # a simultaneous identical request won
        db.rollback()
        current = _active(db, tenant_id, entry_id, on)
        if current is None:
            raise _conflict("Please try again.")
        return _existing(current)
    for teacher_id in free:
        db.add(LectureAdjustmentOffer(tenant_id=tenant_id, adjustment_id=adj.id, teacher_id=teacher_id))
        _notify(db, adj, teacher_id, "Can you take a lecture?",
                f"{teacher.full_name} asks for a substitute: {_label(adj.previous_state)}.")
    _event(db, adj, "requested", teacher, reason)
    _event(db, adj, "offered", None, f"{len(free)} eligible and free teacher(s) asked")
    record_audit(db, teacher, "timetable.adjustment.request", f"Substitute requested: {_label(adj.previous_state)}",
                 target_type="lecture_adjustment", target_id=adj.id)
    db.commit()
    return adj


# --- answers -------------------------------------------------------------------------------
def _locked(db: Session, user: User, adj_id: int) -> LectureAdjustment:
    adj = db.scalar(
        select(LectureAdjustment).where(LectureAdjustment.id == adj_id)
        .with_for_update().execution_options(populate_existing=True)
    )
    if adj is None or adj.tenant_id != user.tenant_id:
        raise not_found("Adjustment")
    return adj


def _own_offer(db: Session, user: User, adj: LectureAdjustment) -> LectureAdjustmentOffer:
    offer = db.scalar(
        select(LectureAdjustmentOffer)
        .where(LectureAdjustmentOffer.adjustment_id == adj.id, LectureAdjustmentOffer.teacher_id == user.id)
        .execution_options(populate_existing=True)
    )
    if offer is None:
        raise not_found("Adjustment")
    return offer


def _withdraw_open_offers(db: Session, adj: LectureAdjustment, body: str) -> None:
    for offer in db.scalars(select(LectureAdjustmentOffer).where(
        LectureAdjustmentOffer.adjustment_id == adj.id, LectureAdjustmentOffer.status == "offered",
    )):
        offer.status = "withdrawn"
        _notify(db, adj, offer.teacher_id, "Lecture request closed", body)


def _close(db: Session, adj: LectureAdjustment, why: str) -> None:
    """End a pending adjustment without a substitute; the timetable is unchanged."""
    adj.status = "closed"
    _withdraw_open_offers(db, adj, f"{_label(adj.previous_state)}: no longer needed.")
    _event(db, adj, "closed", None, why)
    _notify(db, adj, adj.requested_by_id, "No substitute was assigned", f"{_label(adj.previous_state)}: {why}")


def _answered_no(db: Session, adj: LectureAdjustment) -> None:
    """After a refusal: once nobody is left to answer, tell the requester."""
    db.flush()
    if db.scalar(select(LectureAdjustmentOffer.id).where(
        LectureAdjustmentOffer.adjustment_id == adj.id, LectureAdjustmentOffer.status == "offered").limit(1)) is None:
        adj.status = "declined"
        _event(db, adj, "declined", None, "No teacher is left to ask")
        _notify(db, adj, adj.requested_by_id, "No substitute accepted",
                f"{_label(adj.previous_state)}. The timetable is unchanged.")


def _slot_unchanged(entry: TimetableEntry | None, adj: LectureAdjustment) -> bool:
    return entry is not None and (
        entry.teacher_id, entry.subject_id, entry.section_id, entry.room, entry.start_time, entry.end_time, entry.day_of_week,
    ) == (
        adj.original_teacher_id, adj.subject_id, adj.section_id, adj.room, adj.start_time, adj.end_time, adj.date.weekday(),
    )


def accept(db: Session, teacher: User, adj_id: int) -> LectureAdjustment:
    adj = _locked(db, teacher, adj_id)
    offer = _own_offer(db, teacher, adj)
    if adj.status == "accepted" and adj.substitute_id == teacher.id:
        return adj  # a retry of the same acceptance changes and sends nothing
    if adj.status != "pending" or offer.status != "offered":
        raise _conflict("This lecture is no longer open.")
    entry = db.scalar(
        select(TimetableEntry).where(TimetableEntry.id == adj.timetable_entry_id)
        .with_for_update().execution_options(populate_existing=True)
    ) if adj.timetable_entry_id else None

    if _started(db, adj.tenant_id, adj.date, adj.start_time):
        _close(db, adj, "The lecture has started.")
        db.commit()
        raise _conflict("The lecture has already started.")
    if not _slot_unchanged(entry, adj):
        _close(db, adj, "The timetable was changed after the request.")
        db.commit()
        raise _conflict("The timetable was changed after this request.")

    # One acceptance at a time per teacher: the checks below then see every
    # other lecture this teacher has already taken.
    me = lock_user_row(db, teacher.id)
    problem = None
    if me is None or not me.is_active or teacher.id not in _eligible_ids(
            db, adj.tenant_id, adj.subject_id, adj.section_id, adj.date):
        problem = "You are no longer assigned to this subject."
    elif _teacher_busy(db, adj.tenant_id, teacher.id, adj.date, adj.start_time, adj.end_time, entry.id):
        problem = "You already have another lecture at this time."
    if problem:
        offer.status, offer.responded_at = "unavailable", datetime.now(timezone.utc)
        _event(db, adj, "conflict", teacher, problem)
        _answered_no(db, adj)
        db.commit()
        raise _conflict(problem)
    clash = _place_conflict(db, adj.tenant_id, adj.date, adj.start_time, adj.end_time, adj.section_id, adj.room, entry.id)
    if clash or _holiday(db, adj.tenant_id, adj.date):
        clash = clash or "The date is now a holiday."
        _close(db, adj, clash)
        db.commit()
        raise _conflict(clash)

    now = datetime.now(timezone.utc)
    offer.status, offer.responded_at = "accepted", now
    adj.status, adj.substitute_id, adj.accepted_at = "accepted", teacher.id, now
    adj.updated_state = _state(db, adj, teacher.id)
    db.flush()
    label = _label(adj.previous_state)
    _withdraw_open_offers(db, adj, f"{label}: another teacher has taken it.")
    _event(db, adj, "accepted", teacher)
    _event(db, adj, "applied", None,
           f"{adj.date}: {adj.previous_state['teacher_name']} -> {teacher.full_name} (this date only)")
    record_audit(db, teacher, "timetable.adjustment.accept",
                 f"{label}: {adj.previous_state['teacher_name']} -> {teacher.full_name} (this date only)",
                 target_type="lecture_adjustment", target_id=adj.id)
    _notify(db, adj, adj.original_teacher_id, "Your lecture is covered", f"{teacher.full_name} will take {label}.")
    _notify(db, adj, teacher.id, "Lecture added to your schedule", label)
    students = db.scalars(select(User.id).where(
        User.tenant_id == adj.tenant_id, User.section_id == adj.section_id,
        User.role == UserRole.student, User.is_active.is_(True)))
    notify_many(db, tenant_id=adj.tenant_id, user_ids=students, type=NOTE_TYPE, title="Teacher change for one lecture",
                body=f"{teacher.full_name} will take {label}.", link=LINK)
    db.commit()
    return adj


def reject(db: Session, teacher: User, adj_id: int) -> LectureAdjustment:
    adj = _locked(db, teacher, adj_id)
    offer = _own_offer(db, teacher, adj)
    if offer.status == "rejected":
        return adj
    if adj.status != "pending" or offer.status != "offered":
        raise _conflict("This lecture is no longer open.")
    offer.status, offer.responded_at = "rejected", datetime.now(timezone.utc)
    _event(db, adj, "rejected", teacher)
    _answered_no(db, adj)
    db.commit()
    return adj


def cancel(db: Session, teacher: User, adj_id: int) -> LectureAdjustment:
    """The requester withdraws a request nobody has accepted yet."""
    adj = _locked(db, teacher, adj_id)
    if adj.requested_by_id != teacher.id:
        raise not_found("Adjustment")
    if adj.status == "cancelled":
        return adj
    if adj.status != "pending":
        raise _conflict("Only an open request can be cancelled.")
    adj.status = "cancelled"
    _withdraw_open_offers(db, adj, f"{_label(adj.previous_state)}: the request was cancelled.")
    _event(db, adj, "cancelled", teacher)
    db.commit()
    return adj


# --- reading ---------------------------------------------------------------------------------
def day_schedule(db: Session, user: User, on: date) -> list[dict]:
    """The caller's lectures on ONE date, with accepted substitutes applied."""
    base = select(TimetableEntry).where(TimetableEntry.tenant_id == user.tenant_id,
                                        TimetableEntry.day_of_week == on.weekday())
    taken = select(LectureAdjustment).where(LectureAdjustment.tenant_id == user.tenant_id,
                                            LectureAdjustment.date == on, LectureAdjustment.status == "accepted")
    if user.role == UserRole.teacher:
        base = base.where(TimetableEntry.teacher_id == user.id)
        taken = taken.where(or_(LectureAdjustment.original_teacher_id == user.id,
                                LectureAdjustment.substitute_id == user.id))
    elif user.section_id is not None:
        base = base.where(TimetableEntry.section_id == user.section_id)
        taken = taken.where(LectureAdjustment.section_id == user.section_id)
    else:
        return []
    rows, covered = [], set()
    for adj in db.scalars(taken):
        covered.add(adj.timetable_entry_id)
        rows.append({**adj.updated_state, "adjusted": True, "original_teacher_name": adj.previous_state["teacher_name"],
                     "mine": adj.substitute_id == user.id})
    for e in db.scalars(base):
        if e.id in covered:
            continue
        section, subject = db.get(Section, e.section_id), db.get(Subject, e.subject_id) if e.subject_id else None
        rows.append({
            "teacher_id": e.teacher_id, "teacher_name": _name(db, e.teacher_id), "section_id": e.section_id,
            "section_name": section.name if section else None, "subject_id": e.subject_id,
            "subject_name": subject.name if subject else None, "room": e.room, "date": on.isoformat(),
            "start_time": e.start_time.strftime("%H:%M"), "end_time": e.end_time.strftime("%H:%M"),
            "adjusted": False, "original_teacher_name": None, "mine": e.teacher_id == user.id,
        })
    return sorted(rows, key=lambda r: r["start_time"])


def out(db: Session, adj: LectureAdjustment, viewer: User) -> dict:
    offer = db.scalar(select(LectureAdjustmentOffer.status).where(
        LectureAdjustmentOffer.adjustment_id == adj.id, LectureAdjustmentOffer.teacher_id == viewer.id))
    return {
        "id": adj.id, "status": adj.status, "reason": adj.reason, "lecture": adj.previous_state,
        "substitute_name": (adj.updated_state or {}).get("teacher_name"), "accepted_at": adj.accepted_at,
        "created_at": adj.created_at, "requested_by_me": adj.requested_by_id == viewer.id, "my_offer": offer,
    }


def mine(db: Session, teacher: User) -> list[dict]:
    """The teacher's own requests and the requests sent to them, newest first."""
    asked = select(LectureAdjustmentOffer.adjustment_id).where(LectureAdjustmentOffer.teacher_id == teacher.id)
    rows = db.scalars(
        select(LectureAdjustment)
        .where(LectureAdjustment.tenant_id == teacher.tenant_id,
               or_(LectureAdjustment.requested_by_id == teacher.id, LectureAdjustment.id.in_(asked)))
        .order_by(LectureAdjustment.id.desc()).limit(100)
    ).all()
    return [out(db, a, teacher) for a in rows]


def audit_row(db: Session, adj: LectureAdjustment) -> dict:
    events = db.scalars(select(LectureAdjustmentEvent).where(LectureAdjustmentEvent.adjustment_id == adj.id)
                        .order_by(LectureAdjustmentEvent.id)).all()
    attendance = db.scalar(select(func.count(AttendanceRecord.id)).where(
        AttendanceRecord.tenant_id == adj.tenant_id, AttendanceRecord.lecture_adjustment_id == adj.id))
    return {
        "id": adj.id, "status": adj.status, "reason": adj.reason, "created_at": adj.created_at,
        "accepted_at": adj.accepted_at, "requested_by": adj.previous_state.get("teacher_name"),
        "previous_state": adj.previous_state, "updated_state": adj.updated_state,
        # The change itself is applied by the system, never by an admin.
        "system_generated": adj.status == "accepted", "attendance_records": attendance or 0,
        "events": [{"action": e.action, "actor_name": e.actor_name, "system_generated": e.system_generated,
                    "detail": e.detail, "created_at": e.created_at} for e in events],
    }


def adjustment_for_attendance(db: Session, marker: User, section_id: int, on: date) -> LectureAdjustment | None:
    """The accepted adjustment under which ``marker`` takes this section that day."""
    if not enabled_for(marker):
        return None
    return db.scalar(
        select(LectureAdjustment).where(
            LectureAdjustment.tenant_id == marker.tenant_id, LectureAdjustment.section_id == section_id,
            LectureAdjustment.date == on, LectureAdjustment.status == "accepted",
            LectureAdjustment.substitute_id == marker.id,
        ).order_by(LectureAdjustment.start_time).limit(1)
    )
