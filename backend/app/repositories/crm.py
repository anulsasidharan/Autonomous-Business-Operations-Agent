"""Companies, contacts, leads, opportunities, activities data access."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Activity, Company, Contact, Lead, Opportunity
from app.models.entities import new_id, utcnow

# ---------------- companies ----------------


async def list_companies(db: AsyncSession, search: str = "") -> list[Company]:
    stmt = select(Company)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(func.lower(Company.name).like(like) | func.lower(Company.domain).like(like))
    return list((await db.execute(stmt.order_by(Company.name))).scalars())


async def get_company(db: AsyncSession, company_id: str) -> Company | None:
    return await db.get(Company, company_id)


async def find_company_by_domain(db: AsyncSession, domain: str) -> Company | None:
    if not domain:
        return None
    res = await db.execute(select(Company).where(func.lower(Company.domain) == domain.lower()))
    return res.scalar_one_or_none()


async def find_company_by_name(db: AsyncSession, name: str) -> Company | None:
    res = await db.execute(select(Company).where(func.lower(Company.name) == name.lower()))
    return res.scalar_one_or_none()


async def create_company(db: AsyncSession, **fields: Any) -> Company:
    company = Company(**fields)
    # TEACHING POINT: SQLAlchemy column defaults only run at INSERT time, so the
    # primary key is still None here. Assign it before deriving the CRM id from it.
    company.id = company.id or new_id()
    if not company.crm_id:
        company.crm_id = f"CRM-C-{company.id[:8].upper()}"
    db.add(company)
    await db.flush()
    return company


# ---------------- contacts ----------------


async def get_contact(db: AsyncSession, contact_id: str) -> Contact | None:
    return await db.get(Contact, contact_id)


async def find_contact_by_email(db: AsyncSession, email: str) -> Contact | None:
    res = await db.execute(select(Contact).where(func.lower(Contact.email) == email.lower()))
    return res.scalar_one_or_none()


async def contacts_for_company(db: AsyncSession, company_id: str) -> list[Contact]:
    res = await db.execute(select(Contact).where(Contact.company_id == company_id).order_by(Contact.name))
    return list(res.scalars())


async def create_contact(db: AsyncSession, **fields: Any) -> Contact:
    contact = Contact(**fields)
    contact.id = contact.id or new_id()
    if not contact.crm_id:
        contact.crm_id = f"CRM-P-{contact.id[:8].upper()}"
    db.add(contact)
    await db.flush()
    return contact


# ---------------- leads ----------------


async def list_leads(
    db: AsyncSession, status: str = "", search: str = "", page: int = 1, page_size: int = 20
) -> tuple[list[tuple[Lead, Company, Contact]], int]:
    stmt = (
        select(Lead, Company, Contact)
        .join(Company, Company.id == Lead.company_id)
        .join(Contact, Contact.id == Lead.contact_id)
    )
    if status:
        stmt = stmt.where(Lead.status == status)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(
            func.lower(Company.name).like(like)
            | func.lower(Contact.name).like(like)
            | func.lower(Contact.email).like(like)
        )
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = await db.execute(
        stmt.order_by(Lead.updated_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return [(lead, company, contact) for lead, company, contact in rows.all()], total


async def get_lead(db: AsyncSession, lead_id: str) -> Lead | None:
    return await db.get(Lead, lead_id)


async def leads_for_company(db: AsyncSession, company_id: str) -> list[Lead]:
    res = await db.execute(select(Lead).where(Lead.company_id == company_id).order_by(Lead.created_at.desc()))
    return list(res.scalars())


async def create_lead(db: AsyncSession, **fields: Any) -> Lead:
    lead = Lead(**fields)
    db.add(lead)
    await db.flush()
    return lead


async def count_leads(db: AsyncSession, status: str | None = None, since: datetime | None = None) -> int:
    stmt = select(func.count()).select_from(Lead)
    if status:
        stmt = stmt.where(Lead.status == status)
    if since:
        stmt = stmt.where(Lead.updated_at >= since)
    return (await db.execute(stmt)).scalar_one()


async def funnel(db: AsyncSession) -> dict[str, int]:
    out = {k: 0 for k in ("new", "researched", "qualified", "contacted", "meeting_booked", "won", "lost")}
    rows = (await db.execute(select(Lead.status, func.count()).group_by(Lead.status))).all()
    for status, count in rows:
        key = "researched" if status == "researching" else status
        if key in out:
            out[key] += count
        elif status == "disqualified":
            out["lost"] += count
    return out


# ---------------- opportunities ----------------


async def list_opportunities(db: AsyncSession, stage: str = "", company_id: str = "") -> list[Opportunity]:
    stmt = select(Opportunity)
    if stage:
        stmt = stmt.where(Opportunity.stage == stage)
    if company_id:
        stmt = stmt.where(Opportunity.company_id == company_id)
    return list((await db.execute(stmt.order_by(Opportunity.created_at.desc()))).scalars())


async def get_opportunity(db: AsyncSession, opportunity_id: str) -> Opportunity | None:
    return await db.get(Opportunity, opportunity_id)


async def create_opportunity(db: AsyncSession, **fields: Any) -> Opportunity:
    opp = Opportunity(**fields)
    db.add(opp)
    await db.flush()
    return opp


async def pipeline_value(db: AsyncSession) -> float:
    open_stages = ("discovery", "proposal", "negotiation")
    total = (
        await db.execute(select(func.sum(Opportunity.amount)).where(Opportunity.stage.in_(open_stages)))
    ).scalar_one()
    return float(total or 0.0)


# ---------------- activities ----------------


async def activities_for_company(db: AsyncSession, company_id: str, limit: int = 50) -> list[Activity]:
    res = await db.execute(
        select(Activity)
        .where(Activity.company_id == company_id)
        .order_by(Activity.occurred_at.desc())
        .limit(limit)
    )
    return list(res.scalars())


async def add_activity(
    db: AsyncSession,
    company_id: str,
    type: str,
    summary: str,
    actor: str = "agent",
    contact_id: str | None = None,
) -> Activity:
    row = Activity(
        company_id=company_id,
        contact_id=contact_id,
        type=type,
        summary=summary,
        actor=actor,
        occurred_at=utcnow(),
    )
    db.add(row)
    await db.flush()
    return row
