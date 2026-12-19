"""Markdown-aware chunking.

TEACHING POINT: chunk boundaries matter more than chunk size. We split on
headings first (so each chunk is about one topic), then fall back to a sliding
window for long sections. Every chunk keeps its article title + heading so the
LLM sees context and the UI can cite it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict = field(default_factory=dict)


def split_markdown(text: str) -> list[tuple[str, str]]:
    """Return (heading, section_text) pairs."""
    sections: list[tuple[str, str]] = []
    heading = "Introduction"
    buffer: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            if buffer and "".join(buffer).strip():
                sections.append((heading, "\n".join(buffer).strip()))
            heading = m.group(2).strip()
            buffer = []
        else:
            buffer.append(line)
    if buffer and "".join(buffer).strip():
        sections.append((heading, "\n".join(buffer).strip()))
    return sections


def window(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    words = text.split()
    if len(" ".join(words)) <= size:
        return [text]
    out: list[str] = []
    current: list[str] = []
    length = 0
    for word in words:
        current.append(word)
        length += len(word) + 1
        if length >= size:
            out.append(" ".join(current))
            # keep the tail as overlap
            tail: list[str] = []
            tail_len = 0
            for w in reversed(current):
                if tail_len + len(w) + 1 > overlap:
                    break
                tail.insert(0, w)
                tail_len += len(w) + 1
            current = tail
            length = tail_len
    if current:
        out.append(" ".join(current))
    return out


def chunk_article(
    *, article_id: str, slug: str, title: str, category: str, content: str, max_chars: int = 900
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for s_index, (heading, section) in enumerate(split_markdown(content)):
        for w_index, piece in enumerate(window(section, size=max_chars)):
            chunk_id = f"{slug}:{s_index}:{w_index}"
            text = f"{title} - {heading}\n\n{piece}"
            chunks.append(
                Chunk(
                    id=chunk_id,
                    text=text,
                    metadata={
                        "article_id": article_id,
                        "slug": slug,
                        "title": title,
                        "heading": heading,
                        "category": category,
                        "source": f"kb://{slug}#{s_index}",
                    },
                )
            )
    return chunks
