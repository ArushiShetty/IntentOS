-- Synthetic product catalogue (24 items across 4 categories) for IntentOS Products service.
-- Review before applying in Supabase SQL Editor.

drop table if exists public.products cascade;

create table public.products (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid references public.workspaces(id) not null,
  sku text not null,
  name text not null,
  category text not null,
  monthly_price_minor bigint not null check (monthly_price_minor >= 0),
  currency text not null default 'INR',
  availability text not null default 'in_stock' check (availability in ('in_stock', 'limited', 'preorder')),
  stock_quantity int not null default 10 check (stock_quantity >= 0),
  description text not null default '',
  specs jsonb not null default '{}',
  settlement_sla_hours int not null default 24 check (settlement_sla_hours > 0),
  transaction_fee_bps int not null default 0 check (transaction_fee_bps >= 0),
  supported_rails text not null default '',
  fraud_shield_included boolean not null default false,
  created_at timestamptz not null default now(),
  unique (workspace_id, sku)
);

create index products_workspace_cat_price_idx
  on public.products(workspace_id, category, monthly_price_minor);

alter table public.products enable row level security;

create policy "products_member_read" on public.products
  for select using (
    exists (
      select 1 from public.memberships m
      where m.workspace_id = products.workspace_id and m.user_id = auth.uid()
    )
  );

insert into public.products (
  workspace_id, sku, name, category, monthly_price_minor, currency, availability, stock_quantity,
  description, specs, settlement_sla_hours, transaction_fee_bps, supported_rails, fraud_shield_included
) values
  -- Laptops (6 items, 5 under ₹80,000 = 8,000,000 minor paise)
  ('00000000-0000-4000-8000-000000000001', 'LAP-SYN-01', 'AeroBook 14 Lite (Synthetic)', 'Laptop', 5499900, 'INR', 'in_stock', 22, 'Lightweight operations ultrabook for finance teams.', '{"ram":"16GB","storage":"512GB SSD","processor":"Core Ultra 5","display":"14-inch FHD"}', 24, 0, 'Corporate Procurement', true),
  ('00000000-0000-4000-8000-000000000001', 'LAP-SYN-02', 'Vortex Pro 15 (Synthetic)', 'Laptop', 6899900, 'INR', 'in_stock', 15, 'High-memory workstation for ledger reconciliation.', '{"ram":"16GB","storage":"1TB SSD","processor":"Ryzen 7 7840U","display":"15.6-inch IPS"}', 24, 0, 'Corporate Procurement', true),
  ('00000000-0000-4000-8000-000000000001', 'LAP-SYN-03', 'ThinkSlate M3 (Synthetic)', 'Laptop', 7499900, 'INR', 'limited', 6, 'Long-battery business laptop with hardware TPM.', '{"ram":"24GB","storage":"512GB SSD","processor":"Core Ultra 7","display":"14-inch QHD"}', 24, 0, 'Corporate Procurement', true),
  ('00000000-0000-4000-8000-000000000001', 'LAP-SYN-04', 'ZenDesk Air 13 (Synthetic)', 'Laptop', 4999900, 'INR', 'in_stock', 30, 'Entry-level analyst laptop with matte anti-glare panel.', '{"ram":"8GB","storage":"512GB SSD","processor":"Core i5-1335U","display":"13.3-inch FHD"}', 24, 0, 'Corporate Procurement', false),
  ('00000000-0000-4000-8000-000000000001', 'LAP-SYN-05', 'PulseBook 14 (Synthetic)', 'Laptop', 7850000, 'INR', 'in_stock', 11, 'Developer-grade laptop with dual Thunderbolt ports.', '{"ram":"32GB","storage":"1TB SSD","processor":"Ryzen 7 Pro","display":"14-inch OLED"}', 24, 0, 'Corporate Procurement', true),
  ('00000000-0000-4000-8000-000000000001', 'LAP-SYN-06', 'Titan Studio 16 (Synthetic)', 'Laptop', 11899900, 'INR', 'in_stock', 5, 'Flagship 16-inch workstation for data engineering.', '{"ram":"32GB","storage":"2TB SSD","processor":"Core Ultra 9","display":"16-inch MiniLED"}', 24, 0, 'Corporate Procurement', true),
  -- Payment Gateways (6 items)
  ('00000000-0000-4000-8000-000000000001', 'PGW-SYN-01', 'Starter Checkout', 'Payment Gateway', 199900, 'INR', 'in_stock', 100, 'Standard checkout link and hosted payment page.', '{"uptime_sla":"99.9%","webhooks":"REST"}', 48, 195, 'UPI, Cards, NetBanking', false),
  ('00000000-0000-4000-8000-000000000001', 'PGW-SYN-02', 'Growth Orchestrator', 'Payment Gateway', 499900, 'INR', 'in_stock', 100, 'Smart multi-acquirer routing with auto-retries.', '{"uptime_sla":"99.95%","webhooks":"REST + Signed"}', 24, 165, 'UPI, Cards, NetBanking, Wallets', true),
  ('00000000-0000-4000-8000-000000000001', 'PGW-SYN-03', 'Instant UPI Rail', 'Payment Gateway', 299900, 'INR', 'in_stock', 100, 'Zero-MDR UPI Intent and AutoPay mandates.', '{"uptime_sla":"99.95%","mandates":"UPI AutoPay"}', 1, 95, 'UPI AutoPay, QR, Intent', false),
  ('00000000-0000-4000-8000-000000000001', 'PGW-SYN-04', 'Subscription Billing Core', 'Payment Gateway', 399900, 'INR', 'in_stock', 100, 'Recurring card & e-mandate billing engine.', '{"dunning":"Automated","proration":"Yes"}', 24, 180, 'Cards, eNACH, UPI', true),
  ('00000000-0000-4000-8000-000000000001', 'PGW-SYN-05', 'Omnichannel Link Hub', 'Payment Gateway', 249900, 'INR', 'limited', 18, 'Shareable payment links over SMS and WhatsApp.', '{"expiry_rules":"Custom"}', 24, 190, 'UPI, Cards', false),
  ('00000000-0000-4000-8000-000000000001', 'PGW-SYN-06', 'Enterprise Gateway Mesh', 'Payment Gateway', 999900, 'INR', 'in_stock', 50, 'Dedicated VPC gateway with custom acquirer weights.', '{"uptime_sla":"99.99%","dedicated_ip":"Yes"}', 4, 125, 'UPI, Cards, NetBanking, International', true),
  -- Treasury & Payouts (6 items)
  ('00000000-0000-4000-8000-000000000001', 'TRS-SYN-01', 'Enterprise Vault', 'Treasury & Payouts', 1299900, 'INR', 'in_stock', 40, 'Automated treasury sweeps and T+0 payouts.', '{"rails":"RTGS, NEFT, IMPS","approval_rules":"Multi-sig"}', 4, 130, 'UPI, Cards, RTGS, NEFT, International', true),
  ('00000000-0000-4000-8000-000000000001', 'TRS-SYN-02', 'Global Payouts Pro', 'Treasury & Payouts', 899900, 'INR', 'in_stock', 35, 'Cross-border vendor payouts with FX lock.', '{"currencies":"28+","compliance":"FEMA/LRS"}', 12, 175, 'SWIFT, SEPA, ACH, UPI', true),
  ('00000000-0000-4000-8000-000000000001', 'TRS-SYN-03', 'Escrow Ledger Lite', 'Treasury & Payouts', 599900, 'INR', 'in_stock', 25, 'Split-settlement marketplace escrow accounts.', '{"split_rules":"Up to 20"}', 24, 150, 'IMPS, NEFT, UPI', false),
  ('00000000-0000-4000-8000-000000000001', 'TRS-SYN-04', 'Payroll Disbursal API', 'Treasury & Payouts', 449900, 'INR', 'in_stock', 60, 'Bulk salary and contractor payouts with TDS tags.', '{"batch_limit":"10,000 rows"}', 6, 110, 'IMPS, NEFT', true),
  ('00000000-0000-4000-8000-000000000001', 'TRS-SYN-05', 'Reconciliation Engine', 'Treasury & Payouts', 649900, 'INR', 'limited', 9, 'Automated UTR matching against bank statements.', '{"auto_match":"99.2%"}', 12, 0, 'Bank Feeds, SFTP', true),
  ('00000000-0000-4000-8000-000000000001', 'TRS-SYN-06', 'Instant Refund Desk', 'Treasury & Payouts', 349900, 'INR', 'in_stock', 45, 'Source-to-source instant refund orchestration.', '{"sla":"Under 60s"}', 1, 85, 'UPI, IMPS, Cards', true),
  -- POS & Hardware (6 items)
  ('00000000-0000-4000-8000-000000000001', 'POS-SYN-01', 'Pocket Tap Terminal', 'POS & Hardware', 899900, 'INR', 'in_stock', 40, 'NFC tap-to-pay reader with 4G eSIM.', '{"battery":"48h","connectivity":"4G + WiFi"}', 24, 150, 'NFC, Chip, UPI QR', false),
  ('00000000-0000-4000-8000-000000000001', 'POS-SYN-02', 'Smart Countertop Pro', 'POS & Hardware', 1499900, 'INR', 'in_stock', 18, 'Dual-screen Android POS with thermal printer.', '{"printer":"58mm thermal","display":"Dual touch"}', 24, 140, 'NFC, Chip, Magstripe, UPI QR', true),
  ('00000000-0000-4000-8000-000000000001', 'POS-SYN-03', 'Dynamic QR Soundbox', 'POS & Hardware', 249900, 'INR', 'in_stock', 85, 'Voice-confirmed dynamic UPI QR counter unit.', '{"audio":"8W speaker","languages":"10"}', 1, 0, 'UPI QR', false),
  ('00000000-0000-4000-8000-000000000001', 'POS-SYN-04', 'Kiosk Self-Pay 21', 'POS & Hardware', 4299900, 'INR', 'preorder', 4, '21-inch retail self-checkout payment kiosk.', '{"display":"21-inch FHD","scanner":"2D Barcode"}', 24, 135, 'NFC, UPI QR, Cards', true),
  ('00000000-0000-4000-8000-000000000001', 'POS-SYN-05', 'Fleet Fuel Terminal', 'POS & Hardware', 1999900, 'INR', 'limited', 7, 'Ruggedized IP65 outdoor payment terminal.', '{"rating":"IP65","temp":"-10C to 55C"}', 24, 160, 'NFC, Chip, Fleet Card', true),
  ('00000000-0000-4000-8000-000000000001', 'POS-SYN-06', 'SoftPOS Android SDK', 'POS & Hardware', 149900, 'INR', 'in_stock', 200, 'Turn NFC Android phones into contactless terminals.', '{"certification":"PCI MPoC"}', 24, 145, 'NFC Tap-to-Pay', true)
on conflict (workspace_id, sku) do nothing;
