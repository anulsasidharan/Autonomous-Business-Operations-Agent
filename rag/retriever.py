"""Hybrid retrieval over the Meridian knowledge base: semantic + BM25 + RRF + rerank.

TEACHING POINT:
* semantic search finds *meaning* ("how much does it cost" ~ "pricing tiers")
* keyword search finds *exact terms* ("SOC 2", "iPaaS")
* fusing both is more robust than either alone
Every result is returned as `Evidence` so the draft reply can cite it.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from rank_bm25 import BM25Okapi

from app.core.redis import get_redis
from app.schemas.common import Evidence
from rag.vector_store import VectorDocument, VectorHit, get_vector_store

logger = logging.getLogger(__name__)
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class KeywordIndex:
    """BM25 index over the same chunks that live in the vector store."""

    def __init__(self) -> None:
        self.docs: list[VectorDocument] = []
        self._bm25: BM25Okapi | None = None

    def build(self, docs: list[VectorDocument]) -> None:
        self.docs = list(docs)
        self._bm25 = BM25Okapi([tokenize(d.text) for d in self.docs]) if self.docs else None

    def search(self, query: str, top_k: int = 5) -> list[VectorHit]:
        if not self._bm25:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        ranked = sorted(range(len(self.docs)), key=lambda i: scores[i], reverse=True)[:top_k]
        max_score = max(scores) or 1.0
        return [
            VectorHit(
                id=self.docs[i].id,
                text=self.docs[i].text,
                score=float(scores[i] / max_score),
                metadata=self.docs[i].metadata,
            )
            for i in ranked
            if scores[i] > 0
        ]


keyword_index = KeywordIndex()


async def refresh_keyword_index() -> int:
    docs = await get_vector_store().all_documents()
    keyword_index.build(docs)
    return len(docs)


def reciprocal_rank_fusion(result_lists: list[list[VectorHit]], k: int = 60) -> list[VectorHit]:
    fused: dict[str, tuple[float, VectorHit]] = {}
    for hits in result_lists:
        for rank, hit in enumerate(hits):
            score, existing = fused.get(hit.id, (0.0, hit))
            fused[hit.id] = (score + 1.0 / (k + rank + 1), existing)
    merged = [VectorHit(id=h.id, text=h.text, score=s, metadata=h.metadata) for s, h in fused.values()]
    merged.sort(key=lambda h: h.score, reverse=True)
    return merged


def heuristic_rerank(query: str, hits: list[VectorHit]) -> list[VectorHit]:
    """Cheap reranker: boost title-term overlap."""
    q_tokens = set(tokenize(query))
    reranked = []
    for h in hits:
        title_tokens = set(tokenize(str(h.metadata.get("title", ""))))
        boost = 0.15 * len(q_tokens & title_tokens) / (len(q_tokens) or 1)
        reranked.append(VectorHit(id=h.id, text=h.text, score=h.score + boost, metadata=h.metadata))
    reranked.sort(key=lambda h: h.score, reverse=True)
    return reranked


def to_evidence(hit: VectorHit) -> Evidence:
    meta = hit.metadata
    snippet = hit.text.split("\n\n", 1)[-1][:400]
    return Evidence(
        id=hit.id,
        title=str(meta.get("title", "Knowledge article")),
        snippet=snippet,
        score=round(float(hit.score), 4),
        source=str(meta.get("source", "knowledge_base")),
    )


async def retrieve(
    query: str, *, top_k: int = 4, mode: str = "hybrid", use_cache: bool = True
) -> tuple[list[Evidence], dict[str, Any]]:
    """Main entry point. Returns evidence + timing/debug info."""
    started = time.perf_counter()
    cache_key = f"rag:{mode}:{top_k}:{query.strip().lower()[:200]}"
    redis = get_redis()
    if use_cache:
        cached = await redis.get(cache_key)
        if cached:
            items = [Evidence.model_validate(e) for e in json.loads(cached)]
            return items, {
                "mode": mode,
                "took_ms": int((time.perf_counter() - started) * 1000),
                "cache": "hit",
            }

    store = get_vector_store()
    if not keyword_index.docs:
        await refresh_keyword_index()
    fetch_k = max(top_k * 3, 10)
    if mode == "semantic":
        hits = await store.search(query, top_k=fetch_k)
    elif mode == "keyword":
        hits = keyword_index.search(query, top_k=fetch_k)
    else:
        hits = reciprocal_rank_fusion(
            [await store.search(query, top_k=fetch_k), keyword_index.search(query, top_k=fetch_k)]
        )
    hits = heuristic_rerank(query, hits)

    seen: set[str] = set()
    evidence: list[Evidence] = []
    for h in hits:  # one chunk per article for variety
        key = str(h.metadata.get("slug") or h.id)
        if key in seen:
            continue
        seen.add(key)
        evidence.append(to_evidence(h))
        if len(evidence) >= top_k:
            break
    if use_cache:
        await redis.set(cache_key, json.dumps([e.model_dump() for e in evidence]), ex=300)
    return evidence, {"mode": mode, "took_ms": int((time.perf_counter() - started) * 1000), "cache": "miss"}
