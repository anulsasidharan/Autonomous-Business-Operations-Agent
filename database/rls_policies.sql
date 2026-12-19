-- Row Level Security for Supabase.
--
-- TEACHING POINT: the backend talks to Postgres with the *service role* key and
-- bypasses RLS (it enforces RBAC itself). RLS protects data when the browser
-- talks to Supabase directly with the anon key + a user JWT. The user's app
-- role lives in the JWT claim  app_metadata.role  ('admin' | 'operator' | 'viewer').

create or replace function app_role() returns text
language sql stable as $$
  select coalesce(
    nullif(current_setting('request.jwt.claims', true), '')::jsonb -> 'app_metadata' ->> 'role',
    'viewer'
  );
$$;

do $$
declare t text;
begin
  for t in select unnest(array['profiles','companies','contacts','emails','leads','opportunities','activities',
                               'meetings','tasks','documents','workflow_runs','workflow_steps','workflow_events',
                               'agent_messages','agent_actions','approval_requests','customer_memory',
                               'episodic_memory','audit_logs'])
  loop
    execute format('alter table %s enable row level security', t);
  end loop;
end $$;

-- profiles: users see themselves; admins see everyone
drop policy if exists profiles_self_read on profiles;
create policy profiles_self_read on profiles for select using (id = auth.uid() or app_role() = 'admin');
drop policy if exists profiles_self_update on profiles;
create policy profiles_self_update on profiles for update using (id = auth.uid()) with check (id = auth.uid());

-- read access for every authenticated operations user
do $$
declare t text;
begin
  for t in select unnest(array['companies','contacts','emails','leads','opportunities','activities','meetings',
                               'tasks','documents','workflow_runs','workflow_steps','workflow_events',
                               'agent_messages','agent_actions','approval_requests','customer_memory','episodic_memory'])
  loop
    execute format('drop policy if exists %s_read on %s', t, t);
    execute format('create policy %s_read on %s for select using (auth.role() = ''authenticated'')', t, t);
  end loop;
end $$;

-- operators and admins can write CRM objects, tasks, meetings, documents
do $$
declare t text;
begin
  for t in select unnest(array['companies','contacts','leads','opportunities','activities','meetings','tasks','documents'])
  loop
    execute format('drop policy if exists %s_write on %s', t, t);
    execute format('create policy %s_write on %s for insert with check (app_role() in (''operator'',''admin''))', t, t);
    execute format('drop policy if exists %s_update on %s', t, t);
    execute format('create policy %s_update on %s for update using (app_role() in (''operator'',''admin''))', t, t);
  end loop;
end $$;

-- approvals: only operators/admins decide
drop policy if exists approval_requests_update on approval_requests;
create policy approval_requests_update on approval_requests for update using (app_role() in ('operator','admin'));

-- audit logs: admins read, nobody edits from the browser
drop policy if exists audit_logs_admin_read on audit_logs;
create policy audit_logs_admin_read on audit_logs for select using (app_role() = 'admin');

-- memory tables: never written from the browser (agents write via the service role)
