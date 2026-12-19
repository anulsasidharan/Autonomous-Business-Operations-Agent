"""Demonstrate failure recovery offline.

    python scripts/simulate_failure.py crm_unavailable
    python scripts/simulate_failure.py calendar_failure | tool_timeout | llm_error | bad_input

Runs the enterprise-inquiry workflow with the chosen fault injected and prints
the retries / fallbacks / manual-intervention outcome.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import UTC, datetime

from app.api.inbox import TEMPLATES
from app.core.database import session_scope
from app.core.logging import setup_logging
from app.repositories import ops as ops_repo
from app.services import workflow_service
from app.services.seed_service import bootstrap_demo_data
from integrations.faults import FAULT_KINDS
from scripts.run_demo import show


async def main() -> None:
    setup_logging()
    fault = sys.argv[1] if len(sys.argv) > 1 else "crm_unavailable"
    if fault not in FAULT_KINDS:
        raise SystemExit(f"unknown fault {fault}; choose one of {FAULT_KINDS}")
    await bootstrap_demo_data()
    t = TEMPLATES["enterprise_inquiry"]
    async with session_scope() as db:
        email = await ops_repo.create_email(
            db,
            message_id=f"<{uuid.uuid4().hex}@demo>",
            from_email=t["from_email"],
            from_name=t["from_name"],
            subject=t["subject"],
            body=t["body"],
            received_at=datetime.now(UTC).replace(tzinfo=None),
        )
        lead, _, _ = await workflow_service.ensure_lead_for_email(db, email)
        lead_id = lead.id
    print(f"injecting fault: {fault}")
    state = await workflow_service.create_run_for_lead(lead_id, "demo@meridian.demo", injected_fault=fault)
    await workflow_service.start_workflow(state)
    run = await workflow_service.get_workflow_state(state["workflow_run_id"])
    show(run)
    if run["status"] == "waiting_for_approval":
        decision = {
            "approved": True,
            "note": "demo",
            "decided_by": "demo@meridian.demo",
            "approval_request_id": run["approval_request_id"],
        }
        await workflow_service.resume_workflow(run["id"], decision)
        show(await workflow_service.get_workflow_state(run["id"]))


async def _run() -> None:
    from agents.checkpointer import close_checkpointer

    try:
        await main()
    finally:
        # Closing the checkpointer stops the aiosqlite worker thread; without it
        # the script prints its result and then refuses to exit.
        await close_checkpointer()


if __name__ == "__main__":
    asyncio.run(_run())
