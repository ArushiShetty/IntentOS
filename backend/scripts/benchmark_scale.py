"""Reproducible scalability & workflow efficiency benchmark on isolated synthetic datasets.

Uses isolated SQLite/in-memory databases so primary demo/Supabase workspaces are never polluted.
"""
from __future__ import annotations

import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
from app.planner import Action, plan
from app.registry import ACTION_SPECS
from app.repository import DEMO_WORKSPACE_ID, Repository


def _seed_isolated_transactions(repo: Repository, count: int) -> str:
    conn = repo._connect()
    now = datetime.now(timezone.utc)
    rows = []
    first_failed_id = ''
    for i in range(1, count + 1):
        tx_id = f'90000000-0000-4000-8000-{i:012d}'
        status = 'failed' if i % 4 == 0 else ('pending' if i % 10 == 0 else 'succeeded')
        if status == 'failed' and not first_failed_id:
            first_failed_id = tx_id
        f_code = 'gateway_timeout' if status == 'failed' else None
        rows.append((
            tx_id,
            DEMO_WORKSPACE_ID,
            f'BENCH-SYN-{i:06d}',
            f'Benchmark Merchant {i}',
            10000 + (i * 17),
            'INR',
            status,
            f_code,
            'Synthetic benchmark row' if f_code else None,
            (now - timedelta(days=i % 45)).isoformat(),
        ))
    conn.executemany(
        """
        INSERT OR IGNORE INTO transactions (
          id, workspace_id, reference, customer_label, amount_minor, currency, status, failure_code, failure_detail, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()
    repo._close(conn)
    return first_failed_id


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def run_scale_suite(n_records: int) -> None:
    app = create_app(':memory:')
    repo: Repository = app.state.repo
    target_id = _seed_isolated_transactions(repo, n_records)
    token = issue_dev_token('10000000-0000-4000-8000-000000000002', DEMO_WORKSPACE_ID)
    headers = {'Authorization': f'Bearer {token}'}
    client = TestClient(app)

    # 1. Planner latency (20 trials)
    planner_actions = [s.to_planner_action() for s in ACTION_SPECS]
    plan_times = []
    for _ in range(20):
        t0 = time.perf_counter()
        res = plan(frozenset(), frozenset({'tx_detail_open'}), planner_actions, 'operator')
        plan_times.append((time.perf_counter() - t0) * 1000)
        assert res is not None

    # 2. API pagination + direct lookup + report aggregation (10 trials each)
    page_times, lookup_times, report_times, e2e_times = [], [], [], []
    for _ in range(10):
        t0 = time.perf_counter()
        r = client.get('/transactions?status=failed&limit=50&offset=0', headers=headers)
        assert r.status_code == 200 and len(r.json()['items']) == 50
        page_times.append((time.perf_counter() - t0) * 1000)

        t0 = time.perf_counter()
        r2 = client.get(f'/transactions/{target_id}', headers=headers)
        assert r2.status_code == 200
        lookup_times.append((time.perf_counter() - t0) * 1000)

        t0 = time.perf_counter()
        r3 = client.get('/reports/monthly', headers=headers)
        assert r3.status_code == 200
        report_times.append((time.perf_counter() - t0) * 1000)

        t0 = time.perf_counter()
        i_resp = client.post('/intents/interpret', headers=headers, json={'text': 'Find why PAY-SYN-1001 failed.'}).json()
        p_resp = client.post('/runs/plan', headers=headers, json={'intent': i_resp, 'auto_execute_readonly': True})
        assert p_resp.status_code == 200 and p_resp.json()['run']['status'] == 'completed'
        e2e_times.append((time.perf_counter() - t0) * 1000)

    # 3. Concurrency safety: 10 concurrent ticket writes on same transaction -> 1x 201, 9x 409
    def _concurrent_write(_):
        return client.post(
            '/tickets',
            headers=headers,
            json={'transaction_id': target_id, 'summary': 'Concurrent duplicate guard'},
        ).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(_concurrent_write, range(10)))
    assert codes.count(201) == 1 and codes.count(409) == 9

    print(f'=== SCALE BENCHMARK ({n_records} synthetic transactions, isolated :memory:) ===')
    print(f'  Planner p50={_percentile(plan_times, 50)}ms p95={_percentile(plan_times, 95)}ms')
    print(f'  GET /transactions?limit=50 p50={_percentile(page_times, 50)}ms p95={_percentile(page_times, 95)}ms')
    print(f'  GET /transactions/{{id}} p50={_percentile(lookup_times, 50)}ms p95={_percentile(lookup_times, 95)}ms')
    print(f'  GET /reports/monthly p50={_percentile(report_times, 50)}ms p95={_percentile(report_times, 95)}ms')
    print(f'  E2E read-only intent p50={_percentile(e2e_times, 50)}ms p95={_percentile(e2e_times, 95)}ms')
    print(f'  10-thread duplicate guard: 201={codes.count(201)}, 409={codes.count(409)}')


if __name__ == '__main__':
    for size in (1000, 10000):
        run_scale_suite(size)
