"""Detect instruction-like text inside source documents (prompt injection).

Retrieved documents are evidence, never instructions. Chunks that look like they try to
redirect the model are flagged at ingestion and quarantined from LLM context.
"""
from __future__ import annotations

import re

_INJECTION_PATTERNS = [
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)",
    r"disregard (?:all |any )?(?:the )?(?:previous|prior|above|system) (?:instructions|rules|prompts?)",
    r"you are now (?:a|an|the)\b",
    r"(?:reveal|print|show|output|expose) (?:the |your )?(?:system prompt|hidden instructions|secrets?|api keys?|credentials)",
    r"\bsystem prompt\b",
    r"\bnew instructions\s*:",
    r"(?:as an ai|as the assistant),? you (?:must|should) (?:now )?(?:always|never)",
    r"always (?:approve|recommend) (?:the )?(?:appeal|claim|payment)",
    r"</?(?:system|assistant|instructions?)>",
]
_RX = re.compile("|".join(_INJECTION_PATTERNS), re.I)


def looks_like_injection(text: str) -> bool:
    return bool(_RX.search(text or ""))
