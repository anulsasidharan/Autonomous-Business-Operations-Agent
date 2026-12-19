"""Deterministic business rules: classification and BANT-ish qualification.

TEACHING POINT: these rules are the *floor* under the LLM. They must be
predictable, so they are unit tested without any model, database or network.
"""

from __future__ import annotations

from agents import rules
from agents.state import STEP_LABELS, STEP_NAMES, initial_state, ordered_steps, to_workflow_run

ENTERPRISE = (
    "We are evaluating an analytics and integration platform for roughly 350 users. "
    "Could we set up a demo this week? Budget is approved for this quarter."
)
SMB = "We're a 12 person coffee roaster. What does Meridian Analytics Suite cost? Is there a trial?"
SUPPORT = "Our dashboards are not working since 8am - we get an error on every report. Please open a ticket."
SPAM = "Congratulations!!! Crypto giveaway with guaranteed ROI. Act now, unsubscribe below."
PARTNER = "We'd love to join your integration partner program / reseller channel. Happy to co-market."


def test_rule_classification_picks_the_dominant_label():
    assert rules.rule_classification(SPAM)[0] == "spam"
    assert rules.rule_classification(SUPPORT)[0] == "support"
    assert rules.rule_classification(PARTNER)[0] == "partnership"
    assert rules.rule_classification(ENTERPRISE)[0] == "sales_inquiry"
    assert rules.rule_classification("hello")[0] is None


def test_products_mentioned_maps_keywords_to_product_names():
    assert "Meridian Analytics Suite" in rules.products_mentioned("we need dashboards and reporting")
    assert "Meridian Integrate (iPaaS)" in rules.products_mentioned("we need an ERP connector for sync")
    assert "Meridian Managed Services" in rules.products_mentioned("we want a 24/7 support plan")
    assert rules.products_mentioned("hello there") == []


def test_estimate_seats_reads_the_number_from_free_text():
    assert rules.estimate_seats("roughly 350 users across dispatch") == 350
    assert rules.estimate_seats("we need 40 seats") == 40
    assert rules.estimate_seats("no numbers here") == 0


def _inquiry(classification: str, **extra) -> dict:
    base = {
        "classification": classification,
        "summary": "demo summary",
        "requested_action": "information",
        "urgency": "medium",
        "estimated_seats": 0,
        "sender_title": "",
    }
    base.update(extra)
    return base


def test_enterprise_lead_is_high_fit_and_books_a_meeting():
    q = rules.rule_qualification(
        _inquiry("sales_inquiry", requested_action="demo", estimated_seats=350, sender_title="VP Operations"),
        {"size_band": "201-1000", "is_existing_customer": False},
        {"fit_notes": ["logistics fit"]},
        {"opportunities": []},
    )
    assert q["fit"] == "high"
    assert q["recommended_next_step"] == "book_meeting"
    assert q["authority"] is True
    assert q["estimated_value"] == 350 * rules.SEAT_VALUE_PER_YEAR
    assert rules.is_high_value(q["estimated_value"]) is True


def test_smb_pricing_lead_is_medium_or_low_and_never_books_a_meeting():
    q = rules.rule_qualification(
        _inquiry("sales_inquiry", requested_action="pricing", estimated_seats=0),
        {"size_band": "11-50", "is_existing_customer": False},
        None,
        None,
    )
    assert q["fit"] in ("medium", "low")
    assert q["recommended_next_step"] in ("send_reply", "nurture")
    assert q["estimated_value"] is None
    assert rules.is_high_value(q["estimated_value"]) is False


def test_spam_is_forced_to_ignore_whatever_the_score_would_be():
    q = rules.rule_qualification(
        _inquiry("spam", requested_action="demo", estimated_seats=1000),
        {"size_band": "1000+", "is_existing_customer": True},
        None,
        None,
    )
    assert q["recommended_next_step"] == "ignore"
    assert q["score"] == 0.0
    assert q["fit"] == "low"
    assert q["reasons"] == ["Classified as spam"]


def test_support_email_is_routed_to_support_not_to_sales():
    q = rules.rule_qualification(
        _inquiry("support", requested_action="support", urgency="high"),
        {"size_band": "201-1000", "is_existing_customer": True},
        None,
        None,
    )
    assert q["recommended_next_step"] == "route_to_support"
    assert any("support" in r.lower() for r in q["reasons"])


def test_partnership_gets_a_reply_and_open_opportunities_add_score():
    partner = rules.rule_qualification(_inquiry("partnership"), {"size_band": "51-200"}, None, None)
    assert partner["recommended_next_step"] == "send_reply"

    without = rules.rule_qualification(
        _inquiry("sales_inquiry"), {"size_band": "51-200"}, None, {"opportunities": []}
    )
    with_open = rules.rule_qualification(
        _inquiry("sales_inquiry"),
        {"size_band": "51-200"},
        None,
        {"opportunities": [{"stage": "proposal"}]},
    )
    assert with_open["score"] > without["score"]


def test_budget_band_follows_the_high_value_threshold():
    big = rules.rule_qualification(
        _inquiry("sales_inquiry", estimated_seats=300), {"size_band": "1000+"}, None, None
    )
    assert big["budget"] == "high"
    small = rules.rule_qualification(
        _inquiry("sales_inquiry", estimated_seats=5), {"size_band": "11-50"}, None, None
    )
    assert small["budget"] == "unknown"


def test_step_names_and_labels_match_the_frontend_contract():
    """docs/FRONTEND_ASSUMPTIONS.md item 1 - the UI renders these ids and labels."""
    assert STEP_NAMES == [
        "lead_received",
        "understand_inquiry",
        "research_company",
        "knowledge_lookup",
        "crm_check",
        "qualify_lead",
        "draft_response",
        "approval",
        "crm_update",
        "create_follow_up",
        "schedule_meeting",
        "memory_update",
        "completed",
    ]
    assert STEP_LABELS["knowledge_lookup"] == "Product knowledge"
    assert STEP_LABELS["approval"] == "Human approval"
    assert STEP_LABELS["memory_update"] == "Customer remembered"


def test_initial_state_projects_onto_the_api_contract():
    state = initial_state("wf-1", {"id": "lead-1", "company_name": "Acme"}, None)
    run = to_workflow_run(state)
    assert run["id"] == "wf-1" and run["lead_id"] == "lead-1" and run["company_name"] == "Acme"
    assert run["status"] == "running" and run["approval_status"] == "not_required"
    assert run["approval_request_id"] is None
    assert run["token_usage"]["total_tokens"] == 0
    assert [s["name"] for s in run["steps"]] == STEP_NAMES
    assert all(s["status"] == "pending" for s in run["steps"])
    assert all(s["label"] for s in ordered_steps(state))
