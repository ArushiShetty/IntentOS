-- Tenant-scoped scalability indexes and DB-side report aggregation.
-- Review before applying in Supabase SQL Editor.

create index if not exists transactions_workspace_ref_idx
  on public.transactions(workspace_id, reference);

create index if not exists transactions_workspace_amount_idx
  on public.transactions(workspace_id, status, amount_minor, created_at desc);

create index if not exists tickets_workspace_status_created_idx
  on public.tickets(workspace_id, status, created_at desc);

create index if not exists products_workspace_avail_price_idx
  on public.products(workspace_id, availability, category, monthly_price_minor);

create or replace function public.get_monthly_report_summary(
  p_workspace_id uuid,
  p_from timestamptz,
  p_to timestamptz
)
returns jsonb
language sql
security invoker
as $$
  with scoped as (
    select status, failure_code, amount_minor
    from public.transactions
    where workspace_id = p_workspace_id
      and created_at >= p_from
      and created_at < p_to
  ),
  status_agg as (
    select coalesce(jsonb_object_agg(status, cnt), '{}'::jsonb) as breakdown
    from (select status, count(*)::int as cnt from scoped group by status) s
  ),
  failure_agg as (
    select coalesce(jsonb_object_agg(failure_code, cnt), '{}'::jsonb) as breakdown
    from (
      select failure_code, count(*)::int as cnt
      from scoped
      where status = 'failed' and failure_code is not null
      group by failure_code
    ) f
  )
  select jsonb_build_object(
    'total_transactions', (select count(*)::int from scoped),
    'total_amount_minor', (select coalesce(sum(amount_minor), 0)::bigint from scoped),
    'succeeded_amount_minor', (select coalesce(sum(amount_minor), 0)::bigint from scoped where status = 'succeeded'),
    'failed_amount_minor', (select coalesce(sum(amount_minor), 0)::bigint from scoped where status = 'failed'),
    'status_breakdown', (select breakdown from status_agg),
    'failure_codes', (select breakdown from failure_agg)
  );
$$;
