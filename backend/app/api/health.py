from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import db_dep, runtime_dep
from app.config import get_settings
from app.llm.ollama_client import OllamaUnavailable, _match
from app.services.health import check_health, usage_stats
from app.services.runtime import Runtime

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health(db: Session = Depends(db_dep), rt: Runtime = Depends(runtime_dep)):
    return check_health(db, rt)


@router.get("/models")
def models(rt: Runtime = Depends(runtime_dep)):
    s = get_settings()
    try:
        installed = rt.llm.installed_models()
        reachable = True
    except OllamaUnavailable:
        installed, reachable = [], False
    wanted = (s.ollama_chat_model, s.ollama_embed_model)
    return {
        "ollama_reachable": reachable,
        "installed": installed,
        "configured": {"chat": s.ollama_chat_model, "embedding": s.ollama_embed_model},
        "chat_model_installed": _match(s.ollama_chat_model, installed),
        "embedding_model_installed": _match(s.ollama_embed_model, installed),
        "pull_commands": [f"ollama pull {m}" for m in wanted if not _match(m, installed)],
    }


@router.get("/stats")
def stats(db: Session = Depends(db_dep)):
    """Observed counts from this installation's own chat history (no targets, no estimates)."""
    return usage_stats(db)
