"""Deterministic, idempotent realistic synthetic dataset generator.

Supports:
  - Demo workspace (2,000 transactions, 150 products, 200 tickets; preserves PAY-SYN-1001..1026)
  - Isolated Benchmark workspace (10,000 transactions for scale testing)
  - --dry-run to inspect exact planned counts without writing
  - --target sqlite (default) or --target supabase --approve-remote-seed
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / '.env')

from app.repository import DEMO_WORKSPACE_ID, Repository

EVALUATOR_WORKSPACE_ID = '00000000-0000-4000-8000-000000000003'
BENCHMARK_WORKSPACE_ID = '00000000-0000-4000-8000-000000000004'
MERCHANTS = [
    'Apex Cloud Retail (Synthetic)',
    'Northstar Logistics (Synthetic)',
    'BluePeak SaaS (Synthetic)',
    'Kiteworks Studio (Synthetic)',
    'Orbit Hardware (Synthetic)',
    'Verve Diagnostics (Synthetic)',
    'Lumen Energy (Synthetic)',
    'Cedar Foods (Synthetic)',
    'Pulse Media (Synthetic)',
    'Harbor Freight Co (Synthetic)',
    'Solstice Labs (Synthetic)',
    'Nimbus Mobility (Synthetic)',
    'Kestrel Bio (Synthetic)',
    'Atlas Commerce (Synthetic)',
    'Beacon Edu (Synthetic)',
    'Sierra FinOps (Synthetic)',
    'Canyon Robotics (Synthetic)',
    'Meridian Health (Synthetic)',
]
FAILURE_REASONS = [
    ('gateway_timeout', 'Upstream processor timed out during capture.'),
    ('insufficient_funds', 'Issuer declined debit due to insufficient balance.'),
    ('suspected_fraud', 'Velocity rule triggered manual review threshold.'),
    ('expired_card', 'Stored mandate card expired prior to settlement.'),
    ('duplicate_attempt', 'Idempotency collision detected on retry window.'),
]
CATEGORIES = ['Laptop', 'Payment Gateway', 'Treasury & Payouts', 'POS & Hardware']


def generate_dataset(workspace_mode: str = 'demo') -> dict[str, Any]:
    """Generate deterministic rows without touching any database."""
    rng = random.Random(20261203 if workspace_mode == 'demo' else 20261204)
    now = datetime.now(timezone.utc)
    ws_id = DEMO_WORKSPACE_ID if workspace_mode == 'demo' else BENCHMARK_WORKSPACE_ID
    tx_count = 2000 if workspace_mode == 'demo' else 10000
    id_prefix = '20000000' if workspace_mode == 'demo' else '50000000'
    ref_prefix = 'PAY-SYN' if workspace_mode == 'demo' else 'PAY-BMK'

    tx_rows = []
    failed_tx_ids: list[tuple[str, str, str]] = []
    for i in range(1, tx_count + 1):
        ref = f'{ref_prefix}-{1000 + i}'
        tx_id = f'{id_prefix}-0000-4000-8000-{i:012d}'
        merchant = MERCHANTS[i % len(MERCHANTS)]
        roll = rng.random()
        if roll < 0.65:
            status, f_code, f_detail = 'succeeded', None, None
        elif roll < 0.90:
            status = 'failed'
            f_code, f_detail = FAILURE_REASONS[i % len(FAILURE_REASONS)]
        else:
            status, f_code, f_detail = 'pending', None, None
        amount = rng.randint(50000, 2500000)
        days_ago = rng.randint(0, 180)
        created_at = (now - timedelta(days=days_ago, minutes=rng.randint(0, 1439))).isoformat()
        tx_rows.append((tx_id, ws_id, ref, merchant, amount, 'INR', status, f_code, f_detail, created_at))
        if status == 'failed' and (workspace_mode != 'demo' or i > 26):
            failed_tx_ids.append((tx_id, ref, f_code or 'unknown'))

    prod_rows = []
    prod_count = 150 if workspace_mode == 'demo' else 500
    prod_id_prefix = '40000000' if workspace_mode == 'demo' else '60000000'
    prod_sku_prefix = 'CAT-SYN' if workspace_mode == 'demo' else 'CAT-BMK'
    for i in range(1, prod_count + 1):
        pid = f'{prod_id_prefix}-0000-4000-8000-{i:012d}'
        cat = CATEGORIES[(i - 1) % len(CATEGORIES)]
        sku = f'{prod_sku_prefix}-{i:03d}'
        name = f'{cat} Model {i:03d} (Synthetic)'
        price = rng.randint(150000, 14000000) if cat == 'Laptop' else rng.randint(149900, 2500000)
        avail = 'in_stock' if i % 5 != 0 else ('limited' if i % 10 == 0 else 'preorder')
        stock = rng.randint(1, 120)
        specs = {'tier': 'enterprise' if i % 3 == 0 else 'standard', 'warranty_months': 12 + (i % 3) * 12}
        prod_rows.append((
            pid,
            ws_id,
            sku,
            name,
            cat,
            price,
            'INR',
            avail,
            stock,
            f'Synthetic {cat} product #{i}.',
            json.dumps(specs),
            24 if i % 2 == 0 else 4,
            125 if cat != 'Laptop' else 0,
            'UPI, Cards, NetBanking' if cat != 'Laptop' else 'Corporate Procurement',
            1 if i % 2 == 0 else 0,
            (now - timedelta(days=i % 90)).isoformat(),
        ))

    op_id = '10000000-0000-4000-8000-000000000002'
    tk_rows = []
    tk_cap = 197 if workspace_mode == 'demo' else 1500
    tk_id_prefix = '30000000' if workspace_mode == 'demo' else '70000000'
    for idx, (tx_id, ref, f_code) in enumerate(failed_tx_ids[:tk_cap], start=100):
        tk_id = f'{tk_id_prefix}-0000-4000-8000-{idx:012d}'
        t_status = 'resolved' if idx % 3 == 0 else 'open'
        tk_rows.append((
            tk_id,
            ws_id,
            tx_id,
            f'Synthetic support ticket for {ref} ({f_code})',
            t_status,
            op_id,
            (now - timedelta(days=idx % 60)).isoformat(),
        ))

    return {
        'workspace_id': ws_id,
        'workspace_mode': workspace_mode,
        'tx_rows': tx_rows,
        'prod_rows': prod_rows,
        'tk_rows': tk_rows,
        'preserves_core_refs': workspace_mode == 'demo',
    }


def seed_sqlite(db_path: str, workspace_mode: str = 'demo') -> dict[str, int]:
    data = generate_dataset(workspace_mode)
    ws_id = data['workspace_id']
    repo = Repository(db_path=db_path)
    conn = repo._connect()

    conn.execute(
        'INSERT OR IGNORE INTO workspaces (id, name) VALUES (?, ?)',
        (EVALUATOR_WORKSPACE_ID, 'Evaluator Restricted Workspace'),
    )
    conn.execute(
        'INSERT OR IGNORE INTO workspaces (id, name) VALUES (?, ?)',
        (BENCHMARK_WORKSPACE_ID, 'Scale Benchmark Workspace (10k)'),
    )

    conn.executemany(
        """
        INSERT OR IGNORE INTO transactions (
          id, workspace_id, reference, customer_label, amount_minor, currency, status, failure_code, failure_detail, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        data['tx_rows'],
    )
    if data['prod_rows']:
        conn.executemany(
            """
            INSERT OR IGNORE INTO products (
              id, workspace_id, sku, name, category, monthly_price_minor, currency,
              availability, stock_quantity, description, specs_json,
              settlement_sla_hours, transaction_fee_bps, supported_rails, fraud_shield_included, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            data['prod_rows'],
        )
    if data['tk_rows']:
        conn.executemany(
            """
            INSERT OR IGNORE INTO tickets (id, workspace_id, transaction_id, summary, status, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            data['tk_rows'],
        )
    conn.commit()

    counts = {
        'transactions': conn.execute('SELECT COUNT(*) FROM transactions WHERE workspace_id = ?', (ws_id,)).fetchone()[0],
        'products': conn.execute('SELECT COUNT(*) FROM products WHERE workspace_id = ?', (ws_id,)).fetchone()[0],
        'tickets': conn.execute('SELECT COUNT(*) FROM tickets WHERE workspace_id = ?', (ws_id,)).fetchone()[0],
    }
    repo._close(conn)
    return counts


def seed_supabase(workspace_mode: str = 'demo') -> dict[str, int]:
    import httpx

    url = (os.getenv('SUPABASE_URL') or '').strip().rstrip('/')
    key = (os.getenv('SUPABASE_SERVICE_ROLE_KEY') or '').strip()
    if not url or not key:
        raise RuntimeError('SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in environment.')

    data = generate_dataset(workspace_mode)
    headers = {
        'apikey': key,
        'Authorization': f'Bearer {key}',
        'Content-Type': 'application/json',
        'Prefer': 'resolution=ignore-duplicates,return=minimal',
    }
    with httpx.Client(timeout=30.0) as client:
        if workspace_mode == 'benchmark':
            client.post(
                f'{url}/rest/v1/workspaces?on_conflict=id',
                headers=headers,
                json=[{'id': BENCHMARK_WORKSPACE_ID, 'name': 'Scale Benchmark Workspace (10k)'}],
            ).raise_for_status()

        tx_dicts = [
            {
                'id': r[0], 'workspace_id': r[1], 'reference': r[2], 'customer_label': r[3],
                'amount_minor': r[4], 'currency': r[5], 'status': r[6], 'failure_code': r[7],
                'failure_detail': r[8], 'created_at': r[9],
            }
            for r in data['tx_rows']
        ]
        for start in range(0, len(tx_dicts), 500):
            client.post(
                f'{url}/rest/v1/transactions?on_conflict=workspace_id,reference',
                headers=headers,
                json=tx_dicts[start:start + 500],
            ).raise_for_status()

        prod_dicts = [
            {
                'id': r[0], 'workspace_id': r[1], 'sku': r[2], 'name': r[3], 'category': r[4],
                'monthly_price_minor': r[5], 'currency': r[6], 'availability': r[7],
                'stock_quantity': r[8], 'description': r[9], 'specs': json.loads(r[10]),
                'settlement_sla_hours': r[11], 'transaction_fee_bps': r[12],
                'supported_rails': r[13], 'fraud_shield_included': bool(r[14]), 'created_at': r[15],
            }
            for r in data['prod_rows']
        ]
        for start in range(0, len(prod_dicts), 500):
            client.post(
                f'{url}/rest/v1/products?on_conflict=workspace_id,sku',
                headers=headers,
                json=prod_dicts[start:start + 500],
            ).raise_for_status()

        m_resp = client.get(
            f'{url}/rest/v1/memberships?workspace_id=eq.{DEMO_WORKSPACE_ID}&role=eq.operator&select=user_id&limit=1',
            headers={'apikey': key, 'Authorization': f'Bearer {key}'},
        )
        m_resp.raise_for_status()
        m_rows = m_resp.json()
        real_op_id = m_rows[0]['user_id'] if m_rows else None

        tk_dicts = [
            {
                'id': r[0], 'workspace_id': r[1], 'transaction_id': r[2], 'summary': r[3],
                'status': r[4], 'created_by': real_op_id or r[5], 'created_at': r[6],
            }
            for r in data['tk_rows']
        ]
        for start in range(0, len(tk_dicts), 500):
            client.post(
                f'{url}/rest/v1/tickets?on_conflict=workspace_id,transaction_id',
                headers=headers,
                json=tk_dicts[start:start + 500],
            ).raise_for_status()

        ws_id = data['workspace_id']
        counts: dict[str, int] = {}
        count_headers = {
            'apikey': key,
            'Authorization': f'Bearer {key}',
            'Prefer': 'count=exact',
            'Range': '0-0',
        }
        for table in ('transactions', 'products', 'tickets'):
            r = client.get(f'{url}/rest/v1/{table}?workspace_id=eq.{ws_id}&select=id', headers=count_headers)
            r.raise_for_status()
            cr = r.headers.get('content-range', '0/0')
            counts[table] = int(cr.split('/')[-1]) if '/' in cr and cr.split('/')[-1].isdigit() else 0

    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description='Seed realistic synthetic IntentOS dataset.')
    parser.add_argument('--db-path', default='data/intentos_scale_demo.db')
    parser.add_argument('--target', choices=['sqlite', 'supabase'], default='sqlite')
    parser.add_argument('--workspace', choices=['demo', 'benchmark'], default='demo')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--approve-remote-seed', action='store_true')
    args = parser.parse_args()

    if args.dry_run:
        data = generate_dataset(args.workspace)
        print(json.dumps({
            'dry_run': True,
            'target': args.target,
            'workspace_mode': args.workspace,
            'workspace_id': data['workspace_id'],
            'planned_transactions': len(data['tx_rows']),
            'planned_products': len(data['prod_rows']),
            'planned_tickets': len(data['tk_rows']),
            'preserves_core_refs': data['preserves_core_refs'],
            'sample_first_ref': data['tx_rows'][0][2],
            'sample_last_ref': data['tx_rows'][-1][2],
        }, indent=2))
        return 0

    if args.target == 'supabase':
        if not args.approve_remote_seed:
            print('Refusing to mutate remote Supabase without --approve-remote-seed.', file=sys.stderr)
            return 2
        counts = seed_supabase(args.workspace)
        print(f'Seeded remote Supabase ({args.workspace}): {counts}')
        return 0

    counts = seed_sqlite(args.db_path, args.workspace)
    print(f'Seeded isolated SQLite ({args.workspace}) at {args.db_path}: {counts}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
