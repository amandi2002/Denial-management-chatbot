"""Qdrant dense index (embedded local mode by default). The collection dimension is taken
from the actual embedding length, never hard-coded."""
from __future__ import annotations

import uuid
from typing import Any

from app.config import Settings, get_settings

_NS = uuid.UUID("6f1f3c2e-8d0c-4a7a-9a55-0d2c7b1e5a11")


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(_NS, chunk_id))


class DimensionMismatch(RuntimeError):
    pass


class VectorStore:
    def __init__(self, settings: Settings | None = None, client: Any = None):
        self.settings = settings or get_settings()
        self.collection = self.settings.qdrant_collection
        self._client = client

    @property
    def client(self):
        if self._client is None:
            from qdrant_client import QdrantClient

            mode = self.settings.qdrant_mode
            if mode == "memory":
                self._client = QdrantClient(location=":memory:")
            elif mode == "server":
                self._client = QdrantClient(url=self.settings.qdrant_url)
            else:
                path = self.settings.resolve(self.settings.qdrant_path)
                path.mkdir(parents=True, exist_ok=True)
                self._client = QdrantClient(path=str(path))
        return self._client

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:  # noqa: S110 - closing on shutdown; nothing useful to do on failure
                pass
            self._client = None

    def dimension(self) -> int | None:
        if not self.client.collection_exists(self.collection):
            return None
        info = self.client.get_collection(self.collection)
        vectors = info.config.params.vectors
        return getattr(vectors, "size", None)

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return self.client.count(self.collection, exact=True).count

    def ensure_collection(self, dim: int) -> None:
        from qdrant_client.models import Distance, VectorParams

        existing = self.dimension()
        if existing is None:
            self.client.create_collection(self.collection, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))
        elif existing != dim:
            raise DimensionMismatch(
                f"Collection '{self.collection}' has dimension {existing} but the embedding model returns {dim}. "
                "Rebuild the index with `python scripts/ingest_sources.py reindex --rebuild`."
            )

    def recreate(self) -> None:
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)

    def upsert(self, items: list[tuple[str, list[float], dict[str, Any]]]) -> None:
        from qdrant_client.models import PointStruct

        if not items:
            return
        self.ensure_collection(len(items[0][1]))
        self.client.upsert(
            self.collection,
            points=[PointStruct(id=point_id(cid), vector=vec, payload={**payload, "chunk_id": cid}) for cid, vec, payload in items],
        )

    def delete_chunks(self, chunk_ids: list[str]) -> None:
        from qdrant_client.models import PointIdsList

        if chunk_ids and self.client.collection_exists(self.collection):
            self.client.delete(self.collection, points_selector=PointIdsList(points=[point_id(c) for c in chunk_ids]))

    def search(self, vector: list[float], allowed_chunk_ids: list[str], limit: int) -> list[tuple[str, float]]:
        """Dense search restricted (pre-ranking) to the eligible chunk IDs."""
        from qdrant_client.models import Filter, HasIdCondition

        if not allowed_chunk_ids or not self.client.collection_exists(self.collection):
            return []
        flt = Filter(must=[HasIdCondition(has_id=[point_id(c) for c in allowed_chunk_ids])])
        res = self.client.query_points(self.collection, query=vector, query_filter=flt, limit=limit, with_payload=True)
        return [(p.payload["chunk_id"], float(p.score)) for p in res.points]
