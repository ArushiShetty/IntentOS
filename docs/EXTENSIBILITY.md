# IntentOS Extensibility Guide

IntentOS is a domain-independent intent-native navigation and workflow engine. The four included domains (`products`, `transactions`, `tickets`, `reports`) are demonstration adapters built on top of the reusable core engine:

- **Planner (`backend/app/planner.py`)**: Pure fact-state Dijkstra shortest-path solver (`plan_with_diagnostics`) over `Action(name, requires, adds, removes, roles, cost)`. It has zero hardcoded knowledge of payments, products, tickets, or reports.
- **Service & Action Registry (`backend/app/registry.py`)**: Declaratively registers services (`ServiceDefinition` in `SERVICE_REGISTRY`) and typed capabilities (`ActionSpec` in `ACTION_SPECS`).
- **Dispatcher (`frontend/src/lib/dispatcher.ts`)**: Maps abstract `ActionCategory` (`ui`, `data`, `business`) steps to real frontend route transitions, filters, selections, and state verification.

## How to Register a New Domain Service (Example: `it_incidents`)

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

See [test_extensibility.py](file:///c:/intentos/IntentOS/backend/tests/test_extensibility.py) for an executable verification of an isolated `it_incidents` adapter running on the unmodified `planner.py` engine.
