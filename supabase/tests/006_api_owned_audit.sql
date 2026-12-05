-- Run against a disposable PostgreSQL database only.
\set ON_ERROR_STOP on
create schema auth;
create table auth.users (id uuid primary key);
create function auth.uid() returns uuid language sql stable as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid;
$$;
create role anon;
create role authenticated;
create role service_role bypassrls;
grant usage on schema auth to anon, authenticated, service_role;
\ir ../migrations/001_initial.sql
\ir ../migrations/002_rls_policies.sql
grant select, insert, update, delete, truncate on all tables in schema public to authenticated, anon, service_role;
\ir ../migrations/006_api_owned_audit.sql

begin;
insert into auth.users values
  ('10000000-0000-4000-8000-000000000001'),
  ('10000000-0000-4000-8000-000000000002'),
  ('10000000-0000-4000-8000-000000000003'),
  ('10000000-0000-4000-8000-000000000004');
insert into public.workspaces values
  ('00000000-0000-4000-8000-000000000001', 'One'),
  ('00000000-0000-4000-8000-000000000002', 'Two');
insert into public.memberships values
  ('00000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001', 'admin'),
  ('00000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000002', 'operator'),
  ('00000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000003', 'viewer'),
  ('00000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000004', 'viewer');
grant usage on sequence public.run_events_id_seq to service_role;

set local role service_role;
insert into public.runs (id, workspace_id, actor_id, intent, plan, status) values
  ('20000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000002', '{}', '{}', 'completed'),
  ('20000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000003', '{}', '{}', 'completed'),
  ('20000000-0000-4000-8000-000000000003', '00000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000004', '{}', '{}', 'completed');
insert into public.run_events (run_id, action, status) select id, 'verification', 'completed' from public.runs;
\echo PASS service-role writes remain available

set local role authenticated;
do $$
declare
  actor record;
  run_count int;
  event_count int;
begin
  for actor in select * from (values
    ('10000000-0000-4000-8000-000000000001', 'admin', 2),
    ('10000000-0000-4000-8000-000000000002', 'operator', 1),
    ('10000000-0000-4000-8000-000000000003', 'viewer', 1),
    ('10000000-0000-4000-8000-000000000004', 'isolated viewer', 1)
  ) as expected(user_id, label, visible) loop
    perform set_config('request.jwt.claim.sub', actor.user_id, true);
    select count(*) into run_count from public.runs
      where (actor.label = 'admin'
             and workspace_id = '00000000-0000-4000-8000-000000000001') or actor_id = actor.user_id::uuid;
    if (select count(*) from public.runs) <> actor.visible or run_count <> actor.visible then
      raise exception 'Unexpected run scope for %', actor.label;
    end if;
    select count(*) into event_count from public.run_events;
    if event_count <> actor.visible then
      raise exception 'Unexpected event scope for %', actor.label;
    end if;
    raise notice 'PASS % run and event scope', actor.label;
  end loop;
end $$;

do $$
declare
  table_name text;
  privilege text;
begin
  foreach table_name in array array['tickets', 'runs', 'run_events'] loop
    foreach privilege in array array['insert', 'update', 'delete', 'truncate'] loop
      if has_table_privilege('authenticated', 'public.' || table_name, privilege)
        or has_table_privilege('anon', 'public.' || table_name, privilege) then
        raise exception '% unexpectedly granted on %', privilege, table_name;
      end if;
    end loop;
    raise notice 'PASS direct client writes denied on %', table_name;
  end loop;
end $$;

set local role anon;
select set_config('request.jwt.claim.sub', '', true);
do $$ begin
  if exists (select from public.runs) or exists (select from public.run_events) then
    raise exception 'Anonymous audit read allowed';
  end if;
end $$;
\echo PASS anonymous audit read denied
rollback;
