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
    assert resp.status_code == 200
    token = resp.json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def test_unauthenticated_rejected():
    client = TestClient(create_app(':memory:'))
    assert client.get('/transactions').status_code == 401


def test_manual_transactions_tickets_duplicate_and_viewer_denial():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')
    viewer_headers = _login(client, '10000000-0000-4000-8000-000000000003')
    isolated_headers = _login(client, '10000000-0000-4000-8000-000000000004')

    txs = client.get('/transactions', headers=op_headers).json()['items']
    assert len(txs) >= 20

    # PAY-SYN-1001 is failed and has no ticket yet
    target = next(t for t in txs if t['reference'] == 'PAY-SYN-1001')
    assert target['ticket_id'] is None

    # Cross-workspace access denied
    assert client.get(f'/transactions/{target["id"]}', headers=isolated_headers).status_code == 404

    # Viewer denied manual ticket creation
    viewer_attempt = client.post(
        '/tickets',
        headers=viewer_headers,
        json={'transaction_id': target['id'], 'summary': 'Viewer attempt'},
    )
    assert viewer_attempt.status_code == 403

    # Operator creates ticket + verified
    created = client.post(
        '/tickets',
        headers=op_headers,
        json={'transaction_id': target['id'], 'summary': 'Investigate gateway timeout'},
    )
    assert created.status_code == 201
    assert created.json()['verified'] is True

    # Duplicate ticket blocked by unique constraint
    dup = client.post(
        '/tickets',
        headers=op_headers,
        json={'transaction_id': target['id'], 'summary': 'Duplicate attempt'},
    )
    assert dup.status_code == 409


def test_intent_interpretation_clarification_and_placeholder():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')

    # Missing context -> clarification
    r1 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find why this payment failed.', 'context': {'current_view': 'overview'}},
    ).json()
    assert r1['objective'] == 'investigate_payment'
    assert r1['clarification_needed'] is True

    # With reference -> resolved
    r2 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Find why PAY-SYN-1001 failed.', 'context': {'current_view': 'transactions'}},
    ).json()
    assert r2['clarification_needed'] is False
    assert r2['transaction_reference'] == 'PAY-SYN-1001'

    # Monthly report
    r3 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': "Prepare a report using last month's data."},
    ).json()
    assert r3['objective'] == 'monthly_report'
    assert r3['write_intent'] is False

    # Planned placeholder
    r4 = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Compare these three products.'},
    ).json()
    assert r4['objective'] == 'compare_products'
    assert r4['planned_placeholder'] is True


def test_context_shortened_plan_and_viewer_write_block():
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

    cold_plan = client.post(
        '/runs/plan',
        headers=op_headers,
        json={'intent': intent, 'context': {'current_view': 'overview'}},
    ).json()['run']['plan']

    detail_plan = client.post(
        '/runs/plan',
        headers=op_headers,
        json={
            'intent': intent,
            'context': {'current_view': 'transaction_detail', 'transaction_id': target['id']},
        },
    ).json()['run']['plan']

    assert len(detail_plan['steps']) < len(cold_plan['steps'])
    assert [s['name'] for s in detail_plan['steps']] == ['inspect_transaction_detail', 'fetch_related_ticket']

    # Viewer blocked from planning write triage workflow
    triage_intent = client.post(
        '/intents/interpret',
        headers=viewer_headers,
        json={'text': 'Investigate failed payments from the last 7 days and create tickets for unresolved cases.'},
    ).json()
    viewer_run = client.post(
        '/runs/plan',
        headers=viewer_headers,
        json={'intent': triage_intent},
    ).json()['run']
    assert viewer_run['status'] == 'blocked'
    assert viewer_run['plan']['status'] == 'blocked_permission'


def test_approval_execution_verification_and_fault_recovery():
    client = TestClient(create_app(':memory:'))
    op_headers = _login(client, '10000000-0000-4000-8000-000000000002')

    intent = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': 'Investigate failed payments from the last 7 days and create tickets for unresolved cases.'},
    ).json()

    planned = client.post('/runs/plan', headers=op_headers, json={'intent': intent}).json()['run']
    assert planned['status'] == 'planned'
    assert planned['plan']['requires_approval'] is True

    # Cannot execute without approval
    unapproved_exec = client.post(f'/runs/{planned["id"]}/execute', headers=op_headers, json={})
    assert unapproved_exec.status_code == 409

    # Approve and execute
    approved = client.post(f'/runs/{planned["id"]}/approve', headers=op_headers).json()['run']
    assert approved['status'] == 'approved'

    executed = client.post(f'/runs/{planned["id"]}/execute', headers=op_headers, json={}).json()
    assert executed['run']['status'] == 'completed'
    assert len(executed['run']['result']['created_tickets']) > 0
    assert len(executed['run']['result']['verified_ticket_ids']) == len(executed['run']['result']['created_tickets'])
    assert len(executed['events']) >= 4

    # Simulated transient failure + retry on monthly report
    rep_intent = client.post(
        '/intents/interpret',
        headers=op_headers,
        json={'text': "Prepare a report using last month's data."},
    ).json()
    rep_run = client.post('/runs/plan', headers=op_headers, json={'intent': rep_intent}).json()['run']

    failed_res = client.post(
        f'/runs/{rep_run["id"]}/execute',
        headers=op_headers,
        json={'simulate_transient_failure': True},
    ).json()
    assert failed_res['run']['status'] == 'failed'
    assert failed_res['run']['result']['retry_allowed'] is True

    retried = client.post(
        f'/runs/{rep_run["id"]}/execute',
        headers=op_headers,
        json={'simulate_transient_failure': False},
    ).json()
    assert retried['run']['status'] == 'completed'
    assert retried['run']['result']['report']['total_transactions'] >= 20
