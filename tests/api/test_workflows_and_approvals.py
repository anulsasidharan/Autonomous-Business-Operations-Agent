"""Workflow runs, events, agent messages, resume/cancel, failure simulation and approvals."""

from __future__ import annotations

import pytest

from tests.conftest import LEAD_IDS

RUN_SUMMARY_FIELDS = {
    "id",
    "lead_id",
    "company_name",
    "status",
    "current_step",
    "started_at",
    "updated_at",
    "finished_at",
    "duration_ms",
}
RUN_FIELDS = RUN_SUMMARY_FIELDS | {
    "steps",
    "working_memory",
    "qualification",
    "research",
    "crm_snapshot",
    "knowledge_evidence",
    "drafted_reply",
    "approval_request_id",
    "approval_status",
    "crm_updates",
    "follow_up_task_id",
    "meeting_id",
    "agent_messages",
    "retries",
    "errors",
    "token_usage",
}


async def start_run(client, headers, template: str = "enterprise_inquiry") -> str:
    created = await client.post("/api/v1/inbox/simulate", headers=headers, json={"template": template})
    email_id = created.json()["id"]
    started = await client.post(f"/api/v1/inbox/{email_id}/process", headers=headers)
    assert started.status_code == 202
    return started.json()["workflow_run_id"]


async def test_workflow_list_is_paged_and_filterable(client, operator_headers):
    await start_run(client, operator_headers, "spam")
    r = await client.get("/api/v1/workflows?page_size=5", headers=operator_headers)
    assert r.status_code == 200
    page = r.json()
    assert page["total"] >= 1
    assert RUN_SUMMARY_FIELDS <= set(page["items"][0])

    completed = await client.get("/api/v1/workflows?status=completed", headers=operator_headers)
    assert all(i["status"] == "completed" for i in completed.json()["items"])


async def test_workflow_detail_matches_the_contract(client, operator_headers):
    run_id = await start_run(client, operator_headers)
    r = await client.get(f"/api/v1/workflows/{run_id}", headers=operator_headers)
    assert r.status_code == 200
    run = r.json()
    assert RUN_FIELDS <= set(run)
    assert run["status"] == "waiting_for_approval"
    assert run["approval_status"] == "pending"
    assert run["approval_request_id"]
    assert len(run["steps"]) == 13
    assert run["steps"][0]["label"] == "Lead received"
    assert run["working_memory"]["current_step"] == "approval"
    assert run["qualification"]["fit"] == "high"
    assert run["knowledge_evidence"]
    assert run["token_usage"]["total_tokens"] > 0


async def test_workflow_not_found(client, operator_headers):
    r = await client.get("/api/v1/workflows/does-not-exist", headers=operator_headers)
    assert r.status_code == 404


async def test_events_and_agent_messages_are_exposed(client, operator_headers):
    run_id = await start_run(client, operator_headers)

    events = await client.get(f"/api/v1/workflows/{run_id}/events", headers=operator_headers)
    assert events.status_code == 200
    kinds = {e["event_type"] for e in events.json()}
    assert {"step_started", "step_completed", "tool_called", "llm_called", "approval_requested"} <= kinds
    first = events.json()[0]
    assert {"id", "workflow_run_id", "event_type", "step", "message", "payload", "created_at"} <= set(first)

    messages = await client.get(f"/api/v1/workflows/{run_id}/messages", headers=operator_headers)
    assert messages.status_code == 200
    rows = messages.json()
    assert rows
    assert {"id", "workflow_run_id", "from_agent", "to_agent", "task", "context", "result"} <= set(rows[0])
    assert {m["to_agent"] for m in rows} >= {"research_agent", "knowledge_agent", "crm_agent", "email_agent"}


async def test_approve_returns_approval_and_workflow_and_finishes_the_run(client, operator_headers):
    run_id = await start_run(client, operator_headers)
    run = (await client.get(f"/api/v1/workflows/{run_id}", headers=operator_headers)).json()
    approval_id = run["approval_request_id"]

    pending = await client.get("/api/v1/approvals?status=pending", headers=operator_headers)
    assert approval_id in [a["id"] for a in pending.json()]

    r = await client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=operator_headers,
        json={
            "note": "looks good",
            "edited_reply": {"subject": "Re: your evaluation", "body": "Hi Priya, happy to help."},
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"approval", "workflow"}

    approval = body["approval"]
    assert approval["status"] == "approved"
    assert approval["decided_by"] and approval["decided_at"]
    assert approval["decision_note"] == "looks good"
    assert approval["payload"]["edited_reply"]["subject"] == "Re: your evaluation"

    workflow = body["workflow"]
    assert workflow["id"] == run_id
    assert workflow["status"] == "completed"
    assert workflow["approval_status"] == "approved"
    assert workflow["drafted_reply"]["subject"] == "Re: your evaluation"
    assert [u["status"] for u in workflow["crm_updates"]] == ["applied", "applied"]
    assert workflow["follow_up_task_id"] and workflow["meeting_id"]

    audit = await client.get("/api/v1/audit?action=approval.approved", headers=operator_headers)
    assert any(a["resource_id"] == approval_id for a in audit.json()["items"])


async def test_reject_returns_approval_and_workflow(client, operator_headers):
    run_id = await start_run(client, operator_headers)
    run = (await client.get(f"/api/v1/workflows/{run_id}", headers=operator_headers)).json()
    approval_id = run["approval_request_id"]

    r = await client.post(
        f"/api/v1/approvals/{approval_id}/reject",
        headers=operator_headers,
        json={"note": "not a real lead"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["approval"]["status"] == "rejected"
    assert body["approval"]["decision_note"] == "not a real lead"
    assert body["workflow"]["status"] == "completed"
    assert body["workflow"]["approval_status"] == "rejected"
    assert body["workflow"]["crm_updates"] == []
    assert body["workflow"]["meeting_id"] is None


async def test_deciding_twice_is_a_conflict(client, operator_headers):
    run_id = await start_run(client, operator_headers, "partnership")
    approval_id = (await client.get(f"/api/v1/workflows/{run_id}", headers=operator_headers)).json()[
        "approval_request_id"
    ]

    first = await client.post(f"/api/v1/approvals/{approval_id}/approve", headers=operator_headers, json={})
    assert first.status_code == 200
    second = await client.post(f"/api/v1/approvals/{approval_id}/approve", headers=operator_headers, json={})
    assert second.status_code == 409
    assert "already approved" in second.json()["detail"]


async def test_approval_endpoints_validate_input(client, operator_headers, viewer_headers):
    missing = await client.get("/api/v1/approvals/does-not-exist", headers=operator_headers)
    assert missing.status_code == 404
    unknown = await client.post("/api/v1/approvals/does-not-exist/approve", headers=operator_headers, json={})
    assert unknown.status_code == 404
    forbidden = await client.post("/api/v1/approvals/does-not-exist/approve", headers=viewer_headers, json={})
    assert forbidden.status_code == 403


async def test_cancel_stops_a_paused_run(client, operator_headers):
    run_id = await start_run(client, operator_headers, "smb_pricing")
    r = await client.post(f"/api/v1/workflows/{run_id}/cancel", headers=operator_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"

    missing = await client.post("/api/v1/workflows/nope/cancel", headers=operator_headers)
    assert missing.status_code == 404


async def test_resume_only_accepts_a_stuck_run(client, operator_headers):
    run_id = await start_run(client, operator_headers, "support_misrouted")
    running = await client.post(f"/api/v1/workflows/{run_id}/resume", headers=operator_headers)
    assert running.status_code == 409
    assert "only failed / needs_intervention" in running.json()["detail"]


@pytest.mark.parametrize(
    "failure", ["crm_unavailable", "calendar_failure", "tool_timeout", "llm_error", "bad_input"]
)
async def test_simulate_failure_starts_a_run_with_that_fault(client, operator_headers, failure):
    r = await client.post(
        "/api/v1/workflows/simulate-failure",
        headers=operator_headers,
        json={"lead_id": LEAD_IDS["acme"], "failure": failure},
    )
    assert r.status_code == 202
    body = r.json()
    assert body["workflow_run_id"] and body["failure"] == failure

    run_id = body["workflow_run_id"]
    run = (await client.get(f"/api/v1/workflows/{run_id}", headers=operator_headers)).json()
    assert run["status"] in ("waiting_for_approval", "completed", "needs_intervention")

    if failure == "bad_input":
        assert run["status"] == "needs_intervention"
        assert any(e.startswith("bad_input:") for e in run["errors"])
        assert run["retries"] == []  # nothing to retry - a human must fix the input
        return

    # The calendar only runs *after* the human says yes, so drive the run to the end.
    if run["status"] == "waiting_for_approval":
        approved = await client.post(
            f"/api/v1/approvals/{run['approval_request_id']}/approve",
            headers=operator_headers,
            json={"note": "approved during a failure drill"},
        )
        assert approved.status_code == 200
        run = approved.json()["workflow"]

    assert run["retries"], f"{failure} should have produced a retry record"
    assert {r["outcome"] for r in run["retries"]} <= {"retried", "fallback", "manual"}
    assert all(r["error"] for r in run["retries"])

    events = (await client.get(f"/api/v1/workflows/{run_id}/events", headers=operator_headers)).json()
    assert "retry" in {e["event_type"] for e in events}


async def test_a_stuck_run_can_be_resumed_and_the_fault_is_cleared(client, operator_headers):
    started = await client.post(
        "/api/v1/workflows/simulate-failure",
        headers=operator_headers,
        json={"lead_id": LEAD_IDS["acme"], "failure": "bad_input"},
    )
    broken_id = started.json()["workflow_run_id"]
    assert (await client.get(f"/api/v1/workflows/{broken_id}", headers=operator_headers)).json()[
        "status"
    ] == "needs_intervention"

    r = await client.post(f"/api/v1/workflows/{broken_id}/resume", headers=operator_headers)
    assert r.status_code == 202
    restarted = r.json()
    assert restarted["id"] != broken_id  # manual intervention starts a clean run
    assert restarted["status"] in ("running", "waiting_for_approval", "completed")


async def test_simulate_failure_validates_its_input(client, operator_headers):
    bad_mode = await client.post(
        "/api/v1/workflows/simulate-failure",
        headers=operator_headers,
        json={"lead_id": LEAD_IDS["acme"], "failure": "meteor_strike"},
    )
    assert bad_mode.status_code == 422
    bad_lead = await client.post(
        "/api/v1/workflows/simulate-failure",
        headers=operator_headers,
        json={"lead_id": "nope", "failure": "llm_error"},
    )
    assert bad_lead.status_code == 404
