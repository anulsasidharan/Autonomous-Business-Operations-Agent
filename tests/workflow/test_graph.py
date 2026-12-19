"""Graph shape and routing functions (no execution)."""

from __future__ import annotations

from agents.graph import GRAPH_EDGES, GRAPH_NODES, build_graph, graph_description
from agents.nodes.approval import route_after_approval
from agents.nodes.create_follow_up import route_after_follow_up
from agents.nodes.draft_response import route_after_draft
from agents.nodes.qualify_lead import route_after_qualify
from agents.nodes.understand_inquiry import _bad_input_reason, route_after_understand
from agents.state import STEP_NAMES, step_record


def test_graph_compiles_with_exactly_the_contract_nodes():
    compiled = build_graph().compile()
    node_ids = set(compiled.get_graph().nodes) - {"__start__", "__end__"}
    assert node_ids == set(STEP_NAMES)
    assert [n for n, _ in GRAPH_NODES] == STEP_NAMES


def test_graph_description_is_what_the_agents_page_renders():
    desc = graph_description()
    assert [n["id"] for n in desc["nodes"]] == STEP_NAMES
    assert all(n["label"] for n in desc["nodes"])
    assert len(desc["edges"]) == len(GRAPH_EDGES) == 17
    ids = set(STEP_NAMES)
    for edge in desc["edges"]:
        assert edge["source"] in ids and edge["target"] in ids


def test_route_after_understand():
    assert route_after_understand({"status": "needs_intervention"}) == "end"
    assert route_after_understand({"inquiry": {"classification": "spam"}}) == "qualify_lead"
    assert route_after_understand({"inquiry": {"classification": "sales_inquiry"}}) == "research_company"


def test_route_after_qualify_skips_the_reply_for_ignored_leads():
    assert route_after_qualify({"qualification": {"recommended_next_step": "ignore"}}) == "memory_update"
    for step in ("send_reply", "book_meeting", "nurture", "route_to_support"):
        assert route_after_qualify({"qualification": {"recommended_next_step": step}}) == "draft_response"


def test_route_after_draft_pauses_only_when_approval_is_pending():
    assert route_after_draft({"approval_status": "pending"}) == "approval"
    assert route_after_draft({"approval_status": "not_required"}) == "crm_update"


def test_route_after_approval():
    assert route_after_approval({"approval_status": "approved"}) == "crm_update"
    assert route_after_approval({"approval_status": "rejected"}) == "memory_update"


def test_route_after_follow_up_books_a_meeting_only_when_recommended():
    assert (
        route_after_follow_up({"qualification": {"recommended_next_step": "book_meeting"}})
        == "schedule_meeting"
    )
    assert (
        route_after_follow_up({"qualification": {"recommended_next_step": "send_reply"}}) == "memory_update"
    )
    assert route_after_follow_up({}) == "memory_update"


def test_bad_input_detection():
    assert _bad_input_reason(None) == "No email attached to the lead"
    assert "too short" in _bad_input_reason({"body": "hi", "from_email": "a@b.c"})
    assert "malformed" in _bad_input_reason({"body": "x" * 50, "from_email": "not-an-email"})
    assert "20k character limit" in _bad_input_reason({"body": "x" * 20001, "from_email": "a@b.c"})
    assert _bad_input_reason({"body": "A genuine enquiry about pricing.", "from_email": "a@b.c"}) is None


def test_step_record_carries_the_label_and_agent_for_the_ui():
    record = step_record("crm_check", "completed", summary="2 opportunities")
    assert record["label"] == "CRM check"
    assert record["agent"] == "crm_agent"
    assert record["status"] == "completed"
    assert record["summary"] == "2 opportunities"
    assert step_record("approval", "waiting")["agent"] is None
