"""Live Supabase PostgreSQL scalability benchmark (2,000-row demo + 10,000-row benchmark workspaces).

Measures actual cloud PostgreSQL + PostgREST/RPC latencies, separating:
- Deterministic intent + Dijkstra planner CPU time
- Live Supabase DB + network round-trip time
- Complete read-only workflow time
- Bounded concurrent duplicate-ticket prevention (5 threads)
"""
from __future__ import annotations

import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / '.env')

from app.auth import ActorContext
from app.executor import execute_run
from app.intent import IntentContextInput, interpret_intent
from app.registry import build_workflow_plan, compute_plan_hash
from app.repository import DEMO_WORKSPACE_ID, DuplicateTicketError
from app.supabase_repo import SupabaseRepository

BENCHMARK_WORKSPACE_ID = '00000000-0000-4000-8000-000000000004'


def _stats(samples_ms: list[float]) -> dict[str, float]:
    ordered = sorted(samples_ms)
    p95_idx = min(len(ordered) - 1, max(0, int(round(0.95 * (len(ordered) - 1)))))
    return {
        'p50_ms': round(statistics.median(ordered), 2),
        'p95_ms': round(ordered[p95_idx], 2),
        'min_ms': round(ordered[0], 2),
        'max_ms': round(ordered[-1], 2),
    }


def _bench(fn, n: int = 5) -> dict[str, float]:
    samples: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return _stats(samples)


def run_workspace_bench(repo: SupabaseRepository, ws_id: str, label: str, sample_ref: str) -> None:
    print(f'\n=== LIVE SUPABASE BENCHMARK: {label} (workspace={ws_id}) ===')
    now = datetime.now(timezone.utc)
    from_iso = (now - timedelta(days=30)).isoformat()
    to_iso = now.isoformat()

    # Warm-up TLS/HTTP2 connection
    repo.list_transactions(ws_id, limit=5)

    list_s = _bench(lambda: repo.list_transactions(ws_id, limit=50, offset=0))
    print(f'  list_transactions(limit=50):       {list_s}')

    ref_s = _bench(lambda: repo.get_transaction_by_reference(ws_id, sample_ref))
    print(f'  get_transaction_by_reference:      {ref_s}')

    flt_s = _bench(lambda: repo.list_transactions(ws_id, status='failed', min_amount_minor=500000, limit=50))
    print(f'  combined_filters(failed,>=5k):     {flt_s}')

    if ws_id == DEMO_WORKSPACE_ID:
        prod_s = _bench(lambda: repo.list_products(ws_id, category='Laptop', availability='in_stock', max_price_minor=8000000))
        print(f'  list_products(Laptop,in_stock):    {prod_s}')

    rep_s = _bench(lambda: repo.get_monthly_report_summary(ws_id, from_iso, to_iso))
    print(f'  report_aggregation_rpc(30d):       {rep_s}')

    ctx = IntentContextInput(current_view='overview')

    def _plan_only():
        t_i0 = time.perf_counter()
        intent = interpret_intent('Show failed payments from last week.', ctx, repo, ws_id)
        t_i1 = time.perf_counter()
        plan = build_workflow_plan(intent, ctx, 'operator', repo, ws_id)
        t_i2 = time.perf_counter()
        return (t_i1 - t_i0) * 1000.0, (t_i2 - t_i1) * 1000.0, plan

    interp_ms, plan_ms = [], []
    for _ in range(5):
        im, pm, _ = _plan_only()
        interp_ms.append(im)
        plan_ms.append(pm)
    print(f'  interpret_intent(deterministic):   {_stats(interp_ms)}')
    print(f'  build_workflow_plan(Dijkstra):     {_stats(plan_ms)}')

    if ws_id == DEMO_WORKSPACE_ID:
        op_id = '4f317850-b948-4277-a0ab-54c4cc92e7ff'
        actor = ActorContext(
            user_id=op_id,
            email='operator@intentos.local',
            name='Priya Nair',
            workspace_id=ws_id,
            workspace_name='SpectoV Demo Payments',
            role='operator',
            auth_mode='supabase_jwt',
        )

        def _e2e_readonly():
            intent = interpret_intent(f'Why did {sample_ref} fail?', ctx, repo, ws_id)
            plan = build_workflow_plan(intent, ctx, 'operator', repo, ws_id)
            run = repo.create_run(ws_id, op_id, intent.model_dump(), plan, compute_plan_hash(plan), 'planned', None)
            execute_run(run['id'], actor, repo)

        e2e_s = _bench(_e2e_readonly, n=3)
        print(f'  e2e_readonly_workflow(live DB):    {e2e_s}')


def run_concurrent_dup_test(repo: SupabaseRepository) -> None:
    print('\n=== LIVE SUPABASE CONCURRENT DUPLICATE GUARD (5 threads, benchmark workspace) ===')
    op_id = '4f317850-b948-4277-a0ab-54c4cc92e7ff'
    # Pick a failed transaction in BENCHMARK_WORKSPACE_ID that does not have a ticket yet
    failed = repo.list_transactions(BENCHMARK_WORKSPACE_ID, status='failed', limit=50)
    target = next((tx for tx in failed if not tx.get('ticket_id')), None)
    if target is None:
        print('  Skipped: no unticketed failed transaction available in benchmark workspace.')
        return

    def _attempt(_idx: int) -> str:
        try:
            created = repo.create_ticket(
                BENCHMARK_WORKSPACE_ID,
                target['id'],
                op_id,
                f'Benchmark concurrency test {target["reference"]}',
            )
            return f'created:{created["id"]}'
        except DuplicateTicketError:
            return 'duplicate_409'

    with ThreadPoolExecutor(max_workers=5) as pool:
        outcomes = list(pool.map(_attempt, range(5)))
    created_ids = [o.split(':', 1)[1] for o in outcomes if o.startswith('created:')]
    dups = sum(1 for o in outcomes if o == 'duplicate_409')
    print(f'  target={target["reference"]} -> created={len(created_ids)}, duplicate_409={dups}')
    assert len(created_ids) == 1 and dups == 4, f'Unexpected concurrency result: {outcomes}'


def main() -> int:
    url = (os.getenv('SUPABASE_URL') or '').strip()
    key = (os.getenv('SUPABASE_SERVICE_ROLE_KEY') or '').strip()
    if not url or not key:
        print('Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY', file=sys.stderr)
        return 1
    repo = SupabaseRepository(url, key)
    run_workspace_bench(repo, DEMO_WORKSPACE_ID, '2,000-tx Demo Workspace', 'PAY-SYN-1001')
    run_workspace_bench(repo, BENCHMARK_WORKSPACE_ID, '10,000-tx Benchmark Workspace', 'PAY-BMK-1005')
    run_concurrent_dup_test(repo)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
