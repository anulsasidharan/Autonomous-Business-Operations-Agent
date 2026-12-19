"""Step 2: understand the inquiry (classification + summary + injection scan).

Bad input (empty / malformed email) ends the run as `needs_intervention` - a human
must fix the input; the workflow can be resumed afterwards.
"""

from __future__ import annotations

from typing import Any

from agents.nodes.common import StepTimer, base_update, remember_working, tracer_for
from agents.specialists import EmailAgent
from app.core.database import session_scope
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo

NODE = "understand_inquiry"
MIN_BODY_CHARS = 15


def _bad_input_reason(email: dict[str, Any] | None) -> str | None:
    if not email:
        return "No email attached to the lead"
    body = (email.get("body") or "").strip()
    if len(body) < MIN_BODY_CHARS:
        return f"Email body is empty or too short ({len(body)} chars) to understand"
    if "@" not in (email.get("from_email") or ""):
        return "Sender address is malformed"
    if len(body) > 20000:
        return "Email body exceeds the 20k character limit"
    return None


async def understand_inquiry(state: dict[str, Any]) -> dict[str, Any]:
    tracer = tracer_for(state)
    timer = StepTimer(NODE)
    email = state.get("email") or {}
    reason = _bad_input_reason(email)
    if reason:
        await tracer.record("error", f"bad input: {reason} - manual intervention required", step=NODE)
        wm = await remember_working(state, "Waiting for a human to fix the input", NODE, error=reason)
        return {
            "steps": timer.done(reason, status="failed"),
            "completed_steps": [NODE],
            "current_step": NODE,
            "status": "needs_intervention",
            "errors": [f"bad_input: {reason}"],
            "working_memory": wm,
        }

    async with tracer.step(NODE):
        inquiry, scan, usage, ms, retries = await EmailAgent().understand(email, tracer)
        await tracer.llm_call(NODE, usage, ms, "email classification")
        if scan["suspicious"]:
            await tracer.record(
                "error",
                f"Prompt-injection patterns detected in the email: {', '.join(scan['findings'])} (treated as data)",
                step=NODE,
                payload=scan,
            )
        async with session_scope() as db:
            row = await ops_repo.get_email(db, email["id"]) if email.get("id") else None
            if row:
                row.classification = inquiry["classification"]
                row.injection_flagged = bool(scan["suspicious"])
            lead_row = await crm_repo.get_lead(db, state["lead"]["id"])
            if lead_row:
                lead_row.inquiry_summary = inquiry["summary"]
        wm = await remember_working(
            state,
            f"Understand inquiry: {inquiry['classification']}",
            NODE,
            inquiry=inquiry,
            injection_scan=scan,
        )
    return base_update(
        state,
        timer,
        f"{inquiry['classification']} - {inquiry['summary'][:120]}",
        inquiry=inquiry,
        inquiry_summary=inquiry["summary"],
        injection_scan=scan,
        token_usage=usage,
        retries=retries,
        working_memory=wm,
    )


def route_after_understand(state: dict[str, Any]) -> str:
    if state.get("status") == "needs_intervention":
        return "end"
    if (state.get("inquiry") or {}).get("classification") == "spam":
        return "qualify_lead"  # skip research / knowledge / CRM for spam
    return "research_company"
