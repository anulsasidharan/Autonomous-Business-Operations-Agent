"""Inbox emails, meetings, tasks, documents and memory data access."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CustomerMemory, Document, Email, EpisodicMemory, Meeting, Task

# ---------------- inbox ----------------


async def list_emails(db: AsyncSession, folder: str = "inbox", search: str = "") -> list[Email]:
    stmt = select(Email)
    if folder and folder != "all":
        stmt = stmt.where(Email.folder == folder)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(
            func.lower(Email.subject).like(like)
            | func.lower(Email.from_email).like(like)
            | func.lower(Email.from_name).like(like)
        )
    return list((await db.execute(stmt.order_by(Email.received_at.desc()))).scalars())


async def get_email(db: AsyncSession, email_id: str) -> Email | None:
    return await db.get(Email, email_id)


async def create_email(db: AsyncSession, **fields: Any) -> Email:
    email = Email(**fields)
    db.add(email)
    await db.flush()
    return email


# ---------------- meetings ----------------


async def list_meetings(
    db: AsyncSession, start: datetime | None = None, end: datetime | None = None, lead_id: str | None = None
) -> list[Meeting]:
    stmt = select(Meeting).where(Meeting.status != "cancelled")
    if start:
        stmt = stmt.where(Meeting.end >= start)
    if end:
        stmt = stmt.where(Meeting.start <= end)
    if lead_id:
        stmt = stmt.where(Meeting.lead_id == lead_id)
    return list((await db.execute(stmt.order_by(Meeting.start))).scalars())


async def create_meeting(db: AsyncSession, **fields: Any) -> Meeting:
    meeting = Meeting(**fields)
    db.add(meeting)
    await db.flush()
    return meeting


async def count_meetings_between(db: AsyncSession, start: datetime, end: datetime) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(Meeting)
            .where(Meeting.start >= start, Meeting.start <= end, Meeting.status != "cancelled")
        )
    ).scalar_one()


# ---------------- tasks ----------------


async def list_tasks(
    db: AsyncSession, status: str = "", due_before: datetime | None = None, lead_id: str | None = None
) -> list[Task]:
    stmt = select(Task)
    if status:
        stmt = stmt.where(Task.status == status)
    if due_before:
        stmt = stmt.where(Task.due_at <= due_before)
    if lead_id:
        stmt = stmt.where(Task.lead_id == lead_id)
    return list((await db.execute(stmt.order_by(Task.due_at))).scalars())


async def get_task(db: AsyncSession, task_id: str) -> Task | None:
    return await db.get(Task, task_id)


async def create_task(db: AsyncSession, **fields: Any) -> Task:
    task = Task(**fields)
    db.add(task)
    await db.flush()
    return task


# ---------------- documents ----------------


async def list_documents(db: AsyncSession, lead_id: str = "", kind: str = "") -> list[Document]:
    stmt = select(Document)
    if lead_id:
        stmt = stmt.where(Document.lead_id == lead_id)
    if kind:
        stmt = stmt.where(Document.kind == kind)
    return list((await db.execute(stmt.order_by(Document.created_at.desc()))).scalars())


async def get_document(db: AsyncSession, document_id: str) -> Document | None:
    return await db.get(Document, document_id)


async def create_document(db: AsyncSession, **fields: Any) -> Document:
    doc = Document(**fields)
    db.add(doc)
    await db.flush()
    return doc


# ---------------- memory ----------------


async def list_long_term(
    db: AsyncSession, company_id: str | None = None, limit: int = 20
) -> list[CustomerMemory]:
    stmt = select(CustomerMemory)
    if company_id:
        stmt = stmt.where(CustomerMemory.company_id == company_id)
    return list((await db.execute(stmt.order_by(CustomerMemory.created_at.desc()).limit(limit))).scalars())


async def add_long_term(
    db: AsyncSession, company_id: str | None, content: str, metadata: dict
) -> CustomerMemory:
    row = CustomerMemory(company_id=company_id, content=content, memory_metadata=metadata)
    db.add(row)
    await db.flush()
    return row


async def list_episodic(
    db: AsyncSession, company_id: str | None = None, limit: int = 20
) -> list[EpisodicMemory]:
    stmt = select(EpisodicMemory)
    if company_id:
        stmt = stmt.where(EpisodicMemory.company_id == company_id)
    return list((await db.execute(stmt.order_by(EpisodicMemory.created_at.desc()).limit(limit))).scalars())


async def add_episodic(
    db: AsyncSession, company_id: str | None, workflow_run_id: str | None, content: str, metadata: dict
) -> EpisodicMemory:
    row = EpisodicMemory(
        company_id=company_id, workflow_run_id=workflow_run_id, content=content, memory_metadata=metadata
    )
    db.add(row)
    await db.flush()
    return row
