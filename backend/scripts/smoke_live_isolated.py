"""Opt-in live verification using temporary synthetic accounts and two fresh workspaces."""
import argparse
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from fastapi.testclient import TestClient


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', required=True, type=Path)
    parser.add_argument('--allow-isolated-writes', required=True, action='store_true')
    args = parser.parse_args()
    load_dotenv(args.env_file)
    os.environ.update(APP_ENV='production', DEV_AUTH_MODE='false')
    from app.main import create_app

    url = os.environ['SUPABASE_URL'].rstrip('/')
    public_key = os.environ['SUPABASE_PUBLISHABLE_KEY']
    service_key = os.environ['SUPABASE_SERVICE_ROLE_KEY']
    section, foreign = str(uuid4()), str(uuid4())
    password = secrets.token_urlsafe(32)
    stamp = int(datetime.now(timezone.utc).timestamp())
    users = {}
    tokens = {}
    app = create_app()
    with httpx.Client(base_url=url, timeout=15) as remote, TestClient(app) as api:
        def service(method, path, **kwargs):
            response = remote.request(method, path, headers={'apikey': service_key, 'Authorization': f'Bearer {service_key}'}, **kwargs)
            if response.is_error:
                raise RuntimeError(f'{method} {path.split("?")[0]} returned HTTP {response.status_code}')
            return response

        try:
            service('POST', '/rest/v1/workspaces', json=[
                {'id': section, 'name': f'IntentOS CP13 smoke {section}'},
                {'id': foreign, 'name': f'IntentOS CP13 smoke {foreign}'},
            ])
            payment_id = str(uuid4())
            service('POST', '/rest/v1/transactions', json=[{
                'id': record, 'workspace_id': workspace, 'reference': f'CP13-SMOKE-{stamp}', 'status': 'failed',
                'amount_minor': 12500, 'failure_code': 'gateway_timeout', 'customer_label': 'CP13 synthetic account',
            } for workspace, record in ((section, payment_id), (foreign, str(uuid4())))])
            for label, role, workspace in (
                ('admin', 'admin', section), ('operator', 'operator', section),
                ('viewer', 'viewer', section), ('isolated', 'viewer', foreign),
            ):
                email = f'cp13-{label}-{section}@intentos.local'
                user = service('POST', '/auth/v1/admin/users', json={
                    'email': email, 'password': password, 'email_confirm': True, 'user_metadata': {'name': f'CP13 {label}'},
                }).json()
                users[label] = user['id']
                service('POST', '/rest/v1/memberships', json={'workspace_id': workspace, 'user_id': user['id'], 'role': role})
                login = remote.post('/auth/v1/token', params={'grant_type': 'password'}, headers={'apikey': public_key}, json={
                    'email': email, 'password': password,
                })
                assert login.status_code == 200, f'{label} sign-in HTTP {login.status_code}'
                tokens[label] = login.json()['access_token']
                headers = {'Authorization': f'Bearer {tokens[label]}', 'X-Workspace-Id': workspace}
                me = api.get('/auth/me', headers=headers)
                assert me.status_code == 200 and me.json()['role'] == role
                other = foreign if workspace == section else section
                assert api.get('/transactions', headers={**headers, 'X-Workspace-Id': other}).status_code == 403
                direct = remote.get('/rest/v1/transactions', headers={**headers, 'apikey': public_key}, params={
                    'workspace_id': f'eq.{other}', 'select': 'id', 'limit': 2,
                })
                assert direct.status_code == 200 and direct.json() == []
                own = remote.get('/rest/v1/transactions', headers={**headers, 'apikey': public_key}, params={
                    'workspace_id': f'eq.{workspace}', 'select': 'id', 'limit': 2,
                })
                assert own.status_code == 200 and len(own.json()) == 1
                print(f'PASS {label} live sign-in, role, API workspace isolation and direct RLS', flush=True)

            def headers_for(role):
                return {'Authorization': f'Bearer {tokens[role]}', 'X-Workspace-Id': section}

            payload = {'transaction_id': payment_id, 'summary': 'CP13 isolated ticket persistence check'}
            viewer = api.post('/tickets', headers=headers_for('viewer'), json=payload)
            assert viewer.status_code == 403
            response = api.post('/tickets', headers=headers_for('operator'), json=payload)
            assert response.status_code == 201, f'operator ticket HTTP {response.status_code}'
            assert api.post('/tickets', headers=headers_for('operator'), json=payload).status_code == 409
            stored = service('GET', '/rest/v1/tickets', params={'workspace_id': f'eq.{section}', 'transaction_id': f'eq.{payment_id}'}).json()
            assert len(stored) == 1 and stored[0]['created_by'] == users['operator'] and stored[0]['status'] == 'open'
            assert api.get('/tickets', headers=headers_for('viewer')).json()['items'][0]['id'] == stored[0]['id']
            print('PASS viewer write denial, operator persistence, and duplicate rejection', flush=True)

            operator_runs = api.get('/runs', headers=headers_for('operator')).json()['items']
            admin_runs = api.get('/runs', headers=headers_for('admin')).json()['items']
            assert len(operator_runs) == len(admin_runs) == 1
            assert operator_runs[0]['id'] == admin_runs[0]['id'] and admin_runs[0]['actor_id'] == users['operator']
            assert api.get('/runs', headers=headers_for('viewer')).json()['items'] == []
            direct_viewer = remote.get('/rest/v1/runs', headers={**headers_for('viewer'), 'apikey': public_key}, params={
                'workspace_id': f'eq.{section}', 'id': f'eq.{operator_runs[0]["id"]}', 'select': 'id',
            })
            assert direct_viewer.status_code == 200
            print('PASS API audit visibility and attribution', flush=True)
            print(f'HOSTED AUDIT RLS {"SCOPED" if direct_viewer.json() == [] else "REQUIRES MIGRATION 006"}', flush=True)

            operator = headers_for('operator')
            ticket_id = stored[0]['id']
            interpreted = api.post('/intents/interpret', headers=operator, json={'text': f'Resolve ticket {ticket_id}.'})
            assert interpreted.status_code == 200 and interpreted.json()['filters']['ticket_id'] == ticket_id

            def resolution_plan():
                response = api.post('/runs/plan', headers=operator, json={'intent': interpreted.json()})
                assert response.status_code == 200
                run = response.json()['run']
                assert run['plan']['requires_approval'] and run['plan']['target_ticket']['id'] == ticket_id
                return '/runs/' + run['id']

            path = resolution_plan()
            assert api.post(path + '/execute', headers=operator).status_code == 409
            assert api.post(path + '/cancel', headers=operator).status_code == 200
            assert api.get('/tickets', headers=operator).json()['items'][0]['status'] == 'open'
            approved = api.post(resolution_plan() + '/approve-and-execute', headers=operator)
            assert approved.status_code == 200 and approved.json()['run']['result']['ticket']['status'] == 'resolved'
            assert api.get('/tickets', headers=operator).json()['items'][0]['status'] == 'resolved'
            print('PASS live approval scope, cancellation, and independently verified resolution', flush=True)

            fixture_payments = [{
                'id': str(uuid4()), 'workspace_id': section, 'reference': f'CP13-SEARCH-{index:03d}',
                'status': 'failed', 'amount_minor': 200, 'failure_code': 'gateway_timeout',
                'customer_label': 'Beyond 200 Case' if index == 0 else 'Other synthetic case',
            } for index in range(203)]
            service('POST', '/rest/v1/transactions', json=fixture_payments)
            service('POST', '/rest/v1/tickets', json=[{
                'workspace_id': section, 'transaction_id': row['id'], 'created_by': users['operator'],
                'summary': 'Beyond 200 Case' if index == 1 else 'Other synthetic case',
                'created_at': datetime.fromtimestamp(stamp - 300 + index, timezone.utc).isoformat(),
            } for index, row in enumerate(fixture_payments)])
            service('POST', '/rest/v1/runs', json=[{
                'workspace_id': section, 'actor_id': users['operator'], 'plan': {}, 'status': 'completed',
                'intent': {'objective': 'filter_payments', 'raw_text': 'Beyond 200 Activity' if index < 2 else 'Newer activity'},
                'created_at': datetime.fromtimestamp(stamp - 300 + index, timezone.utc).isoformat(),
            } for index in range(203)])
            for offset, index in ((0, 1), (1, 0)):
                tickets = api.get('/tickets', params={'search': 'Beyond 200 Case', 'limit': 1, 'offset': offset}, headers=headers_for('viewer'))
                assert tickets.status_code == 200
                assert [row['transaction_id'] for row in tickets.json()['items']] == [fixture_payments[index]['id']]
                activity = api.get('/runs', params={'search': 'Beyond 200 Activity', 'limit': 1, 'offset': offset}, headers=headers_for('operator'))
                assert activity.status_code == 200
                page = activity.json()
                assert page['total_count'] == 2 and len(page['items']) == 1
                assert page['items'][0]['created_at'].startswith(datetime.fromtimestamp(stamp - 300 + index, timezone.utc).isoformat()[:19])
            print('PASS both older ticket matches and Activity matches beyond 200 newer rows, with exact pagination', flush=True)
        finally:
            cleanup_errors = []
            scope = f'in.({section},{foreign})'

            def cleanup(method, path, **kwargs):
                try:
                    return service(method, path, **kwargs)
                except (RuntimeError, httpx.HTTPError):
                    cleanup_errors.append(path)
                    return None

            runs = cleanup('GET', '/rest/v1/runs', params={'workspace_id': scope, 'select': 'id'})
            run_ids = [row['id'] for row in runs.json()] if runs is not None else []
            for start in range(0, len(run_ids), 40):
                chunk = ','.join(run_ids[start:start + 40])
                cleanup('DELETE', '/rest/v1/run_events', params={'run_id': f'in.({chunk})'})
            for table in ('runs', 'tickets', 'transactions', 'memberships'):
                cleanup('DELETE', f'/rest/v1/{table}', params={'workspace_id': scope})
            cleanup('DELETE', '/rest/v1/workspaces', params={'id': scope})
            for user_id in users.values():
                cleanup('DELETE', f'/auth/v1/admin/users/{user_id}')
            if cleanup_errors:
                raise RuntimeError(f'Cleanup failed for isolated workspace IDs {section}, {foreign}: {cleanup_errors}')
            print('PASS removed the temporary workspace fixtures and accounts', flush=True)


if __name__ == '__main__':
    main()
