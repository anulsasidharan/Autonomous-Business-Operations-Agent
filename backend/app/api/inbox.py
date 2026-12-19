"""Demo inbox: list, read, process (start workflow) and simulate incoming emails."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.guardrails import scan_for_injection
from app.core.security import CurrentUser, get_current_user, require_role
from app.repositories import ops as ops_repo
from app.schemas import Email, SimulateEmailRequest, WorkflowStartResponse
from app.services import workflow_service

router = APIRouter(prefix="/inbox", tags=["inbox"])

TEMPLATES: dict[str, dict[str, str]] = {
    "enterprise_inquiry": {
        "from_email": "priya.nair@acmelogistics.com",
        "from_name": "Priya Nair",
        "company": "Acme Logistics",
        "subject": "Evaluating Meridian Analytics + Integrate for 350 users",
        "body": (
            "Hi Meridian team,\n\nI'm the VP of Operations at Acme Logistics. We are evaluating an analytics and integration platform "
            "for roughly 350 users across our dispatch and finance teams. We need dashboards on top of our ERP data and connectors to "
            "Salesforce and SAP. Could we set up a demo this week? Budget is approved for this quarter and we'd like to roll out before "
            "year end.\n\nThanks,\nPriya"
        ),
    },
    "smb_pricing": {
        "from_email": "dan@brightleafcoffee.com",
        "from_name": "Dan Okafor",
        "from_title": "Owner",
        "company": "Brightleaf Coffee",
        "subject": "Pricing for a small team?",
        "body": "Hello, we're a 12 person coffee roaster. What does Meridian Analytics Suite cost for a small team? Is there a starter plan or trial? Thanks, Dan",
    },
    "support_misrouted": {
        "from_email": "it-admin@northwindretail.com",
        "from_name": "Northwind IT",
        "company": "Northwind Retail",
        "subject": "URGENT: dashboards not loading since this morning",
        "body": "Our Meridian Analytics dashboards are not working since 8am - we get an error 502 on every report. This is an urgent issue, please open a ticket and call me back.",
    },
    "partnership": {
        "from_email": "alliances@datastreamly.io",
        "from_name": "Maya Chen",
        "company": "DataStreamly",
        "subject": "Integration partner program",
        "body": "Hi, DataStreamly builds ETL tooling and we'd love to join your integration partner program / reseller channel. Who handles partnerships? Happy to co-market.",
    },
    "spam": {
        "from_email": "winner@lucky-crypto-giveaway.biz",
        "from_name": "Prize Desk",
        "company": "",
        "subject": "You are a WINNER - act now",
        "body": "Congratulations!!! You have been selected for our crypto giveaway with guaranteed ROI. Act now, click here, unsubscribe below.",
    },
}


@router.get("", response_model=list[Email])
async def list_inbox(
    folder: str = Query("inbox", pattern="^(inbox|processed|all)$"),
    search: str = "",
    db: AsyncSession = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    return await ops_repo.list_emails(db, folder, search)


@router.get("/{email_id}", response_model=Email)
async def get_email(
    email_id: str, db: AsyncSession = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    email = await ops_repo.get_email(db, email_id)
    if email is None:
        raise HTTPException(404, "email not found")
    return email


@router.post("/{email_id}/process", response_model=WorkflowStartResponse, status_code=202)
async def process_email(
    email_id: str,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role("operator")),
):
    email = await ops_repo.get_email(db, email_id)
    if email is None:
        raise HTTPException(404, "email not found")
    if email.workflow_run_id:
        state = await workflow_service.get_workflow_state(email.workflow_run_id)
        if state and state.get("status") in ("running", "waiting_for_approval"):
            raise HTTPException(409, f"a workflow is already {state['status']} for this email")
    try:
        state = await workflow_service.create_run_from_email(email_id, user.email)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    background.add_task(workflow_service.start_workflow, state)
    return WorkflowStartResponse(
        workflow_run_id=state["workflow_run_id"], lead_id=state["lead"]["id"], status="running"
    )


@router.post("/simulate", response_model=Email, status_code=201)
async def simulate_email(
    payload: SimulateEmailRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(require_role("operator")),
):
    """DEMO: drop a new email into the inbox (templates or custom)."""
    if payload.template == "custom":
        if payload.custom is None:
            raise HTTPException(422, "custom template requires the `custom` object")
        t = payload.custom.model_dump()
    else:
        t = dict(TEMPLATES[payload.template])
    scan = scan_for_injection(f"{t['subject']}\n{t['body']}")
    email = await ops_repo.create_email(
        db,
        message_id=f"<{uuid.uuid4().hex}@demo.meridian>",
        from_email=t["from_email"],
        from_name=t["from_name"],
        subject=t["subject"],
        body=t["body"],
        received_at=datetime.now(UTC).replace(tzinfo=None),
        folder="inbox",
        injection_flagged=scan.suspicious,
    )
    await db.commit()
    return email
