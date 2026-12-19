"""Follow-Up Agent: manages follow-up dates, pending actions and next steps (internal tasks, no external side effect)."""

from __future__ import annotations

from typing import Any

from agents import prompts
from agents.schemas import FollowUpPlan
from agents.specialists.base import call_structured, is_offline_demo_text
from app.core.observability import WorkflowTracer
from app.tools.policy import registry

DEFAULT_DUE_DAYS = {"book_meeting": 1, "send_reply": 3, "nurture": 14, "route_to_support": 1, "ignore": 0}


class FollowUpAgent:
    name = "follow_up_agent"
    role = "Follow-ups & next steps"
    description = "Plans follow-up dates and creates internal tasks so nothing falls through the cracks."
    tools = ["create_task", "list_open_tasks"]

    async def plan(self, state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], int]:
        lead = state.get("lead") or {}
        qualification = state.get("qualification") or {}
        next_step = qualification.get("recommended_next_step", "send_reply")
        prompt = (
            f"Company: {lead.get('company_name')}\nContact: {lead.get('contact_name')}\n"
            f"Qualification: fit={qualification.get('fit')} next_step={next_step}\n"
            f"Approval status: {state.get('approval_status')}\nMeeting scheduled: {bool(state.get('meeting_id'))}"
        )
        result, usage, ms = await call_structured(FollowUpPlan, prompts.FOLLOW_UP_SYSTEM, prompt)
        plan = result.model_dump()
        if is_offline_demo_text(plan["title"]) or not plan["title"]:
            plan["title"] = {
                "book_meeting": f"Confirm discovery call with {lead.get('company_name')}",
                "send_reply": f"Check for a reply from {lead.get('company_name')}",
                "nurture": f"Nurture touchpoint: {lead.get('company_name')}",
                "route_to_support": f"Confirm support picked up {lead.get('company_name')}'s request",
            }.get(next_step, f"Follow up with {lead.get('company_name')}")
            plan["due_in_days"] = DEFAULT_DUE_DAYS.get(next_step, 3)
            plan["kind"] = "call" if next_step == "book_meeting" else "email"
            plan["description"] = f"Auto-planned by the follow-up agent (next step: {next_step})."
        return plan, usage, ms

    async def create(
        self, plan: dict[str, Any], lead: dict[str, Any], tracer: WorkflowTracer | None = None
    ) -> dict[str, Any] | None:
        args = {
            "title": plan["title"],
            "due_in_days": int(plan.get("due_in_days", 3)),
            "description": plan.get("description", ""),
            "lead_id": lead.get("id"),
            "company_id": lead.get("company_id"),
            "kind": plan.get("kind", "follow_up"),
        }
        result = await registry.execute("create_task", args)
        if tracer:
            await tracer.tool_call(
                "create_task",
                args,
                "created" if result.ok else (result.error or "failed"),
                result.duration_ms,
                step="create_follow_up",
            )
        return result.output if result.ok else None
