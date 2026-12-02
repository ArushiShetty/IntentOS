-- Synthetic demo workspaces and transactions (no real customer or card data).
-- Apply after 001_initial.sql and 002_rls_policies.sql.

insert into public.workspaces (id, name) values
  ('00000000-0000-4000-8000-000000000001', 'SpectoV Demo Payments'),
  ('00000000-0000-4000-8000-000000000002', 'Isolated Sandbox Org')
on conflict (id) do nothing;

insert into public.transactions (
  workspace_id, reference, customer_label, amount_minor, currency, status, failure_code, failure_detail, created_at
) values
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1001', 'Apex Cloud Retail (Synthetic)', 249900, 'INR', 'failed', 'gateway_timeout', 'Upstream processor timed out after 12s during capture.', now() - interval '1 day'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1002', 'Northstar Logistics (Synthetic)', 89500, 'INR', 'failed', 'insufficient_funds', 'Issuer declined debit due to insufficient balance.', now() - interval '2 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1003', 'BluePeak SaaS (Synthetic)', 499900, 'INR', 'failed', 'suspected_fraud', 'Velocity rule triggered manual review threshold.', now() - interval '2 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1004', 'Kiteworks Studio (Synthetic)', 125000, 'INR', 'failed', 'expired_card', 'Stored mandate card expired prior to settlement.', now() - interval '3 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1005', 'Orbit Hardware (Synthetic)', 310000, 'INR', 'failed', 'duplicate_attempt', 'Idempotency collision detected on retry window.', now() - interval '4 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1006', 'Verve Diagnostics (Synthetic)', 175000, 'INR', 'failed', 'gateway_timeout', 'Settlement bridge returned 504 during batch close.', now() - interval '5 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1007', 'Lumen Energy (Synthetic)', 640000, 'INR', 'failed', 'insufficient_funds', 'Corporate account balance below invoice total.', now() - interval '6 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1008', 'Cedar Foods (Synthetic)', 92000, 'INR', 'failed', 'expired_card', 'Virtual card token expired before capture.', now() - interval '10 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1009', 'Pulse Media (Synthetic)', 415000, 'INR', 'failed', 'suspected_fraud', 'Geo-mismatch flag raised by risk engine.', now() - interval '14 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1010', 'Harbor Freight Co (Synthetic)', 288000, 'INR', 'failed', 'duplicate_attempt', 'Repeated authorization request within 30 seconds.', now() - interval '19 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1011', 'Solstice Labs (Synthetic)', 199900, 'INR', 'succeeded', null, null, now() - interval '1 day'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1012', 'Nimbus Mobility (Synthetic)', 540000, 'INR', 'succeeded', null, null, now() - interval '2 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1013', 'Kestrel Bio (Synthetic)', 325000, 'INR', 'succeeded', null, null, now() - interval '3 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1014', 'Atlas Commerce (Synthetic)', 149000, 'INR', 'succeeded', null, null, now() - interval '5 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1015', 'Beacon Edu (Synthetic)', 88000, 'INR', 'succeeded', null, null, now() - interval '7 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1016', 'Sierra FinOps (Synthetic)', 710000, 'INR', 'succeeded', null, null, now() - interval '9 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1017', 'Canyon Robotics (Synthetic)', 430000, 'INR', 'succeeded', null, null, now() - interval '12 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1018', 'Driftwood Supply (Synthetic)', 210000, 'INR', 'succeeded', null, null, now() - interval '16 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1019', 'Aether Telecom (Synthetic)', 365000, 'INR', 'succeeded', null, null, now() - interval '21 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1020', 'Meridian Health (Synthetic)', 590000, 'INR', 'succeeded', null, null, now() - interval '25 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1021', 'Cobalt Transit (Synthetic)', 155000, 'INR', 'succeeded', null, null, now() - interval '28 days'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1022', 'Zenith Apparel (Synthetic)', 112000, 'INR', 'pending', null, null, now() - interval '4 hours'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1023', 'Vector Analytics (Synthetic)', 275000, 'INR', 'pending', null, null, now() - interval '12 hours'),
  ('00000000-0000-4000-8000-000000000001', 'PAY-SYN-1024', 'Nova Freight (Synthetic)', 184000, 'INR', 'pending', null, null, now() - interval '1 day'),
  ('00000000-0000-4000-8000-000000000002', 'ISO-SYN-9001', 'Isolated Tenant Alpha (Synthetic)', 330000, 'INR', 'failed', 'gateway_timeout', 'Isolated workspace test record.', now() - interval '1 day')
on conflict (workspace_id, reference) do nothing;

-- After creating test users in Supabase Auth and assigning memberships,
-- insert initial sample tickets referencing those auth.users IDs.
