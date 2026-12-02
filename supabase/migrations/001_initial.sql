-- Review before applying to a fresh Supabase project. All data synthetic.
-- RLS is enabled below; apply 002_rls_policies.sql before exposing client access.
create table if not exists public.workspaces (
  id uuid primary key default gen_random_uuid(),
  name text not null
);

create table if not exists public.memberships (
  workspace_id uuid references public.workspaces(id) not null,
  user_id uuid references auth.users(id) not null,
  role text not null check (role in ('viewer', 'operator', 'admin')),
  primary key (workspace_id, user_id)
);

create table if not exists public.transactions (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid references public.workspaces(id) not null,
  reference text not null,
  customer_label text not null default 'Synthetic Merchant',
  amount_minor bigint not null check (amount_minor >= 0),
  currency text not null default 'INR',
  status text not null check (status in ('failed', 'succeeded', 'pending')),
  failure_code text,
  failure_detail text,
  created_at timestamptz not null default now(),
  unique (workspace_id, reference),
  unique (workspace_id, id)
);

create table if not exists public.tickets (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid references public.workspaces(id) not null,
  transaction_id uuid not null,
  summary text not null default 'Payment failure investigation',
  status text not null default 'open' check (status in ('open', 'resolved')),
  created_by uuid references auth.users(id) not null,
  created_at timestamptz not null default now(),
  foreign key (workspace_id, transaction_id) references public.transactions(workspace_id, id),
  unique (workspace_id, transaction_id)
);

create table if not exists public.runs (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid references public.workspaces(id) not null,
  actor_id uuid references auth.users(id) not null,
  intent jsonb not null,
  plan jsonb not null,
  plan_hash text not null default '',
  status text not null check (status in ('planned', 'approved', 'running', 'completed', 'failed', 'blocked', 'cancelled')),
  approved_by uuid references auth.users(id),
  approved_at timestamptz,
  expires_at timestamptz,
  idempotency_key text,
  result jsonb not null default '{}',
  created_at timestamptz not null default now(),
  unique (workspace_id, idempotency_key)
);

create table if not exists public.run_events (
  id bigint generated always as identity primary key,
  run_id uuid references public.runs(id) not null,
  action text not null,
  status text not null,
  detail jsonb not null default '{}',
  created_at timestamptz not null default now()
);

create index if not exists memberships_user_idx on public.memberships(user_id);
create index if not exists transactions_filter_idx on public.transactions(workspace_id, status, created_at desc);
create index if not exists runs_workspace_idx on public.runs(workspace_id, created_at desc);
create index if not exists run_events_run_idx on public.run_events(run_id, id);

alter table public.workspaces enable row level security;
alter table public.memberships enable row level security;
alter table public.transactions enable row level security;
alter table public.tickets enable row level security;
alter table public.runs enable row level security;
alter table public.run_events enable row level security;
