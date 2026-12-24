"""CA-08 claim-to-source verification for AI mentor answers (R22).

Deterministic, offline checks that run after generation, on the passages the
backend actually sent to the model. A citation is shown to the student only if
at least one claim that uses it passes ALL of these checks against that passage:

* the passage was really sent (fabricated ids are dropped earlier);
* coverage - most of the claim's content words / figures occur in one sentence
  of the passage (keyword overlap alone is NOT enough, see the next checks);
* every figure in the claim (numbers, number words, percentages, money, dates,
  deadlines, times) occurs in that passage sentence;
* month / weekday names in the claim occur in that passage sentence;
* polarity - a negation ("not", "never", "without", ...) or an antonym
  (mandatory/optional, allowed/prohibited, ...) is not flipped;
* scope - an exclusive word ("only", "solely", "exclusively") in the claim also occurs
  in that passage sentence. This is the ONLY scope check: an added qualifier without
  such a word ("Final-year students need 75%") is not detected.

Claims are checked one by one (sentences / bullet lines). A cited claim that
fails is reported as unverified and its marker is removed (by position, so a
marker on the next line or after extra spaces is removed too). Uncited sentences
with figures that occur in no passage are reported too. Passages from different
documents whose near-identical sentences differ in figures or negation are flagged
as conflicting; antonym contradictions (mandatory vs optional) are NOT flagged.

Known limits: a true paraphrase may be marked unverified (e.g. "no less than 75%" reads
as a negation flip); an uncited rule without a figure or date is not checked.

These are heuristics: they reduce, and make visible, unsupported statements;
they cannot prove an answer faithful and they do not eliminate hallucinations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_CITE = re.compile(r"\[\s*(S\d{1,2})\s*\]", re.I)
_MARKERS_ONLY = re.compile(r"^(?:\[\s*S\d{1,2}\s*\]\s*[.,;:]?\s*)+$", re.I)
_LIST_MARK = re.compile(r"^\s*(?:[-*•▪◦]|\d{1,2}[.)]|[a-z][.)])\s+", re.I)
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)?|\d+(?:[.,]\d+)*", re.I)

_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
    "once": 1, "twice": 2, "single": 1, "double": 2, "half": 0.5,
}
_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov",
           "dec"}
_MONTH_CANON = {"jan": "january", "feb": "february", "mar": "march", "apr": "april", "jun": "june",
                "jul": "july", "aug": "august", "sep": "september", "sept": "september", "oct": "october",
                "nov": "november", "dec": "december"}
_WEEKDAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
_NEGATIONS = {"not", "no", "never", "cannot", "can't", "won't", "isn't", "aren't", "don't", "doesn't", "didn't",
              "shouldn't", "mustn't", "without", "none", "nor", "neither", "nothing", "unable", "except"}
# (word, antonym) pairs: a claim using one side against a passage using only the other is a mismatch.
_ANTONYMS = [
    ({"mandatory", "compulsory", "required", "must"}, {"optional", "voluntary"}),
    ({"allowed", "permitted", "may", "can"}, {"prohibited", "forbidden", "banned", "barred", "disallowed"}),
    ({"eligible"}, {"ineligible"}),
    ({"open", "opens"}, {"closed", "closes"}),
    ({"before", "earlier"}, {"after", "later"}),
    ({"minimum", "least"}, {"maximum", "most"}),
    ({"increase", "increased", "higher", "more"}, {"decrease", "decreased", "lower", "fewer", "less"}),
    ({"paid"}, {"unpaid", "free"}),
    ({"online", "remote"}, {"offline", "onsite", "in-person"}),
]
# Exclusive scope words ("Only final-year students ...") narrow a rule; a claim using one is not
# supported by a sentence that has none (audit finding 2026-12-01). Other scope changes (an
# added qualifier without such a word, "all" vs "most", ...) are NOT detected.
_RESTRICTORS = {"only", "solely", "exclusively", "sole"}
_UNIT_TOKENS = {"lpa", "ctc", "inr", "rs", "usd", "pm", "am", "gpa", "cgpa", "sgpa", "kb", "mb", "gb"}
# Words that carry no factual content for support checks (incl. meta words about sources).
_STOP = frozenset("""
a an the and or but if then than that this these those there their them they it its it's of to in on at by for
from with as is are was were be been being has have had do does did will would shall should can could may might
must you your yours we our us i me my he she his her who whom which what when where why how all any each every
some such more most other into over under about above after again also because before below between both during
further here itself just only same so too very while until up down out off just also per via etc
according document documents handbook guide guidelines policy policies institute institute's college college's
approved states stated says said mentions mentioned lists listed notes noted source sources passage passages
student students your you're you'll you've please note next step steps general guidance tip tips
""".split())


def _canon(tok: str) -> str:
    t = tok.lower()
    if t.endswith("'s"):
        t = t[:-2]
    return _MONTH_CANON.get(t, t)


def _norm_number(raw: str) -> str:
    n = raw.replace(",", "")
    try:
        v = float(n)
    except ValueError:
        return n
    return str(int(v)) if v == int(v) else str(v)


def figures(text: str) -> set[str]:
    """Normalised numbers in ``text`` (digits and number words)."""
    out: set[str] = set()
    for tok in _TOKEN.findall(text.lower()):
        if tok[0].isdigit():
            out.add(_norm_number(tok))
        elif tok in _NUMBER_WORDS:
            v = _NUMBER_WORDS[tok]
            out.add(str(int(v)) if v == int(v) else str(v))
    return out


def _calendar(tokens: list[str]) -> set[str]:
    return {t for t in tokens if t in _MONTHS or t in _WEEKDAYS or t in _MONTH_CANON.values()}


def _tokens(text: str) -> list[str]:
    return [_canon(t) for t in _TOKEN.findall(text)]


def content_terms(text: str) -> set[str]:
    """Content words (3+ letters, not stop words), unit tokens and normalised figures."""
    terms: set[str] = set()
    for t in _tokens(text):
        if t[0].isdigit():
            terms.add(_norm_number(t))
        elif t in _NUMBER_WORDS:
            continue  # counted through figures()
        elif t in _UNIT_TOKENS or (len(t) >= 3 and t not in _STOP):
            terms.add(_stem(t))
    return terms | figures(text)


def _stem(w: str) -> str:
    """Plural-only folding (drives -> drive, pages -> page); deliberately conservative."""
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _negated(tokens: list[str]) -> bool:
    return any(t in _NEGATIONS for t in tokens)


def split_claim_spans(answer: str) -> list[tuple[str, int, int]]:
    """Sentences / bullet lines of an answer with their (start, end) offsets in ``answer``.

    The claim text is normalised (list marker stripped, a marker-only fragment such as a
    "[S1]" on the next line or after extra spaces joined to the sentence before with one
    space), so it may differ from ``answer[start:end]``; the offsets always point at the
    original text. Citation markers are therefore removed by position, never by text match.
    """
    out: list[tuple[str, int, int]] = []
    pos = 0
    for line in answer.splitlines(keepends=True):
        base, pos = pos, pos + len(line)
        body = line.rstrip("\r\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")
        lm = _LIST_MARK.match(body)
        seg_start = lm.end() if lm else 0
        for sm in [*_SPLIT.finditer(body, seg_start), None]:
            seg_end = sm.start() if sm else len(body)
            raw = body[seg_start:seg_end]
            s = raw.strip()
            if s:
                a = base + seg_start + (len(raw) - len(raw.lstrip()))
                b = a + len(s)
                if out and _MARKERS_ONLY.match(s):
                    # "... drives. [S1]" - the marker belongs to the sentence before
                    out[-1] = (f"{out[-1][0]} {s}", out[-1][1], b)
                else:
                    out.append((s, a, b))
            if sm:
                seg_start = sm.end()
    return out


def split_claims(answer: str) -> list[str]:
    """Sentences / bullet lines of an answer (list markers stripped)."""
    return [c for c, _, _ in split_claim_spans(answer)]


def passage_sentences(text: str) -> list[str]:
    return split_claims(text) or [text]


@dataclass
class Check:
    ok: bool
    coverage: float
    matched: int
    reasons: list[str] = field(default_factory=list)
    sentence: str = ""


def check_claim(claim: str, passage_text: str) -> Check:
    """Does ``passage_text`` support ``claim``? Coverage is necessary but never sufficient."""
    body = _CITE.sub("", claim)
    terms = content_terms(body)
    if not terms:
        return Check(False, 0.0, 0, ["no_factual_content"])
    best: Check | None = None
    claim_tokens = _tokens(body)
    claim_figs = figures(body)
    claim_cal = _calendar(claim_tokens)
    claim_words = set(claim_tokens)
    sents = passage_sentences(passage_text)
    # Also try adjacent sentence pairs (a fact can span a sentence boundary).
    windows = sents + [f"{a} {b}" for a, b in zip(sents, sents[1:])]
    for sent in windows:
        sterms = content_terms(sent)
        matched = len(terms & sterms)
        coverage = matched / len(terms)
        reasons: list[str] = []
        stoks = _tokens(sent)
        if claim_figs - figures(sent):
            reasons.append("number_mismatch")
        if claim_cal - _calendar(stoks):
            reasons.append("date_mismatch")
        if _negated(claim_tokens) != _negated(stoks):
            reasons.append("negation_mismatch")
        swords = set(stoks)
        for side_a, side_b in _ANTONYMS:
            if (claim_words & side_a and swords & side_b and not swords & side_a) or \
               (claim_words & side_b and swords & side_a and not swords & side_b):
                reasons.append("antonym_mismatch")
                break
        if claim_words & _RESTRICTORS and not swords & _RESTRICTORS:
            reasons.append("scope_mismatch")
        if coverage < 0.5 or matched < 2:
            reasons.append("low_coverage")
        cand = Check(not reasons, coverage, matched, reasons, sent)
        if best is None or (cand.ok, cand.coverage, cand.matched) > (best.ok, best.coverage, best.matched):
            best = cand
    assert best is not None
    return best


def is_factual(claim: str) -> bool:
    """A sentence worth verifying: it states a figure, a date/deadline, or a rule."""
    body = _CITE.sub("", claim)
    toks = _tokens(body)
    if _calendar(toks):
        return True
    rule_words = {"must", "required", "mandatory", "compulsory", "eligible", "ineligible", "deadline", "due",
                  "fee", "fees", "salary", "package", "stipend", "minimum", "maximum", "prohibited", "allowed",
                  "permitted", "attendance", "cgpa", "gpa", "percent", "percentage"}
    return bool(set(toks) & rule_words) or bool(figures(body))


_INSTITUTE_FACT = re.compile(
    r"%|\bpercent(?:age)?\b|₹|\brs\.?\s*\d|\binr\b|\blpa\b|\bfees?\b|\bcgpa\b|\bgpa\b|\battendance\b"
    r"|\bdeadline\b|\bdue\b|\bcloses?\b|\blast date\b|\bstipend\b|\bsalary\b|\bpackage\b|\bbacklogs?\b",
    re.I,
)


def institute_fact(claim: str) -> bool:
    """Figures of the kind an institute document states (fees, %, dates, deadlines, CGPA ...)."""
    body = _CITE.sub("", claim)
    return bool(_INSTITUTE_FACT.search(body) or _calendar(_tokens(body)))


def conflicts(passages: list[dict]) -> list[tuple[str, str]]:
    """Pairs of passage refs (from DIFFERENT documents) whose near-identical statements disagree
    on figures or polarity - e.g. an old and a new version of the same rule.

    Both sentences must share at least 70 % of their non-figure content words (and 4+ words),
    so two passages that merely talk about the same topic (live finding 2026-12-01: two
    chunks of one guide, "three projects" vs "fifteen minute review") are not a conflict.
    """
    found: list[tuple[str, str]] = []
    for i, a in enumerate(passages):
        for b in passages[i + 1:]:
            if a.get("document_id") is not None and a.get("document_id") == b.get("document_id"):
                continue
            hit = False
            for sa in passage_sentences(a["text"]):
                fa = figures(sa)
                wa = content_terms(sa) - fa
                if len(wa) < 4:
                    continue
                for sb in passage_sentences(b["text"]):
                    wb = content_terms(sb) - figures(sb)
                    shared = wa & wb
                    if len(shared) < 4 or len(shared) / max(len(wa), len(wb)) < 0.7:
                        continue
                    fb = figures(sb)
                    if (fa and fb and fa != fb) or _negated(_tokens(sa)) != _negated(_tokens(sb)):
                        hit = True
                        break
                if hit:
                    break
            if hit:
                found.append((a["ref"], b["ref"]))
    return found
