from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QueryLog


TOKEN_COST_PER_1K = 0.002


def estimate_cost(total_tokens: int) -> float:
    return round((total_tokens / 1000.0) * TOKEN_COST_PER_1K, 6)


async def log_query(
    session: AsyncSession,
    user_id: int | None,
    thread_id: str | None,
    latency_ms: float,
    prompt_tokens: int,
    completion_tokens: int,
    retrieval_count: int,
    error: str | None = None,
) -> None:
    total = prompt_tokens + completion_tokens
    row = QueryLog(
        user_id=user_id,
        thread_id=thread_id,
        latency_ms=latency_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total,
        retrieval_count=retrieval_count,
        cost_estimate=estimate_cost(total),
        error=error,
    )
    session.add(row)
    await session.commit()
