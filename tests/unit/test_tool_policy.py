"""Tool permissioning: read-only tools run, consequential tools need a human first."""

from __future__ import annotations

from app.tools import TOOL_POLICIES, needs_approval, registry
from app.tools.ops_tools import READ_ONLY_TOOLS

APPROVAL_REQUIRED = {"send_email", "update_crm_record", "create_meeting"}


def test_every_registered_tool_has_a_policy():
    assert set(registry.names()) == set(TOOL_POLICIES)
    assert len(registry.names()) == 12


def test_consequential_tools_require_approval_and_read_only_tools_do_not():
    for name in APPROVAL_REQUIRED:
        required, reason = needs_approval(name, {})
        assert required is True, name
        assert "approval" in reason
        assert TOOL_POLICIES[name].external_side_effect is True
    for tool in READ_ONLY_TOOLS:
        required, _ = needs_approval(tool.name, {})
        assert required is False, tool.name
        assert TOOL_POLICIES[tool.name].external_side_effect is False


def test_unknown_tools_are_never_auto_executed():
    required, reason = needs_approval("drop_database", {})
    assert required is True
    assert "unknown tool" in reason


def test_describe_exposes_name_description_and_gate():
    described = {t["name"]: t for t in registry.describe()}
    assert described["send_email"]["requires_approval"] is True
    assert described["search_knowledge"]["requires_approval"] is False
    assert all(t["description"] for t in described.values())


async def test_gated_tool_returns_approval_required_instead_of_running():
    result = await registry.execute("send_email", {"to": "x@example.com", "subject": "hi", "body": "hello"})
    assert result.ok is False
    assert result.approval_required is True
    assert result.output["status"] == "approval_required"
    assert result.output["tool"] == "send_email"
    assert result.output["arguments"]["to"] == "x@example.com"


async def test_gated_tool_runs_once_approved():
    result = await registry.execute(
        "send_email",
        {"to": "priya.nair@acmelogistics.com", "subject": "Re: pricing", "body": "Hello Priya"},
        approved=True,
    )
    assert result.ok is True
    assert result.approval_required is False
    assert result.output["status"] == "queued_demo"
    assert result.duration_ms >= 0


async def test_unknown_tool_execution_fails_safely():
    # Without approval the policy blocks it before it could ever run...
    blocked = await registry.execute("drop_database", {})
    assert blocked.ok is False and blocked.approval_required is True
    # ...and even "approved" it simply does not exist.
    result = await registry.execute("drop_database", {}, approved=True)
    assert result.ok is False
    assert result.error == "unknown tool drop_database"


async def test_read_only_tool_executes_and_reports_duration():
    result = await registry.execute("search_knowledge", {"query": "pricing plans", "top_k": 2})
    assert result.ok is True
    assert len(result.output["results"]) <= 2
    assert result.to_dict()["tool"] == "search_knowledge"


async def test_tool_errors_are_captured_not_raised():
    result = await registry.execute("get_crm_history", {"company_id": "does-not-exist"})
    assert result.ok is True  # empty history, not an exception
    assert result.output["company"] is None
