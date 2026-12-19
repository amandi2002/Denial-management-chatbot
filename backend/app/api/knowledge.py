"""Knowledge packages: workflow pickers and demonstration questions for the chat page, original
reference documents, and a manual reload."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import db_dep, runtime_dep
from app.db.models import PolicyNoteLink, ReferenceDocument
from app.knowledge import load_configured_packages, pcp_lab
from app.services.runtime import Runtime

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


@router.get("/catalog")
def catalog(db: Session = Depends(db_dep)):
    """Billing workflows, procedure codes, example claim lines, diagnoses, modifiers and suggested questions."""
    return pcp_lab.catalog(db)


@router.get("/references")
def references(db: Session = Depends(db_dep)):
    """Original publisher documents behind the policy summaries (kept outside the index)."""
    links: dict[str, list[str]] = {}
    for lk in db.scalars(select(PolicyNoteLink).order_by(PolicyNoteLink.note_id)):
        links.setdefault(lk.ref_id or "", []).append(lk.note_id)
    return [{"ref_id": r.ref_id, "package": r.package, "publisher": r.publisher, "reference": r.reference, "topic": r.topic,
             "version": r.version_label, "source_pages": r.source_pages, "file": r.file_path, "pdf_pages": r.pdf_pages, "url": r.url,
             "companion_url": r.companion_url, "file_status": r.file_status, "summaries": links.get(r.ref_id, [])}
            for r in db.scalars(select(ReferenceDocument).order_by(ReferenceDocument.ref_id))]


@router.post("/reload")
def reload(db: Session = Depends(db_dep), rt: Runtime = Depends(runtime_dep)):
    """Re-read the configured packages (incremental) and embed anything new."""
    results = load_configured_packages(db, embedder=rt.embedder, vector_store=rt.vector_store)
    db.commit()
    return results
