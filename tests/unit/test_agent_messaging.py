"""Structured agent-to-agent messages: schema, dispatch, persistence, compaction."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from agents import messaging
from agents.schemas import AgentMessage
from app.core.database import session_scope
from app.repositories import workflow as repo


def test_agent_message_schema_matches_the_documented_shape():
    msg = AgentMessage(
        from_agent="research_agent",
        to_agent="crm_agent",
        task="check_existing_relationship",
        context={"company": "Acme"},
    )
    assert msg.result is None
    dumped = msg.model_dump()
    assert set(dumped) == {"from_agent", "to_agent", "task", "context", "result"}
    assert dumped["context"] == {"company": "Acme"}


def test_agent_message_requires_sender_receiver_and_task():
    with pytest.raises(ValidationError):
        AgentMessage(from_agent="a", to_agent="b")  # type: ignore[call-arg]


def test_compact_truncates_long_results_so_the_ui_stays_fast():
    compacted = messaging._compact(
        {
            "items": list(range(50)),
            "text": "x" * 2000,
            "nested": {"key": "y" * 500, "n": 1},
            "flag": True,
        }
    )
    assert compacted["items"] == list(range(5))
    assert len(compacted["text"]) == 500
    assert len(compacted["nested"]["key"]) == 200
    assert compacted["flag"] is True


async def _run_with_message(handler, task: str = "check_existing_relationship") -> tuple[str, dict]:
    workflow_run_id = str(uuid.uuid4())
    message = await messaging.send(
        workflow_run_id=workflow_run_id,
        from_agent="research_agent",
        to_agent="crm_agent",
        task=task,
        context={"company": "Acme Logistics"},
        handler=handler,
    )
    return workflow_run_id, message


async def test_send_dispatches_records_and_returns_the_typed_result():
    async def handler(context):
        assert context == {"company": "Acme Logistics"}
        return {"ok": True, "existing_relationship": False, "opportunities": 0}

    workflow_run_id, message = await _run_with_message(handler)
    assert message["from_agent"] == "research_agent"
    assert message["to_agent"] == "crm_agent"
    assert message["task"] == "check_existing_relationship"
    assert message["result"]["ok"] is True
    assert message["id"] and message["created_at"]

    async with session_scope() as db:
        rows = await repo.list_agent_messages(db, workflow_run_id)
    assert len(rows) == 1
    assert rows[0].to_agent == "crm_agent"
    assert rows[0].result["existing_relationship"] is False


async def test_a_failing_handler_records_the_error_and_re_raises():
    async def handler(_context):
        raise ConnectionError("CRM API unreachable (HTTP 503)")

    workflow_run_id = str(uuid.uuid4())
    with pytest.raises(ConnectionError):
        await messaging.send(
            workflow_run_id=workflow_run_id,
            from_agent="research_agent",
            to_agent="crm_agent",
            task="check_existing_relationship",
            context={},
            handler=handler,
        )
    async with session_scope() as db:
        rows = await repo.list_agent_messages(db, workflow_run_id)
    assert len(rows) == 1
    assert rows[0].result["ok"] is False
    assert "ConnectionError" in rows[0].result["error"]
