from __future__ import annotations

import re
from enum import Enum


class Intent(str, Enum):
    CASUAL = "casual"          # greetings, small talk, no retrieval needed
    ANALYTICS = "analytics"   # numerical/statistical queries on CSV/Excel data
    QUESTION = "question"      # default — factual RAG answer
    COMPARE = "compare"        # side-by-side comparison
    EXTRACT = "extract"        # list / enumerate items
    SUMMARIZE = "summarize"    # summarize a document or topic
    GENERATE = "generate"      # write / draft / create
    CODE = "code"              # code generation, explanation, debugging


# Pattern sets ordered by specificity (first match wins)
_PATTERNS: list[tuple[Intent, re.Pattern]] = [
    (Intent.ANALYTICS, re.compile(
        r"\b(total|sum|average|mean|median|maximum|minimum|"
        r"how many|percentage|percent|ratio|distribution|breakdown|"
        r"top \d+|bottom \d+|rank|sort by|group by|grouped by|"
        r"revenue|sales|profit|loss|growth|trend|"
        r"statistics|stats|analytics|aggregate|aggregation|"
        r"correlation|variance|std dev|standard deviation|"
        r"pivot|cross.tab|by (region|category|month|year|product|type|city|country|department))\b",
        re.I,
    )),
    (Intent.CASUAL, re.compile(
        r"^(hi+|hey+|hello+|howdy|yo+|sup|what'?s up|good (morning|afternoon|evening|night)|"
        r"how are (you|u)|how'?s it going|how do you do|nice to meet you|"
        r"thank(s| you)( so much| a lot)?|great|awesome|perfect|cool|okay|ok|got it|"
        r"bye+|goodbye|see you|cya|later|"
        r"what can you do|what (can|do) you (help|know)|who are you|what are you|"
        r"tell me about yourself|what'?s your name|are you an? (ai|bot|assistant)|"
        r"help( me)?|can you help( me)?)[.!?]*$",
        re.I,
    )),
    (Intent.CODE,      re.compile(
        r"\b(code|script|algorithm|debug|fix (the |this )?bug|implement|refactor|"
        r"write (a |the )?code|explain (the |this )?code|review (the |this )?code|generate (a |the )?code|"
        r"python|javascript|typescript|java|golang|go lang|rust|sql|bash|shell|html|css|react|api|"
        r"syntax error|traceback|exception|stack trace|how to code|snippet|"
        r"(write|create|build|define) (a |an |the )?(function|class|method|program)|"
        r"(function|class|method) (definition|declaration|implementation|signature|example)|"
        r"(python|javascript|typescript|java|sql|bash) (function|class|method|program))\b",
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
