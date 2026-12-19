"""Shared Pydantic schemas. Field names follow docs/API_CONTRACT.md exactly."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["admin", "operator", "viewer"]
LeadStatus = Literal[
    "new", "researching", "qualified", "disqualified", "contacted", "meeting_booked", "won", "lost"
]
Classification = Literal["sales_inquiry", "support", "partnership", "spam", "other"]
NextStep = Literal["send_reply", "book_meeting", "nurture", "route_to_support", "ignore"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class User(BaseModel):
    id: str
    email: str
    full_name: str
    role: Role


class DemoLoginRequest(BaseModel):
    email: str | None = None
    role: Role = "operator"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: User


class Company(ORMModel):
    id: str
    name: str
    domain: str
    industry: str
    size_band: str
    region: str
    website: str
    is_existing_customer: bool
    crm_id: str
    created_at: datetime


class Contact(ORMModel):
    id: str
    company_id: str
    name: str
    email: str
    title: str
    phone: str | None = None
    crm_id: str


class Opportunity(ORMModel):
    id: str
    company_id: str
    name: str
    stage: str
    amount: float
    close_date: datetime | None = None
    owner: str
    created_at: datetime


class OpportunityUpdate(BaseModel):
    stage: Literal["discovery", "proposal", "negotiation", "closed_won", "closed_lost"] | None = None
    amount: float | None = Field(default=None, ge=0)


class Activity(ORMModel):
    id: str
    company_id: str
    contact_id: str | None = None
    type: str
    summary: str
    occurred_at: datetime
    actor: str


class Email(ORMModel):
    id: str
    message_id: str
    from_email: str
    from_name: str
    to_email: str
    subject: str
    body: str
    received_at: datetime
    folder: str
    classification: str | None = None
    processed: bool
    injection_flagged: bool
    lead_id: str | None = None
    workflow_run_id: str | None = None


class SimulateEmailCustom(BaseModel):
    from_email: str
    from_name: str
    company: str
    subject: str
    body: str = Field(max_length=20000)


class SimulateEmailRequest(BaseModel):
    template: Literal[
        "enterprise_inquiry", "smb_pricing", "support_misrouted", "partnership", "spam", "custom"
    ]
    custom: SimulateEmailCustom | None = None


class CompanyResearch(BaseModel):
    company_name: str
    summary: str
    industry: str
    employee_estimate: int
    tech_signals: list[str] = Field(default_factory=list)
    recent_news: list[dict[str, Any]] = Field(default_factory=list)
    fit_notes: list[str] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    provider: Literal["mock", "web"] = "mock"


class Qualification(BaseModel):
    score: float
    fit: Literal["high", "medium", "low"]
    budget: Literal["unknown", "low", "medium", "high"] = "unknown"
    authority: bool = False
    need: str
    timeline: str
    reasons: list[str] = Field(default_factory=list)
    recommended_next_step: NextStep


class DraftReply(BaseModel):
    subject: str
    body: str
    tone: str = "professional"
    products_referenced: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    requires_approval: bool = True


class Lead(ORMModel):
    id: str
    contact_id: str
    company_id: str
    company_name: str
    contact_name: str
    contact_email: str
    source: str
    status: str
    score: float | None = None
    fit: str | None = None
    estimated_value: float | None = None
    owner: str | None = None
    created_at: datetime
    updated_at: datetime
    workflow_run_id: str | None = None


class LeadUpdate(BaseModel):
    status: LeadStatus | None = None
    owner: str | None = None
    notes: str | None = Field(default=None, max_length=5000)


class Meeting(ORMModel):
    id: str
    lead_id: str | None = None
    company_id: str | None = None
    title: str
    start: datetime
    end: datetime
    attendees: list[str] = Field(default_factory=list)
    location: str
    status: str
    provider: str
    external_id: str | None = None


class MeetingCreate(BaseModel):
    lead_id: str
    start: datetime
    end: datetime
    title: str = Field(min_length=2, max_length=255)
    attendees: list[str] = Field(default_factory=list)


class Task(ORMModel):
    id: str
    lead_id: str | None = None
    company_id: str | None = None
    title: str
    description: str
    due_at: datetime
    status: str
    owner: str
    created_by: str
    kind: str


class TaskUpdate(BaseModel):
    status: Literal["open", "done", "cancelled"] | None = None
    due_at: datetime | None = None


class Document(ORMModel):
    id: str
    lead_id: str | None = None
    company_id: str | None = None
    kind: str
    title: str
    content_preview: str
    created_by: str
    created_at: datetime
    storage_path: str | None = None


class DocumentDetail(Document):
    content: str


class DocumentGenerate(BaseModel):
    lead_id: str
    kind: Literal["proposal", "meeting_summary", "sales_brief", "follow_up"]


class MemoryItem(BaseModel):
    id: str
    scope: Literal["working", "semantic", "episodic", "long_term"]
    company_id: str | None = None
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | str | None = None


class AuditLog(ORMModel):
    id: str
    actor: str
    actor_type: str
    action: str
    resource_type: str
    resource_id: str | None = None
    details: dict[str, Any]
    request_id: str | None = None
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditLog]
    total: int


class Page(BaseModel):
    items: list[Any]
    total: int
    page: int = 1
    page_size: int = 20


class Evidence(BaseModel):
    id: str
    title: str
    snippet: str
    score: float
    source: str = "knowledge_base"
