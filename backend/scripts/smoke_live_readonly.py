"""Read-only smoke checks for the configured synthetic Supabase and Gemini project."""
import argparse
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from app.intent import IntentContextInput, _fast_path_parse, interpret_intent


DEMO_WORKSPACE = '00000000-0000-4000-8000-000000000001'
ISOLATED_WORKSPACE = '00000000-0000-4000-8000-000000000004'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', required=True, type=Path)
    args = parser.parse_args()
    load_dotenv(args.env_file)
    os.environ.update(APP_ENV='production', DEV_AUTH_MODE='false')
    from app.main import create_app

    url = os.environ['SUPABASE_URL'].rstrip('/')
    key = os.environ['SUPABASE_PUBLISHABLE_KEY']
    app = create_app()
    repo = app.state.repo
    failures = []

    def check(name, condition):
        print(f'{"PASS" if condition else "FAIL"} {name}', flush=True)
        if not condition:
            failures.append(name)

    with httpx.Client(timeout=15) as client, TestClient(app) as api:
        health = api.get('/health').json()
        check('production configuration', health['auth_mode'] == 'supabase_jwt' and health['database_backend'] == 'supabase_postgres')
        anon = client.get(f'{url}/rest/v1/transactions', headers={'apikey': key}, params={'select': 'id', 'limit': 1})
        check('anonymous direct RLS read denied', anon.status_code in (401, 403) or (anon.status_code == 200 and anon.json() == []))
        check('unauthenticated API denied', api.get('/transactions').status_code == 401)
        check('invalid token rejected', api.get('/auth/me', headers={'Authorization': 'Bearer invalid'}).status_code == 401)

        tickets = repo.list_tickets(DEMO_WORKSPACE, search='PAY-SYN-1001', limit=2)
        check('live joined ticket search', bool(tickets) and all(t['transaction_reference'] == 'PAY-SYN-1001' for t in tickets))
        check('live joined ticket search isolates workspace', repo.list_tickets(ISOLATED_WORKSPACE, search='PAY-SYN-1001', limit=2) == [])
        check('punctuation remains literal in live ticket search', repo.list_tickets(DEMO_WORKSPACE, search='%,.*("\\)', limit=2) == [])
        activity, total = repo.list_runs_with_count(DEMO_WORKSPACE, search='manual', limit=2)
        check('live Activity text query accepts count and pagination', total >= len(activity) and len(activity) <= 2)

        payment = repo.get_transaction_by_reference(DEMO_WORKSPACE, 'pay-syn-1001')
        check('live exact reference comparison', payment is not None and payment['reference'] == 'PAY-SYN-1001')
        check('literal wildcard does not resolve a payment', repo.get_transaction_by_reference(DEMO_WORKSPACE, 'PAY-SYN-*') is None)
        explain = repo._request('GET', '/transactions', params={
            'workspace_id': f'eq.{DEMO_WORKSPACE}', 'reference': 'eq.PAY-SYN-1001',
            'select': 'id', 'limit': '1',
        }, extra_headers={'Accept': 'application/vnd.pgrst.plan+json'})
        if explain.is_success and 'vnd.pgrst.plan' in explain.headers.get('Content-Type', ''):
            print('PASS hosted EXPLAIN for one scoped reference lookup (without ANALYZE)')
        else:
            print(f'SKIP hosted EXPLAIN is unavailable (HTTP {explain.status_code})')
        context = IntentContextInput()
        objectives = (
            ('Can you tell me which card charges did not go through?', 'filter_payments'),
            ('Please display unsuccessful card charges.', 'filter_payments'),
        )
        for objective, expected in objectives:
            assert _fast_path_parse(objective, context) is None
            parsed = interpret_intent(objective, context, repo, DEMO_WORKSPACE)
            check(f'live Gemini structured extraction for {expected} ({parsed.parser_source}/{parsed.objective})',
                  parsed.parser_source == 'gemini' and parsed.objective == expected and not parsed.write_intent)
        os.environ['GEMINI_MODEL'] = 'intentos-smoke-nonexistent-model'
        unavailable = interpret_intent(objectives[0][0], context, repo, DEMO_WORKSPACE)
        check('live unavailable Gemini model falls back without a write', unavailable.parser_source == 'deterministic_fallback' and not unavailable.write_intent)
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
