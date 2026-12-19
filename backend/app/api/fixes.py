from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import db_dep
from app.config import get_settings
from app.db.models import PastFix
from app.ingestion.code_tables import load_past_fixes
from app.models.schemas import FixIn
from app.security.phi_guard import PHIRejected, enforce_no_phi
from app.services.fixes import OUTCOME_LABEL
from app.services.query_parser import canonical_payer

router = APIRouter(prefix="/api", tags=["past fixes"])


def _fix(f: PastFix) -> dict:
    return {"id": f.id, "fix_ref": f.fix_ref, "payer": f.payer, "plan_type": f.plan_type, "state": f.state, "group_code": f.group_code,
            "carc": f.carc, "rarcs": f.rarcs or [], "category": f.category, "root_cause": f.root_cause, "fix_applied": f.fix_applied,
            "documents_used": f.documents_used, "outcome": f.outcome, "outcome_label": OUTCOME_LABEL.get(f.outcome, f.outcome),
            "resolved_on": f.resolved_on.isoformat() if f.resolved_on else None, "notes": f.notes, "data_origin": f.data_origin,
            "procedure": f.procedure, "diagnosis": f.diagnosis, "modifiers": list(f.modifiers or []), "workflow": f.workflow,
            "setting": f.setting, "service": f.service, "linked_note": f.linked_note}


@router.get("/fixes")
def list_fixes(q: str | None = None, carc: str | None = None, payer: str | None = None, db: Session = Depends(db_dep)):
    stmt = select(PastFix).order_by(PastFix.carc, PastFix.payer, PastFix.fix_ref)
    if carc:
        stmt = stmt.where(PastFix.carc == carc.strip().upper())
    if payer:
        stmt = stmt.where(PastFix.payer == (canonical_payer(payer) or payer))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(PastFix.root_cause.ilike(like), PastFix.fix_applied.ilike(like), PastFix.payer.ilike(like)))
    return [_fix(f) for f in db.scalars(stmt.limit(500))]


@router.post("/fixes", status_code=201)
def add_fix(body: FixIn, db: Session = Depends(db_dep)):
    try:
        enforce_no_phi([body.root_cause, body.fix_applied, body.documents_used, body.notes], get_settings().allow_real_phi)
    except PHIRejected as exc:
        raise HTTPException(422, str(exc)) from None
    n = (db.query(PastFix).count() or 0) + 1
    ref = f"FIX-{n:04d}"
    while db.scalar(select(PastFix).where(PastFix.fix_ref == ref)) is not None:
        n += 1
        ref = f"FIX-{n:04d}"
    f = PastFix(fix_ref=ref, payer=canonical_payer(body.payer) or body.payer.strip(), plan_type=body.plan_type,
                state=body.state.upper() if body.state else None, group_code=body.group_code.upper() if body.group_code else None,
                carc=body.carc.strip().upper(), rarcs=[r.strip().upper() for r in body.rarcs if r.strip()], category=body.category,
                root_cause=body.root_cause.strip(), fix_applied=body.fix_applied.strip(), documents_used=body.documents_used,
                outcome=body.outcome, resolved_on=body.resolved_on, notes=body.notes, data_origin="internal")
    db.add(f)
    db.commit()
    return _fix(f)


@router.post("/fixes/import", status_code=201)
async def import_fixes(file: UploadFile = File(...), data_origin: str = Form("internal"), db: Session = Depends(db_dep)):
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "File too large")
    name = (file.filename or "fixes.csv").lower()
    if not name.endswith((".csv", ".xlsx")):
        raise HTTPException(422, "Upload a .csv or .xlsx file")
    try:
        n = load_past_fixes(db, data, name, data_origin=data_origin)
    except ValueError as exc:  # includes PHIRejected
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"imported": n}


@router.delete("/fixes/{fix_id}", status_code=204)
def delete_fix(fix_id: int, db: Session = Depends(db_dep)):
    f = db.get(PastFix, fix_id)
    if f is None:
        raise HTTPException(404, "Fix not found")
    db.delete(f)
    db.commit()
