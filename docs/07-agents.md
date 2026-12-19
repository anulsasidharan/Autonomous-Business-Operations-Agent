# 07 – The Eight Specialist Agents and the Message Bus

## What are we building?

Eight small classes in `agents/specialists/`, each with a name, a role, a description, a list of tools and
exactly one job — plus a **structured message bus** (`agents/messaging.py`) that records every
agent-to-agent hand-off as a typed row instead of a chat transcript.

## Why?

"Multi-agent" usually means several chatbots talking until they agree, which is unobservable and
untestable. Here it means **separation of responsibility**: one component orchestrates, one reads email,
one researches, one owns the CRM, one owns knowledge, one owns the calendar, one owns follow-ups, one
writes documents. Each is separately testable, and every hand-off between them is a row a salesperson can
read.

## Which concept does it teach?

Structured output as the contract between the model and the program, a deterministic rule layer under
every LLM judgement, and **agent communication as data** — `{from_agent, to_agent, task, context, result}`
— rather than as prose.

---

## 1. The roster

| Agent | File | Job | Structured output | Tools |
|---|---|---|---|---|
| `supervisor` | `supervisor.py` | owns the graph; qualifies the lead; decides which actions need a human | `QualificationOut` | – |
| `email_agent` | `email_agent.py` | classify + understand the inbound email; draft the reply | `EmailUnderstanding`, `DraftReplyOut` | `search_knowledge`, `send_email` |
| `research_agent` | `research_agent.py` | research the prospect's company | `CompanyResearchOut` | `research_company` |
| `crm_agent` | `crm_agent.py` | read the relationship; apply approved mutations | – (typed dicts) | `get_company`, `get_contact`, `get_crm_history`, `update_crm_record` |
| `knowledge_agent` | `knowledge_agent.py` | RAG over products / pricing / policy | – (returns `Evidence`) | `search_knowledge` |
| `calendar_agent` | `calendar_agent.py` | find a free slot; propose the meeting | – (typed dicts) | `list_calendar_slots`, `create_meeting` |
| `follow_up_agent` | `follow_up_agent.py` | plan the follow-up date; create the task | `FollowUpPlan` | `create_task`, `list_open_tasks` |
| `document_agent` | `document_agent.py` | proposals, meeting summaries, sales briefs, follow-ups | `DocumentOut` | `generate_document` |

`GET /api/v1/agents` returns this table plus per-agent run statistics, derived from `workflow_events`
through the `AGENT_STEPS` map in `backend/app/api/misc.py`.

Note `document_agent` has **no** step in the graph. It is driven by
`POST /api/v1/documents/generate` and by the `generate_document` tool — a specialist a human calls, not one
the workflow calls. That is deliberate: not every agent needs to be in the critical path.

## 2. The shared call helper

Every LLM call goes through one function, so telemetry, fault injection and fallback behave identically:

```python
# agents/specialists/base.py
async def call_structured[T: BaseModel](
    schema: type[T], system_prompt: str, user_prompt: str
) -> tuple[T, dict[str, Any], int]:
    """TEACHING POINT: structured output turns the model into a typed function.
    The Pydantic schema *is* the contract between the LLM and the rest of the app."""
    await fault_injector.maybe_fail("llm_error", LLMProviderError, "LLM provider returned HTTP 503 (injected)")
    llm = get_llm()
    ...
    runnable = llm.with_structured_output(schema, include_raw=True)
```

It returns `(parsed, usage, duration_ms)` — usage and duration are what `tracer.llm_call(...)` records per
step. The `include_raw=True` path is wrapped in `try/except TypeError` because not every provider accepts
it.

## 3. Structured output schemas

All eight live in `agents/schemas.py`:

```python
class EmailUnderstanding(BaseModel):
    classification: Literal["sales_inquiry", "support", "partnership", "spam", "other"]
    summary: str = Field(description="One neutral sentence describing what the sender wants")
    company_name: str
    products_of_interest: list[str] = Field(default_factory=list)
    urgency: Literal["low", "medium", "high"] = "medium"
    requested_action: Literal["information","pricing","demo","meeting","support","partnership","none"] = "information"
    estimated_seats: int = Field(default=0, ge=0)


class QualificationOut(BaseModel):
    score: float = Field(ge=0, le=100)
    fit: Literal["high", "medium", "low"]
    budget: Literal["unknown", "low", "medium", "high"] = "unknown"
    authority: bool = False
    need: str
    timeline: str
    reasons: list[str] = Field(default_factory=list)
    recommended_next_step: Literal["send_reply","book_meeting","nurture","route_to_support","ignore"]
```

`recommended_next_step` is the most important field in the project: it is what
`route_after_qualify` and `route_after_follow_up` branch on, so a `Literal` (not a `str`) is what stops a
hallucinated step name from breaking the graph.

## 4. Rules under the model

Every LLM judgement has a deterministic floor in `agents/rules.py`. The rule usually wins when it is the
more conservative answer:

```python
# EmailAgent.understand - rules override the model for the two labels that matter
label, hits = rules.rule_classification(text)
if label in ("spam", "support") and hits >= 1:
    inquiry["classification"] = label
```

```python
# SupervisorAgent.qualify
qualification = dict(rule_q)                       # start from the rules
if inquiry.get("classification") == "sales_inquiry":
    if llm_q["score"] >= 10:                       # blend only with a *real* model score
        qualification["score"] = round((rule_q["score"] + llm_q["score"]) / 2, 1)
    qualification["fit"] = rule_q["fit"]           # fit is never the model's call
```

with the teaching comment stating the contract in one line:

> *rules are the floor. The model can add nuance (reasons, need, timeline) but cannot turn spam into a
> meeting or a support request into a sales call.*

`rule_qualification()` is an ordinary, readable BANT-ish function: a base of 20, plus `SIZE_SCORE` for the
company band, plus 20/12/5 for the requested seat count, plus 10 for an explicit buying signal, plus 5 for
urgency, plus 8 for an existing customer, plus 5 each for research fit notes and an open opportunity;
then `fit = high ≥ 65 / medium ≥ 40 / low`, and `estimated_value = seats × SEAT_VALUE_PER_YEAR (480)`.
Acme's 350 seats give ~$168,000, which crosses `HIGH_VALUE_THRESHOLD` and adds `high_value_lead` to the
approval gate.

With `LLM_PROVIDER=fake` the rules supply the whole answer; with a real provider they act as a floor.
`is_offline_demo_text()` is the seam — it detects the fake provider's placeholder strings so template text
never reaches a customer.

## 5. The approval decision is an agent method, not a prompt

```python
@staticmethod
def approval_decision(state: dict[str, Any]) -> dict[str, Any]:
    """Which action types need a human before the workflow continues."""
    next_step = (state.get("qualification") or {}).get("recommended_next_step")
    actions: list[str] = []
    if next_step in ("send_reply", "book_meeting") and settings.approval_required_send_email:
        actions.append("send_email")
    if next_step in ("send_reply", "book_meeting", "nurture", "route_to_support") and settings.approval_required_crm_update:
        actions.append("crm_update")
    if next_step == "book_meeting" and settings.approval_required_create_meeting and not settings.demo_auto_approve_meetings:
        actions.append("create_meeting")
    if (state.get("qualification") or {}).get("high_value"):
        actions.append("high_value_lead")
    risk = "high" if ... else "medium" if "send_email" in actions else "low"
    return {"required": bool(actions), "actions": actions, "risk_level": risk}
```

Pure function of state and configuration. No model, no prompt, fully testable
(`tests/agents/test_specialists.py::test_supervisor_decides_which_actions_need_a_human`).

## 6. The agent-to-agent message bus

Agents do not chat. One agent sends a **typed task** to another; the receiver's handler runs once and
returns a **typed result**; both are stored in `agent_messages` and mirrored to `workflow_events` as an
`agent_message` event.

```python
# agents/messaging.py
async def send(*, workflow_run_id, from_agent, to_agent, task, context,
               handler, tracer=None, step=None) -> dict[str, Any]:
    async with session_scope() as db:
        row = await repo.add_agent_message(db, workflow_run_id, from_agent, to_agent, task, context)
    await tracer.record("agent_message", f"{from_agent} -> {to_agent}: {task}", step=step, payload={...})
    result = await handler(context)          # failures are recorded and re-raised
    async with session_scope() as db:
        await repo.set_agent_message_result(db, row.id, _compact(result))
    return {...}
```

The schema (`agents/schemas.py`) is the documented shape:

```python
class AgentMessage(BaseModel):
    """Structured agent-to-agent message (spec: {from_agent, to_agent, task, context})."""
    from_agent: str
    to_agent: str
    task: str
    context: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
```

and a real row, straight out of `GET /api/v1/workflows/{id}/messages`:

```json
{
  "id": "f3b13730-2389-4256-991b-a0958fb5e907",
  "workflow_run_id": "a9066e56-d4b7-44ff-b32f-defe1efedb2e",
  "from_agent": "research_agent",
  "to_agent": "crm_agent",
  "task": "check_existing_relationship",
  "context": {
    "company": "Acme Logistics",
    "company_id": "c0000000-0000-4000-8000-000000000001",
    "contact_email": "priya.nair@acmelogistics.com"
  },
  "result": {
    "ok": true,
    "existing_relationship": true,
    "opportunities": 0,
    "activities": 20
  },
  "created_at": "2026-09-10T11:06:24.227320"
}
```

Six messages are sent in a full enterprise run:

| # | From | To | Task | Sent by |
|---|---|---|---|---|
| 1 | `supervisor` | `research_agent` | `research_company` | `agents/nodes/research_company.py` |
| 2 | `supervisor` | `knowledge_agent` | `find_product_knowledge` | `knowledge_lookup.py` |
| 3 | `research_agent` | `crm_agent` | `check_existing_relationship` | `crm_check.py` |
| 4 | `supervisor` | `email_agent` | `draft_reply` | `draft_response.py` |
| 5 | `supervisor` | `follow_up_agent` | `plan_follow_up` | `create_follow_up.py` |
| 6 | `supervisor` | `calendar_agent` | `book_discovery_call` | `schedule_meeting.py` |

Message 3 is the one worth pointing at: it is **not** from the supervisor. The research agent, having
identified the company, asks the CRM agent about the relationship — a genuine peer-to-peer hand-off in an
otherwise supervisor-centred design.

`_compact()` truncates stored results (lists to 5 items, strings to 500 chars, dicts to 12 keys) so the
messages table cannot become the biggest table in the database.

## Files to open

- `agents/specialists/base.py` – `call_structured`, `call_text`, `is_offline_demo_text`
- `agents/specialists/supervisor.py` – `qualify`, `approval_decision`
- `agents/specialists/email_agent.py` – `understand` (rules + LLM + fallback), `draft`, `_template_reply`
- `agents/specialists/crm_agent.py`, `calendar_agent.py` – the two agents that touch external systems
- `agents/messaging.py`, `agents/schemas.py`, `agents/rules.py`, `agents/prompts.py`
- `tests/agents/test_specialists.py` (17 tests), `tests/unit/test_agent_messaging.py` (5 tests)

## Command to run

```bash
.venv/Scripts/python.exe -m pytest tests/agents tests/unit/test_agent_messaging.py tests/unit/test_rules.py -q
make demo
```

## What students should observe

```text
33 passed in 0.44s
```

and, at the bottom of `make demo`, the conversation between the agents — six lines, no prose:

```text
agent-to-agent messages:
  supervisor -> research_agent: research_company {"company": "Acme Logistics", "domain": "acmelogistics.com"}
  supervisor -> knowledge_agent: find_product_knowledge {"products": ["Meridian Analytics Suite", "Meridian Integrate (iPaaS)"], ...
  research_agent -> crm_agent: check_existing_relationship {"company": "Acme Logistics", "company_id": "c0000000-...
  supervisor -> email_agent: draft_reply {"company": "Acme Logistics", "next_step": "book_meeting"}
  supervisor -> follow_up_agent: plan_follow_up {"company": "Acme Logistics", "next_step": "book_meeting"}
  supervisor -> calendar_agent: book_discovery_call {"company": "Acme Logistics", "attendee": "priya.nair@acmelogistics.com", ...
```

Compare with the spam run: **zero** messages, because research, knowledge, CRM and drafting are all
skipped. The message list is a picture of the path the graph actually took.

## Modification students can try

Add a ninth specialist — a `PricingAgent` that turns seats plus tier into an indicative quote. Give it a
`QuoteOut` schema in `agents/schemas.py`, a `PRICING_SYSTEM` prompt, register it in
`agents/specialists/__init__.py::ALL_AGENTS`, add it to `AGENT_STEPS` in `backend/app/api/misc.py`, and
have `draft_response` send it a `messaging.send(..., to_agent="pricing_agent", task="quote")` message.
`tests/api/test_misc.py::test_agents_endpoint_lists_the_eight_specialists_and_the_graph` will tell you
what you forgot.

## Common errors

- Giving a schema a field the model cannot know (an id, a timestamp) — it will invent one. Ask for what is
  in the text; compute the rest in Python.
- Removing the rule layer and testing with `LLM_PROVIDER=fake`: the fake model fills fields from field
  names, the classification collapses and spam books a meeting.
- Letting a specialist import from `backend/app/api` — specialists must not know about HTTP.
- Using `messaging.send` for something that is not a hand-off. One message per delegation; the trace is
  only useful while it stays short.
- Forgetting that `messaging.send` **re-raises** handler exceptions after recording them. The caller (the
  node) decides how to recover — usually by having the handler use `run_with_recovery` internally, which
  is why the handlers rarely raise at all.

## Production extension

Run the independent specialists concurrently — `research_company` and `knowledge_lookup` write to
different state keys and could be an `asyncio.gather` — give the qualification agent a stronger model via a
second `get_llm()` profile, and add a per-agent budget so one specialist cannot consume a run's whole token
allowance.
