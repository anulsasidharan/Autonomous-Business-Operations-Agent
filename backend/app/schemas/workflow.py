"""Workflow / approval / agent schemas (docs/API_CONTRACT.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import (
    Activity,
    Company,
    CompanyResearch,
    Contact,
    Document,
    DraftReply,
    Email,
    Evidence,
    Lead,
    Meeting,
    Opportunity,
    Qualification,
    Task,
)

StepName = Literal[
    "lead_received",
    "understand_inquiry",
    "research_company",
    "knowledge_lookup",
    "crm_check",
    "qualify_lead",
    "draft_response",
    "approval",
    "crm_update",
    "create_follow_up",
    "schedule_meeting",
    "memory_update",
    "completed",
]
RunStatus = Literal[
    "running", "waiting_for_approval", "completed", "failed", "cancelled", "needs_intervention"
]
FailureMode = Literal["crm_unavailable", "calendar_failure", "tool_timeout", "llm_error", "bad_input"]


class WorkflowStep(BaseModel):
    name: str
    label: str
    status: Literal["pending", "running", "completed", "waiting", "failed", "skipped"] = "pending"
    started_at: str | None = None
    finished_at: str | None = None
    duration_ms: int | None = None
    agent: str | None = None
    summary: str | None = None


class AgentMessage(BaseModel):
    id: str
    workflow_run_id: str
    from_agent: str
    to_agent: str
    task: str
    context: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    created_at: datetime | str


class WorkflowEvent(BaseModel):
    id: str
    workflow_run_id: str
    event_type: str
    step: str | None = None
    tool: str | None = None
    message: str
    duration_ms: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0


class WorkflowRunSummary(BaseModel):
    id: str
    lead_id: str
    company_name: str
    status: RunStatus
    current_step: str | None = None
    started_at: str | datetime
    updated_at: str | datetime
    finished_at: str | datetime | None = None
    duration_ms: int | None = None


class WorkingMemory(BaseModel):
    current_task: str = ""
    current_step: str = "lead_received"
    data: dict[str, Any] = Field(default_factory=dict)


class CRMSnapshot(BaseModel):
    company: Company | None = None
    contacts: list[Contact] = Field(default_factory=list)
    opportunities: list[Opportunity] = Field(default_factory=list)
    activities: list[Activity] = Field(default_factory=list)


class RetryRecord(BaseModel):
    step: str
    attempt: int
    error: str
    outcome: Literal["retried", "fallback", "manual"]


class WorkflowRun(WorkflowRunSummary):
    steps: list[WorkflowStep] = Field(default_factory=list)
    working_memory: WorkingMemory = Field(default_factory=WorkingMemory)
    qualification: Qualification | None = None
    research: CompanyResearch | None = None
    crm_snapshot: CRMSnapshot | None = None
    knowledge_evidence: list[Evidence] = Field(default_factory=list)
    drafted_reply: DraftReply | None = None
    approval_request_id: str | None = None
    approval_status: Literal["not_required", "pending", "approved", "rejected"] = "not_required"
    crm_updates: list[dict[str, Any]] = Field(default_factory=list)
    follow_up_task_id: str | None = None
    meeting_id: str | None = None
    agent_messages: list[AgentMessage] = Field(default_factory=list)
    retries: list[RetryRecord] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    token_usage: TokenUsage = Field(default_factory=TokenUsage)


class WorkflowStartResponse(BaseModel):
    workflow_run_id: str
    lead_id: str
    status: str = "running"


class SimulateFailureRequest(BaseModel):
    lead_id: str
    failure: FailureMode


class ApprovalRequest(BaseModel):
    id: str
    workflow_run_id: str | None = None
    lead_id: str | None = None
    company_name: str
    action_type: str
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    risk_level: str
    status: str
    requested_by: str
    created_at: datetime
    decided_at: datetime | None = None
    decided_by: str | None = None
    decision_note: str | None = None


class EditedReply(BaseModel):
    subject: str = Field(max_length=500)
    body: str = Field(max_length=20000)


class ApprovalDecision(BaseModel):
    note: str | None = Field(default=None, max_length=2000)
    edited_reply: EditedReply | None = None


class ApprovalResponse(BaseModel):
    approval: ApprovalRequest
    workflow: WorkflowRun | None = None


class LeadDetail(Lead):
    company: Company
    contact: Contact
    email: Email | None = None
    qualification: Qualification | None = None
    research: CompanyResearch | None = None
    crm_history: list[Activity] = Field(default_factory=list)
    drafted_reply: DraftReply | None = None
    documents: list[Document] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list)
    meetings: list[Meeting] = Field(default_factory=list)
    workflow: WorkflowRun | None = None


class AgentInfo(BaseModel):
    name: str
    role: str
    description: str
    tools: list[str] = Field(default_factory=list)
    last_run_at: datetime | None = None
    runs: int = 0
    avg_duration_ms: float = 0.0


class AgentsResponse(BaseModel):
    agents: list[AgentInfo]
    graph: dict[str, Any]
    recent_runs: list[WorkflowRunSummary]
    stats: dict[str, Any]


class AgentActionOut(BaseModel):
    id: str
    agent: str
    action: str
    summary: str
    workflow_run_id: str | None = None
    status: str | None = None
    created_at: datetime


class DashboardSummary(BaseModel):
    new_leads: int
    leads_qualified_this_week: int
    workflows_running: int
    workflows_waiting_approval: int
    pending_approvals: int
    meetings_this_week: int
    tasks_due: int
    pipeline_value: float
    funnel: dict[str, int]
    recent_workflows: list[WorkflowRunSummary]
    recent_actions: list[AgentActionOut]


class SettingsResponse(BaseModel):
    demo_mode: bool
    environment: str
    llm: dict[str, Any]
    vector_store: str
    redis: str
    database: str
    integrations: dict[str, str]
    approval_policy: dict[str, Any]
