"""Run the full lead workflow offline, directly against the graph (no HTTP).

    python scripts/run_demo.py                       # enterprise inquiry -> pauses for approval -> approves -> continues
    python scripts/run_demo.py --template smb_pricing
    python scripts/run_demo.py --reject              # reject the approval instead
    python scripts/run_demo.py --email <email_id>    # process a seeded inbox email

TEACHING POINT: this is the same code path the API uses; running it in a
terminal makes every step, agent message, retry and approval visible.
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime

from app.api.inbox import TEMPLATES
from app.core.database import session_scope
from app.core.logging import setup_logging
from app.repositories import ops as ops_repo
from app.services import workflow_service
from app.services.seed_service import bootstrap_demo_data

ICON = {
    "completed": "[x]",
    "running": "[>]",
    "waiting": "[!]",
    "pending": "[ ]",
    "failed": "[X]",
    "skipped": "[-]",
}


def show(state: dict) -> None:
    print(f"\n=== workflow {state['id']} -> {state['status']} ===")
    for step in state.get("steps", []):
        extra = f"  ({step['duration_ms']} ms)" if step.get("duration_ms") else ""
        print(f"  {ICON.get(step['status'], '?')} {step['label']:<22} {step['status']:<10}{extra}")
        if step.get("summary"):
            print(f"      {step['summary'][:110]}")
    q = state.get("qualification") or {}
    if q:
        print(
            f"\nqualification: fit={q.get('fit')} score={q.get('score')} next_step={q.get('recommended_next_step')}"
        )
    if state.get("agent_messages"):
        print("\nagent-to-agent messages:")
        for m in state["agent_messages"]:
            print(f"  {m['from_agent']} -> {m['to_agent']}: {m['task']} {json.dumps(m['context'])[:80]}")
    if state.get("retries"):
        print("\nretries / fallbacks:", json.dumps(state["retries"], indent=1)[:600])
    if state.get("drafted_reply"):
        print(
            "\n--- drafted reply ---\n"
            + state["drafted_reply"]["subject"]
            + "\n"
            + state["drafted_reply"]["body"][:600]
        )
    print("\ncrm_updates:", [(u["entity"], u["status"]) for u in state.get("crm_updates", [])])
    print("follow_up_task_id:", state.get("follow_up_task_id"), "| meeting_id:", state.get("meeting_id"))
    print("errors:", state.get("errors"), "| tokens:", state.get("token_usage", {}).get("total_tokens"))


async def main() -> None:
    setup_logging()
    await bootstrap_demo_data()
    args = sys.argv[1:]
    template = args[args.index("--template") + 1] if "--template" in args else "enterprise_inquiry"
    email_id = args[args.index("--email") + 1] if "--email" in args else None
    if email_id is None:
        t = TEMPLATES[template]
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
            email_id = email.id
    print(f"processing email {email_id}")
    state = await workflow_service.create_run_from_email(email_id, "demo@meridian.demo")
    await workflow_service.start_workflow(state)
    run = await workflow_service.get_workflow_state(state["workflow_run_id"])
    show(run)

    if run["status"] == "waiting_for_approval":
        approved = "--reject" not in args
        print(
            f"\n>>> approval request {run['approval_request_id']} - {'APPROVING' if approved else 'REJECTING'} (simulating a human)"
        )
        decision = {
            "approved": approved,
            "note": "demo decision",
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
