"""Reproducible manual-vs-intent comparison across 4 core tasks on isolated dataset."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ['SUPABASE_URL'] = ''
os.environ['SUPABASE_PUBLISHABLE_KEY'] = ''
os.environ['SUPABASE_SERVICE_ROLE_KEY'] = ''
os.environ['GEMINI_API_KEY'] = ''
os.environ['DEV_AUTH_MODE'] = 'true'
os.environ['APP_ENV'] = 'development'

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.auth import issue_dev_token
from app.main import create_app
from app.repository import DEMO_WORKSPACE_ID


def main() -> int:
    app = create_app(':memory:')
    client = TestClient(app)
    tok = issue_dev_token('10000000-0000-4000-8000-000000000002', DEMO_WORKSPACE_ID)
    h = {'Authorization': f'Bearer {tok}'}

    tasks = [
        ('Investigate PAY-SYN-1001', 4, 'Find why PAY-SYN-1001 failed.', {'current_view': 'overview'}),
        ('Compare 3 laptops < ₹80k', 6, 'Compare three laptops under ₹80,000.', {'current_view': 'overview'}),
        ('Monthly report (prev month)', 4, "Prepare a report using last month's data.", {'current_view': 'overview'}),
        ('Triage unresolved failed (7d)', 6, 'Create support tickets for failed payments without tickets from the last seven days.', {'current_view': 'overview'}),
    ]

    print('Task | Manual Clicks | Intent Inputs | Internal Actions | Planner Cost | Intent Elapsed (ms)')
    print('---|---|---|---|---|---')
    for label, manual_clicks, prompt, ctx in tasks:
        t0 = time.perf_counter()
        interp = client.post('/intents/interpret', headers=h, json={'text': prompt, 'context': ctx}).json()
        plan_res = client.post('/runs/plan', headers=h, json={'intent': interp, 'context': ctx, 'auto_execute_readonly': True}).json()
        run = plan_res['run']
        if run['plan']['requires_approval'] and run['status'] == 'planned':
            exec_res = client.post(f'/runs/{run["id"]}/approve-and-execute', headers=h, json={}).json()
            run = exec_res['run']
            user_inputs = 2  # submit intent + approve
        else:
            user_inputs = 1  # submit intent
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        steps = len(run['plan']['steps'])
        cost = run['plan']['total_cost']
        print(f'{label} | {manual_clicks} | {user_inputs} | {steps} | {cost} | {elapsed_ms}')

    # Context-dependent reduction check
    txs = client.get('/transactions?status=failed', headers=h).json()['items']
    tx_id = next(t['id'] for t in txs if t['reference'] == 'PAY-SYN-1001')
    i_ctx = client.post('/intents/interpret', headers=h, json={'text': 'Why did this fail?', 'context': {'current_view': 'transaction_detail', 'transaction_id': tx_id}}).json()
    p_ctx = client.post('/runs/plan', headers=h, json={'intent': i_ctx, 'context': {'current_view': 'transaction_detail', 'transaction_id': tx_id}}).json()['run']['plan']
    print(f'Context reduction (PAY-SYN-1001 already open): 5 steps -> {len(p_ctx["steps"])} steps (cost {p_ctx["total_cost"]})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
