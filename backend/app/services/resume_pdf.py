"""CA-06.25 résumé PDF export (owner decision: fpdf2 + bundled DejaVu fonts).

The PDF is built in memory from the student's OWN records (never stored, never
sent anywhere): editable profile fields, academic profile, published results
and portfolio rows. Only rows whose status is ``verified`` are presented as
verified; with ``include_unverified`` the student may add their pending or
flagged claims in a separate, clearly labelled "self-reported" section. No AI
is involved (AI résumé features stay in the existing /resume routes / CA-08).

Fonts: DejaVu Sans 2.37 (``app/assets/fonts``, licence in DejaVu-LICENSE.txt)
covers Latin, Greek and Cyrillic incl. accented names. Scripts DejaVu does not
cover (e.g. Devanagari) print as missing glyphs - documented limitation.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import User
from app.services import student_experience as svc

log = logging.getLogger(__name__)

FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONT_REGULAR = FONT_DIR / "DejaVuSans.ttf"
FONT_BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"

MAX_DESCRIPTION = 600


class ResumeGenerationError(RuntimeError):
    """Raised when the PDF cannot be produced (fonts missing, renderer error)."""


def _clip(text: str | None, limit: int = MAX_DESCRIPTION) -> str | None:
    if not text:
        return None
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _range(start: date | None, end: date | None) -> str | None:
    if start is None and end is None:
        return None
    fmt = lambda d: d.strftime("%b %Y") if d else "Present"  # noqa: E731
    return f"{fmt(start) if start else '?'} – {fmt(end)}"


def resume_data(db: Session, student: User, include_unverified: bool) -> dict:
    profile = svc.get_editable_profile(db, student)
    academic = svc.academic_profile(db, student)
    prog = svc.progress(db, student)
    port = svc.portfolio(db, student)

    def split(items):
        verified = [i for i in items if i["verified"]]
        other = [i for i in items if not i["verified"]] if include_unverified else []
        return verified, other

    data = {
        "name": student.full_name,
        "email": student.email,
        "phone": profile.phone if profile else None,
        "location": profile.location if profile else None,
        "headline": profile.headline if profile else None,
        "bio": profile.bio if profile else None,
        "links": [u for u in ([profile.linkedin_url, profile.github_url, profile.portfolio_url] if profile else []) if u],
        "academic": academic,
        "cgpa": prog["cgpa"],
        "credits": prog["total_credits"],
        "include_unverified": include_unverified,
    }
    for key in ("skills", "projects", "internships", "activities"):
        data[key], data[f"{key}_unverified"] = split(port[key])
    return data


def check(db: Session, student: User) -> dict:
    """Completeness hints shown before download; the PDF is produced either way."""
    data = resume_data(db, student, include_unverified=True)
    warnings = []
    if not data["phone"]:
        warnings.append("Add a phone number in your profile so recruiters can contact you.")
    if not data["headline"] and not data["bio"]:
        warnings.append("Add a headline or short bio to introduce yourself.")
    if data["cgpa"] is None:
        warnings.append("No published results yet - CGPA will not appear.")
    if not data["skills"]:
        warnings.append("No verified skills yet - submit evidence for verification.")
    if not data["projects"] and not data["internships"]:
        warnings.append("No verified projects or internships yet.")
    verified = {k: len(data[k]) for k in ("skills", "projects", "internships", "activities")}
    unverified = {k: len(data[f"{k}_unverified"]) for k in ("skills", "projects", "internships", "activities")}
    return {
        "ready": True,
        "warnings": warnings,
        "verified_counts": verified,
        "unverified_counts": unverified,
    }


def render(data: dict, generated_on: date) -> bytes:
    """Render the résumé. Raises ResumeGenerationError on any failure."""
    try:
        from fpdf import FPDF
        from fpdf.enums import WrapMode, XPos, YPos
    except Exception as exc:  # pragma: no cover - dependency missing in a broken install
        raise ResumeGenerationError("PDF library unavailable") from exc
    if not FONT_REGULAR.is_file() or not FONT_BOLD.is_file():
        raise ResumeGenerationError("Résumé fonts are missing")

    try:
        pdf = FPDF(format="A4", unit="mm")
        pdf.set_title(f"Résumé - {data['name']}")
        pdf.set_author(data["name"])
        pdf.set_creator("CampusAI")
        pdf.set_margins(18, 16, 18)
        pdf.set_auto_page_break(auto=True, margin=16)
        pdf.add_font("DejaVu", "", str(FONT_REGULAR))
        pdf.add_font("DejaVu", "B", str(FONT_BOLD))
        pdf.add_page()
        width = pdf.epw

        def para(text: str, size: float = 10, bold: bool = False, color=(30, 30, 30), gap: float = 0.6):
            pdf.set_font("DejaVu", "B" if bold else "", size)
            pdf.set_text_color(*color)
            pdf.multi_cell(width, size * 0.48, text, wrapmode=WrapMode.CHAR, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(gap)

        def heading(text: str):
            pdf.ln(2.5)
            pdf.set_font("DejaVu", "B", 11.5)
            pdf.set_text_color(25, 55, 110)
            pdf.cell(width, 6, text.upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            y = pdf.get_y()
            pdf.set_draw_color(25, 55, 110)
            pdf.set_line_width(0.3)
            pdf.line(pdf.l_margin, y, pdf.l_margin + width, y)
            pdf.ln(1.8)

        def entry(item: dict, verified: bool):
            mark = "  ✓ Verified" if verified else "  (self-reported, not verified)"
            para(item["title"] + mark, 10.5, bold=True, gap=0.2)
            sub = " · ".join(x for x in [item.get("subtitle"), _range(item.get("start_date"), item.get("end_date"))] if x)
            if sub:
                para(sub, 9, color=(90, 90, 90), gap=0.2)
            desc = _clip(item.get("description"))
            if desc:
                para(desc, 9.5, gap=0.2)
            if item.get("evidence_url"):
                para(item["evidence_url"], 8.5, color=(40, 80, 160), gap=0.2)
            pdf.ln(1.2)

        # Header
        para(data["name"], 20, bold=True, color=(15, 15, 15), gap=0.5)
        if data.get("headline"):
            para(data["headline"], 11, color=(60, 60, 60), gap=0.4)
        contact = " · ".join(x for x in [data["email"], data.get("phone"), data.get("location")] if x)
        para(contact, 9.5, color=(60, 60, 60), gap=0.2)
        for link in data["links"]:
            para(link, 9, color=(40, 80, 160), gap=0.1)

        if data.get("bio"):
            heading("Profile")
            para(_clip(data["bio"], 1000), 10)

        ac = data["academic"]
        heading("Education")
        program = (ac.get("batch") or {}).get("program")
        dept = (ac.get("department") or {}).get("name")
        para(ac.get("institute") or "", 10.5, bold=True, gap=0.2)
        line = " · ".join(x for x in [program, dept] if x)
        if line:
            para(line, 10, gap=0.2)
        batch = ac.get("batch")
        details = []
        if batch:
            end_year = batch["admission_year"] + batch["program_years"]
            details.append(f"Batch {batch['admission_year']}–{end_year}")
        enr = ac.get("enrollment") or {}
        if enr.get("semester_number"):
            details.append(f"Semester {enr['semester_number']}")
        if data.get("cgpa") is not None:
            details.append(f"CGPA {data['cgpa']:.2f} (published results, {data['credits']} credits)")
        if details:
            para(" · ".join(details), 9.5, color=(60, 60, 60))

        def section(title: str, key: str, compact: bool = False):
            verified, other = data[key], data[f"{key}_unverified"]
            if not verified and not other:
                return
            heading(title)
            if compact:
                if verified:
                    para("✓ Verified: " + ", ".join(i["title"] for i in verified), 10)
                if other:
                    para("Self-reported (not verified): " + ", ".join(i["title"] for i in other), 9.5, color=(90, 90, 90))
                return
            for i in verified:
                entry(i, True)
            for i in other:
                entry(i, False)

        section("Skills", "skills", compact=True)
        section("Projects", "projects")
        section("Internships", "internships")
        section("Activities & Achievements", "activities")

        pdf.ln(4)
        note = (
            f"Generated by CampusAI on {generated_on.isoformat()}. Items marked ✓ Verified were "
            "reviewed and verified by institute staff"
            + ("; self-reported items have not been verified." if data["include_unverified"] else ".")
        )
        para(note, 7.5, color=(120, 120, 120))
        out = bytes(pdf.output())
    except ResumeGenerationError:
        raise
    except Exception as exc:
        log.exception("resume PDF rendering failed")
        raise ResumeGenerationError("Could not render the résumé") from exc
    if not out.startswith(b"%PDF-"):
        raise ResumeGenerationError("Renderer produced no PDF")
    return out


def filename_for(name: str) -> str:
    """ASCII-safe attachment name (the UTF-8 name goes in filename*)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_name).strip("-").lower()[:60]
    return f"resume-{slug or 'student'}.pdf"
