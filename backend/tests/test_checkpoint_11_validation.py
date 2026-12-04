"""Checkpoint 11 release validation tests: context-aware planning matrix & auth/RBAC boundaries."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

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
    assert resp.status_code == 200, resp.text
    token = resp.json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def test_context_aware_payment_investigation_five_scenarios_and_stale_guard():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    txs = client.get('/transactions', headers=op_headers).json()['items']
    tx_1001 = next(t for t in txs if t['reference'] == 'PAY-SYN-1001')
    other_tx = next(t for t in txs if t['reference'] != 'PAY-SYN-1001')
    fresh_ts = datetime.now(timezone.utc).isoformat()
    stale_ts = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()

    prompt = 'Find why PAY-SYN-1001 failed.'

    scenarios = [
        {
            'name': 'overview_no_selection',
            'context': {
                'current_view': 'overview',
                'transaction_id': None,
                'transaction_reference': None,
                'loaded_transactions': False,
                'context_loaded_at': fresh_ts,
            },
            'expected_steps': [
                'fetch_transaction_by_id',
                'NAVIGATE_TO_SERVICE',
                'fetch_related_ticket',
                'SELECT_TRANSACTION',
                'OPEN_TRANSACTION_DETAIL',
            ],
            'expected_cost': 5,
            'expected_skipped': set(),
        },
        {
            'name': 'payments_matching_selected',
            'context': {
                'current_view': 'transactions',
                'transaction_id': tx_1001['id'],
                'transaction_reference': tx_1001['reference'],
                'loaded_transactions': True,
                'context_loaded_at': fresh_ts,
            },
            'expected_steps': ['fetch_related_ticket', 'OPEN_TRANSACTION_DETAIL'],
            'expected_cost': 2,
            'expected_skipped': {'NAVIGATE_TO_SERVICE', 'fetch_transaction_by_id', 'SELECT_TRANSACTION'},
        },
        {
            'name': 'payments_matching_detail_open',
            'context': {
                'current_view': 'transaction_detail',
                'transaction_id': tx_1001['id'],
                'transaction_reference': tx_1001['reference'],
                'loaded_transactions': True,
                'context_loaded_at': fresh_ts,
            },
            'expected_steps': [],
            'expected_cost': 0,
            'expected_skipped': {
                'NAVIGATE_TO_SERVICE',
                'fetch_transaction_by_id',
                'fetch_related_ticket',
                'SELECT_TRANSACTION',
                'OPEN_TRANSACTION_DETAIL',
            },
        },
        {
            'name': 'payments_different_detail_open',
            'context': {
                'current_view': 'transaction_detail',
                'transaction_id': other_tx['id'],
                'transaction_reference': other_tx['reference'],
                'loaded_transactions': True,
                'context_loaded_at': fresh_ts,
            },
            'expected_steps': [
                'fetch_transaction_by_id',
                'fetch_related_ticket',
                'SELECT_TRANSACTION',
                'OPEN_TRANSACTION_DETAIL',
            ],
            'expected_cost': 4,
            'expected_skipped': {'NAVIGATE_TO_SERVICE'},
        },
        {
            'name': 'products_unrelated_stale_context',
            'context': {
                'current_view': 'products',
                'transaction_id': other_tx['id'],
                'transaction_reference': other_tx['reference'],
                'loaded_transactions': False,
                'product_ids': ['prod-stale-1', 'prod-stale-2'],
                'context_loaded_at': stale_ts,
            },
            'expected_steps': [
                'fetch_transaction_by_id',
                'NAVIGATE_TO_SERVICE',
                'fetch_related_ticket',
                'SELECT_TRANSACTION',
                'OPEN_TRANSACTION_DETAIL',
            ],
            'expected_cost': 5,
            'expected_skipped': set(),
        },
        {
            'name': 'stale_same_payment_detail_cannot_zero_step',
            'context': {
                'current_view': 'transaction_detail',
                'transaction_id': tx_1001['id'],
                'transaction_reference': tx_1001['reference'],
                'loaded_transactions': True,
                'context_loaded_at': stale_ts,
            },
            'expected_steps': [
                'fetch_transaction_by_id',
                'fetch_related_ticket',
                'SELECT_TRANSACTION',
                'OPEN_TRANSACTION_DETAIL',
            ],
            'expected_cost': 4,
            'expected_skipped': {'NAVIGATE_TO_SERVICE'},
        },
    ]

    captured_summary: list[tuple[str, int, int, list[str]]] = []
    for sc in scenarios:
        interp = client.post(
            '/intents/interpret',
            headers=op_headers,
            json={'text': prompt, 'context': sc['context']},
        )
        assert interp.status_code == 200, interp.text
        intent_body = interp.json()
        assert intent_body['objective'] == 'investigate_payment'
        assert intent_body['transaction_id'] == tx_1001['id']

        planned = client.post(
            '/runs/plan',
            headers=op_headers,
            json={'intent': intent_body, 'context': sc['context'], 'auto_execute_readonly': True},
        )
        assert planned.status_code == 200, planned.text
        run = planned.json()['run']
        plan = run['plan']
        step_names = [s['name'] for s in plan['steps']]
        skipped_names = {
            e['action']
            for e in plan.get('eliminated_steps', [])
            if 'Skipped by Dijkstra' in e.get('reason', '')
        }

        assert set(step_names) == set(sc['expected_steps']), f'{sc["name"]}: got steps {step_names}'
        assert len(step_names) == len(sc['expected_steps']), f'{sc["name"]}: count mismatch {step_names}'
        assert plan['total_cost'] == sc['expected_cost'], f'{sc["name"]}: cost {plan["total_cost"]}'
        assert sc['expected_skipped'].issubset(skipped_names), f'{sc["name"]}: skipped {skipped_names}'
        assert run['status'] == 'completed'
        assert run['result']['transaction']['reference'] == 'PAY-SYN-1001'
        captured_summary.append((sc['name'], len(step_names), plan['total_cost'], sorted(skipped_names)))

    assert len(captured_summary) == 6


def test_checkpoint_11_auth_rbac_isolation_and_actor_attribution():
    client = TestClient(create_app(':memory:'))

    # 1. Unauthenticated requests rejected across protected routes
    for method, path, payload in [
        ('GET', '/auth/me', None),
        ('GET', '/overview', None),
        ('GET', '/transactions', None),
        ('GET', '/tickets', None),
        ('GET', '/products', None),
        ('GET', '/reports/monthly', None),
        ('GET', '/runs', None),
        ('POST', '/intents/interpret', {'text': 'Show failed payments.'}),
        ('POST', '/tickets', {'transaction_id': 'x', 'summary': 'test'}),
    ]:
        resp = client.get(path) if method == 'GET' else client.post(path, json=payload)
        assert resp.status_code == 401, f'{method} {path} returned {resp.status_code}'

    # 2. Invalid credentials and invalid bearer tokens rejected
    bad_login = client.post('/auth/dev-login', json={'user_id': 'nonexistent-user-id'})
    assert bad_login.status_code in (401, 404)
    bad_dev = client.get('/auth/me', headers={'Authorization': 'Bearer dev.tampered.sig'})
    assert bad_dev.status_code == 401
    bad_jwt = client.get('/auth/me', headers={'Authorization': 'Bearer invalid.jwt.token'})
    assert bad_jwt.status_code in (401, 503)

    # 3. Valid admin, operator, viewer sign-in & role identity
    admin_hdr = _login(client, '10000000-0000-4000-8000-000000000001')
    op_hdr = _login(client, '10000000-0000-4000-8000-000000000002')
    viewer_hdr = _login(client, '10000000-0000-4000-8000-000000000003')
    iso_hdr = _login(client, '10000000-0000-4000-8000-000000000004')

    assert client.get('/auth/me', headers=admin_hdr).json()['role'] == 'admin'
    assert client.get('/auth/me', headers=op_hdr).json()['role'] == 'operator'
    viewer_me = client.get('/auth/me', headers=viewer_hdr).json()
    assert viewer_me['role'] == 'viewer'

    # 4. Viewer cannot perform write operations through direct APIs or intent planner
    txs = client.get('/transactions', headers=viewer_hdr).json()['items']
    failed_tx = next(t for t in txs if t['status'] == 'failed' and not t.get('ticket_id'))
    direct_tk = client.post(
        '/tickets',
        headers=viewer_hdr,
        json={'transaction_id': failed_tx['id'], 'summary': 'Viewer attempt'},
    )
    assert direct_tk.status_code == 403

    tickets_list = client.get('/tickets', headers=viewer_hdr).json()['items']
    assert tickets_list
    direct_patch = client.patch(
        f'/tickets/{tickets_list[0]["id"]}',
        headers=viewer_hdr,
        json={'status': 'resolved'},
    )
    assert direct_patch.status_code == 403

    triage_int = client.post(
        '/intents/interpret',
        headers=viewer_hdr,
        json={'text': 'Create support tickets for failed payments without tickets from the last seven days.'},
    ).json()
    blocked_plan = client.post('/runs/plan', headers=viewer_hdr, json={'intent': triage_int}).json()['run']
    assert blocked_plan['status'] == 'blocked'
    assert 'read-only' in (blocked_plan['plan'].get('reason') or '').lower()

    # 5. Cross-workspace isolation enforced
    spoof = {**op_hdr, 'X-Workspace-Id': '00000000-0000-4000-8000-000000000099'}
    assert client.get('/transactions', headers=spoof).status_code == 403
    assert client.get(f'/transactions/{failed_tx["id"]}', headers=iso_hdr).status_code == 404

    # 6. Audit actor identity persisted strictly from authenticated token
    inv_int = client.post('/intents/interpret', headers=viewer_hdr, json={'text': 'Show failed payments.'}).json()
    inv_run = client.post(
        '/runs/plan',
        headers=viewer_hdr,
        json={'intent': inv_int, 'auto_execute_readonly': True},
    ).json()['run']
    assert inv_run['actor_id'] == viewer_me['user_id']
    assert inv_run['actor_role'] == 'viewer'
    assert inv_run['actor_email'] == viewer_me['email']
