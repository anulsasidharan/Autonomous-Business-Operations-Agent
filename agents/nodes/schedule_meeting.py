"""Step 11: schedule the discovery meeting (calendar_agent; falls back to a follow-up task on calendar failure)."""

from __future__ import annotations

from typing import Any

from agents import messaging
from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import CalendarAgent
from app.core.config import settings
from app.core.database import session_scope
from app.repositories import crm as crm_repo
from app.repositories import workflow as repo
from app.tools.policy import registry

NODE = "schedule_meeting"


async def schedule_meeting(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    lead = state["lead"]
    approved = (
        state.get("approval_status") == "approved"
        or settings.demo_auto_approve_meetings
        or not settings.approval_required_create_meeting
    )
    holder: dict[str, Any] = {"retries": []}

    async def _handle(context: dict[str, Any]) -> dict[str, Any]:
        agent = CalendarAgent()
        slot, r1, degraded_slots = await agent.find_slot(tracer)
        holder["retries"].extend(r1)
        if degraded_slots:
            holder["degraded"] = True
            return {"ok": False, "error": "calendar unavailable"}
        meeting, r2, degraded_create = await agent.propose_meeting(lead, slot, approved, tracer)
        holder["retries"].extend(r2)
        holder["meeting"] = meeting
        holder["degraded"] = degraded_create
        return {"ok": meeting is not None, "meeting_id": (meeting or {}).get("meeting_id"), "slot": slot}

    errors: list[str] = []
    async with tracer.step(NODE):
        message = await messaging.send(
            workflow_run_id=state["workflow_run_id"],
            from_agent="supervisor",
            to_agent="calendar_agent",
            task="book_discovery_call",
            context={
                "company": lead.get("company_name"),
                "attendee": lead.get("contact_email"),
                "approved": approved,
            },
            handler=_handle,
            tracer=tracer,
            step=NODE,
        )
        meeting = holder.get("meeting")
        async with session_scope() as db:
            if meeting:
                await repo.add_agent_action(
                    db,
                    agent="calendar_agent",
                    action="create_meeting",
                    summary=f"Discovery call proposed for {meeting['start'][:16]}",
                    workflow_run_id=state["workflow_run_id"],
                    lead_id=lead.get("id"),
                )
                await crm_repo.add_activity(
                    db,
                    lead["company_id"],
                    "meeting",
                    f"Discovery call proposed ({meeting['start'][:16]})",
                    "agent",
                    lead.get("contact_id"),
                )
                row = await crm_repo.get_lead(db, lead["id"])
                if row:
                    row.status = "meeting_booked"
        if holder.get("degraded"):
            # FALLBACK: calendar failed -> follow-up task so a human books the meeting manually.
            result = await registry.execute(
                "create_task",
                {
                    "title": f"Book discovery call manually with {lead.get('company_name')} (calendar unavailable)",
                    "due_in_days": 1,
                    "description": "Calendar provider failed during the automated workflow.",
                    "lead_id": lead.get("id"),
                    "company_id": lead.get("company_id"),
                    "kind": "call",
                },
            )
            await tracer.tool_call(
                "create_task",
                {"title": "Book meeting manually"},
                "fallback task created" if result.ok else "failed",
                result.duration_ms,
                step=NODE,
            )
            errors.append("schedule_meeting: calendar unavailable - fallback follow-up task created")
            async with session_scope() as db:
                await repo.add_agent_action(
                    db,
                    agent="calendar_agent",
                    action="create_task",
                    summary="Calendar unavailable - manual booking task created",
                    workflow_run_id=state["workflow_run_id"],
                    lead_id=lead.get("id"),
                    status="fallback",
                )
        wm = await remember_working(state, "Schedule discovery meeting", NODE, meeting=meeting)
    summary = (
        f"Discovery call proposed for {meeting['start'][:16]}"
        if meeting
        else "Calendar unavailable - manual booking task created"
        if holder.get("degraded")
        else "Meeting not created (approval required)"
    )
    return base_update(
        state,
        timer,
        summary,
        meeting_id=(meeting or {}).get("meeting_id"),
        retries=holder["retries"],
        agent_messages=[message],
        working_memory=wm,
        errors=errors,
    )
