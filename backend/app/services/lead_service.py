"""Assembles API shapes for leads, companies, documents and dashboard rows."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo


def lead_dict(lead, company, contact) -> dict[str, Any]:
    return {
        "id": lead.id,
        "contact_id": lead.contact_id,
        "company_id": lead.company_id,
        "company_name": company.name,
        "contact_name": contact.name,
        "contact_email": contact.email,
        "source": lead.source,
        "status": lead.status,
        "score": lead.score,
        "fit": lead.fit,
        "estimated_value": lead.estimated_value,
        "owner": lead.owner,
        "created_at": lead.created_at,
        "updated_at": lead.updated_at,
        "workflow_run_id": lead.workflow_run_id,
    }


def document_dict(doc, with_content: bool = False) -> dict[str, Any]:
    out = {
        "id": doc.id,
        "lead_id": doc.lead_id,
        "company_id": doc.company_id,
        "kind": doc.kind,
        "title": doc.title,
        "content_preview": (doc.content or "")[:240],
        "created_by": doc.created_by,
        "created_at": doc.created_at,
        "storage_path": doc.storage_path,
    }
    if with_content:
        out["content"] = doc.content
    return out


def run_summary(run) -> dict[str, Any]:
    state = run.state or {}
    return {
        "id": run.id,
        "lead_id": run.lead_id,
        "company_name": run.company_name,
        "status": run.status,
        "current_step": run.current_step,
        "started_at": run.started_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_ms": run.duration_ms or state.get("duration_ms"),
    }


def run_full(run) -> dict[str, Any]:
    state = dict(run.state or {})
    state.update(run_summary(run))
    return state


async def lead_detail(db: AsyncSession, lead_id: str) -> dict[str, Any] | None:
    lead = await crm_repo.get_lead(db, lead_id)
    if lead is None:
        return None
    company = await crm_repo.get_company(db, lead.company_id)
    contact = await crm_repo.get_contact(db, lead.contact_id)
    email = await ops_repo.get_email(db, lead.email_id) if lead.email_id else None
    run = await repo.get_run(db, lead.workflow_run_id) if lead.workflow_run_id else None
    return {
        **lead_dict(lead, company, contact),
        "company": company,
        "contact": contact,
        "email": email,
        "qualification": lead.qualification,
        "research": lead.research,
        "crm_history": await crm_repo.activities_for_company(db, lead.company_id),
        "drafted_reply": lead.drafted_reply,
        "documents": [document_dict(d) for d in await ops_repo.list_documents(db, lead_id=lead.id)],
        "tasks": await ops_repo.list_tasks(db, lead_id=lead.id),
        "meetings": await ops_repo.list_meetings(db, lead_id=lead.id),
        "workflow": run_full(run) if run else None,
    }
