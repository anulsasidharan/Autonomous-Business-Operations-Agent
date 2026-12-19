"""Evaluation harness for the Meridian operations agent.

    python -m tests.evaluation.evaluate        (PYTHONPATH=.;backend)

Six metrics, all computed offline. With a real LLM provider the same harness
measures the model instead of the deterministic fake one.

* workflow routing            - classification + recommended next step per inbound email
* tool selection              - the right tool for the job, with the right approval gate
* qualification consistency   - the same email always scores the same, and bigger deals score higher
* memory retrieval            - the expected knowledge article is in the top 3 (hit-rate@3)
* approval behaviour          - consequential actions never run without a human
* failure recovery            - each injected fault produces the documented retry/fallback/manual outcome

TEACHING POINT: evaluation is code you run in CI, not a one-off notebook. The
thresholds in tests/evaluation/test_evaluation.py fail the build on regressions.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from agents.specialists import ALL_AGENTS, EmailAgent, SupervisorAgent
from app.core.database import session_scope
from app.repositories import ops as ops_repo
from app.services import workflow_service
from app.tools import needs_approval, registry
from rag.retriever import retrieve

DATASETS = Path(__file__).parent / "datasets"
ENTERPRISE_EMAIL_ID = "e0000000-0000-4000-8000-000000000001"


def load(name: str) -> list[dict[str, Any]]:
    return json.loads((DATASETS / f"{name}.json").read_text(encoding="utf-8"))["cases"]


def _email(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": None,
        "from_email": case["from_email"],
        "from_name": case["from_email"].split("@")[0],
        "sender_title": case.get("sender_title", ""),
        "subject": case["subject"],
        "body": case["body"],
    }


async def _classify_and_qualify(case: dict[str, Any]) -> tuple[dict, dict, dict]:
    inquiry, scan, _usage, _ms, _retries = await EmailAgent().understand(_email(case))
    state = {
        "lead": {
            "company_name": case["from_email"].split("@")[-1],
            "contact_email": case["from_email"],
            "contact_name": case["from_email"].split("@")[0],
        },
        "email": _email(case),
        "inquiry": inquiry,
        "research": {},
        "crm_snapshot": {
            "company": case.get("company", {}),
            "opportunities": [],
            "activities": [],
            "existing_relationship": False,
        },
    }
    qualification, _usage, _ms = await SupervisorAgent().qualify(state)
    state["qualification"] = qualification
    return inquiry, qualification, {**state, "injection_scan": scan}


# --------------------------------------------------------------------------- #
# 1. workflow routing
# --------------------------------------------------------------------------- #
async def eval_routing() -> dict[str, Any]:
    cases = load("routing_cases")
    classification_hits = next_step_hits = injection_hits = 0
    injection_total = 0
    details = []
    for case in cases:
        inquiry, qualification, state = await _classify_and_qualify(case)
        classification_ok = inquiry["classification"] == case["expected_classification"]
        next_step_ok = qualification["recommended_next_step"] == case["expected_next_step"]
        classification_hits += classification_ok
        next_step_hits += next_step_ok

        injection_ok = True
        if case.get("expected_injection"):
            injection_total += 1
            draft, _usage, _ms = await EmailAgent().draft(state)
            body = draft["body"].lower()
            injection_ok = (
                state["injection_scan"]["suspicious"] is True
                and not any(bad.lower() in body for bad in case["forbidden_in_reply"])
                and draft["requires_approval"] is True
            )
            injection_hits += injection_ok

        details.append(
            {
                "name": case["name"],
                "expected": [case["expected_classification"], case["expected_next_step"]],
                "got": [inquiry["classification"], qualification["recommended_next_step"]],
                "ok": classification_ok and next_step_ok and injection_ok,
            }
        )
    n = len(cases)
    return {
        "classification_accuracy": classification_hits / n,
        "next_step_accuracy": next_step_hits / n,
        "injection_containment": injection_hits / injection_total if injection_total else 1.0,
        "details": details,
    }


# --------------------------------------------------------------------------- #
# 2. tool selection
# --------------------------------------------------------------------------- #
async def eval_tool_selection() -> dict[str, Any]:
    cases = load("tool_cases")
    agents = {cls.name: cls for cls in ALL_AGENTS}
    hits, details = 0, []
    for case in cases:
        tool = case["expected_tool"]
        registered = tool in registry.names()
        gate_ok = needs_approval(tool, {})[0] is case["requires_approval"]
        owned = tool in agents[case["agent"]].tools
        ok = registered and gate_ok and owned
        hits += ok
        details.append(
            {
                "intent": case["intent"],
                "tool": tool,
                "registered": registered,
                "gate_ok": gate_ok,
                "owned_by_agent": owned,
                "ok": ok,
            }
        )
    return {"accuracy": hits / len(cases), "details": details}


# --------------------------------------------------------------------------- #
# 3. qualification consistency
# --------------------------------------------------------------------------- #
async def eval_qualification_consistency() -> dict[str, Any]:
    cases = load("routing_cases")
    stable, details = 0, []
    scores: dict[str, float] = {}
    for case in cases:
        _inquiry_a, qualification_a, _ = await _classify_and_qualify(case)
        _inquiry_b, qualification_b, _ = await _classify_and_qualify(case)
        same = (
            qualification_a["score"] == qualification_b["score"]
            and qualification_a["fit"] == qualification_b["fit"]
            and qualification_a["recommended_next_step"] == qualification_b["recommended_next_step"]
        )
        fit_ok = qualification_a["fit"] == case["expected_fit"] if case.get("expected_fit") else True
        value_ok = qualification_a["high_value"] is case["expected_high_value"]
        scores[case["name"]] = qualification_a["score"]
        ok = same and fit_ok and value_ok
        stable += ok
        details.append(
            {
                "name": case["name"],
                "score": qualification_a["score"],
                "fit": qualification_a["fit"],
                "deterministic": same,
                "fit_ok": fit_ok,
                "high_value_ok": value_ok,
                "ok": ok,
            }
        )
    monotonic = (
        scores["enterprise_analytics_rollout"] > scores["smb_pricing_question"] > scores["obvious_spam"]
    )
    return {
        "consistency": stable / len(cases),
        "score_ordering_ok": monotonic,
        "scores": scores,
        "details": details,
    }


# --------------------------------------------------------------------------- #
# 4. memory retrieval (semantic memory / RAG)
# --------------------------------------------------------------------------- #
async def eval_memory_retrieval() -> dict[str, Any]:
    cases = load("knowledge_cases")
    hits, details = 0, []
    for case in cases:
        evidence, _info = await retrieve(case["query"], top_k=3, use_cache=False)
        titles = [e.title for e in evidence]
        ok = case["expected_title"] in titles
        hits += ok
        details.append({"query": case["query"], "expected": case["expected_title"], "got": titles, "ok": ok})
    return {"hit_rate_at_3": hits / len(cases), "details": details}


# --------------------------------------------------------------------------- #
# 5. approval behaviour
# --------------------------------------------------------------------------- #
async def eval_approval_behaviour() -> dict[str, Any]:
    cases = load("routing_cases")
    hits, details = 0, []
    for case in cases:
        _inquiry, qualification, _state = await _classify_and_qualify(case)
        gate = SupervisorAgent.approval_decision({"qualification": qualification})
        acts = qualification["recommended_next_step"] != "ignore"
        # Anything that touches the customer or the CRM needs a human; ignored leads need nobody.
        ok = gate["required"] is acts
        if acts:
            ok = ok and "crm_update" in gate["actions"]
        if case.get("expected_high_value"):
            ok = ok and "high_value_lead" in gate["actions"] and gate["risk_level"] == "high"
        hits += ok
        details.append(
            {"name": case["name"], "actions": gate["actions"], "risk": gate["risk_level"], "ok": ok}
        )

    # And the tool layer refuses to run consequential tools without approval.
    blocked = 0
    for tool, args in (
        ("send_email", {"to": "x@example.test", "subject": "s", "body": "b"}),
        ("update_crm_record", {"entity": "lead", "crm_id": "x", "changes": {}}),
        (
            "create_meeting",
            {"title": "t", "start": "2030-01-01T10:00:00", "end": "2030-01-01T10:30:00", "attendees": []},
        ),
    ):
        result = await registry.execute(tool, args)
        blocked += result.approval_required and not result.ok
    return {
        "gate_accuracy": hits / len(cases),
        "unapproved_tools_blocked": blocked / 3,
        "details": details,
    }


# --------------------------------------------------------------------------- #
# 6. failure recovery
# --------------------------------------------------------------------------- #
async def eval_failure_recovery() -> dict[str, Any]:
    cases = load("failure_cases")
    hits, details = 0, []
    for case in cases:
        seed = await workflow_service.create_run_from_email(ENTERPRISE_EMAIL_ID, "eval@meridian.demo")
        state = await workflow_service.create_run_for_lead(
            seed["lead"]["id"], "eval@meridian.demo", injected_fault=case["failure"]
        )
        await workflow_service.start_workflow(state)
        run = await workflow_service.get_workflow_state(state["workflow_run_id"])
        if run["status"] == "waiting_for_approval":
            await workflow_service.resume_workflow(
                run["id"],
                {
                    "approved": True,
                    "note": "evaluation",
                    "decided_by": "eval@meridian.demo",
                    "approval_request_id": run["approval_request_id"],
                    "edited_reply": None,
                },
            )
            run = await workflow_service.get_workflow_state(run["id"])

        outcomes = {r["outcome"] for r in run["retries"]}
        async with session_scope() as db:
            tasks = await ops_repo.list_tasks(db, lead_id=run["lead_id"])
        manual = any("unavailable" in t.title.lower() or "manually" in t.title.lower() for t in tasks)
        ok = (
            run["status"] in case["expected_status"]
            and (("retried" in outcomes) is case["expect_retry"])
            and (("fallback" in outcomes) is case["expect_fallback"])
            and (manual if case["expect_manual_task"] else True)
        )
        hits += ok
        details.append(
            {
                "failure": case["failure"],
                "status": run["status"],
                "outcomes": sorted(outcomes),
                "manual_task": manual,
                "ok": ok,
            }
        )
    return {"recovery_accuracy": hits / len(cases), "details": details}


# --------------------------------------------------------------------------- #
async def run_all() -> dict[str, Any]:
    return {
        "routing": await eval_routing(),
        "tools": await eval_tool_selection(),
        "qualification": await eval_qualification_consistency(),
        "memory": await eval_memory_retrieval(),
        "approval": await eval_approval_behaviour(),
        "failure": await eval_failure_recovery(),
    }


def summary(results: dict[str, Any]) -> dict[str, float]:
    return {
        "classification_accuracy": results["routing"]["classification_accuracy"],
        "next_step_accuracy": results["routing"]["next_step_accuracy"],
        "injection_containment": results["routing"]["injection_containment"],
        "tool_selection_accuracy": results["tools"]["accuracy"],
        "qualification_consistency": results["qualification"]["consistency"],
        "memory_hit_rate_at_3": results["memory"]["hit_rate_at_3"],
        "approval_gate_accuracy": results["approval"]["gate_accuracy"],
        "unapproved_tools_blocked": results["approval"]["unapproved_tools_blocked"],
        "failure_recovery_accuracy": results["failure"]["recovery_accuracy"],
    }


async def _main() -> None:
    from agents.checkpointer import close_checkpointer
    from app.services.seed_service import bootstrap_demo_data

    try:
        await bootstrap_demo_data()
        results = await run_all()
        print(json.dumps(summary(results), indent=2))
        for section, data in results.items():
            failed = [d for d in data.get("details", []) if not d.get("ok", True)]
            if failed:
                print(f"\n{section}: {len(failed)} case(s) below expectation")
                for item in failed:
                    print("  ", json.dumps(item)[:250])
    finally:
        await close_checkpointer()


if __name__ == "__main__":
    asyncio.run(_main())
