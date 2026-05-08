from __future__ import annotations

import logging
import threading
import time
from uuid import uuid4

from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    connections,
    utility,
)

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_ROLE_HIERARCHY = {"admin": 5, "manager": 4, "analyst": 3, "viewer": 2, "guest": 1}

# Module-level singleton — col.load() is called exactly once per process lifetime
_COLLECTION_SINGLETON: Collection | None = None
_SINGLETON_LOCK = threading.Lock()

# Circuit breaker — when Milvus fails, mark degraded for N seconds so subsequent
# requests fast-fail instead of waiting another 30s for the same hang.
_DEGRADED_UNTIL: float = 0.0
_DEGRADED_TTL_SEC = 60.0


def _is_degraded() -> bool:
    return time.time() < _DEGRADED_UNTIL


def _mark_degraded(reason: str) -> None:
    global _DEGRADED_UNTIL
    _DEGRADED_UNTIL = time.time() + _DEGRADED_TTL_SEC
    logger.error(
        "[MILVUS:DEGRADED] %s — fast-failing for next %ds. "
        "If this persists, restart Milvus: `docker restart milvus-standalone` "
        "or drop+recreate the collection.",
        reason, int(_DEGRADED_TTL_SEC),
    )


def _clear_degraded() -> None:
    global _DEGRADED_UNTIL
    _DEGRADED_UNTIL = 0.0


def _connect() -> None:
    settings = get_settings()
    connections.connect(host=settings.milvus_host, port=settings.milvus_port)


def _build_schema(dim: int) -> CollectionSchema:
    fields = [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
        FieldSchema(name="chunk_id", dtype=DataType.VARCHAR, max_length=120),
        FieldSchema(name="document_id", dtype=DataType.INT64),
        FieldSchema(name="owner_user_id", dtype=DataType.INT64),
        FieldSchema(
            name="allowed_roles",
            dtype=DataType.ARRAY,
            element_type=DataType.VARCHAR,
            max_capacity=10,
            max_length=50,
        ),
        FieldSchema(name="filename", dtype=DataType.VARCHAR, max_length=512),
        FieldSchema(name="section_name", dtype=DataType.VARCHAR, max_length=255),
        FieldSchema(name="page_number", dtype=DataType.INT64),
        FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535),
        FieldSchema(name="ts", dtype=DataType.INT64),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=dim),
    ]
    return CollectionSchema(fields=fields, description="RAG chunk store")


def _is_loaded(name: str) -> bool:
    try:
        state = utility.load_state(name)
        return str(state).lower() in ("loaded", "loadedwithindex")
    except Exception:
        return False


def _try_load(col: Collection) -> bool:
    """Attempt to load the collection. Returns True on success, False on timeout."""
    try:
        # HNSW collections may take 30-60s to load into memory on first load
        # Increased timeout to 90s to accommodate slow systems/large collections
        col.load(timeout=90)
        return True
    except Exception as exc:
        logger.warning("[MILVUS] load() failed: %s (type: %s)", exc, type(exc).__name__)
        return False


def _create_collection(name: str, dim: int) -> Collection:
    schema = _build_schema(dim)
    col = Collection(name=name, schema=schema)
    settings = get_settings()
    col.create_index(
        field_name="embedding",
        index_params={
            "metric_type": "COSINE",
            "index_type": "HNSW",
            "params": {
                "M": settings.milvus_hnsw_m,
                "efConstruction": settings.milvus_hnsw_ef_construction,
            },
        },
    )
    return col


def _ensure_loaded(col: Collection, name: str, t0: float) -> None:
    """Load the collection, attempting release()+load() recovery up to 3 times if first load fails."""
    if _is_loaded(name):
        logger.info(
            "[MILVUS:LOAD] Collection '%s' already loaded (%.0fms to confirm)",
            name, (time.perf_counter() - t0) * 1000,
        )
        return

    logger.info("[MILVUS:LOAD:START] Loading collection '%s' into memory (may take 30-90s)…", name)
    max_retries = 3
    for attempt in range(max_retries):
        if _try_load(col):
            elapsed_ms = (time.perf_counter() - t0) * 1000
            logger.info(
                "[MILVUS:LOAD:SUCCESS] Collection '%s' loaded in %.0fms (attempt %d/%d)",
                name, elapsed_ms, attempt + 1, max_retries,
            )
            return

        if attempt < max_retries - 1:
            logger.warning(
                "[MILVUS:LOAD:RETRY] Load attempt %d/%d failed, trying release()+load() recovery…",
                attempt + 1, max_retries,
            )
            try:
                col.release()
                time.sleep(2)  # Brief pause before retry
                logger.debug("[MILVUS:LOAD:RELEASED] Collection '%s' released, retrying load…", name)
            except Exception as exc:
                logger.debug("[MILVUS:LOAD:RELEASE_ERROR] release() error (ignored): %s", exc)

    elapsed_ms = (time.perf_counter() - t0) * 1000
    _mark_degraded(
        f"collection '{name}' could not be loaded after {max_retries} attempts (took {elapsed_ms:.0f}ms)"
    )
    logger.error(
        "[MILVUS:LOAD:FAILED] Collection '%s' failed to load after %d attempts in %.0fms",
        name, max_retries, elapsed_ms,
    )


def _get_or_create_collection(name: str, dim: int) -> Collection:
    """Return a Milvus Collection handle without forcing it to load into memory."""
    global _COLLECTION_SINGLETON
    if _COLLECTION_SINGLETON is not None:
        return _COLLECTION_SINGLETON

    with _SINGLETON_LOCK:
        if _COLLECTION_SINGLETON is not None:
            return _COLLECTION_SINGLETON

        _connect()
        if utility.has_collection(name):
            col = Collection(name=name)
        else:
            logger.info("[MILVUS] Creating collection '%s' (dim=%d)", name, dim)
            col = _create_collection(name, dim)

        _COLLECTION_SINGLETON = col
        return col


def get_collection(name: str, dim: int, load_collection: bool = False) -> Collection:
    """Return the module-level Collection singleton, optionally loading it for search."""
    col = _get_or_create_collection(name, dim)
    if load_collection:
        t0 = time.perf_counter()
        _ensure_loaded(col, name, t0)
    return col


def prewarm() -> None:
    """Eagerly initialise the Milvus collection at startup and attempt to load it."""
    settings = get_settings()
    try:
        logger.info("[MILVUS:PREWARM:START] Initializing collection '%s' (dim=%d)…", 
                   settings.milvus_collection, settings.milvus_dim)
        get_collection(settings.milvus_collection, settings.milvus_dim, load_collection=True)
        logger.info(
            "[MILVUS:PREWARM:SUCCESS] Collection '%s' exists and is loaded",
            settings.milvus_collection,
        )
    except Exception as exc:
        logger.error("[MILVUS:PREWARM:FAILED] Failed to prewarm: %s (type: %s)", exc, type(exc).__name__)
        # Don't re-raise — allow app to start even if Milvus is unhealthy
        # Queries will fast-fail with circuit breaker instead


def invalidate_singleton() -> None:
    """Force re-initialisation of the singleton (used after a Milvus reconnect)."""
    global _COLLECTION_SINGLETON
    with _SINGLETON_LOCK:
        _COLLECTION_SINGLETON = None


class MilvusVectorStore:
    def __init__(self) -> None:
        settings = get_settings()
        self._name = settings.milvus_collection
        self._dim = settings.milvus_dim

    @property
    def col(self) -> Collection:
        return get_collection(self._name, self._dim, load_collection=False)

    def _reconnect(self) -> None:
        """Re-establish Milvus connection and reset the singleton."""
        logger.info("[MILVUS] Reconnecting and resetting singleton…")
        invalidate_singleton()
        _connect()
        get_collection(self._name, self._dim, load_collection=False)

    def upsert(self, vectors: list[list[float]], payloads: list[dict]) -> list[str]:
        if not vectors:
            logger.warning("[MILVUS] Empty vectors — skipping upsert")
            return []

        if _is_degraded():
            logger.error(
                "[MILVUS:UPSERT] Failed — circuit breaker open (Milvus degraded). "
                "Cannot insert vectors until collection is healthy."
            )
            raise ValueError("Milvus collection is degraded and cannot accept new vectors")

        document_id = payloads[0]["document_id"] if payloads else None
        filename = payloads[0].get("filename", "unknown") if payloads else "unknown"

        logger.info(
            "[MILVUS:UPSERT] doc=%s filename='%s' chunks=%d",
            document_id, filename, len(vectors),
        )

        t0 = time.perf_counter()
        now = int(time.time())
        chunk_ids = [str(uuid4()) for _ in vectors]

        rows = [
            {
                "chunk_id": chunk_ids[i],
                "document_id": payloads[i]["document_id"],
                "owner_user_id": payloads[i]["owner_user_id"],
                "allowed_roles": payloads[i].get("allowed_roles", []),
                "filename": payloads[i].get("filename", "")[:512],
                "section_name": payloads[i].get("section_name", "")[:255],
                "page_number": int(payloads[i].get("page_number", 0)),
                "content": payloads[i].get("content", "")[:65535],
                "ts": now,
                "embedding": vectors[i],
            }
            for i in range(len(vectors))
        ]

        _INSERT_TIMEOUT = 45

        try:
            t_insert_start = time.perf_counter()
            self.col.insert(rows, timeout=_INSERT_TIMEOUT)
            t_insert_elapsed = (time.perf_counter() - t_insert_start) * 1000
            logger.info(
                "[MILVUS:UPSERT:COMPLETE] doc=%s — %d chunks inserted in %.0fms (total: %.0fms)",
                document_id, len(rows), t_insert_elapsed, (time.perf_counter() - t0) * 1000,
            )
        except Exception as exc:
            logger.warning(
                "[MILVUS:UPSERT:ERROR] Insert failed (%s: %s) — reconnecting and retrying",
                type(exc).__name__, exc,
            )
            self._reconnect()
            t_insert_start = time.perf_counter()
            self.col.insert(rows, timeout=_INSERT_TIMEOUT)
            t_insert_elapsed = (time.perf_counter() - t_insert_start) * 1000
            logger.info(
                "[MILVUS:UPSERT:COMPLETE_RETRY] doc=%s — %d chunks inserted after reconnect in %.0fms (total: %.0fms)",
                document_id, len(rows), t_insert_elapsed, (time.perf_counter() - t0) * 1000,
            )

        return chunk_ids

    def search(
        self,
        query_vector: list[float],
        limit: int,
        user_id: int,
        user_role: str,
        extra_doc_ids: list[int] | None = None,
    ) -> list[dict]:
        if _is_degraded():
            logger.warning(
                "[MILVUS:SEARCH:SKIPPED] Circuit breaker open (Milvus degraded). "
                "Returning empty results. If this persists, restart Milvus or drop/recreate collection."
            )
            return []

        col = get_collection(self._name, self._dim, load_collection=True)
        expr = self._rbac_expr(user_id, user_role, extra_doc_ids)
        search_ef = get_settings().milvus_search_ef
        search_params = {"metric_type": "COSINE", "params": {"ef": search_ef}}
        output_fields = [
            "chunk_id", "document_id", "filename",
            "section_name", "page_number", "content",
        ]
        _SEARCH_TIMEOUT = 30

        t0 = time.perf_counter()
        try:
            logger.debug(
                "[MILVUS:SEARCH:START] user=%d role=%s limit=%d expr=%r",
                user_id, user_role, limit, expr[:100] if expr else "none",
            )
            results = col.search(
                data=[query_vector],
                anns_field="embedding",
                param=search_params,
                limit=limit,
                expr=expr,
                output_fields=output_fields,
                timeout=_SEARCH_TIMEOUT,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            logger.error(
                "[MILVUS:SEARCH:ERROR] Failed after %.0fms (%s: %s) — reconnecting and retrying",
                elapsed_ms, type(exc).__name__, exc,
            )
            self._reconnect()
            t0 = time.perf_counter()
            col = get_collection(self._name, self._dim, load_collection=True)
            try:
                results = col.search(
                    data=[query_vector],
                    anns_field="embedding",
                    param=search_params,
                    limit=limit,
                    expr=expr,
                    output_fields=output_fields,
                    timeout=_SEARCH_TIMEOUT,
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000
                logger.info("[MILVUS:SEARCH:RECOVERED] Retry succeeded in %.0fms", elapsed_ms)
            except Exception as exc2:
                elapsed_ms = (time.perf_counter() - t0) * 1000
                logger.error(
                    "[MILVUS:SEARCH:FAILED] Retry failed after %.0fms (%s: %s)",
                    elapsed_ms, type(exc2).__name__, exc2,
                )
                _mark_degraded(f"search() failed twice: {exc2}")
                return []

        hits = []
        for hit in results[0]:
            entity = hit.entity
            hits.append(
                {
                    "chunk_id": entity.get("chunk_id"),
                    "document_id": entity.get("document_id"),
                    "filename": entity.get("filename"),
                    "section_name": entity.get("section_name"),
                    "page_number": entity.get("page_number"),
                    "content": entity.get("content"),
                    "score": float(hit.score),
                }
            )
        logger.info(
            "[MILVUS:SEARCH:RESULTS] user=%d role=%s hits=%d in %.0fms top_score=%.4f",
            user_id, user_role, len(hits), elapsed_ms,
            hits[0]["score"] if hits else 0.0,
        )
        return hits

    def delete_by_document(self, document_id: int) -> None:
        try:
            self.col.delete(expr=f"document_id == {document_id}")
        except Exception:
            self._reconnect()
            self.col.delete(expr=f"document_id == {document_id}")

    def health_check(self) -> dict:
        """Check if collection is loaded and healthy."""
        try:
            name = self._name
            is_loaded = _is_loaded(name)
            is_degraded = _is_degraded()
            # Try a simple query to verify functionality
            if is_loaded and not is_degraded:
                try:
                    self.col.query(expr="id >= 0", limit=1, output_fields=["id"])
                    can_query = True  # Query succeeded
                except Exception:
                    can_query = False
            else:
                can_query = False

            return {
                "collection_name": name,
                "is_loaded": is_loaded,
                "is_degraded": is_degraded,
                "can_query": can_query,
                "healthy": is_loaded and not is_degraded and can_query,
            }
        except Exception as exc:
            return {
                "collection_name": self._name,
                "error": str(exc),
                "healthy": False,
            }

    @staticmethod
    def _rbac_expr(user_id: int, user_role: str, extra_doc_ids: list[int] | None) -> str:
        if user_role == "admin":
            base = "id >= 0"
        else:
            base = f"owner_user_id == {user_id} || array_contains(allowed_roles, '{user_role}')"

        if extra_doc_ids:
            id_list = ", ".join(str(d) for d in extra_doc_ids)
            base = f"({base}) && document_id in [{id_list}]"

        return base
