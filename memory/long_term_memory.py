"""LONG-TERM MEMORY - durable customer & organisational history (customer_memory table).

    customer preferences, relationship history, organisational decisions

What we never store: passwords, API keys, card numbers, personal data we do not need.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.guardrails import redact_secrets
from app.repositories import ops as ops_repo


def scrub(content: str) -> str:
    text = redact_secrets(content)
    text = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED]", text)  # SSN-like
    return text.strip()


class LongTermMemory:
    async def remember(
        self, db: AsyncSession, company_id: str | None, content: str, metadata: dict[str, Any] | None = None
    ) -> bool:
        cleaned = scrub(content)
        if not cleaned:
            return False
        existing = await ops_repo.list_long_term(db, company_id, limit=50)
        if any(m.content == cleaned for m in existing):
            return False  # de-duplicate
        await ops_repo.add_long_term(db, company_id, cleaned[:2000], metadata or {})
        return True

    async def recall(self, db: AsyncSession, company_id: str | None, limit: int = 10) -> list[dict[str, Any]]:
        rows = await ops_repo.list_long_term(db, company_id, limit=limit)
        return [
            {
                "id": r.id,
                "scope": "long_term",
                "company_id": r.company_id,
                "content": r.content,
                "metadata": r.memory_metadata,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


long_term_memory = LongTermMemory()
