"""Human-in-the-loop: approve / reject a pending approval request and resume the graph."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.core.database import session_scope
from app.core.security import CurrentUser
from app.repositories import workflow as repo
from app.services import workflow_service


def approval_dict(a) -> dict[str, Any]:
    return {
        "id": a.id,
        "workflow_run_id": a.workflow_run_id,
        "lead_id": a.lead_id,
        "company_name": a.company_name,
        "action_type": a.action_type,
        "summary": a.summary,
        "payload": a.payload or {},
        "risk_level": a.risk_level,
        "status": a.status,
        "requested_by": a.requested_by,
        "created_at": a.created_at,
        "decided_at": a.decided_at,
        "decided_by": a.decided_by,
        "decision_note": a.decision_note,
    }


async def decide(
    approval_id: str,
    approved: bool,
    user: CurrentUser,
    note: str | None,
    request_id: str | None,
    edited_reply: dict[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    async with session_scope() as db:
        approval = await repo.get_approval(db, approval_id)
        if approval is None:
            raise HTTPException(404, "approval request not found")
        if approval.status != "pending":
            raise HTTPException(409, f"approval already {approval.status}")
        await repo.decide_approval(db, approval, "approved" if approved else "rejected", user.email, note)
        if edited_reply:
            approval.payload = {**(approval.payload or {}), "edited_reply": edited_reply}
        await repo.write_audit(
            db,
            actor=user.email,
            action="approval.approved" if approved else "approval.rejected",
            resource_type="approval_request",
            resource_id=approval.id,
            details={
                "workflow_run_id": approval.workflow_run_id,
                "lead_id": approval.lead_id,
                "note": note,
                "action_type": approval.action_type,
                "edited": bool(edited_reply),
            },
            request_id=request_id,
        )
        workflow_run_id = approval.workflow_run_id

    final_state: dict[str, Any] | None = None
    if workflow_run_id:
        decision: dict[str, Any] = {
            "approved": approved,
            "note": note,
            "decided_by": user.email,
            "approval_request_id": approval_id,
            "edited_reply": edited_reply,
        }
        final_state = await workflow_service.resume_workflow(workflow_run_id, decision)
        final_state = await workflow_service.get_workflow_state(workflow_run_id) or final_state

    async with session_scope() as db:
        approval = await repo.get_approval(db, approval_id)
        return approval_dict(approval), final_state
