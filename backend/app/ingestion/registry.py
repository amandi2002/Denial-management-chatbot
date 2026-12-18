"""Source registry: loads config/sources.yaml and mirrors it into the `sources` table.
Permission gates for automated ingestion live here."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT
from app.db.models import SourceRecord

REGISTRY_PATH = PROJECT_ROOT / "config" / "sources.yaml"
LICENSE_STATUSES = {"unknown", "permitted", "licensed", "blocked", "manual"}
AUTOMATABLE_LICENSES = {"permitted", "licensed"}
REQUIRED_FIELDS = ("id", "publisher", "title", "source_type", "doc_role", "priority", "ingestion_method", "license_status")


class RegistryError(ValueError):
    pass


def load_registry(path: Path = REGISTRY_PATH) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    entries = data.get("sources", [])
    seen: set[str] = set()
    for e in entries:
        missing = [f for f in REQUIRED_FIELDS if f not in e]
        if missing:
            raise RegistryError(f"Source {e.get('id', '?')} missing fields {missing}")
        if e["license_status"] not in LICENSE_STATUSES:
            raise RegistryError(f"Source {e['id']} has invalid license_status {e['license_status']}")
        if e["id"] in seen:
            raise RegistryError(f"Duplicate source id {e['id']}")
        seen.add(e["id"])
    return entries


def sync_registry(db: Session, path: Path = REGISTRY_PATH) -> int:
    """Upsert registry entries; runtime fields (last_validation etc.) are preserved."""
    entries = load_registry(path)
    for e in entries:
        rec = db.get(SourceRecord, e["id"]) or SourceRecord(source_id=e["id"])
        rec.publisher = e["publisher"]
        rec.title = e["title"]
        rec.url = e.get("url") or ""
        rec.source_type = e["source_type"]
        rec.doc_role = e["doc_role"]
        rec.priority = int(e["priority"])
        rec.ingestion_method = e["ingestion_method"]
        rec.license_status = e["license_status"]
        rec.payer = e.get("payer", "ANY")
        rec.products = list(e.get("products") or ["ANY"])
        rec.jurisdictions = list(e.get("jurisdictions") or ["ANY"])
        rec.claim_types = list(e.get("claim_types") or ["ANY"])
        rec.schedule = e.get("schedule", "none")
        rec.allowed_domains = list(e.get("allowed_domains") or [])
        rec.notes = e.get("notes") or ""
        db.add(rec)
    db.flush()
    return len(entries)


def automated_fetch_allowed(src: SourceRecord, url: str) -> tuple[bool, str]:
    """Gate for any network download. Returns (allowed, reason)."""
    if src.license_status not in AUTOMATABLE_LICENSES:
        return False, f"license_status is '{src.license_status}'; automated ingestion is blocked until reviewed"
    if src.ingestion_method != "http_download":
        return False, f"ingestion_method is '{src.ingestion_method}'; only http_download sources can be fetched"
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return False, "only https URLs are allowed"
    host = (parsed.hostname or "").lower()
    if host not in {d.lower() for d in src.allowed_domains}:
        return False, f"host '{host}' is not in the source allowlist"
    if parsed.query and any(k in parsed.query.lower() for k in ("claim", "patient", "member", "dob", "ssn")):
        return False, "URL query looks like it carries case data; refused"
    return True, "allowed"


def manual_import_allowed(src: SourceRecord) -> tuple[bool, str]:
    if src.license_status == "blocked":
        return False, "source is BLOCKED (license/access not confirmed); do not import its content"
    return True, "allowed (manual import of an approved local file)"
