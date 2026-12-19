"""Typed LangGraph state for the business-operations workflow.

TEACHING POINT: the state is the single source of truth that flows through
every step. Steps return *partial* updates; LangGraph merges them. Fields with
an `Annotated[..., reducer]` accumulate instead of overwrite (steps, retries,
agent messages, errors, token usage).
"""

from __future__ import annotations

import operator
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict

from app.core.observability import merge_usage

STEP_ORDER: list[tuple[str, str, str | None]] = [
    ("lead_received", "Lead received", "supervisor"),
    ("understand_inquiry", "Understand inquiry", "email_agent"),
    ("research_company", "Research company", "research_agent"),
    ("knowledge_lookup", "Product knowledge", "knowledge_agent"),
    ("crm_check", "CRM check", "crm_agent"),
    ("qualify_lead", "Qualification", "supervisor"),
    ("draft_response", "Response drafted", "email_agent"),
    ("approval", "Human approval", None),
    ("crm_update", "CRM update", "crm_agent"),
    ("create_follow_up", "Follow-up created", "follow_up_agent"),
    ("schedule_meeting", "Meeting scheduled", "calendar_agent"),
    ("memory_update", "Customer remembered", "supervisor"),
    ("completed", "Workflow completed", "supervisor"),
]
STEP_NAMES = [name for name, _, _ in STEP_ORDER]
STEP_LABELS = {name: label for name, label, _ in STEP_ORDER}
STEP_AGENTS = {name: agent for name, _, agent in STEP_ORDER}


def merge_steps(a: dict[str, Any] | None, b: dict[str, Any] | None) -> dict[str, Any]:
    """Reducer: later step records override earlier ones, key by step name."""
    merged = dict(a or {})
    merged.update(b or {})
    return merged


class OperationsState(TypedDict, total=False):
    # identity
    workflow_run_id: str
    lead: dict[str, Any]  # id, company_id, company_name, contact_name, contact_email, ...
    email: dict[str, Any] | None
    triggered_by: str | None
    injected_fault: str | None

    # understanding
    injection_scan: dict[str, Any]
    inquiry: dict[str, Any] | None  # EmailUnderstanding
    inquiry_summary: str | None

    # investigation
    research: dict[str, Any] | None
    knowledge_evidence: list[dict[str, Any]]
    crm_snapshot: dict[str, Any] | None
    memory_recall: dict[str, Any] | None

    # decision
    qualification: dict[str, Any] | None
    drafted_reply: dict[str, Any] | None

    # human-in-the-loop
    approval_gate: dict[str, Any] | None  # {required, actions, risk_level}
    approval_status: str  # not_required | pending | approved | rejected
    approval_request_id: str | None
    approval_decision: dict[str, Any] | None

    # actions
    crm_updates: list[dict[str, Any]]
    follow_up_task_id: str | None
    meeting_id: str | None
    memory_notes: list[str]

    # working memory projection (kept in Redis too)
    working_memory: dict[str, Any]

    # bookkeeping (accumulating)
    steps: Annotated[dict[str, Any], merge_steps]
    agent_messages: Annotated[list[dict[str, Any]], operator.add]
    retries: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    completed_steps: Annotated[list[str], operator.add]
    token_usage: Annotated[dict[str, Any], merge_usage]
    current_step: str | None
    status: str  # running | waiting_for_approval | completed | failed | cancelled | needs_intervention
    started_at: str
    finished_at: str | None
    duration_ms: int | None


def initial_state(
    workflow_run_id: str,
    lead: dict[str, Any],
    email: dict[str, Any] | None,
    triggered_by: str | None = None,
    injected_fault: str | None = None,
) -> OperationsState:
    now = datetime.now(UTC).isoformat()
    return OperationsState(
        workflow_run_id=workflow_run_id,
        lead=lead,
        email=email,
        triggered_by=triggered_by,
        injected_fault=injected_fault,
        injection_scan={},
        inquiry=None,
        inquiry_summary=None,
        research=None,
        knowledge_evidence=[],
        crm_snapshot=None,
        memory_recall=None,
        qualification=None,
        drafted_reply=None,
        approval_gate=None,
        approval_status="not_required",
        approval_request_id=None,
        approval_decision=None,
        crm_updates=[],
        follow_up_task_id=None,
        meeting_id=None,
        memory_notes=[],
        working_memory={"current_task": "Lead received", "current_step": "lead_received", "data": {}},
        steps={name: {"name": name, "status": "pending"} for name in STEP_NAMES},
        agent_messages=[],
        retries=[],
        errors=[],
        completed_steps=[],
        token_usage={
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
        },
        current_step=None,
        status="running",
        started_at=now,
        finished_at=None,
        duration_ms=None,
    )


def step_record(
    name: str,
    status: str,
    *,
    started_at: str | None = None,
    finished_at: str | None = None,
    duration_ms: int | None = None,
    summary: str | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "label": STEP_LABELS.get(name, name),
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_ms": duration_ms,
        "agent": STEP_AGENTS.get(name),
        "summary": summary,
    }


def ordered_steps(state: dict[str, Any]) -> list[dict[str, Any]]:
    steps = state.get("steps") or {}
    out = []
    for name in STEP_NAMES:
        rec = dict(steps.get(name) or {"name": name, "status": "pending"})
        rec.setdefault("label", STEP_LABELS[name])
        rec.setdefault("agent", STEP_AGENTS[name])
        for key in ("started_at", "finished_at", "duration_ms", "summary"):
            rec.setdefault(key, None)
        out.append(rec)
    return out


def to_workflow_run(state: dict[str, Any], updated_at: str | None = None) -> dict[str, Any]:
    """Project the graph state onto the API's `WorkflowRun` schema (docs/API_CONTRACT.md)."""
    lead = state.get("lead") or {}
    return {
        "id": state.get("workflow_run_id"),
        "lead_id": lead.get("id"),
        "company_name": lead.get("company_name", ""),
        "status": state.get("status", "running"),
        "current_step": state.get("current_step"),
        "started_at": state.get("started_at"),
        "updated_at": updated_at or datetime.now(UTC).isoformat(),
        "finished_at": state.get("finished_at"),
        "duration_ms": state.get("duration_ms"),
        "steps": ordered_steps(state),
        "working_memory": state.get("working_memory")
        or {"current_task": "", "current_step": "lead_received", "data": {}},
        "qualification": state.get("qualification"),
        "research": state.get("research"),
        "crm_snapshot": state.get("crm_snapshot"),
        "knowledge_evidence": state.get("knowledge_evidence") or [],
        "drafted_reply": state.get("drafted_reply"),
        "approval_request_id": state.get("approval_request_id"),
        "approval_status": state.get("approval_status", "not_required"),
        "crm_updates": state.get("crm_updates") or [],
        "follow_up_task_id": state.get("follow_up_task_id"),
        "meeting_id": state.get("meeting_id"),
        "agent_messages": state.get("agent_messages") or [],
        "retries": state.get("retries") or [],
        "errors": list(state.get("errors") or []),
        "token_usage": state.get("token_usage")
        or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0},
    }
