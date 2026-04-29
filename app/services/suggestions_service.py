from __future__ import annotations

import logging
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.services.llm_service import call_llm

logger = logging.getLogger(__name__)

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
_jinja = Environment(loader=FileSystemLoader(str(_PROMPTS_DIR)), autoescape=False)

_NUMBERED_RE = re.compile(r"^\s*\d+[\.\)]\s*(.+)", re.MULTILINE)


def _parse_suggestions(raw: str) -> list[str]:
    matches = _NUMBERED_RE.findall(raw)
    suggestions = [m.strip() for m in matches if m.strip()]
    return suggestions[:3]


async def generate_suggestions(
    question: str,
    answer: str,
    chunks: list[dict],
) -> list[str]:
    """Return up to 3 follow-up question suggestions for the current exchange."""
    template = _jinja.get_template("followup_prompt.j2")
    prompt = template.render(question=question, answer=answer, chunks=chunks)

    try:
        raw = await call_llm(prompt)
        suggestions = _parse_suggestions(raw)
        if suggestions:
            return suggestions
    except Exception as exc:
        logger.debug("Suggestions generation failed: %s", exc)

    return _static_fallback(question)


def _static_fallback(question: str) -> list[str]:
    """Return generic follow-ups when LLM is unavailable."""
    return [
        f"Can you give more detail on that?",
        f"What are the key limitations or exceptions?",
        f"How does this compare to alternatives?",
    ]
