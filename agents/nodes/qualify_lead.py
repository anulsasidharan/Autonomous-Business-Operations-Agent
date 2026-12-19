"""Step 6: qualify the lead (supervisor, rules + LLM) and persist the qualification on the lead."""

from __future__ import annotations

from typing import Any

from agents.nodes.common import StepTimer, base_update, remember_working, skipped_steps, tracer_for
from agents.specialists import SupervisorAgent
from app.core.database import session_scope
from app.repositories import crm as crm_repo

NODE = "qualify_lead"
STATUS_FOR_STEP = {
    "book_meeting": "qualified",
    "send_reply": "qualified",
    "nurture": "qualified",
    "route_to_support": "disqualified",
    "ignore": "disqualified",
}


async def qualify_lead(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    lead = state["lead"]
    async with tracer.step(NODE):
        qualification, usage, ms = await SupervisorAgent().qualify(state)
        await tracer.llm_call(NODE, usage, ms, "lead qualification")
        async with session_scope() as db:
            row = await crm_repo.get_lead(db, lead["id"])
            if row:
                row.score = qualification["score"]
                row.fit = qualification["fit"]
                row.estimated_value = qualification.get("estimated_value")
                row.qualification = qualification
                row.research = state.get("research")
                row.status = STATUS_FOR_STEP.get(qualification["recommended_next_step"], row.status)
        wm = await remember_working(
            state, f"Qualify lead: {qualification['fit']} fit", NODE, qualification=qualification
        )
    steps = timer.done(
        f"{qualification['fit']} fit (score {qualification['score']}) -> {qualification['recommended_next_step']}"
    )
    steps.update(skipped_steps(state, NODE))  # spam skipped research/knowledge/crm
    return {
        "steps": steps,
        "completed_steps": [NODE],
        "current_step": NODE,
        "qualification": qualification,
        "token_usage": usage,
        "working_memory": wm,
    }


def route_after_qualify(state: dict[str, Any]) -> str:
    step = (state.get("qualification") or {}).get("recommended_next_step")
    return "memory_update" if step == "ignore" else "draft_response"


__all__ = ["qualify_lead", "route_after_qualify", "base_update"]
