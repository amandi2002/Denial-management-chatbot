"""Exact, versioned CARC / RARC / group-code lookup. Never answered from model memory."""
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

    @property
    def ref(self) -> str:
        return f"CODE:{self.code_type}:{self.code}"


def lookup_code(db: Session, code_type: str, code: str, as_of: dt.date | None = None) -> CodeLookup:
    code_type, code = code_type.upper(), code.strip().upper()
    recs = list(db.scalars(select(CodeRecord).where(CodeRecord.code_type == code_type, CodeRecord.code == code)))
    if not recs:
        return CodeLookup(code_type, code, False, note=f"{code_type} {code} is not in the loaded code tables. Verify against the official list.")
    # Prefer official records over development samples; then most recent effective version.
    recs.sort(key=lambda r: (r.verification_status == "official", r.effective_from or dt.date.min), reverse=True)
    rec = recs[0]
    note = None
    if as_of and rec.effective_from and as_of < rec.effective_from:
        note = f"Code record effective {rec.effective_from} is later than the reference date {as_of}."
    if as_of and rec.deactivated_on and as_of > rec.deactivated_on:
        note = f"Code was deactivated on {rec.deactivated_on}, before the reference date {as_of}; confirm the remittance wording."
    if rec.verification_status != "official":
        note = ((note + " ") if note else "") + "Description is an UNVERIFIED development sample, not the official X12 wording; verify before relying on it."
    return CodeLookup(code_type, code, True, rec.description, rec.verification_status, rec.version_label, rec.source_id,
                      rec.source_url, rec.effective_from, rec.deactivated_on, note)
