"""Heuristic guard against obvious direct identifiers while ALLOW_REAL_PHI=false.

This is a safety net for a synthetic-data environment, NOT a de-identification tool.
It cannot detect names or free-text clinical identifiers reliably. De-identification
must be validated through the organization's own process.
"""
from __future__ import annotations

import re

_PATTERNS: dict[str, re.Pattern[str]] = {
    "ssn": re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b"),
    "phone": re.compile(r"(?<!\d)(?:\(\d{3}\)\s?|\b\d{3}[-.\s])\d{3}[-.\s]\d{4}\b"),
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "dob_labeled": re.compile(r"\b(?:DOB|date of birth|birth ?date)\s*[:#]?\s*\d", re.I),
    "mrn_labeled": re.compile(r"\b(?:MRN|medical record (?:number|no\.?|#))\s*[:#]?\s*[A-Z0-9-]{4,}", re.I),
    "member_id_labeled": re.compile(r"\b(?:member|subscriber|policy holder)\s*(?:id|number|no\.?|#)\s*[:#]?\s*[A-Z0-9-]{5,}", re.I),
    "street_address": re.compile(
        r"\b\d{1,6}\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Boulevard|Blvd|Court|Ct)\b\.?"
    ),
}

# Synthetic fixtures use this marker so tests and demos are never confused with real data.
SYNTHETIC_MARKERS = ("SYNTH", "SYN-", "DEMO-", "TEST-")


def scan_for_phi(text: str | None) -> list[str]:
    """Return the identifier types detected (never the matched values)."""
    if not text:
        return []
    return [name for name, pat in _PATTERNS.items() if pat.search(text)]


def scan_many(values: list[str | None]) -> list[str]:
    found: set[str] = set()
    for v in values:
        found.update(scan_for_phi(v))
    return sorted(found)


class PHIRejected(ValueError):
    def __init__(self, kinds: list[str]):
        self.kinds = kinds
        super().__init__(
            "Possible direct identifiers detected ("
            + ", ".join(kinds)
            + "). This environment is configured for synthetic/de-identified data only "
            "(ALLOW_REAL_PHI=false). Remove identifiers and retry."
        )


def enforce_no_phi(values: list[str | None], allow_real_phi: bool) -> None:
    if allow_real_phi:
        return
    kinds = scan_many(values)
    if kinds:
        raise PHIRejected(kinds)
