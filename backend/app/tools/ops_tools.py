"""LangChain tools the operations agents can call.

TEACHING POINT: a tool is a plain, well-documented function. The docstring is
what the LLM reads to decide when to use it. Tools return plain dicts so their
results can be stored, displayed and audited. Consequential tools (send_email,
update_crm_record, create_meeting) are gated by ToolPolicy.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from langchain_core.tools import tool

from app.core.database import session_scope
from app.repositories import ops as ops_repo
from app.tools.policy import registry
from integrations import factory


@tool
async def get_company(name: str = "", domain: str = "") -> dict[str, Any]:
    """Look up a company in the CRM by name or email domain. Returns the CRM record or found=false."""
    company = await factory.get_crm().get_company(name=name, domain=domain)
    return {"found": company is not None, "company": company}


@tool
async def get_contact(email: str) -> dict[str, Any]:
    """Look up a contact in the CRM by email address."""
    contact = await factory.get_crm().get_contact(email)
    return {"found": contact is not None, "contact": contact}


@tool
async def get_crm_history(company_id: str) -> dict[str, Any]:
    """Get a company's CRM history: contacts, opportunities and recent activities."""
    return await factory.get_crm().get_history(company_id)


@tool
async def research_company(name: str, domain: str = "") -> dict[str, Any]:
    """Research a company: summary, industry, size, technology signals, recent news, fit notes, sources."""
    return await factory.get_research().research_company(name, domain)


@tool
async def search_knowledge(query: str, top_k: int = 4) -> dict[str, Any]:
    """Search Meridian product, pricing, security, SLA and policy knowledge. Returns cited snippets."""
    from rag.retriever import retrieve

    evidence, info = await retrieve(query, top_k=top_k)
    return {"query": query, "results": [e.model_dump() for e in evidence], **info}


@tool
async def list_calendar_slots(days_ahead: int = 5, duration_minutes: int = 30) -> dict[str, Any]:
    """List free meeting slots in the sales calendar for the next `days_ahead` business days."""
    now = datetime.now(UTC).replace(tzinfo=None)
    start = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    slots = await factory.get_calendar().available_slots(
        start, start + timedelta(days=days_ahead), duration_minutes
    )
    return {"slots": slots[:10], "count": len(slots)}


@tool
async def list_open_tasks(lead_id: str | None = None) -> dict[str, Any]:
    """List open follow-up tasks (optionally for one lead)."""
    async with session_scope() as db:
        rows = await ops_repo.list_tasks(db, status="open", lead_id=lead_id)
        return {
            "tasks": [
                {
                    "id": t.id,
                    "title": t.title,
                    "due_at": t.due_at.isoformat(),
                    "kind": t.kind,
                    "owner": t.owner,
                }
                for t in rows
            ]
        }


@tool
async def create_task(
    title: str,
    due_in_days: int = 3,
    description: str = "",
    lead_id: str | None = None,
    company_id: str | None = None,
    kind: str = "follow_up",
) -> dict[str, Any]:
    """Create an internal follow-up task for the sales team (no external side effect)."""
    due = datetime.now(UTC).replace(tzinfo=None) + timedelta(days=max(0, due_in_days))
    async with session_scope() as db:
        task = await ops_repo.create_task(
            db,
            title=title,
            description=description,
            due_at=due,
            lead_id=lead_id,
            company_id=company_id,
            kind=kind if kind in ("follow_up", "call", "email", "review") else "follow_up",
            created_by="agent",
        )
        return {"ok": True, "task_id": task.id, "title": task.title, "due_at": task.due_at.isoformat()}


@tool
async def generate_document(lead_id: str, kind: str = "sales_brief") -> dict[str, Any]:
    """Generate an internal document for a lead: proposal, meeting_summary, sales_brief or follow_up."""
    from app.services.document_service import generate_for_lead

    doc = await generate_for_lead(lead_id, kind)
    return {"ok": True, "document_id": doc["id"], "title": doc["title"]}


@tool
async def send_email(to: str, subject: str, body: str) -> dict[str, Any]:
    """Send an email to an external contact. REQUIRES HUMAN APPROVAL."""
    result = await factory.get_email().send(to, subject, body)
    return {"ok": True, **result}


@tool
async def update_crm_record(entity: str, crm_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    """Update a CRM record (entity: lead | opportunity | company). REQUIRES HUMAN APPROVAL."""
    return await factory.get_crm().update_record(entity, crm_id, changes)


@tool
async def create_meeting(
    title: str,
    start: str,
    end: str,
    attendees: list[str],
    lead_id: str | None = None,
    company_id: str | None = None,
) -> dict[str, Any]:
    """Create a calendar meeting (ISO datetimes) with external attendees. REQUIRES HUMAN APPROVAL."""
    start_dt = datetime.fromisoformat(start).replace(tzinfo=None)
    end_dt = datetime.fromisoformat(end).replace(tzinfo=None)
    external = await factory.get_calendar().create_meeting(title, start_dt, end_dt, attendees)
    async with session_scope() as db:
        meeting = await ops_repo.create_meeting(
            db,
            lead_id=lead_id,
            company_id=company_id,
            title=title,
            start=start_dt,
            end=end_dt,
            attendees=attendees,
            provider=external.get("provider", "mock"),
            external_id=external.get("external_id"),
            status=external.get("status", "proposed"),
        )
        return {
            "ok": True,
            "meeting_id": meeting.id,
            "external_id": meeting.external_id,
            "start": start,
            "end": end,
        }


ALL_TOOLS = [
    get_company,
    get_contact,
    get_crm_history,
    research_company,
    search_knowledge,
    list_calendar_slots,
    list_open_tasks,
    create_task,
    generate_document,
    send_email,
    update_crm_record,
    create_meeting,
]

for _t in ALL_TOOLS:
    registry.register(_t)

READ_ONLY_TOOLS = [
    get_company,
    get_contact,
    get_crm_history,
    research_company,
    search_knowledge,
    list_calendar_slots,
    list_open_tasks,
]
