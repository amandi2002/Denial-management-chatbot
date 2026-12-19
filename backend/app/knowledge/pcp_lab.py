"""Laboratory and Family Medicine knowledge package (PCP_and_Lab_Demo_V4).

What is loaded, and where it goes:

- Notes/*.md (21 independent summaries of 14 official publisher documents) -> policy index through the
  normal import pipeline (source PCP-LAB-V4, doc_role policy_summary), with payer, plan, jurisdiction,
  source URL, document number, version and page references. Checksum de-duplication; a corrected summary
  replaces the earlier version of the same note.
- Sources.csv (the 14 originals) -> reference_documents, checksum-verified against Originals/. The PDFs are
  supporting references only and are not indexed.
- Note_index.csv + */Policy_index.csv -> policy_note_links (summary -> original document, pages, workflows).
- DX_reference.csv -> code_records ICD-10-CM (CMS FY2027 October release, valid 2026-10-01..2027-03-31).
- */Codes.csv -> code_records CPT / HCPCS short service labels, one list per workflow.
- data/sample/pcp_lab_v4_modifiers.csv -> code_records MODIFIER review prompts (from the package guide p. 5).
- Sample_previous_fixes.csv (40 fictional cases) -> past_fixes with data_origin=synthetic and the claim-line
  keys used for exact case matching.

Nothing here infers coverage, outcomes or success rates; the cases are fictional and labelled as such.
"""
from __future__ import annotations

import csv
import hashlib
import io
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT
from app.db.models import CodeRecord, IngestionJob, PastFix, PolicyNoteLink, ReferenceDocument, SourceVersion, utcnow

log = logging.getLogger("denial_copilot.knowledge.pcp_lab")

SOURCE_ID = "PCP-LAB-V4"
PACKAGE = "PCP_and_Lab_Demo_V4"
WORKFLOWS = {"Laboratory": "Laboratory", "Family_Medicine": "Family medicine"}
CODE_VERSION_PREFIX = "PCP-LAB-V4"
MODIFIER_FILE = PROJECT_ROOT / "data" / "sample" / "pcp_lab_v4_modifiers.csv"
PUBLISHERS = {"BCBSTX": "Blue Cross and Blue Shield of Texas", "UHC": "UnitedHealthcare", "CMS": "Centers for Medicare & Medicaid Services"}
# How analysts name the three supported payer/plan combinations; used for generated example questions.
PAYER_LABELS = {("Blue Cross Blue Shield of Texas", "PPO"): "BCBS TX PPO", ("UnitedHealthcare", "PPO"): "UHC commercial PPO",
                ("Medicare", "Original Medicare FFS"): "Original Medicare"}


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@dataclass
class Package:
    root: Path
    cases: list[dict[str, str]] = field(default_factory=list)
    dx: list[dict[str, str]] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    note_index: list[dict[str, str]] = field(default_factory=list)
    workflow_notes: dict[str, set[str]] = field(default_factory=dict)
    workflow_codes: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    case_questions: list[dict[str, str]] = field(default_factory=list)
    demo_questions: list[dict[str, str]] = field(default_factory=list)


@lru_cache(maxsize=4)
def _load_cached(root: str, stamp: float) -> Package:  # noqa: ARG001 - stamp invalidates the cache when files change
    r = Path(root)
    pkg = Package(root=r, cases=_read(r / "Sample_previous_fixes.csv"), dx=_read(r / "DX_reference.csv"),
                  sources=_read(r / "Sources.csv"), note_index=_read(r / "Note_index.csv"),
                  case_questions=_read(r / "Case_questions.csv"), demo_questions=_read(r / "Demo_questions.csv"))
    for folder, wf in WORKFLOWS.items():
        pkg.workflow_notes[wf] = {row["Note"] for row in _read(r / folder / "Policy_index.csv")}
        pkg.workflow_codes[wf] = _read(r / folder / "Codes.csv")
    return pkg


def load_package(root: Path) -> Package:
    stamp = max((p.stat().st_mtime for p in root.glob("*.csv")), default=0.0)
    return _load_cached(str(root.resolve()), stamp)


def package_dir() -> Path | None:
    from app.knowledge import configured_packages

    for p in configured_packages(for_loading=False):
        if p.get("loader") == "pcp_lab_v4" and p["dir"].is_dir():
            return p["dir"]
    return None


# ------------------------------------------------------------------------------------------------ loading
def _sync_codes(db: Session, code_type: str, version_label: str, rows: list[dict[str, Any]], *, source_id: str,
                license_status: str, verification_status: str) -> str:
    """Rewrite one code list only when its content changed. Returns unchanged | loaded."""
    from app.ingestion.code_tables import load_code_records

    have = {(r.code, r.description, r.notes or "", str(r.effective_from or ""), str(r.valid_to or ""), r.source_url or "")
            for r in db.scalars(select(CodeRecord).where(CodeRecord.code_type == code_type, CodeRecord.version_label == version_label))}
    want = {(r["code"].upper(), r["description"], r.get("notes") or "", r.get("effective_from") or "", r.get("valid_to") or "",
             r.get("source_url") or "") for r in rows}
    if have == want:
        return "unchanged"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["code", "description", "notes", "effective_from", "valid_to", "source_url"])
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in w.fieldnames})
    load_code_records(db, buf.getvalue().encode(), "codes.csv", code_type=code_type, version_label=version_label, source_id=source_id,
                      license_status=license_status, verification_status=verification_status, replace=True)
    return "loaded"


def _load_codes(db: Session, pkg: Package) -> dict[str, str]:
    out: dict[str, str] = {}
    dx_rows = [{"code": r["dx"], "description": r["description"],
                "notes": f"Review tip (knowledge-base guidance, not a coding rule): {r['review']}",
                "effective_from": r["valid_from"], "valid_to": r["valid_to"], "source_url": r["source"]} for r in pkg.dx]
    labels = {r["publication"] for r in pkg.dx}
    version = labels.pop() if len(labels) == 1 else "ICD-10-CM release (see records)"
    out["ICD-10-CM"] = _sync_codes(db, "ICD-10-CM", version, dx_rows, source_id="ICD10-CMS", license_status="permitted",
                                   verification_status="official")
    for wf, rows in pkg.workflow_codes.items():
        for ctype in ("CPT", "HCPCS"):
            sel = [r for r in rows if (r["code"][:1].isdigit()) == (ctype == "CPT")]
            recs = [{"code": r["code"], "description": r["service"],
                     "notes": f"{wf} workflow. Example settings: {r.get('example_settings') or 'not stated'}. "
                              f"Related review notes: {r.get('policy_notes') or 'none'}."} for r in sel]
            out[f"{ctype} {wf}"] = _sync_codes(db, ctype, f"{CODE_VERSION_PREFIX} {wf}", recs, source_id=SOURCE_ID,
                                               license_status="manual", verification_status="demo_label")
    if MODIFIER_FILE.is_file():
        mods = [{"code": r["modifier"], "description": r["description"],
                 "notes": f"Related review notes: {r['related_notes']}. Source: {r['source']}."} for r in _read(MODIFIER_FILE)]
        out["MODIFIER"] = _sync_codes(db, "MODIFIER", CODE_VERSION_PREFIX, mods, source_id=SOURCE_ID, license_status="manual",
                                      verification_status="demo_label")
    return out


def _load_references(db: Session, pkg: Package) -> dict[str, int]:
    counts = {"verified": 0, "checksum_mismatch": 0, "missing": 0}
    for r in pkg.sources:
        path = pkg.root / r["file"] if r.get("file") else None
        status = "missing"
        if path and path.is_file():
            status = "verified" if r.get("sha256") and _sha256(path) == r["sha256"].lower() else "checksum_mismatch"
        counts[status] += 1
        rec = db.get(ReferenceDocument, r["id"]) or ReferenceDocument(ref_id=r["id"])
        rec.package, rec.publisher = PACKAGE, PUBLISHERS.get(r["payer"], r["payer"])
        rec.payer, rec.reference, rec.topic, rec.version_label = r["payer"], r["reference"], r["topic"], r["version"]
        rec.source_pages, rec.file_path = r.get("source_pages") or None, r.get("file") or None
        rec.pdf_pages = int(r["pdf_pages"]) if (r.get("pdf_pages") or "").isdigit() else None
        rec.url, rec.companion_url, rec.sha256 = r["source"], r.get("companion") or None, r.get("sha256") or None
        rec.file_status, rec.loaded_at = status, utcnow()
        db.add(rec)
    db.flush()
    return counts


def _load_notes(db: Session, pkg: Package, embedder: Any, vector_store: Any) -> dict[str, Any]:
    from app.ingestion.pipeline import ImportMetadata, delete_version, import_document

    sources = {r["id"]: r for r in pkg.sources}
    counts: dict[str, Any] = {"imported": 0, "duplicate": 0, "replaced": 0, "failed": []}
    for row in pkg.note_index:
        note = row["Note"]
        src = sources.get(row["Source ID"], {})
        path = pkg.root / "Notes" / f"{note}.md"
        if not path.is_file():
            counts["failed"].append(f"{note}: file missing")
            continue
        publisher = PUBLISHERS.get(src.get("payer", ""), src.get("payer", "unknown publisher"))
        meta = ImportMetadata(
            source_id=SOURCE_ID, doc_role="policy_summary", doc_key=f"pcp-lab-v4-{note}",
            title=f"{src.get('payer', '')} {src.get('reference', '')} | {row['Focus']} • summary {note}".strip(),
            policy_number=src.get("reference") or None, publisher=f"{publisher} (independent summary)",
            access_notes=(f"Independent summary written for this knowledge base, not the publisher's wording. Original: "
                          f"{src.get('reference', 'unknown')} ({src.get('version', 'version not stated')}), {row['Source pages']}; "
                          f"supporting PDF {row['PDF']} is kept outside the index. The effective date is the summary's release date "
                          "only. Verify the applicable payer document, plan and contract."),
        )
        res = import_document(db, path.name, path.read_bytes(), meta, embedder=embedder, vector_store=vector_store)
        if res.status == "imported":
            counts["imported"] += 1
            new = db.get(SourceVersion, res.version_id)
            # A corrected summary with the same release date replaces the earlier text (it is a correction, not a new edition).
            for old in list(db.scalars(select(SourceVersion).where(SourceVersion.doc_id == res.doc_id))):
                if old.version_id != res.version_id and new is not None and old.effective_from == new.effective_from:
                    delete_version(db, old.version_id, vector_store)
                    counts["replaced"] += 1
        elif res.status == "duplicate":
            counts["duplicate"] += 1
        else:
            counts["failed"].append(f"{note}: {res.status} {'; '.join(res.notes)[:200]}")
            continue
        link = db.get(PolicyNoteLink, note) or PolicyNoteLink(note_id=note)
        link.package, link.doc_id, link.ref_id = PACKAGE, res.doc_id, row["Source ID"] or None
        link.focus, link.source_pages = row["Focus"], row["Source pages"] or None
        link.workflows = sorted(wf for wf, notes in pkg.workflow_notes.items() if note in notes)
        db.add(link)
    db.flush()
    return counts


def _load_cases(db: Session, pkg: Package) -> dict[str, int]:
    from app.ingestion.code_tables import load_past_fixes

    for r in pkg.cases:
        # The package is fictional by construction; refuse anything that is not labelled that way.
        if not r["fix_ref"].startswith("SYN-") or "SYNTHETIC" not in (r.get("notes") or "").upper():
            raise ValueError(f"Case {r['fix_ref']!r} is not labelled synthetic; refusing to load it.")
    before = {f.fix_ref: (f.root_cause, f.fix_applied, f.outcome, f.procedure, f.diagnosis, f.setting)
              for f in db.scalars(select(PastFix).where(PastFix.fix_ref.in_([r["fix_ref"] for r in pkg.cases])))}
    clash = [ref for ref in before if db.scalar(select(PastFix.data_origin).where(PastFix.fix_ref == ref)) != "synthetic"]
    if clash:
        raise ValueError(f"Case IDs already used by non-synthetic fixes: {clash[:5]}")
    data = (pkg.root / "Sample_previous_fixes.csv").read_bytes()
    new = load_past_fixes(db, data, "Sample_previous_fixes.csv", data_origin="synthetic", update_existing=True)
    after = {f.fix_ref: (f.root_cause, f.fix_applied, f.outcome, f.procedure, f.diagnosis, f.setting)
             for f in db.scalars(select(PastFix).where(PastFix.fix_ref.in_(list(before))))}
    updated = sum(1 for k, v in before.items() if after.get(k) != v)
    return {"new": new, "updated": updated, "total": len(pkg.cases)}


def ingest(db: Session, root: Path, *, embedder: Any = None, vector_store: Any = None) -> dict[str, Any]:
    """Load (or incrementally refresh) the package. Safe to call on every startup."""
    pkg = load_package(root)
    detail: dict[str, Any] = {"package": PACKAGE, "path": str(root)}
    try:
        detail["codes"] = _load_codes(db, pkg)
        detail["reference_documents"] = _load_references(db, pkg)
        detail["notes"] = _load_notes(db, pkg, embedder, vector_store)
        detail["cases"] = _load_cases(db, pkg)
    except Exception as exc:
        db.rollback()
        detail.update(status="failed", error=f"{type(exc).__name__}: {str(exc)[:300]}")
        db.add(IngestionJob(kind="import", source_id=SOURCE_ID, status="failed", detail={"package": PACKAGE}, error=detail["error"],
                            finished_at=utcnow()))
        db.flush()
        log.error("knowledge package %s failed to load: %s", PACKAGE, detail["error"])
        return detail
    changed = (any(v == "loaded" for v in detail["codes"].values()) or detail["notes"]["imported"] or detail["cases"]["new"]
               or detail["cases"]["updated"])
    detail["status"] = "failed" if detail["notes"]["failed"] else ("loaded" if changed else "no_change")
    if changed or detail["notes"]["failed"]:
        db.add(IngestionJob(kind="import", source_id=SOURCE_ID, status="succeeded" if detail["status"] == "loaded" else detail["status"],
                            detail=detail, finished_at=utcnow()))
    db.flush()
    log.info("knowledge package %s: %s (notes %s new / %s unchanged, cases %s new / %s updated)", PACKAGE, detail["status"],
             detail["notes"]["imported"], detail["notes"]["duplicate"], detail["cases"]["new"], detail["cases"]["updated"])
    return detail


# ------------------------------------------------------------------------------------------------ queries
def workflows_for_procedures(db: Session, procedures: list[str]) -> dict[str, str]:
    """Procedure code -> workflow, for the codes in the package's two code lists."""
    if not procedures:
        return {}
    rows = db.scalars(select(CodeRecord).where(CodeRecord.code.in_([p.upper() for p in procedures]),
                                               CodeRecord.code_type.in_(["CPT", "HCPCS"]), CodeRecord.source_id == SOURCE_ID))
    return {r.code: r.version_label.removeprefix(CODE_VERSION_PREFIX).strip() for r in rows}


def note_doc_ids(db: Session, workflow: str | None = None) -> dict[str, PolicyNoteLink]:
    """doc_id -> note link, optionally only the notes listed for one workflow."""
    links = db.scalars(select(PolicyNoteLink).where(PolicyNoteLink.package == PACKAGE))
    return {lk.doc_id: lk for lk in links if workflow is None or workflow in (lk.workflows or [])}


def payer_label(payer: str, plan_type: str | None) -> str:
    return PAYER_LABELS.get((payer, plan_type or ""), f"{payer} {plan_type or ''}".strip())


def catalog(db: Session) -> dict[str, Any]:
    """Workflow pickers, diagnosis and modifier lists and suggested questions for the chat start page.
    Everything comes from the loaded tables; nothing is shown that is not loaded."""
    root = package_dir()
    pkg = load_package(root) if root else None
    curated = {r["case"]: r["question"] for r in (pkg.case_questions if pkg else [])}
    fixes = list(db.scalars(select(PastFix).where(PastFix.procedure.is_not(None), PastFix.workflow.is_not(None))
                            .order_by(PastFix.fix_ref)))
    labels = {(r.code_type, r.code): r.description for r in db.scalars(
        select(CodeRecord).where(CodeRecord.code_type.in_(["CPT", "HCPCS", "ICD-10-CM", "MODIFIER"])))}
    workflows = []
    for wf in WORKFLOWS.values():
        cases = [f for f in fixes if f.workflow == wf]
        if not cases:
            continue
        scenarios: dict[tuple, dict[str, Any]] = {}
        for f in cases:
            key = (f.payer, f.plan_type, f.setting, f.group_code, f.carc, f.procedure, f.diagnosis)
            denial = f"{f.group_code}-{f.carc}" if f.group_code else f"CARC {f.carc}"
            sc = scenarios.get(key)
            if sc is None:
                question = curated.get(f.fix_ref) or (f"{payer_label(f.payer, f.plan_type)}. {f.setting}. {denial} on {f.procedure}, "
                                                      f"DX {f.diagnosis}. Compare prior cases and the evidence reviewed.")
                sc = scenarios[key] = {"question": question, "code": f.procedure, "service": f.service or labels.get(("CPT", f.procedure))
                                       or labels.get(("HCPCS", f.procedure)), "payer": payer_label(f.payer, f.plan_type),
                                       "setting": f.setting, "dx": f.diagnosis, "denial": denial, "cases": []}
            sc["cases"].append({"fix_ref": f.fix_ref, "outcome": f.outcome})
        settings: dict[str, int] = {}
        for f in cases:
            settings[f.setting or "not stated"] = settings.get(f.setting or "not stated", 0) + 1
        codes = list(dict.fromkeys(f.procedure for f in cases))
        workflows.append({
            "key": wf, "title": wf, "cases": len(cases), "settings": settings,
            "codes": [{"code": c, "service": labels.get(("CPT", c)) or labels.get(("HCPCS", c))} for c in codes],
            "scenarios": list(scenarios.values()),
        })
    dx = [{"code": r.code, "description": r.description, "note": r.notes, "version": r.version_label,
           "valid_from": r.effective_from.isoformat() if r.effective_from else None, "valid_to": r.valid_to.isoformat() if r.valid_to else None}
          for r in db.scalars(select(CodeRecord).where(CodeRecord.code_type == "ICD-10-CM").order_by(CodeRecord.code))]
    mods = [{"code": r.code, "description": r.description, "note": r.notes}
            for r in db.scalars(select(CodeRecord).where(CodeRecord.code_type == "MODIFIER").order_by(CodeRecord.code))]
    return {"workflows": workflows, "diagnoses": dx, "modifiers": mods, "suggested": suggested_questions(pkg) if workflows else []}


def suggested_questions(pkg: Package | None) -> list[dict[str, Any]]:
    """Interview demonstration script. Each item is a question an analyst can send as-is."""
    out = [
        {"label": "Lab denial with two different prior outcomes",
         "question": "BCBS TX PPO. Independent lab. OA-18 on 82947, DX R73.9. Compare prior cases and the evidence reviewed."},
        {"label": "PCP office visit bundled with a preventive visit",
         "question": "UHC commercial PPO. PCP office. CO-97 on 99214, DX I10. With a preventive visit. Compare prior cases and the evidence reviewed."},
        {"label": "Medicare HbA1c medical necessity, then change the documented DX",
         "question": "Original Medicare. Independent lab. CO-50 on 83036, DX E11.65. Compare prior cases and the evidence reviewed.",
         "follow_up": "What if the documented DX was E11.9 instead?"},
        {"label": "Modifier 25 question (policy only, no case)",
         "question": "BCBS TX PPO. Our PCP billed 99213 with another procedure on the same day. It was bundled. Can we add modifier 25?"},
        {"label": "Diagnosis lookup", "question": "What does DX E11.65 mean?"},
        {"label": "Unsupported payer: no invented policy",
         "question": "Aetna PPO. Independent lab. CO-50 on 83036, DX E11.65. What does the payer policy say?"},
    ]
    return out
