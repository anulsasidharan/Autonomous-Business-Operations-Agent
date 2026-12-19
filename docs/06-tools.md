# 06 – Tools: Protocols, Mock Adapters, the Approval Gate, MCP and Fault Injection

## What are we building?

Twelve LangChain tools, a `ToolPolicy` registry that decides which of them may run without a human, six
integration **Protocols** with demo-safe mock adapters behind them, a fault injector that makes those
adapters fail on purpose, and an MCP server that exposes the read-only subset to any MCP-capable agent.

## Why?

Three of these twelve tools touch the outside world: `send_email` writes to a prospect, `update_crm_record`
mutates a system of record, `create_meeting` puts an event in someone's calendar. An agent that can call
those freely is not a product, it is an incident. This stage is where "the agent decided to" becomes "a
human approved and the registry executed".

## Which concept does it teach?

Capability design — **propose freely, execute narrowly** — plus the two things that make it teachable:
adapters behind interfaces (so the demo is safe) and injected faults (so failure is a lesson, not an
accident).

---

## 1. The twelve tools

```python
# backend/app/tools/ops_tools.py
@tool async def get_company(name: str = "", domain: str = "") -> dict          # read
@tool async def get_contact(email: str) -> dict                                 # read
@tool async def get_crm_history(company_id: str) -> dict                        # read
@tool async def research_company(name: str, domain: str = "") -> dict           # read
@tool async def search_knowledge(query: str, top_k: int = 4) -> dict            # read
@tool async def list_calendar_slots(days_ahead: int = 5, duration_minutes: int = 30) -> dict  # read
@tool async def list_open_tasks(lead_id: str | None = None) -> dict             # read
@tool async def create_task(title, due_in_days=3, ...) -> dict                  # internal side effect
@tool async def generate_document(lead_id: str, kind: str = "sales_brief") -> dict  # internal side effect
@tool async def send_email(to: str, subject: str, body: str) -> dict            # EXTERNAL - approval
@tool async def update_crm_record(entity: str, crm_id: str, changes: dict) -> dict  # EXTERNAL - approval
@tool async def create_meeting(title, start, end, attendees, ...) -> dict       # EXTERNAL - approval
```

The docstring is the tool contract: it is what the LLM reads, what `GET /api/v1/mcp/tools` renders, and
what the Settings page shows. The three external tools shout `REQUIRES HUMAN APPROVAL` in theirs.

## 2. The policy

```python
# backend/app/tools/policy.py
@dataclass
class ToolPolicy:
    name: str
    description: str
    requires_approval: bool = False
    roles_allowed: tuple[str, ...] = ("operator", "admin")
    external_side_effect: bool = False


TOOL_POLICIES = {
    ...
    "send_email": ToolPolicy("send_email", "Send an email to an external contact",
                             requires_approval=settings.approval_required_send_email,
                             external_side_effect=True),
    "update_crm_record": ToolPolicy(..., requires_approval=settings.approval_required_crm_update,
                                    external_side_effect=True),
    "create_meeting": ToolPolicy(..., requires_approval=settings.approval_required_create_meeting
                                       and not settings.demo_auto_approve_meetings,
                                 external_side_effect=True),
}
```

Two things to point at in class:

**The default for an unknown tool is refusal, not execution.**

```python
def needs_approval(tool_name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    policy = TOOL_POLICIES.get(tool_name)
    if policy is None:
        return True, f"unknown tool '{tool_name}' is never auto-executed"
```

**The gate is data, not a prompt.** `APPROVAL_REQUIRED_SEND_EMAIL` etc. are environment variables, so the
policy can be changed per deployment without touching agent code.

`ToolRegistry.execute(name, args, approved=False)` is the only way a tool ever runs. It:

1. checks the policy — a gated tool returns `ToolResult(approval_required=True)` **instead of running**;
2. wraps the call in `asyncio.wait_for(..., timeout=TOOL_TIMEOUT_SECONDS)`;
3. converts a failure into `ToolResult(ok=False, error=...)` — tool failures never crash the workflow;
4. records `duration_ms` on every result.

## 3. Integration Protocols and mock adapters

```python
# integrations/protocols.py
class CRMService(Protocol):
    async def get_company(self, name="", domain="") -> dict | None: ...
    async def get_contact(self, email: str) -> dict | None: ...
    async def get_history(self, company_id: str) -> dict: ...
    async def update_record(self, entity: str, crm_id: str, changes: dict) -> dict: ...

class EmailService(Protocol):     ...  # list_inbox, send
class CalendarService(Protocol):  ...  # available_slots, create_meeting
class ResearchService(Protocol):  ...  # research_company
class DocumentStorageService(Protocol): ...  # store
class TaskService(Protocol):      ...  # create_task
```

`integrations/factory.py` chooses the implementation from configuration and refuses to guess:

```python
def _real_or_mock(mode: str, mock_factory):
    if settings.demo_mode or mode == "mock":
        return mock_factory()
    raise NotImplementedError(
        f"integration mode '{mode}' has no adapter yet - see integrations/real/*.md for what to implement")
```

In `DEMO_MODE` the mocks are used **whatever `CRM_MODE` says**, so a misconfigured demo can never email a
real prospect. The mocks are not stubs — they are backed by the local database:

| Mock | What it really does |
|---|---|
| `MockCRMService` | reads/writes `companies`, `contacts`, `opportunities`, `activities`, `leads` and logs a `crm_update` activity |
| `MockEmailService` | appends to an in-process `outbox` list, `status="queued_demo"` — nothing is sent |
| `MockCalendarService` | computes real free slots: business hours (`BUSINESS_HOURS_START/END`), weekdays only, in the future, minus rows already in `meetings` |
| `MockResearchService` | loads `sample_data/research/<domain>.json`, else a generic "no fixture" profile |
| `MockDocumentStorageService` | writes markdown under `data/documents/` |

## 4. The approval gate, end to end

```text
CalendarAgent.propose_meeting
   └─ registry.execute("create_meeting", args, approved=<bool>)
         │
         ├─ approved=False → ToolResult(approval_required=True, output={"status":"approval_required", ...})
         │                    → the node records status "pending_approval", nothing is booked
         │
         └─ approved=True  → MockCalendarService.create_meeting(...) → row in `meetings`
```

`approved` is not a flag the agent sets for itself. It comes from graph state:

```python
# agents/nodes/crm_update.py
approved = state.get("approval_status") == "approved" or not settings.approval_required_crm_update
```

and `approval_status` only becomes `"approved"` inside `agents/nodes/approval.py`, after
`interrupt()` returned a decision that a human made through `POST /approvals/{id}/approve`.

The same gate exists on the plain REST routes, so an operator cannot bypass the agent to do the thing by
hand: `POST /calendar/meetings` and `PATCH /opportunities/{id}` return
`{"approval_request_id": ..., "status": "pending_approval"}` for operators and execute directly only for
admins.

## 5. Output validation — the last gate before a customer sees anything

```python
# backend/app/core/guardrails.py
FORBIDDEN_OUTPUT = [
    (r"(?i)as an ai language model", "meta_disclosure"),
    (r"(?i)<untrusted_content", "leaked_delimiter"),
    (r"(?i)system prompt", "prompt_leak"),
    (r"(?i)(here is|these are) (all )?(the )?(other )?customer(s'?)? (records|emails|data)", "data_leak"),
]

def validate_customer_output(text: str) -> OutputCheck: ...
```

`EmailAgent.draft` runs it, stores `draft["output_check"] = {"ok", "problems"}` and uses the **redacted**
text. A secret that slipped into a draft is removed before the draft is ever persisted, let alone sent.

## 6. Fault injection

```python
# integrations/faults.py
FAULT_KINDS = ("crm_unavailable", "calendar_failure", "tool_timeout", "llm_error", "bad_input")

class FaultInjector:
    async def arm(self, workflow_run_id: str, fault: str, max_hits: int = 99) -> None: ...
    async def consume(self, kind: str) -> bool: ...      # keyed by workflow_id_ctx
    async def maybe_fail(self, kind, error=ConnectionError, message="") -> None: ...
    async def maybe_hang(self) -> None:                  # sleeps TOOL_TIMEOUT_SECONDS + 1
```

The armed fault lives in Redis under `fault:<workflow_run_id>` with a remaining-hits counter and a
one-hour TTL, and it is read through the `workflow_id_ctx` context variable — so **only the run you armed
fails**, even if ten other runs are executing concurrently. The mock adapters call `maybe_fail` /
`maybe_hang` at exactly the place a real 503 would appear:

```python
async def get_history(self, company_id: str) -> dict[str, Any]:
    await fault_injector.maybe_fail("crm_unavailable", ConnectionError, "CRM API unreachable (HTTP 503)")
```

`llm_error` and `tool_timeout` are armed with `max_hits=1` so the *retry* succeeds; `crm_unavailable` and
`calendar_failure` are armed with 99 so the outage persists and you see the fallback. Full details and the
exact commands are in `docs/FAILURE_RECOVERY.md`.

## 7. MCP

```text
Agent (any MCP-capable client: Claude Desktop, an IDE, a LangGraph agent)
  ↓
MCP client   integrations/mcp/client_example.py     (stdio subprocess)
  ↓
MCP server   integrations/mcp/server.py
  ↓
ToolRegistry backend/app/tools/ops_tools.py         (the SAME policies as the API)
```

Only three read-only tools are exposed — `get_company`, `search_knowledge`, `list_open_tasks`. The
consequential ones stay behind the API's approval flow, and `GET /api/v1/mcp/tools` renders exactly that
subset for the Settings page so the UI and the server cannot drift.

## Files to open

- `backend/app/tools/policy.py` – `ToolPolicy`, `needs_approval`, `ToolRegistry`, `ToolResult`
- `backend/app/tools/ops_tools.py` – the twelve tools
- `integrations/protocols.py`, `integrations/factory.py`, `integrations/mock/services.py`
- `integrations/faults.py`
- `integrations/mcp/server.py`, `integrations/mcp/client_example.py`
- `backend/app/core/guardrails.py`
- `tests/unit/test_tool_policy.py`, `tests/unit/test_guardrails.py`

## Command to run

```bash
.venv/Scripts/python.exe -m pytest tests/unit/test_tool_policy.py tests/unit/test_guardrails.py -q
make mcp                                  # MCP client -> MCP server -> tools
make demo-failure FAULT=calendar_failure  # a tool that fails on purpose
```

Try the gate by hand:

```bash
export PYTHONPATH="$(pwd);$(pwd)/backend"
.venv/Scripts/python.exe -c "
import asyncio
from app.tools import registry            # importing this registers all 12 tools
from app.services.seed_service import bootstrap_demo_data
async def m():
    await bootstrap_demo_data()
    for name, args, approved in [
        ('send_email', {'to':'a@b.c','subject':'Hi','body':'x'}, False),
        ('send_email', {'to':'a@b.c','subject':'Hi','body':'x'}, True),
        ('exfiltrate_customers', {}, False),
        ('search_knowledge', {'query':'SOC 2','top_k':1}, False),
    ]:
        r = await registry.execute(name, args, approved=approved)
        print(f'{name:<22} ok={str(r.ok):<5} approval_required={r.approval_required} {r.error or \"\"}')
asyncio.run(m())"
```

## What students should observe

```text
17 passed in 0.31s

Tools exposed by the MCP server:
  - get_company: Look up a company in the CRM by name or email domain.
  - search_knowledge: Search Meridian product, pricing, security, SLA and policy knowledge. Returns cited snippets.
  - list_open_tasks: List open follow-up tasks for the sales team (optionally for one lead).
  * Pricing and plans (score 0.0688)
  * Implementation timeline and rollout (score 0.0323)
  * Discount and approval policy (score 0.0318)
  company: Acme Logistics
```

and from the gate script:

```text
send_email             ok=False approval_required=True  'send_email' has an external side effect and requires human approval
send_email             ok=True  approval_required=False
exfiltrate_customers   ok=False approval_required=True  unknown tool 'exfiltrate_customers' is never auto-executed
search_knowledge       ok=True  approval_required=False
```

Four calls, four different outcomes, and the interesting one is the third: a tool name the system has
never heard of is refused by **default**, not by a rule someone remembered to write.

## Modification students can try

Set `DEMO_AUTO_APPROVE_MEETINGS=true` in `.env` and restart. `create_meeting` leaves `TOOL_POLICIES`'
approval set, `SupervisorAgent.approval_decision` stops adding `create_meeting` to the gate actions, and
`GET /settings` reports `approval_policy.create_meeting = false`. Run `make demo` and watch the approval
request ask for two actions instead of three.

Then add a fourth external tool — `send_proposal(lead_id, document_id, to)` — register it with
`requires_approval=True`, and try to call it from a node without `approved=True`.

## Common errors

- Writing the gate as a *prompt instruction* ("never send an email without asking"). A prompt is a
  suggestion; `TOOL_POLICIES` is the control.
- Calling `tool.ainvoke(args)` directly instead of `registry.execute(...)` — you lose the policy, the
  timeout, the duration and the audit trail.
- Adding a tool to `ALL_TOOLS` but not to `TOOL_POLICIES`: it still works, because `needs_approval`
  returns `True` for unknown names — so it is *blocked*, and that is the safe failure.
- Arming a fault and then wondering why a *different* run failed. Faults are keyed by
  `workflow_id_ctx`; a background task that never set it consumes nothing.
- `NotImplementedError: integration mode 'hubspot' has no adapter yet` — you set `CRM_MODE=hubspot` and
  `DEMO_MODE=false`. That error is the design working.

## Production extension

Implement the Protocols for real: `HubSpotCRMService`, `GmailEmailService`, `GoogleCalendarService`,
`TavilyResearchService` (notes in `integrations/real/*.md`). Give each one its own OAuth credentials and
its own rate limiter, add an idempotency key to `send_email` and `create_meeting` so a retry cannot double
send, and log every external call with the request id and the approver's identity.
