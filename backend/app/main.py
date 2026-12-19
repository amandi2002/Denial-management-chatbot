"""FastAPI application entry point. Binds to localhost by default (see scripts/run_backend.ps1)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import chat, fixes, health, knowledge, sources
from app.config import assert_local_llm, assert_safe_bind, ensure_data_dirs, get_app_config, get_settings
from app.db.session import create_schema, session_scope
from app.ingestion.registry import sync_registry
from app.security.http import ApiGuardMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("denial_copilot")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    assert_local_llm(settings)
    assert_safe_bind(settings)
    ensure_data_dirs(settings)
    create_schema()
    with session_scope() as db:
        n = sync_registry(db)
    log.info("registry synced: %d sources; chat model %s; embed model %s", n, settings.ollama_chat_model, settings.ollama_embed_model)
    _load_knowledge_packages()
    yield
    from app.services.runtime import set_runtime

    set_runtime(None)


def _load_knowledge_packages() -> None:
    """Load configured knowledge packages (fast: SQL and keyword index), then embed anything pending in
    the background so the API is usable at once. Failures are logged; the app still starts."""
    import threading

    from app.knowledge import configured_packages, load_configured_packages

    if not configured_packages():
        return
    try:
        with session_scope() as db:
            load_configured_packages(db)
    except Exception as exc:  # never block startup on a package problem
        log.error("knowledge packages not loaded: %s: %s", type(exc).__name__, str(exc)[:300])
        return

    def embed_pending() -> None:
        from app.ingestion.pipeline import reindex_pending
        from app.services.runtime import get_runtime

        try:
            rt = get_runtime()
            if not rt.embedder.available():
                log.info("embedding model unavailable; keyword and exact-code retrieval only until it is installed")
                return
            with session_scope() as db:
                counts = reindex_pending(db, rt.embedder, rt.vector_store)
            if counts.get("done") or counts.get("failed"):
                log.info("background embedding: %s", counts)
        except Exception as exc:
            log.warning("background embedding failed: %s", type(exc).__name__)

    threading.Thread(target=embed_pending, name="embed-pending", daemon=True).start()


def create_app() -> FastAPI:
    settings = get_settings()
    docs = settings.enable_api_docs
    app = FastAPI(title="Denial Management Chatbot (local)", version="0.3.0", lifespan=lifespan,
                  docs_url="/docs" if docs else None, redoc_url=None, openapi_url="/openapi.json" if docs else None,
                  description="Local chatbot that explains denials and suggests fixes from sources and past fixes. Never submits anything.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Content-Type", "Authorization"],
                       expose_headers=["X-Request-ID"])
    sec = get_app_config().get("security", {})
    ing_mb = int(get_app_config().get("ingestion", {}).get("max_download_mb", 50))
    # Added last = outermost: every request passes the guard before CORS, routing or body parsing.
    app.add_middleware(ApiGuardMiddleware, allowed_hosts=settings.allowed_host_list, allowed_origins=settings.cors_origin_list,
                       api_token=settings.api_token, chat_per_minute=int(sec.get("chat_requests_per_minute", 20)),
                       write_per_minute=int(sec.get("write_requests_per_minute", 120)),
                       max_body_bytes=(max(ing_mb, settings.max_upload_mb) + 1) * 1024 * 1024)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # Do not echo submitted values (could contain identifiers) back in errors.
        return JSONResponse(status_code=422, content={"detail": [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]})

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        rid = getattr(request.state, "request_id", "-")
        log.error("unhandled error id=%s: %s", rid, type(exc).__name__)  # type only: messages can echo input
        return JSONResponse(status_code=500, content={"detail": f"Internal error ({type(exc).__name__}). Reference {rid}."})

    for r in (health.router, chat.router, fixes.router, sources.router, knowledge.router):
        app.include_router(r)
    return app


app = create_app()
