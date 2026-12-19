"""Step 7: draft the personalised reply (supervisor -> email_agent) and decide whether approval is needed."""

from __future__ import annotations

from typing import Any

from agents import messaging
from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import EmailAgent, SupervisorAgent
from app.core.database import session_scope
from app.repositories import crm as crm_repo

NODE = "draft_response"


async def draft_response(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    lead = state["lead"]
    holder: dict[str, Any] = {}

    async def _handle(context: dict[str, Any]) -> dict[str, Any]:
        draft, usage, ms = await EmailAgent().draft(state)
        holder.update(draft=draft, usage=usage, ms=ms)
        return {
            "ok": True,
            "subject": draft["subject"],
            "words": len(draft["body"].split()),
            "citations": len(draft["citations"]),
        }

    async with tracer.step(NODE):
        message = await messaging.send(
            workflow_run_id=state["workflow_run_id"],
            from_agent="supervisor",
            to_agent="email_agent",
            task="draft_reply",
            context={
                "company": lead.get("company_name"),
                "next_step": (state.get("qualification") or {}).get("recommended_next_step"),
            },
            handler=_handle,
            tracer=tracer,
            step=NODE,
        )
        draft = holder["draft"]
        await tracer.llm_call(NODE, holder["usage"], holder["ms"], "reply drafting")
        gate = SupervisorAgent.approval_decision(state)
        async with session_scope() as db:
            row = await crm_repo.get_lead(db, lead["id"])
            if row:
                row.drafted_reply = draft
        wm = await remember_working(
            state, "Draft reply & decide approval", NODE, draft_subject=draft["subject"], approval=gate
        )
    return base_update(
        state,
        timer,
        f"Reply drafted ({len(draft['body'].split())} words); approval {'required: ' + ', '.join(gate['actions']) if gate['required'] else 'not required'}",
        drafted_reply=draft,
        approval_status="pending" if gate["required"] else "not_required",
        approval_gate=gate,
        token_usage=holder["usage"],
        agent_messages=[message],
        working_memory=wm,
    )


def route_after_draft(state: dict[str, Any]) -> str:
    return "approval" if state.get("approval_status") == "pending" else "crm_update"
