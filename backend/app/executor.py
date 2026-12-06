"""Universal workflow executor with server verification vs client UI dispatch."""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from app.auth import ActorContext, is_production_mode, require_write_role
from app.intent import previous_calendar_month_bounds, report_csv_path
from app.registry import SPEC_BY_NAME, compute_plan_hash
from app.repository import DEMO_WORKSPACE_ID, DuplicateTicketError

ALLOWLISTED_UI_ACTIONS = frozenset({
    'NAVIGATE_TO_SERVICE',
    'SET_TRANSACTION_FILTERS',
    'SELECT_TRANSACTION',
    'OPEN_TRANSACTION_DETAIL',
    'SET_PRODUCT_FILTERS',
    'SELECT_PRODUCTS',
    'OPEN_COMPARISON',
    'SET_REPORT_DATE_RANGE',
    'OPEN_REPORT',
    'OPEN_SUPPORT',
    'SELECT_TICKETS',
    'OPEN_ACTIVITY',
    'SET_ACTIVITY_FILTERS',
    'finalize_support_handoff',
})


_TICKET_UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')


def execute_run(
    run_id: str,
    actor: ActorContext,
    repo: Any,
    idempotency_key: str | None = None,
    simulate_transient_failure: bool = False,
    preloaded_run: dict[str, Any] | None = None,
) -> dict[str, Any]:
    run = preloaded_run or repo.get_run(actor.workspace_id, run_id)
    if not run or (actor.role != 'admin' and run['actor_id'] != actor.user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in authorized scope.')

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
        'tickets': [],
        'unresolved_failed': [],
        'created_tickets': [],
        'skipped_existing': [],
        'verified_tickets': [],
        'report': None,
        'products': [],
        'comparison': None,
        'activity_runs': [],
        'activity_total': 0,
        'ui_actions': [],
    }

    planned_names = {s.get('name') for s in plan_obj.get('steps', [])}
    target_tx_ids = plan_obj.get('target_transaction_ids') or []
    if target_tx_ids and intent.get('objective') in ('investigate_payment', 'open_linked_ticket'):
        if 'fetch_transaction_by_id' not in planned_names:
            state_bag['transaction'] = repo.get_transaction(actor.workspace_id, target_tx_ids[0])
            if 'fetch_related_ticket' not in planned_names:
                state_bag['related_ticket'] = repo.get_ticket_by_transaction(actor.workspace_id, target_tx_ids[0])

    pending_events: list[tuple[str, str, dict[str, Any]]] = []
    try:
        for step in plan_obj.get('steps', []):
            action_name = step['name']
            action_type = step.get('action_type') or SPEC_BY_NAME[action_name].action_type

            if simulate_transient_failure and action_name in ('fetch_transactions', 'query_unresolved_failed', 'fetch_selected_products', 'aggregate_monthly_report', 'fetch_activity_runs'):
                if is_production_mode() or actor.workspace_id != DEMO_WORKSPACE_ID:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail='Fault simulation is disabled in production and restricted to the demo workspace.',
                    )
                pending_events.append((action_name, 'failed', {'layer': 'server_data', 'error': 'Simulated transient read timeout.', 'retry_allowed': True}))
                repo.add_run_events_batch(run_id, pending_events)
                finished = repo.finish_run(
                    actor.workspace_id,
                    run_id,
                    'failed',
                    {'error': f'Simulated transient read timeout during {action_name}.', 'retry_allowed': True},
                )
                return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

            if action_type == 'ui':
                ui_cmd = _build_ui_action(action_name, intent, state_bag)
                if ui_cmd is not None:
                    state_bag['ui_actions'].append(ui_cmd)
                    pending_events.append((action_name, 'dispatched_to_client', {'layer': 'client_ui', 'params': ui_cmd['params']}))
            else:
                detail = _execute_step(action_name, actor, repo, intent, plan_obj, state_bag)
                detail['layer'] = 'server_data'
                pending_events.append((action_name, 'server_verified', detail))

        repo.add_run_events_batch(run_id, pending_events)
        result_payload = _build_result_payload(intent, state_bag)
        finished = repo.finish_run(actor.workspace_id, run_id, 'completed', result_payload)
        return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

    except HTTPException:
        raise
    except Exception as exc:
        pending_events.append(('executor', 'failed', {'layer': 'server_data', 'error': str(exc)}))
        repo.add_run_events_batch(run_id, pending_events)
        finished = repo.finish_run(actor.workspace_id, run_id, 'failed', {'error': str(exc)})
        return {'run': finished, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}


def acknowledge_ui_actions(
    run_id: str,
    actor: ActorContext,
    repo: Any,
    confirmed_actions: list[str],
    route: str,
    selected_transaction_id: str | None = None,
    detail_open: bool = False,
) -> dict[str, Any]:
    """Record client UI state confirmation distinctly from server-side data verification."""
    run = repo.get_run(actor.workspace_id, run_id)
    if not run or (actor.role != 'admin' and run['actor_id'] != actor.user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in authorized scope.')

    planned_ui = [
        s['name'] for s in run['plan'].get('steps', [])
        if s.get('action_type') == 'ui' or s['name'] in ALLOWLISTED_UI_ACTIONS
    ]
    ack_batch: list[tuple[str, str, dict[str, Any]]] = []
    for action_name in confirmed_actions:
        if action_name not in ALLOWLISTED_UI_ACTIONS or action_name not in planned_ui:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f'Unexpected UI action acknowledgement: {action_name}',
            )
        ack_batch.append((
            action_name,
            'ui_confirmed',
            {
                'layer': 'client_ui',
                'route': route,
                'selected_transaction_id': selected_transaction_id,
                'detail_open': detail_open,
            },
        ))
    repo.add_run_events_batch(run_id, ack_batch)
    return {'run': run, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}


def _build_ui_action(action_name: str, intent: dict[str, Any], bag: dict[str, Any]) -> dict[str, Any] | None:
    obj = intent.get('objective')
    filters = intent.get('filters') or {}

    if action_name == 'NAVIGATE_TO_SERVICE':
        svc = intent.get('target_service') or 'transactions'
        if svc == 'unknown':
            svc = 'transactions'
        return {'type': 'NAVIGATE_TO_SERVICE', 'params': {'service': svc, 'route': f'/app/{svc}'}}

    if action_name == 'SET_TRANSACTION_FILTERS':
        return {
            'type': 'SET_TRANSACTION_FILTERS',
            'params': {
                'status': filters.get('status', 'all'),
                'search': filters.get('search', ''),
                'min_amount_minor': filters.get('min_amount_minor'),
                'time_range_days': intent.get('time_range_days'),
                'date_from': filters.get('date_from'),
                'date_to': filters.get('date_to'),
            },
        }

    if action_name in ('SELECT_TRANSACTION', 'OPEN_TRANSACTION_DETAIL'):
        tx = bag.get('transaction') or {}
        return {
            'type': action_name,
            'params': {
                'transaction_id': tx.get('id') or intent.get('transaction_id'),
                'reference': tx.get('reference') or intent.get('transaction_reference'),
            },
        }

    if action_name == 'SET_PRODUCT_FILTERS':
        return {
            'type': 'SET_PRODUCT_FILTERS',
            'params': {
                'category': filters.get('category', 'all'),
                'max_price_minor': filters.get('max_price_minor'),
                'sort_by': filters.get('sort_by', 'price_asc'),
            },
        }

    if action_name in ('SELECT_PRODUCTS', 'OPEN_COMPARISON'):
        return {
            'type': action_name,
            'params': {'product_ids': intent.get('product_ids') or [p['id'] for p in (bag.get('products') or [])]},
        }

    if action_name in ('SET_REPORT_DATE_RANGE', 'OPEN_REPORT'):
        rep = bag.get('report') or {}
        return {
            'type': action_name,
            'params': {
                'date_from': rep.get('date_from') or filters.get('date_from'),
                'date_to': rep.get('date_to') or filters.get('date_to'),
                'period_label': rep.get('period_label') or filters.get('period_label'),
                'export_csv': bool(filters.get('export_csv')) if action_name == 'OPEN_REPORT' else False,
            },
        }

    if action_name == 'OPEN_SUPPORT':
        if obj == 'open_linked_ticket':
            tx = bag.get('transaction') or {}
            return {
                'type': 'OPEN_SUPPORT',
                'params': {'status': 'all', 'search': tx.get('reference') or intent.get('transaction_reference') or ''},
            }
        raw_status = filters.get('status')
        tk_status = raw_status if raw_status in ('all', 'open', 'resolved') else 'all'
        return {
            'type': 'OPEN_SUPPORT',
            'params': {'status': tk_status, 'search': filters.get('search', '') if obj == 'list_tickets' else ''},
        }

    if action_name == 'SELECT_TICKETS':
        selected_ids = bag.get('selected_ticket_ids') or [tk['id'] for tk in (bag.get('created_tickets') or [])]
        return {
            'type': 'SELECT_TICKETS',
            'params': {
                'ticket_ids': selected_ids,
                'selected_ticket_id': selected_ids[0] if len(selected_ids) == 1 else None,
            },
        }

    if action_name == 'OPEN_ACTIVITY':
        return {'type': 'OPEN_ACTIVITY', 'params': {'scope': filters.get('scope') or 'self'}}

    if action_name == 'SET_ACTIVITY_FILTERS':
        return {
            'type': 'SET_ACTIVITY_FILTERS',
            'params': {
                'scope': filters.get('scope') or 'self',
                'status': filters.get('status') or 'all',
                'source': filters.get('source') or 'all',
                'actor_id': filters.get('actor_id') or '',
                'actor_label': filters.get('actor_label') or '',
                'date_from': filters.get('date_from') or '',
                'date_to': filters.get('date_to') or '',
                'period_label': filters.get('period_label') or '',
            },
        }

    if action_name == 'finalize_support_handoff':
        return None

    raise RuntimeError(f'Unsupported UI action for {obj}: {action_name}')


def _execute_step(
    action_name: str,
    actor: ActorContext,
    repo: Any,
    intent: dict[str, Any],
    plan_obj: dict[str, Any],
    bag: dict[str, Any],
) -> dict[str, Any]:
    ws_id = actor.workspace_id
    filters = intent.get('filters') or {}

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

    if action_name == 'fetch_transactions':
        days = intent.get('time_range_days')
        status_f = filters.get('status')
        from_iso = filters.get('date_from') or (
            (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            if isinstance(days, int) and days > 0
            else None
        )
        to_iso = filters.get('date_to')
        txs, count = repo.list_transactions_with_count(
            ws_id,
            status=status_f,
            from_iso=from_iso,
            to_iso=to_iso,
            min_amount_minor=filters.get('min_amount_minor'),
            max_amount_minor=filters.get('max_amount_minor'),
            search=filters.get('search'),
            limit=100,
        )
        bag['transactions'] = txs
        bag['transactions_total'] = count
        return {'count': len(txs), 'total_count': count, 'status_filter': status_f or 'all', 'time_range_days': days}

    if action_name == 'query_unresolved_failed':
        approved_ids = set(plan_obj.get('target_transaction_ids') or [])
        single_ref = intent.get('transaction_reference')
        single_id = intent.get('transaction_id')
        if single_ref or single_id:
            tx = (
                repo.get_transaction(ws_id, single_id)
                if single_id
                else repo.get_transaction_by_reference(ws_id, single_ref)
            )
            scoped = [tx] if (tx and tx['id'] in approved_ids and not tx.get('ticket_id')) else []
        else:
            days = intent.get('time_range_days') or 7
            from_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            unresolved = repo.list_transactions(
                ws_id,
                status='failed',
                from_iso=from_iso,
                unresolved_only=True,
                min_amount_minor=filters.get('min_amount_minor'),
                limit=200,
            )
            scoped = [tx for tx in unresolved if tx['id'] in approved_ids]
        bag['unresolved_failed'] = scoped
        return {'approved_scope_count': len(approved_ids), 'eligible_count': len(scoped), 'references': [tx['reference'] for tx in scoped]}

    if action_name == 'fetch_tickets':
        st = filters.get('status') or 'all'
        search_q = filters.get('search')
        ticket_ids = set(filters.get('ticket_ids') or [])
        if intent.get('objective') == 'open_linked_ticket' and bag.get('related_ticket'):
            rel_tk = bag['related_ticket']
            tks = repo.list_tickets(ws_id, status='all', search=(bag.get('transaction') or {}).get('reference'), limit=50)
            if not any(t['id'] == rel_tk['id'] for t in tks):
                tks = [rel_tk, *tks]
            bag['selected_ticket_ids'] = [rel_tk['id']]
            bag['tickets'] = tks
            return {'count': len(tks), 'status_filter': 'all', 'search': (bag.get('transaction') or {}).get('reference') or '', 'ticket_ids': [rel_tk['id']]}
        scoped_ids = None
        if ticket_ids:
            if len(ticket_ids) > 200:
                raise ValueError('Ticket selection exceeds the supported limit.')
            scoped_ids = sorted(
                ticket_id for ticket_id in ticket_ids
                if isinstance(ticket_id, str) and _TICKET_UUID.fullmatch(ticket_id)
            )
        tks, count = repo.list_tickets_with_count(
            ws_id, status=st, search=search_q, limit=50, ticket_ids=scoped_ids,
        )
        if ticket_ids:
            bag['selected_ticket_ids'] = [t['id'] for t in tks]
        bag['tickets'] = tks
        bag['tickets_total'] = count
        return {'count': len(tks), 'total_count': count, 'status_filter': st, 'search': search_q or '', 'ticket_ids': [t['id'] for t in tks]}

    if action_name == 'resolve_support_ticket':
        require_write_role(actor)
        scope = plan_obj.get('target_ticket')
        tk_id = scope['id'] if scope else filters.get('ticket_id')
        if scope and tk_id != filters.get('ticket_id'):
            raise RuntimeError('Ticket no longer matches the approved scope.')
        updated = repo.update_ticket_status(
            ws_id, tk_id, 'resolved', expected_status=scope['status'] if scope else None
        ) if tk_id else None
        if not updated:
            raise RuntimeError('The approved ticket no longer matches its previewed status or is unavailable. Re-plan before resolving it.')
        bag['resolved_ticket'] = updated
        return {'ticket_id': updated['id'], 'status': updated['status']}

    if action_name == 'verify_ticket_resolved':
        tk = bag.get('resolved_ticket')
        if not tk:
            raise RuntimeError('No resolved ticket in state.')
        check = repo.get_ticket(ws_id, tk['id'])
        if not check or check['status'] != 'resolved':
            raise RuntimeError('Postcondition failed: ticket status is not resolved.')
        bag['selected_ticket_ids'] = [check['id']]
        return {'ticket_id': check['id'], 'verified_status': check['status']}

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
        default_from, default_to, default_label = previous_calendar_month_bounds()
        date_from = filters.get('date_from') or default_from
        date_to = filters.get('date_to') or default_to
        period_label = filters.get('period_label') or default_label
        summary = repo.get_monthly_report_summary(ws_id, date_from, date_to)
        total_tx = int(summary.get('total_transactions', 0))
        succeeded_minor = int(summary.get('succeeded_amount_minor', 0))
        report = {
            'date_from': date_from,
            'date_to': date_to,
            'period_label': period_label,
            'total_transactions': total_tx,
            'total_amount_minor': int(summary.get('total_amount_minor', 0)),
            'succeeded_amount_minor': succeeded_minor,
            'failed_amount_minor': int(summary.get('failed_amount_minor', 0)),
            'currency': 'INR',
            'status_breakdown': summary.get('status_breakdown', {}),
            'failure_codes': summary.get('failure_codes', {}),
        }
        bag['report'] = report
        return {'period_label': period_label, 'total_transactions': total_tx, 'succeeded_amount_minor': succeeded_minor}

    if action_name == 'generate_csv_report':
        rep = bag.get('report') or {}
        d_from = rep.get('date_from', '')
        d_to = rep.get('date_to', '')
        rep['csv_path'] = report_csv_path(d_from, d_to)
        return {'csv_ready': True, 'period_label': rep.get('period_label')}

    if action_name == 'fetch_selected_products':
        pids = intent.get('product_ids') or []
        products = repo.get_products_by_ids(ws_id, pids)
        if len(products) not in (2, 3):
            raise RuntimeError('Expected 2 or 3 valid workspace products for comparison.')
        bag['products'] = products
        return {'product_count': len(products), 'skus': [p['sku'] for p in products]}

    if action_name == 'fetch_activity_runs':
        requested_scope = filters.get('scope') or 'self'
        if actor.role != 'admin':
            actor_scope: str | None = actor.user_id
            effective_scope = 'self'
        else:
            actor_scope = filters.get('actor_id') or (actor.user_id if requested_scope == 'self' else None)
            effective_scope = requested_scope
        runs_rows, total_runs = repo.list_runs_with_count(
            ws_id,
            actor_id=actor_scope,
            status=filters.get('status'),
            source=filters.get('source'),
            objective=filters.get('objective'),
            from_iso=filters.get('date_from'),
            to_iso=filters.get('date_to'),
            limit=50,
            offset=0,
        )
        bag['activity_runs'] = runs_rows
        bag['activity_total'] = total_runs
        return {'count': len(runs_rows), 'total_count': total_runs, 'scope': effective_scope}

    if action_name == 'compare_products_matrix':
        products = bag.get('products') or []
        lowest_price = min(products, key=lambda p: p['monthly_price_minor'])
        fastest_sla = min(products, key=lambda p: p['settlement_sla_hours'])
        lowest_fee = min(products, key=lambda p: p['transaction_fee_bps'])
        comparison = {
            'products': products,
            'highlights': {
                'lowest_price': lowest_price['name'],
                'fastest_settlement_sla': fastest_sla['name'],
                'lowest_transaction_fee': lowest_fee['name'],
            },
        }
        bag['comparison'] = comparison
        return {'compared_skus': [p['sku'] for p in products]}

    raise RuntimeError(f'Unknown action: {action_name}')


def _build_result_payload(intent: dict[str, Any], bag: dict[str, Any]) -> dict[str, Any]:
    obj = intent.get('objective')
    base = {'objective': obj, 'ui_actions': bag.get('ui_actions') or []}
    if obj == 'investigate_payment':
        return {**base, 'transaction': bag.get('transaction'), 'related_ticket': bag.get('related_ticket')}
    if obj == 'filter_payments':
        return {
            **base, 'transactions': bag.get('transactions') or [],
            'transactions_total': bag.get('transactions_total'), 'filters': intent.get('filters') or {},
        }
    if obj == 'triage_failed_payments':
        return {
            **base,
            'unresolved_found': len(bag.get('unresolved_failed') or []),
            'created_tickets': bag.get('created_tickets') or [],
            'verified_ticket_ids': bag.get('verified_tickets') or [],
            'skipped_duplicates': bag.get('skipped_existing') or [],
        }
    if obj == 'list_tickets':
        return {**base, 'tickets': bag.get('tickets') or [], 'tickets_total': bag.get('tickets_total')}
    if obj == 'open_linked_ticket':
        return {
            **base,
            'transaction': bag.get('transaction'),
            'related_ticket': bag.get('related_ticket'),
            'tickets': bag.get('tickets') or [],
        }
    if obj == 'resolve_ticket':
        return {**base, 'ticket': bag.get('resolved_ticket')}
    if obj == 'monthly_report':
        return {**base, 'report': bag.get('report')}
    if obj == 'compare_products':
        return {**base, 'comparison': bag.get('comparison')}
    if obj == 'query_activity':
        return {
            **base,
            'activity_runs': bag.get('activity_runs') or [],
            'activity_total': bag.get('activity_total', 0),
            'filters': intent.get('filters') or {},
        }
    return base
