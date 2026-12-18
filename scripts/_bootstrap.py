"""Shared setup for CLI scripts: puts backend/ on sys.path, initialises the DB, and knows how to
cooperate with a running backend.

Qdrant embedded mode allows ONE process per storage folder. While the API is running it owns the
vector index, so a CLI command must not open it. Instead the CLI writes documents to the shared
SQL store with embeddings pending and asks the running API to embed them.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def init_db():
    from app.config import ensure_data_dirs
    from app.db.session import create_schema, init_engine, session_scope
    from app.ingestion.registry import sync_registry

    ensure_data_dirs()
    init_engine()
    create_schema()
    with session_scope() as db:
        sync_registry(db)


def backend_url() -> str:
    from app.config import get_settings

    s = get_settings()
    host = "127.0.0.1" if s.api_host in {"0.0.0.0", "::"} else s.api_host  # a comparison, not a bind  # noqa: S104  # nosec B104
    return f"http://{host}:{s.api_port}"


def _headers() -> dict[str, str]:
    from app.config import get_settings

    token = get_settings().api_token
    return {"Authorization": f"Bearer {token}"} if token else {}


def backend_running() -> bool:
    import httpx

    try:
        return httpx.get(backend_url() + "/api/health", timeout=2.0).status_code == 200
    except Exception:
        return False


def api_request(method: str, path: str, json: Any = None, timeout: float = 900.0) -> Any:
    import httpx

    r = httpx.request(method, backend_url() + path, json=json, headers=_headers(), timeout=timeout)
    r.raise_for_status()
    return r.json()


def index_handles() -> tuple[Any, Any, bool]:
    """(embedder, vector_store, via_backend). When the backend is running, both are None and the
    caller should finish with `embed_via_backend()`."""
    if backend_running():
        print(f"Backend is running at {backend_url()} and owns the vector index; documents are stored now and embedded by the backend.")
        return None, None, True
    from app.services.runtime import get_runtime

    rt = get_runtime()
    try:
        rt.vector_store.count()
    except RuntimeError as exc:
        if "already accessed" in str(exc):
            sys.exit("The vector index is locked by another process that is not answering on the API port. "
                     "Stop that process (start.cmd --stop) and run this command again.")
        raise
    return rt.embedder, rt.vector_store, False


def embed_via_backend() -> None:
    job = api_request("POST", "/api/ingestion/jobs", {"kind": "reindex", "dry_run": False})
    print(f"backend embedding job #{job['id']}: {job['status']} {job['detail']}" + (f" error: {job['error']}" if job.get("error") else ""))
