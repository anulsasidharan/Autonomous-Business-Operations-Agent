"""Step 9: update the CRM (crm_agent, approval-gated tool, retry + pending fallback on outage)."""

from __future__ import annotations

from typing import Any

from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import CRMAgent
from app.core.config import settings
from app.core.database import session_scope
from app.repositories import workflow as repo

NODE = "crm_update"


def planned_updates(state: dict[str, Any]) -> list[dict[str, Any]]:
    lead = state["lead"]
    q = state.get("qualification") or {}
    research = state.get("research") or {}
    next_step = q.get("recommended_next_step")
    status = {
        "book_meeting": "contacted",
        "send_reply": "contacted",
        "nurture": "qualified",
        "route_to_support": "disqualified",
    }.get(next_step, "qualified")
    updates = [
        {
            "entity": "lead",
            "crm_id": lead["id"],
            "changes": {
                "status": status,
                "score": q.get("score"),
                "fit": q.get("fit"),
                "estimated_value": q.get("estimated_value"),
                "owner": "sales-team",
            },
        }
    ]
    if research.get("industry") and research.get("industry") != "unknown":
        updates.append(
            {"entity": "company", "crm_id": lead["company_id"], "changes": {"industry": research["industry"]}}
        )
    return updates


async def crm_update(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    approved = state.get("approval_status") == "approved" or not settings.approval_required_crm_update
    async with tracer.step(NODE):
        applied, retries, degraded = await CRMAgent().apply_updates(planned_updates(state), approved, tracer)
        async with session_scope() as db:
            for upd in applied:
                await repo.add_agent_action(
                    db,
                    agent="crm_agent",
                    action="update_crm_record",
                    summary=f"{upd['entity']} {upd['crm_id'][:8]} -> {upd['status']}",
                    workflow_run_id=state["workflow_run_id"],
                    lead_id=state["lead"].get("id"),
                    status=upd["status"],
                    payload=upd["changes"],
                )
        wm = await remember_working(
            state,
            "Update CRM records",
            NODE,
            crm_updates=[{"entity": u["entity"], "status": u["status"]} for u in applied],
        )
    errors = ["crm_update: CRM unavailable - updates left pending for manual sync"] if degraded else []
    return base_update(
        state,
        timer,
        ", ".join(f"{u['entity']}: {u['status']}" for u in applied),
        crm_updates=applied,
        retries=retries,
        working_memory=wm,
        errors=errors,
    )
