# IntentOS — Frontend Integration Contract (for Cursor)

This document defines the exact, verified backend API, authentication, shared state, action dispatcher, pagination/synchronization, approval, and efficiency-metric contracts for the IntentOS frontend.

---

## 1. Routes

- `/` — Public homepage (no auth required; synthetic demo overview + efficiency benchmarks + Sign In CTA).
- `/login` — Supabase Auth sign-in page (`AuthGate.tsx`). Redirects to `/app/overview` when authenticated.
- `/app/overview` — Workspace overview & quick navigation.
- `/app/intent` — Intent Studio (execution inspector, approval gate preview, retry/recovery, timeline).
- `/app/transactions` — Payments service (50/page server-paginated table + exact-record highlight + detail drawer).
- `/app/products` — Products catalogue + 3-product comparison drawer.
- `/app/tickets` — Support tickets queue + status filter + highlighted newly created/resolved tickets.
- `/app/reports` — Calendar-month operations report + CSV export.
- `/app/history` — Role-aware workflow audit history (`viewer`/`operator`: own runs; `admin`: workspace-wide).

---

## 2. Authentication & Session Hooks

- **Provider:** Supabase Auth (`VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`). Never embed `service_role` keys in frontend code.
- **Session Persistence:** `loadStoredSession()` / `restoreSession()` restores access + refresh tokens and calls `GET /me` with `Authorization: Bearer <access_token>`.
- **Sign-out (`handleLogout`):** Clears stored session and resets all workspace-scoped state (`transactions`, `products`, `tickets`, `runs`, `selectedTransaction`, `detailOpen`, `selectedProductIds`, `report`, `studioHandoff`) before navigating to `/`.
- **Evaluator Isolation:** Public/evaluator accounts use standard Supabase Auth email/password login with `viewer` or `operator` role in the synthetic demo workspace (`00000000-0000-4000-8000-000000000001`). Never ship `admin` credentials in frontend code.

---

## 3. API Endpoints & Schemas

All `/app/*` API calls require `Authorization: Bearer <token>`. Responses include `X-IntentOS-Timing-Ms`.

- `GET /health` -> `{ ok, auth_mode, production_mode }`
- `GET /me` -> `{ user_id, email, name, workspace_id, workspace_name, role, auth_mode }`
- `GET /transactions?status=&search=&from=&to=&min_amount_minor=&limit=50&offset=0` -> `{ workspace_id, items: Transaction[] }`
- `GET /transactions/{id}` -> `{ transaction: Transaction, ticket: Ticket | null }`
- `GET /products?category=&availability=&max_price_minor=&sort_by=price_asc&search=&limit=50&offset=0` -> `{ workspace_id, items: Product[] }`
- `GET /tickets?status=&search=&limit=50&offset=0` -> `{ workspace_id, items: Ticket[] }`
- `POST /tickets` `{ transaction_id, summary }` -> `201 { ticket }` (also records `manual_create_ticket` audit run; `409` on duplicate; `403` for `viewer`)
- `PATCH /tickets/{ticket_id}` `{ status: 'open' | 'resolved' }` -> `200 { ticket }` (also records `manual_update_ticket` audit run; `403` for `viewer`)
- `GET /reports/monthly?from=&to=&days=` -> `{ date_from, date_to, period_label, total_transactions, total_amount_minor, succeeded_amount_minor, failed_amount_minor, currency, status_breakdown, failure_codes, csv_path }`
- `GET /reports/monthly.csv?from=&to=&days=` -> `text/csv` attachment
- `POST /intents/interpret` `{ text, context: IntentContext }` -> `StructuredIntent`
- `POST /runs/plan` `{ intent, context, auto_execute_readonly, simulate_transient_failure }` -> `{ run: RunRecord, events: RunEvent[] }`
- `POST /runs/{run_id}/approve-and-execute` `{ idempotency_key?, simulate_transient_failure? }` -> `{ run, events }` (`409` if expired/stale scope or plan hash mismatch)
- `POST /runs/{run_id}/execute` `{ idempotency_key?, simulate_transient_failure? }` -> `{ run, events }` (retries failed/planned run without duplicating writes)
- `POST /runs/{run_id}/ui-ack` `{ confirmed_actions: UiActionType[], route, selected_transaction_id, detail_open }` -> `{ run, events }`
- `GET /runs?status=&from=&to=&limit=20&offset=0` -> `{ workspace_id, scope: 'self' | 'workspace', items: RunRecord[] }`
- `GET /runs/{run_id}` -> `{ run, events }` (`404` if run belongs to another actor when caller is not `admin`)

---

## 4. Shared Application Context (`IntentContext`)

Send current UI state on `interpretIntent` and `planRun`:
```ts
export interface IntentContext {
  current_view: string; // e.g. 'overview' | 'transactions' | 'transaction_detail' | 'products' | 'tickets' | 'reports'
  transaction_id?: string | null;
  transaction_reference?: string | null;
  loaded_transactions?: boolean;
  context_loaded_at?: string; // ISO timestamp; backend treats >60s as stale
  product_ids?: string[];
  report_date_from?: string;
  report_date_to?: string;
  active_filters?: Record<string, unknown>; // used for follow-ups like "Only show those above ₹5,000"
  last_created_ticket_ids?: string[]; // used for "Show me the tickets you just created"
  selected_ticket_id?: string | null; // used for "Resolve this ticket"
}
```

---

## 5. Action Dispatcher & Route/Selection Synchronization

- **Allowlisted `UiActionType`:** `NAVIGATE_TO_SERVICE`, `SET_TRANSACTION_FILTERS`, `SELECT_TRANSACTION`, `OPEN_TRANSACTION_DETAIL`, `SET_PRODUCT_FILTERS`, `SELECT_PRODUCTS`, `OPEN_COMPARISON`, `SET_REPORT_DATE_RANGE`, `OPEN_REPORT`, `OPEN_SUPPORT`, `SELECT_TICKETS`.
- **Pagination & Selected-Record Synchronization (Critical):**
  1. Transactions load 50 records per page (`limit=50`, `offset=page*50`) with server-side `status`/`search` filtering.
  2. When `SELECT_TRANSACTION` or `OPEN_TRANSACTION_DETAIL` runs for an exact lookup (e.g. `PAY-SYN-1005` outside page 1), `handleSelectTransaction(fetchedTx, true)` **merges `fetchedTx` into `transactions` state**, `uiDispatcher.ts` applies `{ status: 'all', search: fetchedTx.reference }` (when no explicit `SET_TRANSACTION_FILTERS` preceded it), `TransactionsView` highlights `selected-row`, calls `scrollIntoView({ block: 'nearest', behavior: 'smooth' })`, and displays a `"Show all payments"` button to return to the full paginated list.
  3. Only call `POST /runs/{id}/ui-ack` after `dispatchUiActions(...)` has updated the client state.

---

## 6. Outcomes, Clarification, Approval & Live Inspector

- **Clarification (`interpreted.clarification_needed === true` or `run.plan.status === 'clarification_required'`):**
  Render `clarification_question` and preserve `clarification_type` (`'transaction' | 'select_products' | 'general'`) so the user can select a record and resubmit.
- **No-Op / Already Satisfied (`run.plan.status === 'no_op_satisfied'`):**
  Do not prompt for write approval. Display `run.result.message || run.plan.reason` (e.g., existing ticket, already resolved ticket, or succeeded transaction with no failure reason).
- **Approval Gate (`run.plan.requires_approval && run.status === 'planned'`):**
  Display `run.plan.proposed_targets` (exact IDs, references, merchants, amounts), `run.plan.excluded_summary`, `run.expires_at`, and `run.plan_hash`. Execution re-validates scope & permissions on the server.
- **Live Workflow Inspector (`run.plan` & `events`):**
  - `run.id`, `run.intent.objective`, `run.intent.filters`, `run.plan.initial_facts`, `run.plan.goal_facts`
  - `run.plan.permission_decision` (`{ role, allowed, write_intent, reason }`)
  - `run.plan.steps` (with `cost`), `run.plan.total_cost`, `run.plan.explored_states`, `run.plan.available_actions_count`, `run.plan.eliminated_steps`
  - `events`: distinct `server_verified` (`layer: 'server_data'`), `dispatched_to_client` (`layer: 'client_ui'`), and `ui_confirmed` (`layer: 'client_ui'`) events.
- **Efficiency Metrics:**
  Distinguish **User inputs** (1–2), **Internal planned actions** (`run.plan.steps.length`), **Eliminated redundant actions** (`run.plan.eliminated_steps.length`), **Weighted graph cost** (`run.plan.total_cost`), and **Measured server latency** (`X-IntentOS-Timing-Ms`).
