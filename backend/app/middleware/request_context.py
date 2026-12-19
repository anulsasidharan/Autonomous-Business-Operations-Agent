"""Request-ID, rate-limit and audit middleware.

TEACHING POINT: middleware runs for every request. We keep three small, single
purpose middlewares instead of one big one so each concept can be explained alone.
"""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.logging import log_event, request_id_ctx
from app.core.redis import get_redis

logger = logging.getLogger("http")


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        token = request_id_ctx.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = request_id
        duration_ms = int((time.perf_counter() - start) * 1000)
        if not request.url.path.startswith("/health"):
            log_event(
                logger,
                "request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=duration_ms,
                request_id=request_id,
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window counter per client per minute stored in Redis.

    PRODUCTION EXTENSION: use a sliding window / token bucket and key by user id after auth.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path.startswith("/health") or request.method == "OPTIONS":
            return await call_next(request)
        client = request.headers.get(
            "X-Forwarded-For", request.client.host if request.client else "anon"
        ).split(",")[0]
        window = int(time.time() // 60)
        key = f"ratelimit:{client}:{window}"
        try:
            redis = get_redis()
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 65)
        except Exception:  # never fail a request because Redis is down
            count = 0
        limit = settings.rate_limit_per_minute
        if count > limit:
            return JSONResponse(
                {"detail": "rate limit exceeded"}, status_code=429, headers={"Retry-After": "60"}
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(max(0, limit - count))
        return response


class AuditMiddleware(BaseHTTPMiddleware):
    """Writes an audit row for every successful mutating request."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        if request.method in ("POST", "PATCH", "PUT", "DELETE") and response.status_code < 400:
            user = getattr(request.state, "user", None)
            if user is not None and not request.url.path.endswith("/demo-login"):
                try:
                    from app.core.database import session_scope
                    from app.repositories.workflow import write_audit

                    parts = [p for p in request.url.path.split("/") if p]
                    resource_type = parts[2] if len(parts) > 2 else parts[-1]
                    resource_id = parts[3] if len(parts) > 3 else None
                    action = f"{resource_type}.{parts[-1] if len(parts) > 4 else request.method.lower()}"
                    async with session_scope() as db:
                        await write_audit(
                            db,
                            actor=user.email,
                            action=action,
                            resource_type=resource_type,
                            resource_id=resource_id,
                            details={
                                "method": request.method,
                                "path": request.url.path,
                                "status": response.status_code,
                            },
                            request_id=response.headers.get("X-Request-ID"),
                        )
                except Exception:
                    logger.exception("audit write failed")
        return response
