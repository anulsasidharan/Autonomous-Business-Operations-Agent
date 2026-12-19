"""Step 12: persist what we learned (episodic + long-term memory) and mark skipped steps."""

from __future__ import annotations

from typing import Any

from agents.nodes.common import StepTimer, remember_working, skipped_steps, tracer_for
from memory.memory_service import memory_service

NODE = "memory_update"


async def memory_update(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    async with tracer.step(NODE):
        notes = await memory_service.remember_workflow(state)
        await tracer.record(
            "step_completed", f"{len(notes)} memory notes stored", step=NODE, payload={"notes": notes}
        )
        wm = await remember_working(state, "Remember customer", NODE, memory_notes=len(notes))
    steps = timer.done(f"{len(notes)} notes written to episodic / long-term memory")
    steps.update(skipped_steps(state, NODE))
    return {
        "steps": steps,
        "completed_steps": [NODE],
        "current_step": NODE,
        "memory_notes": notes,
        "working_memory": wm,
    }
