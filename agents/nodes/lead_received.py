"""Step 1: lead received - load the lead, mark it as being worked on, start working memory."""

from __future__ import annotations

from typing import Any

from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from app.core.database import session_scope
from app.repositories import crm as crm_repo

NODE = "lead_received"


async def lead_received(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    lead = state["lead"]
    async with tracer.step(NODE):
        async with session_scope() as db:
            row = await crm_repo.get_lead(db, lead["id"])
            if row:
                row.status = "researching"
                row.workflow_run_id = state["workflow_run_id"]
        wm = await remember_working(
            state,
            f"Process inbound lead from {lead.get('company_name')}",
            NODE,
            lead_id=lead["id"],
            company=lead.get("company_name"),
            contact_email=lead.get("contact_email"),
            injected_fault=state.get("injected_fault"),
        )
    return base_update(
        state,
        timer,
        f"Lead from {lead.get('contact_name')} at {lead.get('company_name')} received via {lead.get('source', 'email')}",
        working_memory=wm,
    )
