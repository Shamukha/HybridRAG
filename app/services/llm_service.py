from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import AsyncIterator

import httpx
from jinja2 import Environment, FileSystemLoader

from app.core.config import get_settings

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
_jinja_env = Environment(loader=FileSystemLoader(str(_PROMPTS_DIR)), autoescape=False)


_DEFAULT_TEMPLATE = "rag_prompt.j2"

_INTENT_TEMPLATE_MAP: dict[str, str] = {
    "casual":   "casual_prompt.j2",
    "compare":  "compare_prompt.j2",
    "extract":  "extract_prompt.j2",
    "openqa":   "openqa_prompt.j2",
    "code":     "code_prompt.j2",
}


@lru_cache(maxsize=1)
def _http_client() -> httpx.AsyncClient:
    """Process-wide HTTP/2 keepalive client — avoids TCP+TLS handshake on every LLM call."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(connect=5.0, read=60.0, write=10.0, pool=5.0),
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=60.0),
    )


def render_prompt(
    question: str,
    chunks: list[dict],
    memory_messages: list[dict],
    intent: str = "question",
    project_instructions: str | None = None,
) -> str:
    template_name = _INTENT_TEMPLATE_MAP.get(intent, _DEFAULT_TEMPLATE)
    template = _jinja_env.get_template(template_name)
    return template.render(
        question=question,
        chunks=chunks,
        memory_messages=memory_messages,
        project_instructions=project_instructions,
    )


def render_analytics_prompt(
    question: str,
    analytics_context: str,
    memory_messages: list[dict],
    project_instructions: str | None = None,
) -> str:
    template = _jinja_env.get_template("analytics_prompt.j2")
    return template.render(
        question=question,
        analytics_context=analytics_context,
        memory_messages=memory_messages,
        project_instructions=project_instructions,
    )


_NVIDIA_ENDPOINT = "https://integrate.api.nvidia.com/v1/chat/completions"


def _build_endpoint() -> str | None:
    return _NVIDIA_ENDPOINT if get_settings().nvidia_api_key else None


def _context_fallback(prompt: str) -> str:
    marker = "## Retrieved Context"
    if marker in prompt:
        section = prompt.split(marker, 1)[1].split("##")[0].strip()
        return (
            "**Note:** The language model is temporarily unavailable. "
            "Here is the relevant context retrieved from your documents:\n\n" + section
        )
    return "The language model is currently unavailable. Please try again later."


def _build_payload(prompt: str) -> dict:
    settings = get_settings()
    is_code = "[CODE]" in prompt or "```" in prompt[:500]
    is_url = "Web Content" in prompt
    return {
        "model": settings.nvidia_model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 4096 if (is_code or is_url) else 2048,
        "temperature": 0.05 if is_code else 0.1,
        "stream": True,
    }


def _extract_delta(line: str) -> str:
    """Parse one SSE data line and return the token delta, or empty string."""
    if not line.startswith("data: ") or line == "data: [DONE]":
        return ""
    try:
        data = json.loads(line[6:])
        return data.get("choices", [{}])[0].get("delta", {}).get("content", "")
    except Exception:
        return ""


async def _stream_response(
    client: httpx.AsyncClient,
    endpoint: str,
    headers: dict,
    payload: dict,
    prompt: str,
) -> AsyncIterator[str]:
    async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
        if resp.status_code in (401, 403):
            await resp.aread()
            yield _context_fallback(prompt)
            return
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            delta = _extract_delta(line.strip())
            if delta:
                yield delta


async def stream_llm(prompt: str) -> AsyncIterator[str]:
    endpoint = _build_endpoint()
    if not endpoint:
        yield _context_fallback(prompt)
        return

    settings = get_settings()
    headers = {
        "Authorization": f"Bearer {settings.nvidia_api_key}",
        "Content-Type": "application/json",
    }
    try:
        async for token in _stream_response(_http_client(), endpoint, headers, _build_payload(prompt), prompt):
            yield token
    except Exception:
        yield _context_fallback(prompt)


async def call_llm(prompt: str) -> str:
    parts: list[str] = []
    async for token in stream_llm(prompt):
        parts.append(token)
    return "".join(parts)
