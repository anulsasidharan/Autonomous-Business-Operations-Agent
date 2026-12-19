"""The five injected failure modes and the recovery each one demonstrates.

    crm_unavailable   -> retry, then degrade: empty snapshot + manual verification task,
                         CRM updates left `pending` for a manual sync
    calendar_failure  -> retry, then fallback: no meeting, a "book it manually" task instead
    tool_timeout      -> the research tool hangs once, the retry succeeds
    llm_error         -> the provider 503s once, the retry succeeds (rules are the second net)
    bad_input         -> no retry is possible; the run stops as `needs_intervention`

Every attempt lands in `retries[]` *and* in `workflow_events` so the UI and the
audit log tell the same story.
"""

from __future__ import annotations

import pytest

from app.core.database import session_scope
from app.repositories import ops as ops_repo
from app.repositories import workflow as repo
from app.services import workflow_service
from integrations.faults import FAULT_KINDS
from tests.conftest import EMAIL_IDS


async def _lead_with_email(email_id: str) -> str:
    state = await workflow_service.create_run_from_email(email_id, "tester@meridian.demo")
    return state["lead"]["id"]


async def run_with_fault(fault: str, email_id: str = EMAIL_IDS["enterprise"]) -> dict:
    lead_id = await _lead_with_email(email_id)
    state = await workflow_service.create_run_for_lead(lead_id, "tester@meridian.demo", injected_fault=fault)
    await workflow_service.start_workflow(state)
    run = await workflow_service.get_workflow_state(state["workflow_run_id"])
    if run["status"] == "waiting_for_approval":
        await workflow_service.resume_workflow(
            run["id"],
            {
                "approved": True,
                "note": "approved during a failure drill",
                "decided_by": "tester@meridian.demo",
                "approval_request_id": run["approval_request_id"],
                "edited_reply": None,
            },
        )
        run = await workflow_service.get_workflow_state(run["id"])
    return run


async def _events(workflow_run_id: str) -> list:
    async with session_scope() as db:
        return await repo.list_events(db, workflow_run_id)


def test_the_five_documented_failure_modes_are_the_ones_we_support():
    assert set(FAULT_KINDS) == {
        "crm_unavailable",
        "calendar_failure",
        "tool_timeout",
        "llm_error",
        "bad_input",
    }


async def test_crm_unavailable_degrades_and_queues_the_updates():
    run = await run_with_fault("crm_unavailable")
    assert run["status"] == "completed"  # degraded, not dead

    crm_retries = [r for r in run["retries"] if r["step"] in ("crm_check", "crm_update")]
    assert [r["outcome"] for r in crm_retries[:3]] == ["retried", "retried", "fallback"]
    assert all("ConnectionError" in r["error"] for r in crm_retries)

    assert any("crm_check" in e and "CRM unavailable" in e for e in run["errors"])
    assert any("crm_update" in e and "pending" in e for e in run["errors"])
    assert {u["status"] for u in run["crm_updates"]} == {"pending"}

    events = await _events(run["id"])
    kinds = {e.event_type for e in events}
    assert {"retry", "fallback"} <= kinds
    assert any(e.event_type == "fallback" and e.step == "crm_check" for e in events)

    # A human is told to verify the record by hand.
    async with session_scope() as db:
        tasks = await ops_repo.list_tasks(db, lead_id=run["lead_id"])
    assert any("Verify CRM record" in t.title for t in tasks)


async def test_calendar_failure_falls_back_to_a_manual_booking_task():
    run = await run_with_fault("calendar_failure")
    assert run["status"] == "completed"
    assert run["meeting_id"] is None

    calendar_retries = [r for r in run["retries"] if r["step"] == "schedule_meeting"]
    assert [r["outcome"] for r in calendar_retries] == ["retried", "fallback"]
    assert any("Calendar provider" in r["error"] for r in calendar_retries)
    assert any("calendar unavailable" in e for e in run["errors"])

    events = await _events(run["id"])
    assert any(e.event_type == "fallback" and e.tool == "list_calendar_slots" for e in events)

    async with session_scope() as db:
        tasks = await ops_repo.list_tasks(db, lead_id=run["lead_id"])
    assert any("Book discovery call manually" in t.title for t in tasks)

    # The CRM half of the workflow still succeeded - one dependency failing is not an outage.
    assert {u["status"] for u in run["crm_updates"]} == {"applied"}


async def test_tool_timeout_is_retried_and_the_second_attempt_succeeds():
    run = await run_with_fault("tool_timeout")
    assert run["status"] == "completed"

    timeouts = [r for r in run["retries"] if r["step"] == "research_company"]
    assert timeouts and timeouts[0]["outcome"] == "retried"
    assert "TimeoutError" in timeouts[0]["error"]
    assert not any(r["outcome"] in ("fallback", "manual") for r in timeouts)

    # The retry produced real research, not the degraded profile.
    assert run["research"]["industry"] != "unknown"
    assert run["errors"] == []

    events = await _events(run["id"])
    assert any(e.event_type == "retry" and e.tool == "research_company" for e in events)


async def test_llm_error_is_retried_and_never_reaches_the_customer():
    run = await run_with_fault("llm_error")
    assert run["status"] == "completed"

    llm_retries = [r for r in run["retries"] if r["step"] == "understand_inquiry"]
    assert llm_retries and llm_retries[0]["outcome"] == "retried"
    assert "LLMProviderError" in llm_retries[0]["error"]

    assert run["qualification"]["need"]  # the classification still produced a usable summary
    assert run["drafted_reply"]["body"]
    assert run["qualification"]["recommended_next_step"] in (
        "book_meeting",
        "send_reply",
        "nurture",
        "route_to_support",
    )
    assert run["errors"] == []

    events = await _events(run["id"])
    assert any(e.event_type == "retry" and e.tool == "llm.classify" for e in events)


async def test_bad_input_stops_the_run_and_asks_for_a_human():
    run = await run_with_fault("bad_input")
    assert run["status"] == "needs_intervention"
    assert run["retries"] == []  # nothing to retry - the input itself is wrong
    assert any(e.startswith("bad_input:") for e in run["errors"])

    steps = {s["name"]: s["status"] for s in run["steps"]}
    assert steps["lead_received"] == "completed"
    assert steps["understand_inquiry"] == "failed"
    assert steps["completed"] == "pending"
    assert run["crm_updates"] == [] and run["meeting_id"] is None

    events = await _events(run["id"])
    error_events = [e for e in events if e.event_type == "error"]
    assert error_events and "manual intervention" in error_events[0].message

    assert run["working_memory"]["current_step"] == "understand_inquiry"


@pytest.mark.parametrize("fault", FAULT_KINDS)
async def test_every_failure_mode_is_recorded_on_the_run(fault):
    run = await run_with_fault(fault)
    assert run["status"] in ("completed", "needs_intervention")
    events = await _events(run["id"])
    assert events, "a failure drill must still produce workflow events"
    # Either it retried/fell back, or it stopped for a human - never silently.
    assert run["retries"] or run["errors"] or run["status"] == "completed"
