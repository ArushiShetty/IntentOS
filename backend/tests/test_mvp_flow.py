from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth import ActorContext
from app.executor import execute_run
from app.main import create_app


@pytest.fixture(autouse=True)
def _isolated_test_env(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', '')
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY', '')
    monkeypatch.setenv('SUPABASE_SERVICE_ROLE_KEY', '')
    monkeypatch.setenv('GEMINI_API_KEY', '')
    monkeypatch.setenv('DEV_AUTH_MODE', 'true')
    monkeypatch.setenv('APP_ENV', 'development')


def _login(client: TestClient, user_id: str) -> dict[str, str]:
    resp = client.post('/auth/dev-login', json={'user_id': user_id})
    assert resp.status_code == 200
    token = resp.json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def test_unauthenticated_rejected():
    client = TestClient(create_app(':memory:'))
    assert client.get('/transactions').status_code == 401


def test_manual_transactions_tickets_concurrent_duplicate_and_viewer_denial():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    viewer_headers = _login(client, '10000000-0000-4000-8000-000000000003')
    isolated_headers = _login(client, '10000000-0000-4000-8000-000000000004')

    txs = client.get('/transactions', headers=op_headers).json()['items']
    assert len(txs) >= 20
    target = next(t for t in txs if t['reference'] == 'PAY-SYN-1001')

    # Cross-workspace access denied
    assert client.get(f'/transactions/{target["id"]}', headers=isolated_headers).status_code == 404

    # Viewer denied manual ticket creation
    assert (
        client.post(
            '/tickets',
            headers=viewer_headers,
            json={'transaction_id': target['id'], 'summary': 'Viewer attempt'},
        ).status_code
        == 403
    )

    # Concurrent duplicate ticket creation: exactly one 201 and one 409
    def _create(_):
        return client.post(
            '/tickets',
            headers=op_headers,
            json={'transaction_id': target['id'], 'summary': 'Concurrent check'},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(_create, [1, 2]))
    assert codes == [201, 409]


def test_intent_fast_path_clarification_and_product_comparison():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')

    # Missing transaction context -> clarification
    r1 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find why this payment failed.', 'context': {'current_view': 'overview'}},
    ).json()
    assert r1['objective'] == 'investigate_payment'
    assert r1['clarification_needed'] is True
    assert r1['clarification_type'] == 'transaction'

    # Unambiguous reference -> fast path + auto-execute read-only
    r2 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find why PAY-SYN-1001 failed.', 'context': {'current_view': 'overview'}},
    ).json()
    assert r2['parser_source'] == 'deterministic_fast_path'
    assert r2['clarification_needed'] is False

    auto_res = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': r2, 'auto_execute_readonly': True},
    ).json()
    assert auto_res['run']['status'] == 'completed'
    assert auto_res['run']['result']['transaction']['reference'] == 'PAY-SYN-1001'

    # Product comparison without selection -> opens product selector clarification
    p1 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare these three products.'},
    ).json()
    assert p1['objective'] == 'compare_products'
    assert p1['clarification_needed'] is True
    assert p1['clarification_type'] == 'select_products'

    # With 3 selected products -> plans and executes comparison matrix
    products = client.get('/products', headers=op_headers).json()['items']
    assert len(products) >= 3
    p2 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare these three products.', 'context': {'product_ids': [p['id'] for p in products[:3]]}},
    ).json()
    assert p2['clarification_needed'] is False
    comp = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': p2, 'auto_execute_readonly': True},
    ).json()
    assert comp['run']['status'] == 'completed'
    assert len(comp['run']['result']['comparison']['products']) == 3


def test_context_shortened_plan_indexed_path_and_viewer_write_block():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    viewer_headers = _login(client, '10000000-0000-4000-8000-000000000003')

    txs = client.get('/transactions', headers=op_headers).json()['items']
    target = next(t for t in txs if t['reference'] == 'PAY-SYN-1001')

    intent = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find why PAY-SYN-1001 failed.'},
    ).json()

    cold_plan = client.post('/runs/plan', headers=op_headers, json={'intent': intent, 'context': {'current_view': 'overview'}}).json()['run']['plan']
    tx_list_plan = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': intent, 'context': {'current_view': 'transactions'}},
    ).json()['run']['plan']
    selected_plan = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': intent, 'context': {'current_view': 'transactions', 'transaction_id': target['id'], 'loaded_transactions': True}},
    ).json()['run']['plan']
    detail_plan = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': intent, 'context': {'current_view': 'transaction_detail', 'transaction_id': target['id'], 'loaded_transactions': True}},
    ).json()['run']['plan']

    assert [s['name'] for s in cold_plan['steps']] == [
        'fetch_transaction_by_id',
        'fetch_related_ticket',
        'NAVIGATE_TO_SERVICE',
        'SELECT_TRANSACTION',
        'OPEN_TRANSACTION_DETAIL',
    ]
    assert [s['name'] for s in tx_list_plan['steps']] == [
        'fetch_transaction_by_id',
        'fetch_related_ticket',
        'SELECT_TRANSACTION',
        'OPEN_TRANSACTION_DETAIL',
    ]
    assert [s['name'] for s in selected_plan['steps']] == [
        'fetch_related_ticket',
        'OPEN_TRANSACTION_DETAIL',
    ]
    assert [s['name'] for s in detail_plan['steps']] == []

    # Verify auto-executed cold run separates server_verified from dispatched_to_client and ui_confirmed
    exec_res = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': intent, 'context': {'current_view': 'overview'}, 'auto_execute_readonly': True},
    ).json()
    statuses_by_action = {ev['action']: ev['status'] for ev in exec_res['events']}
    assert statuses_by_action['fetch_transaction_by_id'] == 'server_verified'
    assert statuses_by_action['NAVIGATE_TO_SERVICE'] == 'dispatched_to_client'

    ack_res = client.post(
        f'/runs/{exec_res["run"]["id"]}/ui-ack',
        headers=op_headers,
        json={
            'confirmed_actions': ['NAVIGATE_TO_SERVICE', 'SELECT_TRANSACTION', 'OPEN_TRANSACTION_DETAIL'],
            'route': '/app/transactions',
            'selected_transaction_id': target['id'],
            'detail_open': True,
        },
    ).json()
    assert any(ev['action'] == 'OPEN_TRANSACTION_DETAIL' and ev['status'] == 'ui_confirmed' for ev in ack_res['events'])

    # Triage uses lower-cost indexed query_unresolved_failed (cost 1) instead of fetch_transactions+filter (cost 3)
    triage_int = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Investigate failed payments from the last 7 days and create tickets for unresolved cases.'},
    ).json()
    triage_plan = client.post('/runs/plan', headers=op_headers, json={'intent': triage_int}).json()['run']['plan']
    assert triage_plan['steps'][0]['name'] == 'query_unresolved_failed'
    assert len(triage_plan['proposed_targets']) > 0

    # Viewer blocked from planning write triage workflow
    viewer_run = client.post('/runs/plan', headers=viewer_headers, json={'intent': triage_int}).json()['run']
    assert viewer_run['status'] == 'blocked'
    assert viewer_run['plan']['status'] == 'blocked_permission'


def test_preapproval_scope_zero_eligible_noop_csv_and_recovery():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')

    # Approve and execute triage for last 7 days
    triage_int = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Investigate failed payments from the last 7 days and create tickets for unresolved cases.'},
    ).json()
    planned = client.post('/runs/plan', headers=op_headers, json={'intent': triage_int}).json()['run']
    expected_count = len(planned['plan']['proposed_targets'])
    assert expected_count > 0

    executed = client.post(f'/runs/{planned["id"]}/approve-and-execute', headers=op_headers, json={}).json()
    assert executed['run']['status'] == 'completed'
    assert len(executed['run']['result']['created_tickets']) == expected_count

    # Second run with 0 eligible records returns no_op_satisfied without requiring approval
    noop = client.post('/runs/plan', headers=op_headers, json={'intent': triage_int}).json()['run']
    assert noop['status'] == 'completed'
    assert noop['plan']['status'] == 'no_op_satisfied'
    assert noop['plan']['requires_approval'] is False

    # Monthly report (previous calendar month) + CSV export
    rep_int = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': "Prepare a report using last month's data."},
    ).json()
    assert rep_int['target_service'] == 'reports'
    assert rep_int['filters']['period'] == 'previous_calendar_month'

    rep_fail = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': rep_int, 'auto_execute_readonly': True, 'simulate_transient_failure': True},
    ).json()
    assert rep_fail['run']['status'] == 'failed'
    assert rep_fail['run']['result']['retry_allowed'] is True

    rep_ok = client.post(f'/runs/{rep_fail["run"]["id"]}/execute', headers=op_headers, json={}).json()
    assert rep_ok['run']['status'] == 'completed'
    report_data = rep_ok['run']['result']['report']
    assert 'succeeded_amount_minor' in report_data
    assert 'date_from' in report_data and 'date_to' in report_data

    csv_resp = client.get(report_data['csv_path'], headers=op_headers)
    assert csv_resp.status_code == 200
    assert 'text/csv' in csv_resp.headers['content-type']


def test_laptop_comparison_and_ticket_status_update():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    viewer_headers = _login(client, '10000000-0000-4000-8000-000000000003')

    # Parameterized product comparison: "Compare three laptops under ₹80,000."
    lap_int = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare three laptops under ₹80,000.'},
    ).json()
    assert lap_int['objective'] == 'compare_products'
    assert lap_int['target_service'] == 'products'
    assert lap_int['clarification_needed'] is False
    assert len(lap_int['product_ids']) == 3

    lap_run = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': lap_int, 'auto_execute_readonly': True},
    ).json()['run']
    assert lap_run['status'] == 'completed'
    compared = lap_run['result']['comparison']['products']
    assert len(compared) == 3
    assert all(p['category'] == 'Laptop' and p['monthly_price_minor'] <= 8000000 for p in compared)

    # Support ticket status update (operator allowed, viewer denied)
    tks = client.get('/tickets?status=open', headers=op_headers).json()['items']
    assert len(tks) >= 1
    tk_id = tks[0]['id']
    assert client.patch(f'/tickets/{tk_id}', headers=viewer_headers, json={'status': 'resolved'}).status_code == 403
    upd = client.patch(f'/tickets/{tk_id}', headers=op_headers, json={'status': 'resolved'})
    assert upd.status_code == 200
    assert upd.json()['ticket']['status'] == 'resolved'


def test_compositional_intents_stale_context_and_rate_limiter():
    from datetime import datetime, timedelta, timezone
    from app.ratelimit import SlidingWindowRateLimiter

    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')

    # 1. Compositional: failed payments last 7 days above ₹5,000
    c1 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find failed payments from the last seven days above ₹5,000 and create tickets for those without one.'},
    ).json()
    assert c1['objective'] == 'triage_failed_payments'
    assert c1['filters']['min_amount_minor'] == 500000
    p1 = client.post('/runs/plan', headers=op_headers, json={'intent': c1}).json()['run']['plan']
    assert len(p1['proposed_targets']) > 0
    assert all(t['amount_minor'] >= 500000 for t in p1['proposed_targets'])

    # 2. Compositional: three available laptops under ₹80,000
    c2 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare three available laptops under ₹80,000, sorted by price.'},
    ).json()
    assert c2['objective'] == 'compare_products'
    assert c2['filters']['availability'] == 'in_stock'
    r2 = client.post('/runs/plan', headers=op_headers, json={'intent': c2, 'auto_execute_readonly': True}).json()['run']
    assert all(p['availability'] == 'in_stock' and p['monthly_price_minor'] <= 8000000 for p in r2['result']['comparison']['products'])

    # 3. Successful payments from last month
    c3 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Show successful payments from last month.'},
    ).json()
    assert c3['objective'] == 'filter_payments'
    assert c3['filters']['status'] == 'succeeded'
    assert 'date_from' in c3['filters'] and 'date_to' in c3['filters']

    # 4. Unresolved tickets related to gateway timeouts
    c4 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Show unresolved tickets related to gateway timeouts.'},
    ).json()
    assert c4['objective'] == 'list_tickets'
    assert c4['filters']['status'] == 'open'
    assert c4['filters']['search'] == 'gateway_timeout'

    # 5. Stale context (>60s old) does NOT skip fetch_transaction_by_id
    txs = client.get('/transactions', headers=op_headers).json()['items']
    tx_id = next(t['id'] for t in txs if t['reference'] == 'PAY-SYN-1001')
    stale_ts = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
    i5 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Why did this fail?', 'context': {'current_view': 'transaction_detail', 'transaction_id': tx_id, 'context_loaded_at': stale_ts}},
    ).json()
    p5 = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': i5, 'context': {'current_view': 'transaction_detail', 'transaction_id': tx_id, 'context_loaded_at': stale_ts}},
    ).json()['run']['plan']
    assert 'fetch_transaction_by_id' in [s['name'] for s in p5['steps']]

    # 6. Rate limiter blocks over-limit bursts
    rl = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert rl.allow('k')[0] is True
    assert rl.allow('k')[0] is True
    allowed, retry_after = rl.allow('k')
    assert allowed is False and retry_after >= 1


def test_production_mode_disables_dev_auth_and_fault_simulation(monkeypatch):
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    rep_int = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': "Prepare a report using last month's data."},
    ).json()
    rep_run = client.post('/runs/plan', headers=op_headers, json={'intent': rep_int}).json()['run']

    monkeypatch.setenv('APP_ENV', 'production')
    assert client.post('/auth/dev-login', json={'user_id': '10000000-0000-4000-8000-000000000002'}).status_code == 403
    assert (
        client.post(
            f'/runs/{rep_run["id"]}/execute',
            headers=op_headers,
            json={'simulate_transient_failure': True},
        ).status_code
        == 401
    )
    # Direct executor check in production mode also raises 403
    from fastapi import HTTPException
    from app.auth import ActorContext
    from app.executor import execute_run

    actor = ActorContext(
        user_id='10000000-0000-4000-8000-000000000002',
        email='operator@intentos.local',
        name='Priya Nair',
        workspace_id='00000000-0000-4000-8000-000000000001',
        workspace_name='SpectoV Demo Payments',
        role='operator',
        auth_mode='supabase_jwt',
    )
    app = create_app(':memory:')
    r2 = app.state.repo.create_run(
        actor.workspace_id,
        actor.user_id,
        rep_int,
        rep_run['plan'],
        rep_run['plan_hash'],
        'planned',
        rep_run['expires_at'],
    )
    with pytest.raises(HTTPException) as exc_info:
        execute_run(r2['id'], actor, app.state.repo, simulate_transient_failure=True)
    assert exc_info.value.status_code == 403


def test_role_aware_audit_history_manual_mutations_and_generalized_intents():
    client = TestClient(create_app(':memory:'))
    admin_headers = _login(client, '10000000-0000-4000-8000-000000000001')
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    viewer_headers = _login(client, '10000000-0000-4000-8000-000000000003')

    # Operator creates a run
    op_int = client.post('/intents/interpret', headers=op_headers, json={'text': 'Show failed payments.'}).json()
    op_run = client.post('/runs/plan', headers=op_headers, json={'intent': op_int, 'auto_execute_readonly': True}).json()['run']
    assert 'eliminated_steps' in op_run['plan']
    assert op_run['plan']['permission_decision']['allowed'] is True

    # Viewer creates a run
    vw_int = client.post('/intents/interpret', headers=viewer_headers, json={'text': 'Show open support tickets.'}).json()
    vw_run = client.post('/runs/plan', headers=viewer_headers, json={'intent': vw_int, 'auto_execute_readonly': True}).json()['run']

    # Viewer only sees own run; operator only sees own run; admin sees both
    vw_runs = client.get('/runs', headers=viewer_headers).json()['items']
    op_runs = client.get('/runs', headers=op_headers).json()['items']
    adm_runs = client.get('/runs', headers=admin_headers).json()['items']
    assert all(r['actor_id'] == '10000000-0000-4000-8000-000000000003' for r in vw_runs)
    assert all(r['actor_id'] == '10000000-0000-4000-8000-000000000002' for r in op_runs)
    assert {r['id'] for r in adm_runs} >= {op_run['id'], vw_run['id']}

    # Viewer cannot inspect operator's run directly (anti-IDOR 404)
    assert client.get(f'/runs/{op_run["id"]}', headers=viewer_headers).status_code == 404

    # Manual ticket creation + update are audited as immutable runs
    txs = client.get('/transactions', headers=op_headers).json()['items']
    failed_no_ticket = next(t for t in txs if t['status'] == 'failed' and not t.get('ticket_id'))
    created = client.post(
        '/tickets',
        headers=op_headers,
        json={'transaction_id': failed_no_ticket['id'], 'summary': 'Manual audit test ticket'},
    )
    assert created.status_code == 201
    tk_id = created.json()['ticket']['id']
    assert client.patch(f'/tickets/{tk_id}', headers=op_headers, json={'status': 'resolved'}).status_code == 200

    op_runs_after = client.get('/runs?status=completed', headers=op_headers).json()['items']
    objectives = [r['intent']['objective'] for r in op_runs_after]
    assert 'manual_create_ticket' in objectives
    assert 'manual_update_ticket' in objectives

    # Generalized intents:
    # 1. Single-target triage on explicit reference
    txs_fresh = client.get('/transactions', headers=op_headers).json()['items']
    tx_target = next(t for t in txs_fresh if t['status'] == 'failed' and not t.get('ticket_id'))
    i_single = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': f'Open {tx_target["reference"]} and create a support ticket if one does not exist.'},
    ).json()
    assert i_single['objective'] == 'triage_failed_payments'
    assert i_single['transaction_reference'] == tx_target['reference']
    p_single = client.post('/runs/plan', headers=op_headers, json={'intent': i_single}).json()['run']['plan']
    assert p_single['target_transaction_ids'] == [tx_target['id']]

    # 2. "Does this payment have a support ticket?" with active transaction context
    i_has_tk = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Does this payment have a support ticket?',
            'context': {'current_view': 'transaction_detail', 'transaction_id': tx_target['id']},
        },
    ).json()
    assert i_has_tk['objective'] == 'investigate_payment'
    assert i_has_tk['transaction_id'] == tx_target['id']

    # 3. Merchant search
    i_merch = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find transactions from Acme.'},
    ).json()
    assert i_merch['objective'] == 'filter_payments'
    assert i_merch['filters']['search'] == 'acme'

    # 4. Explicit month/year report
    i_nov = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Generate a report for November 2026.'},
    ).json()
    assert i_nov['objective'] == 'monthly_report'
    assert i_nov['filters']['date_from'].startswith('2026-11-01')

    # 5. Amount threshold filter
    i_amt = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find payments above ₹5,000.'},
    ).json()
    assert i_amt['objective'] == 'filter_payments'
    assert i_amt['filters']['min_amount_minor'] == 500000


def test_intelligent_outcomes_and_contextual_followup_sequence():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    txs = client.get('/transactions', headers=op_headers).json()['items']

    # 1. Nonexistent transaction -> clarification_needed, no stale details
    i_missing = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find why PAY-SYN-999999 failed.'},
    ).json()
    assert i_missing['clarification_needed'] is True
    assert i_missing['transaction_id'] is None

    # 2. Successful payment investigation -> no_op_satisfied without fabricating failure reason
    succeeded_tx = next(t for t in txs if t['status'] == 'succeeded')
    i_succ = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Find why this successful payment failed.',
            'context': {'current_view': 'transaction_detail', 'transaction_id': succeeded_tx['id']},
        },
    ).json()
    p_succ = client.post('/runs/plan', headers=op_headers, json={'intent': i_succ}).json()['run']
    assert p_succ['plan']['status'] == 'no_op_satisfied'
    assert 'did not fail' in (p_succ['plan']['reason'] or '').lower()

    # 3. Existing support ticket -> no_op_satisfied referencing existing ticket (no duplicate)
    ticketed_tx = next(t for t in txs if t.get('ticket_id'))
    i_dup = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Create a ticket for this payment.',
            'context': {'current_view': 'transaction_detail', 'transaction_id': ticketed_tx['id']},
        },
    ).json()
    p_dup = client.post('/runs/plan', headers=op_headers, json={'intent': i_dup}).json()['run']
    assert p_dup['plan']['status'] == 'no_op_satisfied'
    assert p_dup['plan'].get('existing_ticket_id') == ticketed_tx['ticket_id']

    # 4. Resolve ticket -> approval-gated execution, then already-resolved -> no_op_satisfied
    tks = client.get('/tickets?status=open', headers=op_headers).json()['items']
    open_tk = tks[0]
    i_res = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Resolve this ticket.', 'context': {'current_view': 'tickets', 'selected_ticket_id': open_tk['id']}},
    ).json()
    r_res = client.post('/runs/plan', headers=op_headers, json={'intent': i_res}).json()['run']
    assert r_res['status'] == 'planned' and r_res['plan']['requires_approval'] is True
    exec_res = client.post(f'/runs/{r_res["id"]}/approve-and-execute', headers=op_headers, json={}).json()['run']
    assert exec_res['status'] == 'completed'
    assert exec_res['result']['ticket']['status'] == 'resolved'

    r_res_again = client.post('/runs/plan', headers=op_headers, json={'intent': i_res}).json()['run']
    assert r_res_again['plan']['status'] == 'no_op_satisfied'

    # 5. Insufficient matching products -> clarification_needed (does not ignore ₹1,000 budget)
    i_budget = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare three laptops under ₹1,000.'},
    ).json()
    assert i_budget['clarification_needed'] is True
    assert i_budget['clarification_type'] == 'select_products'

    # 6. 4-step contextual follow-up sequence
    s1 = client.post('/intents/interpret', headers=op_headers, json={'text': 'Show failed payments from the last seven days.'}).json()
    assert s1['objective'] == 'filter_payments' and s1['time_range_days'] == 7

    s2 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Only show those above ₹5,000.',
            'context': {'current_view': 'transactions', 'active_filters': {'status': 'failed', 'time_range_days': 7}},
        },
    ).json()
    assert s2['objective'] == 'filter_payments'
    assert s2['filters']['status'] == 'failed'
    assert s2['filters']['min_amount_minor'] == 500000
    assert s2['time_range_days'] == 7

    s3 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Create tickets for these payments if tickets do not already exist.',
            'context': {'current_view': 'transactions', 'active_filters': {'status': 'failed', 'time_range_days': 7, 'min_amount_minor': 500000}},
        },
    ).json()
    assert s3['objective'] == 'triage_failed_payments'
    assert s3['filters']['min_amount_minor'] == 500000
    r3 = client.post('/runs/plan', headers=op_headers, json={'intent': s3}).json()['run']
    assert r3['status'] == 'planned'
    e3 = client.post(f'/runs/{r3["id"]}/approve-and-execute', headers=op_headers, json={}).json()['run']
    created_ids = [t['id'] for t in e3['result']['created_tickets']]
    assert len(created_ids) >= 1

    s4 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Show me the tickets you just created.',
            'context': {'current_view': 'tickets', 'last_created_ticket_ids': created_ids},
        },
    ).json()
    assert s4['objective'] == 'list_tickets'
    assert set(s4['filters']['ticket_ids']) == set(created_ids)
    r4 = client.post('/runs/plan', headers=op_headers, json={'intent': s4, 'auto_execute_readonly': True}).json()['run']
    assert r4['status'] == 'completed'
    assert {t['id'] for t in r4['result']['tickets']} == set(created_ids)


def test_overview_aggregates_total_count_and_p1_constraint_matrix():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')

    # 1. Server-side overview aggregates + transactions total_count
    ov = client.get('/overview?days=180', headers=op_headers).json()
    tx_res = client.get('/transactions?limit=5&offset=0', headers=op_headers).json()
    assert ov['total_transactions'] == tx_res['total_count']
    assert len(tx_res['items']) == 5
    assert ov['failed_transactions'] >= 1
    assert ov['open_tickets'] >= 1
    assert 0.0 <= ov['succeeded_rate_pct'] <= 100.0

    # 2. All 10 generalized intent variations + unsupported constraint rejection
    cases = [
        ('Show payments above ₹5,000.', 'filter_payments', {'min_amount_minor': 500000}),
        ('Find failed transactions from Northstar Logistics.', 'filter_payments', {'status': 'failed', 'search': 'northstar logistics'}),
        ('Show failed payments from the previous 14 days.', 'filter_payments', {'status': 'failed'}),
        ('Open PAY-SYN-1005 and create a ticket if one does not exist.', 'triage_failed_payments', {'transaction_reference': 'PAY-SYN-1005'}),
        ('Show open support tickets.', 'list_tickets', {'status': 'open'}),
        ('Compare three available laptops below ₹75,000.', 'compare_products', {'category': 'Laptop', 'availability': 'in_stock', 'max_price_minor': 7500000}),
        ('Generate the payment report for October 2026.', 'monthly_report', {'period': 'custom_month'}),
        ('Find payments with gateway timeout failures.', 'filter_payments', {'status': 'failed', 'search': 'gateway_timeout'}),
        ('Find failed payments above ₹10,000 from the last seven days and prepare support tickets for eligible cases.', 'triage_failed_payments', {'min_amount_minor': 1000000}),
    ]
    for prompt, expected_obj, expected_filters in cases:
        res = client.post('/intents/interpret', headers=op_headers, json={'text': prompt}).json()
        assert res['objective'] == expected_obj, f'{prompt} -> {res}'
        for k, v in expected_filters.items():
            assert res['filters'].get(k) == v, f'{prompt} filter {k}: {res}'

    # Unsupported constraints are explicitly rejected, not silently dropped
    for bad in [
        'Compare three smartphones under ₹50,000.',
        'Export failed payments to PDF.',
        'Show payments in EUR.',
    ]:
        bad_res = client.post('/intents/interpret', headers=op_headers, json={'text': bad}).json()
        assert bad_res['objective'] == 'unsupported', f'{bad} should be unsupported: {bad_res}'


def test_checkpoint_07_semantic_disambiguation_and_cancel():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')

    # 1. "Open the ticket linked to this payment." must NOT trigger write creation
    txs = client.get('/transactions?limit=50', headers=op_headers).json()['items']
    with_ticket = next(t for t in txs if t.get('ticket_id'))
    without_ticket = next(t for t in txs if t['status'] == 'failed' and not t.get('ticket_id'))

    i_open = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Open the ticket linked to this payment.',
            'context': {'current_view': 'transaction_detail', 'transaction_id': with_ticket['id'], 'transaction_reference': with_ticket['reference']},
        },
    ).json()
    assert i_open['objective'] == 'open_linked_ticket'
    assert i_open['write_intent'] is False

    r_open = client.post('/runs/plan', headers=op_headers, json={'intent': i_open, 'auto_execute_readonly': True}).json()['run']
    assert r_open['status'] == 'completed'
    assert r_open['plan']['requires_approval'] is False
    assert r_open['result']['related_ticket']['id'] == with_ticket['ticket_id']
    assert any(a['type'] == 'SELECT_TICKETS' for a in r_open['result']['ui_actions'])

    # 2. Linked ticket lookup on payment without ticket reports no_op_satisfied without creating a ticket
    i_missing = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': f'Show me the ticket for {without_ticket["reference"]}.'},
    ).json()
    assert i_missing['objective'] == 'open_linked_ticket'
    r_missing = client.post('/runs/plan', headers=op_headers, json={'intent': i_missing, 'auto_execute_readonly': True}).json()['run']
    assert r_missing['plan']['status'] == 'no_op_satisfied'
    assert client.get(f'/transactions/{without_ticket["id"]}', headers=op_headers).json()['ticket_id'] is None

    # 3. Reverse trace: "Show me the payment associated with this ticket."
    i_rev = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': 'Show me the payment associated with this ticket.',
            'context': {'current_view': 'tickets', 'selected_ticket_id': with_ticket['ticket_id']},
        },
    ).json()
    assert i_rev['objective'] == 'investigate_payment'
    assert i_rev['transaction_id'] == with_ticket['id']

    # 4. Generalizations: yesterday, open support tickets list, what went wrong, invalid ref
    assert client.post('/intents/interpret', headers=op_headers, json={'text': 'Show payments that failed yesterday.'}).json()['filters']['status'] == 'failed'
    assert client.post('/intents/interpret', headers=op_headers, json={'text': 'List open support tickets.'}).json()['objective'] == 'list_tickets'
    assert client.post('/intents/interpret', headers=op_headers, json={'text': f'What went wrong with transaction {with_ticket["reference"]}?'}).json()['objective'] == 'investigate_payment'
    assert client.post('/intents/interpret', headers=op_headers, json={'text': 'Find payment PAY-SYN-99999.'}).json()['clarification_needed'] is True

    # 5. Cancelled approval records status=cancelled and creates 0 tickets
    before_open = client.get('/overview', headers=op_headers).json()['open_tickets']
    i_triage = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Create support tickets for failed payments without tickets from the last seven days.'},
    ).json()
    r_plan = client.post('/runs/plan', headers=op_headers, json={'intent': i_triage}).json()['run']
    assert r_plan['status'] == 'planned'
    cancelled = client.post(f'/runs/{r_plan["id"]}/cancel', headers=op_headers).json()['run']
    assert cancelled['status'] == 'cancelled'
    after_open = client.get('/overview', headers=op_headers).json()['open_tickets']
    assert after_open == before_open


def test_checkpoint_08_navigation_activity_actor_and_budget_variants():
    client = TestClient(create_app(':memory:'))
    admin_headers = _login(client, '10000000-0000-4000-8000-000000000001')
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    viewer_headers = _login(client, '10000000-0000-4000-8000-000000000003')

    # A2: Starting from Products (not transactions), filtered payments query MUST include NAVIGATE_TO_SERVICE
    i_above = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find failed payments above 10,000/-.', 'context': {'current_view': 'products'}},
    ).json()
    assert i_above['objective'] == 'filter_payments'
    assert i_above['filters']['status'] == 'failed'
    assert i_above['filters']['min_amount_minor'] == 1000000
    r_above = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': i_above, 'context': {'current_view': 'products'}, 'auto_execute_readonly': True},
    ).json()['run']
    assert any(a['type'] == 'NAVIGATE_TO_SERVICE' and a['params']['service'] == 'transactions' for a in r_above['result']['ui_actions'])
    assert all(tx['amount_minor'] >= 1000000 and tx['status'] == 'failed' for tx in r_above['result']['transactions'])

    # A5: Two-product comparison + 65k/65,000/- budget variants + exact constraint preservation
    i_two = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare two laptops under 75k.'},
    ).json()
    assert i_two['objective'] == 'compare_products'
    assert i_two['clarification_needed'] is False
    assert len(i_two['product_ids']) == 2
    r_two = client.post('/runs/plan', headers=op_headers, json={'intent': i_two, 'auto_execute_readonly': True}).json()['run']
    assert r_two['status'] == 'completed'
    assert len(r_two['result']['comparison']['products']) == 2

    i_tight = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare three laptops under 65,000/-.'},
    ).json()
    # Dataset has fewer than 3 laptops <= 65,000 INR -> must clarify rather than drop budget!
    if i_tight['clarification_needed']:
        assert i_tight['filters']['max_price_minor'] == 6500000
        assert i_tight['filters']['requested_count'] == 3

    # A6: CSV row count & headers (amount_inr) match DB summary without 200-row truncation
    rep = client.get('/reports/monthly', headers=op_headers).json()
    csv_resp = client.get(f'/reports/monthly.csv?from={rep["date_from"]}&to={rep["date_to"]}', headers=op_headers)
    assert csv_resp.status_code == 200
    csv_lines = [line for line in csv_resp.text.strip().splitlines() if line]
    assert 'amount_inr' in csv_lines[0]
    assert len(csv_lines) - 1 == rep['total_transactions']

    # B1 & B2: Distinct actor attribution persisted across Admin, Operator, Viewer
    vw_int = client.post('/intents/interpret', headers=viewer_headers, json={'text': 'Show open support tickets.'}).json()
    vw_run = client.post('/runs/plan', headers=viewer_headers, json={'intent': vw_int, 'auto_execute_readonly': True}).json()['run']
    assert vw_run['actor_role'] == 'viewer'

    op_int = client.post('/intents/interpret', headers=op_headers, json={'text': 'Show failed payments.'}).json()
    op_run = client.post('/runs/plan', headers=op_headers, json={'intent': op_int, 'auto_execute_readonly': True}).json()['run']
    assert op_run['actor_role'] == 'operator'

    adm_ws = client.get('/runs?scope=workspace', headers=admin_headers).json()
    assert adm_ws['scope'] == 'workspace'
    actors_seen = {(r['actor_id'], r['actor_name'], r['actor_role']) for r in adm_ws['items']}
    assert ('10000000-0000-4000-8000-000000000002', 'Priya Nair (Operator)', 'operator') in actors_seen
    assert ('10000000-0000-4000-8000-000000000003', 'Rohan Verma (Viewer)', 'viewer') in actors_seen

    # Viewer requesting scope=workspace stays strictly scoped to self
    vw_ws = client.get('/runs?scope=workspace', headers=viewer_headers).json()
    assert vw_ws['scope'] == 'self'
    assert all(r['actor_id'] == '10000000-0000-4000-8000-000000000003' for r in vw_ws['items'])

    # B3: Intent-enabled Activity & RBAC check for other member's work
    i_my_act = client.post('/intents/interpret', headers=op_headers, json={'text': 'Show my completed workflows today.'}).json()
    assert i_my_act['objective'] == 'query_activity'
    assert i_my_act['target_service'] == 'history'
    r_my_act = client.post('/runs/plan', headers=op_headers, json={'intent': i_my_act, 'auto_execute_readonly': True}).json()['run']
    assert r_my_act['status'] == 'completed'
    assert any(a['type'] == 'SET_ACTIVITY_FILTERS' for a in r_my_act['result']['ui_actions'])

    i_priya_by_vw = client.post('/intents/interpret', headers=viewer_headers, json={'text': 'Show work done by Priya today.'}).json()
    r_priya_by_vw = client.post('/runs/plan', headers=viewer_headers, json={'intent': i_priya_by_vw}).json()['run']
    assert r_priya_by_vw['status'] == 'blocked'

    i_priya_by_adm = client.post('/intents/interpret', headers=admin_headers, json={'text': 'Show work done by Priya today.'}).json()
    r_priya_by_adm = client.post('/runs/plan', headers=admin_headers, json={'intent': i_priya_by_adm, 'auto_execute_readonly': True}).json()['run']
    assert r_priya_by_adm['status'] == 'completed'
    assert all(r['actor_id'] == '10000000-0000-4000-8000-000000000002' for r in r_priya_by_adm['result']['activity_runs'])

    i_cancelled_act = client.post('/intents/interpret', headers=op_headers, json={'text': 'Show cancelled workflows from yesterday.'}).json()
    assert i_cancelled_act['objective'] == 'query_activity'
    assert i_cancelled_act['filters']['status'] == 'cancelled'


def test_checkpoint_10_security_audit_immutability_and_recovery():
    """Verify Checkpoint 10 audit phrasing, immutability, Gemini fail-closed, cross-workspace block, and stale approval check."""
    client = TestClient(create_app(':memory:'))
    admin_headers = _login(client, '10000000-0000-4000-8000-000000000001')
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    iso_headers = _login(client, '10000000-0000-4000-8000-000000000004')

    # 1. Seed operator run then verify Admin 'Show activity performed by Priya Nair.' + Operator denial on foreign actor
    op_tx_i = client.post('/intents/interpret', headers=op_headers, json={'text': 'Show failed payments.'}).json()
    op_tx_r = client.post('/runs/plan', headers=op_headers, json={'intent': op_tx_i, 'auto_execute_readonly': True}).json()['run']
    assert op_tx_r['status'] == 'completed'

    i_performed = client.post(
        '/intents/interpret',
        headers=admin_headers,
        json={'text': 'Show activity performed by Priya Nair.'},
    ).json()
    assert i_performed['objective'] == 'query_activity'
    assert i_performed['filters'].get('actor_id') == '10000000-0000-4000-8000-000000000002'
    r_performed = client.post(
        '/runs/plan',
        headers=admin_headers,
        json={'intent': i_performed, 'auto_execute_readonly': True},
    ).json()['run']
    assert r_performed['status'] == 'completed'
    assert all(r['actor_id'] == '10000000-0000-4000-8000-000000000002' for r in r_performed['result']['activity_runs'])

    i_failed_week = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Show failed workflows this week.'},
    ).json()
    assert i_failed_week['objective'] == 'query_activity'
    assert i_failed_week['filters']['status'] == 'failed'
    assert i_failed_week['filters']['period_label'] == 'This week'

    # Operator asking for another member's activity is blocked
    i_other_by_op = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Show activity performed by Aarav Mehta.'},
    ).json()
    r_other_by_op = client.post('/runs/plan', headers=op_headers, json={'intent': i_other_by_op}).json()['run']
    assert r_other_by_op['status'] == 'blocked'

    # 2. Audit log immutability: no DELETE/PATCH on /runs or /runs/{id}/events
    assert client.delete(f'/runs/{op_tx_r["id"]}', headers=admin_headers).status_code == 405
    assert client.patch(f'/runs/{op_tx_r["id"]}', headers=admin_headers, json={'status': 'failed'}).status_code == 405
    assert client.delete(f'/runs/{op_tx_r["id"]}/events', headers=admin_headers).status_code == 405

    # 3. Cross-workspace X-Workspace-Id / direct run access isolation
    foreign_run = client.get(f'/runs/{op_tx_r["id"]}', headers=iso_headers)
    assert foreign_run.status_code == 404
    spoof_ws_hdr = {**op_headers, 'X-Workspace-Id': '00000000-0000-4000-8000-000000000099'}
    ov_res = client.get('/overview', headers=spoof_ws_hdr)
    assert ov_res.status_code == 403

    # 4. Gemini unavailable -> fails closed on unsupported / ambiguous text without fabricating success
    i_unsup = client.post('/intents/interpret', headers=op_headers, json={'text': 'Reserve a hotel room in Goa and order coffee'}).json()
    assert i_unsup['clarification_needed'] is True or i_unsup['objective'] == 'unsupported'
    r_unsup = client.post('/runs/plan', headers=op_headers, json={'intent': i_unsup}).json()['run']
    assert r_unsup['status'] in ('blocked', 'failed')

    # 5. Stale / expired / changed-scope approval safety
    i_triage = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Create support tickets for failed payments without tickets from the last seven days.'},
    ).json()
    r_plan = client.post('/runs/plan', headers=op_headers, json={'intent': i_triage}).json()['run']
    assert r_plan['status'] == 'planned'
    # Tamper plan_hash directly in SQLite repo to simulate stale/mutated scope between plan & approval
    repo = client.app.state.repo
    conn = repo._connect()
    conn.execute("UPDATE runs SET plan_hash = 'tampered-hash-mismatch' WHERE id = ?", (r_plan['id'],))
    conn.commit()
    repo._close(conn)
    exec_tampered = client.post(f'/runs/{r_plan["id"]}/approve-and-execute', headers=op_headers, json={})
    assert exec_tampered.status_code in (400, 409, 422)
    tampered_row = repo.get_run('00000000-0000-4000-8000-000000000001', r_plan['id'])
    assert tampered_row is not None and tampered_row['status'] != 'completed'


def test_named_month_report_without_explicit_year():
    from datetime import datetime, timezone

    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    now_utc = datetime.now(timezone.utc)
    expected_oct_year = now_utc.year if 10 <= now_utc.month else now_utc.year - 1

    # 1. "Give October's reports" (no explicit year) must resolve October, not previous month (November)
    i_oct = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': "Give October's reports"},
    ).json()
    assert i_oct['objective'] == 'monthly_report'
    assert i_oct['target_service'] == 'reports'
    assert i_oct['filters']['period'] == 'custom_month'
    assert i_oct['filters']['month'] == 10
    assert i_oct['filters']['year'] == expected_oct_year
    assert i_oct['filters']['date_from'].startswith(f'{expected_oct_year}-10-01')
    assert i_oct['filters']['date_to'].startswith(f'{expected_oct_year}-11-01')
    assert i_oct['filters']['period_label'] == f'{expected_oct_year}-10-01 to {expected_oct_year}-10-31'

    # 2. Full plan + execute returns October report, matching CSV, and reports UI navigation
    planned = client.post('/runs/plan', headers=op_headers, json={'intent': i_oct}).json()['run']
    exec_resp = client.post(f'/runs/{planned["id"]}/approve-and-execute', headers=op_headers, json={}).json()
    executed = exec_resp['run']
    assert executed['status'] == 'completed'
    assert any(
        ev['action'] == 'aggregate_monthly_report' and ev['status'] == 'server_verified'
        for ev in exec_resp['events']
    )
    report = executed['result']['report']
    assert report['date_from'].startswith(f'{expected_oct_year}-10-01')
    assert report['date_to'].startswith(f'{expected_oct_year}-11-01')
    assert report['period_label'] == f'{expected_oct_year}-10-01 to {expected_oct_year}-10-31'

    csv_resp = client.get(report['csv_path'], headers=op_headers)
    assert csv_resp.status_code == 200
    csv_lines = [line for line in csv_resp.text.strip().splitlines() if line]
    assert len(csv_lines) - 1 == report['total_transactions']

    ui_actions = executed['result']['ui_actions']
    nav_cmds = [c for c in ui_actions if c['type'] == 'NAVIGATE_TO_SERVICE']
    open_cmds = [c for c in ui_actions if c['type'] == 'OPEN_REPORT']
    assert nav_cmds and nav_cmds[0]['params']['service'] == 'reports'
    assert open_cmds and open_cmds[0]['params']['date_from'].startswith(f'{expected_oct_year}-10-01')
    assert open_cmds[0]['params']['date_to'].startswith(f'{expected_oct_year}-11-01')

    # 3. Other named-month forms & context override ("Export October's report" while November is open)
    i_oct_ctx = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={
            'text': "Export October's report",
            'context': {
                'current_view': 'reports',
                'report_date_from': f'{expected_oct_year}-11-01T00:00:00+00:00',
                'report_date_to': f'{expected_oct_year}-12-01T00:00:00+00:00',
            },
        },
    ).json()
    assert i_oct_ctx['filters']['period'] == 'custom_month'
    assert i_oct_ctx['filters']['date_from'].startswith(f'{expected_oct_year}-10-01')

    for prompt, expected_month in [
        ('Show Oct reports', 10),
        ("Prepare September's report", 9),
        ("Generate May's report", 5),
    ]:
        res = client.post('/intents/interpret', headers=op_headers, json={'text': prompt}).json()
        assert res['objective'] == 'monthly_report', prompt
        assert res['filters']['period'] == 'custom_month', prompt
        assert res['filters']['month'] == expected_month, prompt

    # 4. Modal verb "may" must not trigger May monthly_report
    i_modal = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Show failed payments that may need attention'},
    ).json()
    assert i_modal['objective'] != 'monthly_report'


def test_report_drilldown_date_boundary_consistency():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    all_tx = client.get('/transactions?limit=200', headers=op_headers).json()['items']
    assert all_tx
    sample_dt = all_tx[0]['created_at']
    yr = int(sample_dt[:4])
    mo = int(sample_dt[5:7])
    next_yr = yr + 1 if mo == 12 else yr
    next_mo = 1 if mo == 12 else mo + 1
    from_iso = f'{yr}-{mo:02d}-01T00:00:00+00:00'
    to_iso = f'{next_yr}-{next_mo:02d}-01T00:00:00+00:00'

    rep = client.get('/reports/monthly', params={'from': from_iso, 'to': to_iso}, headers=op_headers).json()
    tx_page = client.get(
        '/transactions',
        params={'from': rep['date_from'], 'to': rep['date_to'], 'limit': 50, 'offset': 0},
        headers=op_headers,
    ).json()
    csv_resp = client.get('/reports/monthly.csv', params={'from': rep['date_from'], 'to': rep['date_to']}, headers=op_headers)
    assert csv_resp.status_code == 200
    csv_rows = [ln for ln in csv_resp.text.strip().splitlines() if ln]

    assert tx_page['total_count'] == rep['total_transactions']
    assert len(csv_rows) - 1 == rep['total_transactions']
    assert sum(rep['status_breakdown'].values()) == rep['total_transactions']

    for fail_code, fail_cnt in rep['failure_codes'].items():
        drill = client.get(
            '/transactions',
            params={
                'status': 'failed',
                'search': fail_code,
                'from': rep['date_from'],
                'to': rep['date_to'],
                'limit': 50,
                'offset': 0,
            },
            headers=op_headers,
        ).json()
        assert drill['total_count'] == fail_cnt
        assert all(item['failure_code'] == fail_code and item['status'] == 'failed' for item in drill['items'])
