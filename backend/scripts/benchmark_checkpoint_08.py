"""Reproducible phase-by-phase latency profiler & manual-vs-intent benchmark (live Supabase)."""
from __future__ import annotations

import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

import httpx
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from app.main import create_app

load_dotenv(ROOT / 'backend' / '.env')


def _get_operator_jwt() -> str:
    sb_url = os.environ['SUPABASE_URL'].rstrip('/')
    anon = os.environ['SUPABASE_PUBLISHABLE_KEY']
    pw = os.getenv('DEMO_USER_PASSWORD') or 'IntentOS-Demo-2026!'
    resp = httpx.post(
        f'{sb_url}/auth/v1/token?grant_type=password',
        headers={'apikey': anon, 'Content-Type': 'application/json'},
        json={'email': 'operator@intentos.local', 'password': pw},
        timeout=15.0,
    )
    resp.raise_for_status()
    return resp.json()['access_token']


def main() -> int:
    app = create_app()
    client = TestClient(app)
    token = _get_operator_jwt()
    headers = {'Authorization': f'Bearer {token}'}

    # Warm JWKS & actor directory cache cleanly before benchmark trials
    client.get('/auth/me', headers=headers)

    trials = 3
    results: list[dict[str, float | int | str]] = []
    prompts = [
        ('investigate_cold', 'Find why PAY-SYN-1001 failed.', {'current_view': 'overview'}),
        ('filter_from_products', 'Find failed payments above 10,000/-.', {'current_view': 'products'}),
        ('activity_today', 'Show my completed workflows today.', {'current_view': 'overview'}),
        ('monthly_report', "Prepare a report using last month's data.", {'current_view': 'overview'}),
    ]

    for label, prompt, ctx in prompts:
        interp_ms: list[float] = []
        plan_exec_ms: list[float] = []
        ack_ms: list[float] = []
        total_ms: list[float] = []
        states_explored = 0
        steps_count = 0

        for _ in range(trials):
            t0 = time.perf_counter()
            r_int = client.post('/intents/interpret', headers=headers, json={'text': prompt, 'context': ctx})
            t1 = time.perf_counter()
            r_int.raise_for_status()
            intent = r_int.json()

            r_plan = client.post(
                '/runs/plan',
                headers=headers,
                json={'intent': intent, 'context': ctx, 'auto_execute_readonly': True},
            )
            t2 = time.perf_counter()
            r_plan.raise_for_status()
            run_data = r_plan.json()['run']
            states_explored = int(run_data['plan'].get('explored_states') or 0)
            steps_count = len(run_data['plan'].get('steps') or [])

            ui_actions = [a['type'] for a in (run_data.get('result') or {}).get('ui_actions', [])]
            if ui_actions:
                r_ack = client.post(
                    f'/runs/{run_data["id"]}/ui-ack',
                    headers=headers,
                    json={
                        'confirmed_actions': ui_actions,
                        'route': f'/app/{intent["target_service"]}',
                        'selected_transaction_id': run_data['plan']['target_transaction_ids'][0] if run_data['plan'].get('target_transaction_ids') else None,
                        'detail_open': intent['objective'] == 'investigate_payment',
                    },
                )
                r_ack.raise_for_status()
            t3 = time.perf_counter()

            interp_ms.append((t1 - t0) * 1000)
            plan_exec_ms.append((t2 - t1) * 1000)
            ack_ms.append((t3 - t2) * 1000)
            total_ms.append((t3 - t0) * 1000)

        row = {
            'scenario': label,
            'trials': trials,
            'steps': steps_count,
            'explored_states': states_explored,
            'interpret_median_ms': round(statistics.median(interp_ms), 1),
            'plan_exec_median_ms': round(statistics.median(plan_exec_ms), 1),
            'ui_ack_median_ms': round(statistics.median(ack_ms), 1),
            'total_median_ms': round(statistics.median(total_ms), 1),
        }
        results.append(row)
        print(row)

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
