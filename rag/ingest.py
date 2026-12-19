"""Knowledge-base ingestion: markdown files -> chunks -> vector store (+ BM25 index).

Article files use a tiny front-matter header:

    ---
    title: Meridian Analytics Suite - overview
    category: product
    tags: analytics, dashboards
    summary: What the Analytics Suite does and who it is for.
    ---
    # markdown body...

This is the SEMANTIC memory of the operations agent (see memory/semantic_memory.py).
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from app.core.config import settings
from rag.chunking import chunk_article
from rag.retriever import refresh_keyword_index
from rag.vector_store import VectorDocument, get_vector_store

logger = logging.getLogger(__name__)


def parse_article_file(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body = raw
    if raw.startswith("---"):
        _, header, body = raw.split("---", 2)
        for line in header.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    slug = path.stem
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"meridian-article:{slug}")),
        "slug": slug,
        "title": meta.get("title", slug.replace("-", " ").title()),
        "category": meta.get("category", "other"),
        "tags": [t.strip() for t in meta.get("tags", "").split(",") if t.strip()],
        "summary": meta.get("summary", body.strip().split("\n", 1)[0][:200]),
        "content": body.strip(),
    }


def load_article_files(directory: Path | None = None) -> list[dict]:
    kb_dir = directory or Path(settings.sample_data_dir) / "knowledge_base"
    return [parse_article_file(p) for p in sorted(kb_dir.glob("*.md"))]


async def ingest_knowledge_base(directory: Path | None = None, *, reset: bool = True) -> int:
    """(Re)index knowledge-base chunks in the vector store."""
    articles = load_article_files(directory)
    store = get_vector_store()
    if reset:
        await store.delete(all_documents=True)
    documents: list[VectorDocument] = []
    for art in articles:
        for chunk in chunk_article(
            article_id=art["id"],
            slug=art["slug"],
            title=art["title"],
            category=art["category"],
            content=art["content"],
        ):
            documents.append(VectorDocument(id=chunk.id, text=chunk.text, metadata=chunk.metadata))
    if documents:
        await store.add_documents(documents)
    await refresh_keyword_index()
    logger.info("ingested %d articles as %d chunks", len(articles), len(documents))
    return len(documents)
