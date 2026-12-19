"""Runs the operations LangGraph for a lead and keeps the DB copy of the state fresh.

Flow:
  POST /inbox/{id}/process  -> create_run_from_email() + start_workflow() (background task)
      graph.astream(...)    -> after every step we persist the WorkflowRun JSON (UI polls it)
      interrupt()           -> we create an approval_requests row and mark the run waiting_for_approval
  POST /approvals/{id}/approve -> approval_service -> resume_workflow() -> graph continues
  POST /workflows/{id}/resume  -> restart a failed / needs_intervention run (fault cleared)

TEACHING POINT: the graph is *durable*. `thread_id` = workflow_run_id, the
checkpointer is a SQLite file, so a paused run survives a backend restart.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from langgraph.types import Command

from agents.graph import get_graph
from agents.state import initial_state, to_workflow_run
from app.core.database import session_scope
from app.core.logging import workflow_id_ctx
from app.core.observability import WorkflowTracer
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo
from integrations.faults import fault_injector

logger = logging.getLogger(__name__)


def lead_to_dict(lead, company, contact) -> dict[str, Any]:
    return {
        "id": lead.id,
        "company_id": lead.company_id,
        "contact_id": lead.contact_id,
        "company_name": company.name,
        "domain": company.domain,
        "size_band": company.size_band,
        "is_existing_customer": company.is_existing_customer,
        "contact_name": contact.name,
        "contact_email": contact.email,
        "contact_title": contact.title,
        "source": lead.source,
        "status": lead.status,
    }


def email_to_dict(email, company_name: str = "", sender_title: str = "") -> dict[str, Any] | None:
    if email is None:
        return None
    return {
        "id": email.id,
        "from_email": email.from_email,
        "from_name": email.from_name,
        "subject": email.subject,
        "body": email.body,
        "received_at": email.received_at.isoformat(),
        "company_name": company_name,
        "sender_title": sender_title,
    }


async def ensure_lead_for_email(db, email) -> tuple[Any, Any, Any]:
    """Find-or-create company, contact and lead for an inbound email."""
    domain = email.from_email.split("@")[-1].lower()
    contact = await crm_repo.find_contact_by_email(db, email.from_email)
    if contact:
        company = await crm_repo.get_company(db, contact.company_id)
    else:
        company = await crm_repo.find_company_by_domain(db, domain)
        if company is None:
            name = (
                domain.split(".")[0].replace("-", " ").title()
                if domain
                else (email.from_name or "Unknown company")
            )
            company = await crm_repo.create_company(
                db, name=name, domain=domain, website=f"https://{domain}" if domain else ""
            )
        contact = await crm_repo.create_contact(
            db, company_id=company.id, name=email.from_name or email.from_email, email=email.from_email
        )
    lead = None
    if email.lead_id:
        lead = await crm_repo.get_lead(db, email.lead_id)
    if lead is None:
        lead = await crm_repo.create_lead(
            db, contact_id=contact.id, company_id=company.id, email_id=email.id, source="email", status="new"
        )
        email.lead_id = lead.id
    return lead, company, contact


async def create_run_for_lead(
    lead_id: str, triggered_by: str | None, injected_fault: str | None = None
) -> dict[str, Any]:
    """Create the workflow_runs row synchronously so the API can return an id immediately."""
    async with session_scope() as db:
        lead = await crm_repo.get_lead(db, lead_id)
        if lead is None:
            raise ValueError("lead not found")
        company = await crm_repo.get_company(db, lead.company_id)
        contact = await crm_repo.get_contact(db, lead.contact_id)
        email = await ops_repo.get_email(db, lead.email_id) if lead.email_id else None
        email_dict = email_to_dict(email, company.name, contact.title)
        if injected_fault == "bad_input":
            # Demo: corrupt the input so the workflow has to stop and ask a human.
            email_dict = {
                **(email_dict or {"id": None, "from_email": "", "from_name": "", "subject": ""}),
                "body": "",
                "from_email": "not-an-email",
            }
        state = initial_state(
            str(uuid.uuid4()), lead_to_dict(lead, company, contact), email_dict, triggered_by, injected_fault
        )
        await repo.create_run(
            db,
            workflow_run_id=state["workflow_run_id"],
            lead_id=lead.id,
            company_name=company.name,
            state=to_workflow_run(state),
            triggered_by=triggered_by,
            injected_fault=injected_fault,
        )
        lead.workflow_run_id = state["workflow_run_id"]
        if email:
            email.workflow_run_id = state["workflow_run_id"]
    if injected_fault:
        await fault_injector.arm(
            state["workflow_run_id"],
            injected_fault,
            max_hits=1 if injected_fault in ("llm_error", "tool_timeout") else 99,
        )
    return state


async def create_run_from_email(email_id: str, triggered_by: str | None) -> dict[str, Any]:
    async with session_scope() as db:
        email = await ops_repo.get_email(db, email_id)
        if email is None:
            raise ValueError("email not found")
        lead, _, _ = await ensure_lead_for_email(db, email)
        lead_id = lead.id
    return await create_run_for_lead(lead_id, triggered_by)


async def _persist(state: dict[str, Any]) -> None:
    async with session_scope() as db:
        await repo.save_run_state(db, state["workflow_run_id"], to_workflow_run(state))


async def _drive(graph, graph_input: Any, config: dict) -> dict[str, Any]:
    """Stream the graph, persisting state after each step. Returns the final state values."""
    last: dict[str, Any] = {}
    async for values in graph.astream(graph_input, config=config, stream_mode="values"):
        last = values
        await _persist(last)
    return last


async def _handle_interrupt(workflow_run_id: str, graph, config: dict) -> dict[str, Any] | None:
    """If the graph is paused on `approval`, create the approval request. Returns the paused state."""
    snapshot = await graph.aget_state(config)
    if not snapshot.next:
        return None
    interrupts = [i for task in snapshot.tasks for i in getattr(task, "interrupts", ())]
    if not interrupts:
        return None
    payload = interrupts[0].value if hasattr(interrupts[0], "value") else {}
    state = dict(snapshot.values)
    lead = state.get("lead") or {}
    actions = payload.get("actions") or ["send_email"]
    action_type = "high_value_lead" if "high_value_lead" in actions else actions[0]
    async with session_scope() as db:
        approval = await repo.create_approval(
            db,
            workflow_run_id=workflow_run_id,
            lead_id=lead.get("id"),
            company_name=lead.get("company_name", ""),
            action_type=action_type,
            summary=f"Approve {', '.join(actions)} for {lead.get('company_name')} "
            f"({(state.get('qualification') or {}).get('fit')} fit, next step {(state.get('qualification') or {}).get('recommended_next_step')})",
            payload={
                "draft_reply": payload.get("draft_reply"),
                "actions": actions,
                "qualification": payload.get("qualification"),
            },
            risk_level=payload.get("risk_level", "medium"),
        )
        approval_id = approval.id
    steps = dict(state.get("steps") or {})
    steps["approval"] = {
        **(steps.get("approval") or {}),
        "name": "approval",
        "label": "Human approval",
        "status": "waiting",
        "agent": None,
        "summary": f"Waiting for a human to approve: {', '.join(actions)}",
    }
    state.update(
        {
            "status": "waiting_for_approval",
            "approval_status": "pending",
            "approval_request_id": approval_id,
            "current_step": "approval",
            "steps": steps,
            "working_memory": {
                **(state.get("working_memory") or {}),
                "current_task": "Waiting for human approval",
                "current_step": "approval",
            },
        }
    )
    await _persist(state)
    tracer = WorkflowTracer(workflow_run_id, lead.get("id"))
    await tracer.record(
        "approval_requested",
        f"Waiting for human approval of {', '.join(actions)}",
        step="approval",
        payload={
            "approval_request_id": approval_id,
            "actions": actions,
            "risk_level": payload.get("risk_level"),
        },
    )
    return state


async def start_workflow(state: dict[str, Any], graph=None) -> dict[str, Any]:
    """Run the graph to completion or to the approval interrupt. Safe to call in a background task."""
    workflow_run_id = state["workflow_run_id"]
    workflow_id_ctx.set(workflow_run_id)
    graph = graph or await get_graph()
    config = {"configurable": {"thread_id": workflow_run_id}}
    try:
        final = await _drive(graph, state, config)
        paused = await _handle_interrupt(workflow_run_id, graph, config)
        if paused:
            return paused
        await _persist(final)
        return final
    except Exception as exc:  # noqa: BLE001
        logger.exception("workflow %s failed", workflow_run_id)
        return await _fail(workflow_run_id, state, exc)


async def resume_workflow(workflow_run_id: str, decision: dict[str, Any], graph=None) -> dict[str, Any]:
    """Continue a paused graph after a human decision (works from a fresh process thanks to the checkpointer)."""
    workflow_id_ctx.set(workflow_run_id)
    graph = graph or await get_graph()
    config = {"configurable": {"thread_id": workflow_run_id}}
    snapshot = await graph.aget_state(config)
    if not snapshot.next:
        raise ValueError("workflow is not waiting for approval")
    try:
        final = await _drive(graph, Command(resume=decision), config)
        paused = await _handle_interrupt(workflow_run_id, graph, config)
        if paused:
            return paused
        await _persist(final)
        return final
    except Exception as exc:  # noqa: BLE001
        logger.exception("workflow %s failed on resume", workflow_run_id)
        return await _fail(workflow_run_id, dict(snapshot.values), exc)


async def restart_workflow(workflow_run_id: str, triggered_by: str | None) -> dict[str, Any]:
    """Manual intervention: re-run a failed / needs_intervention run with the fault cleared (new run id)."""
    async with session_scope() as db:
        run = await repo.get_run(db, workflow_run_id)
        if run is None:
            raise ValueError("workflow not found")
        if run.status not in ("failed", "needs_intervention", "cancelled"):
            raise ValueError(
                f"workflow is {run.status}; only failed / needs_intervention runs can be resumed"
            )
        lead_id = run.lead_id
    await fault_injector.clear(workflow_run_id)
    return await create_run_for_lead(lead_id, triggered_by, injected_fault=None)


async def cancel_workflow(workflow_run_id: str, by: str | None) -> dict[str, Any] | None:
    async with session_scope() as db:
        run = await repo.get_run(db, workflow_run_id)
        if run is None:
            return None
        state = dict(run.state)
        if state.get("status") in ("completed", "cancelled"):
            return state
        state["status"] = "cancelled"
        state["finished_at"] = datetime.now(UTC).isoformat()
        state["errors"] = list(state.get("errors") or []) + [f"cancelled by {by or 'user'}"]
        run.state = state
        run.status = "cancelled"
        run.finished_at = datetime.now(UTC).replace(tzinfo=None)
        if run.state.get("approval_request_id"):
            approval = await repo.get_approval(db, run.state["approval_request_id"])
            if approval and approval.status == "pending":
                await repo.decide_approval(db, approval, "rejected", by or "system", "workflow cancelled")
    await fault_injector.clear(workflow_run_id)
    return state


async def _fail(workflow_run_id: str, state: dict[str, Any], exc: Exception) -> dict[str, Any]:
    state = dict(state)
    state["status"] = "failed"
    state["errors"] = list(state.get("errors") or []) + [f"{type(exc).__name__}: {exc}"[:500]]
    state["finished_at"] = datetime.now(UTC).isoformat()
    if state.get("current_step"):
        steps = dict(state.get("steps") or {})
        current = dict(steps.get(state["current_step"]) or {"name": state["current_step"]})
        current["status"] = "failed"
        steps[state["current_step"]] = current
        state["steps"] = steps
    await _persist(state)
    tracer = WorkflowTracer(workflow_run_id, (state.get("lead") or {}).get("id"))
    await tracer.record("error", f"workflow failed: {exc}"[:500], step=state.get("current_step"))
    return state


async def get_workflow_state(workflow_run_id: str) -> dict[str, Any] | None:
    async with session_scope() as db:
        run = await repo.get_run(db, workflow_run_id)
        if run is None:
            return None
        state = dict(run.state)
        state["updated_at"] = run.updated_at.isoformat()
        return state
