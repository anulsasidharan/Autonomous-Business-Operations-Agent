"""Step 3: research the company (supervisor -> research_agent via a structured message)."""

from __future__ import annotations

from typing import Any

from agents import messaging
from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import ResearchAgent

NODE = "research_company"


async def research_company(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    lead = state["lead"]
    usage: dict[str, Any] = {}
    holder: dict[str, Any] = {}

    async def _handle(context: dict[str, Any]) -> dict[str, Any]:
        research, u, ms, retries, degraded = await ResearchAgent().run(
            context["company"], context.get("domain", ""), tracer
        )
        holder.update(research=research, usage=u, ms=ms, retries=retries, degraded=degraded)
        return {
            "ok": not degraded,
            "summary": research.get("summary"),
            "industry": research.get("industry"),
            "provider": research.get("provider"),
        }

    async with tracer.step(NODE):
        message = await messaging.send(
            workflow_run_id=state["workflow_run_id"],
            from_agent="supervisor",
            to_agent="research_agent",
            task="research_company",
            context={"company": lead.get("company_name"), "domain": lead.get("domain", "")},
            handler=_handle,
            tracer=tracer,
            step=NODE,
        )
        usage = holder.get("usage") or {}
        if holder.get("ms"):
            await tracer.llm_call(NODE, usage, holder["ms"], "research summary")
        wm = await remember_working(
            state, f"Research {lead.get('company_name')}", NODE, research=holder.get("research")
        )
    research = holder.get("research") or {}
    return base_update(
        state,
        timer,
        ("(degraded) " if holder.get("degraded") else "") + (research.get("summary") or "")[:140],
        research=research,
        token_usage=usage,
        retries=holder.get("retries") or [],
        agent_messages=[message],
        working_memory=wm,
        errors=[f"research_company: {holder.get('degraded') and 'tool unavailable, fallback used' or ''}"]
        if holder.get("degraded")
        else [],
    )
