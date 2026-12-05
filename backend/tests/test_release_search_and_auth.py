"""Release API bounds and Supabase query-contract regression."""
import json

import httpx
import pytest

from app.auth import issue_dev_token
from app.repository import DEMO_WORKSPACE_ID
from app.supabase_repo import SupabaseRepository, _literal_search
from test_checkpoint_12_context import client, login, rows


@pytest.mark.parametrize('path', ['transactions', 'tickets', 'products', 'runs'])
@pytest.mark.parametrize('search', ['x' * 257, 'nul\x00value'])
def test_search_input_bounds(client, path, search):
    response = client.get('/' + path, headers=login(client, 1), params={'search': search})
    assert response.status_code == 422


@pytest.mark.parametrize('path', ['/auth/me', '/transactions', '/runs', '/reports/monthly.csv'])
def test_expired_dev_session_rejected_on_protected_routes(client, path):
    valid = issue_dev_token('10000000-0000-4000-8000-000000000001', DEMO_WORKSPACE_ID, ttl_seconds=-60)
    response = client.get(path, headers={'Authorization': f'Bearer {valid}'})
    assert response.status_code == 401 and response.json()['detail'] == 'Session token expired.'


def test_production_health_does_not_advertise_local_fallback_as_ready(client, monkeypatch):
    monkeypatch.setenv('APP_ENV', 'production')
    assert client.get('/health').status_code == 503
    assert client.get('/auth/demo-users').json() == {'dev_auth_enabled': False, 'users': []}


def test_preflight_rejects_an_unlisted_origin(client):
    response = client.options('/transactions', headers={
        'Origin': 'https://unlisted.example', 'Access-Control-Request-Method': 'GET',
        'Access-Control-Request-Headers': 'authorization,x-workspace-id',
    })
    assert response.status_code == 400
    assert 'access-control-allow-origin' not in response.headers


@pytest.mark.parametrize('term', ['*', '%', '.+(x)', 'comma,quote"', 'two words', 'back\\slash', '[x]{2}', 'a|b'])
def test_query_literal_survives_postgrest_quoting(term):
    import re

    encoded = _literal_search(' ' + term + ' ')
    literal_pattern = json.loads(encoded)
    assert re.fullmatch(literal_pattern, term, re.IGNORECASE)
    assert not re.fullmatch(literal_pattern, 'something else', re.IGNORECASE)
    assert re.search(literal_pattern, 'begin ' + term + ' end')
    assert not re.search(json.loads(_literal_search(term, whole_value=True)), 'begin ' + term + ' end')


def test_joined_ticket_filter_precedes_offset_with_old_matches(monkeypatch):
    repo = SupabaseRepository('https://postgrest.test', 'test-only')
    workspace = 'scoped-workspace'
    candidates = [
        {'id': str(i), 'workspace_id': workspace, 'status': 'open', 'summary': 'Ordinary case',
         'transactions': {'customer_label': 'Indexed Merchant' if i >= 203 else 'Other'}}
        for i in range(205)
    ]

    def route(request):
        params = request.url.params
        assert request.url.path == '/rest/v1/tickets'
        assert params['workspace_id'] == f'eq.{workspace}' and params['status'] == 'eq.open'
        assert 'payment_match:transactions()' in params['select']
        assert params['or'] == '(summary.imatch."Indexed Merchant",payment_match.not.is.null)'
        assert params['payment_match.or'] == '(reference.imatch."Indexed Merchant",customer_label.imatch."Indexed Merchant",failure_code.imatch."Indexed Merchant")'
        matching = [row for row in candidates if row['transactions']['customer_label'] == 'Indexed Merchant']
        start, length = int(params['offset']), int(params['limit'])
        return httpx.Response(200, json=matching[start:start + length])

    with httpx.Client(base_url=repo.base_url, transport=httpx.MockTransport(route)) as transport:
        monkeypatch.setattr(repo, '_client', transport)
        page = repo.list_tickets(workspace, status='open', search='Indexed Merchant', limit=1, offset=1)
    assert [(row['id'], row['customer_label']) for row in page] == [('204', 'Indexed Merchant')]


@pytest.mark.parametrize('actor_scope,has_actor_clause', [(None, True), ('other-id', False), ('matching-id', True)])
def test_activity_uses_server_count_and_preserves_actor_intersection(monkeypatch, actor_scope, has_actor_clause):
    repo = SupabaseRepository('https://postgrest.test', 'test-only')
    workspace = 'scoped-workspace'
    directory = {'matching-id': {'name': 'Exact Actor', 'email': '', 'role': 'operator'}}
    monkeypatch.setattr(repo, '_get_actor_directory', lambda provided: directory if provided == workspace else {})

    def route(request):
        params = request.url.params
        assert request.url.path == '/rest/v1/runs'
        assert params['workspace_id'] == f'eq.{workspace}'
        assert params.get('actor_id') == (f'eq.{actor_scope}' if actor_scope else None)
        assert params['status'] == 'eq.completed' and params['intent->>objective'] == 'not.like.manual_%'
        assert params['limit'] == '1' and params['offset'] == '201'
        assert request.headers['prefer'] == 'count=exact'
        assert 'intent->>raw_text.imatch."Exact"' in params['or']
        assert ('actor_id.in.(matching-id)' in params['or']) is has_actor_clause
        return httpx.Response(206, headers={'Content-Range': '201-201/203'}, json=[{
            'id': 'old-match', 'workspace_id': workspace, 'actor_id': actor_scope or 'matching-id',
        }])

    with httpx.Client(base_url=repo.base_url, transport=httpx.MockTransport(route)) as transport:
        monkeypatch.setattr(repo, '_client', transport)
        page, count = repo.list_runs_with_count(workspace, actor_id=actor_scope, status='completed', source='intent', search='Exact', limit=1, offset=201)
    assert page[0]['id'] == 'old-match' and count == 203


def test_local_ticket_search_keeps_linked_customer_and_empty_results_distinct(client):
    headers = login(client, 2)
    ticket = rows(client, headers, 'tickets')[0]
    response = client.get('/tickets', params={'search': ticket['customer_label']}, headers=headers)
    assert response.status_code == 200
    assert ticket['id'] in {record['id'] for record in response.json()['items']}
    response = client.get('/tickets', params={'search': '%_.*'}, headers=headers)
    assert response.status_code == 200 and response.json()['items'] == []


@pytest.mark.parametrize('path', ['/reports/monthly', '/reports/monthly.csv'])
@pytest.mark.parametrize('params', [
    {'from': '2026-02-30', 'to': '2026-04-01'},
    {'from': '2026-04-01', 'to': '2026-03-01'},
    {'from': '2026-03-01'},
    {'from': '2026-03-01', 'to': '2026-04-01', 'days': '5'},
])
def test_report_rejects_invalid_or_ambiguous_range(client, path, params):
    response = client.get(path, params=params, headers=login(client, 2))
    assert response.status_code == 422 and response.json()['detail']


def test_large_csv_returns_explicit_range_error(client, monkeypatch):
    monkeypatch.setattr(client.app.state.repo, 'list_transactions_with_count', lambda *_, **__: ([], 20_001))
    response = client.get('/reports/monthly.csv', headers=login(client, 2))
    assert response.status_code == 422 and '20,000 rows' in response.json()['detail']


def test_older_saved_report_url_still_downloads_csv(client):
    url = '/reports/monthly.csv?from=2020-01-01T00:00:00+00:00&to=2020-02-01T00:00:00+00:00'
    response = client.get(url, headers=login(client, 2))
    assert response.status_code == 200 and response.headers['content-type'].startswith('text/csv')


def test_csv_cannot_emit_spreadsheet_formulas_from_records(client, monkeypatch):
    import csv
    import io

    row = {
        'reference': '+123', 'customer_label': ' =2+2', 'amount_minor': 4200,
        'currency': 'INR', 'status': 'failed', 'failure_code': '@SUM(A1)',
        'created_at': '2026-01-01T00:00:00+00:00',
    }
    monkeypatch.setattr(client.app.state.repo, 'list_transactions_with_count', lambda *_, **__: ([row], 1))
    response = client.get('/reports/monthly.csv', headers=login(client, 2))
    assert response.status_code == 200
    cells = next(csv.DictReader(io.StringIO(response.text)))
    assert cells['reference'] == "'+123" and cells['customer_label'] == "' =2+2"
    assert cells['failure_code'] == "'@SUM(A1)" and cells['amount_inr'] == '42.00'
