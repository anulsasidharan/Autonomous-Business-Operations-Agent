"""Workflow runs: list, inspect, events, agent messages, resume, cancel, simulate failure."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import CurrentUser, get_current_user, require_role
from app.repositories import workflow as repo
from app.schemas import (
    AgentMessage,
    Page,
    SimulateFailureRequest,
    WorkflowEvent,
    WorkflowRun,
    WorkflowRunSummary,
)
from app.services import workflow_service
from app.services.lead_service import run_full, run_summary

router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.get("", response_model=Page)
async def list_workflows(
    status: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    rows, total = await repo.list_runs(db, status, page, page_size)
    return Page(
        items=[WorkflowRunSummary(**run_summary(r)) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/simulate-failure", status_code=202)
async def simulate_failure(
    payload: SimulateFailureRequest,
    background: BackgroundTasks,
    user: CurrentUser = Depends(require_role("operator")),
):
    """DEMO: run the workflow for a lead with an injected fault to show retry / fallback / manual intervention."""
    if not settings.demo_mode:
        raise HTTPException(404, "failure simulation is only available in DEMO_MODE")
    try:
        state = await workflow_service.create_run_for_lead(
            payload.lead_id, user.email, injected_fault=payload.failure
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    background.add_task(workflow_service.start_workflow, state)
    return {
        "workflow_run_id": state["workflow_run_id"],
        "lead_id": payload.lead_id,
        "failure": payload.failure,
        "status": "running",
    }


@router.get("/{workflow_run_id}", response_model=WorkflowRun)
async def get_workflow(
    workflow_run_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    run = await repo.get_run(db, workflow_run_id)
    if run is None:
        raise HTTPException(404, "workflow not found")
    return run_full(run)


@router.get("/{workflow_run_id}/events", response_model=list[WorkflowEvent])
async def get_events(
    workflow_run_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    return await repo.list_events(db, workflow_run_id)


@router.get("/{workflow_run_id}/messages", response_model=list[AgentMessage])
async def get_messages(
    workflow_run_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    return await repo.list_agent_messages(db, workflow_run_id)


@router.post("/{workflow_run_id}/resume", response_model=WorkflowRun, status_code=202)
async def resume(
    workflow_run_id: str,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role("operator")),
):
    """Manual intervention: restart a failed / needs_intervention run (the fault is cleared)."""
    try:
        state = await workflow_service.restart_workflow(workflow_run_id, user.email)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    background.add_task(workflow_service.start_workflow, state)
    run = await repo.get_run(db, state["workflow_run_id"])
    return run_full(run)


@router.post("/{workflow_run_id}/cancel", response_model=WorkflowRun)
async def cancel(
    workflow_run_id: str,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role("operator")),
):
    state = await workflow_service.cancel_workflow(workflow_run_id, user.email)
    if state is None:
        raise HTTPException(404, "workflow not found")
    run = await repo.get_run(db, workflow_run_id)
    return run_full(run)
