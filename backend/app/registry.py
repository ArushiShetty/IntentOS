"""Universal action registry and context-aware Dijkstra planner across 4 services."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from app.intent import IntentContextInput, StructuredIntent
from app.planner import Action, plan_with_diagnostics

ActionCategory = Literal['ui', 'data', 'business']


@dataclass(frozen=True)
class ActionSpec:
    name: str
    label: str
    action_type: ActionCategory
    requires: frozenset[str]
    adds: frozenset[str]
    removes: frozenset[str] = frozenset()
    roles: frozenset[str] = frozenset({'admin', 'operator', 'viewer'})
    cost: int = 1
    requires_approval: bool = False
    verification: str = 'Read-only observation logged.'

    def to_planner_action(self) -> Action:
        return Action(
            name=self.name,
            requires=self.requires,
            adds=self.adds,
            removes=self.removes,
            roles=self.roles,
            cost=self.cost,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'label': self.label,
            'action_type': self.action_type,
            'cost': self.cost,
            'roles': sorted(self.roles),
            'requires': sorted(self.requires),
            'adds': sorted(self.adds),
            'requires_approval': self.requires_approval,
            'verification': self.verification,
        }


ACTION_SPECS: list[ActionSpec] = [
    # --- Data Actions ---
    ActionSpec(
        name='fetch_transaction_by_id',
        label='Fetch target payment record',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'tx_data_loaded'}),
        cost=1,
        verification='Target payment fetched directly by ID within workspace scope.',
    ),
    ActionSpec(
        name='fetch_related_ticket',
        label='Check related support ticket',
        action_type='data',
        requires=frozenset({'tx_data_loaded'}),
        adds=frozenset({'ticket_data_loaded'}),
        cost=1,
        verification='Ticket table checked for existing support case.',
    ),
    ActionSpec(
        name='fetch_transactions',
        label='Query filtered workspace transactions',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'transactions_loaded'}),
        cost=1,
        verification='Filtered transactions loaded from authorized workspace.',
    ),
    ActionSpec(
        name='query_unresolved_failed',
        label='Query unresolved failed payments (indexed)',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'unresolved_batch_ready'}),
        cost=1,
        verification='Exact eligible failed payments without tickets locked via indexed DB query.',
    ),
    ActionSpec(
        name='fetch_tickets',
        label='Query workspace support tickets',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'tickets_loaded'}),
        cost=1,
        verification='Support tickets loaded with workspace isolation.',
    ),
    ActionSpec(
        name='aggregate_monthly_report',
        label='Aggregate calendar-month payment metrics',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'report_ready'}),
        cost=1,
        verification='Calendar-month counts, succeeded revenue, and failure breakdown computed.',
    ),
    ActionSpec(
        name='generate_csv_report',
        label='Prepare matching CSV export',
        action_type='data',
        requires=frozenset({'report_ready'}),
        adds=frozenset({'csv_ready'}),
        cost=1,
        verification='CSV download endpoint bound to identical date bounds.',
    ),
    ActionSpec(
        name='fetch_selected_products',
        label='Load 3 selected products from catalogue',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'products_loaded'}),
        cost=1,
        verification='Selected workspace products retrieved from DB.',
    ),
    ActionSpec(
        name='compare_products_matrix',
        label='Compare product attributes',
        action_type='data',
        requires=frozenset({'products_loaded'}),
        adds=frozenset({'comparison_ready'}),
        cost=1,
        verification='Pricing, SLA, and specs compared.',
    ),
    ActionSpec(
        name='fetch_activity_runs',
        label='Query authorized activity audit runs',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'activity_loaded'}),
        cost=1,
        verification='Activity audit runs queried strictly within role and workspace boundaries.',
    ),
    # --- UI Actions (allowlisted frontend router + state) ---
    ActionSpec(
        name='NAVIGATE_TO_SERVICE',
        label='Navigate to target service',
        action_type='ui',
        requires=frozenset(),
        adds=frozenset({'on_target_service'}),
        cost=1,
        verification='Confirmed by client router on destination service.',
    ),
    ActionSpec(
        name='SET_TRANSACTION_FILTERS',
        label='Apply payment filters in Transactions view',
        action_type='ui',
        requires=frozenset({'on_target_service', 'transactions_loaded'}),
        adds=frozenset({'tx_filters_applied'}),
        cost=1,
        verification='Confirmed by client filter state.',
    ),
    ActionSpec(
        name='SELECT_TRANSACTION',
        label='Select target payment in ledger',
        action_type='ui',
        requires=frozenset({'on_target_service', 'tx_data_loaded'}),
        adds=frozenset({'tx_selected'}),
        cost=1,
        verification='Confirmed by client selection state.',
    ),
    ActionSpec(
        name='OPEN_TRANSACTION_DETAIL',
        label='Open payment detail view',
        action_type='ui',
        requires=frozenset({'tx_selected', 'ticket_data_loaded'}),
        adds=frozenset({'tx_detail_open'}),
        cost=1,
        verification='Confirmed by rendered payment detail view.',
    ),
    ActionSpec(
        name='SET_PRODUCT_FILTERS',
        label='Apply product catalogue filters',
        action_type='ui',
        requires=frozenset({'on_target_service', 'products_loaded'}),
        adds=frozenset({'product_filters_applied'}),
        cost=1,
        verification='Confirmed by Products view filter state.',
    ),
    ActionSpec(
        name='SELECT_PRODUCTS',
        label='Select 3 products for comparison',
        action_type='ui',
        requires=frozenset({'product_filters_applied'}),
        adds=frozenset({'products_selected'}),
        cost=1,
        verification='Confirmed by Products multi-select state.',
    ),
    ActionSpec(
        name='OPEN_COMPARISON',
        label='Open side-by-side product comparison',
        action_type='ui',
        requires=frozenset({'products_selected', 'comparison_ready'}),
        adds=frozenset({'comparison_open'}),
        cost=1,
        verification='Confirmed by rendered product comparison panel.',
    ),
    ActionSpec(
        name='SET_REPORT_DATE_RANGE',
        label='Set calendar-month report date range',
        action_type='ui',
        requires=frozenset({'on_target_service', 'csv_ready'}),
        adds=frozenset({'report_range_set'}),
        cost=1,
        verification='Confirmed by Reports date-range state.',
    ),
    ActionSpec(
        name='OPEN_REPORT',
        label='Open Reports view with generated metrics',
        action_type='ui',
        requires=frozenset({'report_range_set'}),
        adds=frozenset({'report_open'}),
        cost=1,
        verification='Confirmed by rendered Reports view and CSV button.',
    ),
    ActionSpec(
        name='OPEN_SUPPORT',
        label='Open Support tickets view',
        action_type='ui',
        requires=frozenset({'on_target_service'}),
        adds=frozenset({'support_open'}),
        cost=1,
        verification='Confirmed by Support view.',
    ),
    ActionSpec(
        name='SELECT_TICKETS',
        label='Highlight target tickets in Support',
        action_type='ui',
        requires=frozenset({'support_open', 'tickets_loaded'}),
        adds=frozenset({'tickets_highlighted'}),
        cost=1,
        verification='Confirmed by rendered Support ticket highlights.',
    ),
    ActionSpec(
        name='OPEN_ACTIVITY',
        label='Open Activity audit view',
        action_type='ui',
        requires=frozenset({'on_target_service', 'activity_loaded'}),
        adds=frozenset({'activity_open'}),
        cost=1,
        verification='Confirmed by rendered Activity view.',
    ),
    ActionSpec(
        name='SET_ACTIVITY_FILTERS',
        label='Apply Activity scope, actor, status, and date filters',
        action_type='ui',
        requires=frozenset({'activity_open'}),
        adds=frozenset({'activity_filters_applied'}),
        cost=1,
        verification='Confirmed by Activity filter state.',
    ),
    # --- Business Write Actions ---
    ActionSpec(
        name='create_batch_tickets',
        label='Create support tickets for approved targets',
        action_type='business',
        requires=frozenset({'unresolved_batch_ready'}),
        adds=frozenset({'batch_tickets_present'}),
        roles=frozenset({'admin', 'operator'}),
        cost=1,
        requires_approval=True,
        verification='Tickets inserted strictly for approved target IDs with unique constraint.',
    ),
    ActionSpec(
        name='verify_batch_tickets',
        label='Verify created tickets in database',
        action_type='business',
        requires=frozenset({'batch_tickets_present'}),
        adds=frozenset({'batch_verified', 'tickets_loaded'}),
        cost=1,
        verification='Independent DB read confirms all approved tickets exist.',
    ),
    ActionSpec(
        name='finalize_support_handoff',
        label='Complete ticket triage & open Support',
        action_type='ui',
        requires=frozenset({'batch_verified', 'tickets_highlighted'}),
        adds=frozenset({'triage_complete'}),
        roles=frozenset({'admin', 'operator'}),
        cost=1,
        verification='Confirmed by Support view showing newly created tickets.',
    ),
    ActionSpec(
        name='resolve_support_ticket',
        label='Resolve selected support ticket',
        action_type='business',
        requires=frozenset({'ticket_selected_for_resolution'}),
        adds=frozenset({'ticket_resolved'}),
        roles=frozenset({'admin', 'operator'}),
        cost=1,
        requires_approval=True,
        verification='Support ticket status updated to resolved.',
    ),
    ActionSpec(
        name='verify_ticket_resolved',
        label='Verify ticket resolved in database',
        action_type='data',
        requires=frozenset({'ticket_resolved'}),
        adds=frozenset({'ticket_resolution_verified'}),
        roles=frozenset({'admin', 'operator'}),
        cost=1,
        verification='Independent DB read confirms ticket status is resolved.',
    ),
]

SPEC_BY_NAME: dict[str, ActionSpec] = {spec.name: spec for spec in ACTION_SPECS}


@dataclass(frozen=True)
class ServiceDefinition:
    """Declarative domain service adapter registered in IntentOS."""

    service_id: str
    display_name: str
    route_view: str
    supported_objectives: tuple[str, ...]
    action_names: tuple[str, ...]
    description: str


SERVICE_REGISTRY: dict[str, ServiceDefinition] = {
    'products': ServiceDefinition(
        service_id='products',
        display_name='Products',
        route_view='products',
        supported_objectives=('compare_products',),
        action_names=('navigate_to_products', 'fetch_products', 'open_product_comparison'),
        description='Product catalog search, filtering, and side-by-side comparison.',
    ),
    'transactions': ServiceDefinition(
        service_id='transactions',
        display_name='Payments',
        route_view='transactions',
        supported_objectives=('investigate_payment', 'filter_payments'),
        action_names=(
            'navigate_to_transactions',
            'fetch_transaction_by_id',
            'fetch_related_ticket',
            'fetch_transactions',
            'select_transaction',
            'open_transaction_detail',
            'apply_transaction_filters',
        ),
        description='Payment transaction inspection, filtering, and failure diagnosis.',
    ),
    'tickets': ServiceDefinition(
        service_id='tickets',
        display_name='Support',
        route_view='tickets',
        supported_objectives=('list_tickets', 'open_linked_ticket', 'triage_failed_payments', 'resolve_ticket'),
        action_names=(
            'navigate_to_tickets',
            'fetch_tickets',
            'query_unresolved_failed',
            'create_support_tickets_batch',
            'verify_batch_tickets',
            'finalize_support_handoff',
            'resolve_support_ticket',
            'verify_ticket_resolved',
        ),
        description='Support ticket queue and approval-gated failed-payment triage.',
    ),
    'reports': ServiceDefinition(
        service_id='reports',
        display_name='Reports',
        route_view='reports',
        supported_objectives=('monthly_report',),
        action_names=('navigate_to_reports', 'fetch_report_summary', 'open_monthly_report'),
        description='Calendar-month operational metrics and CSV export.',
    ),
    'history': ServiceDefinition(
        service_id='history',
        display_name='Activity',
        route_view='history',
        supported_objectives=('query_activity',),
        action_names=('fetch_activity_runs', 'OPEN_ACTIVITY', 'SET_ACTIVITY_FILTERS'),
        description='Role-aware workflow and mutation audit history.',
    ),
}


def compute_plan_hash(plan_payload: dict[str, Any]) -> str:
    canonical = json.dumps(plan_payload, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def build_workflow_plan(
    intent: StructuredIntent,
    context: IntentContextInput,
    role: str,
    repo: Any,
    workspace_id: str,
) -> dict[str, Any]:
    """Derive validated initial facts from DB/context and compute shortest valid path."""
    if intent.clarification_needed:
        return {
            'status': 'clarification_required',
            'reason': intent.clarification_question,
            'initial_facts': [],
            'goal_facts': [],
            'steps': [],
            'total_cost': 0,
            'requires_approval': False,
            'target_transaction_ids': [],
            'proposed_targets': [],
        }

    if intent.objective == 'unsupported':
        return {
            'status': 'unsupported',
            'reason': intent.unsupported_reason,
            'initial_facts': [],
            'goal_facts': [],
            'steps': [],
            'total_cost': 0,
            'requires_approval': False,
            'target_transaction_ids': [],
            'proposed_targets': [],
        }

    initial_facts: set[str] = set()
    target_tx_ids: list[str] = []
    proposed_targets: list[dict[str, Any]] = []
    excluded_summary: dict[str, int] = {}
    target_ticket: dict[str, str | None] | None = None

    if intent.objective in ('investigate_payment', 'open_linked_ticket') and not intent.transaction_id:
        return {
            'status': 'clarification_required',
            'reason': 'Select an available payment or enter its reference before planning.',
            'initial_facts': [],
            'goal_facts': [],
            'steps': [],
            'total_cost': 0,
            'requires_approval': False,
            'target_transaction_ids': [],
            'proposed_targets': [],
        }

    if intent.objective == 'investigate_payment':
        tx_row = repo.get_transaction(workspace_id, intent.transaction_id)
        if tx_row is None:
            return {
                'status': 'no_path',
                'reason': 'Target transaction does not exist in this workspace.',
                'initial_facts': [],
                'goal_facts': ['tx_detail_open'],
                'steps': [],
                'total_cost': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        if tx_row.get('status') != 'failed' and 'fail' in intent.raw_text.lower():
            return {
                'status': 'no_op_satisfied',
                'reason': (
                    f'Transaction {tx_row["reference"]} has status "{tx_row.get("status")}" — '
                    'it did not fail, so no failure reason exists.'
                ),
                'initial_facts': ['tx_data_loaded'],
                'goal_facts': ['tx_detail_open'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'requires_approval': False,
                'target_transaction_ids': [tx_row['id']],
                'proposed_targets': [],
            }
        target_tx_ids = [tx_row['id']]
        # Older clients lack the timestamp contract. Explicit-context clients must supply it.
        is_stale = context.use_objective_reference is not None
        if context.context_loaded_at:
            try:
                loaded_dt = datetime.fromisoformat(context.context_loaded_at.replace('Z', '+00:00'))
                is_stale = not -5 <= (datetime.now(timezone.utc) - loaded_dt).total_seconds() <= 60
            except (TypeError, ValueError):
                is_stale = True

        if context.current_view in ('transactions', 'transaction_detail'):
            initial_facts.add('on_target_service')
        same_payment = context.transaction_id == tx_row['id'] and (
            not context.transaction_reference or context.transaction_reference.upper() == tx_row['reference'].upper()
        )
        if not is_stale and same_payment and context.current_view in ('transactions', 'transaction_detail'):
            if context.loaded_transactions:
                initial_facts.add('tx_data_loaded')
            if context.current_view in ('transactions', 'transaction_detail'):
                initial_facts.add('tx_selected')
            if context.current_view == 'transaction_detail':
                initial_facts.update({'tx_data_loaded', 'ticket_data_loaded', 'tx_detail_open'})
        goal_facts = frozenset({'tx_detail_open'})

    elif intent.objective == 'open_linked_ticket':
        tx_row = repo.get_transaction(workspace_id, intent.transaction_id)
        if tx_row is None:
            return {
                'status': 'no_path',
                'reason': 'Target payment does not exist in this workspace.',
                'initial_facts': [],
                'goal_facts': ['ticket_data_loaded', 'tickets_loaded', 'support_open', 'tickets_highlighted'],
                'steps': [],
                'total_cost': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        target_tx_ids = [tx_row['id']]
        tk_row = repo.get_ticket_by_transaction(workspace_id, tx_row['id'])
        if tk_row is None:
            return {
                'status': 'no_op_satisfied',
                'reason': f'No support ticket exists yet for {tx_row["reference"]} ({tx_row["customer_label"]}).',
                'initial_facts': ['tx_data_loaded', 'ticket_data_loaded'],
                'goal_facts': ['ticket_data_loaded', 'support_open', 'tickets_highlighted'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'requires_approval': False,
                'target_transaction_ids': [tx_row['id']],
                'proposed_targets': [],
            }
        if context.current_view == 'tickets':
            initial_facts.update({'on_target_service', 'support_open'})
        goal_facts = frozenset({'ticket_data_loaded', 'tickets_loaded', 'support_open', 'tickets_highlighted'})

    elif intent.objective == 'filter_payments':
        if context.current_view in ('transactions', 'transaction_detail'):
            initial_facts.add('on_target_service')
        goal_facts = frozenset({'tx_filters_applied'})

    elif intent.objective == 'triage_failed_payments':
        if role == 'viewer':
            return {
                'status': 'blocked_permission',
                'reason': f'Role "{role}" is read-only and cannot execute write actions.',
                'initial_facts': [],
                'goal_facts': ['triage_complete'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'available_actions_count': len([s for s in ACTION_SPECS if role in s.roles]),
                'eliminated_steps': [
                    {'action': s.name, 'reason': f'Role "{role}" lacks write permission'}
                    for s in ACTION_SPECS
                    if role not in s.roles
                ],
                'permission_decision': {
                    'role': role,
                    'allowed': False,
                    'write_intent': True,
                    'reason': f'Role "{role}" is read-only and cannot execute write actions.',
                },
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        if intent.transaction_reference or intent.transaction_id:
            tx_row = (
                repo.get_transaction(workspace_id, intent.transaction_id)
                if intent.transaction_id
                else repo.get_transaction_by_reference(workspace_id, intent.transaction_reference)
            )
            if tx_row is None:
                return {
                    'status': 'no_path',
                    'reason': f'Transaction "{intent.transaction_reference or intent.transaction_id}" was not found in your authorized workspace.',
                    'initial_facts': [],
                    'goal_facts': ['triage_complete'],
                    'steps': [],
                    'total_cost': 0,
                    'explored_states': 0,
                    'requires_approval': False,
                    'target_transaction_ids': [],
                    'proposed_targets': [],
                }
            if tx_row.get('ticket_id'):
                return {
                    'status': 'no_op_satisfied',
                    'reason': (
                        f'Support ticket {tx_row["ticket_id"]} already exists for {tx_row["reference"]} '
                        f'(status: {tx_row.get("ticket_status") or "open"}). No duplicate ticket created.'
                    ),
                    'initial_facts': ['unresolved_batch_ready'],
                    'goal_facts': ['triage_complete'],
                    'steps': [],
                    'total_cost': 0,
                    'requires_approval': False,
                    'target_transaction_ids': [],
                    'proposed_targets': [],
                    'existing_ticket_id': tx_row['ticket_id'],
                    'excluded_summary': {'total_failed_in_range': 1, 'already_have_ticket': 1, 'eligible_without_ticket': 0},
                }
            if tx_row.get('status') != 'failed':
                return {
                    'status': 'no_op_satisfied',
                    'reason': f'Transaction {tx_row["reference"]} has status "{tx_row.get("status")}" (not failed). No support ticket needed.',
                    'initial_facts': ['unresolved_batch_ready'],
                    'goal_facts': ['triage_complete'],
                    'steps': [],
                    'total_cost': 0,
                    'requires_approval': False,
                    'target_transaction_ids': [],
                    'proposed_targets': [],
                    'excluded_summary': {'total_failed_in_range': 0, 'already_have_ticket': 0, 'eligible_without_ticket': 0},
                }
            all_failed_in_range = [tx_row]
        else:
            days = intent.time_range_days or 7
            min_amount_minor = intent.filters.get('min_amount_minor')
            from_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            all_failed_in_range = repo.list_transactions(
                workspace_id,
                status='failed',
                from_iso=from_iso,
                min_amount_minor=min_amount_minor,
                limit=200,
            )
        eligible = [tx for tx in all_failed_in_range if not tx.get('ticket_id')]
        already_ticketed = len(all_failed_in_range) - len(eligible)
        excluded_summary = {
            'total_failed_in_range': len(all_failed_in_range),
            'already_have_ticket': already_ticketed,
            'eligible_without_ticket': len(eligible),
        }
        if len(eligible) == 0:
            days_note = f' in the last {intent.time_range_days or 7} days' if not intent.transaction_reference else ''
            return {
                'status': 'no_op_satisfied',
                'reason': (
                    f'No failed payments without support tickets found{days_note} '
                    f'({already_ticketed} failed payment(s) already have tickets). No write approval needed.'
                ),
                'initial_facts': ['unresolved_batch_ready'],
                'goal_facts': ['triage_complete'],
                'steps': [],
                'total_cost': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
                'excluded_summary': excluded_summary,
            }
        target_tx_ids = [tx['id'] for tx in eligible]
        proposed_targets = [
            {
                'id': tx['id'],
                'reference': tx['reference'],
                'customer_label': tx['customer_label'],
                'amount_minor': tx['amount_minor'],
                'currency': tx['currency'],
                'failure_code': tx.get('failure_code'),
            }
            for tx in eligible
        ]
        if context.current_view == 'tickets':
            initial_facts.update({'on_target_service', 'support_open'})
        goal_facts = frozenset({'triage_complete'})

    elif intent.objective == 'list_tickets':
        if intent.filters.get('just_created') and not intent.filters.get('ticket_ids'):
            return {
                'status': 'clarification_required',
                'reason': 'No newly created tickets were recorded in the current session yet.',
                'initial_facts': [],
                'goal_facts': ['tickets_loaded', 'support_open'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        if context.current_view == 'tickets':
            initial_facts.update({'on_target_service', 'support_open'})
        if intent.filters.get('ticket_ids'):
            goal_facts = frozenset({'tickets_loaded', 'support_open', 'tickets_highlighted'})
        else:
            goal_facts = frozenset({'tickets_loaded', 'support_open'})

    elif intent.objective == 'resolve_ticket':
        if role == 'viewer':
            return {
                'status': 'blocked_permission',
                'reason': f'Role "{role}" is read-only and cannot resolve support tickets.',
                'initial_facts': [],
                'goal_facts': ['ticket_resolution_verified', 'support_open'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        tk_id = intent.filters.get('ticket_id')
        tk_row = repo.get_ticket(workspace_id, tk_id) if tk_id else None
        if tk_row is None:
            return {
                'status': 'no_path',
                'reason': 'Target support ticket was not found in your authorized workspace.',
                'initial_facts': [],
                'goal_facts': ['ticket_resolution_verified', 'support_open'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        if tk_row.get('status') == 'resolved':
            return {
                'status': 'no_op_satisfied',
                'reason': f'Support ticket {tk_row["id"]} is already resolved. Objective already satisfied.',
                'initial_facts': ['ticket_resolved', 'ticket_resolution_verified'],
                'goal_facts': ['ticket_resolution_verified', 'support_open'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        if context.current_view == 'tickets':
            initial_facts.update({'on_target_service', 'support_open'})
        target_ticket = {
            'id': tk_row['id'],
            'transaction_reference': tk_row.get('transaction_reference'),
            'status': tk_row['status'],
        }
        initial_facts.add('ticket_selected_for_resolution')
        goal_facts = frozenset({'ticket_resolution_verified', 'support_open'})

    elif intent.objective == 'monthly_report':
        if context.current_view == 'reports':
            initial_facts.add('on_target_service')
        goal_facts = frozenset({'report_open'})

    elif intent.objective == 'compare_products':
        if context.current_view == 'products':
            initial_facts.add('on_target_service')
        goal_facts = frozenset({'comparison_open'})

    elif intent.objective == 'query_activity':
        act_f = intent.filters or {}
        if act_f.get('permission_denied_actor') or act_f.get('permission_denied_scope'):
            target_who = act_f.get('permission_denied_actor') or 'other workspace members'
            return {
                'status': 'blocked_permission',
                'reason': f'Role "{role}" can view only own activity. Workspace admin access is required to inspect {target_who}.',
                'initial_facts': [],
                'goal_facts': ['activity_filters_applied'],
                'steps': [],
                'total_cost': 0,
                'explored_states': 0,
                'permission_decision': {
                    'role': role,
                    'allowed': False,
                    'write_intent': False,
                    'reason': f'Admin role required to inspect {target_who}.',
                },
                'requires_approval': False,
                'target_transaction_ids': [],
                'proposed_targets': [],
            }
        if context.current_view == 'history':
            initial_facts.update({'on_target_service', 'activity_open'})
        goal_facts = frozenset({'activity_filters_applied'})

    else:
        goal_facts = frozenset()

    planner_actions = [spec.to_planner_action() for spec in ACTION_SPECS]
    step_names, _, explored_states = plan_with_diagnostics(frozenset(initial_facts), goal_facts, planner_actions, role)

    if step_names is None:
        return {
            'status': 'blocked_permission' if intent.write_intent and role == 'viewer' else 'no_path',
            'reason': (
                f'Role "{role}" is read-only and cannot execute write actions.'
                if intent.write_intent and role == 'viewer'
                else 'No valid workflow path satisfies the requested goal.'
            ),
            'initial_facts': sorted(initial_facts),
            'goal_facts': sorted(goal_facts),
            'steps': [],
            'total_cost': 0,
            'requires_approval': False,
            'target_transaction_ids': target_tx_ids,
            'proposed_targets': proposed_targets,
            'excluded_summary': excluded_summary,
        }

    steps = [SPEC_BY_NAME[name].to_dict() for name in step_names]
    total_cost = sum(step['cost'] for step in steps)
    requires_approval = any(step['requires_approval'] for step in steps)

    eliminated_steps = [
        {'action': spec.name, 'reason': f'Filtered by RBAC: role "{role}" not in {sorted(spec.roles)}'}
        for spec in ACTION_SPECS if role not in spec.roles
    ]
    # Keep the authorized goal and target binding. Remove only reusable client view facts.
    required_facts = frozenset(initial_facts & {'ticket_selected_for_resolution'})
    reuse_evidence = None
    if initial_facts != required_facts:
        baseline, baseline_cost, _ = plan_with_diagnostics(required_facts, goal_facts, planner_actions, role)
        if baseline is not None and (baseline != step_names or baseline_cost != total_cost):
            chosen_names = set(step_names)
            skipped = [
                name for name in baseline
                if name not in chosen_names and SPEC_BY_NAME[name].adds <= initial_facts
            ]
            reused_facts = set().union(*(SPEC_BY_NAME[name].adds for name in skipped))
            eliminated_steps.extend(
                {'action': name, 'reason': f'Skipped by Dijkstra: context already satisfies {sorted(SPEC_BY_NAME[name].adds)}'}
                for name in skipped
            )
            reuse_evidence = {
                'baseline_step_count': len(baseline),
                'baseline_cost': baseline_cost,
                'reused_facts': sorted(reused_facts),
                'skipped_actions': skipped,
            }

    return {
        'status': 'planned',
        'reason': None,
        'initial_facts': sorted(initial_facts),
        'goal_facts': sorted(goal_facts),
        'steps': steps,
        'total_cost': total_cost,
        'explored_states': explored_states,
        'available_actions_count': len([s for s in ACTION_SPECS if role in s.roles]),
        'eliminated_steps': eliminated_steps,
        'permission_decision': {
            'role': role,
            'allowed': True,
            'write_intent': intent.write_intent,
            'reason': f'Role "{role}" authorized for all {len(steps)} planned step(s).',
        },
        'requires_approval': requires_approval,
        'target_transaction_ids': target_tx_ids,
        'proposed_targets': proposed_targets,
        'excluded_summary': excluded_summary,
        **({'optimization': reuse_evidence} if reuse_evidence else {}),
        **({'target_ticket': target_ticket} if target_ticket else {}),
    }
