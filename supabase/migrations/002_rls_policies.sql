-- Least-privilege membership-based RLS policies for Supabase.
-- Apply after 001_initial.sql.

create policy "workspaces_member_read" on public.workspaces
  for select using (
    exists (
      select 1 from public.memberships m
      where m.workspace_id = workspaces.id and m.user_id = auth.uid()
    )
  );

create policy "memberships_self_read" on public.memberships
  for select using (user_id = auth.uid());

create policy "transactions_member_read" on public.transactions
  for select using (
    exists (
      select 1 from public.memberships m
      where m.workspace_id = transactions.workspace_id and m.user_id = auth.uid()
    )
  );

create policy "tickets_member_read" on public.tickets
  for select using (
    exists (
      select 1 from public.memberships m
      where m.workspace_id = tickets.workspace_id and m.user_id = auth.uid()
    )
  );

create policy "tickets_operator_insert" on public.tickets
  for insert with check (
    created_by = auth.uid()
    and exists (
      select 1 from public.memberships m
      where m.workspace_id = tickets.workspace_id
        and m.user_id = auth.uid()
        and m.role in ('operator', 'admin')
    )
  );

create policy "runs_member_read" on public.runs
  for select using (
    exists (
      select 1 from public.memberships m
      where m.workspace_id = runs.workspace_id and m.user_id = auth.uid()
    )
  );

create policy "runs_member_insert" on public.runs
  for insert with check (
    actor_id = auth.uid()
    and exists (
      select 1 from public.memberships m
      where m.workspace_id = runs.workspace_id and m.user_id = auth.uid()
    )
  );

create policy "run_events_member_read" on public.run_events
  for select using (
    exists (
      select 1 from public.runs r
      join public.memberships m on m.workspace_id = r.workspace_id
      where r.id = run_events.run_id and m.user_id = auth.uid()
    )
  );
