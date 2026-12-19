"""Health, auth and RBAC (docs/API_CONTRACT.md + docs/FRONTEND_ASSUMPTIONS.md)."""

from __future__ import annotations

import pytest

from tests.conftest import LEAD_IDS


async def test_health_is_fast_and_describes_the_service(client):
    r = await client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["service"] and body["version"] and body["environment"] == "test"


async def test_liveness(client):
    r = await client.get("/health/live")
    assert r.status_code == 200 and r.json() == {"status": "alive"}


async def test_readiness_reports_every_dependency_with_nested_integrations(client):
    r = await client.get("/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in ("ready", "degraded")
    checks = body["checks"]
    assert set(checks) == {"database", "redis", "vector_store", "llm", "integrations"}
    for name in ("database", "redis", "vector_store", "llm"):
        assert checks[name]["status"] == "ok", name
    # FRONTEND_ASSUMPTIONS item 7: integrations is a nested object.
    integrations = checks["integrations"]
    assert set(integrations) == {"crm", "email", "calendar"}
    for name, check in integrations.items():
        assert check["status"] == "ok", name
        assert check["detail"] == "mock"


async def test_every_response_carries_a_request_id(client):
    r = await client.get("/health")
    assert r.headers.get("X-Request-ID")
    supplied = await client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert supplied.headers["X-Request-ID"] == "abc-123"


async def test_cors_allows_the_frontend_origin_and_exposes_the_request_id(client):
    r = await client.options(
        "/api/v1/leads",
        headers={
            "Origin": "http://localhost:3002",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r.status_code in (200, 204)
    assert r.headers["access-control-allow-origin"] == "http://localhost:3002"
    plain = await client.get("/health", headers={"Origin": "http://localhost:3002"})
    assert "x-request-id" in plain.headers.get("access-control-expose-headers", "").lower()


@pytest.mark.parametrize("role", ["admin", "operator", "viewer"])
async def test_demo_login_issues_a_token_for_every_role(client, role):
    r = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["role"] == role
    assert set(body["user"]) == {"id", "email", "full_name", "role"}

    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["role"] == role


async def test_demo_login_can_override_the_email(client):
    r = await client.post(
        "/api/v1/auth/demo-login", json={"role": "operator", "email": "sam.sales@meridian.demo"}
    )
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "sam.sales@meridian.demo"
    assert r.json()["user"]["full_name"] == "Sam Sales"


async def test_unauthenticated_requests_are_401(client):
    for path in ("/api/v1/leads", "/api/v1/workflows", "/api/v1/approvals", "/api/v1/settings"):
        r = await client.get(path)
        assert r.status_code == 401, path
        assert r.json()["detail"]


async def test_an_invalid_token_is_401(client):
    r = await client.get("/api/v1/leads", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid token"


async def test_viewers_may_read_but_not_act(client, viewer_headers):
    assert (await client.get("/api/v1/leads", headers=viewer_headers)).status_code == 200
    assert (await client.get("/api/v1/approvals", headers=viewer_headers)).status_code == 200

    forbidden = [
        ("PATCH", f"/api/v1/leads/{LEAD_IDS['orion']}", {"owner": "someone"}),
        ("POST", "/api/v1/inbox/simulate", {"template": "spam"}),
        (
            "POST",
            "/api/v1/workflows/simulate-failure",
            {"lead_id": LEAD_IDS["orion"], "failure": "llm_error"},
        ),
        ("POST", "/api/v1/documents/generate", {"lead_id": LEAD_IDS["orion"], "kind": "proposal"}),
    ]
    for method, path, payload in forbidden:
        r = await client.request(method, path, headers=viewer_headers, json=payload)
        assert r.status_code == 403, (method, path)
        assert "operator" in r.json()["detail"]
