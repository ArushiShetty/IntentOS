# Architecture
## Logical flow
```mermaid
flowchart TD
 U[React workspace] --> API[FastAPI routes]
 API --> AUTH[JWT validation and membership]
 AUTH --> I[Intent interpreter]
 I --> P[Deterministic planner]
 P --> A[Approval gate]
 A --> E[Executor]
 E --> V[Postcondition verifier]
 V --> DB[(Supabase PostgreSQL)]
 E --> DB
 E --> R[Bounded recovery / replan]
 R --> P
 E --> L[Audit events]
 V --> L
 L --> DB
```
One repo, one backend service, one database. Use Python modules for auth, intent, planner, action registry, repository, executor and audit. Start synchronous; client polls run state if asynchronous execution becomes necessary. No queue infrastructure in P0. React Router and query caching may be added when real screens exist. Current foundation only contains main.py and planner.py. CSS tokens are implemented; Tailwind/shadcn and actual font loading are later integration tasks.

## Planner
Model a finite state as immutable validated facts (payment located, details fetched, existing ticket checked, ticket present, verified). Each registered action declares requires, adds, removes, allowed roles and nonnegative cost; unit cost initially. Search with Dijkstra (equivalent shortest action count when all costs are 1). Stop at first goal popped from heap; do not mistake empty path for failure. Server derives initial facts from database/current validated context, not model claims. Facts must be bound to exact target IDs and scope; do not reuse facts across transactions. For a bounded batch, use set-level facts for the exact approved target set, not arbitrary independent per-row combinations. Keep permissions in search and executor. Treat planned effects as hypothetical; only observed effects become execution facts. Replan from observed state on failures. Optimality applies only to the modeled graph and cost metric, not every conceivable UI path. Reject unbounded goal/state sizes. Unit tests in starter cover a synthetic graph, not live business behavior.

## API proposal (not yet implemented)
GET /health (public, implemented); GET /transactions?status=&from=&to=; GET /transactions/{id}; GET /tickets; POST /tickets (manual, same authorization and verification as intent writes); POST /intents/interpret {text,context}; POST /runs/plan {intent}; POST /runs/{id}/approve; POST /runs/{id}/execute; GET /runs/{id}; GET /runs; GET /runs/{id}/events. Workspace scope derived from verified membership plus validated requested workspace. Return typed errors 401/403/404/409/422/503; clarification is structured response, not a fabricated plan. Do not expose service-role key or allow arbitrary client-supplied action handlers. Use server-persisted plan and targets, single-use or idempotent execution, approved hash/version + expiry, and atomic status transitions. Prefer user-scoped Supabase access with RLS; server-only transactional RPC for protected writes/audit where necessary, with explicit actor and membership checks and restricted grants. Never expose unrestricted SECURITY DEFINER routines. Revalidate exact targets and permissions before writes. No public mutation endpoints before auth.

## Database
workspaces -> memberships, transactions, tickets, runs; runs -> run_events. Unique workspace+transaction ticket constraint; composite FK prevents mismatched workspace. Migration is intentionally deny-by-default until phase 2 policies and user setup. Add approval metadata, idempotency keys and transactional audit design in phase 3/4 before exposing execution. Use integer minor currency units and UTC timestamps, convert display to locale. Seed fictional refs/failure codes and dates relative to demo day. Do not auto-create auth users with SQL or insert real data. Create test users via supported Supabase Auth admin flow and assign membership with a trusted migration/admin session.

## Failure model
Retry transient reads with bounded attempts; for ambiguous write outcome, read by unique business key before retry. Duplicate constraint is final concurrency guard. Reject permission/validation failures, do not retry. Verify independently before completion. Persist partial outcome and failure reason; no claim of rollback unless actually implemented. Demo fault injection must be restricted to test/demo workspace and off by default. Never retry non-idempotent writes blindly.
