# Real CRM adapter (HubSpot / Salesforce) - what to implement

`integrations/protocols.py::CRMService` is the contract. A real adapter is a class with the same four
async methods:

| Method | HubSpot endpoint | Notes |
|--------|------------------|-------|
| `get_company(name, domain)` | `POST /crm/v3/objects/companies/search` (filter `domain`) | map `properties.name/domain/industry/numberofemployees` to our `Company` shape |
| `get_contact(email)` | `POST /crm/v3/objects/contacts/search` (filter `email`) | |
| `get_history(company_id)` | `GET /crm/v3/objects/companies/{id}/associations/deals` + engagements | one call per association type |
| `update_record(entity, crm_id, changes)` | `PATCH /crm/v3/objects/{entity}/{id}` | **must** stay behind the approval gate (`approval_required_crm_update`) |

Implementation checklist:
1. `class HubSpotCRMService:` in `integrations/real/hubspot.py`, constructor takes an API token from
   settings (`CRM_API_KEY`, add it to `config.py` and the secret stores - never commit it).
2. Use `httpx.AsyncClient` with a timeout (`settings.tool_timeout_seconds`) and raise `ConnectionError`
   on network / 5xx errors so `agents/resilience.py` retries and falls back exactly like the mock.
3. Register it in `integrations/factory.py::get_crm` for `CRM_MODE=hubspot`.
4. Add a contract test that runs the same test-suite against the mock and (optionally, with a
   sandbox token) against the real adapter.
