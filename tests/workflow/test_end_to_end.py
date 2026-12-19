"""Full workflow runs against the real graph (offline).

TEACHING POINT: these are the tests that prove the *product* works - an
enterprise inquiry pauses for a human, a small deal completes, spam is dropped,
a misrouted support email never becomes a sales call.
"""

from __future__ import annotations

from sqlalchemy import select

from app.core.database import session_scope
from app.models import ApprovalRequest, CustomerMemory, EpisodicMemory, Meeting, Task
from app.repositories import crm as crm_repo
from app.repositories import workflow as repo
from app.services import workflow_service
from tests.conftest import EMAIL_IDS


async def run_from_email(email_id: str) -> dict:
    state = await workflow_service.create_run_from_email(email_id, "tester@meridian.demo")
    await workflow_service.start_workflow(state)
    return await workflow_service.get_workflow_state(state["workflow_run_id"])


async def approve(run: dict, approved: bool = True, edited_reply: dict | None = None) -> dict:
    await workflow_service.resume_workflow(
        run["id"],
        {
            "approved": approved,
            "note": "test decision",
            "decided_by": "tester@meridian.demo",
            "approval_request_id": run["approval_request_id"],
            "edited_reply": edited_reply,
        },
    )
    return await workflow_service.get_workflow_state(run["id"])


# --------------------------------------------------------------------------- #
# Enterprise inquiry: pause -> approve -> CRM update, follow-up, meeting, memory
# --------------------------------------------------------------------------- #
async def test_enterprise_inquiry_pauses_at_the_approval_gate():
    run = await run_from_email(EMAIL_IDS["enterprise"])

    assert run["status"] == "waiting_for_approval"
    assert run["approval_status"] == "pending"
    assert run["approval_request_id"]
    assert run["current_step"] == "approval"

    steps = {s["name"]: s["status"] for s in run["steps"]}
    assert steps["approval"] == "waiting"
    for name in (
        "lead_received",
        "understand_inquiry",
        "research_company",
        "knowledge_lookup",
        "crm_check",
        "qualify_lead",
        "draft_response",
    ):
        assert steps[name] == "completed", name
    for name in ("crm_update", "create_follow_up", "schedule_meeting", "memory_update", "completed"):
        assert steps[name] == "pending", name

    assert run["qualification"]["fit"] == "high"
    assert run["qualification"]["recommended_next_step"] == "book_meeting"
    assert run["research"]["company_name"] == "Acme Logistics"
    assert run["knowledge_evidence"]
    assert run["drafted_reply"]["requires_approval"] is True
    assert run["crm_updates"] == [] and run["meeting_id"] is None

    # The approval row the frontend renders.
    async with session_scope() as db:
        approval = await repo.get_approval(db, run["approval_request_id"])
        assert approval.status == "pending"
        assert approval.workflow_run_id == run["id"]
        assert approval.action_type == "high_value_lead"
        assert approval.risk_level == "high"
        assert approval.payload["draft_reply"]["subject"]
        assert "send_email" in approval.payload["actions"]

    # Agent-to-agent messages were recorded for the UI.
    assert {(m["from_agent"], m["to_agent"]) for m in run["agent_messages"]} >= {
        ("supervisor", "research_agent"),
        ("supervisor", "knowledge_agent"),
        ("research_agent", "crm_agent"),
        ("supervisor", "email_agent"),
    }

    # ...and the approval_requested event.
    async with session_scope() as db:
        events = await repo.list_events(db, run["id"])
    assert "approval_requested" in {e.event_type for e in events}


async def test_enterprise_inquiry_completes_after_a_human_approves():
    run = await run_from_email(EMAIL_IDS["enterprise"])
    assert run["status"] == "waiting_for_approval"
    final = await approve(
        run, edited_reply={"subject": "Re: your Meridian evaluation", "body": "Hi Priya, ..."}
    )

    assert final["status"] == "completed"
    assert final["approval_status"] == "approved"
    assert all(s["status"] in ("completed", "skipped") for s in final["steps"])

    # The human's edit is what got sent.
    assert final["drafted_reply"]["subject"] == "Re: your Meridian evaluation"

    # CRM updated, follow-up task created, meeting booked, memory written.
    assert [u["status"] for u in final["crm_updates"]] == ["applied", "applied"]
    assert final["follow_up_task_id"]
    assert final["meeting_id"]
    assert final["errors"] == []
    assert final["token_usage"]["total_tokens"] > 0
    assert final["duration_ms"] and final["finished_at"]

    async with session_scope() as db:
        task = await db.get(Task, final["follow_up_task_id"])
        meeting = await db.get(Meeting, final["meeting_id"])
        approval = await repo.get_approval(db, run["approval_request_id"])
        lead = await crm_repo.get_lead(db, final["lead_id"])
        episodes = (
            (await db.execute(select(EpisodicMemory).where(EpisodicMemory.workflow_run_id == final["id"])))
            .scalars()
            .all()
        )
        facts = (
            (await db.execute(select(CustomerMemory).where(CustomerMemory.company_id == lead.company_id)))
            .scalars()
            .all()
        )
    assert task and task.created_by == "agent" and task.status == "open"
    assert meeting and meeting.provider == "mock"
    assert approval.status == "pending"  # the API decides approvals; the graph only consumes the decision
    assert lead.status == "meeting_booked"
    assert lead.score == final["qualification"]["score"]
    assert episodes, "the workflow must write an episodic memory"
    assert facts, "the workflow must write long-term customer facts"


async def test_rejecting_the_plan_stops_the_actions():
    run = await run_from_email(EMAIL_IDS["enterprise"])
    final = await approve(run, approved=False)

    assert final["status"] == "completed"
    assert final["approval_status"] == "rejected"
    assert final["crm_updates"] == []
    assert final["follow_up_task_id"] is None
    assert final["meeting_id"] is None
    steps = {s["name"]: s["status"] for s in final["steps"]}
    assert steps["crm_update"] == "skipped"
    assert steps["schedule_meeting"] == "skipped"
    assert steps["memory_update"] == "completed"

    async with session_scope() as db:
        lead = await crm_repo.get_lead(db, final["lead_id"])
    assert lead.status == "disqualified"


# --------------------------------------------------------------------------- #
# SMB pricing enquiry
# --------------------------------------------------------------------------- #
async def test_smb_pricing_enquiry_completes_with_a_reply_and_a_follow_up():
    run = await run_from_email(EMAIL_IDS["smb"])
    assert run["status"] == "waiting_for_approval"
    assert run["qualification"]["recommended_next_step"] == "send_reply"
    assert run["qualification"]["fit"] in ("medium", "low")

    final = await approve(run)
    assert final["status"] == "completed"
    assert final["follow_up_task_id"]
    assert final["meeting_id"] is None  # no meeting for a small pricing question
    assert {s["name"]: s["status"] for s in final["steps"]}["schedule_meeting"] == "skipped"
    assert [u["status"] for u in final["crm_updates"]] == ["applied", "applied"]


# --------------------------------------------------------------------------- #
# Spam
# --------------------------------------------------------------------------- #
async def test_spam_ends_early_without_touching_the_crm():
    run = await run_from_email(EMAIL_IDS["spam"])
    assert run["status"] == "completed"
    assert run["approval_status"] == "not_required"
    assert run["approval_request_id"] is None
    assert run["qualification"]["recommended_next_step"] == "ignore"
    assert run["drafted_reply"] is None
    assert run["crm_updates"] == []
    assert run["meeting_id"] is None

    steps = {s["name"]: s["status"] for s in run["steps"]}
    for skipped in ("research_company", "knowledge_lookup", "crm_check", "draft_response", "approval"):
        assert steps[skipped] == "skipped", skipped
    assert steps["memory_update"] == "completed" and steps["completed"] == "completed"

    async with session_scope() as db:
        pending = await repo.list_approvals(db, "pending")
    assert all(a.workflow_run_id != run["id"] for a in pending)


# --------------------------------------------------------------------------- #
# Misrouted support email
# --------------------------------------------------------------------------- #
async def test_misrouted_support_email_is_routed_to_support():
    run = await run_from_email(EMAIL_IDS["support"])
    assert run["qualification"]["recommended_next_step"] == "route_to_support"
    assert any("support" in r.lower() for r in run["qualification"]["reasons"])

    final = await approve(run)
    assert final["status"] == "completed"
    assert final["meeting_id"] is None  # never booked a sales call for a support ticket
    assert final["follow_up_task_id"]

    async with session_scope() as db:
        lead = await crm_repo.get_lead(db, final["lead_id"])
        task = await db.get(Task, final["follow_up_task_id"])
    assert lead.status == "disqualified"  # not a sales lead
    assert "support" in task.title.lower()


# --------------------------------------------------------------------------- #
# Lifecycle: cancel + restart
# --------------------------------------------------------------------------- #
async def test_cancelling_a_paused_run_also_rejects_its_approval():
    run = await run_from_email(EMAIL_IDS["partnership"])
    assert run["status"] == "waiting_for_approval"
    cancelled = await workflow_service.cancel_workflow(run["id"], "tester@meridian.demo")
    assert cancelled["status"] == "cancelled"
    assert any("cancelled by" in e for e in cancelled["errors"])

    async with session_scope() as db:
        approval = await repo.get_approval(db, run["approval_request_id"])
        rows = (
            (await db.execute(select(ApprovalRequest).where(ApprovalRequest.workflow_run_id == run["id"])))
            .scalars()
            .all()
        )
    assert approval.status == "rejected"
    assert len(rows) == 1


async def test_a_needs_intervention_run_can_be_restarted_with_the_fault_cleared():
    # A lead whose email is fine; `bad_input` corrupts the input on purpose.
    seed = await workflow_service.create_run_from_email(EMAIL_IDS["pioneer"], "tester@meridian.demo")
    state = await workflow_service.create_run_for_lead(
        seed["lead"]["id"], "tester@meridian.demo", injected_fault="bad_input"
    )
    await workflow_service.start_workflow(state)
    broken = await workflow_service.get_workflow_state(state["workflow_run_id"])
    assert broken["status"] == "needs_intervention"

    restarted = await workflow_service.restart_workflow(broken["id"], "tester@meridian.demo")
    assert restarted["workflow_run_id"] != broken["id"]
    assert restarted["injected_fault"] is None
    await workflow_service.start_workflow(restarted)
    fixed = await workflow_service.get_workflow_state(restarted["workflow_run_id"])
    assert fixed["status"] in ("waiting_for_approval", "completed")
    assert not any("bad_input" in e for e in fixed["errors"])
