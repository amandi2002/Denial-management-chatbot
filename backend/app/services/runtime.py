"""Process-wide singletons (Qdrant embedded mode allows one client per path per process).
Tests replace these via set_runtime()."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from app.config import get_settings


@dataclass
class Runtime:
    llm: Any  # OllamaService-like: chat_json, installed_models, has_model
    embedder: Any  # Embedder-like
    vector_store: Any  # VectorStore-like


_rt: Runtime | None = None
_lock = threading.Lock()


def get_runtime() -> Runtime:
    global _rt
    with _lock:
        if _rt is None:
            from app.llm.ollama_client import OllamaEmbedder, OllamaService
            from app.retrieval.vector_store import VectorStore

            svc = OllamaService(get_settings())
            _rt = Runtime(llm=svc, embedder=OllamaEmbedder(svc), vector_store=VectorStore(get_settings()))
        return _rt


def set_runtime(rt: Runtime | None) -> None:
    global _rt
    with _lock:
        if _rt is not None and rt is not _rt and hasattr(_rt.vector_store, "close"):
            _rt.vector_store.close()
        _rt = rt
