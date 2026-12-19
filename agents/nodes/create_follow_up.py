"""Step 10: create the follow-up task (follow_up_agent; internal action, no approval needed)."""

from __future__ import annotations

from typing import Any

from agents import messaging
from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import FollowUpAgent
from app.core.database import session_scope
from app.repositories import workflow as repo

NODE = "create_follow_up"


async def create_follow_up(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    lead = state["lead"]
    holder: dict[str, Any] = {}

    async def _handle(context: dict[str, Any]) -> dict[str, Any]:
        agent = FollowUpAgent()
        plan, usage, ms = await agent.plan(state)
        task = await agent.create(plan, lead, tracer)
        holder.update(plan=plan, usage=usage, ms=ms, task=task)
        return {
            "ok": task is not None,
            "task_id": (task or {}).get("task_id"),
            "title": plan["title"],
            "due_in_days": plan["due_in_days"],
        }

    async with tracer.step(NODE):
        message = await messaging.send(
            workflow_run_id=state["workflow_run_id"],
            from_agent="supervisor",
            to_agent="follow_up_agent",
            task="plan_follow_up",
            context={
                "company": lead.get("company_name"),
                "next_step": (state.get("qualification") or {}).get("recommended_next_step"),
            },
            handler=_handle,
            tracer=tracer,
            step=NODE,
        )
        await tracer.llm_call(NODE, holder["usage"], holder["ms"], "follow-up planning")
        task = holder.get("task")
        if task:
            async with session_scope() as db:
                await repo.add_agent_action(
                    db,
                    agent="follow_up_agent",
                    action="create_task",
                    summary=f"Task: {task['title']} (due {task['due_at'][:10]})",
                    workflow_run_id=state["workflow_run_id"],
                    lead_id=lead.get("id"),
                )
        wm = await remember_working(state, "Create follow-up task", NODE, follow_up=holder.get("plan"))
    return base_update(
        state,
        timer,
        f"{holder['plan']['title']} (due in {holder['plan']['due_in_days']} days)"
        if task
        else "Task creation failed",
        follow_up_task_id=(task or {}).get("task_id"),
        token_usage=holder["usage"],
        agent_messages=[message],
        working_memory=wm,
        errors=[] if task else ["create_follow_up: task creation failed"],
    )


def route_after_follow_up(state: dict[str, Any]) -> str:
    step = (state.get("qualification") or {}).get("recommended_next_step")
    return "schedule_meeting" if step == "book_meeting" else "memory_update"
