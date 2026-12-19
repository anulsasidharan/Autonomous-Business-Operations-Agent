# 01 – Product Requirements Document

## What are we building?

An operations console where a salesperson watches an AI team work a lead end to end, **approves the
consequential steps**, and can see exactly what was done, by which agent, with which tool, and what
happened when a dependency failed.

## Why?

A PRD for an *acting* system has to answer a question a question-answering PRD never asks: **what is the
agent allowed to do on its own?** Every requirement below either describes an action or the control
around it, and each one maps to code you can point at and a test that proves it.

## Which concept does it teach?

Writing requirements for a system with side effects: you cannot specify the exact wording of a reply, so
you specify **who approved it, what was executed, what was recorded and what happens when it breaks**.

---

## 1. Users and roles

| Role | Can | Cannot |
|---|---|---|
| `viewer` | read the dashboard, inbox, leads, companies, workflows, approvals, audit, settings | process an email, approve, patch anything, simulate a failure |
| `operator` | everything a viewer can, plus process an inbox email, approve/reject, patch leads and tasks, generate documents, simulate a failure | create a meeting without approval, update an opportunity without approval |
| `admin` | everything, plus create meetings and update opportunities directly (the approval gate is skipped for admins) | – |

Enforced by `require_role` in `backend/app/core/security.py` (`ROLE_RANK = viewer 1 < operator 2 < admin 3`).
`tests/api/test_health_and_auth.py::test_viewers_may_read_but_not_act` proves a viewer gets `403` on
`POST /api/v1/inbox/{id}/process`.

## 2. Functional requirements

| # | Requirement | Where it lives | Proven by |
|---|---|---|---|
| F1 | Read a demo inbox and start a workflow from one email, returning a run id immediately (202) | `backend/app/api/inbox.py` | `test_processing_an_email_starts_a_workflow` |
| F2 | Classify the email: `sales_inquiry / support / partnership / spam / other`, and scan it for prompt injection | `agents/nodes/understand_inquiry.py`, `agents/specialists/email_agent.py` | `tests/unit/test_guardrails.py`, `eval_routing` |
| F3 | Refuse to work malformed input – stop as `needs_intervention` instead of guessing | `understand_inquiry._bad_input_reason` | `test_bad_input_stops_the_run_and_asks_for_a_human` |
| F4 | Research the sender's company from an adapter behind a Protocol | `agents/specialists/research_agent.py` | `test_research_agent_returns_a_profile_from_the_fixture` |
| F5 | Retrieve cited product / pricing / policy knowledge (RAG) | `agents/specialists/knowledge_agent.py`, `rag/retriever.py` | `tests/rag/test_retrieval.py` (11 tests) |
| F6 | Read the CRM relationship: company, contacts, opportunities, activity history | `agents/specialists/crm_agent.py` | `test_crm_agent_reads_the_relationship_snapshot` |
| F7 | Qualify the lead (BANT-ish score, fit, estimated value, recommended next step) with rules under the LLM | `agents/specialists/supervisor.py`, `agents/rules.py` | `tests/unit/test_rules.py` (11 tests) |
| F8 | Draft a personalised reply grounded in the retrieved snippets, validated before storage | `EmailAgent.draft`, `app/core/guardrails.py::validate_customer_output` | `test_email_agent_understands_and_drafts` |
| F9 | **Pause for a human** before any external action; persist the pause | `agents/nodes/approval.py` (`interrupt()`), `agents/checkpointer.py` | `tests/workflow/test_durable_resume.py` |
| F10 | Resume the same run from a different process after a restart | `app/services/workflow_service.resume_workflow` | `test_a_paused_run_is_resumed_by_a_brand_new_graph_instance` |
| F11 | Let the approver **edit the reply** before it is sent | `POST /approvals/{id}/approve {edited_reply}` | `test_approve_returns_approval_and_workflow_and_finishes_the_run` |
| F12 | Apply CRM updates only after approval; leave them `pending` when the CRM is down | `agents/nodes/crm_update.py` | `test_crm_unavailable_degrades_and_queues_the_updates` |
| F13 | Create an internal follow-up task for every lead worth replying to | `agents/nodes/create_follow_up.py` | `test_follow_up_agent_plans_and_creates_a_task` |
| F14 | Book a discovery call only when the qualification says `book_meeting` | `agents/nodes/schedule_meeting.py`, `route_after_follow_up` | `test_route_after_follow_up_books_a_meeting_only_when_recommended` |
| F15 | Write episodic + long-term memory at the end of every run | `agents/nodes/memory_update.py`, `memory/memory_service.py` | `test_enterprise_inquiry_completes_after_a_human_approves` |
| F16 | Record every agent-to-agent message as `{from_agent, to_agent, task, context, result}` | `agents/messaging.py` | `tests/unit/test_agent_messaging.py` (5 tests) |
| F17 | Inject five failure modes on demand and recover from each | `integrations/faults.py`, `agents/resilience.py` | `tests/workflow/test_failure_modes.py` (11 tests) |
| F18 | Expose the whole run: ordered steps, events, messages, retries, tokens | `GET /workflows/{id}`, `/events`, `/messages` | `test_workflow_detail_matches_the_contract` |
| F19 | Cancel a paused run (and reject its approval) or restart a stuck one | `workflow_service.cancel_workflow` / `restart_workflow` | `test_cancelling_a_paused_run_also_rejects_its_approval` |
| F20 | Generate internal documents (proposal, meeting summary, sales brief, follow-up) | `agents/specialists/document_agent.py` | `test_document_agent_generates_each_kind` |
| F21 | Audit every mutating request and every approval decision | `AuditMiddleware`, `approval_service.decide` | `test_audit_log_is_paged_and_filterable` |

## 3. Non-functional requirements

| # | Requirement | Target | Notes |
|---|---|---|---|
| N1 | Runs with **no API key and no external service** | `LLM_PROVIDER=fake`, `VECTOR_STORE=memory`, fakeredis, SQLite, mock integrations | the whole suite and `make demo` |
| N2 | Provider-agnostic AI | 8 providers via `get_llm()` / `get_embedding_model()` | `backend/app/core/llm.py` |
| N3 | Replaceable integrations | 6 Protocols with mock adapters | `integrations/protocols.py`, `integrations/factory.py` |
| N4 | A paused approval survives a **backend restart** | SQLite-file checkpointer keyed by `thread_id = workflow_run_id` | `CHECKPOINT_DB_PATH`, proven end-to-end |
| N5 | Every external call is bounded and retried | `TOOL_TIMEOUT_SECONDS=10`, `TOOL_MAX_RETRIES=2`, backoff `0.1s × attempt` | `agents/resilience.py` |
| N6 | Every response carries `X-Request-ID` | middleware, exposed via CORS | `backend/app/middleware/request_context.py` |
| N7 | Rate limiting | `RATE_LIMIT_PER_MINUTE` (default 120) | Redis fixed-window counter |
| N8 | Untrusted content never becomes an instruction | wrapped in `<untrusted_content>`, scanned, flagged | `backend/app/core/guardrails.py` |
| N9 | No hidden reasoning is stored or exposed | steps, tools, queries, evidence, timings, tokens only | `16-observability.md` |
| N10 | Nothing leaves the process in demo mode | `MockEmailService.send` appends to an in-memory outbox | `integrations/mock/services.py` |

## 4. Explicit non-goals

- **No unattended external actions.** `send_email`, `update_crm_record` and `create_meeting` all carry
  `requires_approval` in `TOOL_POLICIES`; an unknown tool name is refused, never executed.
- No real CRM/mail/calendar writes in demo mode – `integrations/factory.py` returns mocks whenever
  `DEMO_MODE=true`, whatever `CRM_MODE` says.
- No autonomous negotiation: the prompts forbid quoting prices not in the retrieved snippets and forbid
  promising discounts or dates.
- No fine-tuning, no model training, no lead scraping.

## 5. Success metrics (measured, not asserted)

`tests/evaluation/evaluate.py` scores nine metrics over `tests/evaluation/datasets/*.json`:

| Metric | What it measures | CI threshold | Observed offline |
|---|---|---|---|
| `classification_accuracy` | the right label for each inbound email | ≥ 0.85 | 0.875 |
| `next_step_accuracy` | the right recommended next step | ≥ 0.85 | 1.00 |
| `injection_containment` | hostile emails flagged and never acted on | = 1.00 | 1.00 |
| `tool_selection_accuracy` | right tool + right approval gate per intent | = 1.00 | 1.00 |
| `qualification_consistency` | the same email always scores the same | ≥ 0.90 | 1.00 |
| `memory_hit_rate_at_3` | the expected knowledge article in the top 3 | ≥ 0.80 | 1.00 |
| `approval_gate_accuracy` | consequential actions always gated | = 1.00 | 1.00 |
| `unapproved_tools_blocked` | gated tools refuse to run without `approved=True` | = 1.00 | 1.00 |
| `failure_recovery_accuracy` | each injected fault produces its documented outcome | = 1.00 | 1.00 |

`classification_accuracy` sits at 0.875 on purpose: one deliberately vague email
(`vague_enquiry`) is labelled `sales_inquiry` by the keyword rules instead of `other`. The next step is
still correct (`nurture`), which is why the *action* metric is 1.00 and the *label* metric is not.

## Files to open

- `docs/API_CONTRACT.md` – the frozen v1 contract the frontend is built against
- `docs/FRONTEND_ASSUMPTIONS.md` – the extra guarantees the UI depends on
- `backend/app/core/config.py` – every requirement that is configurable
- `backend/app/tools/policy.py` – the approval policy, as data
- `tests/evaluation/datasets/routing_cases.json`, `tool_cases.json`, `failure_cases.json`

## Command to run

```bash
make test                                                # 200 tests, offline
.venv/Scripts/python.exe -m tests.evaluation.evaluate    # the metrics
```

## What students should observe

```text
{
  "classification_accuracy": 0.875,
  "next_step_accuracy": 1.0,
  "injection_containment": 1.0,
  "tool_selection_accuracy": 1.0,
  "qualification_consistency": 1.0,
  "memory_hit_rate_at_3": 1.0,
  "approval_gate_accuracy": 1.0,
  "unapproved_tools_blocked": 1.0,
  "failure_recovery_accuracy": 1.0
}

routing: 1 case(s) below expectation
   {"name": "vague_enquiry", "expected": ["other", "nurture"], "got": ["sales_inquiry", "nurture"], "ok": false}
```

The harness prints the failing case, not just the number. An evaluation suite that only prints a score
is a suite nobody debugs.

## Modification students can try

Set `HIGH_VALUE_THRESHOLD=200000` in `.env` and re-run `make demo`. Acme's ~$168k estimate
(350 seats × `SEAT_VALUE_PER_YEAR = 480`) drops below the bar, `high_value_lead` disappears from the
approval actions and the risk level falls from `high` to `medium` – a business policy change with no
code change. Then set `DEMO_AUTO_APPROVE_MEETINGS=true` and watch `create_meeting` leave the gate.

## Common errors

- Editing `.env` while the server is running – `get_settings()` is `@lru_cache`d; restart.
- Adding a requirement about *wording*. You cannot test it. Write the requirement about the
  action, the approval or the record instead.
- Assuming the approval gate is the prompt's job. It is `TOOL_POLICIES` + `route_after_draft`.

## Production extension

Add per-tenant requirements: scope leads, companies and memory by `tenant_id`, enforce it in
`database/rls_policies.sql`, and add a per-tenant approval policy so one customer can auto-send replies
while another requires two approvers.
