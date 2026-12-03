# IntentOS — Manus Frontend Integration Contract

This document defines the exact, verified interfaces in the IntentOS codebase so a redesigned Manus UI can replace presentation components without breaking authentication, planning, execution, or verification.

## 1. Routes (`frontend/src/App.tsx`)

| Route | Access | Purpose |
|---|---|---|
| `/` | Public | `LandingPage` (hero, value props, Sign in / Open Workspace CTA) |
| `/login` | Public | `AuthGate` (Supabase email/password sign-in + `returnTo` redirect) |
| `/app/overview` | Protected | Workspace metrics & quick navigation |
| `/app/intent` | Protected | `IntentCanvas` (approval previews, product selector, Execution Inspector) |
| `/app/products` | Protected | `ProductsView` (catalogue, filters, detail, 3-product comparison) |
| `/app/transactions` | Protected | `TransactionsView` (ledger, filters, detail drawer, manual ticket form) |
| `/app/tickets` | Protected | `TicketsView` (support tickets, open/resolved filter, resolve/reopen) |
| `/app/reports` | Protected | `ReportsView` (calendar-month/custom date range, revenue vs volume, CSV export) |
| `/app/history` | Protected | `HistoryView` (persisted runs + expandable `server_verified` / `ui_confirmed` timeline) |

## 2. Engineering Modules to Preserve (Do Not Replace)

- `frontend/src/authSession.ts`: `loadStoredSession()`, `saveStoredSession()`, `clearStoredSession()`, `signInWithSupabasePassword()`, `getValidAccessToken()` (auto-refreshes via `grant_type=refresh_token`).
- `frontend/src/api.ts`: `api` client with in-flight `GET` deduplication, `Bearer` injection, and error normalization.
- `frontend/src/uiDispatcher.ts`: `dispatchUiActions(commands, data, currentRoute, currentSelectedTxId, currentDetailOpen, handlers)`.
- `frontend/src/types.ts`: All TypeScript interfaces (`SessionUser`, `Transaction`, `Product`, `Ticket`, `MonthlyReport`, `StructuredIntent`, `WorkflowPlan`, `RunRecord`, `RunEvent`, `UiActionCommand`).

Presentation components (`LandingPage.tsx`, `AuthGate.tsx`, `GlobalIntentBar.tsx`, `IntentCanvas.tsx`, `ProductsView.tsx`, `TransactionsView.tsx`, `TicketsView.tsx`, `ReportsView.tsx`, `HistoryView.tsx`, `BrandMark.tsx`, `styles.css`) can be restyled or replaced as long as they preserve their prop contracts and `data-testid` hooks (`transaction-detail-panel`, `product-comparison-panel`, `reports-view`, `support-view`).

## 3. Shared Application State (`App.tsx`)

- `session: SessionUser | null` (`user_id`, `email`, `name`, `workspace_id`, `workspace_name`, `role: 'admin' | 'operator' | 'viewer'`, `auth_mode`)
- `selectedTransaction: Transaction | null` + `detailOpen: boolean`
- `transactionFilters: { status: 'all' | 'failed' | 'succeeded' | 'pending'; search: string }`
- `selectedProductIds: string[]` + `comparisonOpen: boolean` + `productFilters: ProductFilters`
- `report: MonthlyReport | null` + `reportDateFrom: string` + `reportDateTo: string`
- `ticketFilterStatus: 'all' | 'open' | 'resolved'` + `highlightedTicketIds: string[]`

## 4. Exact Backend API Endpoints

- `GET /health` → `{ status, phase, execution_enabled, auth_mode, database_backend, production_mode }`
- `GET /auth/me` → `SessionUser`
- `GET /transactions?status=&from=&to=&search=&unresolved_only=&min_amount_minor=&max_amount_minor=&limit=50&offset=0`
- `GET /transactions/{id}` → `Transaction`
- `GET /products?category=&max_price_minor=&availability=&search=&sort_by=price_asc&limit=50&offset=0`
- `GET /products/{id}` → `Product`
- `GET /tickets?status=&search=&limit=50&offset=0`
- `POST /tickets` `{ transaction_id, summary }` → `201 { ticket, verified: true }` (`403` viewer, `409` duplicate)
- `PATCH /tickets/{id}` `{ status: 'open' | 'resolved' }` → `{ ticket, verified: true }`
- `GET /reports/monthly?from=&to=&days=` → `MonthlyReport`
- `GET /reports/monthly.csv?from=&to=&days=` → `text/csv` attachment
- `POST /intents/interpret` `{ text, context: IntentContext }` → `StructuredIntent`
- `POST /runs/plan` `{ intent, context, auto_execute_readonly, simulate_transient_failure }` → `{ run, events }`
- `POST /runs/{id}/approve-and-execute` `{ idempotency_key?, simulate_transient_failure? }` → `{ run, events }`
- `POST /runs/{id}/execute` `{ idempotency_key?, simulate_transient_failure? }` → `{ run, events }`
- `POST /runs/{id}/ui-ack` `{ confirmed_actions, route, selected_transaction_id, detail_open }` → `{ run, events }`
- `GET /runs?status=&from=&to=&limit=20&offset=0` & `GET /runs/{id}` → `{ run, events }`
  - **Role-aware audit scope**: `viewer` and `operator` receive only their own runs (`actor_id = user_id`); `admin` receives workspace-wide runs.
  - **Manual mutation audit**: `POST /tickets` and `PATCH /tickets/{id}` also create immutable audit runs (`objective: 'manual_create_ticket' | 'manual_update_ticket'`).
- **Execution Inspector (`WorkflowPlan` fields)**:
  - `explored_states`: integer count of Dijkstra states expanded
  - `available_actions_count`: integer count of actions permitted for the actor's role
  - `eliminated_steps`: array of `{ action, reason }` showing RBAC-filtered or context-skipped actions
  - `permission_decision`: `{ role, allowed, write_intent, reason }`

## 5. Allowlisted `UiActionType` Values

`NAVIGATE_TO_SERVICE`, `SET_TRANSACTION_FILTERS`, `SELECT_TRANSACTION`, `OPEN_TRANSACTION_DETAIL`, `SET_PRODUCT_FILTERS`, `SELECT_PRODUCTS`, `OPEN_COMPARISON`, `SET_REPORT_DATE_RANGE`, `OPEN_REPORT`, `OPEN_SUPPORT`, `SELECT_TICKETS`.

## 6. Run & Audit Event Status Values

- `RunRecord.status`: `'planned' | 'approved' | 'running' | 'completed' | 'failed' | 'blocked' | 'cancelled'`
- `WorkflowPlan.status`: `'planned' | 'blocked_permission' | 'unsupported' | 'clarification_required' | 'no_path' | 'no_op_satisfied'`
- `RunEvent.status`: `'planned' | 'server_verified' | 'dispatched_to_client' | 'ui_confirmed' | 'approved' | 'failed' | 'blocked'`
- Error format: HTTP `401/403/404/409/422/429` JSON `{ "detail": "<sanitized message>" }` with `X-IntentOS-Timing-Ms` header.
