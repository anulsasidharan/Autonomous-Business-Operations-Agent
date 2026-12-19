"""Step 4: product knowledge lookup (supervisor -> knowledge_agent, RAG over semantic memory)."""

from __future__ import annotations

from typing import Any

from agents import messaging
from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import KnowledgeAgent

NODE = "knowledge_lookup"


async def knowledge_lookup(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    inquiry = state.get("inquiry") or {}
    holder: dict[str, Any] = {}

    async def _handle(context: dict[str, Any]) -> dict[str, Any]:
        evidence, info = await KnowledgeAgent().lookup(inquiry, tracer)
        holder.update(evidence=evidence, info=info)
        return {"ok": info["ok"], "results": [e["title"] for e in evidence], "query": info["query"][:120]}

    async with tracer.step(NODE):
        message = await messaging.send(
            workflow_run_id=state["workflow_run_id"],
            from_agent="supervisor",
            to_agent="knowledge_agent",
            task="find_product_knowledge",
            context={
                "products": inquiry.get("products_of_interest") or [],
                "summary": inquiry.get("summary", "")[:200],
            },
            handler=_handle,
            tracer=tracer,
            step=NODE,
        )
        wm = await remember_working(
            state,
            "Look up product knowledge",
            NODE,
            knowledge=[e["title"] for e in holder.get("evidence", [])],
        )
    evidence = holder.get("evidence") or []
    return base_update(
        state,
        timer,
        f"{len(evidence)} knowledge snippets: " + ", ".join(e["title"] for e in evidence[:3]),
        knowledge_evidence=evidence,
        agent_messages=[message],
        working_memory=wm,
    )
