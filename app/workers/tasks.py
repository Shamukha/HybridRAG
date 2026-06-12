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
    team_id: str | None = None,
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
                team_id=team_id,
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


def _parse_and_chunk(
    content: bytes,
    filename: str,
    content_type: str,
    source_meta: dict,
    document_id: int,
) -> tuple[list, list | None, bool]:
    """
    Parse raw bytes and return (chunks, pages_or_None, is_data).
    Raises ValueError with a reason string when content is empty or un-parseable.
    """
    from app.rag.chunking import build_chunks, build_chunks_from_pages
    from app.services.parser_service import parse_bytes, parse_pdf_pages

    is_pdf = filename.lower().endswith(".pdf") or "pdf" in (content_type or "").lower()
    is_data = filename.lower().endswith((".csv", ".xlsx", ".xls"))

    if is_pdf:
        pages = parse_pdf_pages(content)
        has_text = any(t.strip() for _, t in pages)
        logger.info("[INGEST:PARSE] doc=%d pdf pages=%d has_text=%s", document_id, len(pages), has_text)
        if not has_text:
            raise ValueError("empty_content")
        return build_chunks_from_pages(pages, source_meta), pages, is_data

    text = parse_bytes(content, filename, content_type)
    logger.info("[INGEST:PARSE] doc=%d text=%d chars", document_id, len(text))
    if not text.strip():
        raise ValueError("empty_content")
    return build_chunks(text, source_meta), None, is_data


async def _ingest_async(
    document_id: int,
    storage_key: str,
    filename: str,
    content_type: str,
    owner_id: int,
    allowed_roles: list[str],
    team_id: str | None = None,
) -> dict:
    from app.db.models import Document, DocumentChunk
    from app.db.session import SessionLocal
    from app.rag.embeddings import embed_texts
    from app.rag.vector_store import MilvusVectorStore
    from app.services.storage_service import MinioStorage

    start = time.perf_counter()
    logger.info(
        "[INGEST:START] doc=%d filename=%r content_type=%r owner=%d",
        document_id, filename, content_type, owner_id,
    )

    async with SessionLocal() as session:
        doc = await session.get(Document, document_id)
        if not doc:
            raise ValueError(f"Document {document_id} not found")

        doc.status = "processing"
        await session.commit()
        logger.info("[INGEST:STATUS] doc=%d → processing", document_id)

        try:
            # ── Step 1: Fetch from MinIO ──────────────────────────────────────
            t0 = time.perf_counter()
            content = MinioStorage().get_bytes(storage_key)
            logger.info(
                "[INGEST:FETCH] doc=%d storage_key=%r size=%d bytes in %.0fms",
                document_id, storage_key, len(content), (time.perf_counter() - t0) * 1000,
            )

            source_meta = {
                "filename": filename,
                "document_id": document_id,
                "owner_user_id": owner_id,
            }

            # ── Step 2: Parse + chunk ─────────────────────────────────────────
            t0 = time.perf_counter()
            try:
                # _parse_and_chunk returns (chunks, pdf_pages_or_None, is_data)
                chunks, pdf_pages, is_data = _parse_and_chunk(
                    content, filename, content_type, source_meta, document_id
                )
            except ValueError as exc:
                reason = str(exc)
                doc.status = "failed"
                await session.commit()
                logger.warning("[INGEST:FAIL] doc=%d reason=%s", document_id, reason)
                return {"document_id": document_id, "status": "failed", "reason": reason}

            if not chunks:
                doc.status = "failed"
                await session.commit()
                logger.warning("[INGEST:FAIL] doc=%d reason=no_chunks_after_parsing", document_id)
                return {"document_id": document_id, "status": "failed", "reason": "no_chunks"}

            logger.info(
                "[INGEST:CHUNK] doc=%d chunks=%d avg_tokens=%.0f in %.0fms",
                document_id, len(chunks),
                sum(len(c.text.split()) for c in chunks) / len(chunks),
                (time.perf_counter() - t0) * 1000,
            )

            # ── Step 3: Embed (CPU-bound → thread pool) ───────────────────────
            t0 = time.perf_counter()
            vectors = await asyncio.to_thread(embed_texts, [c.text for c in chunks])
            logger.info(
                "[INGEST:EMBED] doc=%d vectors=%d dim=%d in %.0fms",
                document_id, len(vectors), len(vectors[0]) if vectors else 0,
                (time.perf_counter() - t0) * 1000,
            )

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

            # ── Step 4: Milvus upsert (with timeout) + keyword extraction ─────
            # Both run concurrently; Milvus upsert has a timeout to prevent
            # indefinite hangs if the gRPC channel stalls.
            logger.info("[INGEST:MILVUS] doc=%d starting upsert for %d chunks", document_id, len(chunks))
            t0 = time.perf_counter()
            store = MilvusVectorStore()
            milvus_ids = None
            keywords = []

            # Route every chunk from this document into the owner's dedicated
            # partition ("u_{owner_id}").  The partition is created on-demand by
            # upsert() if it doesn't exist yet, so no pre-registration is needed
            # when a new user uploads their first document.
            from app.rag.vector_store import _team_partition, _user_partition
            doc_partition = _team_partition(team_id) if team_id else _user_partition(owner_id)

            try:
                milvus_upsert_task = asyncio.to_thread(store.upsert, vectors, payloads, doc_partition)
                keywords_task = _extract_keywords(chunks)
                milvus_ids, keywords = await asyncio.wait_for(
                    asyncio.gather(milvus_upsert_task, keywords_task),
                    timeout=90.0,
                )
                logger.info(
                    "[INGEST:MILVUS:SUCCESS] doc=%d upsert complete in %.0fms — %d chunks stored, %d keywords",
                    document_id, (time.perf_counter() - t0) * 1000, len(milvus_ids), len(keywords),
                )
            except asyncio.TimeoutError as exc:
                elapsed_ms = (time.perf_counter() - t0) * 1000
                logger.error(
                    "[INGEST:MILVUS:TIMEOUT] doc=%d upsert timed out after %.0fms (>90s) — "
                    "reconnecting and retrying once", document_id, elapsed_ms
                )
                store._reconnect()
                t0_retry = time.perf_counter()
                try:
                    milvus_ids = await asyncio.wait_for(
                        asyncio.to_thread(store.upsert, vectors, payloads),
                        timeout=60.0,
                    )
                    elapsed_retry = (time.perf_counter() - t0_retry) * 1000
                    logger.info(
                        "[INGEST:MILVUS:RETRY_SUCCESS] doc=%d retry succeeded in %.0fms — %d chunks stored",
                        document_id, elapsed_retry, len(milvus_ids),
                    )
                except asyncio.TimeoutError as exc2:
                    elapsed_retry = (time.perf_counter() - t0_retry) * 1000
                    logger.error(
                        "[INGEST:MILVUS:RETRY_TIMEOUT] doc=%d retry also timed out after %.0fms — marking failed",
                        document_id, elapsed_retry, exc_info=True
                    )
                    doc.status = "failed"
                    doc.metadata_json = {
                        **(doc.metadata_json or {}),
                        "error": "Milvus upsert timeout",
                        "failed_at_step": "milvus_upsert",
                    }
                    await session.commit()
                    logger.error(
                        "[INGEST:FAIL] doc=%d status=failed reason=milvus_timeout",
                        document_id,
                    )
                    return {"document_id": document_id, "status": "failed", "reason": "milvus_timeout"}
                except Exception as exc2:
                    logger.error(
                        "[INGEST:MILVUS:ERROR] doc=%d unexpected error in retry: %s (type: %s)",
                        document_id, exc2, type(exc2).__name__, exc_info=True
                    )
                    doc.status = "failed"
                    doc.metadata_json = {
                        **(doc.metadata_json or {}),
                        "error": f"Milvus error: {str(exc2)[:200]}",
                        "failed_at_step": "milvus_upsert",
                    }
                    await session.commit()
                    return {"document_id": document_id, "status": "failed", "reason": "milvus_error"}
            except Exception as exc:
                logger.error(
                    "[INGEST:MILVUS:ERROR] doc=%d unexpected error during upsert: %s (type: %s)",
                    document_id, exc, type(exc).__name__, exc_info=True
                )
                doc.status = "failed"
                doc.metadata_json = {
                    **(doc.metadata_json or {}),
                    "error": f"Upsert error: {str(exc)[:200]}",
                    "failed_at_step": "milvus_upsert",
                }
                await session.commit()
                return {"document_id": document_id, "status": "failed", "reason": "upsert_error"}

            # Ensure we have milvus_ids before continuing
            if milvus_ids is None:
                logger.error("[INGEST:FAIL] doc=%d milvus_ids is None after upsert", document_id)
                doc.status = "failed"
                doc.metadata_json = {
                    **(doc.metadata_json or {}),
                    "error": "Milvus upsert returned no IDs",
                    "failed_at_step": "milvus_upsert",
                }
                await session.commit()
                return {"document_id": document_id, "status": "failed", "reason": "no_milvus_ids"}

            # ── Step 5: Persist chunk metadata to PostgreSQL ──────────────────
            t0 = time.perf_counter()
            try:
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
                await session.flush()
                logger.info(
                    "[INGEST:POSTGRES] doc=%d persisted %d chunks in %.0fms",
                    document_id, len(chunks), (time.perf_counter() - t0) * 1000,
                )
            except Exception as exc:
                logger.error(
                    "[INGEST:POSTGRES:ERROR] doc=%d failed to persist chunks: %s (type: %s)",
                    document_id, exc, type(exc).__name__, exc_info=True
                )
                doc.status = "failed"
                doc.metadata_json = {
                    **(doc.metadata_json or {}),
                    "error": f"Database persist error: {str(exc)[:200]}",
                    "failed_at_step": "postgres_persist",
                }
                await session.commit()
                return {"document_id": document_id, "status": "failed", "reason": "persist_error"}

            elapsed = round((time.perf_counter() - start) * 1000, 2)
            summary_text = " ".join(c.text[:200] for c in chunks[:3]).strip()[:500]

            doc.status = "ready"
            doc.metadata_json = {
                **(doc.metadata_json or {}),
                "chunk_count": len(chunks),
                "ingestion_ms": elapsed,
                "page_count": len(pdf_pages) if pdf_pages is not None else None,
                "document_type": "data" if is_data else "document",
                "summary": summary_text,
                "keywords": keywords,
            }
            await session.commit()
            logger.info(
                "[INGEST:STATUS:READY] doc=%d status=ready chunks=%d keywords=%d total_ms=%.0f",
                document_id, len(chunks), len(keywords), elapsed,
            )
            logger.info("[INGEST:DONE] doc=%d successfully ingested in %.0fms", document_id, elapsed)
            return {"document_id": document_id, "chunk_count": len(chunks), "status": "ready"}

        except Exception as exc:
            logger.error(
                "[INGEST:OUTER_ERROR] doc=%d outer exception: %s (type: %s) — marking failed",
                document_id, exc, type(exc).__name__, exc_info=True
            )
            try:
                doc.status = "failed"
                doc.metadata_json = {
                    **(doc.metadata_json or {}),
                    "error": f"Unexpected error: {str(exc)[:200]}",
                }
                await session.commit()
            except Exception as commit_exc:
                logger.error(
                    "[INGEST:COMMIT_ERROR] doc=%d failed to commit failed status: %s",
                    document_id, commit_exc, exc_info=True
                )
            raise
