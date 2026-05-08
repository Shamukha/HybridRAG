"""
Milvus recovery: drop the broken collection and re-ingest all 'ready' documents.

Run this when Milvus is stuck in a 'recovering' state and `col.load()` keeps
timing out. PostgreSQL chunks survive, but Milvus embeddings are rebuilt.

Usage:
    python -m scripts.milvus_recover

What it does:
  1. Drops the `rag_chunks_<dim>` collection in Milvus.
  2. Recreates it with the correct schema + HNSW index.
  3. For every Document with status='ready', re-runs ingestion from MinIO
     (parse → chunk → embed → upsert → persist new milvus_id).
  4. Wipes old DocumentChunk rows for each doc before re-ingesting (so
     milvus_id values stay consistent with the new collection).
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("milvus_recover")


async def _drop_collection() -> None:
    from pymilvus import connections, utility

    from app.core.config import get_settings

    settings = get_settings()
    connections.connect(host=settings.milvus_host, port=settings.milvus_port)

    name = settings.milvus_collection
    if utility.has_collection(name):
        logger.warning("Dropping broken Milvus collection %r…", name)
        utility.drop_collection(name)
        logger.info("Collection %r dropped.", name)
    else:
        logger.info("Collection %r does not exist — nothing to drop.", name)


async def _recreate_and_load() -> None:
    from app.rag.vector_store import invalidate_singleton, prewarm

    invalidate_singleton()
    prewarm()
    logger.info("Empty collection recreated and loaded.")


async def _reingest_all() -> None:
    from sqlalchemy import select, delete

    from app.db.models import Document, DocumentChunk
    from app.db.session import SessionLocal
    from app.workers.tasks import _ingest_async

    async with SessionLocal() as session:
        rows = await session.execute(
            select(Document).where(Document.status == "ready")
        )
        docs = list(rows.scalars().all())

    if not docs:
        logger.info("No 'ready' documents to re-ingest.")
        return

    logger.info("Re-ingesting %d documents…", len(docs))
    for i, d in enumerate(docs, 1):
        logger.info("[%d/%d] doc=%d filename=%r", i, len(docs), d.id, d.filename)
        try:
            # Wipe old chunk rows so re-ingestion has a clean slate
            async with SessionLocal() as session:
                await session.execute(
                    delete(DocumentChunk).where(DocumentChunk.document_id == d.id)
                )
                # Reset status so _ingest_async runs fresh
                doc = await session.get(Document, d.id)
                if doc:
                    doc.status = "pending"
                await session.commit()

            t0 = time.perf_counter()
            await _ingest_async(
                document_id=d.id,
                storage_key=d.storage_key,
                filename=d.filename,
                content_type=d.content_type,
                owner_id=d.owner_id,
                allowed_roles=d.allowed_roles or [],
            )
            logger.info(
                "[%d/%d] doc=%d done in %.0fms",
                i, len(docs), d.id, (time.perf_counter() - t0) * 1000,
            )
        except Exception as exc:
            logger.error("[%d/%d] doc=%d FAILED: %s", i, len(docs), d.id, exc)


async def main() -> None:
    logger.info("=== Milvus recovery starting ===")
    await _drop_collection()
    await _recreate_and_load()
    await _reingest_all()
    logger.info("=== Milvus recovery complete ===")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(130)
