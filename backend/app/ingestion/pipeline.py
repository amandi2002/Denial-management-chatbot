"""Import -> immutable raw snapshot -> parse -> normalize metadata -> chunk -> index.

Versions are immutable and identified by checksum. Re-importing identical bytes is a no-op.
Unknown metadata stays NULL; dates, plan applicability and identifiers are never guessed.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_app_config, get_settings
from app.db.models import Chunk, SourceDocument, SourceRecord, SourceVersion, StructuredRow, utcnow
from app.ingestion.chunker import chunk_document
from app.ingestion.parsers import parse_bytes
from app.ingestion.registry import manual_import_allowed
from app.ingestion.textutil import extract_codes, slugify
from app.security.injection import looks_like_injection
from app.security.uploads import validate_upload

log = logging.getLogger("denial_copilot.ingestion")

LICENSE_OK_FOR_RETRIEVAL = {"permitted", "licensed", "manual"}


class DeadlineRule(BaseModel):
    """A deadline stated by the governing document itself (e.g. appeal filing window)."""

    kind: str  # appeal | reconsideration | timely_filing | corrected_claim
    days: int = Field(gt=0, le=3650)
    trigger: str  # remittance_date | service_date | submission_date
    section: str | None = None
    # Denial categories the rule governs (e.g. an auth policy's appeal window applies to auth denials only).
    # Empty = the document states it applies to all denials for the plan.
    applies_to: list[str] = Field(default_factory=list)

    @field_validator("trigger")
    @classmethod
    def _trig(cls, v: str) -> str:
        if v not in {"remittance_date", "service_date", "submission_date"}:
            raise ValueError("trigger must be remittance_date, service_date or submission_date")
        return v


class ImportMetadata(BaseModel):
    source_id: str
    title: str | None = None
    policy_number: str | None = None
    publisher: str | None = None
    doc_role: str | None = None
    payer: str | None = None
    products: list[str] | None = None
    jurisdictions: list[str] | None = None
    claim_types: list[str] | None = None
    specialties: list[str] = Field(default_factory=list)
    topic: str | None = None
    effective_from: dt.date | None = None
    effective_to: dt.date | None = None
    publication_date: dt.date | None = None
    source_url: str | None = None
    license_status: str | None = None  # importer attestation: permitted | licensed | manual
    access_notes: str | None = None
    deadline_rules: list[DeadlineRule] = Field(default_factory=list)
    doc_key: str | None = None  # stable document key; takes precedence over policy_number for the doc_id

    @field_validator("products", "jurisdictions", "claim_types", "specialties", mode="before")
    @classmethod
    def _listify(cls, v: Any) -> Any:
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        return v


@dataclass
class ImportResult:
    status: str  # imported | duplicate | blocked | failed
    doc_id: str | None = None
    version_id: str | None = None
    chunks: int = 0
    structured_rows: int = 0
    quality: str | None = None
    embedding_status: str | None = None
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def compute_status(version: SourceVersion, siblings: list[SourceVersion], today: dt.date) -> str:
    if version.effective_from is None:
        return "unknown_effective"
    if version.effective_from > today:
        return "future"
    newer = [s for s in siblings if s.version_id != version.version_id and s.effective_from and version.effective_from < s.effective_from <= today]
    if newer:
        return "superseded"
    if version.effective_to and version.effective_to < today:
        return "retired"
    return "active"


def refresh_statuses(db: Session, doc_id: str, today: dt.date | None = None) -> None:
    today = today or dt.date.today()
    versions = list(db.scalars(select(SourceVersion).where(SourceVersion.doc_id == doc_id)))
    for v in versions:
        v.status = compute_status(v, versions, today)


def _merge_metadata(meta: ImportMetadata, front: dict[str, Any]) -> ImportMetadata:
    """Explicit metadata wins; document front matter fills gaps. Nothing is inferred."""
    data = {k: v for k, v in meta.model_dump(exclude_none=True).items() if v != []}
    for k, v in (front or {}).items():
        if k in ImportMetadata.model_fields and k not in data and v not in (None, ""):
            data[k] = v
    return ImportMetadata.model_validate(data)


def import_document(
    db: Session,
    filename: str,
    data: bytes,
    meta: ImportMetadata,
    *,
    embedder: Any = None,
    vector_store: Any = None,
    retrieved_url: str | None = None,
    http_metadata: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> ImportResult:
    settings = get_settings()
    cfg = get_app_config()
    src = db.get(SourceRecord, meta.source_id)
    if src is None:
        return ImportResult(status="failed", notes=[f"Unknown source_id '{meta.source_id}'. Add it to config/sources.yaml first."])
    ok, reason = manual_import_allowed(src)
    if not ok:
        return ImportResult(status="blocked", notes=[reason])

    up = validate_upload(filename, data, max_mb=cfg.get("ingestion", {}).get("max_download_mb", 50))
    parsed = parse_bytes(up.safe_name, data, settings.pdf_parser, cfg.get("ingestion", {}).get("min_chars_per_pdf_page", 40))
    meta = _merge_metadata(meta, parsed.front_matter)
    title = meta.title or parsed.front_matter.get("pdf_title") or parsed.front_matter.get("html_title") or Path(up.safe_name).stem
    # An explicit doc_key wins: two summaries of the same policy number are different documents, not versions.
    doc_key = meta.doc_key or meta.policy_number or slugify(title)
    doc_id = f"{src.source_id}:{slugify(doc_key, 80)}"
    version_id = f"{doc_id}@{up.sha256[:16]}"

    existing = db.get(SourceVersion, version_id)
    if existing is not None:
        return ImportResult(status="duplicate", doc_id=doc_id, version_id=version_id, notes=["Identical content already indexed; no change."])
    same_bytes = db.scalars(select(SourceVersion).where(SourceVersion.checksum == up.sha256)).first()
    if same_bytes is not None:
        return ImportResult(status="duplicate", doc_id=same_bytes.doc_id, version_id=same_bytes.version_id,
                            notes=[f"Identical bytes already indexed as {same_bytes.version_id}; not duplicated."])

    cc = cfg.get("chunking", {})
    drafts = chunk_document(parsed, cc.get("target_tokens", 400), cc.get("overlap_tokens", 60), cc.get("min_tokens", 40))
    if dry_run:
        return ImportResult(status="dry_run", doc_id=doc_id, version_id=version_id, chunks=len(drafts), quality=parsed.quality, notes=parsed.notes)
    if not drafts:
        return ImportResult(status="failed", doc_id=doc_id, notes=["No extractable text; document not indexed.", *parsed.notes])

    # Immutable raw snapshot
    raw_dir = settings.raw_dir / src.source_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{up.sha256[:16]}{up.extension}"
    if not raw_path.exists():
        raw_path.write_bytes(data)

    license_status = meta.license_status or src.license_status
    doc = db.get(SourceDocument, doc_id)
    if doc is None:
        doc = SourceDocument(doc_id=doc_id, source_id=src.source_id, title=title, policy_number=meta.policy_number)
        db.add(doc)
    version = SourceVersion(
        version_id=version_id,
        doc_id=doc_id,
        source_id=src.source_id,
        publisher=meta.publisher or src.publisher,
        title=title,
        policy_number=meta.policy_number,
        source_url=meta.source_url or retrieved_url or (src.url or None),
        doc_role=meta.doc_role or src.doc_role,
        payer=meta.payer or src.payer or "ANY",
        products=meta.products or list(src.products or ["ANY"]),
        jurisdictions=meta.jurisdictions or list(src.jurisdictions or ["ANY"]),
        claim_types=meta.claim_types or list(src.claim_types or ["ANY"]),
        specialties=meta.specialties,
        topic=meta.topic,
        effective_from=meta.effective_from,
        effective_to=meta.effective_to,
        publication_date=meta.publication_date,
        retrieved_at=utcnow(),
        license_status=license_status,
        checksum=up.sha256,
        raw_path=str(raw_path),
        content_type=up.content_type,
        http_metadata=http_metadata or {},
        access_notes=meta.access_notes,
        deadline_rules=[r.model_dump() for r in meta.deadline_rules],
        extraction_quality=parsed.quality,
        extraction_notes="; ".join(parsed.notes) or None,
    )
    db.add(version)
    db.flush()

    chunk_rows: list[Chunk] = []
    for i, d in enumerate(drafts):
        cid = hashlib.sha256(f"{version_id}#{i}".encode()).hexdigest()[:32]
        c = Chunk(
            chunk_id=cid,
            version_id=version_id,
            doc_id=doc_id,
            ordinal=i,
            page_start=d.page_start,
            page_end=d.page_end,
            section=(d.section or None) and d.section[:300],
            text=d.text,
            token_estimate=max(1, int(len(d.text.split()) * 1.33)),
            codes=sorted(set(extract_codes(d.text)) | ({f"POLICY:{meta.policy_number.upper()}"} if meta.policy_number else set())),
            is_table=d.is_table,
            injection_suspected=looks_like_injection(d.text),
        )
        chunk_rows.append(c)
        db.add(c)

    n_rows = 0
    for b in parsed.blocks:
        if b.is_table and b.rows:
            for ri, row in enumerate(b.rows):
                db.add(StructuredRow(version_id=version_id, sheet=b.sheet or b.section, row_index=ri,
                                     data={str(h): (row[j] if j < len(row) else "") for j, h in enumerate(b.header or [])}))
                n_rows += 1

    refresh_statuses(db, doc_id)
    notes = list(parsed.notes)
    flagged = sum(1 for c in chunk_rows if c.injection_suspected)
    if flagged:
        notes.append(f"{flagged} chunk(s) contain instruction-like text and are quarantined from model context.")
    if license_status not in LICENSE_OK_FOR_RETRIEVAL:
        notes.append(f"license_status '{license_status}': stored but excluded from retrieval until the license is confirmed.")
    from app.retrieval.hybrid import days_pattern

    for r in meta.deadline_rules:
        if not any(days_pattern(r.days).search(c.text) for c in chunk_rows):
            notes.append(f"deadline rule '{r.kind}: {r.days} days' is declared in metadata but no passage of the document states "
                         f"'{r.days} days'; no deadline will be asserted from it until that is corrected.")

    emb_status = embed_version(db, version, chunk_rows, embedder, vector_store)
    src.last_success_at = utcnow()
    db.flush()
    from app.retrieval.lexical import invalidate_lexical_cache

    invalidate_lexical_cache()
    return ImportResult(status="imported", doc_id=doc_id, version_id=version_id, chunks=len(chunk_rows),
                        structured_rows=n_rows, quality=parsed.quality, embedding_status=emb_status, notes=notes)


def embed_version(db: Session, version: SourceVersion, chunks: list[Chunk], embedder: Any, vector_store: Any) -> str:
    """Embed chunks into Qdrant. If the embedding model is unavailable, leave as pending."""
    if embedder is None or vector_store is None or not embedder.available():
        version.embedding_status = "pending"
        return "pending"
    try:
        vectors = embedder.embed([c.text for c in chunks])
        payloads = [
            (c.chunk_id, v, {"version_id": version.version_id, "doc_id": version.doc_id, "source_id": version.source_id,
                             "payer": version.payer, "codes": c.codes})
            for c, v in zip(chunks, vectors, strict=True)  # a short embedding batch must fail loudly, not misalign vectors
        ]
        vector_store.upsert(payloads)
        version.embedding_status = "done"
        version.embedding_model = embedder.name
        if version.extraction_notes:
            kept = [n for n in version.extraction_notes.split("; ") if n and not n.startswith("embedding failed")]
            version.extraction_notes = "; ".join(kept) or None
        return "done"
    except Exception as exc:
        # Policy text only (never case data), so the message is safe to keep and it is what an operator needs.
        reason = f"{type(exc).__name__}: {' '.join(str(exc).split())[:240]}"
        log.warning("embedding failed for %s: %s", version.version_id, reason)
        version.embedding_status = "failed"
        prior = [n for n in (version.extraction_notes or "").split("; ") if n and not n.startswith("embedding failed")]
        version.extraction_notes = "; ".join([*prior, f"embedding failed: {reason}"])
        return "failed"


def reindex_pending(db: Session, embedder: Any, vector_store: Any, rebuild: bool = False) -> dict[str, int]:
    if rebuild:
        vector_store.recreate()
        for v in db.scalars(select(SourceVersion)):
            v.embedding_status = "pending"
    counts = {"done": 0, "pending": 0, "failed": 0}
    for v in db.scalars(select(SourceVersion).where(SourceVersion.embedding_status != "done")).all():
        status = embed_version(db, v, list(v.chunks), embedder, vector_store)
        counts[status] = counts.get(status, 0) + 1
    db.flush()
    return counts


def delete_version(db: Session, version_id: str, vector_store: Any = None) -> bool:
    v = db.get(SourceVersion, version_id)
    if v is None:
        return False
    ids = [c.chunk_id for c in v.chunks]
    if vector_store is not None:
        vector_store.delete_chunks(ids)
    db.query(StructuredRow).filter(StructuredRow.version_id == version_id).delete()
    doc_id = v.doc_id
    db.delete(v)
    db.flush()
    refresh_statuses(db, doc_id)
    from app.retrieval.lexical import invalidate_lexical_cache

    invalidate_lexical_cache()
    return True
