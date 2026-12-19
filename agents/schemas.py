"""Structured-output schemas for every specialist agent.

TEACHING POINT: each schema is the typed contract between the LLM and the
rest of the application. `llm.with_structured_output(Schema)` turns the model
into a function that returns one of these objects - never free text.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class EmailUnderstanding(BaseModel):
    classification: Literal["sales_inquiry", "support", "partnership", "spam", "other"]
    summary: str = Field(description="One neutral sentence describing what the sender wants")
    company_name: str = Field(description="Company the sender represents, or empty")
    products_of_interest: list[str] = Field(default_factory=list)
    urgency: Literal["low", "medium", "high"] = "medium"
    requested_action: Literal[
        "information", "pricing", "demo", "meeting", "support", "partnership", "none"
    ] = "information"
    estimated_seats: int = Field(default=0, ge=0)


class CompanyResearchOut(BaseModel):
    summary: str
    industry: str
    employee_estimate: int = Field(ge=0)
    tech_signals: list[str] = Field(default_factory=list)
    fit_notes: list[str] = Field(default_factory=list)


class QualificationOut(BaseModel):
    score: float = Field(ge=0, le=100)
    fit: Literal["high", "medium", "low"]
    budget: Literal["unknown", "low", "medium", "high"] = "unknown"
    authority: bool = False
    need: str
    timeline: str
    reasons: list[str] = Field(default_factory=list)
    recommended_next_step: Literal["send_reply", "book_meeting", "nurture", "route_to_support", "ignore"]


class DraftReplyOut(BaseModel):
    subject: str
    body: str
    tone: Literal["professional", "friendly", "concise"] = "professional"
    products_referenced: list[str] = Field(default_factory=list)


class FollowUpPlan(BaseModel):
    title: str
    due_in_days: int = Field(default=3, ge=0, le=60)
    kind: Literal["follow_up", "call", "email", "review"] = "follow_up"
    description: str = ""


class DocumentOut(BaseModel):
    title: str
    body_markdown: str


class AgentMessage(BaseModel):
    """Structured agent-to-agent message (spec: {from_agent, to_agent, task, context})."""

    from_agent: str
    to_agent: str
    task: str
    context: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
