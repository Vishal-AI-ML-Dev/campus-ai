"""CA-04 Institute Administration & Academic Structure - domain logic.

Kept out of the router so it can be unit-tested and reused (CA-05 will call
``assigned_section_ids`` / ``assigned_subject_ids`` to restrict teachers to
their classes). Every function takes the caller's ``tenant_id`` explicitly and
filters by it; Postgres RLS is a second layer, never the only one.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from xml.sax.saxutils import escape

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import Base
from app.models import (
    AcademicTerm,
    AcademicYear,
    Batch,
    Department,
    FacultySectionAssignment,
    FacultySubjectAssignment,
    Result,
    Section,
    StudentEnrollment,
    StudentProgressionRun,
    Subject,
    Tenant,
    User,
    UserRole,
)
from app.routers.audit import record_audit
from app.schemas.institute_admin import (
    EnrollmentCreate,
    EnrollmentOut,
    GraduationCreate,
    ProgressionResultOut,
    ProgressionStudentOut,
    PromotionCreate,
)
from app.services.placement_insights import safe_cell, to_csv

MAX_EXPORT_ROWS = 10_000
REPORT_SECTION_LIMIT = 500

# Readable names for the dependency check (anything else shows its table name).
_TABLE_LABELS = {
    "sections": "sections",
    "subjects": "subjects",
    "batches": "batches",
    "users": "user accounts",
    "attendance_records": "attendance records",
    "results": "results",
    "timetable_entries": "timetable slots",
    "student_enrollments": "student enrolments",
    "faculty_subject_assignments": "faculty subject assignments",
    "faculty_section_assignments": "faculty section assignments",
    "academic_terms": "terms",
    "student_progression_runs": "promotion/graduation records",
    "assignments": "assignments",
    "materials": "study materials",
    "doubts": "doubts",
    "placement_drive_departments": "placement drive eligibility rules",
}


def enabled() -> bool:
    return bool(settings.INSTITUTE_ADMIN_ENABLED)


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail=message)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# --- scoping ------------------------------------------------------------------
def scoped(db: Session, model, row_id: int | None, tenant_id: int, what: str):
    """Load ``model`` by id inside the caller's institute, else 404 (never leaks)."""
    if row_id is None:
        raise not_found(what)
    row = db.get(model, row_id)
    if row is None or row.tenant_id != tenant_id:
        raise not_found(what)
    return row


def lock_tenant(db: Session, tenant_id: int) -> None:
    """Serialise structural writes of ONE institute (Postgres row lock; no-op on SQLite).

    Used where a rule spans several rows (no overlapping academic years, at
    least one active administrator) so two concurrent requests cannot both pass
    the check. Other institutes are never blocked.
    """
    db.scalar(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())


def dependents(db: Session, table_name: str, row_id: int) -> dict[str, int]:
    """Count rows in ANY table that reference ``table_name.id == row_id``.

    Derived from the ORM metadata, so tables added later are covered
    automatically. A non-empty result means a hard delete would either fail
    (NO ACTION) or cascade into history (legacy CASCADE keys) - callers refuse it.
    """
    found: dict[str, int] = {}
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table.name != table_name or fk.column.name != "id":
                continue
            if table.name == table_name:
                continue
            n = db.scalar(select(func.count()).select_from(table).where(fk.parent == row_id)) or 0
            if n:
                label = _TABLE_LABELS.get(table.name, table.name.replace("_", " "))
                found[label] = found.get(label, 0) + n
    return found


def refuse_if_dependents(db: Session, table_name: str, row_id: int, what: str) -> None:
    found = dependents(db, table_name, row_id)
    if found:
        parts = ", ".join(f"{n} {label}" for label, n in sorted(found.items()))
        raise conflict(
            f"This {what} cannot be deleted because it is still referenced by {parts}. "
            f"Archive it instead to keep the history."
        )


def flush_or_conflict(db: Session, message: str) -> None:
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict(message)


def commit_or_conflict(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(message)


# --- CA-04.3 critical administrator protection ----------------------------------
def guard_last_active_admin(db: Session, tenant_id: int, target: User) -> None:
    """Refuse a change that would leave the institute without an active admin.

    The caller has already taken ``lock_tenant``, so two admins disabling or
    demoting each other at the same moment cannot both succeed.
    """
    if target.role != UserRole.admin or not target.is_active:
        return
    others = db.scalar(
        select(func.count())
        .select_from(User)
        .where(
            User.tenant_id == tenant_id,
            User.role == UserRole.admin,
            User.is_active.is_(True),
            User.id != target.id,
        )
    ) or 0
    if others == 0:
        raise conflict("The institute must keep at least one active administrator")


# --- CA-04.11 helpers for CA-05 (teacher -> assigned classes) --------------------
def assigned_section_ids(db: Session, teacher: User) -> set[int]:
    """Sections a teacher is mapped to (section mapping or a section-specific subject)."""
    a = db.scalars(
        select(FacultySectionAssignment.section_id).where(
            FacultySectionAssignment.tenant_id == teacher.tenant_id,
            FacultySectionAssignment.teacher_id == teacher.id,
        )
    )
    b = db.scalars(
        select(FacultySubjectAssignment.section_id).where(
            FacultySubjectAssignment.tenant_id == teacher.tenant_id,
            FacultySubjectAssignment.teacher_id == teacher.id,
            FacultySubjectAssignment.section_id.is_not(None),
        )
    )
    return set(a) | set(b)


def assigned_subject_ids(db: Session, teacher: User) -> set[int]:
    return set(
        db.scalars(
            select(FacultySubjectAssignment.subject_id).where(
                FacultySubjectAssignment.tenant_id == teacher.tenant_id,
                FacultySubjectAssignment.teacher_id == teacher.id,
            )
        )
    )


# --- enrolment DTOs ---------------------------------------------------------------
def _name_map(db: Session, model, ids: set[int], attr: str = "name") -> dict[int, str]:
    if not ids:
        return {}
    return {r.id: getattr(r, attr) for r in db.scalars(select(model).where(model.id.in_(ids)))}


def enrollment_dtos(db: Session, rows: list[StudentEnrollment]) -> list[EnrollmentOut]:
    batches = _name_map(db, Batch, {r.batch_id for r in rows})
    years = _name_map(db, AcademicYear, {r.academic_year_id for r in rows})
    terms = _name_map(db, AcademicTerm, {r.academic_term_id for r in rows if r.academic_term_id})
    sections = _name_map(db, Section, {r.section_id for r in rows if r.section_id})
    return [
        EnrollmentOut(
            id=r.id,
            student_id=r.student_id,
            batch_id=r.batch_id,
            batch_name=batches.get(r.batch_id, ""),
            academic_year_id=r.academic_year_id,
            academic_year_name=years.get(r.academic_year_id, ""),
            academic_term_id=r.academic_term_id,
            academic_term_name=terms.get(r.academic_term_id) if r.academic_term_id else None,
            section_id=r.section_id,
            section_name=sections.get(r.section_id) if r.section_id else None,
            year_of_study=r.year_of_study,
            semester_number=r.semester_number,
            status=r.status,
            started_on=r.started_on,
            ended_on=r.ended_on,
            graduated_on=r.graduated_on,
            completion_note=r.completion_note,
            created_at=r.created_at,
        )
        for r in rows
    ]


def current_enrollments(db: Session, tenant_id: int, student_ids: list[int]) -> dict[int, StudentEnrollment]:
    """Per student: the active enrolment, else the most recent one."""
    if not student_ids:
        return {}
    rows = db.scalars(
        select(StudentEnrollment)
        .where(StudentEnrollment.tenant_id == tenant_id, StudentEnrollment.student_id.in_(student_ids))
        .order_by(StudentEnrollment.id)
    ).all()
    best: dict[int, StudentEnrollment] = {}
    for r in rows:
        cur = best.get(r.student_id)
        if cur is None or cur.status != "active":
            best[r.student_id] = r
    return best


# --- CA-04.12 / 04.13 progression ---------------------------------------------------
@dataclass
class _Plan:
    eligible: list[tuple[User, StudentEnrollment | None, ProgressionStudentOut]] = field(default_factory=list)
    ineligible: list[ProgressionStudentOut] = field(default_factory=list)


def _dedupe(ids: list[int] | None) -> list[int] | None:
    if ids is None:
        return None
    seen: set[int] = set()
    return [i for i in ids if not (i in seen or seen.add(i))]


def _account_problem(user: User | None) -> str | None:
    if user is None or user.role != UserRole.student:
        return "Student not found"
    if user.approval_pending:
        return "Sign-up request is pending approval"
    if not user.is_active:
        return "Account is inactive"
    return None


def _term_in_year(db: Session, tenant_id: int, term_id: int | None, year: AcademicYear) -> AcademicTerm | None:
    if term_id is None:
        return None
    term = scoped(db, AcademicTerm, term_id, tenant_id, "Academic term")
    if term.academic_year_id != year.id:
        raise unprocessable("The selected term does not belong to the selected academic year")
    return term


def _section_for_batch(db: Session, tenant_id: int, section_id: int | None, batch: Batch) -> Section | None:
    if section_id is None:
        return None
    section = scoped(db, Section, section_id, tenant_id, "Section")
    if section.archived_at is not None:
        raise conflict("The selected section is archived")
    if section.department_id != batch.department_id:
        raise unprocessable("The section must belong to the batch's department")
    return section


def _lock_batch(db: Session, tenant_id: int, batch_id: int) -> Batch:
    batch = db.scalar(
        select(Batch)
        .where(Batch.id == batch_id, Batch.tenant_id == tenant_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if batch is None:
        raise not_found("Batch")
    return batch


def _period_taken(db: Session, student_ids: list[int], year_id: int, term_id: int | None) -> set[int]:
    if not student_ids:
        return set()
    stmt = select(StudentEnrollment.student_id).where(
        StudentEnrollment.student_id.in_(student_ids),
        StudentEnrollment.academic_year_id == year_id,
    )
    stmt = stmt.where(
        StudentEnrollment.academic_term_id == term_id
        if term_id is not None
        else StudentEnrollment.academic_term_id.is_(None)
    )
    return set(db.scalars(stmt))


def _reject_if_needed(kind: str, plan: _Plan, dry_run: bool) -> ProgressionResultOut | None:
    result = ProgressionResultOut(
        kind=kind,
        dry_run=dry_run,
        eligible=[e[2] for e in plan.eligible],
        ineligible=plan.ineligible,
    )
    if dry_run:
        return result
    if plan.ineligible:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": (
                    f"{len(plan.ineligible)} student(s) are not eligible; nothing was changed. "
                    "Remove them from the selection or fix their records first."
                ),
                "ineligible": [i.model_dump() for i in plan.ineligible],
            },
        )
    if not plan.eligible:
        raise conflict("No students selected")
    return None


def enroll(db: Session, admin: User, p: EnrollmentCreate) -> ProgressionResultOut:
    """Create first enrolments (all-or-nothing; dry_run previews eligibility)."""
    tid = admin.tenant_id
    batch = _lock_batch(db, tid, scoped(db, Batch, p.batch_id, tid, "Batch").id)
    if batch.status != "active":
        raise conflict("Only an active batch can take new enrolments")
    year = scoped(db, AcademicYear, p.academic_year_id, tid, "Academic year")
    if year.status == "closed":
        raise conflict("The selected academic year is closed")
    term = _term_in_year(db, tid, p.academic_term_id, year)
    section = _section_for_batch(db, tid, p.section_id, batch)
    if p.year_of_study > batch.program_years:
        raise unprocessable(f"Year of study cannot exceed the programme length ({batch.program_years})")

    ids = _dedupe(p.student_ids) or []
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids), User.tenant_id == tid))}
    active = set(
        db.scalars(
            select(StudentEnrollment.student_id).where(
                StudentEnrollment.student_id.in_(ids), StudentEnrollment.status == "active"
            )
        )
    )
    taken = _period_taken(db, ids, year.id, term.id if term else None)
    plan = _Plan()
    for sid in ids:
        u = users.get(sid)
        problem = _account_problem(u)
        if problem is None and sid in active:
            problem = "Already has an active enrolment"
        if problem is None and sid in taken:
            problem = "Already enrolled for this academic period"
        info = ProgressionStudentOut(
            student_id=sid,
            full_name=u.full_name if u is not None and u.role == UserRole.student else None,
            reason=problem,
            to_year_of_study=p.year_of_study,
        )
        (plan.ineligible.append(info) if problem else plan.eligible.append((u, None, info)))

    early = _reject_if_needed("enrollment", plan, p.dry_run)
    if early is not None:
        return early

    start = p.started_on or (term.start_date if term else year.start_date)
    for user, _, _ in plan.eligible:
        db.add(
            StudentEnrollment(
                tenant_id=tid,
                student_id=user.id,
                batch_id=batch.id,
                academic_year_id=year.id,
                academic_term_id=term.id if term else None,
                section_id=section.id if section else None,
                year_of_study=p.year_of_study,
                semester_number=p.semester_number,
                status="active",
                started_on=start,
                created_by_id=admin.id,
            )
        )
        if section is not None and p.assign_section:
            user.section_id = section.id
    record_audit(
        db,
        admin,
        action="student.enroll",
        summary=(
            f"Enrolled {len(plan.eligible)} student(s) in batch {batch.name} for {year.name}"
            + (f" / {term.name}" if term else "")
            + (f", section #{section.id}" if section else "")
        ),
        target_type="batch",
        target_id=batch.id,
    )
    commit_or_conflict(db, "Another change to these students was saved at the same time; nothing was enrolled")
    return ProgressionResultOut(
        kind="enrollment",
        dry_run=False,
        eligible=[e[2] for e in plan.eligible],
        ineligible=[],
        processed_count=len(plan.eligible),
    )


def _candidates(
    db: Session,
    tid: int,
    batch: Batch,
    student_ids: list[int] | None,
    period_filter,
    empty_message: str,
) -> tuple[list[int], dict[int, User], dict[int, StudentEnrollment]]:
    """Students to process + their accounts + their ACTIVE enrolment (if any)."""
    if student_ids is None:
        rows = db.scalars(
            select(StudentEnrollment)
            .where(
                StudentEnrollment.tenant_id == tid,
                StudentEnrollment.batch_id == batch.id,
                StudentEnrollment.status == "active",
                *period_filter,
            )
            .order_by(StudentEnrollment.student_id)
        ).all()
        if not rows:
            raise conflict(empty_message)
        ids = [r.student_id for r in rows]
    else:
        ids = student_ids
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids), User.tenant_id == tid))}
    active = {
        r.student_id: r
        for r in db.scalars(
            select(StudentEnrollment).where(
                StudentEnrollment.tenant_id == tid,
                StudentEnrollment.student_id.in_(ids),
                StudentEnrollment.status == "active",
            )
        )
    }
    return ids, users, active


def _lock_enrollments(db: Session, ids: list[int]) -> dict[int, StudentEnrollment]:
    rows = db.scalars(
        select(StudentEnrollment)
        .where(StudentEnrollment.id.in_(ids))
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    return {r.id: r for r in rows}


def promote(db: Session, admin: User, p: PromotionCreate) -> ProgressionResultOut:
    """Promote a batch (or chosen students) to a later academic period, all-or-nothing.

    Never touches results, attendance or submissions: the old enrolment row is
    closed (``promoted``) and a new ``active`` row is opened, so the history
    stays complete. A concurrent second promotion of the same students fails
    on the one-active-enrolment / one-row-per-period unique indexes and the
    whole operation is rolled back.
    """
    tid = admin.tenant_id
    batch = _lock_batch(db, tid, scoped(db, Batch, p.batch_id, tid, "Batch").id)
    if batch.status != "active":
        raise conflict("Only an active batch can be promoted")
    from_year = scoped(db, AcademicYear, p.from_academic_year_id, tid, "Academic year")
    to_year = scoped(db, AcademicYear, p.to_academic_year_id, tid, "Academic year")
    from_term = _term_in_year(db, tid, p.from_academic_term_id, from_year)
    to_term = _term_in_year(db, tid, p.to_academic_term_id, to_year)
    to_section = _section_for_batch(db, tid, p.to_section_id, batch)
    if to_year.status == "closed":
        raise conflict("The target academic year is closed")
    if to_year.id == from_year.id and (from_term is None or to_term is None):
        raise unprocessable("Within one academic year choose both the current and the next term")
    from_start = from_term.start_date if from_term else from_year.start_date
    to_start = to_term.start_date if to_term else to_year.start_date
    if to_start <= from_start:
        raise unprocessable("The target period must start after the current period")
    effective = p.effective_date or to_start
    if effective < from_start:
        raise unprocessable("The effective date cannot be before the current period starts")

    period = [StudentEnrollment.academic_year_id == from_year.id]
    if from_term is not None:
        period.append(StudentEnrollment.academic_term_id == from_term.id)
    ids, users, active = _candidates(
        db, tid, batch, _dedupe(p.student_ids), period,
        "No active students in this batch for the selected period",
    )
    taken = _period_taken(db, ids, to_year.id, to_term.id if to_term else None)
    plan = _Plan()
    for sid in ids:
        u = users.get(sid)
        enr = active.get(sid)
        problem = _account_problem(u)
        if problem is None and enr is None:
            problem = "No active enrolment"
        if problem is None and enr.batch_id != batch.id:
            problem = "Enrolled in a different batch"
        if problem is None and (
            enr.academic_year_id != from_year.id
            or (from_term is not None and enr.academic_term_id != from_term.id)
        ):
            problem = "Active enrolment is for a different academic period"
        new_year = (enr.year_of_study + p.year_increment) if enr is not None else None
        if problem is None and new_year > batch.program_years:
            problem = f"Final year of the programme ({batch.program_years}) - graduate instead"
        if problem is None and sid in taken:
            problem = "Already enrolled for the target period"
        info = ProgressionStudentOut(
            student_id=sid,
            full_name=u.full_name if u is not None and u.role == UserRole.student else None,
            reason=problem,
            from_year_of_study=enr.year_of_study if enr is not None else None,
            to_year_of_study=new_year if problem is None else None,
        )
        (plan.ineligible.append(info) if problem else plan.eligible.append((u, enr, info)))

    early = _reject_if_needed("promotion", plan, p.dry_run)
    if early is not None:
        return early

    run = StudentProgressionRun(
        tenant_id=tid,
        kind="promotion",
        batch_id=batch.id,
        from_academic_year_id=from_year.id,
        to_academic_year_id=to_year.id,
        student_count=len(plan.eligible),
        effective_date=effective,
        note=p.note or None,
        performed_by_id=admin.id,
    )
    db.add(run)
    db.flush()
    locked = _lock_enrollments(db, [e[1].id for e in plan.eligible])
    for _, enr, _ in plan.eligible:
        row = locked.get(enr.id)
        if row is None or row.status != "active":
            db.rollback()
            raise conflict("Another change to these students was saved at the same time; nothing was promoted")
        row.status = "promoted"
        row.ended_on = effective
        row.closed_by_run_id = run.id
    db.flush()  # free the one-active-enrolment slot before opening the next rows
    for user, enr, _ in plan.eligible:
        db.add(
            StudentEnrollment(
                tenant_id=tid,
                student_id=user.id,
                batch_id=batch.id,
                academic_year_id=to_year.id,
                academic_term_id=to_term.id if to_term else None,
                section_id=to_section.id if to_section else enr.section_id,
                year_of_study=enr.year_of_study + p.year_increment,
                semester_number=p.to_semester_number,
                status="active",
                started_on=effective,
                created_by_run_id=run.id,
                created_by_id=admin.id,
            )
        )
        if to_section is not None:
            user.section_id = to_section.id
    record_audit(
        db,
        admin,
        action="student.promotion",
        summary=(
            f"Promoted {len(plan.eligible)} student(s) of batch {batch.name} from {from_year.name}"
            + (f" / {from_term.name}" if from_term else "")
            + f" to {to_year.name}"
            + (f" / {to_term.name}" if to_term else "")
            + f" (run #{run.id})"
        ),
        target_type="batch",
        target_id=batch.id,
    )
    commit_or_conflict(db, "Another change to these students was saved at the same time; nothing was promoted")
    return ProgressionResultOut(
        kind="promotion",
        dry_run=False,
        eligible=[e[2] for e in plan.eligible],
        ineligible=[],
        processed_count=len(plan.eligible),
        run_id=run.id,
    )


def graduate(db: Session, admin: User, p: GraduationCreate) -> ProgressionResultOut:
    """Mark final-year students of a batch graduated (all-or-nothing).

    Accounts stay active and keep their section, results, attendance,
    portfolio and placement records; only the enrolment row records the
    completion. The batch becomes ``graduated`` once no active enrolment is left.
    """
    tid = admin.tenant_id
    batch = _lock_batch(db, tid, scoped(db, Batch, p.batch_id, tid, "Batch").id)
    if batch.status != "active":
        raise conflict("This batch is not active")
    year = scoped(db, AcademicYear, p.academic_year_id, tid, "Academic year")
    if p.graduation_date < year.start_date:
        raise unprocessable("The graduation date cannot be before the academic year starts")
    if p.graduation_date > year.end_date + timedelta(days=183):
        raise unprocessable("The graduation date must fall within the academic year (or up to six months after it)")

    ids, users, active = _candidates(
        db, tid, batch, _dedupe(p.student_ids), [StudentEnrollment.academic_year_id == year.id],
        "No active students in this batch for the selected academic year",
    )
    plan = _Plan()
    for sid in ids:
        u = users.get(sid)
        enr = active.get(sid)
        problem = _account_problem(u)
        if problem is None and enr is None:
            problem = "No active enrolment"
        if problem is None and enr.batch_id != batch.id:
            problem = "Enrolled in a different batch"
        if problem is None and enr.academic_year_id != year.id:
            problem = "Active enrolment is for a different academic year"
        if problem is None and enr.year_of_study < batch.program_years:
            problem = f"Not in the final year (year {enr.year_of_study} of {batch.program_years})"
        info = ProgressionStudentOut(
            student_id=sid,
            full_name=u.full_name if u is not None and u.role == UserRole.student else None,
            reason=problem,
            from_year_of_study=enr.year_of_study if enr is not None else None,
        )
        (plan.ineligible.append(info) if problem else plan.eligible.append((u, enr, info)))

    early = _reject_if_needed("graduation", plan, p.dry_run)
    if early is not None:
        return early

    run = StudentProgressionRun(
        tenant_id=tid,
        kind="graduation",
        batch_id=batch.id,
        from_academic_year_id=year.id,
        to_academic_year_id=None,
        student_count=len(plan.eligible),
        effective_date=p.graduation_date,
        note=p.note or None,
        performed_by_id=admin.id,
    )
    db.add(run)
    db.flush()
    locked = _lock_enrollments(db, [e[1].id for e in plan.eligible])
    for _, enr, _ in plan.eligible:
        row = locked.get(enr.id)
        if row is None or row.status != "active":
            db.rollback()
            raise conflict("Another change to these students was saved at the same time; nobody was graduated")
        row.status = "graduated"
        row.graduated_on = p.graduation_date
        row.ended_on = p.graduation_date
        row.completion_note = p.note or None
        row.closed_by_run_id = run.id
    db.flush()
    remaining = db.scalar(
        select(func.count())
        .select_from(StudentEnrollment)
        .where(StudentEnrollment.batch_id == batch.id, StudentEnrollment.status == "active")
    ) or 0
    if remaining == 0:
        batch.status = "graduated"
    record_audit(
        db,
        admin,
        action="student.graduation",
        summary=(
            f"Graduated {len(plan.eligible)} student(s) of batch {batch.name} on "
            f"{p.graduation_date.isoformat()} (run #{run.id})"
            + ("; batch marked graduated" if remaining == 0 else "")
        ),
        target_type="batch",
        target_id=batch.id,
    )
    commit_or_conflict(db, "Another change to these students was saved at the same time; nobody was graduated")
    return ProgressionResultOut(
        kind="graduation",
        dry_run=False,
        eligible=[e[2] for e in plan.eligible],
        ineligible=[],
        processed_count=len(plan.eligible),
        run_id=run.id,
    )


# --- CA-04.14 reports -----------------------------------------------------------------
def _grouped(db: Session, stmt) -> dict:
    return {k: v for k, v in db.execute(stmt).all()}


def build_report(db: Session, tenant_id: int) -> dict:
    tid = tenant_id
    students_q = select(func.count()).select_from(User).where(User.tenant_id == tid, User.role == UserRole.student)
    enr_status = _grouped(
        db,
        select(StudentEnrollment.status, func.count())
        .where(StudentEnrollment.tenant_id == tid)
        .group_by(StudentEnrollment.status),
    )
    graduated_students = db.scalar(
        select(func.count(func.distinct(StudentEnrollment.student_id))).where(
            StudentEnrollment.tenant_id == tid, StudentEnrollment.status == "graduated"
        )
    ) or 0
    students = {
        "total": db.scalar(students_q) or 0,
        "active": db.scalar(students_q.where(User.is_active.is_(True))) or 0,
        "inactive": db.scalar(students_q.where(User.is_active.is_(False), User.approval_pending.is_(False))) or 0,
        "pending_approval": db.scalar(students_q.where(User.approval_pending.is_(True))) or 0,
        "without_section": db.scalar(students_q.where(User.section_id.is_(None))) or 0,
        "currently_enrolled": enr_status.get("active", 0),
        "graduated": graduated_students,
    }
    staff_roles = _grouped(
        db,
        select(User.role, func.count())
        .where(User.tenant_id == tid, User.role != UserRole.student)
        .group_by(User.role),
    )
    staff = {r.value: staff_roles.get(r, 0) for r in (UserRole.admin, UserRole.tpo, UserRole.teacher, UserRole.recruiter)}
    staff["active"] = db.scalar(
        select(func.count()).select_from(User).where(
            User.tenant_id == tid, User.role != UserRole.student, User.is_active.is_(True)
        )
    ) or 0
    staff["inactive"] = sum(staff_roles.values()) - staff["active"]

    depts = db.scalars(select(Department).where(Department.tenant_id == tid).order_by(Department.code)).all()
    sec_by_dept = _grouped(db, select(Section.department_id, func.count()).where(Section.tenant_id == tid).group_by(Section.department_id))
    sub_by_dept = _grouped(db, select(Subject.department_id, func.count()).where(Subject.tenant_id == tid).group_by(Subject.department_id))
    bat_by_dept = _grouped(db, select(Batch.department_id, func.count()).where(Batch.tenant_id == tid).group_by(Batch.department_id))
    stu_by_dept = _grouped(
        db,
        select(Section.department_id, func.count(User.id))
        .join(User, User.section_id == Section.id)
        .where(Section.tenant_id == tid, User.role == UserRole.student)
        .group_by(Section.department_id),
    )
    # Distinct teachers mapped to a subject or section of each department.
    teach_pairs = set(
        db.execute(
            select(Subject.department_id, FacultySubjectAssignment.teacher_id)
            .join(Subject, Subject.id == FacultySubjectAssignment.subject_id)
            .where(FacultySubjectAssignment.tenant_id == tid)
        ).all()
    ) | set(
        db.execute(
            select(Section.department_id, FacultySectionAssignment.teacher_id)
            .join(Section, Section.id == FacultySectionAssignment.section_id)
            .where(FacultySectionAssignment.tenant_id == tid)
        ).all()
    )
    departments = [
        {
            "id": d.id,
            "code": d.code,
            "name": d.name,
            "archived": d.archived_at is not None,
            "sections": sec_by_dept.get(d.id, 0),
            "subjects": sub_by_dept.get(d.id, 0),
            "batches": bat_by_dept.get(d.id, 0),
            "students": stu_by_dept.get(d.id, 0),
            "teachers_assigned": sum(1 for dep, _ in teach_pairs if dep == d.id),
        }
        for d in depts
    ]
    dept_code = {d.id: d.code for d in depts}

    batches_rows = db.scalars(select(Batch).where(Batch.tenant_id == tid).order_by(Batch.admission_year.desc(), Batch.name)).all()
    enr_by_batch = {
        (b, s): n
        for b, s, n in db.execute(
            select(StudentEnrollment.batch_id, StudentEnrollment.status, func.count(func.distinct(StudentEnrollment.student_id)))
            .where(StudentEnrollment.tenant_id == tid)
            .group_by(StudentEnrollment.batch_id, StudentEnrollment.status)
        ).all()
    }
    sec_by_batch = _grouped(db, select(Section.batch_id, func.count()).where(Section.tenant_id == tid, Section.batch_id.is_not(None)).group_by(Section.batch_id))
    batches = [
        {
            "id": b.id,
            "name": b.name,
            "department_code": dept_code.get(b.department_id, ""),
            "admission_year": b.admission_year,
            "program_years": b.program_years,
            "status": b.status,
            "sections": sec_by_batch.get(b.id, 0),
            "active_students": enr_by_batch.get((b.id, "active"), 0),
            "graduated_students": enr_by_batch.get((b.id, "graduated"), 0),
        }
        for b in batches_rows
    ]
    batch_name = {b.id: b.name for b in batches_rows}

    years = db.scalars(select(AcademicYear).where(AcademicYear.tenant_id == tid).order_by(AcademicYear.start_date.desc())).all()
    year_name = {y.id: y.name for y in years}
    total_sections = db.scalar(select(func.count()).select_from(Section).where(Section.tenant_id == tid)) or 0
    sections_rows = db.scalars(
        select(Section).where(Section.tenant_id == tid).order_by(Section.department_id, Section.name).limit(REPORT_SECTION_LIMIT)
    ).all()
    stu_by_sec = _grouped(
        db,
        select(User.section_id, func.count())
        .where(User.tenant_id == tid, User.role == UserRole.student, User.section_id.is_not(None))
        .group_by(User.section_id),
    )
    fac_by_sec = _grouped(
        db,
        select(FacultySectionAssignment.section_id, func.count(func.distinct(FacultySectionAssignment.teacher_id)))
        .where(FacultySectionAssignment.tenant_id == tid)
        .group_by(FacultySectionAssignment.section_id),
    )
    class_teacher = {
        s: n
        for s, n in db.execute(
            select(FacultySectionAssignment.section_id, User.full_name)
            .join(User, User.id == FacultySectionAssignment.teacher_id)
            .where(FacultySectionAssignment.tenant_id == tid, FacultySectionAssignment.is_class_teacher.is_(True))
            .order_by(FacultySectionAssignment.id)
        ).all()
    }
    sections = [
        {
            "id": s.id,
            "name": s.name,
            "department_code": dept_code.get(s.department_id, ""),
            "batch_name": batch_name.get(s.batch_id) if s.batch_id else None,
            "academic_year_name": year_name.get(s.academic_year_id) if s.academic_year_id else None,
            "archived": s.archived_at is not None,
            "students": stu_by_sec.get(s.id, 0),
            "faculty": fac_by_sec.get(s.id, 0),
            "class_teacher": class_teacher.get(s.id),
        }
        for s in sections_rows
    ]

    terms_by_year = _grouped(db, select(AcademicTerm.academic_year_id, func.count()).where(AcademicTerm.tenant_id == tid).group_by(AcademicTerm.academic_year_id))
    enr_by_year = {
        (y, s): n
        for y, s, n in db.execute(
            select(StudentEnrollment.academic_year_id, StudentEnrollment.status, func.count())
            .where(StudentEnrollment.tenant_id == tid)
            .group_by(StudentEnrollment.academic_year_id, StudentEnrollment.status)
        ).all()
    }
    academic_years = [
        {
            "id": y.id,
            "name": y.name,
            "status": y.status,
            "is_current": y.is_current,
            "terms": terms_by_year.get(y.id, 0),
            "active_enrollments": enr_by_year.get((y.id, "active"), 0),
            "promoted": enr_by_year.get((y.id, "promoted"), 0),
            "graduated": enr_by_year.get((y.id, "graduated"), 0),
        }
        for y in years
    ]

    teachers = db.scalars(
        select(User).where(User.tenant_id == tid, User.role == UserRole.teacher).order_by(User.full_name)
    ).all()
    subj_by_t = _grouped(db, select(FacultySubjectAssignment.teacher_id, func.count()).where(FacultySubjectAssignment.tenant_id == tid).group_by(FacultySubjectAssignment.teacher_id))
    sec_by_t = _grouped(db, select(FacultySectionAssignment.teacher_id, func.count()).where(FacultySectionAssignment.tenant_id == tid).group_by(FacultySectionAssignment.teacher_id))
    ct_by_t = _grouped(
        db,
        select(FacultySectionAssignment.teacher_id, func.count())
        .where(FacultySectionAssignment.tenant_id == tid, FacultySectionAssignment.is_class_teacher.is_(True))
        .group_by(FacultySectionAssignment.teacher_id),
    )
    faculty = [
        {
            "teacher_id": t.id,
            "name": t.full_name,
            "is_active": t.is_active,
            "subjects": subj_by_t.get(t.id, 0),
            "sections": sec_by_t.get(t.id, 0),
            "class_teacher_of": ct_by_t.get(t.id, 0),
        }
        for t in teachers
    ]
    return {
        "generated_at": now_utc(),
        "students": students,
        "staff": staff,
        "departments": departments,
        "batches": batches,
        "sections": sections,
        "sections_truncated": total_sections > len(sections_rows),
        "academic_years": academic_years,
        "faculty": faculty,
    }


# --- CA-04.15 exports -----------------------------------------------------------------
EXPORT_KINDS = ("students", "staff", "structure", "subjects", "faculty", "enrollments")


@dataclass
class ExportFilters:
    department_id: int | None = None
    section_id: int | None = None
    batch_id: int | None = None
    academic_year_id: int | None = None
    include_email: bool = False

    def names(self) -> list[str]:
        out = [f"{k}={v}" for k, v in (
            ("department_id", self.department_id),
            ("section_id", self.section_id),
            ("batch_id", self.batch_id),
            ("academic_year_id", self.academic_year_id),
        ) if v is not None]
        if self.include_email:
            out.append("include_email")
        return out


def validate_export_filters(db: Session, tenant_id: int, f: ExportFilters) -> None:
    """Every filter id must belong to the caller's institute (404 otherwise)."""
    if f.department_id is not None:
        scoped(db, Department, f.department_id, tenant_id, "Department")
    if f.section_id is not None:
        scoped(db, Section, f.section_id, tenant_id, "Section")
    if f.batch_id is not None:
        scoped(db, Batch, f.batch_id, tenant_id, "Batch")
    if f.academic_year_id is not None:
        scoped(db, AcademicYear, f.academic_year_id, tenant_id, "Academic year")


def _too_many(n: int) -> None:
    if n > MAX_EXPORT_ROWS:
        raise HTTPException(
            status_code=422,
            detail=f"This export has {n} rows; the limit is {MAX_EXPORT_ROWS}. Narrow it with filters.",
        )


def _lookup(db: Session, tid: int):
    depts = {d.id: d for d in db.scalars(select(Department).where(Department.tenant_id == tid))}
    secs = {s.id: s for s in db.scalars(select(Section).where(Section.tenant_id == tid))}
    batches = {b.id: b for b in db.scalars(select(Batch).where(Batch.tenant_id == tid))}
    years = {y.id: y for y in db.scalars(select(AcademicYear).where(AcademicYear.tenant_id == tid))}
    terms = {t.id: t for t in db.scalars(select(AcademicTerm).where(AcademicTerm.tenant_id == tid))}
    return depts, secs, batches, years, terms


def _status_label(u: User) -> str:
    if u.approval_pending:
        return "pending approval"
    return "active" if u.is_active else "inactive"


def export_rows(db: Session, tenant_id: int, kind: str, f: ExportFilters) -> tuple[list[str], list[list]]:
    tid = tenant_id
    depts, secs, batches, years, terms = _lookup(db, tid)

    def dept_of_section(sid):
        s = secs.get(sid) if sid else None
        return depts.get(s.department_id) if s else None

    if kind in ("students", "enrollments"):
        stmt = select(User).where(User.tenant_id == tid, User.role == UserRole.student)
        if f.section_id is not None:
            stmt = stmt.where(User.section_id == f.section_id)
        if f.department_id is not None:
            stmt = stmt.where(User.section_id.in_([s.id for s in secs.values() if s.department_id == f.department_id]))
        if kind == "students":
            if f.batch_id is not None or f.academic_year_id is not None:
                sub = select(StudentEnrollment.student_id).where(StudentEnrollment.tenant_id == tid)
                if f.batch_id is not None:
                    sub = sub.where(StudentEnrollment.batch_id == f.batch_id)
                if f.academic_year_id is not None:
                    sub = sub.where(StudentEnrollment.academic_year_id == f.academic_year_id)
                stmt = stmt.where(User.id.in_(sub))
            _too_many(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
            users = db.scalars(stmt.order_by(User.full_name, User.id)).all()
            cur = current_enrollments(db, tid, [u.id for u in users])
            header = ["Student ID", "Full name"] + (["Email"] if f.include_email else []) + [
                "Account status", "Department", "Section", "Batch", "Academic year", "Term",
                "Year of study", "Semester", "Enrolment status", "Graduated on",
            ]
            rows = []
            for u in users:
                e = cur.get(u.id)
                d = dept_of_section(u.section_id)
                rows.append(
                    [u.id, u.full_name] + ([u.email] if f.include_email else []) + [
                        _status_label(u),
                        d.code if d else None,
                        secs[u.section_id].name if u.section_id in secs else None,
                        batches[e.batch_id].name if e and e.batch_id in batches else None,
                        years[e.academic_year_id].name if e and e.academic_year_id in years else None,
                        terms[e.academic_term_id].name if e and e.academic_term_id in terms else None,
                        e.year_of_study if e else None,
                        e.semester_number if e else None,
                        e.status if e else "not enrolled",
                        e.graduated_on.isoformat() if e and e.graduated_on else None,
                    ]
                )
            return header, rows
        # enrollments: full history rows
        est = select(StudentEnrollment).where(StudentEnrollment.tenant_id == tid)
        if f.batch_id is not None:
            est = est.where(StudentEnrollment.batch_id == f.batch_id)
        if f.academic_year_id is not None:
            est = est.where(StudentEnrollment.academic_year_id == f.academic_year_id)
        if f.section_id is not None:
            est = est.where(StudentEnrollment.section_id == f.section_id)
        if f.department_id is not None:
            est = est.where(StudentEnrollment.batch_id.in_([b.id for b in batches.values() if b.department_id == f.department_id]))
        _too_many(db.scalar(select(func.count()).select_from(est.subquery())) or 0)
        enrs = db.scalars(est.order_by(StudentEnrollment.student_id, StudentEnrollment.id)).all()
        names = {u.id: u for u in db.scalars(select(User).where(User.id.in_({e.student_id for e in enrs})))} if enrs else {}
        header = ["Student ID", "Student"] + (["Email"] if f.include_email else []) + [
            "Batch", "Academic year", "Term", "Section", "Year of study", "Semester", "Status",
            "Started on", "Ended on", "Graduated on",
        ]
        rows = []
        for e in enrs:
            u = names.get(e.student_id)
            rows.append(
                [e.student_id, u.full_name if u else None] + ([u.email if u else None] if f.include_email else []) + [
                    batches[e.batch_id].name if e.batch_id in batches else None,
                    years[e.academic_year_id].name if e.academic_year_id in years else None,
                    terms[e.academic_term_id].name if e.academic_term_id in terms else None,
                    secs[e.section_id].name if e.section_id in secs else None,
                    e.year_of_study,
                    e.semester_number,
                    e.status,
                    e.started_on.isoformat() if e.started_on else None,
                    e.ended_on.isoformat() if e.ended_on else None,
                    e.graduated_on.isoformat() if e.graduated_on else None,
                ]
            )
        return header, rows

    if kind == "staff":
        stmt = select(User).where(
            User.tenant_id == tid, User.role.in_([UserRole.admin, UserRole.tpo, UserRole.teacher])
        )
        _too_many(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        users = db.scalars(stmt.order_by(User.role, User.full_name)).all()
        subj = _grouped(db, select(FacultySubjectAssignment.teacher_id, func.count()).where(FacultySubjectAssignment.tenant_id == tid).group_by(FacultySubjectAssignment.teacher_id))
        sec = _grouped(db, select(FacultySectionAssignment.teacher_id, func.count()).where(FacultySectionAssignment.tenant_id == tid).group_by(FacultySectionAssignment.teacher_id))
        header = ["User ID", "Full name"] + (["Email"] if f.include_email else []) + [
            "Role", "Account status", "Subject assignments", "Section assignments",
        ]
        rows = [
            [u.id, u.full_name] + ([u.email] if f.include_email else []) + [
                u.role.value, _status_label(u), subj.get(u.id, 0), sec.get(u.id, 0),
            ]
            for u in users
        ]
        return header, rows

    if kind == "structure":
        stu = _grouped(
            db,
            select(User.section_id, func.count())
            .where(User.tenant_id == tid, User.role == UserRole.student, User.section_id.is_not(None))
            .group_by(User.section_id),
        )
        header = ["Department code", "Department", "Department archived", "Section", "Section year",
                  "Batch", "Academic year", "Section archived", "Students"]
        rows = []
        for d in sorted(depts.values(), key=lambda d: d.code):
            if f.department_id is not None and d.id != f.department_id:
                continue
            ds = sorted((s for s in secs.values() if s.department_id == d.id), key=lambda s: s.name)
            if f.batch_id is not None:
                ds = [s for s in ds if s.batch_id == f.batch_id]
            if f.academic_year_id is not None:
                ds = [s for s in ds if s.academic_year_id == f.academic_year_id]
            if not ds:
                rows.append([d.code, d.name, d.archived_at is not None, None, None, None, None, None, None])
            for s in ds:
                rows.append([
                    d.code, d.name, d.archived_at is not None, s.name, s.year,
                    batches[s.batch_id].name if s.batch_id in batches else None,
                    years[s.academic_year_id].name if s.academic_year_id in years else None,
                    s.archived_at is not None, stu.get(s.id, 0),
                ])
        _too_many(len(rows))
        return header, rows

    if kind == "subjects":
        stmt = select(Subject).where(Subject.tenant_id == tid)
        if f.department_id is not None:
            stmt = stmt.where(Subject.department_id == f.department_id)
        _too_many(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        subs = db.scalars(stmt.order_by(Subject.department_id, Subject.semester, Subject.code)).all()
        res = _grouped(db, select(Result.subject_id, func.count()).where(Result.tenant_id == tid).group_by(Result.subject_id))
        teachers: dict[int, set[str]] = {}
        for sid, name in db.execute(
            select(FacultySubjectAssignment.subject_id, User.full_name)
            .join(User, User.id == FacultySubjectAssignment.teacher_id)
            .where(FacultySubjectAssignment.tenant_id == tid)
        ).all():
            teachers.setdefault(sid, set()).add(name)
        header = ["Department", "Code", "Subject", "Credits", "Semester", "Archived", "Results recorded", "Teachers"]
        rows = [
            [
                depts[s.department_id].code if s.department_id in depts else None,
                s.code, s.name, s.credits, s.semester, s.archived_at is not None,
                res.get(s.id, 0), "; ".join(sorted(teachers.get(s.id, set()))),
            ]
            for s in subs
        ]
        return header, rows

    if kind == "faculty":
        subjects = {s.id: s for s in db.scalars(select(Subject).where(Subject.tenant_id == tid))}
        teacher_rows = {u.id: u for u in db.scalars(select(User).where(User.tenant_id == tid, User.role == UserRole.teacher))}
        header = ["Teacher ID", "Teacher"] + (["Email"] if f.include_email else []) + [
            "Teacher status", "Mapping", "Department", "Subject code", "Subject", "Section", "Term", "Class teacher",
        ]
        rows = []
        sa = db.scalars(select(FacultySubjectAssignment).where(FacultySubjectAssignment.tenant_id == tid).order_by(FacultySubjectAssignment.id)).all()
        for a in sa:
            s = subjects.get(a.subject_id)
            if f.department_id is not None and (s is None or s.department_id != f.department_id):
                continue
            if f.section_id is not None and a.section_id != f.section_id:
                continue
            t = teacher_rows.get(a.teacher_id)
            rows.append(
                [a.teacher_id, t.full_name if t else None] + ([t.email if t else None] if f.include_email else []) + [
                    _status_label(t) if t else None, "subject",
                    depts[s.department_id].code if s and s.department_id in depts else None,
                    s.code if s else None, s.name if s else None,
                    secs[a.section_id].name if a.section_id in secs else None,
                    terms[a.academic_term_id].name if a.academic_term_id in terms else None,
                    None,
                ]
            )
        ca = db.scalars(select(FacultySectionAssignment).where(FacultySectionAssignment.tenant_id == tid).order_by(FacultySectionAssignment.id)).all()
        for a in ca:
            sec = secs.get(a.section_id)
            if f.department_id is not None and (sec is None or sec.department_id != f.department_id):
                continue
            if f.section_id is not None and a.section_id != f.section_id:
                continue
            t = teacher_rows.get(a.teacher_id)
            rows.append(
                [a.teacher_id, t.full_name if t else None] + ([t.email if t else None] if f.include_email else []) + [
                    _status_label(t) if t else None, "section",
                    depts[sec.department_id].code if sec and sec.department_id in depts else None,
                    None, None, sec.name if sec else None,
                    terms[a.academic_term_id].name if a.academic_term_id in terms else None,
                    a.is_class_teacher,
                ]
            )
        _too_many(len(rows))
        return header, rows

    raise not_found("Export")


# --- minimal XLSX writer (stdlib only; strings and numbers) ---------------------------
_ILLEGAL_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _xlsx_cell(ref: str, value) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        value = "yes" if value else "no"
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    if isinstance(value, datetime):
        value = safe_cell(value)
    text = escape(_ILLEGAL_XML.sub("", str(value)))[:32767]
    # Inline strings are never evaluated as formulas.
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def to_xlsx(header: list[str], rows: list[list], sheet_name: str = "Export") -> bytes:
    sheet_rows = []
    for r_idx, row in enumerate([header] + rows, start=1):
        cells = "".join(_xlsx_cell(f"{_col(c)}{r_idx}", v) for c, v in enumerate(row, start=1))
        sheet_rows.append(f'<row r="{r_idx}">{cells}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    )
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{escape(sheet_name[:31])}" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"
        ),
        "xl/styles.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
            '<cellXfs count="1"><xf xfId="0"/></cellXfs>'
            "</styleSheet>"
        ),
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def export_csv(header: list[str], rows: list[list]) -> bytes:
    return ("﻿" + to_csv(header, rows)).encode("utf-8")


__all__ = [
    "EXPORT_KINDS",
    "ExportFilters",
    "assigned_section_ids",
    "assigned_subject_ids",
    "build_report",
    "dependents",
    "enroll",
    "export_csv",
    "export_rows",
    "graduate",
    "guard_last_active_admin",
    "lock_tenant",
    "promote",
    "to_xlsx",
]
