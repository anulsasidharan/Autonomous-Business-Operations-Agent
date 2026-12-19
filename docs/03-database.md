# 03 – Database: 19 Tables, SQLite ↔ Supabase, RLS

## What are we building?

One relational schema that runs unchanged on **SQLite** (zero-setup demo) and **Supabase PostgreSQL**
(production), plus the row-level-security policies that protect it when a browser talks to Supabase
directly.

## Why?

An operations agent writes to the database on almost every step: it mutates leads, creates tasks and
meetings, records agent messages and actions, stores approval decisions and memories, and appends to the
audit log. The schema *is* the product's memory of what it did — so it has to be portable, boring and
auditable.

## Which concept does it teach?

Portable data modelling (`String(36)` ids, `JSON` not `JSONB`, naive UTC timestamps), the difference
between **application RBAC** and **database RLS**, and the pattern of keeping a fast-moving agent payload
in a JSON column while keeping the queryable facts in real columns.

---

## 1. The schema

There are **19 tables**, defined twice and kept in step by hand: `backend/app/models/entities.py`
(SQLAlchemy, used by the running app) and `database/schema.sql` (PostgreSQL/Supabase DDL).

```mermaid
erDiagram
    COMPANIES ||--o{ CONTACTS : "employs"
    COMPANIES ||--o{ LEADS : "source of"
    COMPANIES ||--o{ OPPORTUNITIES : "has"
    COMPANIES ||--o{ ACTIVITIES : "history"
    COMPANIES ||--o{ CUSTOMER_MEMORY : "long-term facts"
    COMPANIES ||--o{ EPISODIC_MEMORY : "past episodes"
    CONTACTS ||--o{ LEADS : "raised by"
    CONTACTS ||--o{ ACTIVITIES : "with"
    EMAILS ||--o| LEADS : "lead_id"
    LEADS ||--o{ WORKFLOW_RUNS : "processed by"
    LEADS ||--o{ TASKS : "follow-ups"
    LEADS ||--o{ MEETINGS : "discovery call"
    LEADS ||--o{ DOCUMENTS : "briefs & proposals"
    LEADS ||--o{ OPPORTUNITIES : "lead_id"
    WORKFLOW_RUNS ||--o{ WORKFLOW_STEPS : "13 per run"
    WORKFLOW_RUNS ||--o{ WORKFLOW_EVENTS : "emitted"
    WORKFLOW_RUNS ||--o{ AGENT_MESSAGES : "agent to agent"
    WORKFLOW_RUNS ||--o{ AGENT_ACTIONS : "side effects"
    WORKFLOW_RUNS ||--o| APPROVAL_REQUESTS : "pauses on"
    PROFILES ||--o{ APPROVAL_REQUESTS : "decided_by"
    PROFILES ||--o{ AUDIT_LOGS : "actor"
```

Grouped by purpose:

| Group | Tables | Notes |
|---|---|---|
| CRM | `companies`, `contacts`, `leads`, `opportunities`, `activities` | `leads.qualification`, `.research`, `.drafted_reply` are JSON – the agent's output without a migration per field |
| Inbox | `emails` | `classification`, `injection_flagged`, `processed`, `folder` (`inbox` \| `processed`) |
| Operations | `meetings`, `tasks`, `documents` | what the agent actually produced |
| Workflow | `workflow_runs`, `workflow_steps`, `workflow_events` | `workflow_runs.state` holds the whole `WorkflowRun` JSON the API returns; `workflow_steps` mirrors it for SQL reporting |
| Agent transparency | `agent_messages`, `agent_actions` | `{from_agent, to_agent, task, context, result}` and one row per side effect |
| Human-in-the-loop | `approval_requests` | `status`, `risk_level`, `decided_by`, `decision_note`, `decided_at` |
| Memory | `customer_memory` (long-term), `episodic_memory` | see `09-memory.md` |
| Platform | `profiles`, `audit_logs` | `profiles.id` matches the Supabase `auth.users` id |

> Note for mentors: the project brief for this stage says "17 tables". The code has **19** — count them in
> `backend/app/models/__init__.py` (19 exported models) or `grep -c "create table" database/schema.sql`.
> Use the real number in class; the two extra are `workflow_steps` and `agent_actions`.

Portability rules used throughout `backend/app/models/entities.py`:

- `String(36)` primary keys, not a database-specific UUID type; Postgres uses `uuid ... default gen_random_uuid()`.
- `JSON`, never `JSONB`, so the same models run on SQLite and Postgres.
- `utcnow()` returns a **naive** UTC datetime (`datetime.now(UTC).replace(tzinfo=None)`) because SQLite
  has no timezone type. Everything crossing the API boundary is ISO-8601.
- The memory tables use `memory_metadata`, not `metadata`, because `metadata` is reserved on the
  SQLAlchemy declarative base.

## 2. The two rows that make a run

`workflow_runs` is the row the UI polls. It carries both the queryable columns and the full projection:

```python
class WorkflowRun(Base, TimestampMixin):
    __tablename__ = "workflow_runs"
    id: Mapped[str]                 # == thread_id in the LangGraph checkpointer
    lead_id: Mapped[str]
    status: Mapped[str]             # running | waiting_for_approval | completed | failed | cancelled | needs_intervention
    current_step: Mapped[str | None]
    thread_id: Mapped[str]
    injected_fault: Mapped[str | None]
    state: Mapped[dict]             # the whole WorkflowRun JSON (docs/API_CONTRACT.md)
```

`repositories/workflow.py::save_run_state` is called after **every** graph step. It updates the JSON and
then mirrors `state["steps"]` into `workflow_steps`, which is what makes step timings queryable in SQL:

```sql
select step, count(*), avg(duration_ms)
from workflow_events where event_type = 'step_completed' group by step;
```

That query is `repo.step_stats()`, and it is what `GET /api/v1/agents` renders as per-agent statistics.

## 3. SQLite vs Supabase

| | SQLite (default) | Supabase / PostgreSQL |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/operations.db` | `postgresql+asyncpg://postgres.<ref>:<pw>@…pooler.supabase.com:5432/postgres` |
| Engine | `NullPool`, `timeout=30` – a fresh connection per session, safe across event loops and background tasks | `pool_pre_ping=True`, `pool_size=5`, `max_overflow=10` |
| Schema creation | `create_tables()` from the models at startup | run `database/schema.sql` once, then `rls_policies.sql`, then optionally `seed.sql` |
| Ids | `str(uuid.uuid4())` from Python | `gen_random_uuid()` (needs `pgcrypto`) |
| `updated_at` | SQLAlchemy `onupdate=utcnow` | a `set_updated_at()` trigger installed on 14 tables |
| Auth | `POST /auth/demo-login` mints an HS256 JWT | Supabase issues the JWT; the backend verifies it with `SUPABASE_JWT_SECRET` |
| Concurrency | one writer; `database is locked` if two processes write | real MVCC |
| Checkpoints | `data/checkpoints.db` (a *second* SQLite file) | `langgraph-checkpoint-postgres` – see `08-langgraph.md` |

`backend/app/core/config.py::is_sqlite` is the only place the difference is branched on, and the
`/settings` endpoint reports which one is live.

## 4. Row-level security

The backend connects with the **service role** key and bypasses RLS because it enforces RBAC itself
(`require_role`). RLS is what protects rows when a browser talks to Supabase directly with the anon key.
The user's application role lives in the JWT claim `app_metadata.role`:

```sql
create or replace function app_role() returns text
language sql stable as $$
  select coalesce(
    nullif(current_setting('request.jwt.claims', true), '')::jsonb -> 'app_metadata' ->> 'role',
    'viewer'
  );
$$;
```

`database/rls_policies.sql` then:

1. `enable row level security` on all 19 tables (loop over an array – no copy-paste).
2. **Read** for every authenticated user on 17 business tables (`auth.role() = 'authenticated'`).
3. **Write/update** on `companies, contacts, leads, opportunities, activities, meetings, tasks, documents`
   only for `app_role() in ('operator','admin')`.
4. `approval_requests` update only for operator/admin — *the approval decision is the most security
   sensitive write in the product.*
5. `audit_logs`: admins read, **nobody** writes from the browser.
6. `customer_memory` / `episodic_memory`: readable, never written from the browser — agents write them
   through the service role.
7. `profiles`: a user sees and updates only their own row (`id = auth.uid()`), admins see all.

The important teaching point: **RLS is not a substitute for RBAC, it is the second layer.** Turn the
backend off and the browser still cannot approve an email as a viewer.

## Files to open

- `backend/app/models/entities.py` – all 19 models
- `database/schema.sql`, `database/rls_policies.sql`, `database/seed.sql`
- `database/migrations/README.md` – how to evolve the schema safely
- `backend/app/core/database.py` – `_make_engine`, `session_scope`, `create_tables`
- `backend/app/repositories/workflow.py` – `save_run_state`, `step_stats`, `write_audit`

## Command to run

```bash
make seed          # load sample_data into ./data/operations.db
make ingest        # index the knowledge base (semantic memory)
```

Inspect SQLite without extra tools:

```bash
.venv/Scripts/python.exe -c "import sqlite3;c=sqlite3.connect('data/operations.db');\
print('companies', c.execute('select count(*) from companies').fetchone()[0]);\
print('emails   ', c.execute('select count(*) from emails').fetchone()[0]);\
print('runs     ', c.execute('select count(*) from workflow_runs').fetchone()[0]);\
print('steps    ', c.execute('select count(*) from workflow_steps').fetchone()[0])"
```

## What students should observe

```text
seeded: {'profiles': 3, 'companies': 10, 'contacts': 15, 'opportunities': 6, 'activities': 20,
         'leads': 6, 'inbox': 8, 'meetings': 4, 'tasks': 6, 'memory_seeds': 8}
indexed 44 chunks
```

Run one workflow and query again: `workflow_runs` gains one row and `workflow_steps` gains **13** — one
per step, including the ones that were skipped. The steps table is written even for a run that stopped at
`understand_inquiry`, which is what makes "where do runs die?" a SQL question rather than a log grep.

## Modification students can try

Add a `leads.lost_reason` column: add it to `entities.py`, to `database/schema.sql`, expose it in
`app/schemas/common.py::Lead` and in `PATCH /leads/{id}`. Then ask the harder question — should it live in
a column or inside the existing `leads.qualification` JSON? Rule of thumb used throughout this project:
**if you will filter or group by it, it is a column.**

## Common errors

- Editing `sample_data/*.json` without reseeding → `make seed` (it is idempotent and skips a non-empty
  database; use `python scripts/seed.py --force` to overwrite).
- `database is locked` — two processes writing the same SQLite file. Stop the stray `run_demo.py`, or
  move to Postgres.
- Naming a JSON column `metadata` on a SQLAlchemy model → `InvalidRequestError`. Hence `memory_metadata`.
- Expecting `JSONB` operators (`->>`, `@>`) to work on SQLite. Keep queries engine-neutral.
- Running `database/schema.sql` against a Supabase project that already has data — it is `create table if
  not exists`, but `seed.sql` is not idempotent.

## Production extension

Move to Supabase, run `schema.sql` + `rls_policies.sql`, set `SUPABASE_JWT_SECRET` and drop the demo
login. Add a real migration tool (`alembic`) instead of `create_tables()`, partition `workflow_events` and
`audit_logs` by month, and add a retention job — an operations agent generates far more event rows than
business rows.
