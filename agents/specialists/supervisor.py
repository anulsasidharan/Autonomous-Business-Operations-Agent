"""Business Operations Supervisor: owns the LangGraph, qualifies the lead, decides approval gates.

The supervisor owns the graph (agents/graph.py). The methods here are the
LLM-backed pieces it needs; routing decisions live in the graph's conditional edges.
"""

from __future__ import annotations

from typing import Any

from agents import prompts, rules
from agents.schemas import QualificationOut
from agents.specialists.base import call_structured, is_offline_demo_text
from app.core.config import settings


class SupervisorAgent:
    name = "supervisor"
    role = "Orchestrator"
    description = (
        "Controls the workflow: routes specialists, qualifies the lead, decides which actions need approval."
    )
    tools: list[str] = []

    async def qualify(self, state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], int]:
        inquiry = state.get("inquiry") or {}
        research = state.get("research") or {}
        crm = state.get("crm_snapshot") or {}
        lead = state.get("lead") or {}
        company = crm.get("company") or {
            "size_band": lead.get("size_band"),
            "is_existing_customer": lead.get("is_existing_customer"),
        }
        prompt = (
            f"Inquiry: {inquiry.get('summary')}\nClassification: {inquiry.get('classification')}\n"
            f"Requested action: {inquiry.get('requested_action')} | urgency {inquiry.get('urgency')} | seats {inquiry.get('estimated_seats')}\n"
            f"Company: {lead.get('company_name')} size {company.get('size_band')} existing_customer={company.get('is_existing_customer')}\n"
            f"Research: {research.get('summary')} | fit notes: {'; '.join(research.get('fit_notes', []))}\n"
            f"CRM: {len(crm.get('opportunities', []))} opportunities, {len(crm.get('activities', []))} activities, "
            f"existing relationship={crm.get('existing_relationship')}"
        )
        result, usage, ms = await call_structured(QualificationOut, prompts.QUALIFY_SYSTEM, prompt)
        llm_q = result.model_dump()
        rule_q = rules.rule_qualification(inquiry, company, research, crm)

        # TEACHING POINT: rules are the floor. The model can add nuance (reasons, need, timeline) but
        # cannot turn spam into a meeting or a support request into a sales call.
        qualification = dict(rule_q)
        if inquiry.get("classification") == "sales_inquiry":
            # Blend only with a *real* model score (the offline fake returns tiny placeholder numbers).
            if llm_q["score"] >= 10:
                qualification["score"] = round((rule_q["score"] + llm_q["score"]) / 2, 1)
            qualification["fit"] = rule_q["fit"]
            if not is_offline_demo_text(llm_q.get("need", "")):
                qualification["need"] = llm_q["need"]
                qualification["timeline"] = llm_q["timeline"]
                qualification["reasons"] = (
                    rule_q["reasons"] + [r for r in llm_q["reasons"] if not is_offline_demo_text(r)]
                )[:6]
        qualification["high_value"] = rules.is_high_value(qualification.get("estimated_value"))
        if qualification["high_value"]:
            qualification["reasons"].append(
                f"High-value lead (>= {settings.high_value_threshold:,.0f} estimated) - flagged for review"
            )
        return qualification, usage, ms

    @staticmethod
    def approval_decision(state: dict[str, Any]) -> dict[str, Any]:
        """Which action types need a human before the workflow continues."""
        qualification = state.get("qualification") or {}
        next_step = qualification.get("recommended_next_step")
        actions: list[str] = []
        if next_step in ("send_reply", "book_meeting") and settings.approval_required_send_email:
            actions.append("send_email")
        if (
            next_step in ("send_reply", "book_meeting", "nurture", "route_to_support")
            and settings.approval_required_crm_update
        ):
            actions.append("crm_update")
        if (
            next_step == "book_meeting"
            and settings.approval_required_create_meeting
            and not settings.demo_auto_approve_meetings
        ):
            actions.append("create_meeting")
        if qualification.get("high_value"):
            actions.append("high_value_lead")
        risk = "high" if qualification.get("high_value") else "medium" if "send_email" in actions else "low"
        return {"required": bool(actions), "actions": actions, "risk_level": risk}
