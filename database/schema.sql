-- Meridian Operations Agent - PostgreSQL / Supabase schema
-- Run in the Supabase SQL editor (or psql) BEFORE rls_policies.sql and seed.sql.
-- SQLAlchemy models in backend/app/models/entities.py mirror this schema (SQLite-portable).

create extension if not exists "pgcrypto";

create table if not exists profiles (
  id uuid primary key default gen_random_uuid(),
  email text unique not null,
  full_name text not null,
  role text not null default 'operator' check (role in ('admin','operator','viewer')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists companies (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  domain text not null default '',
  industry text not null default '',
  size_band text not null default '51-200',
  region text not null default 'north-america',
  website text not null default '',
  is_existing_customer boolean not null default false,
  crm_id text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists companies_domain_idx on companies (lower(domain));

create table if not exists contacts (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  name text not null,
  email text not null,
  title text not null default '',
  phone text,
  crm_id text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists contacts_email_idx on contacts (lower(email));

create table if not exists emails (
  id uuid primary key default gen_random_uuid(),
  message_id text not null default '',
  from_email text not null,
  from_name text not null default '',
  to_email text not null default 'sales@meridian.demo',
  subject text not null default '',
  body text not null default '',
  received_at timestamptz not null default now(),
  folder text not null default 'inbox' check (folder in ('inbox','processed')),
  classification text,
  processed boolean not null default false,
  injection_flagged boolean not null default false,
  lead_id uuid,
  workflow_run_id uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists leads (
  id uuid primary key default gen_random_uuid(),
  contact_id uuid not null references contacts(id),
  company_id uuid not null references companies(id),
  email_id uuid,
  source text not null default 'email',
  status text not null default 'new',
  score double precision,
  fit text,
  estimated_value double precision,
  owner text,
  notes text not null default '',
  inquiry_summary text not null default '',
  qualification jsonb,
  research jsonb,
  drafted_reply jsonb,
  workflow_run_id uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists leads_status_idx on leads (status);

create table if not exists opportunities (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id),
  lead_id uuid,
  name text not null,
  stage text not null default 'discovery',
  amount double precision not null default 0,
  close_date timestamptz,
  owner text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists activities (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id),
  contact_id uuid,
  type text not null default 'note',
  summary text not null default '',
  occurred_at timestamptz not null default now(),
  actor text not null default 'human',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists meetings (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid,
  company_id uuid,
  title text not null,
  "start" timestamptz not null,
  "end" timestamptz not null,
  attendees jsonb not null default '[]'::jsonb,
  location text not null default 'video',
  status text not null default 'proposed',
  provider text not null default 'mock',
  external_id text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists tasks (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid,
  company_id uuid,
  title text not null,
  description text not null default '',
  due_at timestamptz not null,
  status text not null default 'open',
  owner text not null default 'sales-team',
  created_by text not null default 'agent',
  kind text not null default 'follow_up',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists documents (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid,
  company_id uuid,
  kind text not null default 'sales_brief',
  title text not null,
  content text not null default '',
  created_by text not null default 'agent',
  storage_path text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists workflow_runs (
  id uuid primary key,
  lead_id uuid not null references leads(id),
  company_name text not null default '',
  status text not null default 'running',
  current_step text,
  thread_id text not null default '',
  injected_fault text,
  state jsonb not null default '{}'::jsonb,
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  duration_ms integer,
  triggered_by text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists workflow_steps (
  id uuid primary key default gen_random_uuid(),
  workflow_run_id uuid not null references workflow_runs(id) on delete cascade,
  name text not null,
  status text not null default 'pending',
  agent text,
  summary text,
  started_at timestamptz,
  finished_at timestamptz,
  duration_ms integer
);

create table if not exists workflow_events (
  id uuid primary key default gen_random_uuid(),
  workflow_run_id uuid not null,
  lead_id uuid,
  event_type text not null,
  step text,
  tool text,
  message text not null default '',
  duration_ms integer,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists workflow_events_run_idx on workflow_events (workflow_run_id, created_at);

create table if not exists agent_messages (
  id uuid primary key default gen_random_uuid(),
  workflow_run_id uuid not null,
  from_agent text not null,
  to_agent text not null,
  task text not null,
  context jsonb not null default '{}'::jsonb,
  result jsonb,
  created_at timestamptz not null default now()
);

create table if not exists agent_actions (
  id uuid primary key default gen_random_uuid(),
  workflow_run_id uuid,
  lead_id uuid,
  agent text not null,
  action text not null,
  summary text not null default '',
  status text not null default 'executed',
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists approval_requests (
  id uuid primary key default gen_random_uuid(),
  workflow_run_id uuid,
  lead_id uuid,
  company_name text not null default '',
  action_type text not null default 'send_email',
  summary text not null default '',
  payload jsonb not null default '{}'::jsonb,
  risk_level text not null default 'medium',
  status text not null default 'pending' check (status in ('pending','approved','rejected')),
  requested_by text not null default 'agent',
  decided_by text,
  decision_note text,
  decided_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists customer_memory (
  id uuid primary key default gen_random_uuid(),
  company_id uuid,
  content text not null,
  memory_metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists episodic_memory (
  id uuid primary key default gen_random_uuid(),
  company_id uuid,
  workflow_run_id uuid,
  content text not null,
  memory_metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists audit_logs (
  id uuid primary key default gen_random_uuid(),
  actor text not null,
  actor_type text not null default 'user',
  action text not null,
  resource_type text not null default '',
  resource_id text,
  details jsonb not null default '{}'::jsonb,
  request_id text,
  created_at timestamptz not null default now()
);
create index if not exists audit_logs_created_idx on audit_logs (created_at desc);

-- updated_at trigger
create or replace function set_updated_at() returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;
do $$
declare t text;
begin
  for t in select unnest(array['profiles','companies','contacts','emails','leads','opportunities','activities',
                               'meetings','tasks','documents','workflow_runs','approval_requests',
                               'customer_memory','episodic_memory'])
  loop
    execute format('drop trigger if exists %s_updated_at on %s', t, t);
    execute format('create trigger %s_updated_at before update on %s for each row execute function set_updated_at()', t, t);
  end loop;
end $$;
