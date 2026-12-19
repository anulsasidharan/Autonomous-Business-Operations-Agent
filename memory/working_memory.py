"""WORKING MEMORY - what the agent is doing *right now* (Redis, per workflow, TTL).

    current task, current step, immediate data (the email, the lead, partial results)

TEACHING POINT: working memory is scratch space. It disappears when the
workflow is done; anything worth keeping is promoted to episodic / long-term
memory by the `memory_update` node.
"""

from __future__ import annotations

import json
from typing import Any

from app.core.redis import get_redis

TTL = 60 * 60 * 6  # 6h - long enough to wait for a human approval in a demo


class WorkingMemory:
    def _key(self, workflow_run_id: str) -> str:
        return f"working:{workflow_run_id}"

    async def set_task(self, workflow_run_id: str, current_task: str, current_step: str) -> None:
        redis = get_redis()
        await redis.hset(
            self._key(workflow_run_id), mapping={"current_task": current_task, "current_step": current_step}
        )
        await redis.expire(self._key(workflow_run_id), TTL)

    async def put(self, workflow_run_id: str, key: str, value: Any) -> None:
        redis = get_redis()
        await redis.hset(self._key(workflow_run_id), f"data:{key}", json.dumps(value, default=str))
        await redis.expire(self._key(workflow_run_id), TTL)

    async def get(self, workflow_run_id: str, key: str, default: Any = None) -> Any:
        raw = await get_redis().hget(self._key(workflow_run_id), f"data:{key}")
        return json.loads(raw) if raw else default

    async def snapshot(self, workflow_run_id: str) -> dict[str, Any]:
        raw = await get_redis().hgetall(self._key(workflow_run_id))
        data = {k[5:]: json.loads(v) for k, v in raw.items() if k.startswith("data:")}
        return {
            "current_task": raw.get("current_task", ""),
            "current_step": raw.get("current_step", "lead_received"),
            "data": data,
        }

    async def clear(self, workflow_run_id: str) -> None:
        await get_redis().delete(self._key(workflow_run_id))


working_memory = WorkingMemory()
