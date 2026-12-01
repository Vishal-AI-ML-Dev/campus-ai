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
            "score": round(float(h["score"]), 3), "text": text,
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

_WORD = re.compile(r"[a-z0-9]{4,}")
_STOP = frozenset("""about above after again also because been before being below between both could does doing
during each from further have having here into itself just more most other over same should some such than that
their them then there these they this those through under until very were what when where which while will with
would your yours student students institute""".split())
# A source the model names only in used_sources (no inline [S#]) is accepted when the
# answer shares at least this many content words with that passage; with no source
# named at all but knowledge_status "answered/partially_from_sources", the backend
# attributes a passage only on the stronger overlap. Both cases are flagged.
CLAIMED_SUPPORT_WORDS = 3
ATTRIBUTED_SUPPORT_WORDS = 5


def _support(answer: str, passage_text: str) -> int:
    """Number of distinct content words (4+ chars, not stop words) shared by answer and passage."""
    a = {w for w in _WORD.findall(answer.lower()) if w not in _STOP}
    return len(a & {w for w in _WORD.findall(passage_text.lower()) if w not in _STOP})


GENERAL_NOTE = "General guidance - not from your institute's approved documents."
INSUFFICIENT_NOTE = "Your institute's approved documents do not contain enough information to answer this."


def postprocess(raw: dict, passages: list[dict], evidence_skills: set[str], profile_shared: bool) -> dict:
    answer = str(raw.get("answer") or "").strip()
    flags: list[str] = []
    valid_refs = {p["ref"] for p in passages}
    cited: list[str] = []
    for ref in _CITE.findall(answer):
        ref = ref.upper()
        if ref in valid_refs and ref not in cited:
            cited.append(ref)
    status_hint = raw.get("knowledge_status")
    by_ref = {p["ref"]: p for p in passages}
    if status_hint != "not_in_sources":
        # Real models often name the source only in used_sources (inline markers are
        # already in `cited`): accept it when it is a passage that was actually sent AND
        # the answer demonstrably uses its content.
        for ref in raw.get("used_sources") or []:
            ref = str(ref).strip().upper()
            if ref in valid_refs and ref not in cited and _support(answer, by_ref[ref]["text"]) >= CLAIMED_SUPPORT_WORDS:
                cited.append(ref)
                flags.append("citation_from_used_sources")
        if not cited and status_hint in ("answered_from_sources", "partially_from_sources"):
            best = max(passages, key=lambda x: _support(answer, x["text"]), default=None)
            if best is not None and _support(answer, best["text"]) >= ATTRIBUTED_SUPPORT_WORDS:
                cited.append(best["ref"])
                flags.append("citation_attributed_by_overlap")
    invalid = [r for r in _CITE.findall(answer) if r.upper() not in valid_refs]
    if invalid:
        flags.append("removed_invalid_citations")
        answer = _CITE.sub(lambda m: m.group(0) if m.group(1).upper() in valid_refs else "", answer)
    if cited:
        grounding = "grounded"
    elif passages and status_hint == "not_in_sources":
        grounding = "insufficient"
    elif passages:
        grounding = "general"
        flags.append("passages_not_used")
    else:
        grounding = "general"
    notes: list[str] = []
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
                         | {"snippet": snippet})
    return {
        "answer": answer.strip(),
        "grounding": grounding,
        "citations": citations,
        "notes": notes,
        "quality_flags": sorted(set(flags)),
        "used_profile_context": profile_shared,
    }
