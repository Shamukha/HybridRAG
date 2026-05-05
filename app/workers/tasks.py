from __future__ import annotations

import asyncio
import logging
import re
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


async def _extract_keywords(chunks) -> list[str]:
    """
    Extract 20-30 keywords/keyphrases from a representative document sample.
    Samples evenly across all chunks so large documents get full coverage.
    Runs concurrently with the Milvus upsert — adds zero wall-clock time.
    """
    from app.services.llm_service import call_llm

    # Sample up to 8 chunks spread evenly across the document
    if len(chunks) <= 8:
        sampled = chunks
    else:
        step = len(chunks) // 8
        sampled = [chunks[i] for i in range(0, len(chunks), step)][:8]

    sample_text = "\n\n".join(c.text[:600] for c in sampled).strip()[:4000]
    prompt = (
        "Extract 20-30 important keywords and keyphrases from the document excerpt below.\n"
        "Include: topic terms, named entities (people, places, organisations), technical terms, "
        "key concepts, domain-specific nouns, and important 2-3 word phrases.\n"
        "Output ONLY a comma-separated list. No numbering, no explanations.\n\n"
        f"Document:\n{sample_text}\n\nKeywords:"
    )
    try:
        raw = await call_llm(prompt)
        keywords = [t.strip().lower() for t in re.split(r"[,\n]", raw) if t.strip()]
        return keywords[:30]
    except Exception:
        return []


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

            # Embed in a thread so the event loop stays responsive
            vectors = await asyncio.to_thread(embed_texts, [c.text for c in chunks])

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

            # Run Milvus upsert and keyword extraction concurrently.
            # Keyword extraction is an LLM call (~2-5s); Milvus upsert is IO-bound (~0.5-2s).
            # Overlapping them means keyword extraction is free in wall-clock time.
            store = MilvusVectorStore()
            milvus_ids, keywords = await asyncio.gather(
                asyncio.to_thread(store.upsert, vectors, payloads),
                _extract_keywords(chunks),
            )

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

            # Brief summary from first few chunks for semantic file selection
            summary_text = " ".join(c.text[:200] for c in chunks[:3]).strip()[:500]

            doc.status = "ready"
            doc.metadata_json = {
                **doc.metadata_json,
                "chunk_count": len(chunks),
                "ingestion_ms": elapsed,
                "page_count": len(pages) if is_pdf else None,
                "document_type": "data" if is_data else "document",
                "summary": summary_text,
                "keywords": keywords,  # pre-extracted for document-level BM25 routing
            }
            await session.commit()
            logger.info(
                "[INGEST] doc=%s chunks=%d keywords=%d elapsed_ms=%.0f",
                document_id, len(chunks), len(keywords), elapsed,
            )
            return {"document_id": document_id, "chunk_count": len(chunks), "status": "ready"}

        except Exception:
            doc.status = "failed"
            await session.commit()
            raise
