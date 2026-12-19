"""Helpers shared by graph nodes: tracer, step records, working-memory updates."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from agents.state import STEP_NAMES, step_record
from app.core.observability import WorkflowTracer
from memory.working_memory import working_memory


def tracer_for(state: dict[str, Any]) -> WorkflowTracer:
    return WorkflowTracer(state["workflow_run_id"], (state.get("lead") or {}).get("id"))


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class StepTimer:
    """Measures a node and builds its `steps[name]` record."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.started_at = now_iso()
        self._t0 = time.perf_counter()

    def running(self) -> dict[str, Any]:
        return {self.name: step_record(self.name, "running", started_at=self.started_at)}

    def done(self, summary: str | None = None, status: str = "completed") -> dict[str, Any]:
        return {
            self.name: step_record(
                self.name,
                status,
                started_at=self.started_at,
                finished_at=now_iso(),
                duration_ms=int((time.perf_counter() - self._t0) * 1000),
                summary=summary,
            )
        }


async def remember_working(state: dict[str, Any], task: str, step: str, **data: Any) -> dict[str, Any]:
    """Update Redis working memory and return the projection stored in the graph state."""
    wid = state["workflow_run_id"]
    await working_memory.set_task(wid, task, step)
    for key, value in data.items():
        await working_memory.put(wid, key, value)
    snapshot = await working_memory.snapshot(wid)
    return snapshot


def base_update(state: dict[str, Any], timer: StepTimer, summary: str | None, **extra: Any) -> dict[str, Any]:
    """Standard partial update every node returns."""
    update: dict[str, Any] = {
        "steps": timer.done(summary),
        "completed_steps": [timer.name],
        "current_step": timer.name,
    }
    update.update(extra)
    return update


def skipped_steps(state: dict[str, Any], upto: str) -> dict[str, Any]:
    """Mark every step before `upto` that never ran as skipped (used when the graph shortcuts)."""
    completed = set(state.get("completed_steps") or [])
    out: dict[str, Any] = {}
    for name in STEP_NAMES:
        if name == upto:
            break
        current = (state.get("steps") or {}).get(name) or {}
        if name not in completed and current.get("status", "pending") == "pending":
            out[name] = step_record(name, "skipped", summary="Not needed for this lead")
    return out
