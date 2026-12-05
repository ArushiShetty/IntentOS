-- The browser authenticates with Supabase. Durable writes and audit records
-- go through the IntentOS API, which enforces approval and records the actor.
begin;

revoke insert, update, delete, truncate on public.tickets, public.runs, public.run_events
  from public, anon, authenticated;

drop policy if exists tickets_operator_insert on public.tickets;
drop policy if exists runs_member_insert on public.runs;
drop policy if exists runs_member_read on public.runs;

create policy runs_actor_or_workspace_admin_read on public.runs
  for select to authenticated using (
    exists (
      select 1 from public.memberships m
      where m.workspace_id = runs.workspace_id and m.user_id = auth.uid()
        and (runs.actor_id = auth.uid() or m.role = 'admin')
    )
  );

-- The run-events read policy already joins public.runs, so the same
-- workspace and actor visibility applies to events through that lookup.
commit;
