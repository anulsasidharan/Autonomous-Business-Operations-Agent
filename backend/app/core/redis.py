"""Redis client factory (real Redis or in-process fakeredis).

TEACHING POINT: Redis is used for four different jobs in this project -
rate limiting, retrieval cache, short-term conversation memory and agent
working state. All of them are key/value operations with a TTL.
"""

from __future__ import annotations

import logging

from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)
_client: Redis | None = None


def get_redis() -> Redis:
    """Return a shared async Redis client. Falls back to fakeredis when no URL is configured."""
    global _client
    if _client is not None:
        return _client
    if settings.redis_url and not settings.use_fake_redis:
        _client = Redis.from_url(settings.redis_url, decode_responses=True)
        logger.info("Using Redis at %s", settings.redis_url.split("@")[-1])
    else:
        import fakeredis.aioredis

        _client = fakeredis.aioredis.FakeRedis(decode_responses=True)
        logger.info("Using in-process fakeredis (set REDIS_URL for a real server)")
    return _client


def redis_kind() -> str:
    return "real" if settings.redis_url and not settings.use_fake_redis else "fake"


async def check_redis() -> dict:
    try:
        pong = await get_redis().ping()
        return {"status": "ok" if pong else "error", "detail": redis_kind()}
    except Exception as exc:  # pragma: no cover
        return {"status": "error", "detail": str(exc)[:200]}


async def reset_redis_for_tests() -> None:
    global _client
    if _client is not None:
        await _client.flushall()
