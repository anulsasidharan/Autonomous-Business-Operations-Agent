"""SEMANTIC MEMORY - what the organisation *knows* (vector store).

    product information, pricing, policies, company facts

TEACHING POINT: semantic memory is shared, curated knowledge. It is the RAG
index (rag/ingest.py) plus a few structured company facts. It does not change
per workflow; it is *read* by the knowledge agent.
"""

from __future__ import annotations

from typing import Any

from rag.retriever import retrieve
from rag.vector_store import VectorDocument, get_vector_store


class SemanticMemory:
    async def recall(self, query: str, top_k: int = 4) -> list[dict[str, Any]]:
        evidence, _ = await retrieve(query, top_k=top_k)
        return [
            {
                "id": e.id,
                "scope": "semantic",
                "content": f"{e.title}: {e.snippet}",
                "metadata": {"score": e.score, "source": e.source, "title": e.title},
            }
            for e in evidence
        ]

    async def add_fact(self, fact_id: str, text: str, metadata: dict[str, Any] | None = None) -> None:
        """Add a curated organisational fact (e.g. 'Acme Logistics prefers quarterly billing')."""
        await get_vector_store().add_documents(
            [
                VectorDocument(
                    id=f"fact:{fact_id}", text=text, metadata={"title": "Company fact", **(metadata or {})}
                )
            ]
        )


semantic_memory = SemanticMemory()
