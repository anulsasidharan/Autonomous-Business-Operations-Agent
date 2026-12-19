"""EPISODIC MEMORY - what *happened* (database, per company).

    past interactions, previous actions, previous outcomes

TEACHING POINT: episodic memory answers "what did we do with this company
last time and how did it go?". Each workflow writes one or two episodes at
the end; the CRM agent reads them at the start of the next one.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.guardrails import redact_secrets
from app.repositories import ops as ops_repo


class EpisodicMemory:
    async def remember(
        self,
        db: AsyncSession,
        company_id: str | None,
        workflow_run_id: str | None,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        cleaned = redact_secrets(content).strip()
        if cleaned:
            await ops_repo.add_episodic(db, company_id, workflow_run_id, cleaned[:2000], metadata or {})

    async def recall(self, db: AsyncSession, company_id: str | None, limit: int = 10) -> list[dict[str, Any]]:
        rows = await ops_repo.list_episodic(db, company_id, limit=limit)
        return [
            {
                "id": r.id,
                "scope": "episodic",
                "company_id": r.company_id,
                "content": r.content,
                "metadata": r.memory_metadata,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


episodic_memory = EpisodicMemory()
