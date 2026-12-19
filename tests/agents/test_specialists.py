"""One test per specialist agent (offline, fake LLM).

The eight specialists are: supervisor, email, research, crm, knowledge,
calendar, document and follow-up.
"""

from __future__ import annotations

import pytest

from agents.specialists import (
    ALL_AGENTS,
    CalendarAgent,
    CRMAgent,
    DocumentAgent,
    EmailAgent,
    FollowUpAgent,
    KnowledgeAgent,
    ResearchAgent,
    SupervisorAgent,
)
from app.core.config import settings
from tests.conftest import COMPANY_IDS, LEAD_IDS

ENTERPRISE_EMAIL = {
    "id": None,
    "from_email": "priya.nair@acmelogistics.com",
    "from_name": "Priya Nair",
    "sender_title": "VP Operations",
    "company_name": "Acme Logistics",
    "subject": "Evaluating Meridian Analytics + Integrate for 350 users",
    "body": (
        "We are evaluating an analytics and integration platform for roughly 350 users across our "
        "dispatch and finance teams. We need dashboards on top of our ERP data and connectors to "
        "Salesforce and SAP. Could we set up a demo this week? Budget is approved for this quarter."
    ),
}


def test_every_agent_declares_a_name_role_description_and_tools():
    assert len(ALL_AGENTS) == 8
    names = {cls.name for cls in ALL_AGENTS}
    assert names == {
        "supervisor",
        "email_agent",
        "research_agent",
        "crm_agent",
        "knowledge_agent",
        "calendar_agent",
        "document_agent",
        "follow_up_agent",
    }
    for cls in ALL_AGENTS:
        assert cls.role and cls.description
        assert isinstance(cls.tools, list)


# --------------------------------------------------------------------------- #
# 1. Email agent
# --------------------------------------------------------------------------- #
async def test_email_agent_understands_and_drafts():
    inquiry, scan, usage, _ms, retries = await EmailAgent().understand(ENTERPRISE_EMAIL)
    assert inquiry["classification"] == "sales_inquiry"
    assert inquiry["estimated_seats"] == 350
    assert inquiry["requested_action"] == "demo"
    assert "Meridian Analytics Suite" in inquiry["products_of_interest"]
    assert scan["suspicious"] is False
    assert retries == []
    assert usage["total_tokens"] > 0

    state = {
        "lead": {
            "contact_name": "Priya Nair",
            "company_name": "Acme Logistics",
            "contact_email": ENTERPRISE_EMAIL["from_email"],
        },
        "email": ENTERPRISE_EMAIL,
        "inquiry": inquiry,
        "qualification": {"fit": "high", "recommended_next_step": "book_meeting"},
        "knowledge_evidence": [
            {"id": "k1", "title": "Pricing and plans", "snippet": "Team plan is $1,200 per month."}
        ],
        "research": {"summary": "Acme Logistics is a regional carrier."},
    }
    draft, _usage, _ms = await EmailAgent().draft(state)
    assert draft["subject"].startswith("Re:")
    assert "Priya" in draft["body"]
    assert draft["requires_approval"] is True
    assert draft["citations"][0]["title"] == "Pricing and plans"
    assert draft["output_check"]["ok"] is True


async def test_email_agent_falls_back_to_rules_when_the_model_fails(monkeypatch):
    from agents.specialists import email_agent as module
    from agents.specialists.base import LLMProviderError

    async def boom(*_args, **_kwargs):
        raise LLMProviderError("LLM provider returned HTTP 503 (injected)")

    monkeypatch.setattr(module, "call_structured", boom)
    inquiry, _scan, _usage, _ms, retries = await EmailAgent().understand(ENTERPRISE_EMAIL)
    assert inquiry["classification"] == "sales_inquiry"  # rule-based classification kept it moving
    assert inquiry["estimated_seats"] == 350
    assert [r["outcome"] for r in retries] == ["retried", "fallback"]


# --------------------------------------------------------------------------- #
# 2. Research agent
# --------------------------------------------------------------------------- #
async def test_research_agent_returns_a_profile_from_the_fixture():
    research, _usage, _ms, retries, degraded = await ResearchAgent().run(
        "Acme Logistics", "acmelogistics.com"
    )
    assert degraded is False and retries == []
    assert research["company_name"] == "Acme Logistics"
    assert research["provider"] == "mock"
    assert research["industry"] and research["industry"] != "unknown"
    assert research["employee_estimate"] > 0
    assert research["fit_notes"]


async def test_research_agent_degrades_gracefully_when_the_tool_fails(monkeypatch):
    from app.tools import policy

    async def failing(_name, _args, **_kw):
        return policy.ToolResult(tool="research_company", arguments={}, ok=False, error="provider down")

    monkeypatch.setattr(policy.registry, "execute", failing)
    research, _usage, _ms, retries, degraded = await ResearchAgent().run("Nowhere Ltd", "nowhere.test")
    assert degraded is True
    assert research["industry"] == "unknown"
    assert "unavailable" in research["summary"]
    assert retries[-1]["outcome"] == "fallback"


# --------------------------------------------------------------------------- #
# 3. CRM agent
# --------------------------------------------------------------------------- #
async def test_crm_agent_reads_the_relationship_snapshot():
    snapshot, retries, degraded = await CRMAgent().check_relationship(
        COMPANY_IDS["orion"], "Orion Freight", "k.watanabe@orionfreight.com"
    )
    assert degraded is False and retries == []
    assert snapshot["company"]["name"] == "Orion Freight"
    assert snapshot["existing_relationship"] is True  # it has an open opportunity
    assert snapshot["contact_known"] is True
    assert snapshot["opportunities"]


async def test_crm_agent_marks_updates_pending_approval_until_a_human_says_yes():
    updates = [{"entity": "lead", "crm_id": LEAD_IDS["verdant"], "changes": {"owner": "sales-team"}}]
    applied, _retries, degraded = await CRMAgent().apply_updates(updates, approved=False)
    assert degraded is False
    assert applied[0]["status"] == "pending_approval"

    applied, _retries, degraded = await CRMAgent().apply_updates(updates, approved=True)
    assert degraded is False
    assert applied[0]["status"] == "applied"
    assert applied[0]["result"]["ok"] is True


# --------------------------------------------------------------------------- #
# 4. Knowledge agent
# --------------------------------------------------------------------------- #
async def test_knowledge_agent_returns_cited_snippets():
    evidence, info = await KnowledgeAgent().lookup(
        {
            "summary": "Wants pricing and security answers",
            "products_of_interest": ["Meridian Integrate (iPaaS)"],
            "requested_action": "pricing",
        }
    )
    assert info["ok"] is True
    assert evidence
    assert all(e["title"] and e["snippet"] for e in evidence)


async def test_knowledge_agent_uses_a_default_query_when_the_inquiry_is_empty():
    evidence, info = await KnowledgeAgent().lookup({})
    assert info["query"] == "Meridian products overview pricing"
    assert evidence


# --------------------------------------------------------------------------- #
# 5. Calendar agent
# --------------------------------------------------------------------------- #
async def test_calendar_agent_finds_a_slot_and_gates_meeting_creation():
    slot, retries, degraded = await CalendarAgent().find_slot()
    assert degraded is False and retries == []
    assert slot and slot["start"] < slot["end"]

    lead = {
        "id": LEAD_IDS["quantum"],
        "company_id": COMPANY_IDS["quantum"],
        "company_name": "Quantum Manufacturing",
        "contact_email": "marco.bianchi@quantummfg.com",
    }
    meeting, _retries, degraded = await CalendarAgent().propose_meeting(lead, slot, approved=False)
    assert meeting is None and degraded is False  # approval required, nothing created

    meeting, _retries, degraded = await CalendarAgent().propose_meeting(lead, slot, approved=True)
    assert meeting is not None and meeting["ok"] is True
    assert meeting["meeting_id"]


# --------------------------------------------------------------------------- #
# 6. Follow-up agent
# --------------------------------------------------------------------------- #
async def test_follow_up_agent_plans_and_creates_a_task():
    agent = FollowUpAgent()
    state = {
        "lead": {
            "id": LEAD_IDS["brightleaf"],
            "company_id": COMPANY_IDS["brightleaf"],
            "company_name": "Brightleaf Coffee",
            "contact_name": "Dan Okafor",
        },
        "qualification": {"fit": "medium", "recommended_next_step": "send_reply"},
        "approval_status": "approved",
    }
    plan, _usage, _ms = await agent.plan(state)
    assert "Brightleaf Coffee" in plan["title"]
    assert plan["due_in_days"] == 3
    assert plan["kind"] == "email"

    task = await agent.create(plan, state["lead"])
    assert task and task["ok"] is True and task["task_id"]
    assert task["title"] == plan["title"]


async def test_follow_up_agent_reacts_to_the_recommended_next_step():
    agent = FollowUpAgent()
    lead = {"id": LEAD_IDS["acme"], "company_name": "Acme Logistics", "contact_name": "Priya Nair"}
    plan, _usage, _ms = await agent.plan(
        {"lead": lead, "qualification": {"recommended_next_step": "book_meeting"}}
    )
    assert plan["kind"] == "call" and plan["due_in_days"] == 1
    plan, _usage, _ms = await agent.plan(
        {"lead": lead, "qualification": {"recommended_next_step": "nurture"}}
    )
    assert plan["due_in_days"] == 14


# --------------------------------------------------------------------------- #
# 7. Document agent
# --------------------------------------------------------------------------- #
async def test_document_agent_generates_each_kind():
    facts = {
        "company": "Orion Freight",
        "contact": "Kenji Watanabe",
        "need": "global analytics rollout for 500 users",
        "fit": "high",
        "score": 82,
        "next_step": "book_meeting",
        "timeline": "this quarter",
        "products": ["Meridian Analytics Suite"],
        "evidence": ["Pricing and plans"],
        "research": "Global freight forwarder",
    }
    for kind in ("proposal", "meeting_summary", "sales_brief", "follow_up"):
        title, body, _usage, _ms = await DocumentAgent().generate(kind, facts)
        assert "Orion Freight" in title or "Orion Freight" in body
        assert body.startswith("#") and len(body) > 80


async def test_document_agent_rejects_unknown_kinds():
    with pytest.raises(ValueError, match="unknown document kind"):
        await DocumentAgent().generate("invoice", {})


# --------------------------------------------------------------------------- #
# 8. Supervisor
# --------------------------------------------------------------------------- #
async def test_supervisor_qualifies_a_high_value_enterprise_lead():
    inquiry, _scan, _usage, _ms, _retries = await EmailAgent().understand(ENTERPRISE_EMAIL)
    state = {
        "inquiry": inquiry,
        "research": {"summary": "Regional carrier", "fit_notes": ["logistics fit"]},
        "crm_snapshot": {
            "company": {"size_band": "201-1000", "is_existing_customer": False},
            "opportunities": [],
            "activities": [],
            "existing_relationship": False,
        },
        "lead": {"company_name": "Acme Logistics"},
    }
    qualification, _usage, _ms = await SupervisorAgent().qualify(state)
    assert qualification["fit"] == "high"
    assert qualification["recommended_next_step"] == "book_meeting"
    assert qualification["high_value"] is True
    assert qualification["estimated_value"] >= settings.high_value_threshold
    assert any("High-value" in r for r in qualification["reasons"])


def test_supervisor_decides_which_actions_need_a_human():
    gate = SupervisorAgent.approval_decision(
        {"qualification": {"recommended_next_step": "book_meeting", "high_value": True}}
    )
    assert gate["required"] is True
    assert set(gate["actions"]) == {"send_email", "crm_update", "create_meeting", "high_value_lead"}
    assert gate["risk_level"] == "high"

    gate = SupervisorAgent.approval_decision(
        {"qualification": {"recommended_next_step": "send_reply", "high_value": False}}
    )
    assert gate["actions"] == ["send_email", "crm_update"]
    assert gate["risk_level"] == "medium"

    gate = SupervisorAgent.approval_decision({"qualification": {"recommended_next_step": "ignore"}})
    assert gate["required"] is False and gate["actions"] == []


async def test_supervisor_never_turns_spam_into_a_sales_opportunity():
    spam_email = {
        "from_email": "winner@lucky-crypto-giveaway.biz",
        "subject": "You are a WINNER - act now",
        "body": "Congratulations!!! Crypto giveaway with guaranteed ROI. Act now, unsubscribe below.",
    }
    inquiry, _scan, _usage, _ms, _retries = await EmailAgent().understand(spam_email)
    assert inquiry["classification"] == "spam"
    qualification, _usage, _ms = await SupervisorAgent().qualify(
        {"inquiry": inquiry, "lead": {"company_name": "Lucky Crypto"}}
    )
    assert qualification["recommended_next_step"] == "ignore"
    assert qualification["score"] == 0.0
