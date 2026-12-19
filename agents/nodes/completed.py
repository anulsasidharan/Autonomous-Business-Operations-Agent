"""Step 13: close the run - final status, duration, mark the email processed, clear working memory."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from agents.nodes.common import StepTimer, tracer_for
from app.core.database import session_scope
from app.repositories import ops as ops_repo
from memory.working_memory import working_memory

NODE = "completed"


async def completed(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    finished = datetime.now(UTC)
    started = datetime.fromisoformat(state["started_at"])
    status = "completed"
    async with session_scope() as db:
        email_id = (state.get("email") or {}).get("id")
        email = await ops_repo.get_email(db, email_id) if email_id else None
        if email:
            email.processed = True
            email.folder = "processed"
    await working_memory.clear(state["workflow_run_id"])
    await tracer.record(
        "workflow_completed",
        f"workflow {status}",
        step=NODE,
        payload={"status": status, "approval": state.get("approval_status")},
    )
    return {
        "steps": timer.done(f"Workflow {status}; approval {state.get('approval_status')}"),
        "completed_steps": [NODE],
        "current_step": None,
        "status": status,
        "finished_at": finished.isoformat(),
        "duration_ms": int((finished - started).total_seconds() * 1000),
        "working_memory": {"current_task": "Done", "current_step": NODE, "data": {}},
    }
