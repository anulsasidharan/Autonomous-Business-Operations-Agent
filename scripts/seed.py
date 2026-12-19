"""Seed the database with demo data.   python scripts/seed.py [--force]"""

from __future__ import annotations

import asyncio
import sys

from app.core.database import create_tables
from app.core.logging import setup_logging
from app.services.seed_service import seed_database


async def main() -> None:
    setup_logging()
    await create_tables()
    counts = await seed_database(force="--force" in sys.argv)
    print("seeded:", counts)


if __name__ == "__main__":
    asyncio.run(main())
