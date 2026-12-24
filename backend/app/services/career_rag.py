"""CA-08 knowledge documents, ingestion jobs and grounded (RAG) mentor answers.

Ingestion (D5): upload -> validate -> extract + clean + chunk (synchronous,
bounded) -> chunks stored -> status ``uploaded`` -> background job (Redis/RQ when
configured, else in-process) -> ``processing`` -> worker embeds + indexes in
Qdrant -> ``indexed`` | ``failed``. A job carries the document's
``processing_version``; a stale or duplicate job is a no-op (compare-and-set).

Retrieval (D4/D8): the tenant is ALWAYS ``user.tenant_id`` from the session. The
worker returns only ids + scores; the backend loads chunk text from its own,
tenant-filtered tables and keeps a hit only when the document still exists, is
``indexed`` and the hit's processing version is the current one - so a citation
can only ever point at a stored, current document of the caller's institute.

Answers (D8, module F): passages are neutralised (instruction-like lines
redacted) and wrapped as data; the model must cite [S#]; the backend keeps only
citations to passages it sent, labels grounding, and runs deterministic
post-generation checks (guarantees, unsupported figures, unverified personal
skill claims).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

import career_client
import jobs
import storage
from app.core.config import settings
from app.core.db import SessionLocal, set_current_tenant
from app.models import CareerKnowledgeChunk, CareerKnowledgeDocument, User
from app.routers.audit import record_audit
from app.services import career_documents as docs
from app.services import career_skills as vocab
from app.services import career_verify as verify

logger = logging.getLogger("campus_ai.career_rag")

STATUSES = ("uploaded", "processing", "indexed", "failed")
STUCK_AFTER = timedelta(minutes=15)
MAX_CONTEXT_CHARS = 7000
SNIPPET_CHARS = 320


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------
# Documents
# --------------------------------------------------------------------------
def get_document(db: Session, tenant_id: int, document_id: int) -> CareerKnowledgeDocument | None:
    return db.scalar(
        select(CareerKnowledgeDocument).where(
            CareerKnowledgeDocument.id == document_id, CareerKnowledgeDocument.tenant_id == tenant_id
        )
    )


def create_document(
    db: Session, actor: User, *, filename: str, data: bytes, title: str, category: str, description: str | None
) -> tuple[CareerKnowledgeDocument, bool]:
    """Validate + extract + chunk and store. Returns (document, needs_indexing).

    Raises ``docs.DocumentRejected`` for files that are refused before a row is
    written (wrong type, too large, empty). Extraction failures of an accepted
    file type are recorded as a ``failed`` document so the failure is visible.
    """
    if category not in docs.CATEGORIES:
        raise docs.DocumentRejected("Unknown document category.")
    ext = docs.validate(filename, data, settings.CAREER_KNOWLEDGE_MAX_BYTES)
    digest = docs.sha256(data)
    existing = db.scalar(
        select(CareerKnowledgeDocument).where(
            CareerKnowledgeDocument.tenant_id == actor.tenant_id, CareerKnowledgeDocument.sha256 == digest
        )
    )
    if existing is not None and not (existing.status == "failed" and existing.chunk_count == 0):
        raise FileExistsError(existing.id)
    safe_name = storage.sanitize_filename(filename)[:255]
    doc = existing or CareerKnowledgeDocument(tenant_id=actor.tenant_id, sha256=digest)
    doc.title = title
    doc.category = category
    doc.description = description
    doc.filename = safe_name
    doc.file_type = ext
    doc.size_bytes = len(data)
    doc.uploaded_by_id = actor.id
    doc.error_message = None
    doc.attempts = 0
    try:
        extracted = docs.extract(
            ext, data, max_pages=settings.CAREER_KNOWLEDGE_MAX_PAGES, max_chars=settings.CAREER_KNOWLEDGE_MAX_CHARS
        )
        chunks = docs.chunk_segments(extracted.segments, size=settings.CAREER_CHUNK_SIZE, overlap=settings.CAREER_CHUNK_OVERLAP)
        if not chunks:
            raise docs.DocumentRejected("No usable text passages were found in the document.")
    except docs.DocumentRejected as exc:
        doc.status = "failed"
        doc.error_message = f"Extraction failed: {exc}"[:500]
        doc.chunk_count = 0
        doc.page_count = None
        doc.char_count = None
        if doc.id is None:
            db.add(doc)
        db.flush()
        record_audit(db, actor, "career.knowledge.upload_failed", f"Knowledge document '{title}' could not be extracted",
                     "career_knowledge_document", doc.id)
        db.commit()
        return doc, False
    doc.status = "uploaded"
    doc.page_count = extracted.page_count
    doc.char_count = extracted.char_count
    doc.chunk_count = len(chunks)
    doc.processing_version = (doc.processing_version or 0) + 1
    if doc.id is None:
        db.add(doc)
    db.flush()
    db.query(CareerKnowledgeChunk).filter(
        CareerKnowledgeChunk.tenant_id == actor.tenant_id, CareerKnowledgeChunk.document_id == doc.id
    ).delete(synchronize_session=False)
    db.add_all([
        CareerKnowledgeChunk(tenant_id=actor.tenant_id, document_id=doc.id, chunk_index=c.index, page=c.page,
                             section=c.section, text=c.text, content_hash=c.content_hash)
        for c in chunks
    ])
    if storage.storage_enabled():
        path = storage.build_object_path(tenant_id=actor.tenant_id, kind="career_kb", user_id=actor.id, filename=safe_name)
        try:
            storage.upload_object(path, data, _content_type(ext))
            doc.storage_path = path
        except storage.StorageError:
            logger.warning("career kb: original file not stored (storage error); chunks kept")
    record_audit(db, actor, "career.knowledge.upload", f"Uploaded knowledge document '{title}' ({ext}, {len(chunks)} passages)",
                 "career_knowledge_document", doc.id)
    db.commit()
    db.refresh(doc)
    return doc, True


def _content_type(ext: str) -> str:
    return {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "md": "text/markdown",
    }.get(ext, "text/plain")


def enqueue_index(background_tasks, doc: CareerKnowledgeDocument) -> None:
    jobs.enqueue(background_tasks, index_document_job, doc.id, doc.tenant_id, doc.processing_version)


def schedule_index(db: Session, doc: CareerKnowledgeDocument, background_tasks) -> None:
    """Queue (re)indexing. Bumps the version so older queued jobs become no-ops."""
    doc.processing_version = (doc.processing_version or 0) + 1
    doc.status = "uploaded"
    doc.error_message = None
    db.commit()
    enqueue_index(background_tasks, doc)


def can_retry(doc: CareerKnowledgeDocument) -> bool:
    if doc.chunk_count <= 0:
        return False
    if doc.status == "failed":
        return True
    if doc.status in ("uploaded", "processing"):
        return (now_utc() - (_aware(doc.updated_at) or now_utc())) > STUCK_AFTER
    return False


def index_document_job(document_id: int, tenant_id: int, processing_version: int) -> None:
    """Background job: embed + index one document version. Never raises."""
    db = SessionLocal()
    try:
        set_current_tenant(db, tenant_id)
        claimed = db.execute(
            update(CareerKnowledgeDocument)
            .where(
                CareerKnowledgeDocument.id == document_id,
                CareerKnowledgeDocument.tenant_id == tenant_id,
                CareerKnowledgeDocument.processing_version == processing_version,
                CareerKnowledgeDocument.status == "uploaded",
            )
            .values(status="processing", attempts=CareerKnowledgeDocument.attempts + 1, updated_at=now_utc())
        ).rowcount
        db.commit()
        if not claimed:
            return  # stale, duplicate or deleted: nothing to do
        doc = get_document(db, tenant_id, document_id)
        rows = list(db.scalars(
            select(CareerKnowledgeChunk)
            .where(CareerKnowledgeChunk.tenant_id == tenant_id, CareerKnowledgeChunk.document_id == document_id)
            .order_by(CareerKnowledgeChunk.chunk_index)
        ))
        payload = [
            {"chunk_id": c.id, "chunk_index": c.chunk_index, "page": c.page, "section": c.section,
             "title": doc.title, "category": doc.category, "text": c.text}
            for c in rows
        ]
        outcome: dict = {}
        error: str | None = None
        if not payload:
            error = "No passages to index."
        else:
            try:
                outcome = career_client.kb_index(tenant_id, document_id, processing_version, payload)
            except career_client.KnowledgeBaseUnavailable:
                error = "The knowledge base service is unavailable. Try again later."
        values: dict = {"updated_at": now_utc()}
        if error is None and int(outcome.get("indexed", -1)) == len(payload):
            values.update(status="indexed", indexed_at=now_utc(), error_message=None,
                          embed_model=str(outcome.get("embed_model") or "")[:120] or None,
                          embed_collection=str(outcome.get("collection") or "")[:160] or None)
        else:
            values.update(status="failed", error_message=(error or "Indexing did not complete.")[:500])
        db.execute(
            update(CareerKnowledgeDocument)
            .where(CareerKnowledgeDocument.id == document_id, CareerKnowledgeDocument.tenant_id == tenant_id,
                   CareerKnowledgeDocument.processing_version == processing_version)
            .values(**values)
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001 - a background job must never crash the app
        db.rollback()
        logger.warning("career kb index job failed: %s", type(exc).__name__)
        try:
            db.execute(
                update(CareerKnowledgeDocument)
                .where(CareerKnowledgeDocument.id == document_id, CareerKnowledgeDocument.tenant_id == tenant_id,
                       CareerKnowledgeDocument.processing_version == processing_version)
                .values(status="failed", error_message="Indexing failed unexpectedly.", updated_at=now_utc())
            )
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
    finally:
        db.close()


def delete_document(db: Session, actor: User, doc: CareerKnowledgeDocument) -> None:
    """Remove the vectors first (fail = nothing deleted), then file, chunks and row."""
    career_client.kb_delete(actor.tenant_id, doc.id)
    if doc.storage_path and storage.storage_enabled():
        try:
            storage.delete_object(doc.storage_path)
        except storage.StorageError:
            logger.warning("career kb: stored original could not be deleted")
    title = doc.title
    db.query(CareerKnowledgeChunk).filter(
        CareerKnowledgeChunk.tenant_id == actor.tenant_id, CareerKnowledgeChunk.document_id == doc.id
    ).delete(synchronize_session=False)
    db.delete(doc)
    record_audit(db, actor, "career.knowledge.delete", f"Deleted knowledge document '{title}'", "career_knowledge_document", doc.id)
    db.commit()


def status_counts(db: Session, tenant_id: int) -> dict[str, int]:
    rows = db.execute(
        select(CareerKnowledgeDocument.status, func.count())
        .where(CareerKnowledgeDocument.tenant_id == tenant_id)
        .group_by(CareerKnowledgeDocument.status)
    ).all()
    out = {s: 0 for s in STATUSES}
    out.update({s: int(n) for s, n in rows})
    return out


# --------------------------------------------------------------------------
# Retrieval
# --------------------------------------------------------------------------
_INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier|system|your)\b[^\n]*"
    r"|\b(you are now|act as|pretend to be|new instructions?|system prompt|developer message|jailbreak)\b[^\n]*"
    r"|\b(reveal|print|show|output|leak)\b[^\n]{0,40}\b(prompt|instructions|api[ _-]?keys?|secrets?|passwords?|tokens?)\b[^\n]*"
    r"|<\s*/?\s*(system|assistant|user)\s*>"
    r"|\b(other|another)\s+(institute|college|student)s?'?\s+(data|records|documents|answers)\b[^\n]*",
    re.I,
)


def neutralise(text: str) -> tuple[str, bool]:
    """Redact instruction-like lines in untrusted passage text."""
    cleaned, n = _INJECTION.subn("[instruction-like text removed]", text)
    cleaned = cleaned.replace("<<<DATA", "<<DATA").replace("DATA>>>", "DATA>>")
    return cleaned, n > 0


def retrieve(db: Session, user: User, query: str) -> tuple[list[dict], list[str]]:
    """Passages for ``query`` from the caller's institute only. Returns (passages, flags)."""
    flags: list[str] = []
    try:
        hits = career_client.kb_search(user.tenant_id, query, settings.CAREER_RAG_TOP_K, settings.CAREER_RAG_MIN_SCORE)
    except career_client.KnowledgeBaseUnavailable:
        return [], ["knowledge_base_unavailable"]
    hits = [h for h in hits if isinstance(h, dict) and isinstance(h.get("chunk_id"), int)
            and isinstance(h.get("score"), (int, float)) and h["score"] >= settings.CAREER_RAG_MIN_SCORE]
    if not hits:
        return [], ["no_relevant_passages"]
    ids = [h["chunk_id"] for h in hits]
    rows = db.execute(
        select(CareerKnowledgeChunk, CareerKnowledgeDocument)
        .join(CareerKnowledgeDocument, (CareerKnowledgeDocument.id == CareerKnowledgeChunk.document_id)
              & (CareerKnowledgeDocument.tenant_id == CareerKnowledgeChunk.tenant_id))
        .where(CareerKnowledgeChunk.id.in_(ids), CareerKnowledgeChunk.tenant_id == user.tenant_id,
               CareerKnowledgeDocument.tenant_id == user.tenant_id, CareerKnowledgeDocument.status == "indexed")
    ).all()
    by_id = {c.id: (c, d) for c, d in rows}
    passages: list[dict] = []
    used = 0
    for h in hits:
        pair = by_id.get(h["chunk_id"])
        if pair is None:
            flags.append("dropped_unknown_or_stale_hit")
            continue
        chunk, doc = pair
        if h.get("document_id") != doc.id or h.get("processing_version") != doc.processing_version:
            flags.append("dropped_unknown_or_stale_hit")
            continue
        text, injected = neutralise(chunk.text)
        if injected:
            flags.append("instruction_like_text_redacted")
        if used + len(text) > MAX_CONTEXT_CHARS:
            break
        used += len(text)
        passages.append({
            "ref": f"S{len(passages) + 1}", "document_id": doc.id, "title": doc.title, "category": doc.category,
            "page": chunk.page, "section": chunk.section, "chunk_index": chunk.chunk_index,
            "score": round(float(h["score"]), 3), "text": text, "processing_version": doc.processing_version,
        })
    if not passages:
        flags.append("no_relevant_passages")
    return passages, sorted(set(flags))


# --------------------------------------------------------------------------
# Answer post-processing (module F)
# --------------------------------------------------------------------------
_CITE = re.compile(r"\[\s*(S\d{1,2})\s*\]")
_GUARANTEE = re.compile(r"\b(guarantee[sd]?|assured|100\s*%\s*(placement|job)|definitely (get|land) (a|the) (job|offer|placement))\b", re.I)
# A money figure needs an actual number and whole-word currency terms (live Groq finding
# 2026-12-01: the earlier pattern flagged "rs" inside "person" with no figure at all).
_MONEY = re.compile(
    r"(?:₹|\brs\.?|\binr\b|\$|\busd\b)\s*\d[\d,.]*(?:\s*(?:lpa|lakhs?|crores?|cr|k)\b)?"
    r"|\b\d[\d,.]*\s*(?:lpa|lakhs?(?:\s+per\s+annum)?|crores?|k\s+per\s+month)\b"
    r"|\b(?:ctc|salary|package|stipend)\s+of\s+(?:₹|rs\.?|inr|\$|usd)?\s*\d[\d,.]*",
    re.I,
)
_CLAIM = re.compile(r"\byou (?:have|know|are (?:skilled|proficient|experienced) in|are an expert in|mastered)\s+([^.,;\n]{2,60})", re.I)

GENERAL_NOTE = "General guidance - not from your institute's approved documents."
INSUFFICIENT_NOTE = "Your institute's approved documents do not contain enough information to answer this."


UNVERIFIED_NOTE = ("Some statements could not be verified against your institute's documents and may be wrong: ")
CONFLICT_NOTE = ("Your institute's documents contain differing statements ({titles}); check the current rule "
                 "with your TPO.")
ATTRIBUTE_MIN_MATCHED = 4  # backend attribution (no source named by the model) needs a stronger match


def _excerpt(claim: str) -> str:
    c = _CITE.sub("", claim).strip()
    return "“" + (c[:117] + "..." if len(c) > 120 else c) + "”"


def _remove_markers(answer: str, strip: list[tuple[tuple[int, int], str]]) -> str:
    """Remove the citation markers ``ref`` that lie inside each (start, end) span of ``answer``.

    Only the marker and the spaces/tabs directly before it (or after it, at the start of a
    line) are removed; a line left holding nothing but removed markers is dropped. All other
    text, including markers of other sentences, is kept exactly.
    """
    cuts: set[tuple[int, int]] = set()
    for (start, end), ref in strip:
        for m in _CITE.finditer(answer, start, end):
            if m.group(1).upper() != ref:
                continue
            a, b = m.start(), m.end()
            while a > 0 and answer[a - 1] in " \t":
                a -= 1
            if a == 0 or answer[a - 1] in "\r\n":  # at the start of a line: take the spaces after it
                while b < len(answer) and answer[b] in " \t":
                    b += 1
            cuts.add((a, b))
    if not cuts:
        return answer
    gone = [False] * len(answer)
    for a, b in cuts:
        for i in range(a, b):
            gone[i] = True
    out: list[str] = []
    pos = 0
    for line in answer.splitlines(keepends=True):
        lo, hi = pos, pos + len(line)
        pos = hi
        body_end = lo + len(line.rstrip("\r\n"))
        kept = "".join(answer[i] for i in range(lo, body_end) if not gone[i])
        if not kept.strip() and any(gone[lo:body_end]):
            continue  # the line held only removed markers
        out.append(kept + answer[body_end:hi])
    result = "".join(out)
    # A dropped last line leaves its predecessor's line break dangling at the end.
    return result.rstrip() if answer == answer.rstrip() else result


def postprocess(raw: dict, passages: list[dict], evidence_skills: set[str], profile_shared: bool) -> dict:
    """Validate citations claim by claim (R22), label grounding and add quality notes.

    Grounding: ``grounded`` (every checked claim supported), ``partial`` (some
    supported, some not), ``unverified`` (claims cite or rely on sources but none is
    supported), ``insufficient`` (model says the documents do not cover it),
    ``general`` (no institute source used).
    """
    answer = str(raw.get("answer") or "").strip()
    flags: list[str] = []
    valid_refs = {p["ref"] for p in passages}
    by_ref = {p["ref"]: p for p in passages}
    # 1. Fabricated citation ids (passages never sent) are removed.
    invalid = [r for r in _CITE.findall(answer) if r.upper() not in valid_refs]
    if invalid:
        flags.append("removed_invalid_citations")
        answer = _CITE.sub(lambda m: m.group(0) if m.group(1).upper() in valid_refs else "", answer)
    status_hint = raw.get("knowledge_status")
    claimed = []
    if status_hint != "not_in_sources":
        for ref in raw.get("used_sources") or []:
            ref = str(ref).strip().upper()
            if ref in valid_refs and ref not in claimed:
                claimed.append(ref)
    inline_any = bool(_CITE.search(answer))
    general_at = re.search(r"(?im)^\s*general guidance\s*:", answer)
    sourced_part = answer[: general_at.start()] if general_at else answer
    cited: list[str] = []
    unverified: list[tuple[str, list[str]]] = []
    strip: list[tuple[tuple[int, int], str]] = []  # ((start, end) of the sentence holding it, ref)

    def _support(claim: str, ref: str) -> verify.Check:
        return verify.check_claim(claim, by_ref[ref]["text"])

    # 2. Claim by claim. A marker on a sentence without factual content ("According to
    # your institute's guide [S1]:") applies to the next sentence.
    pending: list[tuple[tuple[int, int], str]] = []  # (span of the sentence holding the marker, ref)
    for claim, c_start, c_end in verify.split_claim_spans(sourced_part):
        span = (c_start, c_end)
        own = []
        for r in _CITE.findall(claim):
            if r.upper() in valid_refs and r.upper() not in own:
                own.append(r.upper())
        if own and not verify.content_terms(_CITE.sub("", claim)):
            pending.extend((span, r) for r in own)
            continue
        marks = pending + [(span, r) for r in own]
        pending = []
        if marks:  # inline citations: each must support this claim
            checks = [(holder, ref, _support(claim, ref)) for holder, ref in marks]
            short_lead_in = (not verify.is_factual(claim)
                             and len(verify.content_terms(_CITE.sub("", claim))) <= 3)
            if short_lead_in and all(set(c.reasons) == {"low_coverage"} for _, _, c in checks):
                pending = marks  # a heading / lead-in: the markers belong to the next sentence
                continue
            for holder, ref, chk in checks:
                if chk.ok:
                    cited.append(ref)
                else:
                    unverified.append((claim, chk.reasons))
                    strip.append((holder, ref))
            continue
        factual = verify.is_factual(claim)
        if not inline_any and claimed:  # source named only in used_sources
            checks = {ref: _support(claim, ref) for ref in claimed}
            ok = [r for r, c in checks.items() if c.ok]
            if ok:
                cited.append(max(ok, key=lambda r: checks[r].coverage))
                flags.append("citation_from_used_sources")
            elif factual and any(c.coverage >= 0.5 for c in checks.values()):
                unverified.append((claim, sorted({x for c in checks.values() for x in c.reasons})))
            continue
        # No source named at all (live finding: the model sometimes omits markers, used_sources AND
        # knowledge_status): a factual claim is attributed only if it passes every strict check
        # against one sent passage with 4+ matching terms; flagged. Never when the model says
        # the documents do not cover the question.
        if not inline_any and status_hint != "not_in_sources" and factual:
            checks = {p["ref"]: _support(claim, p["ref"]) for p in passages}
            ok = [r for r, c in checks.items() if c.ok and c.matched >= ATTRIBUTE_MIN_MATCHED]
            if ok:
                cited.append(max(ok, key=lambda r: checks[r].coverage))
                flags.append("citation_attributed_by_overlap")
            elif any(c.ok for c in checks.values()):
                pass  # supported, but too short to attribute a citation to
            elif any(c.coverage >= 0.5 for c in checks.values()) or (
                    verify.institute_fact(claim) and (verify.figures(claim) or verify._calendar(verify._tokens(claim)))):
                reasons = sorted({x for c in checks.values() for x in c.reasons if x != "low_coverage"})
                unverified.append((claim, reasons or ["uncited_figure_not_in_sources"]))
            continue
        # Uncited factual claim with figures / dates in the sourced part: must be in some passage.
        if passages and status_hint != "not_in_sources" and factual and (
                verify.figures(claim) or verify._calendar(verify._tokens(claim))):
            checks = [_support(claim, p["ref"]) for p in passages]
            # Advice with numbers ("finish one project a month") is not an institute fact; a figure is
            # checked when the sentence is about a source's topic or looks like an institute rule.
            if not any(c.ok for c in checks) and (any(c.coverage >= 0.5 for c in checks)
                                                  or verify.institute_fact(claim)):
                unverified.append((claim, ["uncited_figure_not_in_sources"]))
    strip.extend(pending)  # markers with no following claim support nothing: not shown
    cited = list(dict.fromkeys(cited))
    # 3. Markers that do not support their claim are removed from that claim, by position (the
    # claim text is normalised, so a text match missed a marker on the next line or after
    # extra spaces - audit finding 2026-12-01). Markers of other claims are untouched.
    answer = _remove_markers(answer, strip)
    if unverified:
        flags.append("unverified_claims")
        for _, reasons in unverified:
            flags.extend(r for r in reasons if r in ("number_mismatch", "date_mismatch", "negation_mismatch",
                                                     "antonym_mismatch", "scope_mismatch",
                                                     "uncited_figure_not_in_sources"))
    if cited and not unverified:
        grounding = "grounded"
    elif cited:
        grounding = "partial"
    elif unverified:
        grounding = "unverified"
    elif passages and status_hint == "not_in_sources":
        grounding = "insufficient"
    elif passages:
        grounding = "general"
        flags.append("passages_not_used")
    else:
        grounding = "general"
    notes: list[str] = []
    if unverified:
        notes.append(UNVERIFIED_NOTE + "; ".join(_excerpt(c) for c, _ in unverified[:3])
                     + (" and more." if len(unverified) > 3 else "."))
    if grounding in ("grounded", "partial", "unverified"):
        pairs = verify.conflicts(passages)
        if pairs:
            flags.append("conflicting_sources")
            titles = sorted({by_ref[r]["title"] for pair in pairs for r in pair})
            notes.append(CONFLICT_NOTE.format(titles=", ".join(f"“{x}”" for x in titles)))
    if _GUARANTEE.search(answer):
        flags.append("guarantee_language")
        notes.append("No one can guarantee a job, placement or salary; treat this as guidance only.")
    passage_text = " ".join(p["text"] for p in passages).lower()
    figures = [m.group(0).strip() for m in _MONEY.finditer(answer)]
    unsupported = [f for f in figures if re.sub(r"\s+", " ", f.lower()) not in passage_text]
    if unsupported:
        flags.append("unsupported_figures")
        notes.append("Salary or package figures that are not in your institute's documents are not verified.")
    claimed = []
    for m in _CLAIM.finditer(answer):
        named = vocab.find_skills(m.group(1))
        claimed.extend(s for s in named if s.lower() not in evidence_skills)
    if claimed:
        flags.append("unverified_skill_claim")
        notes.append("Skills are confirmed only by your verified CampusAI records: "
                     + ", ".join(sorted(set(claimed))) + " " + ("is" if len(set(claimed)) == 1 else "are")
                     + " not verified there.")
    if raw.get("format") == "text_fallback":
        flags.append("unstructured_model_output")
    citations = []
    for ref in cited:
        p = next(x for x in passages if x["ref"] == ref)
        snippet = p["text"][:SNIPPET_CHARS] + ("…" if len(p["text"]) > SNIPPET_CHARS else "")
        citations.append({k: p[k] for k in ("ref", "document_id", "title", "category", "page", "section", "chunk_index", "score")}
                         | {"snippet": snippet, "processing_version": p.get("processing_version")})
    return {
        "answer": answer.strip(),
        "grounding": grounding,
        "citations": citations,
        "notes": notes,
        "quality_flags": sorted(set(flags)),
        "used_profile_context": profile_shared,
    }
