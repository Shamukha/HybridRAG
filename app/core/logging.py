import logging
import time
import uuid

import structlog
from fastapi import Request


structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ]
)

logger = structlog.get_logger(__name__)


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO)


async def logging_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    start = time.perf_counter()
    try:
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            "request_complete",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            latency_ms=elapsed_ms,
        )
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception as exc:  # pragma: no cover
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.exception(
            "request_error",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            latency_ms=elapsed_ms,
            error=str(exc),
        )
        raise
