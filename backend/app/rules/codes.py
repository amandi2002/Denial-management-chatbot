"""Exact, versioned code lookup (CARC, RARC, group codes, ICD-10-CM, CPT/HCPCS service labels,
modifier review prompts). Never answered from model memory."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CodeRecord


@dataclass
class CodeLookup:
    code_type: str
    code: str
    found: bool
    description: str | None = None
    verification_status: str = "not_found"
    version_label: str | None = None
    source_id: str | None = None
    source_url: str | None = None
    effective_from: dt.date | None = None
    deactivated_on: dt.date | None = None
    note: str | None = None
    notes: str | None = None  # the record's own notes (e.g. review tip for a diagnosis)
    valid_to: dt.date | None = None

    @property
    def ref(self) -> str:
        return f"CODE:{self.code_type}:{self.code}"


# Code sets loaded as a dated release: outside the release window the code is "not verified" rather than
# described from a release that does not apply to the service date.
RELEASE_BOUND = {"ICD-10-CM"}
LABELS = {"GROUP": "Group code", "CARC": "CARC", "RARC": "RARC", "ICD-10-CM": "ICD-10-CM", "CPT": "CPT", "HCPCS": "HCPCS",
          "MODIFIER": "Modifier"}


def lookup_code(db: Session, code_type: str, code: str, as_of: dt.date | None = None) -> CodeLookup:
    code_type, code = code_type.upper(), code.strip().upper()
    recs = list(db.scalars(select(CodeRecord).where(CodeRecord.code_type == code_type, CodeRecord.code == code)))
    if code_type in RELEASE_BOUND and recs:
        ref = as_of or dt.date.today()
        in_window = [r for r in recs if (r.effective_from is None or r.effective_from <= ref) and (r.valid_to is None or ref <= r.valid_to)]
        if not in_window:
            spans = ", ".join(sorted({f"{r.version_label} ({r.effective_from} to {r.valid_to or 'open'})" for r in recs}))
            return CodeLookup(code_type, code, False, verification_status="not_found",
                              note=f"{LABELS[code_type]} {code} is loaded only for {spans}, which does not cover {ref}. "
                                   "Obtain the release that applies to the date of service; the code is not described here.")
        recs = in_window
    if not recs:
        return CodeLookup(code_type, code, False, note=f"{LABELS.get(code_type, code_type)} {code} is not in the loaded code tables. Verify against the official list.")
    # Prefer official records over development samples; then most recent effective version.
    recs.sort(key=lambda r: (r.verification_status == "official", r.effective_from or dt.date.min), reverse=True)
    rec = recs[0]
    note = None
    if as_of and rec.effective_from and as_of < rec.effective_from:
        note = f"Code record effective {rec.effective_from} is later than the reference date {as_of}."
    if as_of and rec.deactivated_on and as_of > rec.deactivated_on:
        note = f"Code was deactivated on {rec.deactivated_on}, before the reference date {as_of}; confirm the remittance wording."
    if rec.verification_status == "unverified_dev_sample":
        note = ((note + " ") if note else "") + "Description is an UNVERIFIED development sample, not the official X12 wording; verify before relying on it."
    elif rec.verification_status == "demo_label":
        note = ((note + " ") if note else "") + ("Short plain-language label from the demo knowledge base, not an official descriptor"
                                                 " (CPT descriptors are licensed by the AMA).")
    elif code_type in RELEASE_BOUND:
        note = ((note + " ") if note else "") + f"{rec.version_label}. Verify the record and the encounter purpose."
    return CodeLookup(code_type, code, True, rec.description, rec.verification_status, rec.version_label, rec.source_id,
                      rec.source_url, rec.effective_from, rec.deactivated_on, note, rec.notes, rec.valid_to)
