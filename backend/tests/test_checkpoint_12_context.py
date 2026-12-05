"""Checkpoint 12 API acceptance with seeded data and no network services."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(monkeypatch):
    for name in ('GEMINI_API_KEY', 'SUPABASE_URL', 'SUPABASE_SERVICE_ROLE_KEY', 'SUPABASE_PUBLISHABLE_KEY'):
        monkeypatch.setenv(name, '')
    monkeypatch.setenv('APP_ENV', 'development')
    monkeypatch.setenv('DEV_AUTH_MODE', 'true')
    with TestClient(create_app(':memory:')) as test_client:
        yield test_client


def login(client, suffix):
    response = client.post('/auth/dev-login', json={'user_id': f'10000000-0000-4000-8000-{suffix:012}'})
    assert response.status_code == 200, response.text
    return {'Authorization': 'Bearer ' + response.json()['access_token']}


def rows(client, headers, service):
    response = client.get('/' + service, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()['items']


def interpret(client, headers, text, **context):
    response = client.post('/intents/interpret', headers=headers, json={'text': text, 'context': context})
    assert response.status_code == 200, response.text
    return response.json()


def plan(client, headers, intent, **context):
    response = client.post('/runs/plan', headers=headers, json={'intent': intent, 'context': context})
    assert response.status_code == 200, response.text
    return response.json()['run']


def reference(kind, record_id, minutes_old=0):
    return {
        'kind': kind,
        'record_id': record_id,
        'observed_at': (datetime.now(timezone.utc) - timedelta(minutes=minutes_old)).isoformat(),
    }


def test_reference_continuity_preview_and_exact_approval(client):
    operator = login(client, 2)
    viewer = login(client, 3)
    transactions = rows(client, operator, 'transactions')
    payment = next(item for item in transactions if item['reference'] == 'PAY-SYN-1002')
    other = next(item for item in transactions if item['id'] != payment['id'])
    ticket_ref = reference('ticket', payment['ticket_id'])

    first = interpret(client, operator, 'Find why payment PAY-SYN-1002 failed.')
    assert first['transaction_id'] == payment['id']
    linked = interpret(
        client, operator, 'Show its related support ticket.',
        use_objective_reference=True, objective_reference=reference('payment', payment['id']),
        current_view='overview', transaction_id=other['id'],
    )
    assert linked['objective'] == 'open_linked_ticket' and linked['transaction_id'] == payment['id']
    stored = plan(client, operator, linked, current_view='overview')
    assert any(step['name'] == 'NAVIGATE_TO_SERVICE' for step in stored['plan']['steps'])

    resolve = interpret(client, operator, 'Resolve this ticket.', use_objective_reference=True, objective_reference=ticket_ref)
    assert resolve['filters'] == {'ticket_id': payment['ticket_id']}
    assert plan(client, viewer, resolve)['plan']['status'] == 'blocked_permission'
    planned = plan(client, operator, resolve, current_view='tickets')
    assert planned['plan']['requires_approval']
    assert planned['plan']['target_ticket'] == {
        'id': payment['ticket_id'], 'transaction_reference': 'PAY-SYN-1002', 'status': 'open'
    }
    assert client.post(f'/runs/{planned["id"]}/execute', headers=operator).status_code == 409
    assert any(item['id'] == payment['ticket_id'] and item['status'] == 'open' for item in rows(client, operator, 'tickets'))
    response = client.post(f'/runs/{planned["id"]}/approve-and-execute', headers=operator)
    assert response.status_code == 200, response.text
    assert response.json()['run']['result']['ticket']['status'] == 'resolved'
    assert any(item['id'] == payment['ticket_id'] and item['status'] == 'resolved' for item in rows(client, operator, 'tickets'))


def test_explicit_identifiers_override_and_bad_references_clarify(client):
    operator = login(client, 2)
    transactions = rows(client, operator, 'transactions')
    first = next(item for item in transactions if item['reference'] == 'PAY-SYN-1001')
    second = next(item for item in transactions if item['reference'] == 'PAY-SYN-1002')
    memory = reference('payment', first['id'])

    explicit = interpret(client, operator, 'Open the ticket linked to PAY-SYN-1002.',
                         use_objective_reference=True, objective_reference=memory)
    assert explicit['transaction_id'] == second['id']
    explicit_ticket = interpret(client, operator, 'Resolve ticket ' + second['ticket_id'] + '.',
                                use_objective_reference=True, objective_reference=memory)
    assert explicit_ticket['filters']['ticket_id'] == second['ticket_id']
    paired = interpret(client, operator, 'Resolve the ticket for PAY-SYN-1002.',
                       use_objective_reference=True, objective_reference=memory)
    assert paired['filters']['ticket_id'] == second['ticket_id']

    ambiguous = interpret(client, operator, 'Find why PAY-SYN-1001 and PAY-SYN-1002 failed.')
    assert ambiguous['clarification_needed'] and not ambiguous['transaction_id']
    for enabled, candidate in [
        (False, memory),
        (True, None),
        (True, reference('payment', first['id'], minutes_old=16)),
        (True, reference('payment', '20000000-0000-4000-8000-000000000901')),
        (True, reference('payment', '20000000-0000-4000-8000-000000009999')),
        (True, reference('ticket', second['ticket_id'])),
    ]:
        result = interpret(client, operator, 'Show its related support ticket.',
                           use_objective_reference=enabled, objective_reference=candidate,
                           current_view='transaction_detail', transaction_id=second['id'],
                           transaction_reference=second['reference'])
        assert result['clarification_needed'] and result['transaction_id'] is None

    mismatch = interpret(client, operator, 'Resolve this ticket.',
                         use_objective_reference=True, objective_reference=memory, selected_ticket_id=second['ticket_id'])
    assert mismatch['clarification_needed'] and not mismatch['filters']


def test_planner_comparison_uses_view_state_independently(client):
    operator = login(client, 2)
    payment = next(item for item in rows(client, operator, 'transactions') if item['reference'] == 'PAY-SYN-1001')
    intent = interpret(client, operator, 'Find why PAY-SYN-1001 failed.')
    memory = reference('payment', payment['id'])
    timestamp = datetime.now(timezone.utc).isoformat()
    cold = plan(client, operator, intent, current_view='overview', use_objective_reference=True, objective_reference=memory)['plan']
    warm = plan(client, operator, intent, current_view='transaction_detail',
                transaction_id=payment['id'], transaction_reference=payment['reference'],
                loaded_transactions=True, context_loaded_at=timestamp,
                use_objective_reference=False)['plan']
    assert warm['target_transaction_ids'] == cold['target_transaction_ids']
    assert warm['goal_facts'] == cold['goal_facts']
    assert warm['total_cost'] == sum(step['cost'] for step in warm['steps']) < cold['total_cost']
    assert warm['optimization']['baseline_cost'] == cold['total_cost']
    assert warm['optimization']['baseline_step_count'] == len(cold['steps'])
    assert 'NAVIGATE_TO_SERVICE' in warm['optimization']['skipped_actions']
    assert 'tx_detail_open' in warm['optimization']['reused_facts']

    for invalid_timestamp, ref in [
        (datetime.now().isoformat(), payment['reference']),
        ((datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat(), payment['reference']),
        (timestamp, 'PAY-SYN-1002'),
    ]:
        inconsistent = plan(client, operator, intent, current_view='transaction_detail',
                            transaction_id=payment['id'], transaction_reference=ref,
                            loaded_transactions=True, context_loaded_at=invalid_timestamp)['plan']
        assert 'tx_detail_open' not in inconsistent['initial_facts']
        assert any(step['name'] == 'OPEN_TRANSACTION_DETAIL' for step in inconsistent['steps'])


def test_workspace_operator_cannot_approve_or_execute_another_actors_run(client):
    admin = login(client, 1)
    operator = login(client, 2)
    ticket = next(item for item in rows(client, admin, 'tickets') if item['status'] == 'open')
    intent = interpret(client, admin, 'Resolve ticket ' + ticket['id'])
    run = plan(client, admin, intent)
    for path in ('approve', 'approve-and-execute', 'execute', 'ui-ack'):
        payload = {'confirmed_actions': [], 'route': '/app/tickets'} if path == 'ui-ack' else {}
        assert client.post(f'/runs/{run["id"]}/{path}', headers=operator, json=payload).status_code == 404
    assert client.get(f'/runs/{run["id"]}', headers=admin).json()['run']['status'] == 'planned'


def test_competing_resolution_approvals_only_apply_expected_transition(client):
    operator = login(client, 2)
    ticket = next(item for item in rows(client, operator, 'tickets') if item['status'] == 'open')
    intent = interpret(client, operator, 'Resolve ticket ' + ticket['id'])
    plans = [plan(client, operator, intent) for _ in range(2)]
    assert all(item['plan']['target_ticket']['status'] == 'open' for item in plans)

    def approve(item):
        response = client.post(f'/runs/{item["id"]}/approve-and-execute', headers=operator)
        assert response.status_code == 200, response.text
        return response.json()['run']

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(approve, plans))

    assert sorted(run['status'] for run in results) == ['completed', 'failed']
    failed = next(run for run in results if run['status'] == 'failed')
    assert 'no longer matches its previewed status' in failed['result']['error']
    resolved = next(item for item in rows(client, operator, 'tickets') if item['id'] == ticket['id'])
    assert resolved['status'] == 'resolved'
    completed = next(run for run in results if run['status'] == 'completed')
    replay = client.post(f'/runs/{completed["id"]}/execute', headers=operator)
    assert replay.status_code == 200
    assert replay.json()['run']['id'] == completed['id']
    assert sum(e['action'] == 'resolve_support_ticket' and e['status'] == 'server_verified'
               for e in replay.json()['events']) == 1


def test_planning_requires_target_and_fresh_view_state_on_new_clients(client):
    operator = login(client, 2)
    payment = next(item for item in rows(client, operator, 'transactions') if item['reference'] == 'PAY-SYN-1001')
    intent = interpret(client, operator, 'Find why PAY-SYN-1001 failed.')
    stale_claim = plan(
        client, operator, intent, current_view='transaction_detail',
        transaction_id=payment['id'], transaction_reference=payment['reference'],
        loaded_transactions=True, use_objective_reference=True,
        objective_reference=reference('payment', payment['id']),
    )['plan']
    assert 'tx_detail_open' not in stale_claim['initial_facts']
    assert any(step['name'] == 'OPEN_TRANSACTION_DETAIL' for step in stale_claim['steps'])
    missing_target = plan(client, operator, {**intent, 'transaction_id': None})['plan']
    assert missing_target['status'] == 'clarification_required'
    assert missing_target['steps'] == []


def test_workspace_page_limits_and_offsets(client):
    operator = login(client, 2)
    first = client.get('/transactions?limit=2', headers=operator)
    second = client.get('/transactions?limit=2&offset=2', headers=operator)
    assert first.status_code == second.status_code == 200
    a, b = (response.json() for response in (first, second))
    assert len(a['items']) == len(b['items']) == 2
    assert a['total_count'] == b['total_count'] > 4
    assert {row['id'] for row in a['items']}.isdisjoint(row['id'] for row in b['items'])
    for service, limit in [('transactions', 201), ('tickets', 201), ('products', 201), ('runs', 101)]:
        assert client.get(f'/{service}?limit={limit}', headers=operator).status_code == 422


def test_cancel_cannot_replace_an_approved_run(client, monkeypatch):
    operator = login(client, 2)
    ticket = next(item for item in rows(client, operator, 'tickets') if item['status'] == 'open')
    pending = plan(client, operator, interpret(client, operator, 'Resolve ticket ' + ticket['id']))
    repo = client.app.state.repo
    finish = repo.finish_run

    def approve_before_cancel(workspace_id, run_id, status, result, **kwargs):
        if status == 'cancelled':
            assert repo.approve_run(workspace_id, run_id, pending['actor_id'])
        return finish(workspace_id, run_id, status, result, **kwargs)

    monkeypatch.setattr(repo, 'finish_run', approve_before_cancel)
    assert client.post(f'/runs/{pending["id"]}/cancel', headers=operator).status_code == 409
    assert client.get(f'/runs/{pending["id"]}', headers=operator).json()['run']['status'] == 'approved'
