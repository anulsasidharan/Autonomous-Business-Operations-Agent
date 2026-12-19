# 16 – Observability: Events, Correlation Ids, Retries, Tokens and Cost

## What are we building?

Three layers of visibility — structured JSON logs with two correlation ids, a `workflow_events` table
written by a `WorkflowTracer`, and optional LangSmith tracing — plus an explicit rule about what is **not**
exposed.

## Why?

When a run does something a salesperson does not expect, "the LLM was wrong" is not a diagnosis. You need
to see which step ran, which tool was called with which arguments, what it returned, how many attempts it
took, who approved what, how long each step took and what it cost. For an agent that *acts*, the event
stream is not a debugging aid — it is the record of what the business did.

## Which concept does it teach?

Observability for AI systems: correlate everything by id, record **decisions, tool calls and evidence**
rather than reasoning, treat retries and fallbacks as first-class events, and measure token cost per run
the way you measure latency.

---

## 1. Structured logs and two correlation ids

```python
# backend/app/core/logging.py
request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
workflow_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("workflow_id", default=None)
```

Every line is JSON and carries both:

```json
{"ts": "2026-09-10T11:08:01", "level": "INFO", "logger": "app.main",
 "message": "Meridian Operations Agent ready (demo_mode=True, llm=fake)",
 "request_id": null, "workflow_id": null}
```

`RequestIdMiddleware` sets `request_id` (honouring an inbound `X-Request-ID`) and returns it on the
response; `WorkflowTracer.__init__` sets `workflow_id`. Two ids because this system has two lifetimes: an
HTTP request lasts milliseconds, a workflow run can last days. The interesting case is where they overlap —
the approve request:

```text
{"logger":"http",     "request_id":"abfcf472104b4978", "workflow_id":null,
 "method":"POST","path":"/api/v1/approvals/4b81a685-.../approve","status":200,"duration_ms":4380}

{"logger":"workflow", "request_id":"abfcf472104b4978", "workflow_id":"8df612c1-115b-4e01-a33f-15cd21e8bf13",
 "message":"approval_resolved","step":"approval","detail":"Human approved the plan: approved after a backend restart"}

{"logger":"workflow", "request_id":"abfcf472104b4978", "workflow_id":"8df612c1-...",
 "message":"tool_called","step":"approval","tool":"send_email","duration_ms":0,"detail":"send_email: sent (demo outbox)"}

{"logger":"workflow", "request_id":"abfcf472104b4978", "workflow_id":"8df612c1-...",
 "message":"tool_called","step":"crm_update","tool":"update_crm_record","duration_ms":118,"detail":"update_crm_record: applied"}
```

One request id ties **the human's click** to every side effect that click caused — the email, both CRM
writes, the follow-up task. That is what an auditor asks for.

`log_event(logger, "tool_called", tool=..., duration_ms=..., detail=...)` is the convenience wrapper; the
extra keys land at the top level of the JSON line, not stringified into the message.

## 2. The workflow event stream

`WorkflowTracer` (`backend/app/core/observability.py`) is one context manager and four helpers:

```python
@asynccontextmanager
async def step(self, name: str):
    """`async with tracer.step("crm_check"): ...` records start/finish/duration."""
    start = time.perf_counter()
    await self.record("step_started", f"{name} started", step=name)
    try:
        yield
    except Exception as exc:
        await self.record("error", f"{name} failed: {exc}", step=name, duration_ms=ms); raise
    await self.record("step_completed", f"{name} completed", step=name, duration_ms=ms)

async def tool_call(self, tool, arguments, result_summary, duration_ms, step=None): ...
async def llm_call(self, step, usage, duration_ms, purpose=""): ...
async def retry(self, step, tool, attempt, error): ...
async def fallback(self, step, tool, description): ...
```

Eleven event types, and the last four are what make this project's observability different:

| Event type | Emitted by | Says |
|---|---|---|
| `step_started` / `step_completed` | `tracer.step(...)` | the process moved |
| `llm_called` | every specialist, via the node | which model call, which purpose, how many tokens |
| `tool_called` | `tracer.tool_call(...)` | which tool, which arguments, what came back, how long |
| `agent_message` | `agents/messaging.py` | one specialist delegated to another |
| `approval_requested` | `workflow_service._handle_interrupt` | the run paused, and for which actions |
| `approval_resolved` | `agents/nodes/approval.py` | who decided, approved or not, was the reply edited |
| **`retry`** | `run_with_recovery` | attempt N failed with this error |
| **`fallback`** | `run_with_recovery` | we gave up and degraded, deliberately |
| `error` | anywhere | including "manual intervention required" |
| `workflow_completed` | `agents/nodes/completed.py` | final status and approval outcome |

A real slice, in order, from an enterprise run:

```text
step_started    | lead_received       | lead_received started                                    | None
step_completed  | lead_received       | lead_received completed                                  | 131
step_started    | understand_inquiry  | understand_inquiry started                               | None
llm_called      | understand_inquiry  | LLM call (email classification) - 434 tokens             | 1
step_completed  | understand_inquiry  | understand_inquiry completed                             | 335
step_started    | research_company    | research_company started                                 | None
agent_message   | research_company    | supervisor -> research_agent: research_company           | None
tool_called     | research_company    | research_company: provider=mock ok=True                  | 1
llm_called      | research_company    | LLM call (research summary) - 417 tokens                 | 2
step_completed  | research_company    | research_company completed                               | 398
step_started    | knowledge_lookup    | knowledge_lookup started                                 | None
agent_message   | knowledge_lookup    | supervisor -> knowledge_agent: find_product_knowledge    | None
tool_called     | knowledge_lookup    | search_knowledge: 4 snippets                             | 5
step_completed  | knowledge_lookup    | knowledge_lookup completed                               | 222
step_started    | crm_check           | crm_check started                                        | None
agent_message   | crm_check           | research_agent -> crm_agent: check_existing_relationship | None
tool_called     | crm_check           | get_crm_history: relationship=True opportunities=0       | 7
step_completed  | crm_check           | crm_check completed                                      | 239
step_started    | qualify_lead        | qualify_lead started                                     | None
llm_called      | qualify_lead        | LLM call (lead qualification) - 540 tokens               | 0
step_completed  | qualify_lead        | qualify_lead completed                                   | 171
```

Two properties worth naming:

- **Telemetry never breaks the workflow.** `record()` wraps its database write in `try/except` with the
  comment *"never let telemetry break the workflow"*.
- **Payloads are trimmed.** `_safe_payload` keeps them JSON-serialisable, truncates anything over 20 kB to
  a 2 kB preview, and messages are cut at 2000 characters. Observability that grows without bound becomes
  an outage of its own.

`GET /api/v1/workflows/{id}/events` serves this stream (up to 300 rows, oldest first) to the Events tab on
the workflow screen.

## 3. Resilience is telemetry, not a log line

`retries[]` on the run and the `retry` / `fallback` events are the same story told twice — once as state
the UI renders, once as an append-only event stream:

```json
[
  {"step": "crm_check", "attempt": 1, "error": "ConnectionError: ConnectionError: CRM API unreachable (HTTP 503)", "outcome": "retried"},
  {"step": "crm_check", "attempt": 2, "error": "ConnectionError: ConnectionError: CRM API unreachable (HTTP 503)", "outcome": "retried"},
  {"step": "crm_check", "attempt": 3, "error": "ConnectionError: ConnectionError: CRM API unreachable (HTTP 503)", "outcome": "fallback"}
]
```

Three `outcome` values, and each one means something different operationally:

| `outcome` | Meaning | What an on-call engineer should do |
|---|---|---|
| `retried` | transient, we tried again | nothing, unless the rate rises |
| `fallback` | we degraded on purpose and told a human | check the manual task queue |
| `manual` | no fallback existed; the run needs intervention | look at `needs_intervention` runs |

`tests/workflow/test_failure_modes.py` asserts on both representations, so they cannot drift.

## 4. Tokens and cost

`usage_from_message()` in `backend/app/core/llm.py` extracts prompt/completion tokens and multiplies by
`PRICE_PER_1M_TOKENS` to produce `estimated_cost_usd`. `merge_usage` is the state reducer, so the run total
accumulates automatically as steps complete:

```python
token_usage: Annotated[dict[str, Any], merge_usage]
```

A completed run reports:

```text
token_usage {'prompt_tokens': 1631, 'completion_tokens': 600, 'total_tokens': 2231, 'estimated_cost_usd': 0.0}
duration_ms 58643
```

Zero cost because the fake provider is free — switch `LLM_PROVIDER` and the same field starts carrying real
money. And note the duration: 58 seconds, most of it spent **waiting for a human**. For this product,
`duration_ms` is a business metric (how long do leads wait for approval?) more than a performance metric.
`repo.run_stats()` aggregates runs, completions, failures, average duration, total tokens and total cost
for the Agents page.

## 5. LangSmith

```bash
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=ls_...
LANGCHAIN_PROJECT=meridian-operations
```

`configure_langsmith()` runs in the app lifespan and logs
`LangSmith tracing enabled (project=…)`. LangChain then traces every LLM call with prompt, latency and
token count — no code change. The `workflow_events` table stays the source of truth for the product UI;
LangSmith is the developer's debugger.

## 6. What is deliberately NOT exposed

| Exposed | Not exposed |
|---|---|
| step transitions and durations | model chain-of-thought |
| tool names, arguments and result summaries | raw prompts in the product UI |
| retrieved evidence with scores and sources | hidden intermediate deliberation |
| agent-to-agent messages (typed) | free-form agent "conversation" |
| retries, fallbacks, errors | stack traces to the browser (`{"detail": "internal server error"}`) |
| who approved what, when, with what note | secrets (`redact_secrets` runs before storage) |
| token counts and estimated cost | anything the user's role does not permit |

The rule: **expose decisions and evidence, not reasoning.** A salesperson can audit every action without
being shown a transcript of the model talking to itself — and the workflow screen says so in its own page
description.

## Files to open

- `backend/app/core/logging.py` – `JsonFormatter`, the two context variables, `log_event`
- `backend/app/core/observability.py` – `WorkflowTracer`, `UsageAccumulator`, `merge_usage`, `_safe_payload`
- `backend/app/core/llm.py` – `usage_from_message`, `estimate_cost_usd`, `PRICE_PER_1M_TOKENS`
- `agents/nodes/common.py` – `tracer_for`, `StepTimer`, `base_update`
- `agents/resilience.py` – where `retry` and `fallback` events are emitted
- `backend/app/repositories/workflow.py` – `list_events`, `step_stats`, `run_stats`

## Command to run

```bash
make demo                      # JSON log lines interleave with the demo output
# with the backend running:
curl -si localhost:8002/health | grep -i x-request-id
TOKEN=$(curl -s -X POST localhost:8002/api/v1/auth/demo-login -H 'Content-Type: application/json' \
        -d '{"role":"operator"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s "localhost:8002/api/v1/workflows/$RID/events" -H "Authorization: Bearer $TOKEN" \
  | python -c "
import sys,json
for e in json.load(sys.stdin)[:24]:
    print(f\"{e['event_type']:<16}| {str(e['step']):<20}| {e['message'][:60]:<60}| {e['duration_ms']}\")"
```

## What students should observe

Every response carries a request id:

```text
x-request-id: abfcf472104b4978
```

and the event stream reconstructs the entire run — which step, which tool, which arguments, how long, how
many tokens, and every retry. Compare the durations: `crm_check` at 239 ms with a healthy CRM, 2867 ms with
`crm_unavailable` injected (two retries plus backoff plus the fallback). The event stream tells you the
difference between "slow" and "recovering", which a latency metric alone never does.

## Modification students can try

Add a `cost_guard` to `agents/nodes/common.py::base_update` that aborts a run once
`token_usage["estimated_cost_usd"]` exceeds a configurable ceiling, records an `error` event and finishes
with `status="failed"`. Then write a test with a ceiling of `0.000001`. You have just built a budget
circuit breaker.

A second exercise with more operational value: add an `approval_age_seconds` gauge derived from
`workflow_runs` where `status='waiting_for_approval'`, and alert on the 95th percentile. Every
human-in-the-loop system dies of the same disease — nobody approves anything.

## Common errors

- Logging the full prompt at INFO — it contains untrusted email text and possibly secrets. Use
  `redact_secrets` and keep payloads small.
- Forgetting `Access-Control-Expose-Headers: X-Request-ID`; the browser is sent the header but cannot read it.
- Treating `estimated_cost_usd` as a bill. It is an estimate from a static price table
  (`PRICE_PER_1M_TOKENS`), useful for trends and guards, not for accounting.
- Writing an event per retrieved chunk. Aggregate: one event per step, one per tool call, one per LLM call.
- Reading `duration_ms` on a run that waited for approval and calling it latency. Split it: time to the
  gate, time waiting, time after approval.
- Assuming an empty `retries[]` means nothing went wrong. `bad_input` produces **zero** retries and stops
  the run — check `status` and `errors[]` too.

## Production extension

Ship the JSON logs to CloudWatch / Log Analytics / Cloud Logging (the Terraform monitoring modules already
create the log groups and alarms), export step duration, retry rate and token cost as metrics, alert on
`fallback` events rising and on `needs_intervention` runs appearing, sample LangSmith traces rather than
sending all of them — and put the `workflow_events` table on a retention policy, because an operations
agent writes far more event rows than business rows.
