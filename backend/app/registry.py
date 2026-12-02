"""Action registry with typed UI/Data/Business contracts and context-aware Dijkstra planner."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from app.intent import IntentContextInput, StructuredIntent
from app.planner import Action, plan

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
    # --- Data Actions (server-side DB reads) ---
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
        name='query_unresolved_failed',
        label='Query unresolved failed payments (indexed)',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'unresolved_batch_ready'}),
        cost=1,
        verification='Exact eligible failed payments without tickets locked via indexed DB query.',
    ),
    ActionSpec(
        name='fetch_transactions',
        label='Fetch workspace transactions',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'transactions_loaded'}),
        cost=2,
        verification='Transaction rows loaded from authorized workspace.',
    ),
    ActionSpec(
        name='filter_unresolved_failed',
        label='Filter unresolved failed payments in memory',
        action_type='data',
        requires=frozenset({'transactions_loaded'}),
        adds=frozenset({'unresolved_batch_ready'}),
        cost=1,
        verification='Unresolved failed payments filtered.',
    ),
    ActionSpec(
        name='aggregate_monthly_report',
        label='Aggregate monthly payment metrics & CSV',
        action_type='data',
        requires=frozenset({'transactions_loaded'}),
        adds=frozenset({'report_ready'}),
        cost=1,
        verification='Summary counts, failure breakdown, and CSV export prepared.',
    ),
    ActionSpec(
        name='fetch_selected_products',
        label='Load selected products from catalogue',
        action_type='data',
        requires=frozenset(),
        adds=frozenset({'products_loaded'}),
        cost=1,
        verification='Selected workspace products retrieved.',
    ),
    ActionSpec(
        name='compare_products_matrix',
        label='Build 3-product comparison matrix',
        action_type='data',
        requires=frozenset({'products_loaded'}),
        adds=frozenset({'comparison_ready'}),
        cost=1,
        verification='Pricing, settlement SLA, and fee bps compared.',
    ),
    # --- UI Actions (dispatched to allowlisted frontend router/state) ---
    ActionSpec(
        name='NAVIGATE_TO_SERVICE',
        label='Navigate to Payments service',
        action_type='ui',
        requires=frozenset(),
        adds=frozenset({'on_payments_service'}),
        cost=1,
        verification='Confirmed by client router on /app/transactions.',
    ),
    ActionSpec(
        name='SELECT_TRANSACTION',
        label='Select target payment in ledger',
        action_type='ui',
        requires=frozenset({'on_payments_service', 'tx_data_loaded'}),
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
        verification='Confirmed by rendered payment detail view with failure reason and ticket.',
    ),
    # --- Business Write Actions (server-side mutations requiring approval) ---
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
        adds=frozenset({'batch_verified'}),
        cost=1,
        verification='Independent DB read confirms all approved tickets exist.',
    ),
]

SPEC_BY_NAME: dict[str, ActionSpec] = {spec.name: spec for spec in ACTION_SPECS}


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

    if intent.objective == 'investigate_payment':
        assert intent.transaction_id is not None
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
        target_tx_ids = [tx_row['id']]

        # Context-aware initial facts (only when authorized target matches validated UI context)
        if context.current_view in ('transactions', 'transaction_detail'):
            initial_facts.add('on_payments_service')
        if context.transaction_id == tx_row['id']:
            if context.loaded_transactions:
                initial_facts.add('tx_data_loaded')
            if context.current_view in ('transactions', 'transaction_detail'):
                initial_facts.add('tx_selected')
            if context.current_view == 'transaction_detail':
                initial_facts.update({'tx_data_loaded', 'ticket_data_loaded', 'tx_detail_open'})

        goal_facts = frozenset({'tx_detail_open'})

    elif intent.objective == 'triage_failed_payments':
        days = intent.time_range_days or 7
        from_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        all_failed_in_range = repo.list_transactions(workspace_id, status='failed', from_iso=from_iso, limit=200)
        eligible = [tx for tx in all_failed_in_range if not tx.get('ticket_id')]
        already_ticketed = len(all_failed_in_range) - len(eligible)
        excluded_summary = {
            'total_failed_in_range': len(all_failed_in_range),
            'already_have_ticket': already_ticketed,
            'eligible_without_ticket': len(eligible),
        }
        if len(eligible) == 0:
            return {
                'status': 'no_op_satisfied',
                'reason': (
                    f'No failed payments without support tickets found in the last {days} days '
                    f'({already_ticketed} failed payments already have tickets). No write approval needed.'
                ),
                'initial_facts': ['unresolved_batch_ready'],
                'goal_facts': ['batch_verified'],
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
        goal_facts = frozenset({'batch_verified'})

    elif intent.objective == 'monthly_report':
        goal_facts = frozenset({'report_ready'})

    elif intent.objective == 'compare_products':
        goal_facts = frozenset({'comparison_ready'})

    else:
        goal_facts = frozenset()

    planner_actions = [spec.to_planner_action() for spec in ACTION_SPECS]
    step_names = plan(frozenset(initial_facts), goal_facts, planner_actions, role)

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

    return {
        'status': 'planned',
        'reason': None,
        'initial_facts': sorted(initial_facts),
        'goal_facts': sorted(goal_facts),
        'steps': steps,
        'total_cost': total_cost,
        'requires_approval': requires_approval,
        'target_transaction_ids': target_tx_ids,
        'proposed_targets': proposed_targets,
        'excluded_summary': excluded_summary,
    }
