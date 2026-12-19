"""Durability: a paused workflow survives the process that started it.

TEACHING POINT: `interrupt()` is only useful if the pause is *persisted*. The
graph is compiled with a SQLite-file checkpointer keyed by `thread_id =
workflow_run_id`. These tests build a brand-new saver + a brand-new compiled
graph over the same file - the equivalent of restarting the backend - and prove
the run continues from exactly where it stopped.
"""

from __future__ import annotations

import os

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from agents.checkpointer import make_checkpointer
from agents.graph import compile_with
from app.services import workflow_service
from tests.conftest import EMAIL_IDS


async def _pause_a_run(email_id: str) -> dict:
    state = await workflow_service.create_run_from_email(email_id, "tester@meridian.demo")
    await workflow_service.start_workflow(state)
    run = await workflow_service.get_workflow_state(state["workflow_run_id"])
    assert run["status"] == "waiting_for_approval"
    return run


async def test_checkpointer_writes_to_a_real_file(checkpoint_path):
    saver = await make_checkpointer(checkpoint_path)
    try:
        assert isinstance(saver, AsyncSqliteSaver)
        assert os.path.exists(checkpoint_path)
        assert os.path.getsize(checkpoint_path) > 0
    finally:
        await saver.conn.close()


async def test_in_memory_checkpointer_is_available_for_unit_tests():
    from langgraph.checkpoint.memory import InMemorySaver

    assert isinstance(await make_checkpointer(":memory:"), InMemorySaver)


async def test_a_paused_run_is_resumed_by_a_brand_new_graph_instance(checkpoint_path):
    run = await _pause_a_run(EMAIL_IDS["pioneer"])

    # --- simulate a backend restart: new connection, new saver, new compiled graph ---
    fresh_saver = await make_checkpointer(checkpoint_path)
    fresh_graph = compile_with(fresh_saver)
    try:
        snapshot = await fresh_graph.aget_state({"configurable": {"thread_id": run["id"]}})
        assert snapshot.next == ("approval",), "the fresh graph must see the pause"
        assert snapshot.values["lead"]["id"] == run["lead_id"]
        assert snapshot.values["drafted_reply"]["subject"]

        await workflow_service.resume_workflow(
            run["id"],
            {
                "approved": True,
                "note": "approved after a restart",
                "decided_by": "tester@meridian.demo",
                "approval_request_id": run["approval_request_id"],
                "edited_reply": {
                    "subject": "Re: Integrate for HL7 feeds",
                    "body": "Hi Grace, thanks for your note about HL7 feeds - here are the next steps.",
                },
            },
            graph=fresh_graph,
        )
    finally:
        await fresh_saver.conn.close()

    final = await workflow_service.get_workflow_state(run["id"])
    assert final["status"] == "completed"
    assert final["approval_status"] == "approved"
    assert final["drafted_reply"]["subject"] == "Re: Integrate for HL7 feeds"
    assert final["crm_updates"]
    assert final["follow_up_task_id"]
    assert final["id"] == run["id"], "the same workflow run id continued - not a new run"


async def test_resuming_a_finished_run_is_rejected():
    run = await _pause_a_run(EMAIL_IDS["partnership"])
    decision = {
        "approved": True,
        "note": "first decision",
        "decided_by": "tester@meridian.demo",
        "approval_request_id": run["approval_request_id"],
        "edited_reply": None,
    }
    await workflow_service.resume_workflow(run["id"], decision)
    with pytest.raises(ValueError, match="not waiting for approval"):
        await workflow_service.resume_workflow(run["id"], decision)
