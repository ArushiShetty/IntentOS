"""Deterministic, idempotent realistic synthetic dataset generator (2000 tx, 150 products, 200 tickets).

Defaults to an isolated SQLite file (data/intentos_scale_demo.db) so live Supabase is never
modified without explicit --target supabase --approve-remote-seed flags.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.repository import DEMO_WORKSPACE_ID, ISOLATED_WORKSPACE_ID, Repository

EVALUATOR_WORKSPACE_ID = '00000000-0000-4000-8000-000000000003'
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


def seed_sqlite(db_path: str) -> dict[str, int]:
    repo = Repository(db_path=db_path)
    conn = repo._connect()
    rng = random.Random(20261203)
    now = datetime.now(timezone.utc)

    # Ensure evaluator workspace exists
    conn.execute(
        'INSERT OR IGNORE INTO workspaces (id, name) VALUES (?, ?)',
        (EVALUATOR_WORKSPACE_ID, 'Evaluator Restricted Workspace'),
    )

    # 1. Seed up to 2,000 transactions across 6 months (180 days), preserving PAY-SYN-1001..1026
    tx_rows = []
    failed_tx_ids: list[tuple[str, str, str]] = []
    for i in range(1, 2001):
        ref = f'PAY-SYN-{1000 + i}'
        tx_id = f'20000000-0000-4000-8000-{i:012d}'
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
        tx_rows.append((tx_id, DEMO_WORKSPACE_ID, ref, merchant, amount, 'INR', status, f_code, f_detail, created_at))
        if status == 'failed' and i > 26:
            failed_tx_ids.append((tx_id, ref, f_code or 'unknown'))

    conn.executemany(
        """
        INSERT OR IGNORE INTO transactions (
          id, workspace_id, reference, customer_label, amount_minor, currency, status, failure_code, failure_detail, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        tx_rows,
    )

    # 2. Seed up to 150 products across 4 categories
    prod_rows = []
    for i in range(1, 151):
        pid = f'40000000-0000-4000-8000-{i:012d}'
        cat = CATEGORIES[(i - 1) % len(CATEGORIES)]
        sku = f'CAT-SYN-{i:03d}'
        name = f'{cat} Model {i:03d} (Synthetic)'
        price = rng.randint(150000, 14000000) if cat == 'Laptop' else rng.randint(149900, 2500000)
        avail = 'in_stock' if i % 5 != 0 else ('limited' if i % 10 == 0 else 'preorder')
        stock = rng.randint(1, 120)
        specs = {'tier': 'enterprise' if i % 3 == 0 else 'standard', 'warranty_months': 12 + (i % 3) * 12}
        prod_rows.append((
            pid,
            DEMO_WORKSPACE_ID,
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

    conn.executemany(
        """
        INSERT OR IGNORE INTO products (
          id, workspace_id, sku, name, category, monthly_price_minor, currency,
          availability, stock_quantity, description, specs_json,
          settlement_sla_hours, transaction_fee_bps, supported_rails, fraud_shield_included, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        prod_rows,
    )

    # 3. Seed up to 200 support tickets (leaving remaining failed transactions eligible for triage)
    op_id = '10000000-0000-4000-8000-000000000002'
    tk_rows = []
    for idx, (tx_id, ref, f_code) in enumerate(failed_tx_ids[:197], start=4):
        tk_id = f'30000000-0000-4000-8000-{idx:012d}'
        t_status = 'resolved' if idx % 3 == 0 else 'open'
        tk_rows.append((
            tk_id,
            DEMO_WORKSPACE_ID,
            tx_id,
            f'Synthetic support ticket for {ref} ({f_code})',
            t_status,
            op_id,
            (now - timedelta(days=idx % 60)).isoformat(),
        ))

    conn.executemany(
        """
        INSERT OR IGNORE INTO tickets (id, workspace_id, transaction_id, summary, status, created_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        tk_rows,
    )
    conn.commit()

    counts = {
        'transactions': conn.execute('SELECT COUNT(*) FROM transactions WHERE workspace_id = ?', (DEMO_WORKSPACE_ID,)).fetchone()[0],
        'products': conn.execute('SELECT COUNT(*) FROM products WHERE workspace_id = ?', (DEMO_WORKSPACE_ID,)).fetchone()[0],
        'tickets': conn.execute('SELECT COUNT(*) FROM tickets WHERE workspace_id = ?', (DEMO_WORKSPACE_ID,)).fetchone()[0],
    }
    repo._close(conn)
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description='Seed realistic synthetic IntentOS dataset.')
    parser.add_argument('--db-path', default='data/intentos_scale_demo.db')
    args = parser.parse_args()
    counts = seed_sqlite(args.db_path)
    print(f'Seeded isolated dataset at {args.db_path}: {counts}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
