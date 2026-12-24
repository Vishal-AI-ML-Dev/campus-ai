"""CA-08 ATS analysis (method ats-1): deterministic, explainable résumé vs job
description matching. The same input always gives the same result.

The score is CampusAI's own estimate of how well the résumé text covers the job
description. It is NOT the score any employer's applicant-tracking system uses
and it does not predict selection. Optional AI advice is stored separately and
labelled; it never changes the score or the résumé.
"""

from __future__ import annotations

import re
from collections import Counter

from app.services import career_skills as vocab

ATS_METHOD = "ats-1"
WEIGHTS = {"required_skills": 40, "keywords": 15, "projects": 15, "experience": 10, "education": 10, "structure": 10}

METHODOLOGY = {
    "version": ATS_METHOD,
    "summary": "CampusAI compares the words in your résumé with the job description. The same résumé and job "
               "description always give the same result.",
    "dimensions": [
        {"key": "required_skills", "weight": 40, "how": "Share of the skills named in the job description that "
         "appear in your résumé. Skills on lines with 'required', 'must' or 'mandatory' count twice."},
        {"key": "keywords", "weight": 15, "how": "Share of the job description's other repeated key terms found in "
         "your résumé."},
        {"key": "projects", "weight": 15, "how": "Share of the job's skills that your Projects section demonstrates."},
        {"key": "experience", "weight": 10, "how": "If the job asks for experience or internships: whether your "
         "Experience section exists and uses the job's skills. Full marks when the job does not ask for it."},
        {"key": "education", "weight": 10, "how": "Whether degree terms in the job description (e.g. B.Tech, "
         "Computer Science) appear in your résumé. Full marks when the job names none."},
        {"key": "structure", "weight": 10, "how": "Contact details, summary, education, skills and projects "
         "sections present; length between 150 and 1200 words."},
    ],
    "limits": [
        "This is not the score used by any employer's applicant-tracking system and does not predict selection.",
        "Matching is by words and known skill names; synonyms it does not know can be missed.",
        "Add a missing skill to your résumé only if you genuinely have it.",
    ],
}

_STOP = set(
    """a an the and or of to in on for with by at from as is are be this that these those will you your we our
    their they it its who what which when where how all any can may must should would could has have had not but
    if than then also such other more most into about over under per via using use used work working role job
    candidate candidates team company years year experience ability strong good excellent knowledge skills skill
    required requirements preferred plus including include etc responsibilities responsible looking join apply
    opportunity position must-have nice-to-have well across within based new help ensure develop development
    understanding familiarity familiar hands-on hands on minimum least one two three""".split()
)
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]{2,}")
_REQUIRED_LINE = re.compile(r"\b(required|requirements|must|mandatory|essential|minimum qualifications?)\b", re.I)
_EXPERIENCE = re.compile(r"\b(\d+\+?\s*years?|experience|internship|intern)\b", re.I)
_EDUCATION_TERMS = (
    "b.tech", "btech", "b.e.", "b.e", "be/b.tech", "m.tech", "mtech", "b.sc", "bsc", "m.sc", "msc", "bca", "mca",
    "mba", "bachelor", "bachelor's", "master", "master's", "degree", "computer science", "information technology",
    "electronics", "engineering graduate", "phd", "diploma",
)
_SECTION_HINTS = {
    "summary": ("summary", "objective", "profile", "about"),
    "education": ("education", "academic", "b.tech", "degree", "university", "college", "institute"),
    "skills": ("skills", "technical skills", "technologies"),
    "projects": ("projects", "project"),
    "experience": ("experience", "internship", "internships", "work history", "employment"),
}


def _terms(text: str) -> Counter:
    words = [w.lower().strip(".-") for w in _WORD.findall(text)]
    words = [w for w in words if w not in _STOP and not w.isdigit() and len(w) > 2]
    bigrams = [f"{a} {b}" for a, b in zip(words, words[1:])]
    return Counter(words) + Counter(b for b in bigrams if b.split()[0] != b.split()[1])


def jd_skills(jd: str) -> tuple[list[str], list[str]]:
    """(required, preferred) known skills named in the job description."""
    required: list[str] = []
    preferred: list[str] = []
    lines = [line for line in re.split(r"[\n\r]+|(?<=[.;])\s+", jd) if line.strip()]
    has_required_marker = any(_REQUIRED_LINE.search(line) for line in lines)
    for line in lines:
        bucket = required if (not has_required_marker or _REQUIRED_LINE.search(line)) else preferred
        for s in vocab.find_skills(line):
            if s not in required and s not in bucket:
                bucket.append(s)
    preferred = [s for s in preferred if s not in required]
    return required, preferred


def jd_keywords(jd: str, skills: list[str], limit: int = 15) -> list[str]:
    skill_words = {w.lower() for s in skills for w in re.split(r"\W+", s) if w}
    counts = _terms(jd)
    out = []
    for term, n in counts.most_common():
        if n < 2:
            break
        if term in skill_words or any(vocab.mentions(term, s) for s in skills):
            continue
        if any(term in o or o in term for o in out):
            continue
        out.append(term)
        if len(out) >= limit:
            break
    return out


def _has(text: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase.lower()) + r"(?![a-z0-9])", text.lower()) is not None


def _guess_sections(text: str) -> dict[str, str]:
    """Split pasted résumé text into rough sections by heading lines."""
    current, out = "other", {"other": []}
    for line in text.splitlines():
        stripped = line.strip().rstrip(":").lower()
        hit = next((k for k, hints in _SECTION_HINTS.items() if stripped in hints), None)
        if hit and len(stripped) < 40:
            current = hit
            out.setdefault(current, [])
            continue
        out.setdefault(current, []).append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def analyze(resume_text: str, job_description: str, sections: dict[str, str] | None = None) -> dict:
    resume_text = resume_text or ""
    sections = sections if sections is not None else _guess_sections(resume_text)
    required, preferred = jd_skills(job_description)
    all_skills = required + preferred
    matched = [s for s in all_skills if vocab.mentions(resume_text, s)]
    missing_required = [s for s in required if s not in matched]
    missing_preferred = [s for s in preferred if s not in matched]
    dims: dict[str, dict] = {}

    total_w = 2 * len(required) + len(preferred)
    got_w = 2 * sum(1 for s in required if s in matched) + sum(1 for s in preferred if s in matched)
    dims["required_skills"] = {
        "score": round(got_w / total_w * 100) if total_w else 100,
        "detail": (f"{len(matched)} of {len(all_skills)} skills from the job description found." if all_skills
                   else "The job description names no skills CampusAI recognises; full marks given."),
    }
    keywords = jd_keywords(job_description, all_skills)
    found_kw = [k for k in keywords if _has(resume_text, k)]
    dims["keywords"] = {
        "score": round(len(found_kw) / len(keywords) * 100) if keywords else 100,
        "detail": f"{len(found_kw)} of {len(keywords)} repeated key terms found." if keywords
        else "No repeated key terms found in the job description; full marks given.",
    }
    proj_text = sections.get("projects", "")
    proj_hits = [s for s in all_skills if vocab.mentions(proj_text, s)]
    dims["projects"] = {
        "score": round(len(proj_hits) / len(all_skills) * 100) if all_skills and proj_text.strip() else (0 if all_skills else 100),
        "detail": ("No Projects section found." if not proj_text.strip() else
                   f"Your projects demonstrate {len(proj_hits)} of {len(all_skills)} job skills."),
    }
    exp_text = sections.get("experience", "")
    if _EXPERIENCE.search(job_description):
        exp_hits = [s for s in all_skills if vocab.mentions(exp_text, s)]
        if not exp_text.strip():
            score, detail = 0, "The job mentions experience or internships; no Experience section found."
        else:
            share = len(exp_hits) / len(all_skills) if all_skills else 1
            score, detail = round(40 + 60 * share), f"Experience section present; it uses {len(exp_hits)} job skills."
        dims["experience"] = {"score": score, "detail": detail}
    else:
        dims["experience"] = {"score": 100, "detail": "The job description does not ask for experience; full marks given."}
    edu_terms = [t for t in _EDUCATION_TERMS if _has(job_description, t)]
    if edu_terms:
        hit = [t for t in edu_terms if _has(resume_text, t)]
        dims["education"] = {"score": round(len(hit) / len(edu_terms) * 100),
                             "detail": f"Education terms in the job: {', '.join(edu_terms)}; found in résumé: {', '.join(hit) or 'none'}."}
    else:
        dims["education"] = {"score": 100, "detail": "The job description names no specific degree; full marks given."}
    checks = {
        "contact": bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", resume_text)) or bool(re.search(r"\+?\d[\d\s-]{8,}", resume_text)),
        "summary": bool(sections.get("summary", "").strip()),
        "education": bool(sections.get("education", "").strip()),
        "skills": bool(sections.get("skills", "").strip()),
        "projects": bool(proj_text.strip()),
    }
    words = len(re.findall(r"\w+", resume_text))
    checks["length"] = 150 <= words <= 1200
    dims["structure"] = {"score": round(sum(checks.values()) / len(checks) * 100),
                         "detail": f"{sum(checks.values())} of {len(checks)} structure checks passed ({words} words).",
                         "checks": checks}
    score = round(sum(WEIGHTS[k] * dims[k]["score"] / 100 for k in WEIGHTS))
    recs: list[str] = []
    if missing_required:
        recs.append("If you genuinely have these skills, show them in your skills and projects: " + ", ".join(missing_required[:8]) + ".")
    if missing_preferred:
        recs.append("Nice-to-have skills you could learn (or show, if you already have them): " + ", ".join(missing_preferred[:8]) + ".")
    missing_kw = [k for k in keywords if k not in found_kw]
    if missing_kw:
        recs.append("Terms the job repeats that your résumé does not use (only if accurate): " + ", ".join(missing_kw[:8]) + ".")
    if not proj_text.strip():
        recs.append("Add a Projects section describing what you built and the technologies used.")
    elif all_skills and len(proj_hits) < len(all_skills) / 2:
        recs.append("Mention in your project descriptions which of the job's technologies you actually used.")
    for k, ok in checks.items():
        if not ok:
            recs.append({"contact": "Add an e-mail address or phone number.", "summary": "Add a short career summary.",
                         "education": "Add your education.", "skills": "Add a skills section.",
                         "projects": "", "length": "Keep the résumé between 150 and 1200 words."}[k])
    recs = [r for r in recs if r]
    return {
        "method_version": ATS_METHOD,
        "score": score,
        "score_label": "CampusAI match estimate (not an employer ATS score)",
        "dimensions": [{"key": k, "weight": WEIGHTS[k], **dims[k]} for k in WEIGHTS],
        "matched_skills": matched,
        "missing_required_skills": missing_required,
        "missing_preferred_skills": missing_preferred,
        "keywords": {"found": found_kw, "missing": missing_kw},
        "project_relevance": proj_hits,
        "recommendations": recs,
        "methodology": METHODOLOGY,
    }
