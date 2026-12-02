"""Action registry and context-aware shortest-path workflow planner."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.intent import IntentContextInput, StructuredIntent
from app.planner import Action, plan
from app.repository import Repository


@dataclass(frozen=True)
class ActionSpec:
    name: str
    label: str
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
            'cost': self.cost,
            'roles': sorted(self.roles),
            'requires': sorted(self.requires),
            'adds': sorted(self.adds),
            'requires_approval': self.requires_approval,
            'verification': self.verification,
        }


ACTION_SPECS: list[ActionSpec] = [
    ActionSpec(
        name='navigate_transactions',
        label='Open Transactions workspace view',
        requires=frozenset(),
        adds=frozenset({'on_transactions_view'}),
        verification='Workspace transaction scope confirmed.',
    ),
    ActionSpec(
        name='fetch_transactions',
        label='Fetch workspace transactions',
        requires=frozenset({'on_transactions_view'}),
        adds=frozenset({'transactions_loaded'}),
        verification='Transaction rows loaded from authorized workspace.',
    ),
    ActionSpec(
        name='select_transaction',
        label='Locate target payment record',
        requires=frozenset({'transactions_loaded'}),
        adds=frozenset({'tx_selected'}),
        verification='Target transaction ID matched in workspace.',
    ),
    ActionSpec(
        name='inspect_transaction_detail',
        label='Inspect failure code and detail',
        requires=frozenset({'tx_selected'}),
        adds=frozenset({'tx_inspected'}),
        verification='Transaction status and failure reason read.',
    ),
    ActionSpec(
        name='fetch_related_ticket',
        label='Check existing support ticket',
        requires=frozenset({'tx_inspected'}),
        adds=frozenset({'ticket_checked'}),
        verification='Ticket table checked for duplicate guard.',
    ),
    ActionSpec(
        name='filter_unresolved_failed',
        label='Filter unresolved failed payments in range',
        requires=frozenset({'transactions_loaded'}),
        adds=frozenset({'unresolved_batch_ready'}),
        verification='Exact target IDs for unresolved failed payments locked.',
    ),
    ActionSpec(
        name='create_batch_tickets',
        label='Create support tickets for unresolved cases',
        requires=frozenset({'unresolved_batch_ready'}),
        adds=frozenset({'batch_tickets_present'}),
        roles=frozenset({'admin', 'operator'}),
        requires_approval=True,
        verification='Tickets inserted with unique workspace+transaction constraint.',
    ),
    ActionSpec(
        name='verify_batch_tickets',
        label='Verify created tickets in database',
        requires=frozenset({'batch_tickets_present'}),
        adds=frozenset({'batch_verified'}),
        verification='Independent DB read confirms all target tickets exist.',
    ),
    ActionSpec(
        name='aggregate_monthly_report',
        label='Aggregate monthly payment metrics',
        requires=frozenset({'transactions_loaded'}),
        adds=frozenset({'report_ready'}),
        verification='Summary counts and failure-code breakdown computed from DB.',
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
    repo: Repository,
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
        }

    if intent.objective in ('compare_products', 'unsupported'):
        return {
            'status': 'unsupported',
            'reason': intent.unsupported_reason,
            'initial_facts': [],
            'goal_facts': [],
            'steps': [],
            'total_cost': 0,
            'requires_approval': False,
            'target_transaction_ids': [],
        }

    initial_facts: set[str] = set()
    target_tx_ids: list[str] = []

    if context.current_view in ('transactions', 'transaction_detail'):
        initial_facts.add('on_transactions_view')
    if context.loaded_transactions or context.current_view == 'transaction_detail':
        initial_facts.add('transactions_loaded')

    if intent.objective == 'investigate_payment':
        assert intent.transaction_id is not None
        tx_row = repo.get_transaction(workspace_id, intent.transaction_id)
        if tx_row is None:
            return {
                'status': 'no_path',
                'reason': 'Target transaction does not exist in this workspace.',
                'initial_facts': sorted(initial_facts),
                'goal_facts': ['ticket_checked'],
                'steps': [],
                'total_cost': 0,
                'requires_approval': False,
                'target_transaction_ids': [],
            }
        target_tx_ids = [tx_row['id']]
        if context.current_view == 'transaction_detail' and context.transaction_id == tx_row['id']:
            initial_facts.update({'on_transactions_view', 'transactions_loaded', 'tx_selected'})
        goal_facts = frozenset({'ticket_checked'})
    elif intent.objective == 'triage_failed_payments':
        goal_facts = frozenset({'batch_verified'})
    elif intent.objective == 'monthly_report':
        goal_facts = frozenset({'report_ready'})
    else:
        goal_facts = frozenset()

    planner_actions = [spec.to_planner_action() for spec in ACTION_SPECS]
    step_names = plan(frozenset(initial_facts), goal_facts, planner_actions, role)

    if step_names is None:
        return {
            'status': 'blocked_permission' if intent.write_intent and role == 'viewer' else 'no_path',
            'reason': (
                f'Role "{role}" is not permitted to execute write actions in this workflow.'
                if intent.write_intent and role == 'viewer'
                else 'No valid workflow path satisfies the requested goal.'
            ),
            'initial_facts': sorted(initial_facts),
            'goal_facts': sorted(goal_facts),
            'steps': [],
            'total_cost': 0,
            'requires_approval': False,
            'target_transaction_ids': target_tx_ids,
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
    }
