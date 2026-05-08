from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.cache_service import Cache
from app.services.storage_service import MinioStorage


async def check_db(session: AsyncSession) -> bool:
    try:
        await session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def check_redis() -> bool:
    try:
        return bool(Cache().client.ping())
    except Exception:
        return False


def check_minio() -> bool:
    try:
        storage = MinioStorage()
        storage.client.list_buckets()
        return True
    except Exception:
        return False


def check_milvus() -> dict:
    try:
        from app.rag.vector_store import MilvusVectorStore
        store = MilvusVectorStore()
        return store.health_check()
    except Exception as exc:
        return {"error": str(exc), "healthy": False}
