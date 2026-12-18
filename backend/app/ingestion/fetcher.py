"""Authorized public-source download. Never carries claim/case data; never crawls.

Only one explicit URL per call, only for sources whose license gate allows automation,
with content-type checks, size caps, timeouts and bounded retries.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import requests
from sqlalchemy.orm import Session

from app.config import get_app_config
from app.db.models import SourceRecord, utcnow
from app.ingestion.pipeline import ImportMetadata, import_document
from app.ingestion.registry import automated_fetch_allowed

USER_AGENT = "denial-copilot-ingest/0.1 (local policy snapshot; contact: configured-by-admin)"
_EXT_BY_TYPE = {
    "application/pdf": ".pdf",
    "text/html": ".html",
    "text/plain": ".txt",
    "text/csv": ".csv",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}


@dataclass
class FetchOutcome:
    status: str  # blocked | dry_run | failed | imported | duplicate
    detail: dict[str, Any] = field(default_factory=dict)


def fetch_source_document(db: Session, source_id: str, url: str, meta: ImportMetadata | None = None, *,
                          dry_run: bool = True, embedder: Any = None, vector_store: Any = None,
                          session: requests.Session | None = None) -> FetchOutcome:
    src = db.get(SourceRecord, source_id)
    if src is None:
        return FetchOutcome("failed", {"error": f"unknown source {source_id}"})
    allowed, reason = automated_fetch_allowed(src, url)
    src.last_validation_at = utcnow()
    if not allowed:
        src.last_validation = "BLOCKED"
        return FetchOutcome("blocked", {"reason": reason})
    if dry_run:
        return FetchOutcome("dry_run", {"would_fetch": url, "reason": reason})

    cfg = get_app_config().get("ingestion", {})
    max_bytes = int(cfg.get("max_download_mb", 50)) * 1024 * 1024
    timeout = float(cfg.get("request_timeout_seconds", 30))
    retries = int(cfg.get("max_retries", 2))
    allowed_types = set(cfg.get("allowed_content_types", []))
    sess = session or requests.Session()
    last_err = ""
    for attempt in range(retries + 1):
        try:
            with sess.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, stream=True, allow_redirects=True) as r:
                final_host = requests.utils.urlparse(r.url).hostname or ""
                if final_host.lower() not in {d.lower() for d in src.allowed_domains}:
                    return FetchOutcome("failed", {"error": f"redirected to non-allowlisted host {final_host}"})
                if r.status_code != 200:
                    last_err = f"HTTP {r.status_code}"
                    if 400 <= r.status_code < 500:
                        break
                    raise requests.HTTPError(last_err)
                ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype not in allowed_types:
                    return FetchOutcome("failed", {"error": f"content type '{ctype}' not allowed"})
                declared = int(r.headers.get("Content-Length") or 0)
                if declared and declared > max_bytes:
                    return FetchOutcome("failed", {"error": "file exceeds size cap"})
                buf = bytearray()
                for chunk in r.iter_content(64 * 1024):
                    buf.extend(chunk)
                    if len(buf) > max_bytes:
                        return FetchOutcome("failed", {"error": "file exceeds size cap"})
                http_meta = {k: r.headers.get(k) for k in ("ETag", "Last-Modified", "Content-Type", "Content-Length") if r.headers.get(k)}
                http_meta["status"] = r.status_code
                http_meta["final_url"] = r.url
                fname = "download" + _EXT_BY_TYPE.get(ctype, ".bin")
                res = import_document(db, fname, bytes(buf), meta or ImportMetadata(source_id=source_id), embedder=embedder,
                                      vector_store=vector_store, retrieved_url=url, http_metadata=http_meta)
                src.last_validation = "READY" if res.status in {"imported", "duplicate"} else "FAILED"
                src.last_error = None if res.status in {"imported", "duplicate"} else "; ".join(res.notes)
                return FetchOutcome(res.status, res.as_dict())
        except requests.RequestException as exc:
            last_err = type(exc).__name__
            time.sleep(min(2 ** attempt, 5))
    src.last_validation = "FAILED"
    src.last_error = last_err
    return FetchOutcome("failed", {"error": last_err})
