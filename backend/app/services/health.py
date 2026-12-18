"""Runtime health: distinguishes service unavailable vs model missing vs sources absent."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Chunk, CodeRecord, Conversation, Message, PastFix, SourceVersion
from app.llm.ollama_client import OllamaUnavailable, _match


def check_health(db: Session, runtime: Any) -> dict[str, Any]:
    s = get_settings()
    comps: list[dict[str, Any]] = []

    # SQL
    try:
        db.execute(text("SELECT 1"))
        comps.append({"name": "database", "status": "ok", "detail": "SQLite reachable" if s.sqlalchemy_url.startswith("sqlite") else "reachable"})
    except Exception as exc:
        comps.append({"name": "database", "status": "unavailable", "detail": type(exc).__name__})

    # Ollama + models
    installed: list[str] = []
    ollama_ok = False
    try:
        installed = runtime.llm.installed_models()
        ollama_ok = True
        version = runtime.llm.version() if hasattr(runtime.llm, "version") else None
        comps.append({"name": "ollama", "status": "ok", "detail": f"Ollama reachable at {s.ollama_base_url}" + (f" (v{version})" if version else ""),
                      "data": {"installed_models": installed}})
    except OllamaUnavailable as exc:
        comps.append({"name": "ollama", "status": "unavailable", "detail": str(exc) + ". Start the Ollama app (Windows: launch 'Ollama' from the Start menu; macOS: open Ollama.app; Linux: `systemctl start ollama` or `ollama serve`)."})
    for role, name in (("chat_model", s.ollama_chat_model), ("embedding_model", s.ollama_embed_model)):
        if not ollama_ok:
            comps.append({"name": role, "status": "unavailable", "detail": f"{name}: cannot check, Ollama not reachable"})
        elif _match(name, installed):
            comps.append({"name": role, "status": "ok", "detail": f"{name} installed"})
        else:
            comps.append({"name": role, "status": "unavailable", "detail": f"{name} NOT installed. Run: ollama pull {name}"})

    # Vector store
    try:
        dim = runtime.vector_store.dimension()
        count = runtime.vector_store.count()
        comps.append({"name": "vector_store", "status": "ok" if count else "degraded",
                      "detail": f"Qdrant {s.qdrant_mode} mode; collection '{s.qdrant_collection}' " + (f"dim={dim}, points={count}" if dim else "not created yet (no embeddings)"),
                      "data": {"dimension": dim, "points": count}})
    except Exception as exc:
        comps.append({"name": "vector_store", "status": "unavailable", "detail": f"{type(exc).__name__}: {str(exc)[:160]}"})

    # Knowledge base
    n_versions = db.scalar(select(func.count()).select_from(SourceVersion)) or 0
    n_chunks = db.scalar(select(func.count()).select_from(Chunk)) or 0
    pending = db.scalar(select(func.count()).select_from(SourceVersion).where(SourceVersion.embedding_status != "done")) or 0
    comps.append({"name": "knowledge_base", "status": "ok" if n_chunks else "unavailable",
                  "detail": f"{n_versions} document version(s), {n_chunks} chunk(s); {pending} version(s) awaiting embeddings" if n_chunks
                  else "No documents indexed. Run: python scripts/seed_demo.py (synthetic) or import approved sources.",
                  "data": {"versions": n_versions, "chunks": n_chunks, "embedding_pending": pending}})
    n_fixes = db.scalar(select(func.count()).select_from(PastFix)) or 0
    n_synth = db.scalar(select(func.count()).select_from(PastFix).where(PastFix.data_origin == "synthetic")) or 0
    comps.append({"name": "past_fixes", "status": "ok" if n_fixes > n_synth else ("degraded" if n_fixes else "unavailable"),
                  "detail": f"{n_fixes} past fix(es), of which {n_synth} synthetic examples" if n_fixes
                  else "No past fixes loaded. Run: python scripts/seed_demo.py (synthetic) or import your team's file.",
                  "data": {"total": n_fixes, "synthetic": n_synth}})
    official = db.scalar(select(func.count()).select_from(CodeRecord).where(CodeRecord.verification_status == "official")) or 0
    sample = db.scalar(select(func.count()).select_from(CodeRecord).where(CodeRecord.verification_status != "official")) or 0
    comps.append({"name": "code_tables", "status": "ok" if official else ("degraded" if sample else "unavailable"),
                  "detail": f"{official} official code record(s); {sample} unverified development sample record(s)"
                  + ("" if official else ". Load official CARC/RARC lists after confirming X12 terms.")})

    overall = "ok" if all(c["status"] == "ok" for c in comps) else ("unavailable" if any(c["name"] == "database" and c["status"] != "ok" for c in comps) else "degraded")
    return {
        "status": overall,
        "components": comps,
        "config": {
            "chat_model": s.ollama_chat_model, "embedding_model": s.ollama_embed_model, "num_ctx": s.ollama_num_ctx,
            "temperature": s.ollama_temperature, "num_predict": s.ollama_num_predict, "qdrant_mode": s.qdrant_mode,
            "data_mode": "real PHI enabled" if s.allow_real_phi else "synthetic / de-identified only",
            "allow_external_llm": s.allow_external_llm, "pdf_parser": s.pdf_parser,
        },
    }


def usage_stats(db: Session) -> dict[str, Any]:
    """Observed counts from this installation's own chat history."""
    answers = list(db.scalars(select(Message).where(Message.role == "assistant")))
    by_mode: dict[str, int] = {}
    live_ms: list[int] = []
    warned = 0
    for m in answers:
        d = m.details or {}
        mode = d.get("generation_mode", "unknown")
        by_mode[mode] = by_mode.get(mode, 0) + 1
        warned += bool(d.get("warnings"))
        if mode == "llm" and m.latency_ms:
            live_ms.append(m.latency_ms)
    live_ms.sort()
    return {
        "conversations": db.scalar(select(func.count()).select_from(Conversation)) or 0,
        "answers": len(answers),
        "by_generation_mode": by_mode,
        "answers_with_validator_warnings": warned,
        "median_model_answer_ms": live_ms[len(live_ms) // 2] if live_ms else None,
    }
