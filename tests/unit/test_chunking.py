"""Markdown-aware chunking: heading-first splits, sliding window, citable metadata."""

from __future__ import annotations

from pathlib import Path

from app.core.config import settings
from rag.chunking import chunk_article, split_markdown, window
from rag.ingest import load_article_files, parse_article_file

SAMPLE = """Intro paragraph before any heading.

# Pricing
Team plan is $1,200 per month.

## Enterprise
Custom pricing with a price lock.

### Notes
Indicative only.
"""


def test_split_markdown_keeps_one_topic_per_section():
    sections = split_markdown(SAMPLE)
    headings = [h for h, _ in sections]
    assert headings == ["Introduction", "Pricing", "Enterprise", "Notes"]
    assert "Team plan" in dict(sections)["Pricing"]


def test_split_markdown_drops_empty_sections():
    assert split_markdown("# A\n\n# B\n\ncontent") == [("B", "content")]


def test_window_returns_one_piece_for_short_text():
    assert window("short text", size=900) == ["short text"]


def test_window_splits_long_text_with_overlap():
    text = " ".join(f"word{i}" for i in range(500))
    pieces = window(text, size=300, overlap=60)
    assert len(pieces) > 1
    assert all(len(p) <= 400 for p in pieces)
    # consecutive pieces share their boundary words
    assert pieces[0].split()[-1] in pieces[1].split()


def test_chunk_article_prefixes_title_and_heading_and_keeps_citation_metadata():
    chunks = chunk_article(
        article_id="art-1",
        slug="pricing-and-plans",
        title="Pricing and plans",
        category="pricing",
        content=SAMPLE,
    )
    assert chunks
    first = chunks[1]
    assert first.text.startswith("Pricing and plans - ")
    assert first.metadata["slug"] == "pricing-and-plans"
    assert first.metadata["category"] == "pricing"
    assert first.metadata["source"].startswith("kb://pricing-and-plans#")
    assert len({c.id for c in chunks}) == len(chunks)  # ids are unique


def test_front_matter_parsing_of_a_real_knowledge_article():
    path = Path(settings.sample_data_dir) / "knowledge_base" / "pricing-and-plans.md"
    article = parse_article_file(path)
    assert article["title"] == "Pricing and plans"
    assert article["category"] == "pricing"
    assert "pricing" in article["tags"]
    assert article["summary"]
    assert not article["content"].startswith("---")


def test_the_whole_knowledge_base_chunks_cleanly():
    articles = load_article_files()
    assert len(articles) == 11
    chunks = [
        c
        for a in articles
        for c in chunk_article(
            article_id=a["id"],
            slug=a["slug"],
            title=a["title"],
            category=a["category"],
            content=a["content"],
        )
    ]
    assert len(chunks) >= 30
    assert len({c.id for c in chunks}) == len(chunks)
    assert all(c.metadata["title"] and c.text.strip() for c in chunks)
