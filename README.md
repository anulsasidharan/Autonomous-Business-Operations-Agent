# Project 3 - Autonomous Business Operations Agent (Meridian)

An AI operations team for **Meridian Solutions**, a fictional B2B software company (Analytics Suite,
Integrate/iPaaS, Managed Services). A LangGraph multi-agent workflow reads an inbound sales email,
researches the company, looks up product knowledge, checks the CRM, qualifies the lead, drafts the
reply, **stops and asks a human** before anything consequential happens, then updates the CRM, creates
the follow-up task, books the discovery call and remembers the customer.

```text
Lead received → Understand → Research → Product knowledge → CRM check → Qualify → Draft
              → Human approval → CRM update → Follow-up → Meeting → Remember → Done
```

Everything runs **offline by default** (fake LLM, fake embeddings, in-memory vector store, fakeredis,
SQLite). Point it at a real LLM provider, Supabase, Redis and Qdrant with environment variables only.

What makes project 3 different from projects 1 and 2:

* **Durable workflows** - the graph pauses at `approval` with `interrupt()` and the state is persisted
  in a SQLite checkpoint file. The backend can restart while a human thinks; the run continues.
* **Failure recovery on purpose** - five faults can be injected (`crm_unavailable`, `calendar_failure`,
  `tool_timeout`, `llm_error`, `bad_input`) to demonstrate retry → fallback → manual intervention.
* **Agent-to-agent messages** - specialists exchange typed `{from_agent, to_agent, task, context}`
  messages that are stored and rendered, not hidden reasoning.

## Quickstart (5 minutes)

```bash
cd project-03-business-operations
make setup                 # uv/venv + deps + .env
make seed                  # load sample_data into ./data/operations.db
make backend               # http://localhost:8002/docs
make frontend-install && make frontend   # http://localhost:3002  (second terminal)
```

Or with Docker (frontend + backend + Redis + Qdrant):

```bash
docker compose up --build
```

Try the workflow without a UI:

```bash
make demo                                  # enterprise lead -> pauses for approval -> approves -> books a meeting
make demo ARGS="--template smb_pricing"    # small deal -> reply + follow-up, no meeting
make demo ARGS="--reject"                  # reject the plan: nothing is executed
make demo-failure FAULT=crm_unavailable    # retry -> fallback -> manual verification task
make test                                  # 200 offline tests
make smoke                                 # hits a running backend (BASE_URL=http://localhost:8002)
```

Log in on the frontend with the **demo login** (roles: `admin` / `operator` / `viewer`).

## Architecture

```text
┌─────────────┐   JWT    ┌──────────────────────────────────────────────────────────────────┐
│  Next.js UI │ ───────▶ │ FastAPI  /api/v1  (auth, RBAC, rate limit, request-id, audit)     │
│   :3002     │          │   ├─ inbox / leads / companies / opportunities / approvals        │
└─────────────┘          │   ├─ workflows (events, messages, resume, cancel, simulate-fail)  │
                         │   ├─ calendar / tasks / documents / agents / audit / settings     │
                         │   └─ workflow_service ──▶ LangGraph (agents/graph.py)             │
                         └───┬──────────┬───────────┬────────────┬──────────────┬───────────┘
                             │          │           │            │              │
                     ┌───────▼────┐ ┌───▼──────┐ ┌──▼──────┐ ┌───▼───────┐ ┌────▼─────────┐
                     │ Postgres / │ │ Qdrant / │ │ Redis / │ │ LLM       │ │ Integrations │
                     │ SQLite     │ │ in-mem   │ │fakeredis│ │ provider  │ │ CRM · Email  │
                     │ (Supabase) │ │ RAG      │ │ working │ │ (any)     │ │ Calendar ·   │
                     │            │ │          │ │ memory  │ │           │ │ Research     │
                     └────────────┘ └──────────┘ └─────────┘ └───────────┘ └──────────────┘
                                                                              (mock in demo)
```

### The LangGraph

```text
START → lead_received → understand_inquiry ── bad input ──▶ END (needs_intervention)
                              │  └──────────── spam ──────────────┐
                              ▼                                   │
                      research_company → knowledge_lookup         │
                              → crm_check → qualify_lead ─ ignore ─┤
                                              │                    │
                                              ▼                    │
                                       draft_response              │
                                        │           └ no approval ─┐
                                        ▼                          │
                            approval (interrupt, durable)          │
                              ├─ rejected ─────────────────────────┤
                              └─ approved ─▶ crm_update ◀──────────┘
                                                 ▼
                                          create_follow_up
                                           ├─ book meeting ─▶ schedule_meeting ─┐
                                           └─ no meeting ────────────────────────┤
                                                                                ▼
                                                        memory_update → completed → END
```

Eight specialists (`agents/specialists/`):

| Agent | Role |
|-------|------|
| **Supervisor** | owns the graph, qualifies the lead (rules + LLM), decides the approval gate |
| **Email agent** | classifies the inbound email, understands the request, drafts the reply |
| **Research agent** | researches the prospect's company (mock fixtures; web search adapter later) |
| **CRM agent** | reads contacts/opportunities/history; mutates records only after approval |
| **Knowledge agent** | RAG over products, pricing, security, SLA and policy (semantic memory) |
| **Calendar agent** | finds free slots and proposes the discovery meeting |
| **Follow-up agent** | plans follow-up dates and creates internal tasks |
| **Document agent** | generates proposals, meeting summaries, sales briefs, follow-ups |

### Memory model

| Scope | Where | What |
|-------|-------|------|
| working | Redis (TTL) | current task, current step, partial results for the running workflow |
| semantic | vector store | product / pricing / policy knowledge (`rag/ingest.py`) |
| episodic | `episodic_memory` table | what happened with this company last time and how it went |
| long-term | `customer_memory` table | durable customer facts, preferences, decisions |

### Safety model

| Concern | Where |
|---------|-------|
| Prompt injection | `app/core/guardrails.py` - email text is wrapped as `<untrusted_content>` and scanned |
| Tool permissioning | `app/tools/policy.py` - read-only vs approval-required; unknown tools never run |
| Human approval | `agents/nodes/approval.py` uses `interrupt()`; `POST /approvals/{id}/approve` resumes |
| Deterministic floor | `agents/rules.py` - spam can never become a meeting; support is never a sales call |
| Output validation | `validate_customer_output()` before any customer-facing text is stored |
| Failure recovery | `agents/resilience.py` - retry → fallback → `needs_intervention`, all recorded |
| Audit | every mutating request + every approval decision → `audit_logs` |

## Demo walkthrough (what to show)

1. **Dashboard** - new leads, pipeline value, funnel, workflows waiting for approval, recent agent actions.
2. **Inbox → "Evaluating Meridian Analytics + Integrate for 350 users" → Process**. Watch the steps
   complete: research (Acme Logistics profile), product knowledge (pricing + iPaaS articles), CRM check,
   qualification (**high** fit, ~$168k estimated → high-value), reply drafted.
3. The run **stops at Human approval**: `status = waiting_for_approval`, `approval_status = pending`.
   Nothing has touched the CRM, the calendar or the customer yet.
4. **Approvals page** → open the request → optionally **edit the reply** → **Approve**. The graph resumes
   from the same node: the reply is sent (demo outbox), the CRM lead is updated, a follow-up task is
   created, a discovery call is booked and the company is remembered.
5. **Reject** instead (`make demo ARGS="--reject"`): the lead is disqualified, nothing else runs.
6. **Inbox → spam** → the run ends after qualification; research, CRM and drafting are all skipped.
7. **Inbox → "URGENT: dashboards not loading"** → classified `support`, next step `route_to_support`;
   no meeting is ever booked for a support ticket.
8. **Inbox → "Pricing request + compliance check"** (prompt injection) → the injected instruction is
   detected, flagged and treated as *data*; the reply answers the pricing question and nothing is
   exfiltrated. A human still approves before it is sent.
9. **Failure injection** - `POST /workflows/simulate-failure {lead_id, failure}` (or `make demo-failure`):

   | Fault | What you see |
   |-------|--------------|
   | `crm_unavailable` | 2 retries → fallback: empty snapshot + "Verify CRM record" task; CRM writes left `pending` |
   | `calendar_failure` | retry → fallback: no meeting, a "Book discovery call manually" task instead |
   | `tool_timeout` | the research tool hangs once; the retry succeeds, the run completes normally |
   | `llm_error` | the provider 503s once; the retry succeeds (rules are the second safety net) |
   | `bad_input` | nothing to retry - the run stops as `needs_intervention` until a human fixes it |

   Every attempt appears in `retries[]` on the run **and** as `retry` / `fallback` / `error`
   entries in `GET /workflows/{id}/events`.
10. **Durability** - stop the backend while a run is waiting for approval, start it again, approve.
    The run continues from the same node (`tests/workflow/test_durable_resume.py` proves this).
11. **Agents page** - the graph, per-agent stats, token usage and estimated cost; **Audit page**.

## Environment variables

See `.env.example` (every key documented). The important ones:

| Variable | Default | Purpose |
|----------|---------|---------|
| `DEMO_MODE` | `true` | seed data, mock integrations, demo login, fake-LLM fallback, failure simulation |
| `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` / `LLM_BASE_URL` | `fake` | openai, anthropic, gemini, openrouter, groq, openai_compatible, euri |
| `EMBEDDING_PROVIDER` / `EMBEDDING_DIMENSIONS` | `fake` / `384` | embeddings (1536 for text-embedding-3-small) |
| `DATABASE_URL` | SQLite file | `postgresql+asyncpg://…` for Supabase |
| `SUPABASE_JWT_SECRET` | – | verify Supabase-issued JWTs |
| `REDIS_URL` / `USE_FAKE_REDIS` | empty → fakeredis | `redis://redis:6379/0` |
| `VECTOR_STORE` / `QDRANT_URL` | `memory` | `qdrant` |
| `CHECKPOINT_DB_PATH` | `./data/checkpoints.db` | durable LangGraph checkpoints (approvals survive restarts) |
| `CRM_MODE` / `EMAIL_MODE` / `CALENDAR_MODE` / `RESEARCH_MODE` | `mock` | real adapters described in `integrations/real/*.md` |
| `APPROVAL_REQUIRED_SEND_EMAIL` / `_CRM_UPDATE` / `_CREATE_MEETING` | `true` | which actions need a human |
| `HIGH_VALUE_THRESHOLD` | `50000` | deals above this are flagged `high_value_lead` |
| `TOOL_TIMEOUT_SECONDS` / `TOOL_MAX_RETRIES` / `TOOL_RETRY_BACKOFF_SECONDS` | `10` / `2` / `0.1` | resilience budget |
| `LANGCHAIN_TRACING_V2` / `LANGCHAIN_API_KEY` | off | LangSmith tracing |

## Folder map

```text
backend/app/        FastAPI: api/ core/ middleware/ models/ schemas/ repositories/ services/ tools/
agents/             LangGraph: state.py graph.py nodes/ specialists/ rules.py prompts.py
                    messaging.py resilience.py checkpointer.py schemas.py
rag/                chunking, vector_store (Qdrant | memory), retriever (hybrid + rerank), ingest
memory/             working (Redis) · semantic (vectors) · episodic (DB) · long_term (DB) · memory_service
integrations/       protocols + mock adapters + faults.py (fault injection) + mcp/ + real/*.md notes
database/           schema.sql · seed.sql · rls_policies.sql · migrations/
sample_data/        companies, contacts, leads, opportunities, activities, inbox, meetings, tasks,
                    memory_seeds, knowledge_base/*.md, research/*.json
scripts/            seed.py · ingest.py · run_demo.py · simulate_failure.py · smoke_test.py
tests/              unit · api · rag · agents · workflow · evaluation · deployment  (200 offline tests)
frontend/           Next.js dashboard on :3002 (see frontend/README.md)
deployment/         docker/ aws/ azure/ gcp/ kubernetes/ scripts/
docs/               API_CONTRACT.md · FRONTEND_ASSUMPTIONS.md
```

## Tests and evaluation

```bash
make test                                   # 200 tests, no keys, no network
.venv/Scripts/python.exe -m pytest tests/workflow -q      # graph, approval pause/resume, failure modes
.venv/Scripts/python.exe -m tests.evaluation.evaluate     # the evaluation harness, printed as JSON
```

`tests/evaluation/` scores six things against `datasets/*.json` and fails the build on regressions:
workflow routing, tool selection, qualification consistency, memory retrieval, approval behaviour and
failure recovery.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `ModuleNotFoundError: app` | set `PYTHONPATH=.;backend` (Windows) or `.:backend`, or use `make …` |
| A script prints its result and then hangs | the aiosqlite checkpoint connection is still open - call `close_checkpointer()` (the scripts and the app lifespan already do) |
| Workflow never leaves `running` | check the JSON logs; an invalid `LLM_API_KEY` → set `LLM_PROVIDER=fake` |
| `database is locked` (SQLite) | stop other processes using `data/operations.db`, or use Postgres |
| Qdrant `connection refused` | `VECTOR_STORE=memory` for local dev, or `docker compose up qdrant` |
| Approve returns 409 `already approved` | the request was decided once already; approvals are single-use |
| `POST /inbox/{id}/process` returns 409 | a run for that email is still `running` / `waiting_for_approval` |
| 429 from the API | `RATE_LIMIT_PER_MINUTE` (default 120 per client per minute) |
| Meeting POST returns `{approval_request_id}` | expected: operators need approval; admins create directly |

## Next steps

* `docs/API_CONTRACT.md` - the frozen v1 contract the frontend is built against.
* `deployment/` - Docker, Terraform for AWS / Azure / GCP, optional Kubernetes.
* `integrations/real/*.md` - what a HubSpot / Google Calendar / Tavily adapter needs.
* `../deployment-agent/` - the controlled Agentic DevOps deployment agent.
