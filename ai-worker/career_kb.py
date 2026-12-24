"""CA-08 institute knowledge base: embeddings + tenant-isolated Qdrant storage.

Separate from the legacy, global ``career_kb`` collection in ``rag.py`` (which is
never touched here). Design (docs/SESSION_HANDOFF_CA-08.md D3/D4):

* Embeddings run locally (fastembed ONNX, default
  ``sentence-transformers/all-MiniLM-L6-v2``, 384 dimensions): no API key, no
  per-call cost, document text is not sent to an external embedding service.
  ``CAREER_EMBED_PROVIDER=hash`` is a deterministic lexical embedder for tests
  and offline development; it is refused in production.
* One collection per embedding model and dimension
  (``campus_career_kb__<model-slug>__<dim>``): vectors of different models or
  sizes are never mixed. Changing the model means a new collection and a
  re-index (backend ``POST /career/knowledge/reindex``).
* Tenant isolation: every point carries ``tenant_id``; upsert, search and delete
  ALWAYS filter on the ``tenant_id`` the backend derived from the authenticated
  user (``tenant_id`` must be > 0 - a missing tenant fails validation). Search
  results are re-checked against the requested tenant (defence in depth).
* Deletes are by filter (tenant AND document), never by bare point id.

The worker stays stateless with respect to the application database: the
backend owns document records and chunk text; Qdrant only holds vectors and the
provenance payload needed for citations.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import uuid
from functools import lru_cache
from typing import Any, Protocol

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("campus_ai.career_kb")

_ID_NAMESPACE = uuid.UUID("5d0c8e0a-7f3b-4c51-9a8e-ca08c0ffee01")
_PROTECTED_COLLECTIONS = frozenset({"career_kb", "face_embeddings", "faces"})


class CareerKBSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", protected_namespaces=())

    # Same Qdrant connection variables as face.py / rag.py (one server, separate collections).
    QDRANT_URL: str = ""
    QDRANT_API_KEY: str = ""
    # Embedded on-disk store used only when QDRANT_URL is empty. Its own folder:
    # two embedded clients in one process cannot share a directory.
    CAREER_QDRANT_LOCAL_PATH: str = "qdrant_career_data"
    # fastembed | hash (hash = deterministic test embedder, refused in production).
    CAREER_EMBED_PROVIDER: str = "fastembed"
    CAREER_EMBED_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    CAREER_HASH_DIM: int = 384
    CAREER_COLLECTION_PREFIX: str = "campus_career_kb"
    # Test-only offline generator for end-to-end runs without provider
    # credentials ("extractive" quotes the best passage). Empty = real LLM.
    # Refused in production.
    CAREER_TEST_LLM: str = ""
    ENVIRONMENT: str = "development"


@lru_cache(maxsize=1)
def get_settings() -> CareerKBSettings:
    return CareerKBSettings()


def production_issue(s: CareerKBSettings) -> str | None:
    if (s.ENVIRONMENT or "").strip().lower() != "production":
        return None
    if s.CAREER_EMBED_PROVIDER.strip().lower() == "hash":
        return "CAREER_EMBED_PROVIDER=hash is a test embedder and is not allowed in production."
    if s.CAREER_TEST_LLM.strip():
        return "CAREER_TEST_LLM is a test-only generator and is not allowed in production."
    return None


# --------------------------------------------------------------------------
# Embedders
# --------------------------------------------------------------------------
class Embedder(Protocol):
    model_id: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#.]*")


class HashEmbedder:
    """Deterministic signed-hashing bag of words (unigrams + bigrams), L2-normalised.

    Lexical, not semantic: good enough to test retrieval, filtering and
    isolation deterministically and offline. Never used in production.
    """

    def __init__(self, dim: int = 384) -> None:
        self.dim = int(dim)
        self.model_id = f"hash-bow-v1-{self.dim}"

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = [t.strip(".") for t in _TOKEN.findall(text.lower())]
        tokens = [t for t in tokens if len(t) > 1]
        feats = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        for f in feats:
            h = hashlib.blake2b(f.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if h[4] & 1 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


class FastEmbedEmbedder:
    def __init__(self, model: str) -> None:
        from fastembed import TextEmbedding

        self.model_id = model
        self._model = TextEmbedding(model_name=model)
        probe = list(self._model.embed(["dimension probe"]))[0]
        self.dim = len(probe)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._model.embed(texts, batch_size=32)]


_lock = threading.Lock()
_embedder: Embedder | None = None
_client: Any = None
_ensured: set[str] = set()


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        with _lock:
            if _embedder is None:
                cfg = get_settings()
                provider = cfg.CAREER_EMBED_PROVIDER.strip().lower()
                if provider == "hash":
                    _embedder = HashEmbedder(cfg.CAREER_HASH_DIM)
                elif provider == "fastembed":
                    _embedder = FastEmbedEmbedder(cfg.CAREER_EMBED_MODEL)
                else:
                    raise ValueError("CAREER_EMBED_PROVIDER must be fastembed or hash")
    return _embedder


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def collection_name(embedder: Embedder | None = None) -> str:
    e = embedder or get_embedder()
    name = f"{get_settings().CAREER_COLLECTION_PREFIX}__{_slug(e.model_id)}__{e.dim}"
    if name in _PROTECTED_COLLECTIONS:  # pragma: no cover - defensive
        raise ValueError("refusing to use a protected collection")
    return name


def get_client():
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                from qdrant_client import QdrantClient

                cfg = get_settings()
                url = cfg.QDRANT_URL.strip()
                if url == ":memory:":
                    _client = QdrantClient(location=":memory:")
                elif url:
                    _client = QdrantClient(url=url, api_key=cfg.QDRANT_API_KEY or None, timeout=30)
                else:
                    _client = QdrantClient(path=cfg.CAREER_QDRANT_LOCAL_PATH)
    return _client


def _reset_for_tests(client: Any = None, embedder: Embedder | None = None) -> None:
    """Test hook: inject a client / embedder (or clear the singletons)."""
    global _client, _embedder
    _client, _embedder = client, embedder
    _ensured.clear()
    get_settings.cache_clear()


def ensure_collection() -> str:
    """Create the model's collection + payload indexes if missing (never recreates)."""
    from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

    embedder = get_embedder()
    name = collection_name(embedder)
    if name in _ensured:
        return name
    client = get_client()
    if not client.collection_exists(name):
        client.create_collection(collection_name=name, vectors_config=VectorParams(size=embedder.dim, distance=Distance.COSINE))
    else:
        info = client.get_collection(name)
        size = getattr(getattr(info.config.params, "vectors", None), "size", None)
        if size is not None and size != embedder.dim:
            raise RuntimeError("career collection dimension does not match the embedding model")
    indexed = True
    for field in ("tenant_id", "document_id"):
        try:
            client.create_payload_index(collection_name=name, field_name=field, field_schema=PayloadSchemaType.INTEGER)
        except Exception as exc:  # noqa: BLE001 - search still filters by tenant without the index
            # Creating an existing index succeeds, so this is a real failure.
            indexed = False
            logger.warning("career index on %s failed (%s); will retry", field, type(exc).__name__)
    if indexed:
        _ensured.add(name)
    return name


def _require_tenant(tenant_id: int) -> int:
    if not isinstance(tenant_id, int) or isinstance(tenant_id, bool) or tenant_id <= 0:
        raise ValueError("a positive tenant_id is required")
    return tenant_id


def tenant_filter(tenant_id: int, document_id: int | None = None):
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    must = [FieldCondition(key="tenant_id", match=MatchValue(value=_require_tenant(tenant_id)))]
    if document_id is not None:
        must.append(FieldCondition(key="document_id", match=MatchValue(value=int(document_id))))
    return Filter(must=must)


def point_id(tenant_id: int, document_id: int, processing_version: int, chunk_index: int) -> str:
    return str(uuid.uuid5(_ID_NAMESPACE, f"{tenant_id}:{document_id}:{processing_version}:{chunk_index}"))


def delete_document(tenant_id: int, document_id: int) -> None:
    from qdrant_client.models import FilterSelector

    name = ensure_collection()
    get_client().delete(
        collection_name=name,
        points_selector=FilterSelector(filter=tenant_filter(tenant_id, document_id)),
        wait=True,
    )


def index_document(
    tenant_id: int, document_id: int, processing_version: int, chunks: list[dict[str, Any]]
) -> dict[str, Any]:
    """Replace every vector of one document (idempotent for the same input)."""
    from qdrant_client.models import PointStruct

    _require_tenant(tenant_id)
    embedder = get_embedder()
    name = ensure_collection()
    client = get_client()
    # Remove earlier versions first so a re-index never leaves stale chunks.
    delete_document(tenant_id, document_id)
    total = 0
    for start in range(0, len(chunks), 64):
        batch = chunks[start:start + 64]
        vectors = embedder.embed([c["text"] for c in batch])
        points = [
            PointStruct(
                id=point_id(tenant_id, document_id, processing_version, int(c["chunk_index"])),
                vector=v,
                payload={
                    "tenant_id": tenant_id,
                    "document_id": document_id,
                    "chunk_id": int(c["chunk_id"]),
                    "chunk_index": int(c["chunk_index"]),
                    "page": c.get("page"),
                    "section": c.get("section"),
                    "title": c.get("title"),
                    "category": c.get("category"),
                    "processing_version": processing_version,
                    "embed_model": embedder.model_id,
                },
            )
            for c, v in zip(batch, vectors)
        ]
        client.upsert(collection_name=name, points=points, wait=True)
        total += len(points)
    return {"indexed": total, "collection": name, "embed_model": embedder.model_id, "dim": embedder.dim}


def search(tenant_id: int, query: str, top_k: int, min_score: float) -> list[dict[str, Any]]:
    """Top passages of ONE tenant above ``min_score`` (cosine similarity)."""
    _require_tenant(tenant_id)
    embedder = get_embedder()
    name = ensure_collection()
    vector = embedder.embed([query])[0]
    response = get_client().query_points(
        collection_name=name,
        query=vector,
        query_filter=tenant_filter(tenant_id),
        limit=max(1, min(int(top_k), 20)),
        with_payload=True,
    )
    hits = []
    for p in response.points:
        payload = p.payload or {}
        # Defence in depth: never return a point of another tenant.
        if payload.get("tenant_id") != tenant_id:
            logger.error("career search: dropped a hit with a foreign tenant payload")
            continue
        if p.score is None or p.score < min_score:
            continue
        hits.append(
            {
                "document_id": payload.get("document_id"),
                "chunk_id": payload.get("chunk_id"),
                "chunk_index": payload.get("chunk_index"),
                "processing_version": payload.get("processing_version"),
                "score": round(float(p.score), 4),
            }
        )
    return hits


def count(tenant_id: int | None = None) -> int:
    name = ensure_collection()
    flt = tenant_filter(tenant_id) if tenant_id is not None else None
    return int(get_client().count(collection_name=name, count_filter=flt, exact=True).count)


def status(tenant_id: int | None = None) -> dict[str, Any]:
    cfg = get_settings()
    info: dict[str, Any] = {
        "embed_provider": cfg.CAREER_EMBED_PROVIDER,
        "mode": "server" if cfg.QDRANT_URL.strip() and cfg.QDRANT_URL.strip() != ":memory:" else "embedded",
    }
    try:
        e = get_embedder()
        info.update({"embed_model": e.model_id, "dim": e.dim, "collection": collection_name(e)})
        info["points"] = count(tenant_id)
        info["ready"] = True
    except Exception as exc:  # noqa: BLE001 - status never raises
        info["ready"] = False
        info["error"] = type(exc).__name__
    return info
