# Adding a New Service to IntentOS

IntentOS separates core intent planning (`backend/app/planner.py`) from domain adapters. The core Dijkstra search operates purely over abstract immutable state facts (`frozenset[str]`) and typed `Action` transitions — zero hardcoded payment, support, product, report, or activity logic lives inside `planner.py`.

Use this guide when integrating a new domain module or external application adapter alongside the five built-in services (**Products**, **Payments**, **Support**, **Reports**, **Activity**).

---

## 1. Register Application Routes and Actions
In `backend/app/registry.py`:
- Add a `ServiceDefinition` entry to `SERVICE_REGISTRY` mapping `service_id`, `display_name`, `route_view`, `supported_objectives`, and `action_names`.
- Register typed `ActionSpec` instances in `ACTION_SPECS`.

## 2. Define Domain Entities and Intent Schemas
In `backend/app/intent.py`:
- Add the new `objective` literal to `StructuredIntent` and `GeminiIntentPayload`.
- Extend `interpret_intent(...)` with deterministic fast-path patterns plus structured LLM schema constraints so ambiguous requests prompt for clarification rather than guessing.
- Never allow user input or LLM output to synthesize SQL or arbitrary shell/script commands.

## 3. Define Action Preconditions and Effects
For every `ActionSpec`:
- Declare `requires: frozenset[str]` (entity- and route-specific preconditions).
- Declare `adds: frozenset[str]` and optional `removes: frozenset[str]`.
- Set nonnegative integer `cost` (`cost < 0` raises `ValueError` in `planner.py`) so Dijkstra prefers context-satisfied shortcuts and lower-cost read paths.
- Keep preconditions entity-specific so context from a previously inspected entity never satisfies an unrelated objective.

## 4. Connect Execution Handlers
In `backend/app/executor.py` and the repository layer (`repository.py` / `supabase_repo.py`):
- Wire workspace-scoped query or mutation handlers keyed by action name.
- Bound retries strictly to idempotent steps; enforce database constraints and idempotency keys on writes.
- Emit structured `server_verified` / `dispatched_to_client` / `failed` `RunEvent` records.

## 5. Enforce Permissions & Approval Gates
- Set `roles=frozenset({'admin', 'operator'})` (or admin-only) on write actions and `roles=frozenset({'admin', 'operator', 'viewer'})` on read-only actions in `ActionSpec`.
- Set `requires_approval=True` for state-mutating business actions so `main.py` computes exact `proposed_targets` and a SHA-256 `plan_hash` before any write executes.
- Revalidate membership role server-side on every request (`get_actor`).

## 6. Implement Verification Handlers
- Independently verify backend query/mutation postconditions before appending `server_verified` events.
- Verify client route/state synchronization inside the frontend before calling `POST /runs/{id}/ui-ack` to record `ui_confirmed`.
- Never mark an unverified step as completed.

## 7. Register Client-Side Navigation Commands
- Define typed `UiActionType` entries in `frontend/src/types.ts`.
- Add deterministic state handlers inside `frontend/src/uiDispatcher.ts` to update React route, filters, selections, and drawers atomically.

## 8. Add Integration & Extensibility Tests
- Prove core planner compatibility in `backend/tests/test_extensibility.py` (see `test_isolated_it_incidents_adapter_reuses_core_planner` and `test_isolated_inventory_adapter_end_to_end`).
- Add end-to-end API authorization, context-shortcutting, duplicate-prevention, and Playwright browser tests before enabling the service in production.

---

> **Scope note:** IntentOS integrates explicitly registered application adapters and action contracts. It does not claim unconfigured automation over arbitrary third-party websites.
