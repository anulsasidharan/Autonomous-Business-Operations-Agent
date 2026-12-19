"""Calendar Agent: checks availability and proposes meetings (mock provider in demo mode)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from agents.resilience import run_with_recovery
from app.core.observability import WorkflowTracer
from app.tools.policy import registry


class CalendarAgent:
    name = "calendar_agent"
    role = "Scheduling"
    description = "Finds free slots and creates meetings (mock calendar; Google/Microsoft adapters later)."
    tools = ["list_calendar_slots", "create_meeting"]

    async def find_slot(
        self, tracer: WorkflowTracer | None = None
    ) -> tuple[dict[str, str] | None, list[dict[str, Any]], bool]:
        """Returns (slot, retries, degraded)."""

        async def _slots() -> dict[str, Any]:
            result = await registry.execute("list_calendar_slots", {"days_ahead": 5, "duration_minutes": 30})
            if not result.ok:
                raise ConnectionError(result.error)
            return result.output

        async def _fallback(_exc: Exception) -> dict[str, Any]:
            return {"slots": [], "count": 0, "degraded": True}

        outcome = await run_with_recovery(
            _slots,
            step="schedule_meeting",
            tool="list_calendar_slots",
            tracer=tracer,
            retries=1,
            fallback=_fallback,
            fallback_description="calendar unavailable - falling back to a follow-up task",
        )
        slots = (outcome.value or {}).get("slots") or []
        if tracer:
            await tracer.tool_call(
                "list_calendar_slots",
                {"days_ahead": 5},
                f"{len(slots)} free slots",
                outcome.duration_ms,
                step="schedule_meeting",
            )
        return (slots[0] if slots else None), outcome.retries, outcome.used_fallback

    async def propose_meeting(
        self,
        lead: dict[str, Any],
        slot: dict[str, str] | None,
        approved: bool,
        tracer: WorkflowTracer | None = None,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], bool]:
        """Create the meeting through the approval-gated tool. Returns (meeting, retries, degraded)."""
        if slot is None:
            start = (datetime.now(UTC).replace(tzinfo=None) + timedelta(days=2)).replace(
                hour=10, minute=0, second=0, microsecond=0
            )
            slot = {"start": start.isoformat(), "end": (start + timedelta(minutes=30)).isoformat()}
        args = {
            "title": f"Discovery call - {lead.get('company_name')}",
            "start": slot["start"],
            "end": slot["end"],
            "attendees": [lead.get("contact_email", "")],
            "lead_id": lead.get("id"),
            "company_id": lead.get("company_id"),
        }

        async def _create() -> dict[str, Any]:
            result = await registry.execute("create_meeting", args, approved=approved)
            if result.approval_required:
                return {"ok": False, "approval_required": True}
            if not result.ok:
                raise ConnectionError(result.error)
            return result.output

        async def _fallback(_exc: Exception) -> dict[str, Any]:
            return {"ok": False, "degraded": True}

        outcome = await run_with_recovery(
            _create,
            step="schedule_meeting",
            tool="create_meeting",
            tracer=tracer,
            retries=1,
            fallback=_fallback,
            fallback_description="meeting creation failed - creating a follow-up task instead",
        )
        out = outcome.value or {}
        if tracer:
            await tracer.tool_call(
                "create_meeting",
                args,
                "created"
                if out.get("ok")
                else out.get("approval_required") and "approval_required" or "failed",
                outcome.duration_ms,
                step="schedule_meeting",
            )
        return (out if out.get("ok") else None), outcome.retries, outcome.used_fallback
