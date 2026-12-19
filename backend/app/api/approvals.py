"""Human-in-the-loop approvals."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, get_current_user, require_role
from app.repositories import workflow as repo
from app.schemas import ApprovalDecision, ApprovalRequest, ApprovalResponse
from app.services import approval_service

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalRequest])
async def list_approvals(
    status: str | None = None, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    return [approval_service.approval_dict(a) for a in await repo.list_approvals(db, status)]


@router.get("/{approval_id}", response_model=ApprovalRequest)
async def get_approval(
    approval_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    a = await repo.get_approval(db, approval_id)
    if a is None:
        raise HTTPException(404, "approval request not found")
    return approval_service.approval_dict(a)


@router.post("/{approval_id}/approve", response_model=ApprovalResponse)
async def approve(
    approval_id: str,
    payload: ApprovalDecision,
    request: Request,
    user: CurrentUser = Depends(require_role("operator")),
):
    edited = payload.edited_reply.model_dump() if payload.edited_reply else None
    approval, workflow = await approval_service.decide(
        approval_id, True, user, payload.note, request.headers.get("X-Request-ID"), edited_reply=edited
    )
    return ApprovalResponse(approval=approval, workflow=workflow)


@router.post("/{approval_id}/reject", response_model=ApprovalResponse)
async def reject(
    approval_id: str,
    payload: ApprovalDecision,
    request: Request,
    user: CurrentUser = Depends(require_role("operator")),
):
    approval, workflow = await approval_service.decide(
        approval_id, False, user, payload.note, request.headers.get("X-Request-ID")
    )
    return ApprovalResponse(approval=approval, workflow=workflow)
