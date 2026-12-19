"""Leads, companies and opportunities (the CRM views the UI renders)."""

from __future__ import annotations

from tests.conftest import COMPANY_IDS, LEAD_IDS, OPPORTUNITY_IDS

LEAD_FIELDS = {
    "id",
    "contact_id",
    "company_id",
    "company_name",
    "contact_name",
    "contact_email",
    "source",
    "status",
    "score",
    "fit",
    "estimated_value",
    "owner",
    "created_at",
    "updated_at",
    "workflow_run_id",
}


async def test_list_leads_is_paged(client, operator_headers):
    r = await client.get("/api/v1/leads?page=1&page_size=2", headers=operator_headers)
    assert r.status_code == 200
    page = r.json()
    assert set(page) == {"items", "total", "page", "page_size"}
    assert len(page["items"]) <= 2
    assert page["total"] >= 6
    assert LEAD_FIELDS <= set(page["items"][0])


async def test_leads_can_be_filtered_by_status_and_search(client, operator_headers):
    r = await client.get("/api/v1/leads?status=qualified", headers=operator_headers)
    assert r.status_code == 200
    assert all(item["status"] == "qualified" for item in r.json()["items"])

    r = await client.get("/api/v1/leads?search=orion", headers=operator_headers)
    assert r.json()["total"] >= 1
    assert all("orion" in item["company_name"].lower() for item in r.json()["items"])


async def test_lead_detail_carries_everything_the_detail_page_needs(client, operator_headers):
    r = await client.get(f"/api/v1/leads/{LEAD_IDS['orion']}", headers=operator_headers)
    assert r.status_code == 200
    detail = r.json()
    assert LEAD_FIELDS <= set(detail)
    for key in (
        "company",
        "contact",
        "email",
        "qualification",
        "research",
        "crm_history",
        "drafted_reply",
        "documents",
        "tasks",
        "meetings",
        "workflow",
    ):
        assert key in detail, key
    assert detail["company"]["name"] == "Orion Freight"
    assert detail["contact"]["email"] == "k.watanabe@orionfreight.com"
    assert isinstance(detail["crm_history"], list)
    assert isinstance(detail["tasks"], list)


async def test_missing_lead_is_404(client, operator_headers):
    r = await client.get("/api/v1/leads/00000000-0000-4000-8000-999999999999", headers=operator_headers)
    assert r.status_code == 404
    assert r.json()["detail"] == "lead not found"


async def test_patching_a_lead_records_an_activity(client, operator_headers):
    r = await client.patch(
        f"/api/v1/leads/{LEAD_IDS['datastreamly']}",
        headers=operator_headers,
        json={"owner": "alliances-team", "notes": "handled by partnerships"},
    )
    assert r.status_code == 200
    assert r.json()["owner"] == "alliances-team"

    company = await client.get(f"/api/v1/companies/{COMPANY_IDS['datastreamly']}", headers=operator_headers)
    assert any(a["type"] == "note" and a["actor"] == "human" for a in company.json()["activities"])


async def test_an_invalid_lead_status_is_rejected(client, operator_headers):
    r = await client.patch(
        f"/api/v1/leads/{LEAD_IDS['datastreamly']}", headers=operator_headers, json={"status": "nonsense"}
    )
    assert r.status_code == 422


async def test_companies_list_and_search(client, operator_headers):
    r = await client.get("/api/v1/companies", headers=operator_headers)
    assert r.status_code == 200
    assert len(r.json()) >= 10

    r = await client.get("/api/v1/companies?search=acme", headers=operator_headers)
    assert [c["name"] for c in r.json()] == ["Acme Logistics"]


async def test_company_detail_bundles_contacts_leads_opportunities_and_memory(client, operator_headers):
    r = await client.get(f"/api/v1/companies/{COMPANY_IDS['orion']}", headers=operator_headers)
    assert r.status_code == 200
    company = r.json()
    assert company["name"] == "Orion Freight"
    for key in ("contacts", "leads", "opportunities", "activities", "memory"):
        assert key in company and isinstance(company[key], list), key
    assert company["contacts"]
    assert company["opportunities"]
    assert company["memory"], "seeded memory should be visible on the company page"


async def test_missing_company_is_404(client, operator_headers):
    r = await client.get("/api/v1/companies/nope", headers=operator_headers)
    assert r.status_code == 404


async def test_opportunities_list_and_stage_filter(client, operator_headers):
    r = await client.get("/api/v1/opportunities", headers=operator_headers)
    assert r.status_code == 200
    assert len(r.json()) >= 6

    r = await client.get("/api/v1/opportunities?stage=closed_won", headers=operator_headers)
    assert all(o["stage"] == "closed_won" for o in r.json())


async def test_opportunity_patch_is_approval_gated_for_operators(client, operator_headers):
    r = await client.patch(
        f"/api/v1/opportunities/{OPPORTUNITY_IDS['orion']}",
        headers=operator_headers,
        json={"stage": "negotiation"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "pending_approval"
    assert body["approval_request_id"]

    # Nothing changed yet - a human still has to approve the CRM mutation.
    unchanged = await client.get("/api/v1/opportunities?stage=proposal", headers=operator_headers)
    assert OPPORTUNITY_IDS["orion"] in [o["id"] for o in unchanged.json()]

    approval = await client.get(f"/api/v1/approvals/{body['approval_request_id']}", headers=operator_headers)
    assert approval.status_code == 200
    assert approval.json()["action_type"] == "crm_update"
    assert approval.json()["payload"]["entity"] == "opportunity"
    assert approval.json()["workflow_run_id"] is None


async def test_admins_may_update_an_opportunity_directly(client, admin_headers):
    r = await client.patch(
        f"/api/v1/opportunities/{OPPORTUNITY_IDS['verdant']}",
        headers=admin_headers,
        json={"stage": "proposal", "amount": 90000},
    )
    assert r.status_code == 200
    assert r.json()["stage"] == "proposal"
    assert r.json()["amount"] == 90000


async def test_opportunity_patch_validation(client, admin_headers):
    empty = await client.patch(
        f"/api/v1/opportunities/{OPPORTUNITY_IDS['verdant']}", headers=admin_headers, json={}
    )
    assert empty.status_code == 422
    bad_stage = await client.patch(
        f"/api/v1/opportunities/{OPPORTUNITY_IDS['verdant']}",
        headers=admin_headers,
        json={"stage": "invented"},
    )
    assert bad_stage.status_code == 422
    missing = await client.patch(
        "/api/v1/opportunities/nope", headers=admin_headers, json={"stage": "proposal"}
    )
    assert missing.status_code == 404
