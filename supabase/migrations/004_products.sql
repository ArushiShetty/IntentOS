-- Synthetic payment-operations product catalogue for IntentOS product comparison.
-- Review before applying in Supabase SQL Editor.

create table if not exists public.products (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid references public.workspaces(id) not null,
  sku text not null,
  name text not null,
  category text not null,
  monthly_price_minor bigint not null check (monthly_price_minor >= 0),
  currency text not null default 'INR',
  settlement_sla_hours int not null check (settlement_sla_hours > 0),
  transaction_fee_bps int not null check (transaction_fee_bps >= 0),
  supported_rails text not null,
  fraud_shield_included boolean not null default false,
  created_at timestamptz not null default now(),
  unique (workspace_id, sku)
);

create index if not exists products_workspace_idx on public.products(workspace_id, name);

alter table public.products enable row level security;

create policy "products_member_read" on public.products
  for select using (
    exists (
      select 1 from public.memberships m
      where m.workspace_id = products.workspace_id and m.user_id = auth.uid()
    )
  );

insert into public.products (
  workspace_id, sku, name, category, monthly_price_minor, currency, settlement_sla_hours, transaction_fee_bps, supported_rails, fraud_shield_included
) values
  ('00000000-0000-4000-8000-000000000001', 'PROD-SYN-01', 'Starter Checkout', 'Payment Gateway', 199900, 'INR', 48, 195, 'UPI, Cards, NetBanking', false),
  ('00000000-0000-4000-8000-000000000001', 'PROD-SYN-02', 'Growth Orchestrator', 'Smart Routing', 499900, 'INR', 24, 165, 'UPI, Cards, NetBanking, Wallets', true),
  ('00000000-0000-4000-8000-000000000001', 'PROD-SYN-03', 'Enterprise Vault', 'High-Volume Treasury', 1299900, 'INR', 4, 130, 'UPI, Cards, RTGS, NEFT, International', true),
  ('00000000-0000-4000-8000-000000000001', 'PROD-SYN-04', 'Instant UPI Rail', 'Real-Time Settlement', 299900, 'INR', 1, 95, 'UPI AutoPay, QR, Intent', false),
  ('00000000-0000-4000-8000-000000000001', 'PROD-SYN-05', 'Global Payouts Pro', 'Cross-Border Ops', 899900, 'INR', 12, 175, 'SWIFT, SEPA, ACH, UPI', true)
on conflict (workspace_id, sku) do nothing;
