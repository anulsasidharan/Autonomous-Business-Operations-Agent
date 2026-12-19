"""Aggregates all versioned routers under /api/v1."""

from fastapi import APIRouter

from app.api import approvals, auth, calendar, inbox, leads, misc, workflows

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(inbox.router)
api_router.include_router(leads.router)
api_router.include_router(workflows.router)
api_router.include_router(approvals.router)
api_router.include_router(calendar.router)
api_router.include_router(misc.router)
