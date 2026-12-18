"""BM25 lexical index over policy chunks (global knowledge base only)."""
from __future__ import annotations

import threading

from rank_bm25 import BM25Okapi
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, SourceVersion
from app.ingestion.textutil import tokenize

_lock = threading.Lock()
_cache: dict[str, object] = {"generation": -1}
_generation = 0


def invalidate_lexical_cache() -> None:
    global _generation
    with _lock:
        _generation += 1


class LexicalIndex:
    def __init__(self, chunk_ids: list[str], corpus: list[list[str]]):
        self.chunk_ids = chunk_ids
        self.pos = {c: i for i, c in enumerate(chunk_ids)}
        self.bm25 = BM25Okapi(corpus) if corpus else None

    def search(self, query: str, allowed: set[str], limit: int) -> list[tuple[str, float]]:
        if self.bm25 is None or not allowed:
            return []
        q = tokenize(query)
        if not q:
            return []
        scores = self.bm25.get_scores(q)
        ranked = sorted(((self.chunk_ids[i], float(s)) for i, s in enumerate(scores) if self.chunk_ids[i] in allowed and s > 0),
                        key=lambda x: -x[1])
        return ranked[:limit]


def _signature(db: Session) -> tuple:
    """Cheap fingerprint of the indexed corpus. The CLI and the API are separate processes; an
    in-process generation counter alone would leave the API searching a stale index after a CLI import."""
    return (_generation, db.scalar(select(func.count()).select_from(Chunk)) or 0,
            str(db.scalar(select(func.max(SourceVersion.retrieved_at)))))


def get_lexical_index(db: Session) -> LexicalIndex:
    sig = _signature(db)
    with _lock:
        if _cache.get("generation") == sig and "index" in _cache:
            return _cache["index"]  # type: ignore[return-value]
        rows = db.execute(select(Chunk.chunk_id, Chunk.section, Chunk.text)).all()
        idx = LexicalIndex([r[0] for r in rows], [tokenize(f"{r[1] or ''} {r[2]}") for r in rows])
        _cache["index"] = idx
        _cache["generation"] = sig
        return idx
