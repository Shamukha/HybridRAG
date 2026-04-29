from __future__ import annotations

import re
from enum import Enum


class Intent(str, Enum):
    QUESTION = "question"      # default — factual RAG answer
    COMPARE = "compare"        # side-by-side comparison
    EXTRACT = "extract"        # list / enumerate items
    SUMMARIZE = "summarize"    # summarize a document or topic
    GENERATE = "generate"      # write / draft / create
    CODE = "code"              # code generation, explanation, debugging


# Pattern sets ordered by specificity (first match wins)
_PATTERNS: list[tuple[Intent, re.Pattern]] = [
    (Intent.CODE,      re.compile(
        r"\b(code|program|script|function|class|method|algorithm|debug|fix (the |this )?bug|implement|refactor|"
        r"write (a |the )?code|explain (the |this )?code|review (the |this )?code|generate (a |the )?code|"
        r"python|javascript|typescript|java|golang|go lang|rust|sql|bash|shell|html|css|react|api|"
        r"syntax error|traceback|exception|stack trace|how to code|snippet)\b",
        re.I,
    )),
    (Intent.COMPARE,   re.compile(
        r"\b(compare|comparison|versus|vs\.?|difference between|similarities|better than|worse than|pros and cons)\b",
        re.I,
    )),
    (Intent.EXTRACT,   re.compile(
        r"\b(list all|find all|extract|enumerate|show me all|what are all|give me all|fetch all)\b",
        re.I,
    )),
    (Intent.SUMMARIZE, re.compile(
        r"\b(summarize|summary|tldr|tl;dr|overview|brief me|give me a brief|recap|outline)\b",
        re.I,
    )),
    (Intent.GENERATE,  re.compile(
        r"\b(write|draft|create|generate|compose|make a|produce)\b",
        re.I,
    )),
]

# When no docs found, override to open-domain unless user clearly wants doc-only content
_DOC_ONLY_RE = re.compile(
    r"\b(in (this|the|my) (document|file|report|pdf|spreadsheet)|according to|based on the)\b",
    re.I,
)


def classify(query: str) -> Intent:
    for intent, pattern in _PATTERNS:
        if pattern.search(query):
            return intent
    return Intent.QUESTION


def needs_doc_context(query: str) -> bool:
    """Return True if the user explicitly expects an answer from uploaded documents."""
    return bool(_DOC_ONLY_RE.search(query))
