"""Leads, companies and opportunities (CRM views)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import CurrentUser, get_current_user, require_role
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo
from app.schemas import Company, Lead, LeadDetail, LeadUpdate, Opportunity, OpportunityUpdate, Page
from app.services.lead_service import lead_detail, lead_dict

router = APIRouter(tags=["crm"])


@router.get("/leads", response_model=Page)
async def list_leads(
    status: str = "",
    search: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    rows, total = await crm_repo.list_leads(db, status, search, page, page_size)
    return Page(
        items=[Lead(**lead_dict(lead, company, contact)) for lead, company, contact in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/leads/{lead_id}", response_model=LeadDetail)
async def get_lead(
    lead_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    detail = await lead_detail(db, lead_id)
    if detail is None:
        raise HTTPException(404, "lead not found")
    return detail


@router.patch("/leads/{lead_id}", response_model=Lead)
async def update_lead(
    lead_id: str,
    payload: LeadUpdate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role("operator")),
):
    lead = await crm_repo.get_lead(db, lead_id)
    if lead is None:
        raise HTTPException(404, "lead not found")
    if payload.status:
        lead.status = payload.status
    if payload.owner is not None:
        lead.owner = payload.owner
    if payload.notes is not None:
        lead.notes = payload.notes
    await crm_repo.add_activity(
        db, lead.company_id, "note", f"Lead updated by {user.email}", "human", lead.contact_id
    )
    company = await crm_repo.get_company(db, lead.company_id)
    contact = await crm_repo.get_contact(db, lead.contact_id)
    await db.commit()
    return Lead(**lead_dict(lead, company, contact))


@router.get("/companies", response_model=list[Company])
async def list_companies(
    search: str = "", db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    return await crm_repo.list_companies(db, search)


@router.get("/companies/{company_id}")
async def get_company(
    company_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    company = await crm_repo.get_company(db, company_id)
    if company is None:
        raise HTTPException(404, "company not found")
    leads = await crm_repo.leads_for_company(db, company_id)
    lead_items = []
    for lead in leads:
        contact = await crm_repo.get_contact(db, lead.contact_id)
        lead_items.append(Lead(**lead_dict(lead, company, contact)))
    from memory.memory_service import memory_service

    memory = await memory_service.recall(company_id)
    memory_items = memory["episodic"] + memory["long_term"]
    return {
        **Company.model_validate(company).model_dump(),
        "contacts": await crm_repo.contacts_for_company(db, company_id),
        "leads": lead_items,
        "opportunities": await crm_repo.list_opportunities(db, company_id=company_id),
        "activities": await crm_repo.activities_for_company(db, company_id),
        "memory": memory_items,
    }


@router.get("/opportunities", response_model=list[Opportunity])
async def list_opportunities(
    stage: str = "", db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    return await crm_repo.list_opportunities(db, stage)


@router.patch("/opportunities/{opportunity_id}")
async def update_opportunity(
    opportunity_id: str,
    payload: OpportunityUpdate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role("operator")),
):
    """Approval gate: CRM mutations create an approval request unless the policy allows direct updates."""
    opp = await crm_repo.get_opportunity(db, opportunity_id)
    if opp is None:
        raise HTTPException(404, "opportunity not found")
    changes = {k: v for k, v in payload.model_dump().items() if v is not None}
    if not changes:
        raise HTTPException(422, "nothing to update")
    if settings.approval_required_crm_update and user.role != "admin":
        approval = await repo.create_approval(
            db,
            workflow_run_id=None,
            lead_id=opp.lead_id,
            company_name=opp.name,
            action_type="crm_update",
            summary=f"Update opportunity '{opp.name}': {changes}",
            payload={"entity": "opportunity", "crm_id": opp.id, "changes": changes},
            risk_level="medium",
        )
        await db.commit()
        return {"approval_request_id": approval.id, "status": "pending_approval"}
    for key, value in changes.items():
        setattr(opp, key, value)
    await crm_repo.add_activity(
        db, opp.company_id, "crm_update", f"Opportunity updated by {user.email}: {changes}", "human"
    )
    await db.commit()
    return Opportunity.model_validate(opp)


@router.get("/leads/{lead_id}/tasks")
async def lead_tasks(
    lead_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    return await ops_repo.list_tasks(db, lead_id=lead_id)
