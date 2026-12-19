"""Short-term memory in Redis: conversation turns, session data, agent working state.

TEACHING POINT: short-term memory is *cheap and temporary*. It lives in Redis
with a TTL and is keyed by lead / workflow. Long-term memory (memory/long_term.py)
is curated and lives in the database.
"""

from __future__ import annotations

import json
from typing import Any

from app.core.redis import get_redis

DEFAULT_TTL = 60 * 60 * 24  # 24h


class ShortTermMemory:
    def __init__(self, ttl_seconds: int = DEFAULT_TTL) -> None:
        self.ttl = ttl_seconds

    # ---- conversation memory (per lead / email thread) ----
    async def append_turn(self, thread_id: str, role: str, content: str) -> None:
        key = f"conv:{thread_id}"
        redis = get_redis()
        await redis.rpush(key, json.dumps({"role": role, "content": content[:4000]}))
        await redis.ltrim(key, -50, -1)  # keep the last 50 turns
        await redis.expire(key, self.ttl)

    async def conversation(self, thread_id: str, last_n: int = 20) -> list[dict[str, str]]:
        raw = await get_redis().lrange(f"conv:{thread_id}", -last_n, -1)
        return [json.loads(r) for r in raw]

    # ---- agent working state (per workflow) ----
    async def set_state(self, workflow_id: str, key: str, value: Any) -> None:
        redis = get_redis()
        await redis.hset(f"wf:{workflow_id}", key, json.dumps(value, default=str))
        await redis.expire(f"wf:{workflow_id}", self.ttl)

    async def get_state(self, workflow_id: str, key: str, default: Any = None) -> Any:
        raw = await get_redis().hget(f"wf:{workflow_id}", key)
        return json.loads(raw) if raw else default

    async def get_all_state(self, workflow_id: str) -> dict[str, Any]:
        raw = await get_redis().hgetall(f"wf:{workflow_id}")
        return {k: json.loads(v) for k, v in raw.items()}

    # ---- session data (per user) ----
    async def set_session(self, user_id: str, data: dict[str, Any], ttl: int = 3600) -> None:
        await get_redis().set(f"session:{user_id}", json.dumps(data, default=str), ex=ttl)

    async def get_session(self, user_id: str) -> dict[str, Any] | None:
        raw = await get_redis().get(f"session:{user_id}")
        return json.loads(raw) if raw else None

    # ---- generic cache ----
    async def cache_get(self, key: str) -> Any:
        raw = await get_redis().get(f"cache:{key}")
        return json.loads(raw) if raw else None

    async def cache_set(self, key: str, value: Any, ttl: int = 300) -> None:
        await get_redis().set(f"cache:{key}", json.dumps(value, default=str), ex=ttl)


short_term_memory = ShortTermMemory()
