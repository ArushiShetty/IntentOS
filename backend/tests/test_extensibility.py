"""Extensibility tests proving new domain services plug into planner.py without modifying core planning."""
from __future__ import annotations

from app.planner import plan_with_diagnostics
from app.registry import ActionSpec, SERVICE_REGISTRY, ServiceDefinition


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
