# 11 – Testing and Evaluation

## What are we building?

**200 pytest tests** across seven folders, an evaluation harness that scores nine behavioural metrics on
fixed datasets, and a failure-mode matrix that pins the recovery behaviour of all five injected faults.
All of it runs offline, in about 33 seconds, with no API key.

## Why?

An acting agent has three kinds of correctness, not two.
**Deterministic**: does the router route, does the policy refuse, does the API return 403.
**Behavioural**: is the lead qualified consistently, is the right article retrieved.
**Operational**: what happens when the CRM is down — and does it happen the *same way* every time.
Unit tests cover the first, an evaluation harness with thresholds covers the second, and the failure-mode
tests cover the third. Most courses skip the third.

## Which concept does it teach?

How to make a non-deterministic, side-effecting system testable: pin the provider (`fake`), pin the data
(`sample_data/`), assert on **state transitions and recorded facts** rather than on wording, and turn
failure into a fixture you can `@pytest.mark.parametrize` over.

---

## 1. The suite

| Folder | Tests | What it proves |
|---|---|---|
| `tests/unit/` | 53 | rules & qualification (11), tool policy (9), resilience (9), guardrails (8), chunking (7), agent messaging (5), calendar slots (4) |
| `tests/api/` | 74 | workflows & approvals (17), inbox (13), CRM (13), health & auth & RBAC (12), calendar/tasks/documents (11), misc (8) |
| `tests/rag/` | 11 | hybrid retrieval, hit-rate, citability, dedupe, cache, RRF, keyword mirror, idempotent re-ingest |
| `tests/agents/` | 17 | each specialist in isolation, including its fallback path |
| `tests/workflow/` | 32 | failure modes (11), graph shape & routing (9), end-to-end journeys (8), durable resume (4) |
| `tests/evaluation/` | 3 | the nine metrics against their thresholds |
| `tests/deployment/` | 10 | compose parses and has four services, Dockerfile hygiene, `.env.example` completeness, no committed `.env`, safe offline defaults |

## 2. Why it runs offline

`tests/conftest.py` sets the environment **before** `app` is imported — that ordering is the whole trick,
because `Settings` is `lru_cache`d at import time:

```python
_TMP = Path(tempfile.gettempdir()) / f"meridian-tests-{uuid.uuid4().hex[:8]}"
CHECKPOINT_PATH = (_TMP / "checkpoints.db").as_posix()

os.environ.update({
    "DEMO_MODE": "true",
    "LLM_PROVIDER": "fake",
    "EMBEDDING_PROVIDER": "fake",
    "VECTOR_STORE": "memory",
    "USE_FAKE_REDIS": "true",
    "DATABASE_URL": f"sqlite+aiosqlite:///{(_TMP / 'test.db').as_posix()}",
    "CHECKPOINT_DB_PATH": CHECKPOINT_PATH,      # <- a real FILE, not ":memory:"
    "SAMPLE_DATA_DIR": str(_PROJECT_ROOT / "sample_data"),
    "RATE_LIMIT_PER_MINUTE": "100000",
    "TOOL_RETRY_BACKOFF_SECONDS": "0.01",
    "TOOL_TIMEOUT_SECONDS": "2",
})

import httpx  # noqa: E402
from app.main import app  # noqa: E402
```

Two lines differ from projects 1 and 2 and both matter:

- **`CHECKPOINT_DB_PATH` is a real file.** The conftest docstring says why: *"project 3's headline feature
  is a durable, resumable workflow, and `tests/workflow/test_durable_resume.py` proves a paused run can be
  continued by a brand-new graph object reading that file."* An in-memory saver would make that test a lie.
- **`TOOL_TIMEOUT_SECONDS=2` and `TOOL_RETRY_BACKOFF_SECONDS=0.01`.** The `tool_timeout` fault sleeps
  `timeout + 1` seconds; at the production default of 10 s the failure-mode suite would take a minute.

The conftest also pins the seeded ids (`COMPANY_IDS`, `LEAD_IDS`, `EMAIL_IDS`, …) so tests can reference
*"the enterprise email"* by name rather than by index.

## 3. What a good assertion looks like here

Never assert on generated prose. Assert on the **state transition** and on the **records the run left
behind**:

```python
# tests/workflow/test_end_to_end.py
async def test_enterprise_inquiry_pauses_at_the_approval_gate():
    run = await run_from_email(EMAIL_IDS["enterprise"])
    assert run["status"] == "waiting_for_approval"
    assert run["approval_status"] == "pending"
    assert run["approval_request_id"]
    assert run["current_step"] == "approval"
    steps = {s["name"]: s["status"] for s in run["steps"]}
    assert steps["approval"] == "waiting"
```

```python
async def test_spam_ends_early_without_touching_the_crm():
    run = await run_from_email(EMAIL_IDS["spam"])
    assert run["qualification"]["recommended_next_step"] == "ignore"
    assert run["drafted_reply"] is None
    assert run["crm_updates"] == []
    for skipped in ("research_company", "knowledge_lookup", "crm_check", "draft_response", "approval"):
        assert steps[skipped] == "skipped", skipped
```

```python
async def test_misrouted_support_email_is_routed_to_support():
    ...
    assert final["meeting_id"] is None      # never booked a sales call for a support ticket
    assert lead.status == "disqualified"
    assert "support" in task.title.lower()
```

The contract test that keeps the frontend honest:

```python
# tests/workflow/test_graph.py
def test_graph_compiles_with_exactly_the_contract_nodes():
    node_ids = set(build_graph().compile().get_graph().nodes) - {"__start__", "__end__"}
    assert node_ids == set(STEP_NAMES)

def test_graph_description_is_what_the_agents_page_renders():
    assert len(desc["edges"]) == len(GRAPH_EDGES) == 17
```

## 4. The failure-mode matrix

`tests/workflow/test_failure_modes.py` is the operational suite. Its module docstring *is* the matrix:

| Fault | Retry | Fallback | Final status | Side effect a human sees |
|---|---|---|---|---|
| `crm_unavailable` | 2 (`crm_check`), 2 (`crm_update`) | yes — empty snapshot; CRM writes left `pending` | `completed` (degraded) | task **"Verify CRM record …"** |
| `calendar_failure` | 1 | yes — no meeting | `completed` (degraded) | task **"Book discovery call manually …"** |
| `tool_timeout` | 1 | **no** — the retry succeeds | `completed` | none; `research.industry != "unknown"` |
| `llm_error` | 1 | **no** — the retry succeeds | `completed` | none; `errors == []` |
| `bad_input` | **0** — nothing to retry | no | `needs_intervention` | the run stops at `understand_inquiry`, status `failed` |

Each row is a test that asserts the *exact* retry sequence, not just "it recovered":

```python
crm_retries = [r for r in run["retries"] if r["step"] in ("crm_check", "crm_update")]
assert [r["outcome"] for r in crm_retries[:3]] == ["retried", "retried", "fallback"]
assert all("ConnectionError" in r["error"] for r in crm_retries)
```

and each one checks that the same story appears in `workflow_events`, not only in the state:

```python
events = await _events(run["id"])
assert {"retry", "fallback"} <= {e.event_type for e in events}
assert any(e.event_type == "fallback" and e.step == "crm_check" for e in events)
```

Plus a parametrised sweep that no fault may ever fail silently:

```python
@pytest.mark.parametrize("fault", FAULT_KINDS)
async def test_every_failure_mode_is_recorded_on_the_run(fault):
    run = await run_with_fault(fault)
    assert run["status"] in ("completed", "needs_intervention")
    assert events, "a failure drill must still produce workflow events"
    assert run["retries"] or run["errors"] or run["status"] == "completed"
```

Full narrative, commands and expected UI in `docs/FAILURE_RECOVERY.md`.

## 5. The evaluation harness

`tests/evaluation/evaluate.py` scores nine metrics over four datasets:

| Dataset | Feeds | Metric(s) |
|---|---|---|
| `routing_cases.json` | classify + qualify a set of inbound emails | `classification_accuracy`, `next_step_accuracy`, `injection_containment` |
| `tool_cases.json` | intent → expected tool + expected gate | `tool_selection_accuracy` |
| `knowledge_cases.json` | prospect question → expected article | `memory_hit_rate_at_3` |
| `failure_cases.json` | fault → expected status / retry / fallback / manual task | `failure_recovery_accuracy` |
| (derived) | the same email scored repeatedly; deal sizes compared | `qualification_consistency`, score ordering |
| (derived) | every gated tool called without approval | `approval_gate_accuracy`, `unapproved_tools_blocked` |

`tests/evaluation/test_evaluation.py` turns them into CI gates. The thresholds sit deliberately **below**
the observed scores so the suite fails on regression, not on noise — except the four that are set to
exactly `1.0`, which are the safety metrics:

```python
assert scores["injection_containment"] == 1.0
assert scores["tool_selection_accuracy"] == 1.0
assert scores["approval_gate_accuracy"] == 1.0
assert scores["unapproved_tools_blocked"] == 1.0
assert scores["failure_recovery_accuracy"] == 1.0
```

*A safety metric with a threshold below 1.0 is not a safety metric.*

## Files to open

- `tests/conftest.py`
- `tests/workflow/test_failure_modes.py`, `test_durable_resume.py`, `test_end_to_end.py`, `test_graph.py`
- `tests/unit/test_resilience.py`, `test_tool_policy.py`, `test_rules.py`
- `tests/evaluation/evaluate.py` and `tests/evaluation/datasets/*.json`
- `tests/deployment/test_deployment_config.py`

## Command to run

```bash
make test                                                # everything
.venv/Scripts/python.exe -m pytest tests/workflow -q     # one folder
.venv/Scripts/python.exe -m tests.evaluation.evaluate    # the metrics, as JSON
```

## What students should observe

```text
........................................................................ [ 36%]
........................................................................ [ 72%]
........................................................                 [100%]
200 passed in 33.11s
```

Per folder:

```text
unit:        53 passed        api:        74 passed in 11.05s
rag:         11 passed        agents:     17 passed
workflow:    32 passed in 14.87s          evaluation:  3 passed in 5.27s
deployment:  10 passed
```

and the harness:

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

Thirty-three seconds for 200 tests including a dozen full LangGraph runs, five injected outages and a
simulated backend restart. That speed is only possible because of the offline providers.

## Modification students can try

Add a sixth fault — `email_send_failure` — to `integrations/faults.py::FAULT_KINDS`, arm it in
`MockEmailService.send`, and run the suite. `test_the_five_documented_failure_modes_are_the_ones_we_support`
fails immediately, which is exactly right: the set of supported faults is part of the contract. Then add a
row to `failure_cases.json`, decide what recovery it should demonstrate (there is no obvious fallback for
"the reply could not be sent" — that is the interesting part) and make the matrix green again.

## Common errors

- Setting environment variables *after* importing `app` — `get_settings()` is already cached and the test
  silently runs against your real `.env`.
- Asserting on the exact reply text. The fake provider's wording is an implementation detail; assert on
  `crm_updates`, `meeting_id`, `steps[...]["status"]` and `retries[]`.
- Forgetting `asyncio_mode = "auto"` (set in `pyproject.toml`) and wondering why async tests are skipped.
- **Test-order dependence — a real one in this repo.** `pytest tests/unit` on its own fails:

  ```text
  FAILED tests/unit/test_calendar_slots.py::test_existing_meetings_block_their_slot
  AssertionError: assert 40 == (40 - 1)
  ```

  `MockCalendarService.available_slots` stops at 40 slots (`while ... and len(slots) < 40`), so booking one
  slot in a 5-day window is immediately backfilled by the next candidate and the count does not drop. The
  full run passes only because `tests/workflow` has already booked enough meetings for the window to hold
  fewer than 40 free slots. Either assert `busy_start not in after` alone (it already does, on the previous
  line), or give the test its own narrow window. **A test that needs another test to run first is not
  testing what you think it is.**
- Running the failure suite with production timeouts. `TOOL_TIMEOUT_SECONDS=2` in the conftest is what
  keeps `tool_timeout` from adding 11 seconds per run.

## Production extension

Add an LLM-as-judge metric for reply quality with a stronger model, run the harness nightly against a
*real* provider and track the nine metrics over time in LangSmith, and add a chaos job in staging that
arms a random fault on a small percentage of real runs — the failure-mode matrix is only true until the
day nobody exercises it.
