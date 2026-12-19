"""Dashboard, agents, audit, settings, MCP tool introspection and memory."""

from __future__ import annotations

from agents.state import STEP_NAMES
from tests.conftest import COMPANY_IDS


async def test_dashboard_summary_matches_the_contract(client, operator_headers):
    r = await client.get("/api/v1/dashboard/summary", headers=operator_headers)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {
        "new_leads",
        "leads_qualified_this_week",
        "workflows_running",
        "workflows_waiting_approval",
        "pending_approvals",
        "meetings_this_week",
        "tasks_due",
        "pipeline_value",
        "funnel",
        "recent_workflows",
        "recent_actions",
    }
    assert set(body["funnel"]) == {
        "new",
        "researched",
        "qualified",
        "contacted",
        "meeting_booked",
        "won",
        "lost",
    }
    assert body["pipeline_value"] > 0
    for key in ("new_leads", "pending_approvals", "meetings_this_week", "tasks_due"):
        assert isinstance(body[key], int)


async def test_dashboard_recent_actions_have_the_shape_the_ui_renders(client, operator_headers):
    # Run something so there is agent activity to show.
    created = await client.post(
        "/api/v1/inbox/simulate", headers=operator_headers, json={"template": "enterprise_inquiry"}
    )
    started = await client.post(f"/api/v1/inbox/{created.json()['id']}/process", headers=operator_headers)
    run_id = started.json()["workflow_run_id"]
    run = (await client.get(f"/api/v1/workflows/{run_id}", headers=operator_headers)).json()
    await client.post(
        f"/api/v1/approvals/{run['approval_request_id']}/approve", headers=operator_headers, json={}
    )

    body = (await client.get("/api/v1/dashboard/summary", headers=operator_headers)).json()
    assert body["recent_workflows"]
    assert body["recent_actions"]
    # FRONTEND_ASSUMPTIONS item 6.
    action = body["recent_actions"][0]
    assert {"id", "agent", "action", "summary", "workflow_run_id", "status", "created_at"} <= set(action)
    assert action["agent"]


async def test_agents_endpoint_lists_the_eight_specialists_and_the_graph(client, operator_headers):
    r = await client.get("/api/v1/agents", headers=operator_headers)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"agents", "graph", "recent_runs", "stats"}

    names = [a["name"] for a in body["agents"]]
    assert len(names) == 8
    assert "supervisor" in names and "crm_agent" in names
    for agent in body["agents"]:
        assert {"name", "role", "description", "tools", "last_run_at", "runs", "avg_duration_ms"} <= set(
            agent
        )

    # FRONTEND_ASSUMPTIONS item 1: graph node ids are the StepNames.
    assert [n["id"] for n in body["graph"]["nodes"]] == STEP_NAMES
    assert body["graph"]["edges"]
    assert isinstance(body["stats"], dict)


async def test_audit_log_is_paged_and_filterable(client, operator_headers):
    r = await client.get("/api/v1/audit?page=1&page_size=5", headers=operator_headers)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"items", "total"}
    assert body["total"] > 0
    assert len(body["items"]) <= 5
    entry = body["items"][0]
    assert {"id", "actor", "actor_type", "action", "resource_type", "details", "created_at"} <= set(entry)

    filtered = await client.get("/api/v1/audit?action=approval.approved", headers=operator_headers)
    assert all(i["action"] == "approval.approved" for i in filtered.json()["items"])


async def test_settings_describe_the_running_configuration(client, operator_headers):
    r = await client.get("/api/v1/settings", headers=operator_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["demo_mode"] is True
    assert body["environment"] == "test"
    assert body["vector_store"] == "memory"
    assert body["redis"] == "fake"
    assert body["database"] == "sqlite"
    assert body["llm"]["llm_provider"] == "fake"
    assert set(body["integrations"]) == {"crm", "email", "calendar", "research"}
    assert all(v == "mock" for v in body["integrations"].values())

    policy = body["approval_policy"]
    assert policy["send_email"] is True
    assert policy["crm_update"] is True
    assert policy["create_meeting"] is True
    assert policy["high_value_threshold"] == 50000.0
    assert set(policy["approval_required_tools"]) == {"send_email", "update_crm_record", "create_meeting"}


async def test_mcp_tools_expose_only_the_safe_read_only_subset(client, operator_headers):
    r = await client.get("/api/v1/mcp/tools", headers=operator_headers)
    assert r.status_code == 200
    tools = r.json()["tools"]
    assert {t["name"] for t in tools} == {"get_company", "search_knowledge", "list_open_tasks"}
    assert all(t["requires_approval"] is False for t in tools)
    assert all(t["description"] for t in tools)


async def test_memory_endpoint_returns_all_four_scopes(client, operator_headers):
    r = await client.get(f"/api/v1/memory?company_id={COMPANY_IDS['orion']}", headers=operator_headers)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"working", "semantic", "episodic", "long_term"}
    assert body["semantic"], "semantic memory is the RAG index and is always populated"
    assert body["episodic"] or body["long_term"], "Orion Freight has seeded memory"
    item = (body["episodic"] or body["long_term"])[0]
    assert {"id", "scope", "company_id", "content", "metadata", "created_at"} <= set(item)


async def test_memory_can_be_narrowed_to_one_scope(client, operator_headers):
    r = await client.get(
        f"/api/v1/memory?company_id={COMPANY_IDS['orion']}&scope=long_term", headers=operator_headers
    )
    assert r.status_code == 200
    body = r.json()
    assert body["long_term"]
    assert body["episodic"] == [] and body["semantic"] == []
    assert all(m["scope"] == "long_term" for m in body["long_term"])
