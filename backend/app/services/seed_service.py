"""Loads sample_data/*.json into the database (idempotent) and indexes the knowledge base."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import session_scope
from app.core.security import DEMO_USERS
from app.models import (
    Activity,
    Company,
    Contact,
    CustomerMemory,
    Email,
    EpisodicMemory,
    Lead,
    Meeting,
    Opportunity,
    Profile,
    Task,
)

logger = logging.getLogger(__name__)


def _load(name: str) -> list[dict]:
    path = Path(settings.sample_data_dir) / name
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    if value.startswith("+") or value.startswith("-"):
        # relative offsets like "+2d10h" keep the demo calendar in the future
        days, hours = 0, 0
        sign = 1 if value[0] == "+" else -1
        body = value[1:]
        if "d" in body:
            d, body = body.split("d", 1)
            days = int(d)
        if body.endswith("h"):
            hours = int(body[:-1])
        base = datetime.now(UTC).replace(tzinfo=None, minute=0, second=0, microsecond=0)
        return base + sign * timedelta(days=days, hours=hours)
    return datetime.fromisoformat(value).replace(tzinfo=None)


async def database_is_empty() -> bool:
    async with session_scope() as db:
        return (await db.execute(select(func.count()).select_from(Company))).scalar_one() == 0


async def seed_database(force: bool = False) -> dict[str, int]:
    counts: dict[str, int] = {}
    async with session_scope() as db:
        existing = (await db.execute(select(func.count()).select_from(Company))).scalar_one()
        if existing and not force:
            logger.info("database already seeded (%d companies)", existing)
            return {"skipped": existing}

        for user in DEMO_USERS.values():
            if await db.get(Profile, user.id) is None:
                db.add(Profile(id=user.id, email=user.email, full_name=user.full_name, role=user.role))
        counts["profiles"] = len(DEMO_USERS)

        for model, name, dt_fields in (
            (Company, "companies.json", ()),
            (Contact, "contacts.json", ()),
            (Opportunity, "opportunities.json", ("close_date",)),
            (Activity, "activities.json", ("occurred_at",)),
            (Lead, "leads.json", ()),
            (Email, "inbox.json", ("received_at",)),
            (Meeting, "meetings.json", ("start", "end")),
            (Task, "tasks.json", ("due_at",)),
        ):
            rows = _load(name)
            for row in rows:
                if await db.get(model, row["id"]) is None:
                    data = {**row, **{f: _dt(row.get(f)) for f in dt_fields}}
                    db.add(model(**data))
            counts[name.split(".")[0]] = len(rows)

        for mem in _load("memory_seeds.json"):
            if mem.get("scope") == "episodic":
                db.add(
                    EpisodicMemory(
                        company_id=mem.get("company_id"),
                        content=mem["content"],
                        memory_metadata=mem.get("metadata", {}),
                    )
                )
            else:
                db.add(
                    CustomerMemory(
                        company_id=mem.get("company_id"),
                        content=mem["content"],
                        memory_metadata=mem.get("metadata", {}),
                    )
                )
        counts["memory_seeds"] = len(_load("memory_seeds.json"))
    logger.info("seeded demo data: %s", counts)
    return counts


async def bootstrap_demo_data() -> None:
    """Called from the FastAPI lifespan (and tests): create tables, seed, index knowledge."""
    from app.core.database import create_tables
    from rag.ingest import ingest_knowledge_base

    await create_tables()
    if settings.demo_mode and settings.auto_seed:
        await seed_database()
        await ingest_knowledge_base()
