"""Knowledge packages: folders of policy summaries, code lists and synthetic historical cases that are
loaded into the regular stores (SQL code tables, past fixes, the policy index) at startup.

Configured in config/settings.yaml under `knowledge_packages`. Loading is incremental and repeatable:
documents are de-duplicated by checksum, code lists are rewritten only when they change and cases are
keyed by their case ID.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, get_app_config, get_settings

log = logging.getLogger("denial_copilot.knowledge")


def configured_packages(*, for_loading: bool = True) -> list[dict[str, Any]]:
    """Enabled package entries. With for_loading, honours LOAD_KNOWLEDGE_PACKAGES=false (tests)."""
    if for_loading and not get_settings().load_knowledge_packages:
        return []
    out = []
    for entry in get_app_config().get("knowledge_packages") or []:
        if not entry.get("enabled", True):
            continue
        path = Path(entry["path"])
        out.append({**entry, "dir": path if path.is_absolute() else PROJECT_ROOT / path})
    return out


def load_configured_packages(db: Session, *, embedder: Any = None, vector_store: Any = None) -> list[dict[str, Any]]:
    """Load every enabled package. A missing folder is reported, not fatal."""
    from app.knowledge import pcp_lab

    loaders = {"pcp_lab_v4": pcp_lab.ingest}
    results = []
    for p in configured_packages():
        loader = loaders.get(p.get("loader", ""))
        if loader is None:
            results.append({"path": str(p["path"]), "status": "failed", "error": f"unknown loader {p.get('loader')!r}"})
            continue
        if not p["dir"].is_dir():
            results.append({"path": str(p["path"]), "status": "missing", "error": f"folder not found: {p['dir']}"})
            log.warning("knowledge package folder not found: %s", p["dir"])
            continue
        results.append(loader(db, p["dir"], embedder=embedder, vector_store=vector_store))
    return results
