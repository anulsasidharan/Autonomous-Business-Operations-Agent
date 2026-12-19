"""Failure recovery helpers: retry with backoff, then fallback, always recorded.

TEACHING POINT: every external call in the workflow goes through
`run_with_recovery`. It retries transient errors a bounded number of times,
then either returns a *fallback* value (degraded but safe) or re-raises so the
graph can mark the run `needs_intervention`. Every attempt is written to the
workflow state (`retries[]`) and to `workflow_events` (retry / fallback), so
the UI and the audit log show exactly what happened.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings
from app.core.observability import WorkflowTracer


@dataclass
class RecoveryOutcome:
    value: Any
    ok: bool
    attempts: int
    used_fallback: bool
    error: str | None
    retries: list[dict[str, Any]] = field(default_factory=list)
    duration_ms: int = 0


async def run_with_recovery(
    fn: Callable[[], Awaitable[Any]],
    *,
    step: str,
    tool: str,
    tracer: WorkflowTracer | None = None,
    retries: int | None = None,
    backoff: float | None = None,
    timeout: float | None = None,
    fallback: Callable[[Exception], Awaitable[Any]] | None = None,
    fallback_description: str = "",
) -> RecoveryOutcome:
    """Call `fn()` with timeout + retries. On final failure use `fallback(exc)` if given."""
    max_retries = settings.tool_max_retries if retries is None else retries
    wait = settings.tool_retry_backoff_seconds if backoff is None else backoff
    limit = settings.tool_timeout_seconds if timeout is None else timeout
    records: list[dict[str, Any]] = []
    started = time.perf_counter()
    last_error: Exception | None = None

    for attempt in range(1, max_retries + 2):  # first try + N retries
        try:
            value = await asyncio.wait_for(fn(), timeout=limit)
            return RecoveryOutcome(
                value=value,
                ok=True,
                attempts=attempt,
                used_fallback=False,
                error=None,
                retries=records,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        except TimeoutError:
            last_error = TimeoutError(f"{tool} timed out after {limit}s")
        except Exception as exc:  # noqa: BLE001 - we decide what to do with it below
            last_error = exc
        message = f"{type(last_error).__name__}: {last_error}"[:300]
        if attempt <= max_retries:
            records.append({"step": step, "attempt": attempt, "error": message, "outcome": "retried"})
            if tracer:
                await tracer.retry(step, tool, attempt, message)
            await asyncio.sleep(wait * attempt)

    assert last_error is not None
    message = f"{type(last_error).__name__}: {last_error}"[:300]
    if fallback is not None:
        records.append({"step": step, "attempt": max_retries + 1, "error": message, "outcome": "fallback"})
        if tracer:
            await tracer.fallback(step, tool, fallback_description or "using fallback value")
        value = await fallback(last_error)
        return RecoveryOutcome(
            value=value,
            ok=False,
            attempts=max_retries + 1,
            used_fallback=True,
            error=message,
            retries=records,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    records.append({"step": step, "attempt": max_retries + 1, "error": message, "outcome": "manual"})
    if tracer:
        await tracer.record(
            "error",
            f"{tool} failed after {max_retries + 1} attempts - manual intervention",
            step=step,
            tool=tool,
        )
    return RecoveryOutcome(
        value=None,
        ok=False,
        attempts=max_retries + 1,
        used_fallback=False,
        error=message,
        retries=records,
        duration_ms=int((time.perf_counter() - started) * 1000),
    )
