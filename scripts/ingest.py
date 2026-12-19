"""Index the knowledge base into the vector store.   python scripts/ingest.py"""

from __future__ import annotations

import asyncio

from app.core.logging import setup_logging
from rag.ingest import ingest_knowledge_base


async def main() -> None:
    setup_logging()
    chunks = await ingest_knowledge_base()
    print(f"indexed {chunks} chunks")


if __name__ == "__main__":
    asyncio.run(main())
