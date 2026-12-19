"""Workflow runs, steps, events, agent messages, actions, approvals and audit data access."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AgentAction,
    AgentMessage,
    ApprovalRequest,
    AuditLog,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStep,
)
from app.models.entities import utcnow

# ---------------- workflow runs ----------------


async def create_run(
    db: AsyncSession,
    *,
    workflow_run_id: str,
    lead_id: str,
    company_name: str,
    state: dict,
    triggered_by: str | None,
    injected_fault: str | None = None,
) -> WorkflowRun:
    run = WorkflowRun(
        id=workflow_run_id,
        lead_id=lead_id,
        company_name=company_name,
        state=state,
        thread_id=workflow_run_id,
        triggered_by=triggered_by,
        injected_fault=injected_fault,
    )
    db.add(run)
    await db.flush()
    return run


async def get_run(db: AsyncSession, workflow_run_id: str) -> WorkflowRun | None:
    return await db.get(WorkflowRun, workflow_run_id)


async def latest_run_for_lead(db: AsyncSession, lead_id: str) -> WorkflowRun | None:
    res = await db.execute(
        select(WorkflowRun).where(WorkflowRun.lead_id == lead_id).order_by(WorkflowRun.started_at.desc())
    )
    return res.scalars().first()


async def save_run_state(db: AsyncSession, workflow_run_id: str, state: dict) -> None:
    run = await db.get(WorkflowRun, workflow_run_id)
    if run is None:
        return
    run.state = state
    run.status = state.get("status", run.status)
    run.current_step = state.get("current_step")
    if state.get("finished_at"):
        run.finished_at = _parse_dt(state["finished_at"])
        run.duration_ms = state.get("duration_ms")
    # mirror steps into workflow_steps for SQL reporting
    existing = {
        s.name: s
        for s in (
            await db.execute(select(WorkflowStep).where(WorkflowStep.workflow_run_id == workflow_run_id))
        ).scalars()
    }
    for step in state.get("steps") or []:
        row = existing.get(step["name"])
        if row is None:
            row = WorkflowStep(workflow_run_id=workflow_run_id, name=step["name"])
            db.add(row)
        row.status = step.get("status", "pending")
        row.agent = step.get("agent")
        row.summary = step.get("summary")
        row.started_at = _parse_dt(step.get("started_at"))
        row.finished_at = _parse_dt(step.get("finished_at"))
        row.duration_ms = step.get("duration_ms")


async def list_runs(
    db: AsyncSession, status: str = "", page: int = 1, page_size: int = 20
) -> tuple[list[WorkflowRun], int]:
    stmt = select(WorkflowRun)
    if status:
        stmt = stmt.where(WorkflowRun.status == status)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = await db.execute(
        stmt.order_by(WorkflowRun.started_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars()), total


async def count_runs(db: AsyncSession, status: str) -> int:
    return (
        await db.execute(select(func.count()).select_from(WorkflowRun).where(WorkflowRun.status == status))
    ).scalar_one()


async def run_stats(db: AsyncSession) -> dict[str, Any]:
    rows = (await db.execute(select(WorkflowRun.status, WorkflowRun.duration_ms, WorkflowRun.state))).all()
    total = len(rows)
    completed = sum(1 for s, _, _ in rows if s == "completed")
    failed = sum(1 for s, _, _ in rows if s in ("failed", "needs_intervention"))
    durations = [d for _, d, _ in rows if d]
    tokens = sum(int((st or {}).get("token_usage", {}).get("total_tokens", 0)) for _, _, st in rows)
    cost = sum(float((st or {}).get("token_usage", {}).get("estimated_cost_usd", 0.0)) for _, _, st in rows)
    return {
        "runs_total": total,
        "runs_completed": completed,
        "runs_failed": failed,
        "avg_duration_ms": round(sum(durations) / len(durations), 1) if durations else 0.0,
        "total_tokens": tokens,
        "total_estimated_cost_usd": round(cost, 6),
    }


# ---------------- events ----------------


async def list_events(db: AsyncSession, workflow_run_id: str, limit: int = 300) -> list[WorkflowEvent]:
    res = await db.execute(
        select(WorkflowEvent)
        .where(WorkflowEvent.workflow_run_id == workflow_run_id)
        .order_by(WorkflowEvent.created_at.asc(), WorkflowEvent.id)
        .limit(limit)
    )
    return list(res.scalars())


async def step_stats(db: AsyncSession) -> dict[str, dict[str, Any]]:
    rows = (
        await db.execute(
            select(
                WorkflowEvent.step,
                func.count(WorkflowEvent.id),
                func.avg(WorkflowEvent.duration_ms),
                func.max(WorkflowEvent.created_at),
            )
            .where(WorkflowEvent.event_type == "step_completed")
            .group_by(WorkflowEvent.step)
        )
    ).all()
    return {
        step: {"runs": count, "avg_duration_ms": float(avg or 0), "last_run_at": last}
        for step, count, avg, last in rows
    }


# ---------------- agent messages / actions ----------------


async def add_agent_message(
    db: AsyncSession, workflow_run_id: str, from_agent: str, to_agent: str, task: str, context: dict
) -> AgentMessage:
    row = AgentMessage(
        workflow_run_id=workflow_run_id, from_agent=from_agent, to_agent=to_agent, task=task, context=context
    )
    db.add(row)
    await db.flush()
    return row


async def set_agent_message_result(db: AsyncSession, message_id: str, result: dict) -> None:
    row = await db.get(AgentMessage, message_id)
    if row:
        row.result = result


async def list_agent_messages(db: AsyncSession, workflow_run_id: str) -> list[AgentMessage]:
    res = await db.execute(
        select(AgentMessage)
        .where(AgentMessage.workflow_run_id == workflow_run_id)
        .order_by(AgentMessage.created_at.asc(), AgentMessage.id)
    )
    return list(res.scalars())


async def add_agent_action(
    db: AsyncSession,
    *,
    agent: str,
    action: str,
    summary: str,
    workflow_run_id: str | None = None,
    lead_id: str | None = None,
    status: str = "executed",
    payload: dict | None = None,
) -> AgentAction:
    row = AgentAction(
        workflow_run_id=workflow_run_id,
        lead_id=lead_id,
        agent=agent,
        action=action,
        summary=summary,
        status=status,
        payload=payload or {},
    )
    db.add(row)
    await db.flush()
    return row


async def recent_actions(db: AsyncSession, limit: int = 15) -> list[AgentAction]:
    res = await db.execute(select(AgentAction).order_by(AgentAction.created_at.desc()).limit(limit))
    return list(res.scalars())


# ---------------- approvals ----------------


async def create_approval(
    db: AsyncSession,
    *,
    workflow_run_id: str | None,
    lead_id: str | None,
    company_name: str,
    action_type: str,
    summary: str,
    payload: dict,
    risk_level: str,
) -> ApprovalRequest:
    req = ApprovalRequest(
        workflow_run_id=workflow_run_id,
        lead_id=lead_id,
        company_name=company_name,
        action_type=action_type,
        summary=summary,
        payload=payload,
        risk_level=risk_level,
    )
    db.add(req)
    await db.flush()
    return req


async def get_approval(db: AsyncSession, approval_id: str) -> ApprovalRequest | None:
    return await db.get(ApprovalRequest, approval_id)


async def list_approvals(db: AsyncSession, status: str | None = None) -> list[ApprovalRequest]:
    stmt = select(ApprovalRequest)
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    return list((await db.execute(stmt.order_by(ApprovalRequest.created_at.desc()))).scalars())


async def decide_approval(
    db: AsyncSession, req: ApprovalRequest, status: str, decided_by: str, note: str | None
) -> None:
    req.status = status
    req.decided_by = decided_by
    req.decision_note = note
    req.decided_at = utcnow()


async def count_pending_approvals(db: AsyncSession) -> int:
    return (
        await db.execute(
            select(func.count()).select_from(ApprovalRequest).where(ApprovalRequest.status == "pending")
        )
    ).scalar_one()


# ---------------- audit ----------------


async def write_audit(
    db: AsyncSession,
    *,
    actor: str,
    action: str,
    actor_type: str = "user",
    resource_type: str = "",
    resource_id: str | None = None,
    details: dict | None = None,
    request_id: str | None = None,
) -> AuditLog:
    row = AuditLog(
        actor=actor,
        actor_type=actor_type,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details or {},
        request_id=request_id,
    )
    db.add(row)
    await db.flush()
    return row


async def list_audit(db: AsyncSession, page: int = 1, page_size: int = 50, actor: str = "", action: str = ""):
    stmt = select(AuditLog)
    if actor:
        stmt = stmt.where(AuditLog.actor.like(f"%{actor}%"))
    if action:
        stmt = stmt.where(AuditLog.action.like(f"%{action}%"))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = await db.execute(
        stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars()), total


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value)).replace(tzinfo=None)
    except Exception:
        return None
