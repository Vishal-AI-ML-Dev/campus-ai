"""CA-08 résumé builder: structured sections, server-side integrity, factual-claim
check for AI suggestions, plain-text rendering (ATS) and PDF templates.

Factual integrity (module G):
* A draft starts from the student's own CampusAI records. Each item keeps its
  ``source``: ``profile_verified`` (staff-verified record), ``profile_unverified``
  (the student's own pending/flagged record), ``student`` (typed by the student)
  or ``ai_suggestion`` (AI wording the student applied).
* The server re-checks every save: a ``profile_verified`` / ``profile_unverified``
  label is kept only when ``record_ref`` points at the caller's own record in that
  state, otherwise the item is downgraded to ``student`` - a client cannot forge a
  verified label.
* AI suggestions are never saved automatically. ``new_claims`` lists numbers,
  skills, names, links and award words that appear in a suggestion but not in
  the facts it was built from; such an item must be confirmed by the student
  (``confirmed``) and unconfirmed AI items are excluded from PDF / ATS text.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Internship, Project, ProjectMember, Skill, StudentProfile, Tenant, User
from app.services import career_skills as vocab

log = logging.getLogger(__name__)

TEMPLATES = ("classic", "modern", "compact")
SOURCES = ("profile_verified", "profile_unverified", "student", "ai_suggestion")
MAX_SECTIONS = 12
MAX_ITEMS = 40
SHORT = 300
LONG = 1500

# key -> (title, fields: name -> max length). Order = default section order.
SECTION_SPECS: dict[str, tuple[str, dict[str, int]]] = {
    "personal": ("Personal information", {"name": 120, "headline": 160, "email": 200, "phone": 30, "location": 120}),
    "summary": ("Career summary", {"text": LONG}),
    "education": ("Education", {"institution": 200, "program": 200, "details": SHORT, "period": 60}),
    "skills": ("Skills", {"name": 100}),
    "projects": ("Projects", {"title": 200, "technologies": SHORT, "description": LONG, "link": SHORT}),
    "experience": ("Internships & experience", {"role": 150, "organization": 200, "period": 60, "description": LONG}),
    "certifications": ("Certifications", {"name": 200, "issuer": 200, "year": 10}),
    "achievements": ("Achievements & activities", {"title": 200, "description": LONG}),
    "links": ("Links", {"label": 60, "url": SHORT}),
}
_REF = re.compile(r"^(skill|project|internship):(\d{1,10})$")

FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONT_REGULAR = FONT_DIR / "DejaVuSans.ttf"
FONT_BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"
# Optional Indic fallback (bundled only when licensed fonts are present; see handoff).
FONT_DEVANAGARI = FONT_DIR / "NotoSansDevanagari-Regular.ttf"
FONT_DEVANAGARI_BOLD = FONT_DIR / "NotoSansDevanagari-Bold.ttf"


class ResumeError(ValueError):
    """User-safe validation error."""


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _item(fields: dict, source: str, ref: str | None = None, confirmed: bool = True) -> dict:
    return {"id": _new_id(), "fields": fields, "source": source, "confirmed": confirmed, "record_ref": ref}


def _fmt_period(start: date | None, end: date | None, ongoing: bool = False) -> str:
    if not start and not end:
        return ""
    f = lambda d: d.strftime("%b %Y") if d else ""  # noqa: E731
    return f"{f(start) or '?'} - {'Present' if ongoing or not end else f(end)}"


# --------------------------------------------------------------------------
# Build a draft from the student's records
# --------------------------------------------------------------------------
def _skill_fields(s: dict) -> dict:
    return {"name": s["canonical"]}


def _project_fields(p: dict) -> dict:
    return {
        "title": p["title"], "technologies": p["tech_stack"],
        "description": " ".join(x for x in [p["description"], p["contribution"] and f"My contribution: {p['contribution']}"] if x),
        "link": p["repo_url"] or p["demo_url"] or "",
    }


def _intern_fields(i: dict) -> dict:
    return {
        "role": i["role_title"], "organization": i["organization"],
        "period": _fmt_period(i["start_date"], i["end_date"], i["is_ongoing"]),
        "description": " ".join(x for x in [i["description"], i["skills_used"] and f"Skills used: {i['skills_used']}"] if x),
    }


def record_fields(evidence: dict) -> dict[str, tuple[str, dict]]:
    """ref -> (state, canonical fields) for every record of the student."""
    out: dict[str, tuple[str, dict]] = {}
    for s in evidence["skills"]:
        out[f"skill:{s['id']}"] = (s["status"], _skill_fields(s))
    for p in evidence["projects"]:
        out[f"project:{p['id']}"] = (p["status"], _project_fields(p))
    for i in evidence["internships"]:
        out[f"internship:{i['id']}"] = (i["status"], _intern_fields(i))
    return out


def build_sections(db: Session, student: User, evidence: dict, include_unverified: bool, academic: dict | None) -> list[dict]:
    profile = db.scalar(
        select(StudentProfile).where(StudentProfile.tenant_id == student.tenant_id, StudentProfile.student_id == student.id)
    )
    personal = _item({
        "name": student.full_name or "",
        "headline": (profile.headline if profile else None) or "",
        "email": student.email or "",
        "phone": (profile.phone if profile else None) or "",
        "location": (profile.location if profile else None) or "",
    }, "student")

    def keep(status: str) -> bool:
        return status == "verified" or include_unverified

    def src(status: str) -> str:
        return "profile_verified" if status == "verified" else "profile_unverified"

    education_items = []
    if academic:
        program = (academic.get("batch") or {}).get("program")
        dept = (academic.get("department") or {}).get("name")
        batch = academic.get("batch")
        period = f"{batch['admission_year']} - {batch['admission_year'] + batch['program_years']}" if batch else ""
        education_items.append(_item({
            "institution": academic.get("institute") or "",
            "program": " - ".join(x for x in [program, dept] if x),
            "details": "",
            "period": period,
        }, "student"))
    else:
        tenant = db.get(Tenant, student.tenant_id)
        education_items.append(_item({"institution": tenant.name if tenant else "", "program": "", "details": "", "period": ""}, "student"))

    skills = [_item(_skill_fields(s), src(s["status"]), f"skill:{s['id']}")
              for s in evidence["skills"] if keep(s["status"])]
    projects = [_item(_project_fields(p), src(p["status"]), f"project:{p['id']}")
                for p in evidence["projects"] if keep(p["status"])]
    experience = [_item(_intern_fields(i), src(i["status"]), f"internship:{i['id']}")
                  for i in evidence["internships"] if keep(i["status"])]
    achievements = [_item({"title": a["title"], "description": a["description"]},
                          src(a["status"])) for a in evidence["activities"] if keep(a["status"])]
    links = [_item({"label": label, "url": url}, "student") for label, url in (
        ("GitHub", profile.github_url if profile else None),
        ("LinkedIn", profile.linkedin_url if profile else None),
        ("Portfolio", profile.portfolio_url if profile else None),
    ) if url]
    by_key = {
        "personal": [personal], "summary": [_item({"text": ""}, "student")], "education": education_items,
        "skills": skills, "projects": projects, "experience": experience, "certifications": [],
        "achievements": achievements, "links": links,
    }
    return [{"key": k, "title": SECTION_SPECS[k][0], "visible": True, "items": by_key[k]} for k in SECTION_SPECS]


# --------------------------------------------------------------------------
# Validation of a client save
# --------------------------------------------------------------------------
def _own_ref_state(db: Session, student: User, ref: str | None) -> str | None:
    """'verified' / 'unverified' when ``ref`` is the caller's own record, else None."""
    if not ref:
        return None
    m = _REF.match(ref)
    if not m:
        return None
    kind, rid = m.group(1), int(m.group(2))
    t, sid = student.tenant_id, student.id
    if kind == "skill":
        row = db.scalar(select(Skill.status).where(Skill.id == rid, Skill.tenant_id == t, Skill.student_id == sid))
    elif kind == "project":
        row = db.scalar(select(ProjectMember.status).where(ProjectMember.project_id == rid, ProjectMember.tenant_id == t,
                                                           ProjectMember.student_id == sid))
    else:
        row = db.scalar(select(Internship.status).where(Internship.id == rid, Internship.tenant_id == t, Internship.student_id == sid))
    if row is None:
        return None
    value = row.value if hasattr(row, "value") else str(row)
    return "verified" if value == "verified" else "unverified"


def _clean(value: Any, limit: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)):
        raise ResumeError("Résumé fields must be text.")
    text = str(value).replace("\r\n", "\n").strip()
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    if len(text) > limit:
        raise ResumeError(f"A résumé field is longer than {limit} characters.")
    return text


def validate_sections(db: Session, student: User, raw: Any, records: dict[str, tuple[str, dict]] | None = None) -> list[dict]:
    """Clean a client save. ``records`` (from ``record_fields``) lets a
    record-backed label survive only while the entry's text still equals the
    record; edited entries become ``student`` text."""
    if not isinstance(raw, list) or not raw:
        raise ResumeError("A résumé needs at least one section.")
    if len(raw) > MAX_SECTIONS:
        raise ResumeError(f"A résumé can have at most {MAX_SECTIONS} sections.")
    out, seen = [], set()
    for sec in raw:
        if not isinstance(sec, dict) or sec.get("key") not in SECTION_SPECS:
            raise ResumeError("Unknown résumé section.")
        key = sec["key"]
        if key in seen:
            raise ResumeError("Each résumé section can appear only once.")
        seen.add(key)
        spec = SECTION_SPECS[key][1]
        items_raw = sec.get("items") or []
        if not isinstance(items_raw, list) or len(items_raw) > MAX_ITEMS:
            raise ResumeError(f"A section can have at most {MAX_ITEMS} entries.")
        items = []
        for it in items_raw:
            if not isinstance(it, dict):
                raise ResumeError("Invalid résumé entry.")
            fields_raw = it.get("fields") or {}
            if not isinstance(fields_raw, dict) or set(fields_raw) - set(spec):
                raise ResumeError("A résumé entry has unknown fields.")
            fields = {f: _clean(fields_raw.get(f), limit) for f, limit in spec.items()}
            source = it.get("source") if it.get("source") in SOURCES else "student"
            ref = it.get("record_ref") if isinstance(it.get("record_ref"), str) else None
            if source in ("profile_verified", "profile_unverified"):
                state = _own_ref_state(db, student, ref)
                if state is not None and records is not None:
                    rec = records.get(ref or "")
                    expected = {f: _clean(v, spec[f]) for f, v in (rec[1] if rec else {}).items() if f in spec}
                    if rec is None or any(fields.get(f, "") != v for f, v in expected.items()):
                        state = None  # text no longer matches the record
                if state is None:
                    source, ref = "student", None
                else:
                    source = "profile_verified" if state == "verified" else "profile_unverified"
            else:
                ref = None
            confirmed = bool(it.get("confirmed")) if source == "ai_suggestion" else True
            item_id = it.get("id") if isinstance(it.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,32}", it["id"]) else _new_id()
            items.append({"id": item_id, "fields": fields, "source": source, "confirmed": confirmed, "record_ref": ref})
        title = _clean(sec.get("title") or SECTION_SPECS[key][0], 80) or SECTION_SPECS[key][0]
        out.append({"key": key, "title": title, "visible": bool(sec.get("visible", True)), "items": items})
    return out


def find_item(sections: list[dict], section_key: str, item_id: str) -> dict | None:
    for s in sections:
        if s.get("key") == section_key:
            for it in s.get("items", []):
                if it.get("id") == item_id:
                    return it
    return None


def unconfirmed_count(sections: list[dict]) -> int:
    return sum(1 for s in sections for it in s.get("items", []) if it.get("source") == "ai_suggestion" and not it.get("confirmed"))


# --------------------------------------------------------------------------
# Factual-claim check (post-generation, deterministic)
# --------------------------------------------------------------------------
_NUMBER = re.compile(r"(?<![A-Za-z])\d+(?:[.,]\d+)*\s*(?:%|\+|x|k|lpa|lakhs?|users|hours)?", re.I)
_URL = re.compile(r"https?://\S+|www\.\S+|\b[\w.+-]+@[\w-]+\.[\w.]+\b", re.I)
_PROPER = re.compile(r"\b[A-Z][A-Za-z0-9&.\-]{1,}(?:\s+[A-Z][A-Za-z0-9&.\-]{1,})*")
_AWARD = re.compile(r"\b(certified|certification|certificate|award(?:ed)?|winner|won|ranked|rank|top\s+\d+|patent|published|gold medal|scholarship|promoted|led a team of)\b", re.I)
_COMMON = {
    "developed", "built", "designed", "implemented", "created", "led", "managed", "improved", "worked", "used",
    "wrote", "tested", "deployed", "collaborated", "analyzed", "analysed", "delivered", "organized", "organised",
    "contributed", "responsible", "the", "a", "an", "this", "using", "with", "and", "for", "in", "on", "as", "my",
    "i", "project", "projects", "team", "student", "application", "app", "web", "system", "data", "api", "apis",
    "engineered", "automated", "optimized", "optimised", "enhanced", "streamlined", "applied", "maintained",
    "participated", "completed", "gained", "learned", "learnt", "experience", "skills", "skilled", "proficient",
    "motivated", "passionate", "aspiring", "detail-oriented", "computer", "science", "engineering", "technology",
}


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def new_claims(suggestion: str, facts_text: str) -> list[dict]:
    """Statements in ``suggestion`` that ``facts_text`` does not support."""
    facts = _norm(facts_text)
    facts_digits = re.sub(r"\D", " ", facts)
    claims: list[dict] = []
    seen: set[str] = set()

    def add(kind: str, value: str) -> None:
        key = f"{kind}:{value.lower()}"
        if key not in seen:
            seen.add(key)
            claims.append({"kind": kind, "text": value})

    for m in _NUMBER.finditer(suggestion):
        digits = re.sub(r"\D", "", m.group(0))
        if digits and f" {digits} " not in f" {facts_digits} " and digits not in facts:
            add("number", m.group(0).strip())
    fact_skills = {s.lower() for s in vocab.find_skills(facts_text)}
    for s in vocab.find_skills(suggestion):
        if s.lower() not in fact_skills and s.lower() not in facts:
            add("skill", s)
    for m in _URL.finditer(suggestion):
        if m.group(0).lower().rstrip(".,)") not in facts:
            add("link", m.group(0))
    for m in _AWARD.finditer(suggestion):
        if m.group(0).lower() not in facts:
            add("achievement", m.group(0))
    sentences = re.split(r"(?<=[.!?])\s+|\n", suggestion)
    for sentence in sentences:
        for i, m in enumerate(_PROPER.finditer(sentence)):
            phrase = m.group(0).strip(" .-")
            words = phrase.split()
            if m.start() == 0 and len(words) == 1:
                continue  # sentence-initial capital
            if i == 0 and m.start() == 0:
                words = words[1:]
                phrase = " ".join(words)
            if not phrase or all(w.lower().strip(".") in _COMMON for w in words):
                continue
            if vocab.is_known(phrase) or phrase.lower() in facts:
                continue
            if all(w.lower().strip(".") in facts for w in words):
                continue
            add("name", phrase)
    return claims[:20]


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------
def _printable(item: dict) -> bool:
    return not (item.get("source") == "ai_suggestion" and not item.get("confirmed"))


def render_text(sections: list[dict]) -> str:
    """Plain text (used by the ATS analyzer); unconfirmed AI items are left out."""
    lines: list[str] = []
    for sec in sections:
        if not sec.get("visible", True):
            continue
        items = [i for i in sec.get("items", []) if _printable(i)]
        texts = [" | ".join(v for v in i["fields"].values() if v) for i in items]
        texts = [t for t in texts if t.strip()]
        if not texts:
            continue
        lines.append(sec.get("title") or sec["key"])
        if sec["key"] == "skills":
            lines.append(", ".join(texts))
        else:
            lines.extend(f"- {t}" for t in texts)
        lines.append("")
    return "\n".join(lines).strip()


def section_texts(sections: list[dict]) -> dict[str, str]:
    out = {}
    for sec in sections:
        if sec.get("visible", True):
            out[sec["key"]] = "\n".join(
                " ".join(v for v in i["fields"].values() if v) for i in sec.get("items", []) if _printable(i)
            )
    return out


_STYLES = {
    "classic": {"accent": (25, 55, 110), "name": 20, "body": 10, "upper": True, "rule": True},
    "modern": {"accent": (15, 118, 110), "name": 22, "body": 10, "upper": False, "rule": False},
    "compact": {"accent": (55, 55, 55), "name": 16, "body": 9, "upper": True, "rule": True},
}


def indic_font_available() -> bool:
    return FONT_DEVANAGARI.is_file() and FONT_DEVANAGARI_BOLD.is_file()


def render_pdf(sections: list[dict], template: str, generated_on: date) -> bytes:
    try:
        from fpdf import FPDF
        from fpdf.enums import WrapMode, XPos, YPos
    except Exception as exc:  # pragma: no cover
        raise ResumeError("PDF library unavailable") from exc
    if not FONT_REGULAR.is_file() or not FONT_BOLD.is_file():
        raise ResumeError("Résumé fonts are missing")
    style = _STYLES.get(template, _STYLES["classic"])
    personal = next((s for s in sections if s["key"] == "personal"), None)
    p = (personal["items"][0]["fields"] if personal and personal["items"] else {})
    try:
        pdf = FPDF(format="A4", unit="mm")
        pdf.set_title(f"Résumé - {p.get('name') or 'Student'}")
        pdf.set_creator("CampusAI")
        pdf.set_margins(16, 14, 16)
        pdf.set_auto_page_break(auto=True, margin=14)
        pdf.add_font("DejaVu", "", str(FONT_REGULAR))
        pdf.add_font("DejaVu", "B", str(FONT_BOLD))
        if indic_font_available():
            pdf.add_font("NotoDeva", "", str(FONT_DEVANAGARI))
            pdf.add_font("NotoDeva", "B", str(FONT_DEVANAGARI_BOLD))
            pdf.set_fallback_fonts(["NotoDeva"])
            try:
                pdf.set_text_shaping(True)
            except Exception:  # noqa: BLE001 - shaping engine (uharfbuzz) not installed
                log.info("résumé PDF: text shaping unavailable; Indic conjuncts may render unshaped")
        pdf.add_page()
        width = pdf.epw
        body = style["body"]

        def para(text: str, size: float = body, bold: bool = False, color=(30, 30, 30), gap: float = 0.5):
            if not text:
                return
            pdf.set_font("DejaVu", "B" if bold else "", size)
            pdf.set_text_color(*color)
            pdf.multi_cell(width, size * 0.48, text, wrapmode=WrapMode.CHAR, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(gap)

        def heading(text: str):
            pdf.ln(2.2)
            pdf.set_font("DejaVu", "B", body + 1.5)
            pdf.set_text_color(*style["accent"])
            pdf.cell(width, 6, text.upper() if style["upper"] else text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            if style["rule"]:
                y = pdf.get_y()
                pdf.set_draw_color(*style["accent"])
                pdf.set_line_width(0.3)
                pdf.line(pdf.l_margin, y, pdf.l_margin + width, y)
            pdf.ln(1.5)

        para(p.get("name") or "", style["name"], bold=True, color=(15, 15, 15))
        para(p.get("headline") or "", body + 1, color=(60, 60, 60))
        para(" · ".join(x for x in [p.get("email"), p.get("phone"), p.get("location")] if x), body - 0.5, color=(60, 60, 60))
        for sec in sections:
            if sec["key"] == "personal" or not sec.get("visible", True):
                continue
            items = [i for i in sec.get("items", []) if _printable(i) and any(v for v in i["fields"].values())]
            if not items:
                continue
            heading(sec.get("title") or SECTION_SPECS[sec["key"]][0])
            f = lambda i, k: i["fields"].get(k) or ""  # noqa: E731
            if sec["key"] == "summary":
                for i in items:
                    para(f(i, "text"))
            elif sec["key"] == "skills":
                para(", ".join(f(i, "name") for i in items))
            elif sec["key"] == "links":
                for i in items:
                    para(f"{f(i, 'label')}: {f(i, 'url')}" if f(i, "label") else f(i, "url"), body - 0.5, color=(40, 80, 160), gap=0.2)
            else:
                for i in items:
                    if sec["key"] == "education":
                        title, sub, desc = f(i, "institution"), " · ".join(x for x in [f(i, "program"), f(i, "period")] if x), f(i, "details")
                    elif sec["key"] == "projects":
                        title, sub, desc = f(i, "title"), f(i, "technologies"), f(i, "description")
                    elif sec["key"] == "experience":
                        title = " - ".join(x for x in [f(i, "role"), f(i, "organization")] if x)
                        sub, desc = f(i, "period"), f(i, "description")
                    elif sec["key"] == "certifications":
                        title, sub, desc = f(i, "name"), " · ".join(x for x in [f(i, "issuer"), f(i, "year")] if x), ""
                    else:
                        title, sub, desc = f(i, "title"), "", f(i, "description")
                    para(title, body + 0.5, bold=True, gap=0.1)
                    para(sub, body - 1, color=(90, 90, 90), gap=0.1)
                    para(desc, body - 0.5, gap=0.2)
                    if sec["key"] == "projects" and f(i, "link"):
                        para(f(i, "link"), body - 1.5, color=(40, 80, 160), gap=0.2)
                    pdf.ln(0.8)
        pdf.ln(3)
        para(f"Generated with CampusAI on {generated_on.isoformat()}.", 7, color=(130, 130, 130))
        out = bytes(pdf.output())
    except ResumeError:
        raise
    except Exception as exc:
        log.exception("career résumé PDF rendering failed")
        raise ResumeError("Could not render the résumé") from exc
    if not out.startswith(b"%PDF-"):
        raise ResumeError("Renderer produced no PDF")
    return out
