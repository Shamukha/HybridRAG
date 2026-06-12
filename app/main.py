import asyncio
import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# load_dotenv()  # exposes LANGCHAIN_* vars to os.environ so LangSmith auto-instruments

# import sentry_sdk
# from sentry_sdk.integrations.fastapi import FastApiIntegration
# from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
# from sentry_sdk.integrations.celery import CeleryIntegration
# from sentry_sdk.integrations.redis import RedisIntegration
# from sentry_sdk.integrations.logging import LoggingIntegration

# _sentry_dsn = os.getenv("SENTRY_DSN")
# if _sentry_dsn:
#     sentry_sdk.init(
#         dsn=_sentry_dsn,
#         environment=os.getenv("ENVIRONMENT", "development"),
#         traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
#         integrations=[
#             FastApiIntegration(),
#             SqlalchemyIntegration(),
#             CeleryIntegration(),
#             RedisIntegration(),
#             LoggingIntegration(level=logging.WARNING, event_level=logging.ERROR),
#         ],
#         send_default_pii=False,
#     )
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import logging_middleware, setup_logging
from app.db.init_db import init_db
from app.db.session import get_db
from app.services.cache_service import Cache
from app.services.health_service import check_db, check_milvus, check_minio, check_redis

settings = get_settings()
limiter = Limiter(key_func=get_remote_address)
logger = logging.getLogger(__name__)

#we use this prewarm models to start  ai models at startup, so the first user doesn't have to wait 5-10s for them to load. We also use it to pre-warm the Milvus collection, which can take ~30s on first access.
async def _prewarm_models() -> None:
    """Load embedding + reranker models in the background so the first query isn't 5–10 s slow."""
    from app.rag.embeddings import _get_model
    from app.rag.reranker import _get_reranker
    from app.rag.vector_store import prewarm as _prewarm_milvus

    loop = asyncio.get_event_loop()
    try:
        await loop.run_in_executor(None, _get_model)
        await loop.run_in_executor(None, _get_reranker)
        logger.info("Models pre-warmed and ready")
    except Exception as exc:
        logger.warning("Model pre-warm failed: %s", exc)

    # Eagerly load Milvus collection so the 30s recovery wait happens once at
    # startup — not on the first user request.
    try:
        await loop.run_in_executor(None, _prewarm_milvus)
        logger.info("Milvus pre-warmed and ready")
    except Exception as exc:
        logger.warning("Milvus pre-warm failed: %s", exc)


_background_tasks: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    await init_db()
    task = asyncio.create_task(_prewarm_models())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    yield


app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.middleware("http")(logging_middleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "http://localhost:3002",
        "http://127.0.0.1:3002",
        "http://localhost:3003",
        "http://127.0.0.1:3003",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:8501",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def redis_rate_limit(request: Request, call_next):
    ip = request.client.host if request.client else "unknown"
    minute_key = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    key = f"rl:{ip}:{minute_key}"
    try:
        cache = Cache().client
        current = cache.incr(key)
        if current == 1:
            cache.expire(key, 65)
        if current > settings.rate_limit_per_minute:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please slow down."},
            )
    except Exception:
        pass
    return await call_next(request)


app.include_router(api_router, prefix=settings.api_prefix)

ui_dir = Path(__file__).resolve().parent.parent / "ui"
if ui_dir.exists():
    app.mount("/ui", StaticFiles(directory=str(ui_dir)), name="ui")


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/health/deep")
async def deep_health_check(db: AsyncSession = Depends(get_db)):
    db_ok = await check_db(db)
    redis_ok = check_redis()
    minio_ok = check_minio()
    milvus_ok = check_milvus()
    overall = all([db_ok, redis_ok, minio_ok, milvus_ok])
    return {
        "status": "ok" if overall else "degraded",
        "checks": {
            "postgres": db_ok,
            "redis": redis_ok,
            "minio": minio_ok,
            "milvus": milvus_ok,
        },
    }


@app.get("/")
async def ui_index():
    index_path = ui_dir / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"status": "ui_not_found"}
