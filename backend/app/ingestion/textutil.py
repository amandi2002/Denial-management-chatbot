"""Text helpers: token estimation, tokenization for BM25, exact identifier extraction."""
from __future__ import annotations

import re

_WORD = re.compile(r"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*")
_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "be", "by", "with",
    "this", "that", "as", "at", "it", "from", "was", "were", "if", "not", "no", "any", "all", "may",
    "will", "shall", "must", "can", "has", "have", "had", "which", "when", "what", "why", "how",
}

# Exact identifier patterns. CARC numbers are only taken with explicit context to avoid
# treating arbitrary numbers as codes.
_GROUP_CARC = re.compile(r"\b(CO|PR|OA|PI|CR)[\s\-]?(\d{1,3}|[A-Z]\d{1,2})\b")
_CARC_LABELED = re.compile(r"\b(?:CARC|reason code|adjustment reason code)\s*#?\s*(\d{1,3}|[A-Z]\d{1,2})\b", re.I)
_RARC = re.compile(r"\b(MA\d{2,3}|N\d{1,3}|M\d{1,3})\b")
_HCPCS = re.compile(r"\b([A-V]\d{4}|\d{4}[0-9FTU])\b")
_ICD10 = re.compile(r"\b([A-TV-Z]\d{2}\.[0-9A-Z]{1,4})\b")
_MODIFIER = re.compile(r"\b(?:modifier|mod)\s*[-:]?\s*([0-9]{2}|[A-Z][A-Z0-9])\b", re.I)
_POLICY_NO = re.compile(r"\b((?:SYN|LCD|NCD|CPB|MP|L|A)[\-]?\d{2,6}(?:[\-.]\d{1,4})?)\b")


def estimate_tokens(text: str) -> int:
    # ~0.75 words/token for English policy prose; good enough for chunk sizing.
    return max(1, int(len(text.split()) * 1.33))


def tokenize(text: str) -> list[str]:
    return [t for t in (w.lower() for w in _WORD.findall(text or "")) if t not in _STOP and len(t) > 1]


def extract_codes(text: str) -> list[str]:
    """Return normalized identifiers like 'CARC:197', 'GROUP:CO', 'RARC:N130', 'HCPCS:64483'."""
    t = text or ""
    found: set[str] = set()
    for g, c in _GROUP_CARC.findall(t):
        found.add(f"GROUP:{g.upper()}")
        found.add(f"CARC:{c.upper()}")
    for c in _CARC_LABELED.findall(t):
        found.add(f"CARC:{c.upper()}")
    for r in _RARC.findall(t):
        found.add(f"RARC:{r.upper()}")
    for h in _HCPCS.findall(t):
        found.add(f"HCPCS:{h.upper()}")
    for i in _ICD10.findall(t):
        found.add(f"ICD10:{i.upper()}")
    for m in _MODIFIER.findall(t):
        found.add(f"MOD:{m.upper()}")
    for p in _POLICY_NO.findall(t):
        found.add(f"POLICY:{p.upper()}")
    return sorted(found)


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def slugify(text: str, max_len: int = 60) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text or "").strip("-").lower()
    return s[:max_len] or "untitled"
