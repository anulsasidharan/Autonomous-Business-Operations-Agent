"""Calendar (slots, meetings), tasks and documents."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import CurrentUser, get_current_user, require_role
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo
from app.schemas import Document, DocumentDetail, DocumentGenerate, Meeting, MeetingCreate, Task, TaskUpdate
from app.services.document_service import generate_for_lead
from app.services.lead_service import document_dict
from integrations import factory

router = APIRouter(tags=["calendar", "tasks", "documents"])


def _range(from_: datetime | None, to: datetime | None) -> tuple[datetime, datetime]:
    now = datetime.now(UTC).replace(tzinfo=None)
    start = (from_ or now).replace(tzinfo=None)
    end = (to or start + timedelta(days=7)).replace(tzinfo=None)
    return start, end


@router.get("/calendar/slots")
async def calendar_slots(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    duration_minutes: int = Query(30, ge=15, le=240),
    _: CurrentUser = Depends(get_current_user),
):
    start, end = _range(from_, to)
    try:
        slots = await factory.get_calendar().available_slots(start, end, duration_minutes)
    except ConnectionError as exc:
        raise HTTPException(503, f"calendar unavailable: {exc}") from exc
    return {"slots": slots}


@router.get("/calendar/meetings", response_model=list[Meeting])
async def list_meetings(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    start, end = _range(from_, to)
    return await ops_repo.list_meetings(db, start, end)


@router.post("/calendar/meetings", status_code=201)
async def create_meeting(
    payload: MeetingCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role("operator")),
):
    """Approval gate: creating a meeting with an external attendee needs approval unless demo auto-approve is on."""
    lead = await crm_repo.get_lead(db, payload.lead_id)
    if lead is None:
        raise HTTPException(404, "lead not found")
    if payload.end <= payload.start:
        raise HTTPException(422, "end must be after start")
    if (
        settings.approval_required_create_meeting
        and not settings.demo_auto_approve_meetings
        and user.role != "admin"
    ):
        company = await crm_repo.get_company(db, lead.company_id)
        approval = await repo.create_approval(
            db,
            workflow_run_id=None,
            lead_id=lead.id,
            company_name=company.name if company else "",
            action_type="create_meeting",
            summary=f"Create meeting '{payload.title}' on {payload.start.isoformat()[:16]}",
            payload=payload.model_dump(mode="json"),
            risk_level="low",
        )
        await db.commit()
        return {"approval_request_id": approval.id, "status": "pending_approval"}
    external = await factory.get_calendar().create_meeting(
        payload.title, payload.start.replace(tzinfo=None), payload.end.replace(tzinfo=None), payload.attendees
    )
    meeting = await ops_repo.create_meeting(
        db,
        lead_id=lead.id,
        company_id=lead.company_id,
        title=payload.title,
        start=payload.start.replace(tzinfo=None),
        end=payload.end.replace(tzinfo=None),
        attendees=payload.attendees,
        provider=external.get("provider", "mock"),
        external_id=external.get("external_id"),
    )
    await db.commit()
    return Meeting.model_validate(meeting)


@router.get("/tasks", response_model=list[Task])
async def list_tasks(
    status: str = "",
    due_before: datetime | None = None,
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    return await ops_repo.list_tasks(db, status, due_before.replace(tzinfo=None) if due_before else None)


@router.patch("/tasks/{task_id}", response_model=Task)
async def update_task(
    task_id: str,
    payload: TaskUpdate,
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(require_role("operator")),
):
    task = await ops_repo.get_task(db, task_id)
    if task is None:
        raise HTTPException(404, "task not found")
    if payload.status:
        task.status = payload.status
    if payload.due_at:
        task.due_at = payload.due_at.replace(tzinfo=None)
    await db.commit()
    return task


@router.get("/documents", response_model=list[Document])
async def list_documents(
    lead_id: str = "",
    kind: str = "",
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    return [document_dict(d) for d in await ops_repo.list_documents(db, lead_id, kind)]


@router.get("/documents/{document_id}", response_model=DocumentDetail)
async def get_document(
    document_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    doc = await ops_repo.get_document(db, document_id)
    if doc is None:
        raise HTTPException(404, "document not found")
    return document_dict(doc, with_content=True)


@router.post("/documents/generate", response_model=DocumentDetail, status_code=201)
async def generate_document(payload: DocumentGenerate, user: CurrentUser = Depends(require_role("operator"))):
    try:
        return await generate_for_lead(payload.lead_id, payload.kind, created_by="human")
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
