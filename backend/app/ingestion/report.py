"""Truthful source coverage report: READY / MANUAL_REQUIRED / BLOCKED / FAILED / STALE / EMPTY."""
from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_app_config
from app.db.models import Chunk, CodeRecord, SourceRecord, SourceVersion, utcnow
from app.ingestion.registry import AUTOMATABLE_LICENSES

CODE_TABLE_SOURCES = {"X12-CARC": ("code_records", "CARC"), "X12-RARC": ("code_records", "RARC"), "X12-OTHER": ("code_records", "GROUP"),
                      "ICD10-CMS": ("code_records", "ICD-10-CM")}


def _structured_count(db: Session, source_id: str) -> int:
    if source_id not in CODE_TABLE_SOURCES:
        return 0
    return db.scalar(select(func.count()).select_from(CodeRecord).where(
        CodeRecord.source_id == source_id, CodeRecord.verification_status == "official")) or 0


def source_report(db: Session, today: dt.date | None = None) -> list[dict[str, Any]]:
    today = today or dt.date.today()
    stale_days = int(get_app_config().get("ingestion", {}).get("stale_after_days", 120))
    rows: list[dict[str, Any]] = []
    for src in db.scalars(select(SourceRecord).order_by(SourceRecord.priority, SourceRecord.source_id)):
        versions = list(db.scalars(select(SourceVersion).where(SourceVersion.source_id == src.source_id)))
        usable = [v for v in versions if v.license_status in {"permitted", "licensed", "manual"}]
        chunk_count = db.scalar(select(func.count()).select_from(Chunk).join(SourceVersion).where(SourceVersion.source_id == src.source_id)) or 0
        structured = _structured_count(db, src.source_id)
        eff_dates = [v.effective_from for v in versions if v.effective_from]
        latest = max((v.retrieved_at for v in versions), default=None)
        if src.license_status == "blocked":
            state = "BLOCKED"
        elif src.last_validation == "FAILED" and not usable:
            state = "FAILED"
        elif usable or structured:
            age = (utcnow() - latest).days if latest else 0
            state = "STALE" if (src.schedule != "none" and age > stale_days) else "READY"
        elif src.license_status in AUTOMATABLE_LICENSES and src.ingestion_method in {"http_download", "api"}:
            state = "EMPTY"
        elif src.license_status in {"manual"} or src.ingestion_method == "manual":
            state = "MANUAL_REQUIRED" if src.license_status != "unknown" else "BLOCKED"
        else:
            state = "BLOCKED"
        if state == "READY" and versions and all(v.extraction_quality == "needs_ocr" for v in versions):
            state = "FAILED"
        rows.append({
            "source_id": src.source_id,
            "title": src.title,
            "publisher": src.publisher,
            "url": src.url,
            "doc_role": src.doc_role,
            "priority": src.priority,
            "license_status": src.license_status,
            "ingestion_method": src.ingestion_method,
            "payer": src.payer,
            "state": state,
            "documents": len({v.doc_id for v in versions}),
            "versions": len(versions),
            "usable_versions": len(usable),
            "chunks": chunk_count,
            "structured_records": structured,
            "effective_range": [min(eff_dates).isoformat(), max(eff_dates).isoformat()] if eff_dates else None,
            "latest_refresh": latest.isoformat() if latest else None,
            "last_validation": src.last_validation,
            "last_error": src.last_error,
            "embedding_pending": sum(1 for v in versions if v.embedding_status != "done"),
            "extraction_issues": [v.version_id for v in versions if v.extraction_quality != "ok"],
            "notes": src.notes,
        })
    return rows
