"""Document generation (document_agent) for a lead: proposal, meeting_summary, sales_brief, follow_up."""

from __future__ import annotations

from typing import Any

from agents.specialists import DocumentAgent
from app.core.database import session_scope
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo
from app.services.lead_service import document_dict
from integrations import factory


async def generate_for_lead(lead_id: str, kind: str, created_by: str = "agent") -> dict[str, Any]:
    async with session_scope() as db:
        lead = await crm_repo.get_lead(db, lead_id)
        if lead is None:
            raise ValueError("lead not found")
        company = await crm_repo.get_company(db, lead.company_id)
        contact = await crm_repo.get_contact(db, lead.contact_id)
        q = lead.qualification or {}
        research = lead.research or {}
        facts = {
            "company": company.name,
            "contact": contact.name,
            "need": q.get("need") or lead.inquiry_summary,
            "fit": q.get("fit"),
            "score": q.get("score"),
            "next_step": q.get("recommended_next_step"),
            "timeline": q.get("timeline"),
            "products": (lead.drafted_reply or {}).get("products_referenced") or [],
            "research": research.get("summary"),
            "evidence": [c.get("title") for c in (lead.drafted_reply or {}).get("citations", [])],
        }
    title, body, _usage, _ms = await DocumentAgent().generate(kind, facts)
    stored = await factory.get_document_storage().store(f"{kind}.md", body)
    async with session_scope() as db:
        doc = await ops_repo.create_document(
            db,
            lead_id=lead_id,
            company_id=lead.company_id,
            kind=kind,
            title=title,
            content=body,
            created_by=created_by,
            storage_path=stored.get("storage_path"),
        )
        await repo.add_agent_action(
            db,
            agent="document_agent",
            action="generate_document",
            summary=f"{kind}: {title}",
            lead_id=lead_id,
        )
        return document_dict(doc, with_content=True)
