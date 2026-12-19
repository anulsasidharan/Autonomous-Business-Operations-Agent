"""Replaceable vector store abstraction.

TEACHING POINT: agents depend on the `VectorStoreService` protocol, not on
Qdrant. `InMemoryVectorStore` runs tests and demos with zero infrastructure;
`QdrantVectorStore` is the production implementation. Swapping is one env var:
VECTOR_STORE=qdrant.
"""

from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from langchain_core.embeddings import Embeddings

from app.core.config import settings
from app.core.llm import get_embedding_model

logger = logging.getLogger(__name__)


@dataclass
class VectorDocument:
    id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class VectorHit:
    id: str
    text: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


class VectorStoreService(Protocol):
    async def add_documents(self, documents: list[VectorDocument]) -> int: ...

    async def search(
        self, query: str, top_k: int = 5, filters: dict[str, Any] | None = None
    ) -> list[VectorHit]: ...

    async def delete(self, ids: list[str] | None = None, *, all_documents: bool = False) -> int: ...

    async def count(self) -> int: ...

    async def all_documents(self) -> list[VectorDocument]: ...

    async def health(self) -> dict[str, Any]: ...


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _matches(metadata: dict[str, Any], filters: dict[str, Any] | None) -> bool:
    if not filters:
        return True
    return all(metadata.get(k) == v for k, v in filters.items())


class InMemoryVectorStore:
    """Simple exact cosine search - perfect for tests and small demos."""

    def __init__(self, embeddings: Embeddings | None = None) -> None:
        self.embeddings = embeddings or get_embedding_model()
        self._docs: dict[str, VectorDocument] = {}
        self._vectors: dict[str, list[float]] = {}

    async def add_documents(self, documents: list[VectorDocument]) -> int:
        vectors = self.embeddings.embed_documents([d.text for d in documents])
        for doc, vec in zip(documents, vectors, strict=False):
            self._docs[doc.id] = doc
            self._vectors[doc.id] = vec
        return len(documents)

    async def search(
        self, query: str, top_k: int = 5, filters: dict[str, Any] | None = None
    ) -> list[VectorHit]:
        if not self._docs:
            return []
        q = self.embeddings.embed_query(query)
        scored = [
            VectorHit(
                id=doc.id, text=doc.text, score=_cosine(q, self._vectors[doc.id]), metadata=doc.metadata
            )
            for doc in self._docs.values()
            if _matches(doc.metadata, filters)
        ]
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]

    async def delete(self, ids: list[str] | None = None, *, all_documents: bool = False) -> int:
        if all_documents:
            n = len(self._docs)
            self._docs.clear()
            self._vectors.clear()
            return n
        n = 0
        for i in ids or []:
            if self._docs.pop(i, None):
                self._vectors.pop(i, None)
                n += 1
        return n

    async def count(self) -> int:
        return len(self._docs)

    async def all_documents(self) -> list[VectorDocument]:
        return list(self._docs.values())

    async def health(self) -> dict[str, Any]:
        return {"status": "ok", "detail": f"memory ({len(self._docs)} chunks)"}


class QdrantVectorStore:
    """Qdrant-backed implementation (local container, Qdrant Cloud, or self-hosted)."""

    def __init__(self, embeddings: Embeddings | None = None, collection: str | None = None) -> None:
        from qdrant_client import AsyncQdrantClient

        self.embeddings = embeddings or get_embedding_model()
        self.collection = collection or settings.qdrant_collection
        self.client = AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None)
        self._ready = False

    async def _ensure_collection(self) -> None:
        from qdrant_client.models import Distance, VectorParams

        if self._ready:
            return
        existing = [c.name for c in (await self.client.get_collections()).collections]
        if self.collection not in existing:
            dim = len(self.embeddings.embed_query("dimension probe"))
            await self.client.create_collection(
                self.collection, vectors_config=VectorParams(size=dim, distance=Distance.COSINE)
            )
        self._ready = True

    @staticmethod
    def _point_id(doc_id: str) -> str:
        # Qdrant needs UUID/int ids; derive a stable UUID from our string id.
        return str(uuid.uuid5(uuid.NAMESPACE_URL, doc_id))

    async def add_documents(self, documents: list[VectorDocument]) -> int:
        from qdrant_client.models import PointStruct

        await self._ensure_collection()
        vectors = self.embeddings.embed_documents([d.text for d in documents])
        points = [
            PointStruct(
                id=self._point_id(d.id),
                vector=v,
                payload={"doc_id": d.id, "text": d.text, **d.metadata},
            )
            for d, v in zip(documents, vectors, strict=False)
        ]
        await self.client.upsert(self.collection, points=points)
        return len(points)

    async def search(
        self, query: str, top_k: int = 5, filters: dict[str, Any] | None = None
    ) -> list[VectorHit]:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        await self._ensure_collection()
        q = self.embeddings.embed_query(query)
        qfilter = None
        if filters:
            qfilter = Filter(
                must=[FieldCondition(key=k, match=MatchValue(value=v)) for k, v in filters.items()]
            )
        res = await self.client.query_points(self.collection, query=q, limit=top_k, query_filter=qfilter)
        hits = []
        for p in res.points:
            payload = dict(p.payload or {})
            text = payload.pop("text", "")
            doc_id = payload.pop("doc_id", str(p.id))
            hits.append(VectorHit(id=doc_id, text=text, score=float(p.score), metadata=payload))
        return hits

    async def delete(self, ids: list[str] | None = None, *, all_documents: bool = False) -> int:
        await self._ensure_collection()
        if all_documents:
            await self.client.delete_collection(self.collection)
            self._ready = False
            return -1
        from qdrant_client.models import PointIdsList

        await self.client.delete(
            self.collection, points_selector=PointIdsList(points=[self._point_id(i) for i in ids or []])
        )
        return len(ids or [])

    async def count(self) -> int:
        await self._ensure_collection()
        return int((await self.client.count(self.collection)).count)

    async def all_documents(self) -> list[VectorDocument]:
        await self._ensure_collection()
        docs: list[VectorDocument] = []
        offset = None
        while True:
            points, offset = await self.client.scroll(
                self.collection, limit=256, offset=offset, with_payload=True
            )
            for p in points:
                payload = dict(p.payload or {})
                docs.append(
                    VectorDocument(
                        id=payload.pop("doc_id", str(p.id)), text=payload.pop("text", ""), metadata=payload
                    )
                )
            if offset is None:
                break
        return docs

    async def health(self) -> dict[str, Any]:
        try:
            await self.client.get_collections()
            return {"status": "ok", "detail": f"qdrant {settings.qdrant_url}"}
        except Exception as exc:
            return {"status": "error", "detail": str(exc)[:200]}


_store: VectorStoreService | None = None


def get_vector_store() -> VectorStoreService:
    """Factory used by the RAG layer and health checks."""
    global _store
    if _store is None:
        if settings.vector_store == "qdrant":
            _store = QdrantVectorStore()
        else:
            _store = InMemoryVectorStore()
        logger.info("vector store: %s", settings.vector_store)
    return _store


def reset_vector_store() -> None:
    global _store
    _store = None
