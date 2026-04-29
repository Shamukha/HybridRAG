from __future__ import annotations

import logging
import time
from uuid import uuid4

from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    MilvusClient,
    connections,
    utility,
)

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_ROLE_HIERARCHY = {"admin": 5, "manager": 4, "analyst": 3, "viewer": 2, "guest": 1}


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


def ensure_collection(name: str, dim: int) -> Collection:
    _connect()
    if not utility.has_collection(name):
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
        col.load()
    else:
        col = Collection(name=name)
        col.load()
    return col


class MilvusVectorStore:
    def __init__(self) -> None:
        settings = get_settings()
        self._name = settings.milvus_collection
        self._dim = settings.milvus_dim
        self._col: Collection | None = None

    @property
    def col(self) -> Collection:
        if self._col is None:
            self._col = ensure_collection(self._name, self._dim)
        return self._col

    def _reconnect(self) -> None:
        """Re-establish Milvus connection and reload collection (e.g. after idle timeout)."""
        self._col = None
        _connect()
        self._col = ensure_collection(self._name, self._dim)

    def upsert(self, vectors: list[list[float]], payloads: list[dict]) -> list[str]:
        if not vectors:
            logger.warning("Empty vectors list provided for upsert, skipping Milvus insert")
            return []
            
        document_id = payloads[0]["document_id"] if payloads else None
        filename = payloads[0].get("filename", "unknown") if payloads else "unknown"
        
        logger.info(f"[MILVUS] Starting upsert for document_id={document_id}, filename='{filename}', chunks={len(vectors)}")
        
        start_time = time.perf_counter()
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
        
        try:
            logger.info(f"[MILVUS] Inserting {len(rows)} rows into collection '{self._name}'")
            self.col.insert(rows)
            self.col.flush()
            
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.info(f"[MILVUS] ✅ Successfully inserted {len(rows)} chunks for document_id={document_id} in {elapsed_ms}ms")
            
        except Exception as exc:
            logger.warning(f"[MILVUS] First insert attempt failed, reconnecting: {str(exc)}")
            self._reconnect()
            
            self.col.insert(rows)
            self.col.flush()
            
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.info(f"[MILVUS] ✅ Successfully inserted {len(rows)} chunks after reconnection in {elapsed_ms}ms")
            
        return chunk_ids

    def search(
        self,
        query_vector: list[float],
        limit: int,
        user_id: int,
        user_role: str,
        extra_doc_ids: list[int] | None = None,
    ) -> list[dict]:
        expr = self._rbac_expr(user_id, user_role, extra_doc_ids)
        search_ef = get_settings().milvus_search_ef
        search_params = {"metric_type": "COSINE", "params": {"ef": search_ef}}
        output_fields = ["chunk_id", "document_id", "filename", "section_name", "page_number", "content"]
        try:
            results = self.col.search(
                data=[query_vector],
                anns_field="embedding",
                param=search_params,
                limit=limit,
                expr=expr,
                output_fields=output_fields,
            )
        except Exception:
            self._reconnect()
            results = self.col.search(
                data=[query_vector],
                anns_field="embedding",
                param=search_params,
                limit=limit,
                expr=expr,
                output_fields=output_fields,
            )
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
        return hits

    def delete_by_document(self, document_id: int) -> None:
        try:
            self.col.delete(expr=f"document_id == {document_id}")
            self.col.flush()
        except Exception:
            self._reconnect()
            self.col.delete(expr=f"document_id == {document_id}")
            self.col.flush()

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
