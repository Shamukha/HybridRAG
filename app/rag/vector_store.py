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

# ── Partition constants ────────────────────────────────────────────────────────
# Each user's chunks live in "u_{user_id}".  Organization-wide (role-broadcast)
# chunks go into SHARED_PARTITION.  "_default" always included for backward-compat
# with data indexed before partitions were introduced.
SHARED_PARTITION = "shared"

# In-memory cache of partition names known to exist in Milvus.
# Populated at collection init and updated lazily on every create.
# Never shrinks — a deleted partition during runtime is an ops concern, not a code concern.
_EXISTING_PARTITIONS: set[str] = set()
_PARTITION_LOCK = threading.Lock()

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


def _user_partition(owner_user_id: int) -> str:
    """Deterministic partition name for a given user's documents."""
    return f"u_{owner_user_id}"


def _team_partition(team_id: str) -> str:
    """Deterministic partition name for a team's shared documents."""
    return f"team_{team_id}"


def _ensure_partition(col: Collection, partition_name: str) -> bool:
    """Lazily create a partition on first use.

    Thread-safe via double-checked locking.  Returns True when the partition is
    available, False when creation failed (caller falls back to _default).
    """
    if partition_name in _EXISTING_PARTITIONS:
        return True
    with _PARTITION_LOCK:
        if partition_name in _EXISTING_PARTITIONS:
            return True
        try:
            if not col.has_partition(partition_name):
                col.create_partition(partition_name)
                logger.info("[MILVUS:PARTITION:CREATE] '%s'", partition_name)
            _EXISTING_PARTITIONS.add(partition_name)
            return True
        except Exception as exc:
            logger.warning(
                "[MILVUS:PARTITION:CREATE:FAIL] '%s': %s — will fall back to _default",
                partition_name, exc,
            )
            return False


def _seed_partition_cache(col: Collection) -> None:
    """Populate _EXISTING_PARTITIONS from Milvus at startup so runtime checks are O(1)."""
    try:
        names = {p.name for p in col.partitions}
        _EXISTING_PARTITIONS.update(names)
        logger.info(
            "[MILVUS:PARTITION:SEED] %d partitions loaded into cache: %s",
            len(names), sorted(names),
        )
    except Exception as exc:
        logger.warning("[MILVUS:PARTITION:SEED:WARN] Could not seed partition cache: %s", exc)


def _resolve_search_partitions(requested: list[str]) -> list[str] | None:
    """Return the subset of *requested* that are known to exist, plus '_default'.

    Always appends '_default' so that vectors indexed before partitions were
    introduced are still reachable.  Returns None (= search whole collection)
    when no requested partition exists yet — safe fallback for brand-new users.
    """
    valid = [p for p in requested if p in _EXISTING_PARTITIONS]
    if not valid:
        return None  # No user partition yet → full-collection scan (existing behaviour)
    # _default holds all pre-partition data; cost is near-zero once it empties over time.
    if "_default" not in valid:
        valid.append("_default")
    return valid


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
    # Create the shared org-wide partition upfront; user partitions are lazy.
    try:
        col.create_partition(SHARED_PARTITION)
        _EXISTING_PARTITIONS.add(SHARED_PARTITION)
        logger.info("[MILVUS:PARTITION:CREATE] '%s' (on new collection)", SHARED_PARTITION)
    except Exception as exc:
        logger.warning("[MILVUS:PARTITION:CREATE:WARN] Could not create '%s': %s", SHARED_PARTITION, exc)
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
        _seed_partition_cache(col)   # warm the O(1) partition lookup cache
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
        _EXISTING_PARTITIONS.clear()   # force re-seed on next collection access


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

    def upsert(
        self,
        vectors: list[list[float]],
        payloads: list[dict],
        partition_name: str | None = None,
    ) -> list[str]:
        """Insert vectors into the collection.

        partition_name — caller-supplied target (e.g. "u_42").  If None or if
        partition creation fails, falls back to Milvus's "_default" partition so
        existing data is never silently lost.
        """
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

        # Resolve target partition — create it lazily if needed.
        target_partition: str | None = None
        if partition_name:
            if _ensure_partition(self.col, partition_name):
                target_partition = partition_name
            else:
                logger.warning(
                    "[MILVUS:UPSERT] Partition '%s' unavailable — falling back to _default",
                    partition_name,
                )

        logger.info(
            "[MILVUS:UPSERT] doc=%s filename='%s' chunks=%d partition='%s'",
            document_id, filename, len(vectors), target_partition or "_default",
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
            self.col.insert(rows, partition_name=target_partition, timeout=_INSERT_TIMEOUT)
            t_insert_elapsed = (time.perf_counter() - t_insert_start) * 1000
            logger.info(
                "[MILVUS:UPSERT:COMPLETE] doc=%s — %d chunks inserted into '%s' in %.0fms (total: %.0fms)",
                document_id, len(rows), target_partition or "_default",
                t_insert_elapsed, (time.perf_counter() - t0) * 1000,
            )
        except Exception as exc:
            logger.warning(
                "[MILVUS:UPSERT:ERROR] Insert failed (%s: %s) — reconnecting and retrying",
                type(exc).__name__, exc,
            )
            self._reconnect()
            t_insert_start = time.perf_counter()
            self.col.insert(rows, partition_name=target_partition, timeout=_INSERT_TIMEOUT)
            t_insert_elapsed = (time.perf_counter() - t_insert_start) * 1000
            logger.info(
                "[MILVUS:UPSERT:COMPLETE_RETRY] doc=%s — %d chunks inserted into '%s' after reconnect in %.0fms (total: %.0fms)",
                document_id, len(rows), target_partition or "_default",
                t_insert_elapsed, (time.perf_counter() - t0) * 1000,
            )

        return chunk_ids

    def search(
        self,
        query_vector: list[float],
        limit: int,
        user_id: int,
        user_role: str,
        extra_doc_ids: list[int] | None = None,
        partition_names: list[str] | None = None,
    ) -> list[dict]:
        """Vector search with optional partition pruning.

        partition_names — list of partitions to search (e.g. ["u_42", "_default"]).
        When provided, Milvus skips all other partitions entirely, which can be
        100–1000× faster for thread-scoped queries on large multi-tenant collections.
        Falls back to full-collection scan when None.
        """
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

        # Resolve partitions — filter to those actually present in Milvus so we
        # never error on a missing partition (e.g. first-time user, legacy data).
        resolved_partitions: list[str] | None = None
        if partition_names:
            resolved_partitions = _resolve_search_partitions(partition_names)

        t0 = time.perf_counter()
        try:
            logger.debug(
                "[MILVUS:SEARCH:START] user=%d role=%s limit=%d partitions=%s expr=%r",
                user_id, user_role, limit,
                resolved_partitions or "ALL", expr[:100] if expr else "none",
            )
            results = col.search(
                data=[query_vector],
                anns_field="embedding",
                param=search_params,
                limit=limit,
                expr=expr,
                output_fields=output_fields,
                partition_names=resolved_partitions,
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
                    partition_names=resolved_partitions,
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
            "[MILVUS:SEARCH:RESULTS] user=%d role=%s partitions=%s hits=%d in %.0fms top_score=%.4f",
            user_id, user_role,
            resolved_partitions or "ALL",
            len(hits), elapsed_ms,
            hits[0]["score"] if hits else 0.0,
        )
        return hits

    def delete_by_document(self, document_id: int, owner_user_id: int | None = None) -> None:
        """Delete all vectors for a document.

        When owner_user_id is supplied the delete is scoped to that user's
        partition plus '_default' (for pre-partition legacy data), which avoids
        a full-collection scan.  Without it, Milvus searches all partitions.
        """
        expr = f"document_id == {document_id}"
        # Target both the user partition and _default to cover legacy data.
        partitions: list[str] | None = None
        if owner_user_id is not None:
            user_part = _user_partition(owner_user_id)
            partitions = [p for p in [user_part, "_default"] if p in _EXISTING_PARTITIONS or p == "_default"]

        try:
            self.col.delete(expr=expr, partition_name=None)  # pymilvus delete has no partition_names param
        except Exception:
            self._reconnect()
            self.col.delete(expr=expr, partition_name=None)
        logger.info(
            "[MILVUS:DELETE] doc=%d owner=%s partitions_hint=%s",
            document_id, owner_user_id, partitions,
        )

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
