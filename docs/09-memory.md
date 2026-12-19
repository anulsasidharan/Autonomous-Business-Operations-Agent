# 09 – Memory: Four Scopes, Kept Separate

## What are we building?

Four independent memory scopes, each in its own store, each with its own lifetime and its own writer:

```text
working    → Redis           working:<workflow_run_id>   what the agent is doing right now (TTL 6h)
semantic   → vector store    knowledge-base chunks       what the organisation knows
episodic   → PostgreSQL      episodic_memory             what happened with this company before
long_term  → PostgreSQL      customer_memory             durable customer facts and preferences
```

`GET /api/v1/memory?company_id=…` returns all four as four separate keys, and the company page renders
them as four separate boxes.

## Why?

"Memory" as one bucket becomes unexplainable and unsafe: you cannot tell a salesperson *why* the agent
knew something, you cannot delete just one customer's data, and scratch space from a half-finished run
leaks into the next reply. Separating the scopes makes provenance, retention and deletion all tractable.

In an *acting* agent there is a second reason. Working memory is what the agent is doing; long-term memory
is what it believes. If those are the same store, a crashed run leaves behind beliefs.

## Which concept does it teach?

That memory scope is a **product decision before it is a storage decision**: who owns the fact, how long
it lives, who may see it, and — the one this project adds — *what happens to it when the workflow fails*.

---

## 1. The four scopes

| Scope | Store | Key | Lifetime | Written by | Read by |
|---|---|---|---|---|---|
| working | Redis hash | `working:<workflow_run_id>` | 6 h TTL, cleared by the `completed` step | every step, via `remember_working()` | the workflow screen ("what is it doing now?") |
| semantic | vector store | chunk ids | as long as the knowledge base | `rag/ingest.py` | `knowledge_agent`, MCP, `/memory` |
| episodic | `episodic_memory` table | `company_id` | permanent (seeded + appended) | `memory_update` step, one episode per run | `crm_check` step, company page |
| long_term | `customer_memory` table | `company_id` | permanent, de-duplicated | `memory_update` step | `crm_check` step, company page |

The facade loads them in one call:

```python
# memory/memory_service.py
async def recall(self, company_id, query="", workflow_run_id=None) -> dict[str, Any]:
    async with session_scope() as db:
        episodic = await self.episodic.recall(db, company_id)
        long_term = await self.long_term.recall(db, company_id)
    semantic = await self.semantic.recall(query, top_k=4) if query else []
    working = await self.working.snapshot(workflow_run_id) if workflow_run_id else None
    return {"working": working, "semantic": semantic, "episodic": episodic, "long_term": long_term}
```

Four keys, always, even when three are empty. The API contract type is
`{working, semantic, episodic, long_term}` and the UI never has to guess where a fact came from.

## 2. Working memory: scratch space with a TTL

```python
# memory/working_memory.py
TTL = 60 * 60 * 6  # 6h - long enough to wait for a human approval in a demo

class WorkingMemory:
    async def set_task(self, workflow_run_id, current_task, current_step) -> None: ...
    async def put(self, workflow_run_id, key, value) -> None: ...
    async def snapshot(self, workflow_run_id) -> dict:
        return {"current_task": ..., "current_step": ..., "data": {...}}
    async def clear(self, workflow_run_id) -> None: ...
```

Every step calls `remember_working(state, "Check CRM relationship & recall memory", NODE, crm={...})`,
which writes to Redis **and** returns a snapshot that is stored in graph state as `working_memory`. Two
copies on purpose: Redis is the live view (fast, TTL'd), and the copy inside the checkpointed state is what
survives a restart so the UI can still say what the run was doing when it paused.

`agents/nodes/completed.py` calls `working_memory.clear(...)`. The scratch space does not outlive the run:

```python
await working_memory.clear(state["workflow_run_id"])
```

The teaching comment states the rule: *anything worth keeping is promoted to episodic / long-term memory
by the `memory_update` step.*

Note the TTL is **6 hours** while an approval may wait days. That is intentional and worth discussing:
losing working memory costs you a "currently doing" line in the UI; losing the **checkpoint** would cost
you the run. Only one of them needs to be durable.

## 3. Semantic memory: the knowledge base, seen as memory

`memory/semantic_memory.py` is a thin adapter over `rag/retriever.py::retrieve` that relabels evidence as
memory items:

```python
async def recall(self, query: str, top_k: int = 4) -> list[dict[str, Any]]:
    evidence, _ = await retrieve(query, top_k=top_k)
    return [{"id": e.id, "scope": "semantic",
             "content": f"{e.title}: {e.snippet}",
             "metadata": {"score": e.score, "source": e.source, "title": e.title}} for e in evidence]
```

It also has `add_fact(fact_id, text, metadata)` for curated organisational facts —
*"Acme Logistics prefers quarterly billing"* — stored under a `fact:` id in the same vector collection.
That is the seam between "knowledge we published" and "knowledge we learned".

## 4. Episodic memory: what happened last time

One episode per completed run, written by the `memory_update` step:

```python
episode = (f"Inquiry from {company} ({contact_email}): {inquiry_summary}. "
           f"Qualified as {fit} fit (score {score}), next step {next_step}; "
           f"approval {approval_status}; outcome {status}.")
await self.episodic.remember(db, company_id, workflow_run_id, episode, {"lead_id": ..., "status": ...})
```

It is read at the **start** of the next run, inside `crm_check`:

```python
recall = await memory_service.recall(lead.get("company_id"), workflow_run_id=state["workflow_run_id"])
recall.pop("working", None)
recall.pop("semantic", None)      # only episodic + long_term are relevant here
```

which is why the CRM-check summary line grows across runs:

```text
Existing relationship; 0 opportunities, 1 activities, 0 past episodes     ← first run
Existing relationship; 0 opportunities, 6 activities, 2 past episodes     ← third run
```

That number going up is the memory system working, live, in front of the class.

## 5. Long-term memory: durable facts, de-duplicated and scrubbed

```python
# memory/long_term_memory.py
def scrub(content: str) -> str:
    text = redact_secrets(content)
    text = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED]", text)   # SSN-like
    return text.strip()

async def remember(self, db, company_id, content, metadata=None) -> bool:
    cleaned = scrub(content)
    if not cleaned:
        return False
    existing = await ops_repo.list_long_term(db, company_id, limit=50)
    if any(m.content == cleaned for m in existing):
        return False                      # de-duplicate
    await ops_repo.add_long_term(db, company_id, cleaned[:2000], metadata or {})
    return True
```

`memory_update` writes up to three long-term facts per run — the research summary, the stated need and
timeline, and the fact that a meeting was proposed — and `remember()` returning `False` is how the run
reports "we already knew that":

```text
[x] Customer remembered   completed   (962 ms)
    4 notes written to episodic / long-term memory      ← first run for Acme
[x] Customer remembered   completed   (496 ms)
    2 notes written to episodic / long-term memory      ← second run: two facts were duplicates
```

Both memory tables run everything through `redact_secrets()` before storage, and the module docstring is
explicit about what is never stored: *passwords, API keys, card numbers, personal data we do not need.*

## 6. Short-term memory (the fifth module)

`memory/short_term.py` is a general Redis helper — conversation turns per thread (`conv:<id>`, last 50,
24 h TTL), agent working state (`wf:<id>`), user sessions and a generic cache. The current lead workflow
is single-turn, so nothing in the graph uses `append_turn` yet; it is the scaffolding for the obvious next
feature (a lead who **replies** to the reply). Point at it as *"the scope this product does not need
yet"*, not as dead code.

## Files to open

- `memory/memory_service.py` – `recall`, `remember_workflow`
- `memory/working_memory.py`, `memory/semantic_memory.py`, `memory/episodic_memory.py`, `memory/long_term_memory.py`
- `memory/short_term.py`
- `agents/nodes/memory_update.py` and `agents/nodes/crm_check.py` (the write and the read)
- `sample_data/memory_seeds.json` – 8 pre-existing memories so the first demo is not empty
- `backend/app/api/misc.py` – `GET /memory`

## Command to run

```bash
make demo
# then, with the backend running:
TOKEN=$(curl -s -X POST localhost:8002/api/v1/auth/demo-login -H 'Content-Type: application/json' \
        -d '{"role":"operator"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s "localhost:8002/api/v1/memory?company_id=c0000000-0000-4000-8000-000000000001" \
     -H "Authorization: Bearer $TOKEN" | python -m json.tool | head -40
```

## What students should observe

Run `make demo` **twice** against the same database and watch two numbers move in opposite directions:

```text
run 1:  CRM check   ... 0 past episodes
        Customer remembered ... 4 notes written to episodic / long-term memory

run 2:  CRM check   ... 1 past episodes
        Customer remembered ... 2 notes written to episodic / long-term memory
```

The agent learned something on the first run, recalled it on the second, and declined to write the same
two facts again. Then narrow the endpoint to one scope
(`GET /memory?company_id=…&scope=episodic`) and note that the other three keys come back empty rather than
absent — the shape of the response never changes, which is what lets the UI render four boxes
unconditionally.

## Modification students can try

Add a fifth scope, **procedural memory**: "how we handle leads from healthcare companies" — a table keyed
by `industry`, loaded in `recall()`, injected into `QUALIFY_SYSTEM`. Then ask the harder question: when
procedural memory and `agents/rules.py` disagree, which wins? (In this codebase the rules always win; make
your answer explicit and write a test for it.)

A smaller exercise: change `WorkingMemory.TTL` to 60 seconds, pause a run at the approval gate, wait, and
reload the workflow screen. The steps and the draft are still there (they are in the checkpoint and the
DB row) but `working_memory.data` is empty. That is the boundary between the two, made visible.

## Common errors

- Putting all four scopes in one table with a `scope` column, then discovering you cannot honour
  "delete everything you know about this customer" without touching shared knowledge.
- Writing whole drafted replies into long-term memory: it grows without bound and re-injects stale
  conclusions into the next qualification. Store the *fact*, retrieve the *run*.
- Forgetting `recall.pop("working", None)` in `crm_check` — the run's own scratch space would be fed back
  into itself as if it were history.
- Naming the JSON column `metadata` on the ORM model. It is `memory_metadata`; `metadata` is reserved by
  SQLAlchemy's declarative base.
- Expecting working memory to survive a long approval. It has a 6 h TTL by design; the checkpoint is the
  durable one.

## Production extension

Encrypt `customer_memory` at rest and add an export + delete endpoint per company for data-subject
requests. Add `expires_at` and a review workflow to long-term memory (a "prefers quarterly billing" fact
from 2021 is a liability), summarise episodic memory once a company has more than N episodes instead of
listing them all, and move working memory to a Redis cluster with a TTL longer than your slowest approver.
