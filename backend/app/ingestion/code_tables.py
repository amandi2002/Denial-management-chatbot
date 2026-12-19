"""Loaders for structured tables: CARC/RARC/group codes and the past-fixes dataset.

Official tables must be obtained by the user under the applicable terms and loaded with
verification_status='official'. The committed development sample is loaded as
'unverified_dev_sample' and is always labelled as such in responses.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from typing import Any

import pandas as pd
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import CodeRecord
from app.security.uploads import decode_text


def _date(v: Any) -> dt.date | None:
    if v is None:
        return None
    s = str(v).strip()
    if not s or s.lower() in {"nan", "none", "*", "null"}:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y%m%d", "%m/%d/%y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date '{s}'")


def _read_table(data: bytes, filename: str) -> pd.DataFrame:
    if filename.lower().endswith(".xlsx"):
        return pd.read_excel(io.BytesIO(data), dtype=str).fillna("")
    sep = "\t" if filename.lower().endswith((".txt", ".tsv")) else ","
    return pd.read_csv(io.StringIO(decode_text(data)), dtype=str, sep=sep, keep_default_na=False)


def _norm(col: str) -> str:
    return re.sub(r"[^a-z0-9]", "", col.lower())


CODE_TYPES = {"CARC", "RARC", "GROUP", "ICD-10-CM", "CPT", "HCPCS", "MODIFIER"}


def load_code_records(db: Session, data: bytes, filename: str, *, code_type: str, version_label: str, source_id: str,
                      license_status: str, verification_status: str, source_url: str | None = None, replace: bool = True) -> int:
    """CSV/XLSX with columns: code, description, [effective_from], [deactivated_on], [valid_to], [notes], [source_url]."""
    code_type = code_type.upper()
    if code_type not in CODE_TYPES:
        raise ValueError(f"code_type must be one of {sorted(CODE_TYPES)}")
    df = _read_table(data, filename)
    cols = {_norm(c): c for c in df.columns}
    need = {"code", "description"}
    if not need.issubset(cols):
        raise ValueError(f"Missing required columns {need - set(cols)}; found {list(df.columns)}")
    if replace:
        db.execute(delete(CodeRecord).where(CodeRecord.code_type == code_type, CodeRecord.version_label == version_label))
    n = 0
    for _, row in df.iterrows():
        code = str(row[cols["code"]]).strip().upper()
        if not code:
            continue
        db.add(CodeRecord(
            code_type=code_type, code=code, description=str(row[cols["description"]]).strip(),
            notes=str(row[cols["notes"]]).strip() or None if "notes" in cols else None,
            effective_from=_date(row[cols["effectivefrom"]]) if "effectivefrom" in cols else None,
            deactivated_on=_date(row[cols["deactivatedon"]]) if "deactivatedon" in cols else None,
            valid_to=_date(row[cols["validto"]]) if "validto" in cols else None,
            version_label=version_label, source_id=source_id,
            source_url=(str(row[cols["sourceurl"]]).strip() or None if "sourceurl" in cols else None) or source_url,
            license_status=license_status, verification_status=verification_status,
        ))
        n += 1
    db.flush()
    return n


_FIX_COLUMNS = {"payer", "carc", "rootcause", "fixapplied", "outcome"}
_OUTCOMES = {"paid", "partially_paid", "upheld", "pending"}


def load_past_fixes(db: Session, data: bytes, filename: str, *, data_origin: str, replace: bool = False,
                    update_existing: bool = False) -> int:
    """CSV/XLSX of resolved denials. Required columns: payer, carc, root_cause, fix_applied, outcome.
    Optional: fix_ref, plan_type, state, group_code, rarcs (separated by ; or ,), category, documents_used,
    resolved_on, notes, and the claim-line keys procedure, dx (or diagnosis), modifiers, workflow, setting,
    service, note_id (or linked_note). Payer names are normalised to the canonical name in config/payers.yaml.

    Rows whose fix_ref already exists are skipped, or with update_existing refreshed in place when the stored
    row has the same data_origin (a synthetic row is never turned into an internal one or vice versa).
    Returns the number of NEW rows."""
    from app.db.models import PastFix
    from app.services.query_parser import canonical_payer

    if data_origin not in {"synthetic", "internal"}:
        raise ValueError("data_origin must be 'synthetic' or 'internal'")
    df = _read_table(data, filename)
    cols = {_norm(c): c for c in df.columns}
    missing = _FIX_COLUMNS - set(cols)
    if missing:
        raise ValueError(f"Missing required columns {sorted(missing)}; found {list(df.columns)}")

    def val(row: Any, *keys: str) -> str:
        for key in keys:
            if key in cols:
                return str(row[cols[key]]).strip()
        return ""

    from app.config import get_settings
    from app.security.phi_guard import enforce_no_phi

    enforce_no_phi([" | ".join(str(v) for v in row.values) for _, row in df.iterrows()], get_settings().allow_real_phi)
    if replace:
        db.execute(delete(PastFix).where(PastFix.data_origin == data_origin))
        db.flush()
    existing = {f.fix_ref: f for f in db.query(PastFix)}
    n = 0
    for i, row in df.iterrows():
        outcome = val(row, "outcome").lower().replace(" ", "_")
        if outcome not in _OUTCOMES:
            raise ValueError(f"Row {i + 2}: outcome '{outcome}' must be one of {sorted(_OUTCOMES)}")
        if not val(row, "rootcause") or not val(row, "fixapplied"):
            raise ValueError(f"Row {i + 2}: root_cause and fix_applied are required")
        ref = val(row, "fixref") or f"FIX-{len(existing) + 1:04d}"
        payer = val(row, "payer")
        fields = dict(
            payer=canonical_payer(payer) or payer, plan_type=val(row, "plantype") or None,
            state=(val(row, "state") or None) and val(row, "state").upper()[:8],
            group_code=(val(row, "groupcode") or None) and val(row, "groupcode").upper()[:4],
            carc=val(row, "carc").upper() or None,
            rarcs=[r.strip().upper() for r in re.split(r"[;,]", val(row, "rarcs")) if r.strip()],
            category=val(row, "category") or None, root_cause=val(row, "rootcause"), fix_applied=val(row, "fixapplied"),
            documents_used=val(row, "documentsused") or None, outcome=outcome,
            resolved_on=_date(val(row, "resolvedon")) if val(row, "resolvedon") else None,
            notes=val(row, "notes") or None,
            procedure=val(row, "procedure", "procedurecode", "cpt", "hcpcs").upper() or None,
            diagnosis=val(row, "dx", "diagnosis", "diagnosiscode").upper() or None,
            modifiers=[m.strip().upper() for m in re.split(r"[;,/ ]", val(row, "modifiers", "modifier")) if m.strip()] or None,
            workflow=val(row, "workflow") or None, setting=val(row, "setting") or None,
            service=val(row, "service") or None, linked_note=val(row, "noteid", "linkednote").upper() or None,
        )
        if ref in existing:
            cur = existing[ref]
            if update_existing and cur.data_origin == data_origin:
                for k, v in fields.items():
                    if getattr(cur, k) != v:
                        setattr(cur, k, v)
            continue
        fix = PastFix(fix_ref=ref, data_origin=data_origin, **fields)
        existing[ref] = fix
        db.add(fix)
        n += 1
    db.flush()
    return n
