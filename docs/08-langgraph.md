# 08 – LangGraph: State, 13 Steps, Conditional Routing, `interrupt()` and Durable Checkpointing

## What are we building?

The orchestration layer in `agents/graph.py`: a `StateGraph` over `OperationsState` with **13 steps**,
five conditional edges, and a human-in-the-loop pause that is **persisted to disk** — so a run can stop
at the approval gate on Tuesday and continue in a completely different process on Thursday.

## Why?

This is Project 3's signature lesson. Everything else — the tools, the agents, the memory — exists in some
form in the other two projects. What only exists here is a workflow that **stops in the middle of a
business process, gives up its process, and comes back correctly**. A pause that lives in RAM is a demo;
a pause that lives in a checkpoint store is a product.

## Which concept does it teach?

Typed state with reducers, partial updates, conditional edges as ordinary Python functions,
`interrupt()` / `Command(resume=...)` as the human-in-the-loop primitive, and durability as an
architectural property rather than a feature.

---

## 1. The graph

```text
START
 ↓
lead_received            supervisor: load the lead, mark it "researching", start working memory
 ↓
understand_inquiry       email_agent: classify + summarise + injection scan
 ├── bad input ─────────────────────────────────────────────────────► END (needs_intervention)
 ├── spam ──────────────────────────────────────────────┐
 ↓                                                      │
research_company         research_agent (mock fixture)  │
 ↓                                                      │
knowledge_lookup         knowledge_agent (RAG)          │
 ↓                                                      │
crm_check                crm_agent + memory recall      │
 ↓                                                      ▼
qualify_lead ─────────────── ignore ────────────► memory_update
 ↓                                                      ▲
draft_response           email_agent + approval_decision│
 ├── no approval needed ──────────────────────┐         │
 ↓                                            │         │
approval  ⏸  interrupt()  ── rejected ────────┼─────────┤
 ↓ approved                                   │         │
crm_update ◄──────────────────────────────────┘         │
 ↓                                                      │
create_follow_up ─────── not a meeting lead ────────────┤
 ↓                                                      │
schedule_meeting ───────────────────────────────────────┘
                                                        ↓
                                                  memory_update
                                                        ↓
                                                    completed → END
```

The **13 step ids** — these are exactly the values in `completed_steps` / `current_step`, the ids in
`GET /api/v1/agents`, the keys of `steps{}`, and the steps the UI renders
(`docs/FRONTEND_ASSUMPTIONS.md` item 1 and `frontend/components/workflows/WorkflowSteps.tsx::STEP_ORDER`):

```text
lead_received, understand_inquiry, research_company, knowledge_lookup, crm_check, qualify_lead,
draft_response, approval, crm_update, create_follow_up, schedule_meeting, memory_update, completed
```

One list, `agents/state.py::STEP_ORDER`, carries the id, the UI label and the owning agent:

```python
STEP_ORDER: list[tuple[str, str, str | None]] = [
    ("lead_received", "Lead received", "supervisor"),
    ("understand_inquiry", "Understand inquiry", "email_agent"),
    ...
    ("approval", "Human approval", None),     # no agent - a human owns this step
    ...
]
```

`tests/workflow/test_graph.py::test_graph_compiles_with_exactly_the_contract_nodes` asserts the compiled
graph's node set equals `STEP_NAMES`, and `test_graph_description_is_what_the_agents_page_renders` asserts
there are exactly **17 edges** — so the graph, the state module, the API and the frontend cannot drift
apart silently.

## 2. State (`agents/state.py`)

```python
class OperationsState(TypedDict, total=False):
    # identity
    workflow_run_id: str
    lead: dict[str, Any]
    email: dict[str, Any] | None
    triggered_by: str | None
    injected_fault: str | None

    # understanding
    injection_scan: dict[str, Any]
    inquiry: dict[str, Any] | None          # EmailUnderstanding
    inquiry_summary: str | None

    # investigation
    research: dict[str, Any] | None
    knowledge_evidence: list[dict[str, Any]]
    crm_snapshot: dict[str, Any] | None
    memory_recall: dict[str, Any] | None

    # decision
    qualification: dict[str, Any] | None
    drafted_reply: dict[str, Any] | None

    # human-in-the-loop
    approval_gate: dict[str, Any] | None    # {required, actions, risk_level}
    approval_status: str                    # not_required | pending | approved | rejected
    approval_request_id: str | None
    approval_decision: dict[str, Any] | None

    # actions
    crm_updates: list[dict[str, Any]]
    follow_up_task_id: str | None
    meeting_id: str | None
    memory_notes: list[str]

    working_memory: dict[str, Any]

    # bookkeeping (accumulating)
    steps: Annotated[dict[str, Any], merge_steps]
    agent_messages: Annotated[list[dict[str, Any]], operator.add]
    retries: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    completed_steps: Annotated[list[str], operator.add]
    token_usage: Annotated[dict[str, Any], merge_usage]
    current_step: str | None
    status: str
    started_at: str
    finished_at: str | None
    duration_ms: int | None
```

Every step returns a **partial** dict; LangGraph merges it. Six fields accumulate through explicit
reducers — four `operator.add` lists, `merge_usage` for tokens, and one custom one:

```python
def merge_steps(a: dict | None, b: dict | None) -> dict:
    """Reducer: later step records override earlier ones, key by step name."""
    merged = dict(a or {})
    merged.update(b or {})
    return merged
```

`steps` is a **dict keyed by step name**, not a list, precisely so a step can be written twice (`running`
then `completed`, or `pending` then `skipped`) without duplicating. `ordered_steps()` turns it back into
the ordered array the API returns, and `to_workflow_run()` projects the whole state onto the frozen
`WorkflowRun` contract.

## 3. Conditional routing

Five ordinary Python functions, each testable without running the graph
(`tests/workflow/test_graph.py`, 9 tests, none of which executes a workflow):

```python
def route_after_understand(state) -> str:
    if state.get("status") == "needs_intervention":
        return "end"
    if (state.get("inquiry") or {}).get("classification") == "spam":
        return "qualify_lead"          # skip research / knowledge / CRM for spam
    return "research_company"

def route_after_qualify(state) -> str:
    step = (state.get("qualification") or {}).get("recommended_next_step")
    return "memory_update" if step == "ignore" else "draft_response"

def route_after_draft(state) -> str:
    return "approval" if state.get("approval_status") == "pending" else "crm_update"

def route_after_approval(state) -> str:
    return "crm_update" if state.get("approval_status") == "approved" else "memory_update"

def route_after_follow_up(state) -> str:
    step = (state.get("qualification") or {}).get("recommended_next_step")
    return "schedule_meeting" if step == "book_meeting" else "memory_update"
```

Steps that are jumped over are not silently missing — `agents/nodes/common.py::skipped_steps` marks them
`skipped` when the graph converges at `qualify_lead` or `memory_update`, so the UI shows a complete
13-row process with `–` next to the ones that were not needed.

## 4. `interrupt()` — the pause

```python
# agents/nodes/approval.py
async def approval(state: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "type": "approval_request",
        "workflow_run_id": state["workflow_run_id"],
        "lead_id": lead.get("id"),
        "company_name": lead.get("company_name"),
        "actions": gate.get("actions", []),
        "risk_level": gate.get("risk_level", "medium"),
        "draft_reply": {"to": ..., "subject": ..., "body": ...},
        "qualification": state.get("qualification"),
    }
    decision = interrupt(payload)      # <- the graph stops here until Command(resume=...)

    # everything below runs ONLY after a human decided
    approved = bool(decision.get("approved"))
    if decision.get("edited_reply"):
        draft = {**draft, **decision["edited_reply"], "edited_by_human": True}
    if approved and "send_email" in gate.get("actions", []):
        result = await registry.execute("send_email", args, approved=True)
```

The docstring carries the rule students always break first:

> *Everything before `interrupt()` re-runs on resume, so keep it tiny.*

That is not a style preference. `Command(resume=...)` re-executes the node from the top; the `interrupt`
call returns the decision instead of pausing again. Any side effect placed **above** it happens twice.

On the service side, `workflow_service._handle_interrupt` turns the pause into a product state:

```python
snapshot = await graph.aget_state(config)
if not snapshot.next:
    return None
interrupts = [i for task in snapshot.tasks for i in getattr(task, "interrupts", ())]
payload = interrupts[0].value
...
approval = await repo.create_approval(db, workflow_run_id=..., action_type=..., payload={...}, risk_level=...)
state.update({"status": "waiting_for_approval", "approval_status": "pending",
              "approval_request_id": approval.id, "current_step": "approval",
              "steps": {..., "approval": {..., "status": "waiting"}}})
await _persist(state)
```

and `resume_workflow` feeds the human's decision back in:

```python
final = await _drive(graph, Command(resume=decision), config)
```

## 5. Durable checkpointing — the signature lesson

```python
# agents/checkpointer.py
async def make_checkpointer(path: str | None = None) -> BaseCheckpointSaver:
    path = path or settings.checkpoint_db_path
    if path == ":memory:":
        return InMemorySaver()
    import aiosqlite
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = await aiosqlite.connect(path)
    saver = AsyncSqliteSaver(conn)
    await saver.setup()
    return saver
```

```python
_compiled = build_graph().compile(checkpointer=await get_checkpointer())
config = {"configurable": {"thread_id": workflow_run_id}}
```

Three decisions make the pause durable:

1. **`CHECKPOINT_DB_PATH` defaults to a file** (`./data/checkpoints.db`), not `:memory:`. Projects 1 and 2
   can get away with an in-memory saver; this one cannot, because a human is in the loop.
2. **`thread_id = workflow_run_id`.** The id in the URL, in the database row, in the audit log and in the
   checkpoint store are the same string. Resuming needs nothing but that id.
3. **Nothing else holds the pause.** No open connection, no pending coroutine, no queue message with a
   visibility timeout. The process that started the run may be gone.

Unlike projects 1 and 2, `tests/conftest.py` also points the tests at a real SQLite **file**:

```python
CHECKPOINT_PATH = (_TMP / "checkpoints.db").as_posix()
...
"CHECKPOINT_DB_PATH": CHECKPOINT_PATH,
```

with the comment: *"project 3's headline feature is a durable, resumable workflow"*.

### The test that proves it

`tests/workflow/test_durable_resume.py::test_a_paused_run_is_resumed_by_a_brand_new_graph_instance`
pauses a run, then throws away everything except the file:

```python
run = await _pause_a_run(EMAIL_IDS["pioneer"])

# --- simulate a backend restart: new connection, new saver, new compiled graph ---
fresh_saver = await make_checkpointer(checkpoint_path)
fresh_graph = compile_with(fresh_saver)

snapshot = await fresh_graph.aget_state({"configurable": {"thread_id": run["id"]}})
assert snapshot.next == ("approval",), "the fresh graph must see the pause"
assert snapshot.values["lead"]["id"] == run["lead_id"]
assert snapshot.values["drafted_reply"]["subject"]

await workflow_service.resume_workflow(run["id"], {..., "edited_reply": {...}}, graph=fresh_graph)

final = await workflow_service.get_workflow_state(run["id"])
assert final["status"] == "completed"
assert final["drafted_reply"]["subject"] == "Re: Integrate for HL7 feeds"   # the human's edit was used
assert final["crm_updates"] and final["follow_up_task_id"]
assert final["id"] == run["id"], "the same workflow run id continued - not a new run"
```

`compile_with(checkpointer)` exists in `agents/graph.py` for exactly this purpose — a fresh compiled graph
bound to a fresh saver, which is what a restarted process has. The last assertion is the one to read
aloud: **the same run continued; a new one was not started.**

The suite also proves the two edges around it: `test_checkpointer_writes_to_a_real_file` (the file exists
and is non-empty) and `test_resuming_a_finished_run_is_rejected` (`snapshot.next` is empty ⇒
`ValueError: workflow is not waiting for approval`).

### Closing the checkpointer

```python
async def close_checkpointer() -> None:
    """TEACHING POINT: `aiosqlite` runs the database on a background *non-daemon*
    thread. If nobody closes the connection the interpreter refuses to exit once
    the event loop finishes, so scripts appear to hang after printing their result."""
```

Called from the FastAPI lifespan, from `scripts/run_demo.py`, from `scripts/simulate_failure.py`, from
`tests/conftest.py` and from the evaluation harness. Every script that opens it, closes it.

## Files to open

- `agents/graph.py` – `build_graph`, `GRAPH_NODES`, `GRAPH_EDGES`, `compile_with`, `graph_description`
- `agents/state.py` – `OperationsState`, `STEP_ORDER`, `merge_steps`, `to_workflow_run`
- `agents/nodes/approval.py` – `interrupt()` and everything that must stay below it
- `agents/checkpointer.py`
- `backend/app/services/workflow_service.py` – `_drive`, `_handle_interrupt`, `resume_workflow`
- `tests/workflow/test_durable_resume.py`, `tests/workflow/test_graph.py`

## Command to run

```bash
.venv/Scripts/python.exe -m pytest tests/workflow/test_durable_resume.py -v
make demo                                  # pause -> approve -> continue, in one process
```

And the real thing — pause in one process, resume in another:

```bash
# terminal 1
make backend
# terminal 2
TOKEN=$(curl -s -X POST localhost:8002/api/v1/auth/demo-login -H 'Content-Type: application/json' \
        -d '{"role":"operator"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
EID=$(curl -s localhost:8002/api/v1/inbox -H "Authorization: Bearer $TOKEN" \
      | python -c "import sys,json;print(json.load(sys.stdin)[0]['id'])")
curl -s -X POST localhost:8002/api/v1/inbox/$EID/process -H "Authorization: Bearer $TOKEN"
# wait for waiting_for_approval, then KILL terminal 1 (Ctrl-C) and start `make backend` again
WID=$(curl -s "localhost:8002/api/v1/workflows?status=waiting_for_approval" -H "Authorization: Bearer $TOKEN" \
      | python -c "import sys,json;print(json.load(sys.stdin)['items'][0]['id'])")
AID=$(curl -s localhost:8002/api/v1/workflows/$WID -H "Authorization: Bearer $TOKEN" \
      | python -c "import sys,json;print(json.load(sys.stdin)['approval_request_id'])")
curl -s -X POST localhost:8002/api/v1/approvals/$AID/approve -H "Authorization: Bearer $TOKEN" \
     -H 'Content-Type: application/json' -d '{"note":"approved after a backend restart"}'
```

## What students should observe

```text
tests/workflow/test_durable_resume.py::test_checkpointer_writes_to_a_real_file PASSED                [ 25%]
tests/workflow/test_durable_resume.py::test_in_memory_checkpointer_is_available_for_unit_tests PASSED [ 50%]
tests/workflow/test_durable_resume.py::test_a_paused_run_is_resumed_by_a_brand_new_graph_instance PASSED [ 75%]
tests/workflow/test_durable_resume.py::test_resuming_a_finished_run_is_rejected PASSED               [100%]

4 passed in 1.61s
```

And over HTTP, after the backend has been killed and restarted:

```text
=== run 8df612c1-115b-4e01-a33f-15cd21e8bf13 after restart ===
waiting_for_approval | approval | pending

=== approving in the NEW process ===
workflow: 8df612c1-115b-4e01-a33f-15cd21e8bf13
status: completed | approval: approved
crm_updates: [('lead', 'applied'), ('company', 'applied')]
follow_up_task_id: 1d6e4004-b46a-49cb-8f64-34aeca0b38b9 | meeting_id: None
```

Same run id, new process, and the CRM update, the reply and the follow-up all happened *after* the
restart. Delete `data/checkpoints.db` between the two steps and the approve call fails with
`workflow is not waiting for approval` — which is the cleanest possible demonstration of where the pause
actually lives.

## Modification students can try

1. Set `CHECKPOINT_DB_PATH=:memory:` in `.env`, restart the backend, pause a run, restart again, and try
   to approve. It fails. Then set it back to a file and repeat. **One environment variable is the
   difference between a demo and a product.**
2. Move a side effect above `interrupt()` in `agents/nodes/approval.py` — e.g. put the
   `registry.execute("send_email", ...)` call before it — and watch the email get "sent" *before* anyone
   approved, and then again after. That is the re-execution rule, felt rather than read.
3. Add a second gate: a `legal_review` step between `draft_response` and `approval` for leads above
   $500k, with its own `interrupt()`. You will need a new step id in `STEP_ORDER`, a node, an edge, a
   routing function and a matching entry in the frontend's `STEP_ORDER`.

## Common errors

- Returning the *whole* state from a node instead of a partial update — `agent_messages`, `retries`,
  `errors` and `completed_steps` then double up on every step.
- Putting a side effect above `interrupt()` (see above). Everything above it re-runs.
- Forgetting `thread_id` in the config, or using a different one on resume → LangGraph starts a brand-new
  run and the pause is orphaned.
- Not calling `close_checkpointer()` in a script → it prints its result and hangs. The comment in
  `agents/checkpointer.py` explains why.
- `graph.aget_state(config).next` empty on a run you believe is paused → it already finished, or someone
  cancelled it; `cancel_workflow` also rejects the pending approval.
- Adding a step id to the frontend's `STEP_ORDER` that the backend never emits → the row sits at
  "Pending" for ever.

## Production extension

Swap `AsyncSqliteSaver` for `langgraph-checkpoint-postgres` pointed at Supabase, so any worker in any
container can resume any paused approval — the comment at the top of `agents/checkpointer.py` says exactly
that. Then add a reaper that finds runs `waiting_for_approval` older than N days and escalates or cancels
them, because in production the thing that actually breaks is not the pause: it is the human who never
comes back.
