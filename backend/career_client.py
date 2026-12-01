"""CA-08 backend -> AI worker calls (knowledge base + governed generation).

Knowledge-base calls (index / delete / search / status) are not LLM calls: they
go through ``ai_client._worker_request`` (retry on transport errors / 5xx) and
ALWAYS carry the tenant id the caller derived from the authenticated user.

Generation calls (mentor answer, résumé rewrite, ATS advice) follow exactly the
pattern of ``ai_client.ask_mentor``: kill switches always, then the governed
path (caps, concurrency, circuit breaker, content-free usage ledger) while
``AI_GOVERNANCE_ENABLED`` is on. They reuse the existing feature names
``mentor``, ``resume`` and ``ats`` so caps and kill switches apply unchanged.
Failures return ``None`` (the router maps that to a friendly 503); governance
refusals raise ``AIRefused`` (mapped to 429/503 by main.py).
"""

from __future__ import annotations

import logging

import httpx

from tenacity import retry_if_exception_type, stop_after_attempt

from ai_client import _CONNECT_ONLY, _governed, _governed_call, _worker_request
from app.services import ai_governance

logger = logging.getLogger("campus_ai.career_client")

_KB_TIMEOUT = httpx.Timeout(20.0)
# Indexing embeds every chunk of a document locally in the worker.
_INDEX_TIMEOUT = httpx.Timeout(600.0, connect=15.0)
_GEN_TIMEOUT = httpx.Timeout(60.0)


class KnowledgeBaseUnavailable(RuntimeError):
    """The worker / Qdrant could not complete a knowledge-base operation."""


def _require_tenant(tenant_id: int | None) -> int:
    if not isinstance(tenant_id, int) or isinstance(tenant_id, bool) or tenant_id <= 0:
        # Fail closed: never call the vector store without an institute.
        raise KnowledgeBaseUnavailable("missing institute context")
    return tenant_id


def kb_index(tenant_id: int, document_id: int, processing_version: int, chunks: list[dict]) -> dict:
    payload = {
        "tenant_id": _require_tenant(tenant_id),
        "document_id": document_id,
        "processing_version": processing_version,
        "chunks": chunks,
    }
    try:
        return _worker_request("POST", "/career/kb/index", json=payload, timeout=_INDEX_TIMEOUT).json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("career kb index failed: %s", type(exc).__name__)
        raise KnowledgeBaseUnavailable(type(exc).__name__) from None


def kb_delete(tenant_id: int, document_id: int) -> None:
    payload = {"tenant_id": _require_tenant(tenant_id), "document_id": document_id}
    try:
        _worker_request("POST", "/career/kb/delete", json=payload, timeout=_KB_TIMEOUT)
    except Exception as exc:  # noqa: BLE001
        logger.warning("career kb delete failed: %s", type(exc).__name__)
        raise KnowledgeBaseUnavailable(type(exc).__name__) from None


def kb_search(tenant_id: int, query: str, top_k: int, min_score: float) -> list[dict]:
    payload = {"tenant_id": _require_tenant(tenant_id), "query": query[:2000], "top_k": top_k, "min_score": min_score}
    try:
        data = _worker_request("POST", "/career/kb/search", json=payload, timeout=_KB_TIMEOUT).json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("career kb search failed: %s", type(exc).__name__)
        raise KnowledgeBaseUnavailable(type(exc).__name__) from None
    hits = data.get("hits") if isinstance(data, dict) else None
    return hits if isinstance(hits, list) else []


def kb_status(tenant_id: int) -> dict | None:
    try:
        return _worker_request(
            "GET", f"/career/kb/status?tenant_id={_require_tenant(tenant_id)}", timeout=_KB_TIMEOUT
        ).json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("career kb status failed: %s", type(exc).__name__)
        return None


def _generate(feature: str, step: str, path: str, payload: dict, *, tenant_id: int, user_id: int) -> dict | None:
    ai_governance.check_switches(feature)
    if _governed():
        return _governed_call(feature, step, path, payload, _GEN_TIMEOUT, tenant_id=tenant_id, user_id=user_id)
    try:
        # Retry ONLY when the worker could not be reached: a 5xx or read timeout
        # may already have spent an LLM call, so it is never repeated.
        data = _worker_request.retry_with(
            stop=stop_after_attempt(2), retry=retry_if_exception_type(_CONNECT_ONLY)
        )("POST", path, json=payload, timeout=_GEN_TIMEOUT).json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("career %s failed: %s", step, type(exc).__name__)
        return None
    if isinstance(data, dict):
        data.pop("usage", None)
        return data
    return None


def mentor_answer(payload: dict, *, tenant_id: int, user_id: int) -> dict | None:
    return _generate(ai_governance.FEATURE_MENTOR, "career_mentor", "/career/mentor/answer", payload,
                     tenant_id=tenant_id, user_id=user_id)


def resume_rewrite(payload: dict, *, tenant_id: int, user_id: int) -> dict | None:
    return _generate(ai_governance.FEATURE_RESUME, "career_resume_rewrite", "/career/resume/rewrite", payload,
                     tenant_id=tenant_id, user_id=user_id)


def ats_advice(payload: dict, *, tenant_id: int, user_id: int) -> dict | None:
    return _generate(ai_governance.FEATURE_ATS, "career_ats_advice", "/career/ats/advice", payload,
                     tenant_id=tenant_id, user_id=user_id)
