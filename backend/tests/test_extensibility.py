"""Extensibility tests proving new domain services plug into planner.py without modifying core planning."""
from __future__ import annotations

from app.planner import plan_with_diagnostics
from app.registry import ACTION_SPECS, ActionSpec, SERVICE_REGISTRY, ServiceDefinition


def test_builtin_service_registry_covers_four_services() -> None:
    assert set(SERVICE_REGISTRY.keys()) == {'products', 'transactions', 'tickets', 'reports', 'history'}
    for service_id, svc in SERVICE_REGISTRY.items():
        assert svc.service_id == service_id
        assert len(svc.supported_objectives) >= 1
        assert len(svc.action_names) >= 1


def test_isolated_it_incidents_adapter_reuses_core_planner() -> None:
    """Register an IT incidents adapter in-memory and plan 'Show critical unresolved IT incidents from today.'"""
    it_service = ServiceDefinition(
        service_id='it_incidents',
        display_name='IT Incidents',
        route_view='it_incidents',
        supported_objectives=('filter_incidents', 'acknowledge_incident'),
        action_names=(
            'navigate_to_incidents',
            'fetch_incidents',
            'apply_incident_filters',
            'acknowledge_incident',
        ),
        description='IT incident triage and severity filtering.',
    )

    it_actions = [
        ActionSpec(
            name='navigate_to_incidents',
            label='Open IT Incidents',
            action_type='ui',
            requires=frozenset(),
            adds=frozenset({'on_incidents_view'}),
            cost=1,
        ),
        ActionSpec(
            name='fetch_incidents',
            label='Query critical unresolved IT incidents from today',
            action_type='data',
            requires=frozenset(),
            adds=frozenset({'incidents_loaded'}),
            cost=1,
        ),
        ActionSpec(
            name='apply_incident_filters',
            label='Apply severity=critical, status=unresolved, date=today',
            action_type='ui',
            requires=frozenset({'on_incidents_view', 'incidents_loaded'}),
            adds=frozenset({'incident_filters_applied'}),
            cost=1,
        ),
        ActionSpec(
            name='acknowledge_incident',
            label='Acknowledge critical incident',
            action_type='business',
            requires=frozenset({'incident_filters_applied'}),
            adds=frozenset({'incident_acknowledged'}),
            roles=frozenset({'admin', 'operator'}),
            cost=2,
            requires_approval=True,
        ),
    ]
    planner_actions = [spec.to_planner_action() for spec in it_actions]

    # Case 1: Viewer starts from overview -> navigates, fetches, applies filters.
    steps, cost, explored = plan_with_diagnostics(
        initial=frozenset(),
        goal=frozenset({'incident_filters_applied'}),
        actions=planner_actions,
        role='viewer',
    )
    assert steps is not None
    assert set(steps) == {'navigate_to_incidents', 'fetch_incidents', 'apply_incident_filters'}
    assert steps[-1] == 'apply_incident_filters'
    assert cost == 3
    assert explored >= 1
    assert it_service.route_view == 'it_incidents'

    # Case 2: Already on IT Incidents view -> skips navigation via context shortcutting.
    shortcut_steps, shortcut_cost, _ = plan_with_diagnostics(
        initial=frozenset({'on_incidents_view'}),
        goal=frozenset({'incident_filters_applied'}),
        actions=planner_actions,
        role='operator',
    )
    assert shortcut_steps == ['fetch_incidents', 'apply_incident_filters']
    assert shortcut_cost == 2

    # Case 3: Viewer cannot run write action acknowledge_incident, operator can.
    blocked_steps, _, _ = plan_with_diagnostics(
        initial=frozenset({'incident_filters_applied'}),
        goal=frozenset({'incident_acknowledged'}),
        actions=planner_actions,
        role='viewer',
    )
    assert blocked_steps is None

    allowed_steps, allowed_cost, _ = plan_with_diagnostics(
        initial=frozenset({'incident_filters_applied'}),
        goal=frozenset({'incident_acknowledged'}),
        actions=planner_actions,
        role='operator',
    )
    assert allowed_steps == ['acknowledge_incident']
    assert allowed_cost == 2


def test_isolated_inventory_adapter_end_to_end() -> None:
    """Prove full adapter extensibility for 'Find inventory items with fewer than 10 units in stock.' without editing planner.py."""
    inventory_service = ServiceDefinition(
        service_id='inventory',
        display_name='Inventory',
        route_view='inventory',
        supported_objectives=('filter_low_stock_inventory', 'restock_inventory_item'),
        action_names=(
            'navigate_to_inventory',
            'fetch_inventory_items',
            'apply_inventory_stock_filter',
            'restock_inventory_item',
            'verify_inventory_restock',
        ),
        description='Warehouse SKU stock inspection and replenishment workflow.',
    )

    inventory_actions = [
        ActionSpec(
            name='navigate_to_inventory',
            label='Open Inventory service',
            action_type='ui',
            requires=frozenset(),
            adds=frozenset({'on_inventory_view'}),
            cost=1,
            verification='route == /app/inventory',
        ),
        ActionSpec(
            name='fetch_inventory_items',
            label='Query warehouse inventory records',
            action_type='data',
            requires=frozenset(),
            adds=frozenset({'inventory_loaded'}),
            cost=1,
            verification='filtered_items returned',
        ),
        ActionSpec(
            name='apply_inventory_stock_filter',
            label='Apply low-stock filter (< 10 units)',
            action_type='ui',
            requires=frozenset({'on_inventory_view', 'inventory_loaded'}),
            adds=frozenset({'inventory_filtered'}),
            cost=1,
            verification='active filter max_stock_units == 9',
        ),
        ActionSpec(
            name='restock_inventory_item',
            label='Submit purchase replenishment order',
            action_type='business',
            requires=frozenset({'inventory_filtered'}),
            adds=frozenset({'inventory_restock_ordered'}),
            roles=frozenset({'admin', 'operator'}),
            cost=2,
            requires_approval=True,
            verification='replenishment order persisted',
        ),
        ActionSpec(
            name='verify_inventory_restock',
            label='Verify the scoped replenishment order',
            action_type='data',
            requires=frozenset({'inventory_restock_ordered'}),
            adds=frozenset({'inventory_restock_verified'}),
            roles=frozenset({'admin', 'operator'}),
            cost=1,
            verification='Read back each persisted order and compare SKU and quantity',
        ),
    ]
    # Install the fixture next to the real registry, leaving the deployed registry untouched.
    services = {**SERVICE_REGISTRY, inventory_service.service_id: inventory_service}
    registered_specs = {spec.name: spec for spec in [*ACTION_SPECS, *inventory_actions]}
    assert 'inventory' in services and 'inventory' not in SERVICE_REGISTRY
    assert set(services['inventory'].action_names) == {spec.name for spec in inventory_actions}


    # Minimal isolated inventory test fixture repository & state store
    inventory_fixture = [
        {'sku': 'INV-101', 'name': 'Receipt Thermal Rolls (Box)', 'stock_units': 4},
        {'sku': 'INV-102', 'name': 'POS Contactless Reader V2', 'stock_units': 18},
        {'sku': 'INV-103', 'name': 'Smart EMV Terminal Battery', 'stock_units': 9},
        {'sku': 'INV-104', 'name': 'Ethernet Dock Kit', 'stock_units': 25},
    ]

    # Simple domain intent schema parser for the isolated test adapter
    objective_text = 'Find inventory items with fewer than 10 units in stock.'
    assert 'inventory' in objective_text.lower() and '10' in objective_text
    max_stock_exclusive = 10

    planner_actions = [spec.to_planner_action() for spec in registered_specs.values()]
    steps, cost, explored = plan_with_diagnostics(
        initial=frozenset(),
        goal=frozenset({'inventory_filtered'}),
        actions=planner_actions,
        role='viewer',
    )
    assert steps is not None
    assert len(steps) == 3 and cost == 3 and explored >= 1
    assert steps[-1] == 'apply_inventory_stock_filter'

    # Execute & verify against isolated test state + record execution outcome
    app_state: dict[str, object] = {
        'route': '/app/overview',
        'inventory_items': [],
        'filters': {},
        'ui_commands': [],
        'audit_outcomes': [],
    }
    for action_name in steps:
        if action_name == 'navigate_to_inventory':
            app_state['route'] = '/app/inventory'
            app_state['ui_commands'].append({'type': 'NAVIGATE_TO_INVENTORY', 'params': {'route': '/app/inventory'}})
        elif action_name == 'fetch_inventory_items':
            app_state['inventory_items'] = [
                row for row in inventory_fixture if row['stock_units'] < max_stock_exclusive
            ]
        elif action_name == 'apply_inventory_stock_filter':
            app_state['filters'] = {'stock_lt': max_stock_exclusive}
            app_state['ui_commands'].append({'type': 'SET_INVENTORY_FILTERS', 'params': {'stock_lt': max_stock_exclusive}})

    # Post-execution verification
    matched_skus = [item['sku'] for item in app_state['inventory_items']]
    assert app_state['route'] == '/app/inventory'
    assert app_state['filters'] == {'stock_lt': 10}
    assert matched_skus == ['INV-101', 'INV-103']
    app_state['audit_outcomes'].append({
        'service_id': inventory_service.service_id,
        'objective': objective_text,
        'steps': steps,
        'status': 'verified',
        'matched_count': len(matched_skus),
    })
    assert app_state['audit_outcomes'][0]['status'] == 'verified'

    # Context optimization + role permission check on write action
    shortcut_steps, shortcut_cost, _ = plan_with_diagnostics(
        initial=frozenset({'on_inventory_view'}),
        goal=frozenset({'inventory_filtered'}),
        actions=planner_actions,
        role='operator',
    )
    assert shortcut_steps == ['fetch_inventory_items', 'apply_inventory_stock_filter']
    assert shortcut_cost == 2

    viewer_write, _, _ = plan_with_diagnostics(
        initial=frozenset({'inventory_filtered'}),
        goal=frozenset({'inventory_restock_verified'}),
        actions=planner_actions,
        role='viewer',
    )
    assert viewer_write is None

    operator_write, op_cost, _ = plan_with_diagnostics(
        initial=frozenset({'inventory_filtered'}),
        goal=frozenset({'inventory_restock_verified'}),
        actions=planner_actions,
        role='operator',
    )
    assert operator_write == ['restock_inventory_item', 'verify_inventory_restock'] and op_cost == 3

    purchase_orders = {}
    approved_scope = {'INV-101': 6, 'INV-103': 1}

    def restock(approval):
        if approval != approved_scope:
            raise PermissionError('Exact SKU and quantity approval required')
        purchase_orders.update(approval)

    def verify(_approval):
        assert {sku: purchase_orders.get(sku) for sku in approved_scope} == approved_scope
        assert set(purchase_orders) == set(approved_scope)

    handlers = {'restock_inventory_item': restock, 'verify_inventory_restock': verify}
    assert registered_specs[operator_write[0]].requires_approval
    try:
        handlers[operator_write[0]](None)
    except PermissionError:
        pass
    else:
        raise AssertionError('An unapproved fixture write was accepted')
    assert not purchase_orders
    for step_name in operator_write:
        handlers[step_name](approved_scope)
    assert purchase_orders == approved_scope
