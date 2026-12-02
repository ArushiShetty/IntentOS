"""Deterministic workflow executor with approval gate, DB verification, and audit logging."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from app.auth import ActorContext, is_production_mode, require_write_role
from app.registry import SPEC_BY_NAME, compute_plan_hash
from app.repository import DEMO_WORKSPACE_ID, DuplicateTicketError, Repository


def execute_run(
    run_id: str,
    actor: ActorContext,
    repo: Repository,
    idempotency_key: str | None = None,
    simulate_transient_failure: bool = False,
) -> dict[str, Any]:
    run = repo.get_run(actor.workspace_id, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in workspace.')

    plan = run['plan']
    intent = run['intent']

    # Integrity & expiry checks
    if run['plan_hash'] != compute_plan_hash(plan):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Plan hash mismatch; execution blocked.')

    expires_at = run.get('expires_at')
    if expires_at and datetime.fromisoformat(expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Planned run expired; please re-plan.')

    if run['status'] == 'completed':
        return {'run': run, 'events': repo.list_run_events(actor.workspace_id, run_id)}

    requires_approval = bool(plan.get('requires_approval'))
    if requires_approval:
        require_write_role(actor)
        if run['status'] != 'approved':
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail='Approval required before executing write workflow.',
            )
        allowed_start = ('approved',)
    else:
        allowed_start = ('planned', 'approved', 'failed')

    started = repo.transition_run_to_running(actor.workspace_id, run_id, allowed_start, idempotency_key)
    if not started:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f'Run cannot transition to running from status "{run["status"]}".',
        )

    # Revalidate role against every action in the persisted plan
    for step in plan.get('steps', []):
        spec = SPEC_BY_NAME.get(step['name'])
        if spec is None or actor.role not in spec.roles:
            repo.add_run_event(run_id, step.get('name', 'unknown'), 'blocked', {'reason': f'Role {actor.role} denied.'})
            finished = repo.finish_run(
                actor.workspace_id,
                run_id,
                'blocked',
                {'error': f'Role "{actor.role}" is not authorized for action "{step.get("name")}".'},
            )
            return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id)}

    state_bag: dict[str, Any] = {
        'transactions': [],
        'transaction': None,
        'unresolved_failed': [],
        'created_tickets': [],
        'skipped_existing': [],
        'verified_tickets': [],
        'report': None,
    }

    # Preload target transaction if context skipped fetch steps
    target_tx_ids = plan.get('target_transaction_ids') or []
    if target_tx_ids:
        state_bag['transaction'] = repo.get_transaction(actor.workspace_id, target_tx_ids[0])

    try:
        for step in plan.get('steps', []):
            action_name = step['name']
            if simulate_transient_failure and action_name == 'fetch_transactions':
                if is_production_mode() or actor.workspace_id != DEMO_WORKSPACE_ID:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail='Fault simulation is disabled in production and restricted to the demo workspace.',
                    )
                repo.add_run_event(
                    run_id,
                    action_name,
                    'failed',
                    {
                        'error': 'Simulated transient gateway_read_timeout.',
                        'retry_allowed': True,
                    },
                )
                finished = repo.finish_run(
                    actor.workspace_id,
                    run_id,
                    'failed',
                    {
                        'error': 'Simulated transient read timeout during fetch_transactions.',
                        'retry_allowed': True,
                    },
                )
                return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id)}

            detail = _execute_step(action_name, actor, repo, intent, state_bag)
            repo.add_run_event(run_id, action_name, 'verified', detail)

        result_payload = _build_result_payload(intent, state_bag)
        finished = repo.finish_run(actor.workspace_id, run_id, 'completed', result_payload)
        return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id)}

    except HTTPException:
        raise
    except Exception as exc:
        repo.add_run_event(run_id, 'executor', 'failed', {'error': str(exc)})
        finished = repo.finish_run(actor.workspace_id, run_id, 'failed', {'error': str(exc)})
        return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id)}


def _execute_step(
    action_name: str,
    actor: ActorContext,
    repo: Repository,
    intent: dict[str, Any],
    bag: dict[str, Any],
) -> dict[str, Any]:
    ws_id = actor.workspace_id

    if action_name == 'navigate_transactions':
        return {'workspace_id': ws_id, 'view': 'transactions'}

    if action_name == 'fetch_transactions':
        days = intent.get('time_range_days')
        from_iso = None
        if isinstance(days, int) and days > 0:
            from_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        txs = repo.list_transactions(ws_id, from_iso=from_iso)
        bag['transactions'] = txs
        return {'count': len(txs), 'time_range_days': days}

    if action_name == 'select_transaction':
        tx_id = intent.get('transaction_id')
        tx = repo.get_transaction(ws_id, tx_id) if tx_id else None
        if not tx:
            raise RuntimeError('Target transaction not found in workspace.')
        bag['transaction'] = tx
        return {'transaction_id': tx['id'], 'reference': tx['reference']}

    if action_name == 'inspect_transaction_detail':
        tx = bag.get('transaction')
        if not tx:
            raise RuntimeError('No transaction selected for inspection.')
        return {
            'reference': tx['reference'],
            'status': tx['status'],
            'failure_code': tx.get('failure_code'),
            'failure_detail': tx.get('failure_detail'),
        }

    if action_name == 'fetch_related_ticket':
        tx = bag.get('transaction')
        if not tx:
            raise RuntimeError('No transaction selected to check ticket.')
        ticket = repo.get_ticket_by_transaction(ws_id, tx['id'])
        bag['related_ticket'] = ticket
        return {'ticket_exists': ticket is not None, 'ticket_id': ticket['id'] if ticket else None}

    if action_name == 'filter_unresolved_failed':
        txs = bag.get('transactions') or []
        unresolved = [tx for tx in txs if tx['status'] == 'failed' and not tx.get('ticket_id')]
        bag['unresolved_failed'] = unresolved
        return {
            'unresolved_count': len(unresolved),
            'references': [tx['reference'] for tx in unresolved],
        }

    if action_name == 'create_batch_tickets':
        require_write_role(actor)
        unresolved = bag.get('unresolved_failed') or []
        created: list[dict[str, Any]] = []
        skipped: list[str] = []
        for tx in unresolved:
            summary = f"Auto-triage ticket for {tx['reference']} ({tx.get('failure_code') or 'unknown_failure'})"
            try:
                tk = repo.create_ticket(ws_id, tx['id'], actor.user_id, summary)
                created.append(tk)
            except DuplicateTicketError:
                skipped.append(tx['reference'])
        bag['created_tickets'] = created
        bag['skipped_existing'] = skipped
        return {'created_count': len(created), 'skipped_duplicates': skipped}

    if action_name == 'verify_batch_tickets':
        created = bag.get('created_tickets') or []
        verified_ids: list[str] = []
        for tk in created:
            check = repo.get_ticket(ws_id, tk['id'])
            if not check or check['workspace_id'] != ws_id:
                raise RuntimeError(f'Postcondition failed: ticket {tk["id"]} not verified in DB.')
            verified_ids.append(check['id'])
        bag['verified_tickets'] = verified_ids
        return {'verified_count': len(verified_ids), 'ticket_ids': verified_ids}

    if action_name == 'aggregate_monthly_report':
        txs = bag.get('transactions') or []
        status_counts = Counter(tx['status'] for tx in txs)
        failure_counts = Counter(tx['failure_code'] for tx in txs if tx['status'] == 'failed' and tx.get('failure_code'))
        total_minor = sum(tx['amount_minor'] for tx in txs)
        failed_minor = sum(tx['amount_minor'] for tx in txs if tx['status'] == 'failed')
        report = {
            'total_transactions': len(txs),
            'total_amount_minor': total_minor,
            'failed_amount_minor': failed_minor,
            'currency': 'INR',
            'status_breakdown': dict(status_counts),
            'failure_codes': dict(failure_counts),
        }
        bag['report'] = report
        return report

    raise RuntimeError(f'Unknown action: {action_name}')


def _build_result_payload(intent: dict[str, Any], bag: dict[str, Any]) -> dict[str, Any]:
    obj = intent.get('objective')
    if obj == 'investigate_payment':
        return {
            'objective': obj,
            'transaction': bag.get('transaction'),
            'related_ticket': bag.get('related_ticket'),
        }
    if obj == 'triage_failed_payments':
        return {
            'objective': obj,
            'unresolved_found': len(bag.get('unresolved_failed') or []),
            'created_tickets': bag.get('created_tickets') or [],
            'verified_ticket_ids': bag.get('verified_tickets') or [],
            'skipped_duplicates': bag.get('skipped_existing') or [],
        }
    if obj == 'monthly_report':
        return {
            'objective': obj,
            'report': bag.get('report'),
        }
    return {'objective': obj}
