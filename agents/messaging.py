"""Structured agent-to-agent communication.

    {
      "from_agent": "research_agent",
      "to_agent": "crm_agent",
      "task": "check_existing_relationship",
      "context": {"company": "Acme"}
    }

TEACHING POINT: agents do not "chat". One agent sends a *typed task* to
another, the receiver's handler runs once and returns a *typed result*. Every
message is stored (agent_messages table + workflow_events) so the UI can show
the conversation between agents without any hidden reasoning.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.core.database import session_scope
from app.core.observability import WorkflowTracer
from app.repositories import workflow as repo


async def send(
    *,
    workflow_run_id: str,
    from_agent: str,
    to_agent: str,
    task: str,
    context: dict[str, Any],
    handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    tracer: WorkflowTracer | None = None,
    step: str | None = None,
) -> dict[str, Any]:
    """Record the message, dispatch it to the handler, record the result. Returns the message dict."""
    async with session_scope() as db:
        row = await repo.add_agent_message(db, workflow_run_id, from_agent, to_agent, task, context)
        message_id, created_at = row.id, row.created_at.isoformat()
    if tracer:
        await tracer.record(
            "agent_message",
            f"{from_agent} -> {to_agent}: {task}",
            step=step,
            payload={"from_agent": from_agent, "to_agent": to_agent, "task": task, "context": context},
        )
    try:
        result = await handler(context)
    except Exception as exc:  # the caller decides how to recover; we still record the failure
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        async with session_scope() as db:
            await repo.set_agent_message_result(db, message_id, result)
        raise
    async with session_scope() as db:
        await repo.set_agent_message_result(db, message_id, _compact(result))
    return {
        "id": message_id,
        "workflow_run_id": workflow_run_id,
        "from_agent": from_agent,
        "to_agent": to_agent,
        "task": task,
        "context": context,
        "result": _compact(result),
        "created_at": created_at,
    }


def _compact(result: dict[str, Any]) -> dict[str, Any]:
    """Keep stored results small: lists are truncated, long strings shortened."""
    out: dict[str, Any] = {}
    for key, value in (result or {}).items():
        if isinstance(value, list):
            out[key] = value[:5]
        elif isinstance(value, str):
            out[key] = value[:500]
        elif isinstance(value, dict):
            out[key] = {k: (v[:200] if isinstance(v, str) else v) for k, v in list(value.items())[:12]}
        else:
            out[key] = value
    return out
