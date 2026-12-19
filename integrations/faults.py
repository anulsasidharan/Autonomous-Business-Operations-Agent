"""Fault injection for failure-recovery demos.

TEACHING POINT: production integrations fail - CRMs go down, calendars time
out, LLM providers return 5xx. Instead of hoping, we *inject* those failures
on purpose (POST /workflows/simulate-failure) and show how the workflow
retries, falls back or asks a human. The flag lives in Redis keyed by the
workflow id so it can be set by the API and read by the mock adapters.
"""

from __future__ import annotations

import asyncio
from typing import Literal

from app.core.config import settings
from app.core.logging import workflow_id_ctx
from app.core.redis import get_redis

FaultKind = Literal["crm_unavailable", "calendar_failure", "tool_timeout", "llm_error", "bad_input"]
FAULT_KINDS: tuple[str, ...] = (
    "crm_unavailable",
    "calendar_failure",
    "tool_timeout",
    "llm_error",
    "bad_input",
)


class FaultInjector:
    async def arm(self, workflow_run_id: str, fault: str, max_hits: int = 99) -> None:
        """Arm a fault for one workflow. `max_hits` limits how many calls fail (llm_error fails once)."""
        await get_redis().hset(f"fault:{workflow_run_id}", mapping={"kind": fault, "remaining": max_hits})
        await get_redis().expire(f"fault:{workflow_run_id}", 3600)

    async def clear(self, workflow_run_id: str) -> None:
        await get_redis().delete(f"fault:{workflow_run_id}")

    async def active(self, workflow_run_id: str | None = None) -> str | None:
        wid = workflow_run_id or workflow_id_ctx.get()
        if not wid:
            return None
        data = await get_redis().hgetall(f"fault:{wid}")
        if not data or int(data.get("remaining", 0)) <= 0:
            return None
        return data.get("kind")

    async def consume(self, kind: str) -> bool:
        """Return True (and decrement the counter) if `kind` is armed for the current workflow."""
        wid = workflow_id_ctx.get()
        if not wid:
            return False
        key = f"fault:{wid}"
        data = await get_redis().hgetall(key)
        if not data or data.get("kind") != kind or int(data.get("remaining", 0)) <= 0:
            return False
        await get_redis().hincrby(key, "remaining", -1)
        return True

    async def maybe_fail(
        self, kind: str, error: type[Exception] = ConnectionError, message: str = ""
    ) -> None:
        """Raise `error` when `kind` is armed. Used by mock adapters."""
        if await self.consume(kind):
            raise error(message or f"injected fault: {kind}")

    async def maybe_hang(self) -> None:
        """Simulate a slow dependency (sleeps longer than the tool timeout)."""
        if await self.consume("tool_timeout"):
            await asyncio.sleep(settings.tool_timeout_seconds + 1)


fault_injector = FaultInjector()
