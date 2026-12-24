"""CA-06.26 personal data export for ONE authenticated student.

Every category is built from the caller's own rows through the same service
functions the /student pages use (tenant + student id from the token). It
never contains other people's identifiers or contact details, password
hashes, tokens, internal ids of staff, audit entries or recruiter-internal
notes. CSV cells are formula-injection-safe (``safe_cell``); XLSX uses inline
strings only (never evaluated as formulas).

One category -> one CSV/XLSX file; several -> one ZIP with one file each plus
README.txt explaining what is and is not included.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import LeaveRequest, User
from app.services import institute_admin as writers
from app.services import student_experience as svc

CATEGORIES: dict[str, str] = {
    "profile": "Profile",
    "academic": "Academic structure & subjects",
    "attendance": "Attendance history",
    "results": "Published subject results",
    "assignments": "Assignments & submission status",
    "grades": "Assignment grades & feedback",
    "portfolio": "Skills, projects, activities & internships",
    "placement": "Placement applications & offers",
    "leave": "Leave & OD requests",
}
FORMATS = ("csv", "xlsx")

NOT_INCLUDED = (
    "Not included: passwords, login sessions and tokens, audit logs, other "
    "students' data, staff contact details, recruiter-internal notes, draft "
    "(unpublished) results and AI-generated content."
)


def parse_categories(raw: str | None) -> list[str]:
    if raw is None or not raw.strip():
        raise svc.unprocessable("Choose at least one category")
    keys = []
    for part in raw.split(","):
        key = part.strip()
        if key not in CATEGORIES:
            raise svc.unprocessable(f"Unknown category '{key[:40]}'")
        if key not in keys:
            keys.append(key)
    return keys


def _profile(db: Session, s: User):
    p = svc.get_editable_profile(db, s)
    rec = svc.get_placement_record(db, s)
    rows = [
        ["Full name", s.full_name],
        ["Login email", s.email],
        ["Phone", p.phone if p else None],
        ["Headline", p.headline if p else None],
        ["Bio", p.bio if p else None],
        ["Location", p.location if p else None],
        ["LinkedIn", p.linkedin_url if p else None],
        ["GitHub", p.github_url if p else None],
        ["Portfolio", p.portfolio_url if p else None],
        ["Roll number", rec.roll_number if rec else None],
        ["Graduation year", rec.graduation_year if rec else None],
        ["10th %", rec.tenth_percent if rec else None],
        ["12th %", rec.twelfth_percent if rec else None],
        ["Diploma %", rec.diploma_percent if rec else None],
        ["Active backlogs", rec.active_backlogs if rec else None],
        ["Placement status", rec.placement_status if rec else None],
    ]
    return ["Field", "Value"], rows


def _academic(db: Session, s: User):
    a = svc.academic_profile(db, s)
    enr = a["enrollment"] or {}
    batch = a["batch"] or {}
    rows = [
        ["Institute", a["institute"]],
        ["Department", (a["department"] or {}).get("name")],
        ["Section", (a["section"] or {}).get("name")],
        ["Program", batch.get("program")],
        ["Batch", batch.get("name")],
        ["Admission year", batch.get("admission_year")],
        ["Current academic year", a["current_academic_year"]],
        ["Year of study", enr.get("year_of_study")],
        ["Semester", enr.get("semester_number")],
        ["Academic status", a["academic_status"]],
    ]
    rows += [["Subject", f"{x['code']} {x['name']} ({x['credits']} credits, semester {x['semester']})"] for x in a["subjects"]]
    if a["unavailable"]:
        rows.append(["Not recorded", ", ".join(a["unavailable"])])
    return ["Field", "Value"], rows


def _attendance(db: Session, s: User):
    records = list(db.scalars(svc.attendance_stmt(s, None, None, None)))
    days = svc.attendance_days(db, s, records)
    return ["Date", "Status", "Excused (approved leave/OD)", "Section"], [
        [d["date"], d["status"], d["condoned"], d["section_name"]] for d in days
    ]


def _results(db: Session, s: User):
    p = svc.progress(db, s)
    rows = []
    for sem in p["semesters"]:
        for r in sem["results"]:
            rows.append(
                [sem["semester"], r["subject_code"], r["subject_name"], r["credits"], r["marks_obtained"],
                 r["max_marks"], r["grade_point"], r["published_at"], sem["sgpa"]]
            )
    return ["Semester", "Code", "Subject", "Credits", "Marks", "Max marks", "Grade point", "Published at", "SGPA"], rows


def _assignments(db: Session, s: User):
    rows = [svc.assignment_out(r) for r in svc.student_assignments(db, s)]
    return ["Assignment", "Subject", "Due (UTC)", "Status", "Submitted at", "Late", "Version", "Marks", "Max marks"], [
        [r["title"], r["subject_name"], r["due_date"], r["state_label"], r["submitted_at"], r["is_late"],
         r["revision_no"], r["marks"], r["max_marks"]]
        for r in rows
    ]


def _grades(db: Session, s: User):
    rows = svc.grades_out(db, s, db.execute(svc.grades_stmt(s)).all())
    return ["Assignment", "Subject", "Marks", "Max marks", "Feedback", "Graded at", "Version", "Corrected", "Earlier versions"], [
        [g["assignment_title"], g["subject_name"], g["marks"], g["max_marks"], g["feedback"], g["graded_at"],
         g["revision_no"], g["corrected"], len(g["earlier_versions"])]
        for g in rows
    ]


def _portfolio(db: Session, s: User):
    p = svc.portfolio(db, s)
    rows = []
    for key, label in (("skills", "Skill"), ("projects", "Project"), ("activities", "Activity"), ("internships", "Internship")):
        for i in p[key]:
            rows.append(
                [label, i["title"], i["subtitle"], i["status"], i["reviewed_at"], i["review_note"], i["evidence_url"],
                 i.get("start_date"), i.get("end_date")]
            )
    return ["Type", "Title", "Details", "Verification status", "Reviewed at", "Review note", "Evidence link", "Start", "End"], rows


def _placement(db: Session, s: User):
    t = svc.placement_tracker(db, s)
    rows = []
    for a in t["applications"]:
        o = a["offer"] or {}
        rows.append(
            [a["company_name"], a["role_title"], a["status"], a["applied_at"], a["decided_at"],
             o.get("status"), o.get("package_lpa"), o.get("joining_date"), o.get("expires_on")]
        )
    return ["Company", "Role", "Application status", "Applied at", "Decided at", "Offer status", "Package (LPA)",
            "Joining date", "Offer expires on"], rows


def _leave(db: Session, s: User):
    from sqlalchemy import select

    reqs = db.scalars(
        select(LeaveRequest)
        .where(LeaveRequest.tenant_id == s.tenant_id, LeaveRequest.student_id == s.id)
        .order_by(LeaveRequest.start_date.desc(), LeaveRequest.id.desc())
    )
    return ["Type", "Category", "Title", "From", "To", "Status", "Decision note", "Decided at", "Requested at"], [
        [svc._status_value(r.request_type), r.category, r.title, r.start_date, r.end_date, svc._status_value(r.status),
         r.review_note, r.reviewed_at, r.created_at]
        for r in reqs
    ]


BUILDERS = {
    "profile": _profile,
    "academic": _academic,
    "attendance": _attendance,
    "results": _results,
    "assignments": _assignments,
    "grades": _grades,
    "portfolio": _portfolio,
    "placement": _placement,
    "leave": _leave,
}


def category_overview(db: Session, s: User) -> list[dict]:
    out = []
    for key, label in CATEGORIES.items():
        _h, rows = BUILDERS[key](db, s)
        n = len(rows)
        note = None
        if key == "attendance":
            note = svc.SUBJECT_ATTENDANCE_NOTE
        elif key == "results":
            note = "Only published results; drafts are excluded."
        elif key == "placement":
            note = svc.INTERVIEW_SCHEDULE_NOTE
        out.append({"key": key, "label": label, "rows": n, "available": n > 0, "note": note})
    return out


def _encode(fmt: str, header, rows, sheet: str) -> bytes:
    if fmt == "xlsx":
        return writers.to_xlsx(header, rows, sheet_name=sheet[:31])
    return writers.export_csv(header, rows)


def build(db: Session, s: User, categories: list[str], fmt: str) -> tuple[bytes, str, str]:
    """Return (body, media type, filename)."""
    if fmt not in FORMATS:
        raise svc.unprocessable("format must be csv or xlsx")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    media = "text/csv; charset=utf-8" if fmt == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if len(categories) == 1:
        key = categories[0]
        header, rows = BUILDERS[key](db, s)
        return _encode(fmt, header, rows, CATEGORIES[key]), media, f"campusai-my-{key}-{stamp}.{fmt}"
    buf = io.BytesIO()
    lines = [f"CampusAI personal data export - generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}", ""]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for key in categories:
            header, rows = BUILDERS[key](db, s)
            zf.writestr(f"{key}.{fmt}", _encode(fmt, header, rows, CATEGORIES[key]))
            lines.append(f"{key}.{fmt}: {CATEGORIES[key]} - {len(rows)} row(s)" + ("" if rows else " (nothing recorded)"))
        lines += ["", NOT_INCLUDED, svc.SUBJECT_ATTENDANCE_NOTE, svc.INTERVIEW_SCHEDULE_NOTE]
        zf.writestr("README.txt", "\r\n".join(lines))
    return buf.getvalue(), "application/zip", f"campusai-my-data-{stamp}.zip"
