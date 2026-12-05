# IntentOS Extensibility Guide

IntentOS is a domain-independent intent-native navigation and workflow engine. The five included services (**Products**, **Payments**, **Support**, **Reports**, **Activity**) are working demonstration adapters built on top of the reusable core engine — IntentOS is not a payment-only dashboard, nor does it perform unverified arbitrary website scraping:

- **Planner (`backend/app/planner.py`)**: Pure fact-state Dijkstra shortest-path solver (`plan_with_diagnostics`) with backward relevance pruning over `Action(name, requires, adds, removes, roles, cost)`. It has zero hardcoded knowledge of payments, products, tickets, reports, or activity logs.
- **Service & Action Registry (`backend/app/registry.py`)**: Declaratively registers services (`ServiceDefinition` in `SERVICE_REGISTRY`) and typed capabilities (`ActionSpec` in `ACTION_SPECS`), capturing preconditions, effects, cost, allowed roles, approval requirements, verification rules, and UI/data/business categories.
- **Executor & Dispatcher (`backend/app/executor.py`, `frontend/src/uiDispatcher.ts`)**: Executes server actions with bounded retries where idempotent, enforces exact-scope approvals, dispatches allowlisted typed UI commands (`UiActionCommand`), and verifies both database state and DOM UI acknowledgement (`/runs/{id}/ui-ack`).

## Potential Conceptual Integrations (Not Implemented Services)

Any external SaaS or organization system can plug into the same `SERVICE_REGISTRY` + `ACTION_SPECS` + `UiActionCommand` adapter contract:
- **E-commerce:** Product catalogue filtering, cart assembly, and order fulfillment workflows.
- **Education:** Student enrollment lookup, transcript generation, and academic advisor scheduling.
- **IT operations:** Incident triage, alert correlation, and runbook escalation workflows.
- **HR operations:** Employee directory queries, leave requests, and manager approval flows.

## How to Register a New Domain Service (Illustrative Adapter: `it_incidents`)

1. **Define the service adapter (`ServiceDefinition`)**:
   Register the service ID, route view, supported objectives, and action names in `SERVICE_REGISTRY`.
2. **Define typed actions (`ActionSpec`)**:
   Declare `requires`, `adds`, `roles`, `cost`, `requires_approval`, and `verification` for each `ui`, `data`, or `business` step.
   Example for an IT Incident domain:
   - `navigate_to_incidents` (`ui`, adds `on_incidents_view`, cost `1`)
   - `fetch_incidents` (`data`, adds `incidents_loaded`, cost `1`)
   - `apply_incident_filters` (`ui`, requires `on_incidents_view` + `incidents_loaded`, adds `incident_filters_applied`, cost `1`)
   - `acknowledge_incident` (`business`, requires `incident_selected`, adds `incident_acknowledged`, `roles={'admin', 'operator'}`, `requires_approval=True`)
3. **Wire the frontend route & handler**:
   Register the route view and filter/selection handler in the frontend dispatcher without changing the core planner or audit pipeline.
4. **Verify with `plan_with_diagnostics`**:
   Run `plan_with_diagnostics(initial_facts, goal_facts, domain_actions, role)` to confirm shortest-path planning, context shortcutting (skipping navigation if `on_incidents_view` is already in `initial_facts`), and RBAC enforcement (`viewer` blocked on write actions).

See [test_extensibility.py](../backend/tests/test_extensibility.py) for executable verification of isolated `it_incidents` and `inventory` adapters running on the unmodified `planner.py` engine, and [ADDING_A_SERVICE.md](ADDING_A_SERVICE.md) for the full 8-step service integration contract.


## Checkpoint 12 inventory fixture

The existing test installs an inventory service descriptor and five action specs into copies of the deployed registries. The fixture offers stock filtering and a replenishment action with a separate read-back check.

| Action | Preconditions | Effect | Cost | Role |
| --- | --- | --- | ---: | --- |
| `restock_inventory_item` | Inventory results filtered to a candidate set | Replenishment order recorded | 2 | Operator or admin, with exact SKU and quantity approval |
| `verify_inventory_restock` | Replenishment order recorded | Replenishment independently verified | 1 | Operator or admin |

The test dispatches the planned action names to fixture handlers. The write handler rejects missing scope approval, records the approved quantities in an in-memory store, and the verification handler reads back the exact keys and quantities. The same `plan_with_diagnostics` function plans the read and write paths, and it rejects the write goal for a viewer. The test checks the verified write path and total cost of 3. Inventory remains a fixture with no deployed route, database tables or business UI.

Reproduce from `backend` with:

```powershell
python -m pytest -q tests/test_extensibility.py -k inventory
```
