from __future__ import annotations

import datetime as dt
import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import db_dep, runtime_dep
from app.config import get_app_config
from app.db.models import Chunk, IngestionJob, SourceRecord, SourceVersion, utcnow
from app.ingestion.fetcher import fetch_source_document
from app.ingestion.pipeline import ImportMetadata, delete_version, import_document, reindex_pending
from app.ingestion.report import source_report
from app.models.schemas import IngestionJobIn
from app.rules.codes import lookup_code
from app.security.uploads import UploadRejected
from app.services.runtime import Runtime

router = APIRouter(prefix="/api", tags=["knowledge base"])


@router.get("/sources")
def sources(db: Session = Depends(db_dep)):
    return source_report(db)


@router.get("/sources/{source_id}/documents")
def source_documents(source_id: str, db: Session = Depends(db_dep)):
    if db.get(SourceRecord, source_id) is None:
        raise HTTPException(404, "Unknown source")
    vs = db.scalars(select(SourceVersion).where(SourceVersion.source_id == source_id).order_by(SourceVersion.doc_id, SourceVersion.effective_from))
    return [{"version_id": v.version_id, "doc_id": v.doc_id, "title": v.title, "policy_number": v.policy_number, "payer": v.payer,
             "products": v.products, "jurisdictions": v.jurisdictions, "effective_from": v.effective_from, "effective_to": v.effective_to,
             "status": v.status, "license_status": v.license_status, "checksum": v.checksum, "retrieved_at": v.retrieved_at,
             "extraction_quality": v.extraction_quality, "extraction_notes": v.extraction_notes, "embedding_status": v.embedding_status,
             "chunks": len(v.chunks), "quarantined_chunks": sum(1 for c in v.chunks if c.injection_suspected),
             "source_url": v.source_url, "deadline_rules": v.deadline_rules, "topic": v.topic} for v in vs]


@router.post("/ingestion/import", status_code=201)
async def ingestion_import(file: UploadFile = File(...), metadata: str = Form(...), dry_run: bool = Form(False),
                           db: Session = Depends(db_dep), rt: Runtime = Depends(runtime_dep)):
    """Manual import of an approved local file into the POLICY knowledge base (never case data)."""
    try:
        meta = ImportMetadata.model_validate(json.loads(metadata))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(422, f"Invalid metadata: {exc}") from None
    limit = int(get_app_config().get("ingestion", {}).get("max_download_mb", 50)) * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "File too large")
    job = IngestionJob(kind="import", source_id=meta.source_id, dry_run=dry_run, status="running")
    db.add(job)
    db.flush()
    try:
        res = import_document(db, file.filename or "upload", data, meta, embedder=rt.embedder, vector_store=rt.vector_store, dry_run=dry_run)
    except UploadRejected as exc:
        res = None
        job.status, job.error = "failed", str(exc)
    except Exception as exc:
        res = None
        job.status, job.error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
    if res is not None:
        job.status = {"imported": "succeeded", "duplicate": "no_change", "dry_run": "succeeded"}.get(res.status, res.status)
        job.detail = json.loads(json.dumps(res.as_dict(), default=str))
    job.finished_at = utcnow()
    db.commit()
    if job.status == "failed" or job.status == "blocked":
        raise HTTPException(422, {"job_id": job.id, "status": job.status, "error": job.error, "detail": job.detail})
    return {**job.detail, "import_status": job.detail.get("status"), "job_id": job.id, "status": job.status}


@router.post("/ingestion/jobs", status_code=201)
def create_job(body: IngestionJobIn, db: Session = Depends(db_dep), rt: Runtime = Depends(runtime_dep)):
    job = IngestionJob(kind=body.kind, source_id=body.source_id, dry_run=body.dry_run, status="running")
    db.add(job)
    db.flush()
    try:
        if body.kind == "report":
            job.detail = {"sources": len(source_report(db))}
            job.status = "succeeded"
        elif body.kind == "reindex":
            if body.dry_run:
                pend = db.scalars(select(SourceVersion).where(SourceVersion.embedding_status != "done")).all()
                job.detail = {"would_embed_versions": len(pend), "embedder_available": bool(rt.embedder.available())}
                job.status = "succeeded"
            else:
                counts = reindex_pending(db, rt.embedder, rt.vector_store)
                job.detail = counts
                job.status = "succeeded" if not counts.get("failed") else "failed"
        elif body.kind == "fetch":
            if not body.source_id or not body.url:
                raise HTTPException(422, "fetch requires source_id and an explicit url")
            out = fetch_source_document(db, body.source_id, body.url, dry_run=body.dry_run, embedder=rt.embedder, vector_store=rt.vector_store)
            job.detail = json.loads(json.dumps(out.detail, default=str))
            job.status = {"imported": "succeeded", "duplicate": "no_change", "dry_run": "succeeded"}.get(out.status, out.status)
    except HTTPException:
        raise
    except Exception as exc:
        job.status, job.error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
    job.finished_at = utcnow()
    db.commit()
    return _job(job)


def _job(j: IngestionJob) -> dict:
    return {"id": j.id, "kind": j.kind, "source_id": j.source_id, "dry_run": j.dry_run, "status": j.status, "detail": j.detail,
            "error": j.error, "created_at": j.created_at.isoformat(), "finished_at": j.finished_at.isoformat() if j.finished_at else None}


@router.get("/ingestion/jobs")
def list_jobs(limit: int = 50, db: Session = Depends(db_dep)):
    return [_job(j) for j in db.scalars(select(IngestionJob).order_by(IngestionJob.id.desc()).limit(min(limit, 200)))]


@router.get("/ingestion/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(db_dep)):
    j = db.get(IngestionJob, job_id)
    if j is None:
        raise HTTPException(404, "Job not found")
    return _job(j)


@router.delete("/sources/versions/{version_id}", status_code=200)
def remove_version(version_id: str, db: Session = Depends(db_dep), rt: Runtime = Depends(runtime_dep)):
    if not delete_version(db, version_id, rt.vector_store):
        raise HTTPException(404, "Version not found")
    db.commit()
    return {"deleted": version_id}


@router.get("/evidence/{chunk_id}")
def evidence(chunk_id: str, db: Session = Depends(db_dep)):
    """Policy-index excerpt with provenance."""
    c = db.get(Chunk, chunk_id)
    if c is None:
        raise HTTPException(404, "Evidence not found in the policy index")
    v = c.version
    return {"chunk_id": c.chunk_id, "text": c.text, "section": c.section, "page_start": c.page_start, "page_end": c.page_end,
            "is_table": c.is_table, "quarantined": c.injection_suspected, "codes": c.codes,
            "version": {"version_id": v.version_id, "doc_id": v.doc_id, "source_id": v.source_id, "title": v.title, "policy_number": v.policy_number,
                        "publisher": v.publisher, "payer": v.payer, "products": v.products, "jurisdictions": v.jurisdictions,
                        "claim_types": v.claim_types, "effective_from": v.effective_from, "effective_to": v.effective_to, "status": v.status,
                        "license_status": v.license_status, "source_url": v.source_url, "retrieved_at": v.retrieved_at, "checksum": v.checksum}}


@router.get("/codes/{code_type}/{code}")
def code_lookup(code_type: str, code: str, as_of: dt.date | None = None, db: Session = Depends(db_dep)):
    from app.ingestion.code_tables import CODE_TYPES

    if code_type.upper() not in CODE_TYPES:
        raise HTTPException(422, f"code_type must be one of {', '.join(sorted(CODE_TYPES))}")
    lk = lookup_code(db, code_type, code, as_of)
    return lk.__dict__ | {"ref": lk.ref}
