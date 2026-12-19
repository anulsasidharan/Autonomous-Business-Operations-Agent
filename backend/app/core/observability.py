"""Workflow tracing: step timings, tool calls, LLM usage, retries, errors.

TEACHING POINT: we expose *inspectable* workflow information (which step ran,
how long it took, which tool was called, how many tokens were used, which
retries/fallbacks happened). We never store or expose hidden chain-of-thought.

LangSmith: set LANGCHAIN_TRACING_V2=true + LANGCHAIN_API_KEY and every LLM call
is traced automatically by LangChain - no code change required.
"""

from __future__ import annotations

import json
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any

from app.core.config import settings
from app.core.database import session_scope
from app.core.logging import log_event, workflow_id_ctx
from app.models import WorkflowEvent

logger = logging.getLogger("workflow")


def configure_langsmith() -> bool:
    """Push LangSmith settings into the environment LangChain reads."""
    if settings.langchain_tracing_v2 and settings.langchain_api_key:
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = settings.langchain_api_key
        os.environ["LANGCHAIN_PROJECT"] = settings.langchain_project
        return True
    return False


class WorkflowTracer:
    """Records workflow events for one run. Cheap to construct; one DB write per event."""

    def __init__(self, workflow_run_id: str, lead_id: str | None = None) -> None:
        self.workflow_run_id = workflow_run_id
        self.lead_id = lead_id
        workflow_id_ctx.set(workflow_run_id)

    async def record(
        self,
        event_type: str,
        message: str = "",
        *,
        step: str | None = None,
        tool: str | None = None,
        duration_ms: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        log_event(logger, event_type, step=step, tool=tool, duration_ms=duration_ms, detail=message)
        try:
            async with session_scope() as db:
                db.add(
                    WorkflowEvent(
                        workflow_run_id=self.workflow_run_id,
                        lead_id=self.lead_id,
                        event_type=event_type,
                        step=step,
                        tool=tool,
                        message=message[:2000],
                        duration_ms=duration_ms,
                        payload=_safe_payload(payload or {}),
                    )
                )
        except Exception:  # never let telemetry break the workflow
            logger.exception("failed to persist workflow event")

    @asynccontextmanager
    async def step(self, name: str):
        """`async with tracer.step("research_company"): ...` records start/finish/duration."""
        start = time.perf_counter()
        await self.record("step_started", f"{name} started", step=name)
        try:
            yield
        except Exception as exc:
            ms = int((time.perf_counter() - start) * 1000)
            await self.record("error", f"{name} failed: {exc}", step=name, duration_ms=ms)
            raise
        ms = int((time.perf_counter() - start) * 1000)
        await self.record("step_completed", f"{name} completed", step=name, duration_ms=ms)

    async def tool_call(
        self, tool: str, arguments: dict, result_summary: str, duration_ms: int, step: str | None = None
    ) -> None:
        await self.record(
            "tool_called",
            f"{tool}: {result_summary}"[:500],
            step=step,
            tool=tool,
            duration_ms=duration_ms,
            payload={"arguments": arguments},
        )

    async def llm_call(self, step: str, usage: dict[str, Any], duration_ms: int, purpose: str = "") -> None:
        await self.record(
            "llm_called",
            f"LLM call ({purpose or step}) - {usage.get('total_tokens', 0)} tokens",
            step=step,
            duration_ms=duration_ms,
            payload=usage,
        )

    async def retry(self, step: str, tool: str, attempt: int, error: str) -> None:
        await self.record(
            "retry", f"{tool} attempt {attempt} failed: {error}"[:500], step=step, tool=tool, payload={}
        )

    async def fallback(self, step: str, tool: str, description: str) -> None:
        await self.record("fallback", f"{tool}: {description}"[:500], step=step, tool=tool)


def _safe_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep payloads JSON-serialisable and small."""
    try:
        text = json.dumps(payload, default=str)
    except Exception:
        return {"repr": repr(payload)[:1000]}
    if len(text) > 20000:
        return {"truncated": True, "preview": text[:2000]}
    return json.loads(text)


class UsageAccumulator:
    """Sums token usage across all LLM calls in a workflow."""

    def __init__(self) -> None:
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.estimated_cost_usd = 0.0

    def add(self, usage: dict[str, Any]) -> None:
        self.prompt_tokens += int(usage.get("prompt_tokens", 0))
        self.completion_tokens += int(usage.get("completion_tokens", 0))
        self.estimated_cost_usd += float(usage.get("estimated_cost_usd", 0.0))

    def as_dict(self) -> dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
        }


def merge_usage(a: dict[str, Any] | None, b: dict[str, Any] | None) -> dict[str, Any]:
    acc = UsageAccumulator()
    acc.add(a or {})
    acc.add(b or {})
    return acc.as_dict()
