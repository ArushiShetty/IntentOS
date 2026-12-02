"""Deterministic workflow executor with distinct server verification vs client UI dispatch."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from app.auth import ActorContext, is_production_mode, require_write_role
from app.registry import SPEC_BY_NAME, compute_plan_hash
from app.repository import DEMO_WORKSPACE_ID, DuplicateTicketError

ALLOWLISTED_UI_ACTIONS = frozenset({
    'NAVIGATE_TO_SERVICE',
    'SELECT_TRANSACTION',
    'OPEN_TRANSACTION_DETAIL',
})


def execute_run(
    run_id: str,
    actor: ActorContext,
    repo: Any,
    idempotency_key: str | None = None,
    simulate_transient_failure: bool = False,
) -> dict[str, Any]:
    run = repo.get_run(actor.workspace_id, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in workspace.')

    plan_obj = run['plan']
    intent = run['intent']

    if run['plan_hash'] != compute_plan_hash(plan_obj):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Plan hash mismatch; execution blocked.')

    expires_at = run.get('expires_at')
    if expires_at and datetime.fromisoformat(expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Planned run expired; please re-plan.')

    if run['status'] == 'completed':
        return {'run': run, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

    requires_approval = bool(plan_obj.get('requires_approval'))
    if requires_approval:
        require_write_role(actor)
        if run['status'] != 'approved':
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail='Approval required before executing write workflow.',
            )
        allowed_start: tuple[str, ...] = ('approved',)
    else:
        allowed_start = ('planned', 'approved', 'failed')

    started = repo.transition_run_to_running(actor.workspace_id, run_id, allowed_start, idempotency_key)
    if not started:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f'Run cannot transition to running from status "{run["status"]}".',
        )

    for step in plan_obj.get('steps', []):
        spec = SPEC_BY_NAME.get(step['name'])
        if spec is None or actor.role not in spec.roles:
            repo.add_run_event(run_id, step.get('name', 'unknown'), 'blocked', {'layer': 'server_auth', 'reason': f'Role {actor.role} denied.'})
            finished = repo.finish_run(
                actor.workspace_id,
                run_id,
                'blocked',
                {'error': f'Role "{actor.role}" is not authorized for action "{step.get("name")}".'},
            )
            return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

    state_bag: dict[str, Any] = {
        'transactions': [],
        'transaction': None,
        'related_ticket': None,
        'unresolved_failed': [],
        'created_tickets': [],
        'skipped_existing': [],
        'verified_tickets': [],
        'report': None,
        'products': [],
        'comparison': None,
        'ui_actions': [],
    }

    target_tx_ids = plan_obj.get('target_transaction_ids') or []
    if target_tx_ids and intent.get('objective') == 'investigate_payment':
        state_bag['transaction'] = repo.get_transaction(actor.workspace_id, target_tx_ids[0])

    try:
        for step in plan_obj.get('steps', []):
            action_name = step['name']
            action_type = step.get('action_type') or SPEC_BY_NAME[action_name].action_type

            if simulate_transient_failure and action_name in ('fetch_transactions', 'query_unresolved_failed', 'fetch_selected_products'):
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
                        'layer': 'server_data',
                        'error': 'Simulated transient read timeout.',
                        'retry_allowed': True,
                    },
                )
                finished = repo.finish_run(
                    actor.workspace_id,
                    run_id,
                    'failed',
                    {
                        'error': f'Simulated transient read timeout during {action_name}.',
                        'retry_allowed': True,
                    },
                )
                return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

            if action_type == 'ui':
                ui_cmd = _build_ui_action(action_name, intent, state_bag)
                state_bag['ui_actions'].append(ui_cmd)
                repo.add_run_event(
                    run_id,
                    action_name,
                    'dispatched_to_client',
                    {'layer': 'client_ui', 'params': ui_cmd['params']},
                )
            else:
                detail = _execute_step(action_name, actor, repo, intent, plan_obj, state_bag)
                detail['layer'] = 'server_data'
                repo.add_run_event(run_id, action_name, 'server_verified', detail)

        result_payload = _build_result_payload(intent, state_bag)
        finished = repo.finish_run(actor.workspace_id, run_id, 'completed', result_payload)
        return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

    except HTTPException:
        raise
    except Exception as exc:
        repo.add_run_event(run_id, 'executor', 'failed', {'layer': 'server_data', 'error': str(exc)})
        finished = repo.finish_run(actor.workspace_id, run_id, 'failed', {'error': str(exc)})
        return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}


def acknowledge_ui_actions(
    run_id: str,
    actor: ActorContext,
    repo: Any,
    confirmed_actions: list[str],
    route: str,
    selected_transaction_id: str | None,
    detail_open: bool,
) -> dict[str, Any]:
    """Record client UI state confirmation distinctly from server-side data verification."""
    run = repo.get_run(actor.workspace_id, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in workspace.')

    planned_ui = [
        s['name'] for s in run['plan'].get('steps', [])
        if s.get('action_type') == 'ui' or s['name'] in ALLOWLISTED_UI_ACTIONS
    ]
    for action_name in confirmed_actions:
        if action_name not in ALLOWLISTED_UI_ACTIONS or action_name not in planned_ui:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f'Unexpected UI action acknowledgement: {action_name}',
            )
        repo.add_run_event(
            run_id,
            action_name,
            'ui_confirmed',
            {
                'layer': 'client_ui',
                'route': route,
                'selected_transaction_id': selected_transaction_id,
                'detail_open': detail_open,
            },
        )
    return {'run': run, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}


def _build_ui_action(action_name: str, intent: dict[str, Any], bag: dict[str, Any]) -> dict[str, Any]:
    tx = bag.get('transaction') or {}
    tx_id = tx.get('id') or intent.get('transaction_id')
    tx_ref = tx.get('reference') or intent.get('transaction_reference')
    if action_name == 'NAVIGATE_TO_SERVICE':
        return {'type': 'NAVIGATE_TO_SERVICE', 'params': {'service': 'transactions', 'route': '/app/transactions'}}
    if action_name == 'SELECT_TRANSACTION':
        return {'type': 'SELECT_TRANSACTION', 'params': {'transaction_id': tx_id, 'reference': tx_ref}}
    if action_name == 'OPEN_TRANSACTION_DETAIL':
        return {'type': 'OPEN_TRANSACTION_DETAIL', 'params': {'transaction_id': tx_id, 'reference': tx_ref}}
    raise RuntimeError(f'Unsupported UI action: {action_name}')


def _execute_step(
    action_name: str,
    actor: ActorContext,
    repo: Any,
    intent: dict[str, Any],
    plan_obj: dict[str, Any],
    bag: dict[str, Any],
) -> dict[str, Any]:
    ws_id = actor.workspace_id

    if action_name == 'fetch_transaction_by_id':
        tx_id = intent.get('transaction_id')
        tx = repo.get_transaction(ws_id, tx_id) if tx_id else None
        if not tx:
            raise RuntimeError('Target transaction not found in workspace.')
        bag['transaction'] = tx
        return {'transaction_id': tx['id'], 'reference': tx['reference']}

    if action_name == 'fetch_related_ticket':
        tx = bag.get('transaction')
        if not tx:
            raise RuntimeError('No transaction selected to check ticket.')
        ticket = repo.get_ticket_by_transaction(ws_id, tx['id'])
        bag['related_ticket'] = ticket
        return {'ticket_exists': ticket is not None, 'ticket_id': ticket['id'] if ticket else None}

    if action_name == 'query_unresolved_failed':
        approved_ids = set(plan_obj.get('target_transaction_ids') or [])
        days = intent.get('time_range_days') or 7
        from_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        unresolved = repo.list_transactions(ws_id, status='failed', from_iso=from_iso, unresolved_only=True, limit=200)
        scoped = [tx for tx in unresolved if tx['id'] in approved_ids]
        bag['unresolved_failed'] = scoped
        return {
            'approved_scope_count': len(approved_ids),
            'eligible_count': len(scoped),
            'references': [tx['reference'] for tx in scoped],
        }

    if action_name == 'fetch_transactions':
        days = intent.get('time_range_days')
        from_iso = None
        if isinstance(days, int) and days > 0:
            from_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        txs = repo.list_transactions(ws_id, from_iso=from_iso, limit=200)
        bag['transactions'] = txs
        return {'count': len(txs), 'time_range_days': days}

    if action_name == 'filter_unresolved_failed':
        approved_ids = set(plan_obj.get('target_transaction_ids') or [])
        txs = bag.get('transactions') or []
        unresolved = [tx for tx in txs if tx['status'] == 'failed' and not tx.get('ticket_id') and tx['id'] in approved_ids]
        bag['unresolved_failed'] = unresolved
        return {'unresolved_count': len(unresolved), 'references': [tx['reference'] for tx in unresolved]}

    if action_name == 'create_batch_tickets':
        require_write_role(actor)
        approved_ids = set(plan_obj.get('target_transaction_ids') or [])
        unresolved = [tx for tx in (bag.get('unresolved_failed') or []) if tx['id'] in approved_ids]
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
        days = intent.get('time_range_days') or 30
        report = {
            'total_transactions': len(txs),
            'total_amount_minor': total_minor,
            'failed_amount_minor': failed_minor,
            'currency': 'INR',
            'status_breakdown': dict(status_counts),
            'failure_codes': dict(failure_counts),
            'time_range_days': days,
            'csv_path': f'/reports/monthly.csv?days={days}',
        }
        bag['report'] = report
        return {'total_transactions': len(txs), 'failed_amount_minor': failed_minor}

    if action_name == 'fetch_selected_products':
        pids = intent.get('product_ids') or []
        products = repo.get_products_by_ids(ws_id, pids)
        if len(products) != 3:
            raise RuntimeError('Expected 3 valid workspace products for comparison.')
        bag['products'] = products
        return {'product_count': len(products), 'skus': [p['sku'] for p in products]}

    if action_name == 'compare_products_matrix':
        products = bag.get('products') or []
        lowest_price = min(products, key=lambda p: p['monthly_price_minor'])
        fastest_sla = min(products, key=lambda p: p['settlement_sla_hours'])
        lowest_fee = min(products, key=lambda p: p['transaction_fee_bps'])
        comparison = {
            'products': products,
            'highlights': {
                'lowest_monthly_price': lowest_price['name'],
                'fastest_settlement_sla': fastest_sla['name'],
                'lowest_transaction_fee': lowest_fee['name'],
            },
        }
        bag['comparison'] = comparison
        return {'compared_skus': [p['sku'] for p in products]}

    raise RuntimeError(f'Unknown action: {action_name}')


def _build_result_payload(intent: dict[str, Any], bag: dict[str, Any]) -> dict[str, Any]:
    obj = intent.get('objective')
    if obj == 'investigate_payment':
        return {
            'objective': obj,
            'transaction': bag.get('transaction'),
            'related_ticket': bag.get('related_ticket'),
            'ui_actions': bag.get('ui_actions') or [],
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
    if obj == 'compare_products':
        return {
            'objective': obj,
            'comparison': bag.get('comparison'),
        }
    return {'objective': obj}
