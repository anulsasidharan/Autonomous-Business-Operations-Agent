"""Step 8: human approval gate (durable pause) - then send the approved reply.

TEACHING POINT: `interrupt()` pauses the graph and persists its state in the
checkpointer (a SQLite file, so the backend can restart while the human thinks).
The API creates an approval request; a human approves later (optionally editing
the reply); `Command(resume=decision)` continues from *this* node. Everything
before `interrupt()` re-runs on resume, so keep it tiny.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from app.core.database import session_scope
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo
from app.tools.policy import registry

NODE = "approval"


async def approval(state: dict[str, Any]) -> dict[str, Any]:
    lead = state["lead"]
    draft = state.get("drafted_reply") or {}
    gate = state.get("approval_gate") or {"actions": ["send_email"], "risk_level": "medium"}
    payload = {
        "type": "approval_request",
        "workflow_run_id": state["workflow_run_id"],
        "lead_id": lead.get("id"),
        "company_name": lead.get("company_name"),
        "actions": gate.get("actions", []),
        "risk_level": gate.get("risk_level", "medium"),
        "draft_reply": {
            "to": lead.get("contact_email"),
            "subject": draft.get("subject"),
            "body": draft.get("body"),
        },
        "qualification": state.get("qualification"),
    }
    decision = interrupt(payload)  # <- graph pauses here until Command(resume=...)

    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    approved = bool(decision.get("approved"))
    await tracer.record(
        "approval_resolved",
        f"Human {'approved' if approved else 'rejected'} the plan"
        + (f": {decision.get('note')}" if decision.get("note") else ""),
        step=NODE,
        payload={
            "decided_by": decision.get("decided_by"),
            "approved": approved,
            "edited": bool(decision.get("edited_reply")),
        },
    )
    updates: dict[str, Any] = {
        "approval_status": "approved" if approved else "rejected",
        "approval_decision": decision,
        "approval_request_id": decision.get("approval_request_id") or state.get("approval_request_id"),
    }
    if decision.get("edited_reply"):
        draft = {**draft, **decision["edited_reply"], "edited_by_human": True}
        updates["drafted_reply"] = draft

    if approved and "send_email" in gate.get("actions", []):
        # The approved reply is sent through the gated tool (mock provider in demo mode).
        args = {"to": lead.get("contact_email"), "subject": draft.get("subject"), "body": draft.get("body")}
        result = await registry.execute("send_email", args, approved=True)
        await tracer.tool_call(
            "send_email",
            {"to": args["to"], "subject": args["subject"]},
            "sent (demo outbox)" if result.ok else (result.error or "failed"),
            result.duration_ms,
            step=NODE,
        )
        async with session_scope() as db:
            await repo.add_agent_action(
                db,
                agent="email_agent",
                action="send_email",
                summary=f"Reply sent to {args['to']}: {args['subject']}",
                workflow_run_id=state["workflow_run_id"],
                lead_id=lead.get("id"),
                status="executed" if result.ok else "failed",
                payload={"approved_by": decision.get("decided_by")},
            )
            await crm_repo.add_activity(
                db, lead["company_id"], "email", f"Sent: {args['subject']}", "agent", lead.get("contact_id")
            )
            row = await crm_repo.get_lead(db, lead["id"])
            if row and row.status in ("qualified", "researching"):
                row.status = "contacted"
            email = (
                await ops_repo.get_email(db, (state.get("email") or {}).get("id", ""))
                if state.get("email")
                else None
            )
            if email:
                email.folder = "processed"
                email.processed = True
    elif not approved:
        async with session_scope() as db:
            row = await crm_repo.get_lead(db, lead["id"])
            if row:
                row.status = "disqualified"
                row.notes = (
                    row.notes + "\n" if row.notes else ""
                ) + f"Rejected by {decision.get('decided_by')}: {decision.get('note') or 'no note'}"
    wm = await remember_working(
        state,
        "Approval " + ("granted" if approved else "rejected"),
        NODE,
        decision={"approved": approved, "by": decision.get("decided_by")},
    )
    return base_update(
        state,
        timer,
        f"{'Approved' if approved else 'Rejected'} by {decision.get('decided_by', 'human')}",
        working_memory=wm,
        **updates,
    )


def route_after_approval(state: dict[str, Any]) -> str:
    return "crm_update" if state.get("approval_status") == "approved" else "memory_update"
