"""Reproducible scalability benchmark for 1,000, 10,000 and 100,000 records.

Uses isolated SQLite/in-memory workspaces so primary demo/Supabase workspaces are never modified.
Generates CSV and Markdown reports in docs/SCALE_BENCHMARK_RESULTS.{csv,md}.
"""
from __future__ import annotations

import csv
import math
import os
import platform
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

os.environ['SUPABASE_URL'] = ''
os.environ['SUPABASE_PUBLISHABLE_KEY'] = ''
os.environ['SUPABASE_SERVICE_ROLE_KEY'] = ''
os.environ['GEMINI_API_KEY'] = ''
os.environ['DEV_AUTH_MODE'] = 'true'
os.environ['APP_ENV'] = 'development'

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from fastapi.testclient import TestClient

from app.auth import issue_dev_token
from app.main import create_app
from app.planner import plan_with_diagnostics
from app.registry import ACTION_SPECS
from app.repository import DEMO_WORKSPACE_ID, Repository

WARMUP_COUNT = 3
SAMPLE_COUNT = 20


def peak_rss_bytes() -> int | None:
    if sys.platform == 'win32':
        from ctypes import POINTER, Structure, WinDLL, byref, c_size_t, sizeof
        from ctypes.wintypes import BOOL, DWORD, HANDLE

        class MemoryCounters(Structure):
            _fields_ = [('size', DWORD), ('faults', DWORD), ('working_set_counters', c_size_t * 8)]

        current_process = WinDLL('kernel32').GetCurrentProcess
        current_process.restype = HANDLE
        query = WinDLL('psapi').GetProcessMemoryInfo
        query.argtypes = (HANDLE, POINTER(MemoryCounters), DWORD)
        query.restype = BOOL
        counters = MemoryCounters(size=sizeof(MemoryCounters))
        if query(current_process(), byref(counters), counters.size):
            return counters.working_set_counters[0]
    elif sys.platform.startswith(('linux', 'darwin')):
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if sys.platform == 'darwin' else peak * 1024
    return None


def _seed_isolated_scale_data(repo: Repository, n_tx: int) -> dict[str, str]:
    conn = repo._connect()
    now = datetime.now(timezone.utc)
    tx_rows = []
    target_ref = f'BENCH-SYN-{max(1, n_tx // 2):06d}'
    failed_ids_for_tickets: list[tuple[str, str]] = []

    for i in range(1, n_tx + 1):
        tx_id = f'90000000-0000-4000-8000-{i:012d}'
        ref = f'BENCH-SYN-{i:06d}'
        status = 'failed' if i % 4 == 0 else ('pending' if i % 10 == 0 else 'succeeded')
        f_code = 'gateway_timeout' if status == 'failed' else None
        created_at = (now - timedelta(days=i % 45)).isoformat()
        tx_rows.append((
            tx_id,
            DEMO_WORKSPACE_ID,
            ref,
            f'Benchmark Merchant {i}',
            50000 + ((i * 197) % 2450000),
            'INR',
            status,
            f_code,
            'Synthetic benchmark row' if f_code else None,
            created_at,
        ))
        if status == 'failed' and i % 45 >= 14:
            failed_ids_for_tickets.append((tx_id, ref))

    conn.executemany(
        """
        INSERT OR IGNORE INTO transactions (
          id, workspace_id, reference, customer_label, amount_minor, currency, status, failure_code, failure_detail, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        tx_rows,
    )

    n_products = 150 if n_tx <= 1000 else 500
    prod_rows = [
        (
            f'91000000-0000-4000-8000-{i:012d}',
            DEMO_WORKSPACE_ID,
            f'BMK-PRD-{i:04d}',
            f'Scale Product {i:04d}',
            'Laptop' if i % 4 == 0 else 'Payment Gateway',
            199000 + (i * 1000),
            'INR',
            'in_stock',
            50,
            'Synthetic benchmark catalog item',
            '{}',
            24,
            100,
            'UPI, Cards',
            1,
            now.isoformat(),
        )
        for i in range(1, n_products + 1)
    ]
    conn.executemany(
        """
        INSERT OR IGNORE INTO products (
          id, workspace_id, sku, name, category, monthly_price_minor, currency, availability,
          stock_quantity, description, specs_json, settlement_sla_hours, transaction_fee_bps,
          supported_rails, fraud_shield_included, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        prod_rows,
    )

    # Seed partial tickets so batch eligibility still discovers unresolved rows
    n_tickets = 150 if n_tx <= 1000 else 1500
    tk_rows = [
        (
            f'92000000-0000-4000-8000-{idx:012d}',
            DEMO_WORKSPACE_ID,
            tx_id,
            f'Scale benchmark ticket {ref}',
            'open' if idx % 3 != 0 else 'resolved',
            '10000000-0000-4000-8000-000000000002',
            now.isoformat(),
        )
        for idx, (tx_id, ref) in enumerate(failed_ids_for_tickets[:n_tickets], start=1)
    ]
    if tk_rows:
        conn.executemany(
            """
            INSERT OR IGNORE INTO tickets (id, workspace_id, transaction_id, summary, status, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            tk_rows,
        )

    conn.commit()
    repo._close(conn)
    return {
        'target_ref': target_ref,
        'products_seeded': str(n_products),
        'tickets_seeded': str(len(tk_rows)),
    }


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    idx = math.ceil(pct / 100 * len(ordered)) - 1
    return round(ordered[idx], 2)


def _measure(fn: Callable[[], bool]) -> dict[str, float | int]:
    for _ in range(WARMUP_COUNT):
        fn()
    timings: list[float] = []
    errors = 0
    for _ in range(SAMPLE_COUNT):
        t0 = time.perf_counter()
        ok = False
        try:
            ok = fn()
        except Exception:
            ok = False
        timings.append((time.perf_counter() - t0) * 1000.0)
        if not ok:
            errors += 1
    return {
        'median_ms': round(statistics.median(timings), 2),
        'p95_ms': _percentile(timings, 95),
        'errors': errors,
    }


def run_scale_suite(n_records: int) -> list[dict[str, object]]:
    app = create_app(':memory:')
    repo: Repository = app.state.repo
    meta = _seed_isolated_scale_data(repo, n_records)
    token = issue_dev_token('10000000-0000-4000-8000-000000000002', DEMO_WORKSPACE_ID)
    headers = {'Authorization': f'Bearer {token}'}
    client = TestClient(app)
    planner_actions = [s.to_planner_action() for s in ACTION_SPECS]
    target_ref = meta['target_ref']

    # Pre-seed 50 runs so Audit History retrieval reflects realistic paginated activity volume
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
    for idx in range(50):
        repo.create_run(
            workspace_id=DEMO_WORKSPACE_ID,
            actor_id='10000000-0000-4000-8000-000000000002',
            intent={'objective': 'filter_payments', 'raw_text': f'Scale audit seed {idx}'},
            plan={'status': 'planned', 'steps': [], 'total_cost': 0},
            plan_hash=f'bench-hash-{idx}',
            status='completed',
            expires_at=exp_iso,
        )

    rows: list[dict[str, object]] = []
    specs: list[tuple[str, str, Callable[[], bool], str]] = [
        (
            'Payment list search with a full reference (API)',
            'GET /transactions?search=<ref>&limit=50',
            lambda: (r := client.get(f'/transactions?search={target_ref}&limit=50', headers=headers)).status_code == 200
            and len(r.json()['items']) == 1,
            'Workspace-scoped substring search using a full reference; excludes planner time',
        ),
        (
            'Filtered payment query (API)',
            'GET /transactions?status=failed&min_amount_minor=100000&limit=50&offset=50',
            lambda: (r := client.get('/transactions?status=failed&min_amount_minor=100000&limit=50&offset=50', headers=headers)).status_code == 200
            and r.json()['offset'] == 50 and 0 < len(r.json()['items']) <= 50,
            'Workspace-filtered second page with a 50-row bound',
        ),
        (
            'Monthly report aggregation (API)',
            'GET /reports/monthly',
            lambda: client.get('/reports/monthly', headers=headers).status_code == 200,
            'Database-side aggregate rollup across range',
        ),
        (
            'Dijkstra workflow planning (Planner CPU only)',
            'plan_with_diagnostics(initial={}, goal={tx_detail_open})',
            lambda: plan_with_diagnostics(frozenset(), frozenset({'tx_detail_open'}), planner_actions, 'operator')[0]
            is not None,
            'Independent of DB row count (8 explored states)',
        ),
        (
            'Audit history retrieval (API)',
            'GET /runs?limit=25',
            lambda: client.get('/runs?limit=25', headers=headers).status_code == 200,
            'Paginated 25-row workspace-scoped actor-attributed audit query',
        ),
        (
            'Batch-ticket eligibility plan (API + DB)',
            'POST /intents/interpret + POST /runs/plan (7d unresolved failures)',
            lambda: _check_batch_eligibility(client, headers),
            'Computes exact unresolved failed scope + SHA-256 plan_hash without mutating DB',
        ),
    ]

    for label, endpoint, fn, note in specs:
        res = _measure(fn)
        rows.append({
            'dataset_transactions': n_records,
            'products_count': int(meta['products_seeded']),
            'tickets_count': int(meta['tickets_seeded']),
            'benchmark': label,
            'operation': endpoint,
            'warmup_count': WARMUP_COUNT,
            'sample_count': SAMPLE_COUNT,
            'median_ms': res['median_ms'],
            'p95_ms': res['p95_ms'],
            'errors': res['errors'],
            'notes': note,
        })

    def _concurrent_write(peer: TestClient, transaction_id: str) -> int:
        return peer.post(
            '/tickets',
            headers=headers,
            json={'transaction_id': transaction_id, 'summary': 'Concurrent duplicate guard'},
        ).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        targets = iter(repo.list_transactions(DEMO_WORKSPACE_ID, unresolved_only=True, limit=WARMUP_COUNT + SAMPLE_COUNT))

        def verify_concurrency() -> bool:
            target = next(targets)
            # Give each independent sample its own client so the route rate limit
            # does not mask the database's duplicate-write behavior.
            with TestClient(app, client=(target['id'], 50000)) as peer:
                codes = list(pool.map(_concurrent_write, [peer] * 10, [target['id']] * 10))
            return codes.count(201) == 1 and codes.count(409) == 9

        result = _measure(verify_concurrency)
    rows.append({
        'dataset_transactions': n_records,
        'products_count': int(meta['products_seeded']),
        'tickets_count': int(meta['tickets_seeded']),
        'benchmark': 'Duplicate-write protection (10 concurrent requests)',
        'operation': 'POST /tickets',
        'warmup_count': WARMUP_COUNT,
        'sample_count': SAMPLE_COUNT,
        **result,
        'notes': 'One created and nine conflicts per sample, each with an independent failed transaction',
    })
    return rows


def _check_batch_eligibility(client: TestClient, headers: dict[str, str]) -> bool:
    interp = client.post(
        '/intents/interpret',
        headers=headers,
        json={'text': 'Create support tickets for failed payments without tickets in the last 7 days.'},
    )
    if interp.status_code != 200:
        return False
    planned = client.post('/runs/plan', headers=headers, json={'intent': interp.json()})
    return planned.status_code == 200


def main() -> int:
    all_rows: list[dict[str, object]] = []
    for size in (1000, 10000, 100000):
        all_rows.extend(run_scale_suite(size))

    csv_path = ROOT / 'docs' / 'SCALE_BENCHMARK_RESULTS.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)

    md_path = ROOT / 'docs' / 'SCALE_BENCHMARK_RESULTS.md'
    env_desc = f'Python {platform.python_version()} · {platform.system()} {platform.release()} · SQLite :memory: TestClient (isolated benchmark, zero Gemini/network latency)'
    peak_bytes = peak_rss_bytes()
    peak = f'{peak_bytes / 1024**2:.1f} MiB' if peak_bytes is not None else 'unavailable on this platform'
    lines = [
        '# IntentOS Local SQLite Scale Benchmark',
        '',
        f'- **Environment:** {env_desc}',
        f'- **Warm-up count:** {WARMUP_COUNT} per operation · **Measurement samples:** {SAMPLE_COUNT} per operation',
        f'- **Peak process resident memory:** {peak} across the entire run, including fixture creation and the API runtime.',
        '- **Method:** Python wall-clock time with a nearest-rank p95. Planner timings measure CPU execution only. API timings include FastAPI and the local SQLite repository. Duplicate protection measures a group of ten requests. These runs provide no production PostgreSQL or browser timings.',
        '',
        '| Tx Dataset | Products / Tickets | Operation | Warm-up | Samples | Median (ms) | p95 (ms) | Errors | Notes |',
        '| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |',
    ]
    for r in all_rows:
        lines.append(
            f"| {r['dataset_transactions']:,} | {r['products_count']} / {r['tickets_count']} | {r['benchmark']} (`{r['operation']}`) | {r['warmup_count']} | {r['sample_count']} | {r['median_ms']} | {r['p95_ms']} | {r['errors']} | {r['notes']} |"
        )
    md_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    print(f'Wrote {csv_path} and {md_path}')
    for r in all_rows:
        print(f"{r['dataset_transactions']}tx | {r['benchmark']}: median={r['median_ms']}ms p95={r['p95_ms']}ms errors={r['errors']}")
    return int(any(row['errors'] for row in all_rows))


if __name__ == '__main__':
    raise SystemExit(main())
