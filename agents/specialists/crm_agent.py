"""CRM Agent: retrieves contacts, companies, opportunities and activity history; updates records after approval."""

from __future__ import annotations

from typing import Any

from agents.resilience import run_with_recovery
from app.core.observability import WorkflowTracer
from app.tools.policy import registry


class CRMAgent:
    name = "crm_agent"
    role = "CRM lookup & updates"
    description = (
        "Retrieves contacts, companies, opportunities and history; mutates records only after human approval."
    )
    tools = ["get_company", "get_contact", "get_crm_history", "update_crm_record"]

    async def check_relationship(
        self, company_id: str, company_name: str, contact_email: str, tracer: WorkflowTracer | None = None
    ) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
        """Returns (crm_snapshot, retries, degraded)."""

        async def _history() -> dict[str, Any]:
            result = await registry.execute("get_crm_history", {"company_id": company_id})
            if not result.ok:
                raise ConnectionError(result.error)
            return result.output

        async def _fallback(_exc: Exception) -> dict[str, Any]:
            # Degraded mode: continue with an empty snapshot; a human task is created by the node.
            return {"company": None, "contacts": [], "opportunities": [], "activities": [], "degraded": True}

        outcome = await run_with_recovery(
            _history,
            step="crm_check",
            tool="get_crm_history",
            tracer=tracer,
            fallback=_fallback,
            fallback_description="CRM unavailable - continuing with empty snapshot + manual verification task",
        )
        snapshot = dict(outcome.value)
        snapshot["existing_relationship"] = bool(snapshot.get("company")) and (
            bool(snapshot.get("opportunities"))
            or bool(snapshot.get("activities"))
            or bool((snapshot.get("company") or {}).get("is_existing_customer"))
        )
        snapshot["contact_known"] = any(
            c.get("email", "").lower() == contact_email.lower() for c in snapshot.get("contacts", [])
        )
        if tracer:
            await tracer.tool_call(
                "get_crm_history",
                {"company_id": company_id, "company": company_name},
                f"relationship={snapshot['existing_relationship']} opportunities={len(snapshot.get('opportunities', []))}",
                outcome.duration_ms,
                step="crm_check",
            )
        return snapshot, outcome.retries, outcome.used_fallback

    async def apply_updates(
        self, updates: list[dict[str, Any]], approved: bool, tracer: WorkflowTracer | None = None
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
        """Execute approved CRM mutations with retry; on CRM outage leave them pending. Returns (updates, retries, degraded)."""
        applied: list[dict[str, Any]] = []
        retries: list[dict[str, Any]] = []
        degraded = False
        for upd in updates:
            args = {"entity": upd["entity"], "crm_id": upd["crm_id"], "changes": upd["changes"]}

            async def _call(a=args) -> dict[str, Any]:
                result = await registry.execute("update_crm_record", a, approved=approved)
                if result.approval_required:
                    return {"ok": False, "approval_required": True}
                if not result.ok:
                    raise ConnectionError(result.error)
                return result.output

            async def _fallback(_exc: Exception) -> dict[str, Any]:
                return {"ok": False, "pending": True}

            outcome = await run_with_recovery(
                _call,
                step="crm_update",
                tool="update_crm_record",
                tracer=tracer,
                fallback=_fallback,
                fallback_description="CRM unavailable - update queued as pending for manual sync",
            )
            retries.extend(outcome.retries)
            out = outcome.value or {}
            if out.get("ok"):
                status = "applied"
            elif out.get("approval_required"):
                status = "pending_approval"
            else:
                status = "pending"
                degraded = True
            applied.append({**upd, "status": status, "result": out})
            if tracer:
                await tracer.tool_call(
                    "update_crm_record", args, status, outcome.duration_ms, step="crm_update"
                )
        return applied, retries, degraded
