from __future__ import annotations

import asyncio
import logging
import time

from app.workers.celery_worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="app.workers.tasks.ingest_document",
    max_retries=3,
    default_retry_delay=30,
)
def ingest_document(
    self,
    document_id: int,
    storage_key: str,
    filename: str,
    content_type: str,
    owner_id: int,
    allowed_roles: list[str],
) -> dict:
    try:
        return asyncio.run(
            _ingest_async(
                document_id=document_id,
                storage_key=storage_key,
                filename=filename,
                content_type=content_type,
                owner_id=owner_id,
                allowed_roles=allowed_roles,
            )
        )
    except Exception as exc:
        logger.exception("Ingestion failed for document %s", document_id)
        raise self.retry(exc=exc)


async def _ingest_async(
    document_id: int,
    storage_key: str,
    filename: str,
    content_type: str,
    owner_id: int,
    allowed_roles: list[str],
) -> dict:
    from app.db.models import Document, DocumentChunk
    from app.db.session import SessionLocal
    from app.rag.chunking import build_chunks, build_chunks_from_pages
    from app.rag.embeddings import embed_texts
    from app.rag.vector_store import MilvusVectorStore
    from app.services.parser_service import parse_bytes, parse_pdf_pages
    from app.services.storage_service import MinioStorage

    start = time.perf_counter()

    async with SessionLocal() as session:
        doc = await session.get(Document, document_id)
        if not doc:
            raise ValueError(f"Document {document_id} not found")

        doc.status = "processing"
        await session.commit()

        try:
            content = MinioStorage().get_bytes(storage_key)

            source_meta = {
                "filename": filename,
                "document_id": document_id,
                "owner_user_id": owner_id,
            }

            is_pdf = filename.lower().endswith(".pdf") or "pdf" in (content_type or "").lower()
            is_data = filename.lower().endswith((".csv", ".xlsx", ".xls"))

            if is_pdf:
                pages = parse_pdf_pages(content)
                has_text = any(t.strip() for _, t in pages)
                if not has_text:
                    doc.status = "failed"
                    await session.commit()
                    return {"document_id": document_id, "status": "failed", "reason": "empty_content"}
                chunks = build_chunks_from_pages(pages, source_meta)
            else:
                text = parse_bytes(content, filename, content_type)
                if not text.strip():
                    doc.status = "failed"
                    await session.commit()
                    return {"document_id": document_id, "status": "failed", "reason": "empty_content"}
                chunks = build_chunks(text, source_meta)

            if not chunks:
                doc.status = "failed"
                await session.commit()
                return {"document_id": document_id, "status": "failed", "reason": "no_chunks"}

            # Embed (batched — batch size from settings)
            vectors = embed_texts([c.text for c in chunks])

            payloads = [
                {
                    "document_id": document_id,
                    "owner_user_id": owner_id,
                    "allowed_roles": allowed_roles,
                    "filename": filename,
                    "section_name": c.meta.get("section_name", ""),
                    "page_number": int(c.meta.get("page_number", 0)),
                    "content": c.text,
                }
                for c in chunks
            ]

            milvus_ids = MilvusVectorStore().upsert(vectors, payloads)

            for idx, (chunk, milvus_id) in enumerate(zip(chunks, milvus_ids)):
                session.add(DocumentChunk(
                    document_id=document_id,
                    chunk_index=idx,
                    content=chunk.text,
                    section_name=chunk.meta.get("section_name"),
                    page_number=int(chunk.meta.get("page_number", 0)),
                    metadata_json=chunk.meta,
                    milvus_id=milvus_id,
                ))

            elapsed = round((time.perf_counter() - start) * 1000, 2)

            # Build a brief semantic summary from the first few chunks so the
            # file selector can match queries to the right file via cosine similarity.
            summary_text = " ".join(c.text[:200] for c in chunks[:3]).strip()[:500]

            doc.status = "ready"
            doc.metadata_json = {
                **doc.metadata_json,
                "chunk_count": len(chunks),
                "ingestion_ms": elapsed,
                "page_count": len(pages) if is_pdf else None,
                "document_type": "data" if is_data else "document",
                "summary": summary_text,
            }
            await session.commit()
            return {"document_id": document_id, "chunk_count": len(chunks), "status": "ready"}

        except Exception:
            doc.status = "failed"
            await session.commit()
            raise


async def _auto_tag(chunks) -> list[str]:
    """Extract up to 6 topic tags from the first few chunks using the LLM."""
    import re
    from app.services.llm_service import call_llm

    sample = "\n\n".join(c.text[:400] for c in chunks)
    prompt = (
        "Extract exactly 5-6 short topic tags (1-3 words each) from the text below. "
        "Output only a comma-separated list of tags, nothing else.\n\n"
        f"Text:\n{sample}\n\nTags:"
    )
    try:
        raw = await call_llm(prompt)
        tags = [t.strip().lower() for t in re.split(r"[,\n]", raw) if t.strip()]
        return tags[:6]
    except Exception:
        return []
