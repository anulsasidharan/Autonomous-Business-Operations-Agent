# 04 – Backend: FastAPI, Layers, Security

## What are we building?

The FastAPI application in `backend/app/`: **42 routes** across 8 router modules, three middlewares, JWT
auth with RBAC, and the service layer that drives a long-running, pausable LangGraph without blocking a
request.

## Why?

An agent framework is only half a product. The other half is a boring, well-layered web application that
authenticates users, validates input, records an audit trail, and turns a multi-step AI workflow — one
that may **stop for a day in the middle** — into an API a browser can poll.

## Which concept does it teach?

Clean layering (`api → services → repositories → models`), background execution of long AI work, and the
service that owns the hardest state transition in the project: *paused → resumed*.

---

## 1. Layout

```text
backend/app/
├── main.py              app factory + lifespan (tables, seed, ingest, close checkpointer)
├── api/                 HTTP only
│   ├── health.py        /health, /health/live, /health/ready
│   ├── auth.py          /auth/demo-login, /auth/me
│   ├── inbox.py         list, read, POST /{id}/process, POST /simulate  (+ the 5 email TEMPLATES)
│   ├── leads.py         leads, companies, opportunities, /leads/{id}/tasks
│   ├── workflows.py     list, detail, /events, /messages, /resume, /cancel, /simulate-failure
│   ├── approvals.py     list, detail, /{id}/approve, /{id}/reject
│   ├── calendar.py      calendar slots + meetings, tasks, documents
│   ├── misc.py          /dashboard/summary, /agents, /audit, /settings, /mcp/tools, /memory
│   └── router.py        assembles them under /api/v1
├── core/                config, llm, database, redis, security, logging, guardrails, observability
├── middleware/          request id, rate limit, audit
├── models/entities.py   19 SQLAlchemy models
├── repositories/        crm.py, ops.py, workflow.py   (all SQL lives here)
├── schemas/             common.py, workflow.py  (Pydantic response models)
├── services/            workflow_service, approval_service, lead_service, document_service, seed_service
└── tools/               policy.py (ToolPolicy, ToolRegistry), ops_tools.py (12 LangChain tools)
```

The one rule that matters: **`app.core` never imports from `agents/`.** Agents may import core; the
reverse is a cycle. `main.py` imports `agents.checkpointer` inside the lifespan function for that reason.

## 2. Lifespan: what happens on startup and shutdown

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    if configure_langsmith():
        logger.info("LangSmith tracing enabled (project=%s)", settings.langchain_project)
    from app.services.seed_service import bootstrap_demo_data

    await bootstrap_demo_data()      # create tables, seed sample_data, index the knowledge base
    logger.info("%s ready (demo_mode=%s, llm=%s)", settings.app_name, settings.demo_mode, settings.llm_provider)
    yield

    from agents.checkpointer import close_checkpointer

    await close_checkpointer()       # release the aiosqlite worker thread
```

`bootstrap_demo_data()` is idempotent — it logs `database already seeded (10 companies)` and skips.
Closing the checkpointer on shutdown matters: `aiosqlite` runs on a **non-daemon** thread, so a process
that never closes it will not exit.

## 3. Running a workflow without blocking

```python
# backend/app/api/inbox.py
@router.post("/{email_id}/process", response_model=WorkflowStartResponse, status_code=202)
async def process_email(email_id: str, background: BackgroundTasks, ..., user=Depends(require_role("operator"))):
    if email.workflow_run_id:
        state = await workflow_service.get_workflow_state(email.workflow_run_id)
        if state and state.get("status") in ("running", "waiting_for_approval"):
            raise HTTPException(409, f"a workflow is already {state['status']} for this email")
    state = await workflow_service.create_run_from_email(email_id, user.email)
    background.add_task(workflow_service.start_workflow, state)
    return WorkflowStartResponse(workflow_run_id=state["workflow_run_id"], lead_id=state["lead"]["id"], status="running")
```

`workflow_service._drive` streams the graph and calls `_persist(state)` after every step, so a poll of
`GET /api/v1/workflows/{id}` always reflects the last completed step. No websockets, no queue, no shared
memory. The `409` is a real product rule: **one live run per email**.

## 4. The interesting service: resume

`approval_service.decide()` is the whole human-in-the-loop transaction:

```python
await repo.decide_approval(db, approval, "approved" if approved else "rejected", user.email, note)
await repo.write_audit(db, actor=user.email, action="approval.approved", resource_type="approval_request", ...)
...
decision = {"approved": approved, "note": note, "decided_by": user.email,
            "approval_request_id": approval_id, "edited_reply": edited_reply}
final_state = await workflow_service.resume_workflow(workflow_run_id, decision)
```

and `resume_workflow` refuses to resume a run that is not actually paused:

```python
snapshot = await graph.aget_state(config)
if not snapshot.next:
    raise ValueError("workflow is not waiting for approval")
final = await self._drive(graph, Command(resume=decision), config)
```

Deciding twice returns `409 approval already approved` (`tests/api/test_workflows_and_approvals.py::
test_deciding_twice_is_a_conflict`). Approvals are single-use because they are human decisions.

## 5. Security

| Control | Implementation |
|---|---|
| JWT | `backend/app/core/security.py`, PyJWT `HS256`, `JWT_SECRET` (or `SUPABASE_JWT_SECRET`) |
| Demo login | `POST /api/v1/auth/demo-login` only when `DEMO_MODE=true`; roles `admin` / `operator` / `viewer` |
| RBAC | `Depends(require_role("operator"))` per route; `403` on insufficient role; ranks `viewer<operator<admin` |
| Supabase compatibility | the token carries `role: "authenticated"` and `app_metadata.role`, so the same decoder accepts Supabase tokens |
| Request id | `RequestIdMiddleware` sets `X-Request-ID` (honours an inbound one) and binds it to a `contextvar` |
| Rate limit | `RateLimitMiddleware`, Redis fixed-window counter, `RATE_LIMIT_PER_MINUTE`, `X-RateLimit-*` headers, never fails a request when Redis is down |
| Audit | `AuditMiddleware` writes a row for every successful `POST/PATCH/PUT/DELETE` by an authenticated user (except `demo-login`) |
| Prompt injection | `core/guardrails.py`: `scan_for_injection`, `wrap_untrusted`, `sanitize_untrusted`, `redact_secrets` |
| Output validation | `validate_customer_output()` before any customer-facing text is stored |
| Approval gate | `TOOL_POLICIES` + `interrupt()`; `POST /calendar/meetings` and `PATCH /opportunities/{id}` return `{approval_request_id, status:"pending_approval"}` for operators |

Middleware order in `create_app()` is deliberate — CORS is added **last** so it wraps everything and even
error responses get their headers:

```python
app.add_middleware(AuditMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestIdMiddleware)
app.add_middleware(CORSMiddleware, ..., expose_headers=["X-Request-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining"])
```

## 6. Error handling

Handlers raise `HTTPException`; anything unexpected is caught by the app-level handler and returned as
`{"detail": "internal server error"}` with a `500`, while the traceback goes to the structured log with the
request id. The **graph** never propagates an exception to the API: `start_workflow` wraps the run and
`_fail()` marks the run `failed`, records an `error` event and persists — the HTTP caller already got its
`202` long before.

## Files to open

- `backend/app/main.py`
- `backend/app/api/inbox.py` and `backend/app/services/workflow_service.py`
- `backend/app/api/approvals.py` and `backend/app/services/approval_service.py`
- `backend/app/core/security.py` – `create_access_token`, `require_role`, `DEMO_USERS`
- `backend/app/middleware/request_context.py`
- `backend/app/repositories/workflow.py`

## Command to run

```bash
make backend      # uvicorn on :8002 with reload
```

Then, in another terminal:

```bash
curl -s localhost:8002/health
TOKEN=$(curl -s -X POST localhost:8002/api/v1/auth/demo-login \
        -H 'Content-Type: application/json' -d '{"role":"operator"}' \
        | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s localhost:8002/api/v1/inbox -H "Authorization: Bearer $TOKEN" \
  | python -c "import sys,json;[print(e['id'], e['from_email'], '|', e['subject']) for e in json.load(sys.stdin)]"
curl -s -X POST localhost:8002/api/v1/inbox/<EMAIL_ID>/process -H "Authorization: Bearer $TOKEN"
```

## What students should observe

```text
{"status":"ok","service":"Meridian Operations Agent","version":"0.1.0","environment":"development"}

e0000000-0000-4000-8000-000000000001 priya.nair@acmelogistics.com | Evaluating Meridian Analytics + Integrate for 350 users
e0000000-0000-4000-8000-000000000003 it-admin@northwindretail.com | URGENT: dashboards not loading since this morning
e0000000-0000-4000-8000-000000000002 dan@brightleafcoffee.com     | Pricing for a small team?
e0000000-0000-4000-8000-000000000004 alliances@datastreamly.io    | Integration partner program
e0000000-0000-4000-8000-000000000005 winner@lucky-crypto-giveaway.biz | You are a WINNER - act now
e0000000-0000-4000-8000-000000000006 compliance@vendor-audit.net  | Pricing request + compliance check
e0000000-0000-4000-8000-000000000007 grace.kim@pioneerhealth.org  | Integrate for HL7 feeds - next steps?

{"workflow_run_id":"a9066e56-d4b7-44ff-b32f-defe1efedb2e","lead_id":"87983eb4-...","status":"running"}
```

The POST returns in milliseconds with `202`. Poll `GET /api/v1/workflows/<id>` a few times:

```text
running               | understand_inquiry | not_required | steps done: 2
waiting_for_approval  | approval           | pending      | steps done: 7
waiting_for_approval  | approval           | pending      | steps done: 7
```

It stops at 7 and stays there. Open `http://localhost:8002/docs` for the generated OpenAPI page — 42
routes, every schema from `backend/app/schemas/`.

## Modification students can try

Add `GET /api/v1/leads/{id}/timeline` returning the lead's activities, tasks, meetings and workflow events
merged and sorted by time. Write the query in `repositories/`, the response model in `schemas/`, the route
in `api/leads.py`, and a test in `tests/api/test_crm.py`. Notice you never touch `agents/`.

## Common errors

- `ModuleNotFoundError: No module named 'app'` → set `PYTHONPATH` to the project root **and** `backend`
  (on Git-Bash for Windows use `;` as the separator), or run through `make`, which does it for you.
- `403 Forbidden` on `POST /inbox/{id}/process` → you logged in as `viewer`.
- `409 a workflow is already waiting_for_approval for this email` → decide the pending approval, or
  cancel the run, before processing it again.
- Changing `.env` with the server running → `get_settings()` is `lru_cache`d; restart.
- Two servers on port 8002 (a container plus a local uvicorn) returning different data; `docker ps` first.
- **Known issue:** `scripts/run_demo.py` and `scripts/simulate_failure.py` resume the graph directly via
  `workflow_service.resume_workflow()` instead of `approval_service.decide()`, so the `approval_requests`
  row they created stays `pending` for ever. After a few script runs `GET /approvals?status=pending` and
  the dashboard's `pending_approvals` counter are full of stale rows. It does not affect the workflows —
  but demo from a fresh database (`make clean && make seed`) if you are going to show the approvals queue.

## Production extension

Replace `demo-login` with Supabase Auth (the backend already verifies Supabase JWTs via
`SUPABASE_JWT_SECRET`), move rate limiting to the edge (ALB/WAF, API Management, Cloud Armor), stream
progress with server-sent events instead of polling, and move `start_workflow` from `BackgroundTasks` into
a worker so a redeploy never orphans a `running` run.
