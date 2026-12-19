"""Step 5: CRM check (research_agent -> crm_agent "check_existing_relationship") + memory recall.

Failure recovery: if the CRM is unavailable the agent retries, then continues
with an empty snapshot and creates a manual task "Verify CRM record".
"""

from __future__ import annotations

from typing import Any

from agents import messaging
from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import CRMAgent
from app.core.database import session_scope
from app.repositories import workflow as repo
from app.tools.policy import registry
from memory.memory_service import memory_service

NODE = "crm_check"


async def crm_check(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    lead = state["lead"]
    holder: dict[str, Any] = {}

    async def _handle(context: dict[str, Any]) -> dict[str, Any]:
        snapshot, retries, degraded = await CRMAgent().check_relationship(
            context["company_id"], context["company"], context["contact_email"], tracer
        )
        holder.update(snapshot=snapshot, retries=retries, degraded=degraded)
        return {
            "ok": not degraded,
            "existing_relationship": snapshot.get("existing_relationship"),
            "opportunities": len(snapshot.get("opportunities", [])),
            "activities": len(snapshot.get("activities", [])),
        }

    errors: list[str] = []
    async with tracer.step(NODE):
        message = await messaging.send(
            workflow_run_id=state["workflow_run_id"],
            from_agent="research_agent",
            to_agent="crm_agent",
            task="check_existing_relationship",
            context={
                "company": lead.get("company_name"),
                "company_id": lead.get("company_id"),
                "contact_email": lead.get("contact_email"),
            },
            handler=_handle,
            tracer=tracer,
            step=NODE,
        )
        snapshot = holder.get("snapshot") or {}
        if holder.get("degraded"):
            errors.append(
                "crm_check: CRM unavailable - continued with empty snapshot, manual verification task created"
            )
            result = await registry.execute(
                "create_task",
                {
                    "title": f"Verify CRM record for {lead.get('company_name')} (CRM was unavailable)",
                    "due_in_days": 1,
                    "description": "The CRM could not be reached during the automated workflow. Verify the company/contact records manually.",
                    "lead_id": lead.get("id"),
                    "company_id": lead.get("company_id"),
                    "kind": "review",
                },
            )
            await tracer.tool_call(
                "create_task",
                {"title": "Verify CRM record"},
                "manual task created" if result.ok else "failed",
                result.duration_ms,
                step=NODE,
            )
            async with session_scope() as db:
                await repo.add_agent_action(
                    db,
                    agent="crm_agent",
                    action="create_task",
                    summary="CRM unavailable - manual verification task created",
                    workflow_run_id=state["workflow_run_id"],
                    lead_id=lead.get("id"),
                    status="fallback",
                )
        recall = await memory_service.recall(lead.get("company_id"), workflow_run_id=state["workflow_run_id"])
        recall.pop("working", None)
        recall.pop("semantic", None)
        wm = await remember_working(
            state,
            "Check CRM relationship & recall memory",
            NODE,
            crm={
                "existing_relationship": snapshot.get("existing_relationship"),
                "degraded": holder.get("degraded", False),
            },
            memory={
                "episodic": len(recall.get("episodic", [])),
                "long_term": len(recall.get("long_term", [])),
            },
        )
    summary = (
        "CRM unavailable - fallback used"
        if holder.get("degraded")
        else f"{'Existing' if snapshot.get('existing_relationship') else 'New'} relationship; "
        f"{len(snapshot.get('opportunities', []))} opportunities, {len(snapshot.get('activities', []))} activities, "
        f"{len(recall.get('episodic', []))} past episodes"
    )
    return base_update(
        state,
        timer,
        summary,
        crm_snapshot=snapshot,
        memory_recall=recall,
        retries=holder.get("retries") or [],
        agent_messages=[message],
        working_memory=wm,
        errors=errors,
    )
