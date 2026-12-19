# 02 – High-Level Design

## What are we building?

The architecture: a Next.js operations console, a FastAPI backend, a **durable** LangGraph workflow, eight
specialist agents, six replaceable integrations, and four stores (relational, vector, cache, checkpoint).

## Why?

The interesting design decision in this project is not "which framework" but **where the pause lives**.
A workflow that stops for a human in the middle of a business process cannot keep its state in a Python
variable, in a request, or in a background task. Everything else in this document exists to make that
pause safe, visible and resumable.

## Which concept does it teach?

Durable orchestration: separating *the run* (a row in `workflow_runs` the UI polls) from *the graph state*
(a checkpoint keyed by `thread_id`), and keeping side-effecting integrations behind interfaces so failure
and approval can be injected at one place.

---

## 1. System context

```text
                          ┌──────────────────────────────┐
                          │  Operator (browser, :3002)   │
                          └──────────────┬───────────────┘
                                         │  JWT (demo login or Supabase)
                          ┌──────────────▼───────────────┐
                          │  Next.js 15 frontend         │
                          │  /inbox /workflows/[id]      │
                          │  /approvals /leads /agents   │
                          └──────────────┬───────────────┘
                                         │  REST /api/v1, X-Request-ID
                          ┌──────────────▼───────────────┐
                          │  FastAPI backend (:8002)     │
                          │  routers · services · repos  │
                          │  middleware: req-id, rate    │
                          │             limit, audit     │
                          └──────┬────────────┬──────────┘
                                 │            │
              ┌──────────────────▼───┐   ┌────▼─────────────────────────┐
              │ LangGraph operations │   │ Read paths (browse pages)    │
              │ workflow (13 steps)  │   │ leads/companies/tasks/audit  │
              └──┬────────┬──────┬───┘   └──────────────────────────────┘
                 │        │      │
   ┌─────────────▼┐ ┌─────▼────┐ │  ┌──────────────┐ ┌───────────────────────┐
   │ PostgreSQL / │ │ Qdrant / │ │  │ Redis /      │ │ Integrations (mock)   │
   │ SQLite       │ │ in-mem   │ │  │ fakeredis    │ │ CRM · Email · Calendar│
   │ 19 tables    │ │ knowledge│ │  │ working mem, │ │ Research · Docs · Task│
   │ (Supabase)   │ │ vectors  │ │  │ cache, rate, │ │ integrations/protocols│
   └──────────────┘ └──────────┘ │  │ fault flags  │ └───────────────────────┘
                                 │  └──────────────┘
                    ┌────────────▼──────────────────┐   ┌───────────────────────┐
                    │ Checkpointer (SQLite file)    │   │ LLM provider (any of 8)│
                    │ data/checkpoints.db           │   │ get_llm() / embeddings │
                    │ the paused approval lives here│   └───────────────────────┘
                    └───────────────────────────────┘
```

Supabase (Postgres + Auth + Storage + RLS) is the managed production form of the relational box; Qdrant
Cloud is the managed vector box; a managed Redis is the cache box. The checkpoint box becomes
`langgraph-checkpoint-postgres` in production – see `08-langgraph.md`.

## 2. Request flow for one lead

```text
POST /api/v1/inbox/{email_id}/process
  │
  ├─ 409 if a run for this email is already running / waiting_for_approval   api/inbox.py
  ├─ ensure_lead_for_email()  → find-or-create company, contact, lead        services/workflow_service.py
  ├─ create workflow_runs row (state = to_workflow_run(initial_state))       repositories/workflow.create_run
  ├─ schedule BackgroundTask ────────────┐   → responds 202 {workflow_run_id, lead_id, status:"running"}
  │                                      │
  │                                      ▼
  │                   agents/graph.py  StateGraph(OperationsState)
  │                   13 steps, compiled with the SQLite checkpointer
  │                   graph.astream(..., stream_mode="values")
  │                   → _persist(state) after EVERY step  (the UI polls this row)
  │                   → interrupt() at `approval`  → _handle_interrupt()
  │                         creates approval_requests row,
  │                         marks the run waiting_for_approval
  │
GET /api/v1/workflows/{id}              ← frontend polls every 2 s
GET /api/v1/workflows/{id}/events
GET /api/v1/workflows/{id}/messages

POST /api/v1/approvals/{id}/approve  {note?, edited_reply?}
  └─ approval_service.decide() → resume_workflow() → graph.astream(Command(resume=decision))
       → send_email (gated tool) → crm_update → create_follow_up → schedule_meeting → memory_update → completed
```

The frontend never waits on a long request, and **the row in `workflow_runs` is the progress bar**.

## 3. Component responsibilities

| Layer | Folder | Responsibility | Must not |
|---|---|---|---|
| API | `backend/app/api/` | HTTP shape, auth, validation, status codes | contain business logic |
| Services | `backend/app/services/` | drive the graph, persist state, decide approvals, seed | know about HTTP |
| Repositories | `backend/app/repositories/` | all SQL via SQLAlchemy (`crm.py`, `ops.py`, `workflow.py`) | be imported by agents directly |
| Core | `backend/app/core/` | config, llm, database, redis, security, logging, guardrails, observability | import from `agents/` (cycle) |
| Agents | `agents/` | the graph, its 13 step functions, 8 specialists, rules, prompts, messaging, resilience | talk to HTTP or the browser |
| Tools | `backend/app/tools/` | the 12 LangChain tools + the approval policy that gates them | be called without going through `registry.execute` |
| RAG | `rag/` | chunking, vector store, hybrid retriever, ingestion | know about FastAPI |
| Memory | `memory/` | the four scopes | be mixed with retrieval logic |
| Integrations | `integrations/` | Protocols + mock adapters + fault injection + MCP | be required for the demo to run |

Import direction is one-way: `api → services → repositories → models`, and `agents / rag / memory /
integrations → app.core`. `main.py` imports `agents.checkpointer` **inside** the lifespan function, not at
module level, for the same reason.

## 4. The three action classes

Everything the system can do falls into one of three buckets, and the bucket decides the control:

```text
                         ┌──────────────────────────────┐
   read-only  ──────────▶│ execute immediately          │  get_company, get_crm_history,
                         │ (ToolPolicy default)         │  research_company, search_knowledge,
                         └──────────────────────────────┘  list_calendar_slots, list_open_tasks

   internal side effect ─▶ execute immediately, audit it    create_task, generate_document

   external side effect ─▶ ToolPolicy.requires_approval     send_email, update_crm_record,
                           → ToolResult(approval_required)  create_meeting
                           → graph interrupt() → human
```

`backend/app/tools/policy.py::needs_approval` returns `True` for **unknown** tool names, so the default is
refusal, not execution.

## 5. Key design decisions

| Decision | Alternative | Why this one |
|---|---|---|
| `interrupt()` + a SQLite-**file** checkpointer | keep the paused run in memory / a queue message | a human may take days; the backend will restart before then |
| `thread_id = workflow_run_id` | a synthetic thread id | one id joins the API row, the checkpoint, the events, the audit log and the UI |
| The DB row is a *projection* of graph state (`to_workflow_run`) | let the UI read the checkpoint | the checkpoint is LangGraph's private format; the projection is the frozen API contract |
| Deterministic `agents/rules.py` under every LLM judgement | trust the model | spam must never become a meeting, and the demo runs on `LLM_PROVIDER=fake` |
| Typed `AgentMessage` rows instead of a chat transcript | agents "talking" | messages are inspectable, storable and testable; transcripts are neither |
| One `run_with_recovery` wrapper for every external call | try/except per call site | retries, fallbacks and manual escalation are recorded identically everywhere |
| Fault injection in the **mock adapters**, flagged in Redis per run | monkeypatching in tests only | students can trigger a real outage from the UI |
| Approval requests are single-use rows, decided once (`409` afterwards) | idempotent re-approval | an approval is a human decision, not a retryable request |

## Files to open

- `backend/app/main.py` – app factory and lifespan
- `agents/graph.py` – `GRAPH_NODES`, `GRAPH_EDGES`, `build_graph()`, `compile_with()`
- `backend/app/services/workflow_service.py` – `start_workflow`, `_drive`, `_handle_interrupt`, `resume_workflow`
- `agents/state.py` – `OperationsState`, `STEP_ORDER`, `to_workflow_run`
- `integrations/protocols.py` and `backend/app/tools/policy.py`
- `docs/API_CONTRACT.md`

## Command to run

```bash
make backend          # :8002
curl -s localhost:8002/health/ready | python -m json.tool
```

## What students should observe

Locally, with everything offline:

```json
{
    "status": "ready",
    "checks": {
        "database":     {"status": "ok", "detail": "sqlite"},
        "redis":        {"status": "ok", "detail": "fake"},
        "vector_store": {"status": "ok", "detail": "memory (44 chunks)"},
        "llm":          {"status": "ok", "detail": {"llm_provider": "fake", "llm_model": "fake-chat", "...": "..."}},
        "integrations": {
            "crm":      {"status": "ok", "detail": "mock"},
            "email":    {"status": "ok", "detail": "mock"},
            "calendar": {"status": "ok", "detail": "mock"}
        }
    }
}
```

Under `docker compose up` the same endpoint reports `"redis": "real"` and
`"vector_store": "qdrant http://qdrant:6333"`. **Same code, different adapters** – that is what the
Protocols buy you. Note that `integrations` is a *nested* object; the frontend depends on that
(`docs/FRONTEND_ASSUMPTIONS.md` item 7).

## Modification students can try

Start the backend, `POST /inbox/{id}/process` an email, wait for `waiting_for_approval`, then **stop the
backend**, start it again and approve. The run continues in the new process, from the same node, with the
same `workflow_run_id`. Nothing in the code notices the restart – the checkpoint did the work.

## Common errors

- Importing `agents.*` from `app.core.*` → circular import. Core is the bottom layer.
- Calling the graph inline from a router (blocking the request) instead of `BackgroundTasks`.
- Forgetting `close_checkpointer()` in a script → the `aiosqlite` worker thread is non-daemon and the
  process prints its result and then hangs forever.
- Two servers on port 8002 (a container plus a local uvicorn) answering different data; `docker ps` first.

## Production extension

Move graph execution out of the web process into a worker (Celery / Cloud Tasks / SQS consumer) reading
the same `workflow_runs` table, and switch to `langgraph-checkpoint-postgres` so **any** worker can resume
**any** paused approval. The API and the UI do not change – that is the point of keeping the pause in a
store rather than in a process.
