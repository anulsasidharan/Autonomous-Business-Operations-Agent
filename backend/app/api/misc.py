"""Dashboard, agents, audit, settings, MCP introspection and memory endpoints."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from agents.graph import graph_description
from agents.specialists import ALL_AGENTS
from app.core.config import settings
from app.core.database import get_db
from app.core.llm import llm_info
from app.core.redis import redis_kind
from app.core.security import CurrentUser, get_current_user
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo
from app.schemas import (
    AgentActionOut,
    AgentInfo,
    AgentsResponse,
    AuditPage,
    DashboardSummary,
    SettingsResponse,
    WorkflowRunSummary,
)
from app.services.lead_service import run_summary
from app.tools import TOOL_POLICIES, registry
from integrations.factory import integration_modes
from memory.memory_service import memory_service

router = APIRouter(tags=["misc"])


@router.get("/dashboard/summary", response_model=DashboardSummary)
async def dashboard(db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    now = datetime.now(UTC).replace(tzinfo=None)
    week_ago = now - timedelta(days=7)
    week_ahead = now + timedelta(days=7)
    runs, _ = await repo.list_runs(db, page_size=8)
    return DashboardSummary(
        new_leads=await crm_repo.count_leads(db, "new"),
        leads_qualified_this_week=await crm_repo.count_leads(db, "qualified", week_ago)
        + await crm_repo.count_leads(db, "contacted", week_ago)
        + await crm_repo.count_leads(db, "meeting_booked", week_ago),
        workflows_running=await repo.count_runs(db, "running"),
        workflows_waiting_approval=await repo.count_runs(db, "waiting_for_approval"),
        pending_approvals=await repo.count_pending_approvals(db),
        meetings_this_week=await ops_repo.count_meetings_between(db, now, week_ahead),
        tasks_due=len(await ops_repo.list_tasks(db, status="open", due_before=week_ahead)),
        pipeline_value=await crm_repo.pipeline_value(db),
        funnel=await crm_repo.funnel(db),
        recent_workflows=[WorkflowRunSummary(**run_summary(r)) for r in runs],
        recent_actions=[
            AgentActionOut(
                id=a.id,
                agent=a.agent,
                action=a.action,
                summary=a.summary,
                workflow_run_id=a.workflow_run_id,
                status=a.status,
                created_at=a.created_at,
            )
            for a in await repo.recent_actions(db, 15)
        ],
    )


AGENT_STEPS = {
    "supervisor": ["lead_received", "qualify_lead", "memory_update", "completed"],
    "email_agent": ["understand_inquiry", "draft_response", "approval"],
    "research_agent": ["research_company"],
    "crm_agent": ["crm_check", "crm_update"],
    "knowledge_agent": ["knowledge_lookup"],
    "calendar_agent": ["schedule_meeting"],
    "document_agent": [],
    "follow_up_agent": ["create_follow_up"],
}


@router.get("/agents", response_model=AgentsResponse)
async def agents(db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    stats = await repo.step_stats(db)
    infos = []
    for cls in ALL_AGENTS:
        steps = AGENT_STEPS.get(cls.name, [])
        runs = sum(stats.get(s, {}).get("runs", 0) for s in steps)
        avgs = [stats[s]["avg_duration_ms"] for s in steps if s in stats]
        last = [stats[s]["last_run_at"] for s in steps if s in stats and stats[s]["last_run_at"]]
        infos.append(
            AgentInfo(
                name=cls.name,
                role=cls.role,
                description=cls.description,
                tools=list(cls.tools),
                last_run_at=max(last) if last else None,
                runs=runs,
                avg_duration_ms=round(sum(avgs) / len(avgs), 1) if avgs else 0.0,
            )
        )
    recent, _ = await repo.list_runs(db, page_size=10)
    return AgentsResponse(
        agents=infos,
        graph=graph_description(),
        recent_runs=[WorkflowRunSummary(**run_summary(r)) for r in recent],
        stats=await repo.run_stats(db),
    )


@router.get("/audit", response_model=AuditPage)
async def audit(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    actor: str = "",
    action: str = "",
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    rows, total = await repo.list_audit(db, page, page_size, actor, action)
    return AuditPage(items=rows, total=total)


@router.get("/settings", response_model=SettingsResponse)
async def get_settings_view(_: CurrentUser = Depends(get_current_user)):
    return SettingsResponse(
        demo_mode=settings.demo_mode,
        environment=settings.environment,
        llm=llm_info(),
        vector_store=settings.vector_store,
        redis=redis_kind(),
        database="sqlite" if settings.is_sqlite else "postgres",
        integrations=integration_modes(),
        approval_policy={
            "send_email": settings.approval_required_send_email,
            "crm_update": settings.approval_required_crm_update,
            "create_meeting": settings.approval_required_create_meeting
            and not settings.demo_auto_approve_meetings,
            "high_value_threshold": settings.high_value_threshold,
            "approval_required_tools": sorted(n for n, p in TOOL_POLICIES.items() if p.requires_approval),
        },
    )


@router.get("/mcp/tools")
async def mcp_tools(_: CurrentUser = Depends(get_current_user)):
    """Tools exposed by the MCP server (integrations/mcp/server.py) - same registry, same policies."""
    exposed = {"get_company", "search_knowledge", "list_open_tasks"}
    return {"tools": [t for t in registry.describe() if t["name"] in exposed]}


@router.get("/memory")
async def memory(
    company_id: str = "",
    scope: str = "",
    workflow_run_id: str = "",
    _: CurrentUser = Depends(get_current_user),
):
    data = await memory_service.recall(
        company_id or None, query="Meridian products pricing", workflow_run_id=workflow_run_id or None
    )
    if scope in ("working", "semantic", "episodic", "long_term"):
        return {k: (v if k == scope else ([] if isinstance(v, list) else None)) for k, v in data.items()}
    return data
