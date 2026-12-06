"""SQLite persistence repository mirroring the Supabase PostgreSQL schema."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEMO_WORKSPACE_ID = '00000000-0000-4000-8000-000000000001'
ISOLATED_WORKSPACE_ID = '00000000-0000-4000-8000-000000000002'

DEMO_USERS = [
    {
        'id': '10000000-0000-4000-8000-000000000001',
        'email': 'admin@intentos.local',
        'name': 'Aarav Mehta (Admin)',
        'workspace_id': DEMO_WORKSPACE_ID,
        'role': 'admin',
    },
    {
        'id': '10000000-0000-4000-8000-000000000002',
        'email': 'operator@intentos.local',
        'name': 'Priya Nair (Operator)',
        'workspace_id': DEMO_WORKSPACE_ID,
        'role': 'operator',
    },
    {
        'id': '10000000-0000-4000-8000-000000000003',
        'email': 'viewer@intentos.local',
        'name': 'Rohan Verma (Viewer)',
        'workspace_id': DEMO_WORKSPACE_ID,
        'role': 'viewer',
    },
    {
        'id': '10000000-0000-4000-8000-000000000004',
        'email': 'isolated@intentos.local',
        'name': 'Maya Lin (Isolated Org)',
        'workspace_id': ISOLATED_WORKSPACE_ID,
        'role': 'operator',
    },
]


def _utc_iso(dt: datetime | None = None) -> str:
    value = dt or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


class DuplicateTicketError(Exception):
    """Raised when a ticket already exists for a workspace + transaction."""


class Repository:
    """Thread-safe SQLite repository aligned with the Supabase schema."""

    def __init__(self, db_path: str | None = None) -> None:
        raw_path = db_path or os.getenv('INTENTOS_DB_PATH', 'data/intentos.db')
        self.db_path = raw_path
        if raw_path != ':memory:':
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn: sqlite3.Connection | None = None
        self._lock = threading.RLock()
        if raw_path == ':memory:':
            self._memory_conn = sqlite3.connect(':memory:', check_same_thread=False)
            self._memory_conn.row_factory = sqlite3.Row
        self._init_schema()
        self._seed_if_empty()

    def _connect(self) -> sqlite3.Connection:
        if self._memory_conn is not None:
            self._lock.acquire()
            conn = self._memory_conn
        else:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON;')
        return conn

    def _close(self, conn: sqlite3.Connection) -> None:
        if self._memory_conn is not None:
            self._lock.release()
        else:
            conn.close()

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workspaces (
                  id TEXT PRIMARY KEY,
                  name TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                  id TEXT PRIMARY KEY,
                  email TEXT NOT NULL UNIQUE,
                  name TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memberships (
                  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
                  user_id TEXT NOT NULL REFERENCES users(id),
                  role TEXT NOT NULL CHECK (role IN ('viewer', 'operator', 'admin')),
                  PRIMARY KEY (workspace_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS transactions (
                  id TEXT PRIMARY KEY,
                  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
                  reference TEXT NOT NULL,
                  customer_label TEXT NOT NULL,
                  amount_minor INTEGER NOT NULL CHECK (amount_minor >= 0),
                  currency TEXT NOT NULL DEFAULT 'INR',
                  status TEXT NOT NULL CHECK (status IN ('failed', 'succeeded', 'pending')),
                  failure_code TEXT,
                  failure_detail TEXT,
                  created_at TEXT NOT NULL,
                  UNIQUE (workspace_id, reference),
                  UNIQUE (workspace_id, id)
                );

                CREATE TABLE IF NOT EXISTS tickets (
                  id TEXT PRIMARY KEY,
                  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
                  transaction_id TEXT NOT NULL,
                  summary TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
                  created_by TEXT NOT NULL REFERENCES users(id),
                  created_at TEXT NOT NULL,
                  FOREIGN KEY (workspace_id, transaction_id) REFERENCES transactions(workspace_id, id),
                  UNIQUE (workspace_id, transaction_id)
                );

                CREATE TABLE IF NOT EXISTS runs (
                  id TEXT PRIMARY KEY,
                  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
                  actor_id TEXT NOT NULL REFERENCES users(id),
                  intent_json TEXT NOT NULL,
                  plan_json TEXT NOT NULL,
                  plan_hash TEXT NOT NULL,
                  status TEXT NOT NULL CHECK (status IN ('planned', 'approved', 'running', 'completed', 'failed', 'blocked', 'cancelled')),
                  approved_by TEXT REFERENCES users(id),
                  approved_at TEXT,
                  expires_at TEXT,
                  idempotency_key TEXT,
                  result_json TEXT NOT NULL DEFAULT '{}',
                  created_at TEXT NOT NULL,
                  UNIQUE (workspace_id, idempotency_key)
                );

                CREATE TABLE IF NOT EXISTS run_events (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  run_id TEXT NOT NULL REFERENCES runs(id),
                  action TEXT NOT NULL,
                  status TEXT NOT NULL,
                  detail_json TEXT NOT NULL DEFAULT '{}',
                  created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS products (
                  id TEXT PRIMARY KEY,
                  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
                  sku TEXT NOT NULL,
                  name TEXT NOT NULL,
                  category TEXT NOT NULL,
                  monthly_price_minor INTEGER NOT NULL CHECK (monthly_price_minor >= 0),
                  currency TEXT NOT NULL DEFAULT 'INR',
                  availability TEXT NOT NULL DEFAULT 'in_stock',
                  stock_quantity INTEGER NOT NULL DEFAULT 10,
                  description TEXT NOT NULL DEFAULT '',
                  specs_json TEXT NOT NULL DEFAULT '{}',
                  settlement_sla_hours INTEGER NOT NULL DEFAULT 24,
                  transaction_fee_bps INTEGER NOT NULL DEFAULT 0,
                  supported_rails TEXT NOT NULL DEFAULT '',
                  fraud_shield_included INTEGER NOT NULL DEFAULT 0,
                  created_at TEXT NOT NULL,
                  UNIQUE (workspace_id, sku)
                );
                """
            )
            conn.commit()
        finally:
            self._close(conn)

    def _seed_if_empty(self) -> None:
        conn = self._connect()
        try:
            existing = conn.execute('SELECT COUNT(*) FROM workspaces').fetchone()[0]
            if existing > 0:
                return

            conn.execute(
                'INSERT INTO workspaces (id, name) VALUES (?, ?)',
                (DEMO_WORKSPACE_ID, 'SpectoV Demo Payments'),
            )
            conn.execute(
                'INSERT INTO workspaces (id, name) VALUES (?, ?)',
                (ISOLATED_WORKSPACE_ID, 'Isolated Sandbox Org'),
            )

            for user in DEMO_USERS:
                conn.execute(
                    'INSERT INTO users (id, email, name) VALUES (?, ?, ?)',
                    (user['id'], user['email'], user['name']),
                )
                conn.execute(
                    'INSERT INTO memberships (workspace_id, user_id, role) VALUES (?, ?, ?)',
                    (user['workspace_id'], user['id'], user['role']),
                )

            now = datetime.now(timezone.utc)
            synthetic_rows = [
                # 10 failed transactions (7 within last 7 days, 3 older)
                ('PAY-SYN-1001', 'Apex Cloud Retail (Synthetic)', 249900, 'failed', 'gateway_timeout', 'Upstream processor timed out after 12s during capture.', 1),
                ('PAY-SYN-1002', 'Northstar Logistics (Synthetic)', 89500, 'failed', 'insufficient_funds', 'Issuer declined debit due to insufficient balance.', 2),
                ('PAY-SYN-1003', 'BluePeak SaaS (Synthetic)', 499900, 'failed', 'suspected_fraud', 'Velocity rule triggered manual review threshold.', 2),
                ('PAY-SYN-1004', 'Kiteworks Studio (Synthetic)', 125000, 'failed', 'expired_card', 'Stored mandate card expired prior to settlement.', 3),
                ('PAY-SYN-1005', 'Orbit Hardware (Synthetic)', 310000, 'failed', 'duplicate_attempt', 'Idempotency collision detected on retry window.', 4),
                ('PAY-SYN-1006', 'Verve Diagnostics (Synthetic)', 175000, 'failed', 'gateway_timeout', 'Settlement bridge returned 504 during batch close.', 5),
                ('PAY-SYN-1007', 'Lumen Energy (Synthetic)', 640000, 'failed', 'insufficient_funds', 'Corporate account balance below invoice total.', 6),
                ('PAY-SYN-1008', 'Cedar Foods (Synthetic)', 92000, 'failed', 'expired_card', 'Virtual card token expired before capture.', 10),
                ('PAY-SYN-1009', 'Pulse Media (Synthetic)', 415000, 'failed', 'suspected_fraud', 'Geo-mismatch flag raised by risk engine.', 14),
                ('PAY-SYN-1010', 'Harbor Freight Co (Synthetic)', 288000, 'failed', 'duplicate_attempt', 'Repeated authorization request within 30 seconds.', 19),
                # 11 succeeded transactions
                ('PAY-SYN-1011', 'Solstice Labs (Synthetic)', 199900, 'succeeded', None, None, 1),
                ('PAY-SYN-1012', 'Nimbus Mobility (Synthetic)', 540000, 'succeeded', None, None, 2),
                ('PAY-SYN-1013', 'Kestrel Bio (Synthetic)', 325000, 'succeeded', None, None, 3),
                ('PAY-SYN-1014', 'Atlas Commerce (Synthetic)', 149000, 'succeeded', None, None, 5),
                ('PAY-SYN-1015', 'Beacon Edu (Synthetic)', 88000, 'succeeded', None, None, 7),
                ('PAY-SYN-1016', 'Sierra FinOps (Synthetic)', 710000, 'succeeded', None, None, 9),
                ('PAY-SYN-1017', 'Canyon Robotics (Synthetic)', 430000, 'succeeded', None, None, 12),
                ('PAY-SYN-1018', 'Driftwood Supply (Synthetic)', 210000, 'succeeded', None, None, 16),
                ('PAY-SYN-1019', 'Aether Telecom (Synthetic)', 365000, 'succeeded', None, None, 21),
                ('PAY-SYN-1020', 'Meridian Health (Synthetic)', 590000, 'succeeded', None, None, 25),
                ('PAY-SYN-1021', 'Cobalt Transit (Synthetic)', 155000, 'succeeded', None, None, 28),
                ('PAY-SYN-1025', 'PrevMonth Alpha (Synthetic)', 420000, 'succeeded', None, None, 35),
                ('PAY-SYN-1026', 'PrevMonth Beta (Synthetic)', 195000, 'failed', 'gateway_timeout', 'Timeout in previous calendar month.', 38),
                # 3 pending transactions
                ('PAY-SYN-1022', 'Zenith Apparel (Synthetic)', 112000, 'pending', None, None, 0),
                ('PAY-SYN-1023', 'Vector Analytics (Synthetic)', 275000, 'pending', None, None, 0),
                ('PAY-SYN-1024', 'Nova Freight (Synthetic)', 184000, 'pending', None, None, 1),
            ]

            tx_ids_by_ref: dict[str, str] = {}
            for idx, (ref, label, amount, status, f_code, f_detail, days_ago) in enumerate(synthetic_rows, start=1):
                tx_id = f'20000000-0000-4000-8000-{idx:012d}'
                tx_ids_by_ref[ref] = tx_id
                created_at = _utc_iso(now - timedelta(days=days_ago, hours=idx % 6))
                conn.execute(
                    """
                    INSERT INTO transactions (
                      id, workspace_id, reference, customer_label, amount_minor, currency, status, failure_code, failure_detail, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'INR', ?, ?, ?, ?)
                    """,
                    (tx_id, DEMO_WORKSPACE_ID, ref, label, amount, status, f_code, f_detail, created_at),
                )

            # Isolated workspace transactions for cross-workspace authorization tests
            conn.execute(
                """
                INSERT INTO transactions (
                  id, workspace_id, reference, customer_label, amount_minor, currency, status, failure_code, failure_detail, created_at
                ) VALUES (?, ?, ?, ?, ?, 'INR', ?, ?, ?, ?)
                """,
                (
                    '20000000-0000-4000-8000-000000000901',
                    ISOLATED_WORKSPACE_ID,
                    'ISO-SYN-9001',
                    'Isolated Tenant Alpha (Synthetic)',
                    330000,
                    'failed',
                    'gateway_timeout',
                    'Isolated workspace test record.',
                    _utc_iso(now - timedelta(days=1)),
                ),
            )

            # Pre-existing tickets on 3 failed transactions (leaving 7 unresolved failed payments)
            operator_id = DEMO_USERS[1]['id']
            pre_tickets = [
                ('PAY-SYN-1002', 'open', 'Follow up with Northstar Logistics on insufficient funds.'),
                ('PAY-SYN-1004', 'open', 'Request updated mandate card from Kiteworks Studio.'),
                ('PAY-SYN-1008', 'resolved', 'Customer replaced expired virtual card.'),
            ]
            for idx, (ref, t_status, summary) in enumerate(pre_tickets, start=1):
                conn.execute(
                    """
                    INSERT INTO tickets (id, workspace_id, transaction_id, summary, status, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f'30000000-0000-4000-8000-{idx:012d}',
                        DEMO_WORKSPACE_ID,
                        tx_ids_by_ref[ref],
                        summary,
                        t_status,
                        operator_id,
                        _utc_iso(now - timedelta(hours=idx * 4)),
                    ),
                )

            products = [
                ('LAP-SYN-01', 'AeroBook 14 Lite (Synthetic)', 'Laptop', 5499900, 'in_stock', 22, 'Lightweight operations ultrabook for finance teams.', {'ram': '16GB', 'storage': '512GB SSD', 'processor': 'Core Ultra 5'}, 24, 0, 'Corporate Procurement', 1),
                ('LAP-SYN-02', 'Vortex Pro 15 (Synthetic)', 'Laptop', 6899900, 'in_stock', 15, 'High-memory workstation for ledger reconciliation.', {'ram': '16GB', 'storage': '1TB SSD', 'processor': 'Ryzen 7 7840U'}, 24, 0, 'Corporate Procurement', 1),
                ('LAP-SYN-03', 'ThinkSlate M3 (Synthetic)', 'Laptop', 7499900, 'limited', 6, 'Long-battery business laptop with hardware TPM.', {'ram': '24GB', 'storage': '512GB SSD', 'processor': 'Core Ultra 7'}, 24, 0, 'Corporate Procurement', 1),
                ('LAP-SYN-04', 'ZenDesk Air 13 (Synthetic)', 'Laptop', 4999900, 'in_stock', 30, 'Entry-level analyst laptop with matte anti-glare panel.', {'ram': '8GB', 'storage': '512GB SSD', 'processor': 'Core i5-1335U'}, 24, 0, 'Corporate Procurement', 0),
                ('LAP-SYN-05', 'PulseBook 14 (Synthetic)', 'Laptop', 7850000, 'in_stock', 11, 'Developer-grade laptop with dual Thunderbolt ports.', {'ram': '32GB', 'storage': '1TB SSD', 'processor': 'Ryzen 7 Pro'}, 24, 0, 'Corporate Procurement', 1),
                ('LAP-SYN-06', 'Titan Studio 16 (Synthetic)', 'Laptop', 11899900, 'in_stock', 5, 'Flagship 16-inch workstation for data engineering.', {'ram': '32GB', 'storage': '2TB SSD', 'processor': 'Core Ultra 9'}, 24, 0, 'Corporate Procurement', 1),
                ('PGW-SYN-01', 'Starter Checkout', 'Payment Gateway', 199900, 'in_stock', 100, 'Standard checkout link and hosted payment page.', {'uptime_sla': '99.9%'}, 48, 195, 'UPI, Cards, NetBanking', 0),
                ('PGW-SYN-02', 'Growth Orchestrator', 'Payment Gateway', 499900, 'in_stock', 100, 'Smart multi-acquirer routing with auto-retries.', {'uptime_sla': '99.95%'}, 24, 165, 'UPI, Cards, NetBanking, Wallets', 1),
                ('PGW-SYN-03', 'Instant UPI Rail', 'Payment Gateway', 299900, 'in_stock', 100, 'Zero-MDR UPI Intent and AutoPay mandates.', {'uptime_sla': '99.95%'}, 1, 95, 'UPI AutoPay, QR, Intent', 0),
                ('PGW-SYN-04', 'Subscription Billing Core', 'Payment Gateway', 399900, 'in_stock', 100, 'Recurring card & e-mandate billing engine.', {'dunning': 'Automated'}, 24, 180, 'Cards, eNACH, UPI', 1),
                ('PGW-SYN-05', 'Omnichannel Link Hub', 'Payment Gateway', 249900, 'limited', 18, 'Shareable payment links over SMS and WhatsApp.', {'expiry_rules': 'Custom'}, 24, 190, 'UPI, Cards', 0),
                ('PGW-SYN-06', 'Enterprise Gateway Mesh', 'Payment Gateway', 999900, 'in_stock', 50, 'Dedicated VPC gateway with custom acquirer weights.', {'uptime_sla': '99.99%'}, 4, 125, 'UPI, Cards, NetBanking, International', 1),
                ('TRS-SYN-01', 'Enterprise Vault', 'Treasury & Payouts', 1299900, 'in_stock', 40, 'Automated treasury sweeps and T+0 payouts.', {'rails': 'RTGS, NEFT, IMPS'}, 4, 130, 'UPI, Cards, RTGS, NEFT, International', 1),
                ('TRS-SYN-02', 'Global Payouts Pro', 'Treasury & Payouts', 899900, 'in_stock', 35, 'Cross-border vendor payouts with FX lock.', {'currencies': '28+'}, 12, 175, 'SWIFT, SEPA, ACH, UPI', 1),
                ('TRS-SYN-03', 'Escrow Ledger Lite', 'Treasury & Payouts', 599900, 'in_stock', 25, 'Split-settlement marketplace escrow accounts.', {'split_rules': 'Up to 20'}, 24, 150, 'IMPS, NEFT, UPI', 0),
                ('TRS-SYN-04', 'Payroll Disbursal API', 'Treasury & Payouts', 449900, 'in_stock', 60, 'Bulk salary and contractor payouts with TDS tags.', {'batch_limit': '10,000 rows'}, 6, 110, 'IMPS, NEFT', 1),
                ('TRS-SYN-05', 'Reconciliation Engine', 'Treasury & Payouts', 649900, 'limited', 9, 'Automated UTR matching against bank statements.', {'auto_match': '99.2%'}, 12, 0, 'Bank Feeds, SFTP', 1),
                ('TRS-SYN-06', 'Instant Refund Desk', 'Treasury & Payouts', 349900, 'in_stock', 45, 'Source-to-source instant refund orchestration.', {'sla': 'Under 60s'}, 1, 85, 'UPI, IMPS, Cards', 1),
                ('POS-SYN-01', 'Pocket Tap Terminal', 'POS & Hardware', 899900, 'in_stock', 40, 'NFC tap-to-pay reader with 4G eSIM.', {'battery': '48h'}, 24, 150, 'NFC, Chip, UPI QR', 0),
                ('POS-SYN-02', 'Smart Countertop Pro', 'POS & Hardware', 1499900, 'in_stock', 18, 'Dual-screen Android POS with thermal printer.', {'printer': '58mm thermal'}, 24, 140, 'NFC, Chip, Magstripe, UPI QR', 1),
                ('POS-SYN-03', 'Dynamic QR Soundbox', 'POS & Hardware', 249900, 'in_stock', 85, 'Voice-confirmed dynamic UPI QR counter unit.', {'audio': '8W speaker'}, 1, 0, 'UPI QR', 0),
                ('POS-SYN-04', 'Kiosk Self-Pay 21', 'POS & Hardware', 4299900, 'preorder', 4, '21-inch retail self-checkout payment kiosk.', {'display': '21-inch FHD'}, 24, 135, 'NFC, UPI QR, Cards', 1),
                ('POS-SYN-05', 'Fleet Fuel Terminal', 'POS & Hardware', 1999900, 'limited', 7, 'Ruggedized IP65 outdoor payment terminal.', {'rating': 'IP65'}, 24, 160, 'NFC, Chip, Fleet Card', 1),
                ('POS-SYN-06', 'SoftPOS Android SDK', 'POS & Hardware', 149900, 'in_stock', 200, 'Turn NFC Android phones into contactless terminals.', {'certification': 'PCI MPoC'}, 24, 145, 'NFC Tap-to-Pay', 1),
            ]
            for idx, (sku, name, cat, price, avail, stock, desc, specs, sla, bps, rails, shield) in enumerate(products, start=1):
                conn.execute(
                    """
                    INSERT INTO products (
                      id, workspace_id, sku, name, category, monthly_price_minor, currency,
                      availability, stock_quantity, description, specs_json,
                      settlement_sla_hours, transaction_fee_bps, supported_rails, fraud_shield_included, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'INR', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f'40000000-0000-4000-8000-{idx:012d}',
                        DEMO_WORKSPACE_ID,
                        sku,
                        name,
                        cat,
                        price,
                        avail,
                        stock,
                        desc,
                        json.dumps(specs),
                        sla,
                        bps,
                        rails,
                        shield,
                        _utc_iso(now - timedelta(days=idx)),
                    ),
                )

            conn.commit()
        finally:
            self._close(conn)

    # --- Users & Memberships ---

    def list_demo_users(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT u.id, u.email, u.name, m.workspace_id, m.role, w.name AS workspace_name
                FROM users u
                JOIN memberships m ON m.user_id = u.id
                JOIN workspaces w ON w.id = m.workspace_id
                ORDER BY w.id, CASE m.role WHEN 'admin' THEN 1 WHEN 'operator' THEN 2 ELSE 3 END
                """
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            self._close(conn)

    def get_user_membership(self, user_id: str, workspace_id: str | None = None) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            if workspace_id:
                row = conn.execute(
                    """
                    SELECT u.id, u.email, u.name, m.workspace_id, m.role, w.name AS workspace_name
                    FROM users u
                    JOIN memberships m ON m.user_id = u.id
                    JOIN workspaces w ON w.id = m.workspace_id
                    WHERE u.id = ? AND m.workspace_id = ?
                    """,
                    (user_id, workspace_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT u.id, u.email, u.name, m.workspace_id, m.role, w.name AS workspace_name
                    FROM users u
                    JOIN memberships m ON m.user_id = u.id
                    JOIN workspaces w ON w.id = m.workspace_id
                    WHERE u.id = ?
                    LIMIT 1
                    """,
                    (user_id,),
                ).fetchone()
            return dict(row) if row else None
        finally:
            self._close(conn)

    # --- Transactions ---

    def list_transactions(
        self,
        workspace_id: str,
        status: str | None = None,
        from_iso: str | None = None,
        to_iso: str | None = None,
        search: str | None = None,
        unresolved_only: bool = False,
        min_amount_minor: int | None = None,
        max_amount_minor: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        rows, _ = self.list_transactions_with_count(
            workspace_id,
            status=status,
            from_iso=from_iso,
            to_iso=to_iso,
            search=search,
            unresolved_only=unresolved_only,
            min_amount_minor=min_amount_minor,
            max_amount_minor=max_amount_minor,
            limit=limit,
            offset=offset,
        )
        return rows

    def list_transactions_with_count(
        self,
        workspace_id: str,
        status: str | None = None,
        from_iso: str | None = None,
        to_iso: str | None = None,
        search: str | None = None,
        unresolved_only: bool = False,
        min_amount_minor: int | None = None,
        max_amount_minor: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        conn = self._connect()
        try:
            clauses = ['t.workspace_id = ?']
            params: list[Any] = [workspace_id]
            if unresolved_only:
                clauses.append("t.status = 'failed'")
                clauses.append('tk.id IS NULL')
            elif status and status != 'all':
                clauses.append('t.status = ?')
                params.append(status)
            if from_iso:
                clauses.append('t.created_at >= ?')
                params.append(from_iso)
            if to_iso:
                clauses.append('t.created_at < ?')
                params.append(to_iso)
            if min_amount_minor is not None:
                clauses.append('t.amount_minor >= ?')
                params.append(min_amount_minor)
            if max_amount_minor is not None:
                clauses.append('t.amount_minor <= ?')
                params.append(max_amount_minor)
            if search:
                clauses.append('(LOWER(t.reference) LIKE ? OR LOWER(t.customer_label) LIKE ? OR LOWER(COALESCE(t.failure_code, \'\')) LIKE ?)')
                term = f'%{search.strip().lower()}%'
                params.extend([term, term, term])

            where_sql = ' AND '.join(clauses)
            total_count = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM transactions t
                    LEFT JOIN tickets tk
                      ON tk.workspace_id = t.workspace_id AND tk.transaction_id = t.id
                    WHERE {where_sql}
                    """,
                    params,
                ).fetchone()[0]
            )
            page_params = [*params, max(1, min(limit, 200)), max(0, offset)]
            rows = conn.execute(
                f"""
                SELECT
                  t.*,
                  tk.id AS ticket_id,
                  tk.status AS ticket_status
                FROM transactions t
                LEFT JOIN tickets tk
                  ON tk.workspace_id = t.workspace_id AND tk.transaction_id = t.id
                WHERE {where_sql}
                ORDER BY t.created_at DESC, t.reference ASC
                LIMIT ? OFFSET ?
                """,
                page_params,
            ).fetchall()
            return [dict(r) for r in rows], total_count
        finally:
            self._close(conn)

    def get_transaction(self, workspace_id: str, transaction_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT
                  t.*,
                  tk.id AS ticket_id,
                  tk.status AS ticket_status,
                  tk.summary AS ticket_summary
                FROM transactions t
                LEFT JOIN tickets tk
                  ON tk.workspace_id = t.workspace_id AND tk.transaction_id = t.id
                WHERE t.workspace_id = ? AND t.id = ?
                """,
                (workspace_id, transaction_id),
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close(conn)

    def get_transaction_by_reference(self, workspace_id: str, reference: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT
                  t.*,
                  tk.id AS ticket_id,
                  tk.status AS ticket_status,
                  tk.summary AS ticket_summary
                FROM transactions t
                LEFT JOIN tickets tk
                  ON tk.workspace_id = t.workspace_id AND tk.transaction_id = t.id
                WHERE t.workspace_id = ? AND UPPER(t.reference) = UPPER(?)
                """,
                (workspace_id, reference.strip()),
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close(conn)

    # --- Tickets ---

    @staticmethod
    def _decode_product(row: dict[str, Any]) -> dict[str, Any]:
        row['fraud_shield_included'] = bool(row.get('fraud_shield_included'))
        raw_specs = row.pop('specs_json', '{}')
        row['specs'] = json.loads(raw_specs) if isinstance(raw_specs, str) else (raw_specs or {})
        return row

    def list_products(
        self,
        workspace_id: str,
        category: str | None = None,
        max_price_minor: int | None = None,
        availability: str | None = None,
        search: str | None = None,
        sort_by: str = 'price_asc',
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            clauses = ['workspace_id = ?']
            params: list[Any] = [workspace_id]
            if category and category != 'all':
                clauses.append('LOWER(category) = LOWER(?)')
                params.append(category.strip())
            if max_price_minor is not None:
                clauses.append('monthly_price_minor <= ?')
                params.append(max_price_minor)
            if availability and availability != 'all':
                clauses.append('availability = ?')
                params.append(availability)
            if search and search.strip():
                term = f'%{search.strip().lower()}%'
                clauses.append('(LOWER(name) LIKE ? OR LOWER(sku) LIKE ? OR LOWER(description) LIKE ?)')
                params.extend([term, term, term])
            order_sql = 'monthly_price_minor ASC, name ASC'
            if sort_by == 'price_desc':
                order_sql = 'monthly_price_minor DESC, name ASC'
            elif sort_by == 'name':
                order_sql = 'name ASC'
            where_sql = ' AND '.join(clauses)
            params.extend([max(1, min(limit, 200)), max(0, offset)])
            rows = conn.execute(
                f'SELECT * FROM products WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?',
                params,
            ).fetchall()
            return [self._decode_product(dict(r)) for r in rows]
        finally:
            self._close(conn)

    def get_product(self, workspace_id: str, product_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                'SELECT * FROM products WHERE workspace_id = ? AND id = ?',
                (workspace_id, product_id),
            ).fetchone()
            return self._decode_product(dict(row)) if row else None
        finally:
            self._close(conn)

    def get_products_by_ids(self, workspace_id: str, product_ids: list[str]) -> list[dict[str, Any]]:
        if not product_ids:
            return []
        conn = self._connect()
        try:
            placeholders = ','.join('?' for _ in product_ids)
            rows = conn.execute(
                f'SELECT * FROM products WHERE workspace_id = ? AND id IN ({placeholders})',
                (workspace_id, *product_ids),
            ).fetchall()
            return [self._decode_product(dict(r)) for r in rows]
        finally:
            self._close(conn)

    def list_tickets(
        self,
        workspace_id: str,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        rows, _ = self._read_tickets(workspace_id, status, search, limit, offset)
        return rows

    def list_tickets_with_count(
        self,
        workspace_id: str,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        *,
        ticket_ids: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        rows, count = self._read_tickets(
            workspace_id, status, search, limit, 0, include_count=True, ticket_ids=ticket_ids,
        )
        assert count is not None
        return rows, count

    def _read_tickets(
        self,
        workspace_id: str,
        status: str | None,
        search: str | None,
        limit: int,
        offset: int,
        *,
        include_count: bool = False,
        ticket_ids: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], int | None]:
        conn = self._connect()
        try:
            clauses = ['tk.workspace_id = ?']
            params: list[Any] = [workspace_id]
            if status and status != 'all':
                clauses.append('tk.status = ?')
                params.append(status)
            if search and search.strip():
                term = search.strip().lower()
                clauses.append('(' + ' OR '.join(
                    f'INSTR(LOWER({column}), ?) > 0'
                    for column in ('t.reference', 'tk.summary', 't.customer_label', 't.failure_code')
                ) + ')')
                params.extend([term] * 4)
            if ticket_ids is not None:
                if not ticket_ids:
                    return [], 0
                clauses.append('tk.id IN (' + ','.join('?' for _ in ticket_ids) + ')')
                params.extend(ticket_ids)
            where_sql = ' AND '.join(clauses)
            from_sql = """
                FROM tickets tk
                JOIN transactions t
                  ON t.workspace_id = tk.workspace_id AND t.id = tk.transaction_id
                JOIN users u ON u.id = tk.created_by
            """
            count = None
            if include_count:
                conn.execute('BEGIN')
                count = int(conn.execute(f"SELECT COUNT(*) {from_sql} WHERE {where_sql}", params).fetchone()[0])
            page_params = [*params, max(1, min(limit, 200)), max(0, offset)]
            rows = conn.execute(
                f"""
                SELECT
                  tk.*,
                  t.reference AS transaction_reference,
                  t.customer_label,
                  t.amount_minor,
                  t.currency,
                  t.status AS transaction_status,
                  t.failure_code,
                  u.name AS created_by_name
                {from_sql}
                WHERE {where_sql}
                ORDER BY tk.created_at DESC, tk.id ASC
                LIMIT ? OFFSET ?
                """,
                page_params,
            ).fetchall()
            return [dict(r) for r in rows], count
        finally:
            if include_count and conn.in_transaction:
                conn.rollback()
            self._close(conn)

    def update_ticket_status(
        self, workspace_id: str, ticket_id: str, status: str, *, expected_status: str | None = None
    ) -> dict[str, Any] | None:
        with self._lock:
            conn = self._connect()
            try:
                query = 'UPDATE tickets SET status = ? WHERE workspace_id = ? AND id = ?'
                params = (status, workspace_id, ticket_id)
                if expected_status is not None:
                    query += ' AND status = ?'
                    params += (expected_status,)
                cur = conn.execute(query, params)
                conn.commit()
                if cur.rowcount == 0:
                    return None
                return self.get_ticket(workspace_id, ticket_id)
            finally:
                self._close(conn)

    def get_ticket_by_transaction(self, workspace_id: str, transaction_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT tk.*, t.reference AS transaction_reference, t.failure_code
                FROM tickets tk
                JOIN transactions t
                  ON t.workspace_id = tk.workspace_id AND t.id = tk.transaction_id
                WHERE tk.workspace_id = ? AND tk.transaction_id = ?
                """,
                (workspace_id, transaction_id),
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close(conn)

    def get_ticket(self, workspace_id: str, ticket_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT tk.*, t.reference AS transaction_reference, t.failure_code
                FROM tickets tk
                JOIN transactions t
                  ON t.workspace_id = tk.workspace_id AND t.id = tk.transaction_id
                WHERE tk.workspace_id = ? AND tk.id = ?
                """,
                (workspace_id, ticket_id),
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close(conn)

    def create_ticket(
        self,
        workspace_id: str,
        transaction_id: str,
        created_by: str,
        summary: str,
    ) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                ticket_id = str(uuid.uuid4())
                now_iso = _utc_iso()
                try:
                    conn.execute(
                        """
                        INSERT INTO tickets (id, workspace_id, transaction_id, summary, status, created_by, created_at)
                        VALUES (?, ?, ?, ?, 'open', ?, ?)
                        """,
                        (ticket_id, workspace_id, transaction_id, summary, created_by, now_iso),
                    )
                    conn.commit()
                except sqlite3.IntegrityError as exc:
                    conn.rollback()
                    raise DuplicateTicketError('Ticket already exists for this transaction.') from exc
                created = self.get_ticket(workspace_id, ticket_id)
                assert created is not None
                return created
            finally:
                self._close(conn)

    # --- Runs & Run Events ---

    def create_run(
        self,
        workspace_id: str,
        actor_id: str,
        intent: dict[str, Any],
        plan: dict[str, Any],
        plan_hash: str,
        status: str,
        expires_at: str,
    ) -> dict[str, Any]:
        conn = self._connect()
        try:
            run_id = str(uuid.uuid4())
            now_iso = _utc_iso()
            conn.execute(
                """
                INSERT INTO runs (
                  id, workspace_id, actor_id, intent_json, plan_json, plan_hash, status, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    workspace_id,
                    actor_id,
                    json.dumps(intent),
                    json.dumps(plan),
                    plan_hash,
                    status,
                    expires_at,
                    now_iso,
                ),
            )
            conn.commit()
            run = self.get_run(workspace_id, run_id)
            assert run is not None
            return run
        finally:
            self._close(conn)

    def get_run(self, workspace_id: str, run_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT r.*, u.name AS actor_name, u.email AS actor_email, m.role AS actor_role
                FROM runs r
                JOIN users u ON u.id = r.actor_id
                LEFT JOIN memberships m ON m.workspace_id = r.workspace_id AND m.user_id = r.actor_id
                WHERE r.workspace_id = ? AND r.id = ?
                """,
                (workspace_id, run_id),
            ).fetchone()
            if not row:
                return None
            return self._decode_run(dict(row))
        finally:
            self._close(conn)

    def list_workspace_members(self, workspace_id: str) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT u.id AS user_id, u.email, u.name, m.role
                FROM memberships m
                JOIN users u ON u.id = m.user_id
                WHERE m.workspace_id = ?
                ORDER BY m.role ASC, u.name ASC
                """,
                (workspace_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            self._close(conn)

    def list_runs_with_count(
        self,
        workspace_id: str,
        actor_id: str | None = None,
        status: str | None = None,
        source: str | None = None,
        objective: str | None = None,
        search: str | None = None,
        from_iso: str | None = None,
        to_iso: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        conn = self._connect()
        try:
            clauses = ['r.workspace_id = ?']
            params: list[Any] = [workspace_id]
            if actor_id:
                clauses.append('r.actor_id = ?')
                params.append(actor_id)
            if status and status != 'all':
                clauses.append('r.status = ?')
                params.append(status)
            if source == 'manual':
                clauses.append("json_extract(r.intent_json, '$.objective') LIKE 'manual_%'")
            elif source == 'intent':
                clauses.append("COALESCE(json_extract(r.intent_json, '$.objective'), '') NOT LIKE 'manual_%'")
            if objective and objective != 'all':
                clauses.append("json_extract(r.intent_json, '$.objective') = ?")
                params.append(objective)
            if search and search.strip():
                term = search.strip().lower()
                clauses.append('(' + ' OR '.join(
                    f'INSTR(LOWER({column}), ?) > 0' for column in (
                        "json_extract(r.intent_json, '$.raw_text')", "json_extract(r.intent_json, '$.objective')",
                        'u.name', 'u.email',
                    )
                ) + ')')
                params.extend([term] * 4)
            if from_iso:
                clauses.append('r.created_at >= ?')
                params.append(from_iso)
            if to_iso:
                clauses.append('r.created_at < ?')
                params.append(to_iso)
            where_sql = ' AND '.join(clauses)
            total = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM runs r
                    JOIN users u ON u.id = r.actor_id
                    WHERE {where_sql}
                    """,
                    params,
                ).fetchone()[0]
            )
            page_params = [*params, max(1, min(limit, 100)), max(0, offset)]
            rows = conn.execute(
                f"""
                SELECT r.*, u.name AS actor_name, u.email AS actor_email, m.role AS actor_role
                FROM runs r
                JOIN users u ON u.id = r.actor_id
                LEFT JOIN memberships m ON m.workspace_id = r.workspace_id AND m.user_id = r.actor_id
                WHERE {where_sql}
                ORDER BY r.created_at DESC, r.id ASC
                LIMIT ? OFFSET ?
                """,
                page_params,
            ).fetchall()
            return [self._decode_run(dict(r)) for r in rows], total
        finally:
            self._close(conn)

    def list_runs(
        self,
        workspace_id: str,
        actor_id: str | None = None,
        status: str | None = None,
        from_iso: str | None = None,
        to_iso: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        rows, _ = self.list_runs_with_count(
            workspace_id,
            actor_id=actor_id,
            status=status,
            from_iso=from_iso,
            to_iso=to_iso,
            limit=limit,
            offset=offset,
        )
        return rows

    def approve_run(self, workspace_id: str, run_id: str, approved_by: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            now_iso = _utc_iso()
            cur = conn.execute(
                """
                UPDATE runs
                SET status = 'approved', approved_by = ?, approved_at = ?
                WHERE workspace_id = ? AND id = ? AND status = 'planned'
                """,
                (approved_by, now_iso, workspace_id, run_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            return self.get_run(workspace_id, run_id)
        finally:
            self._close(conn)

    def transition_run_to_running(
        self,
        workspace_id: str,
        run_id: str,
        expected_statuses: tuple[str, ...],
        idempotency_key: str | None = None,
    ) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            placeholders = ','.join('?' for _ in expected_statuses)
            cur = conn.execute(
                f"""
                UPDATE runs
                SET status = 'running', idempotency_key = COALESCE(?, idempotency_key)
                WHERE workspace_id = ? AND id = ? AND status IN ({placeholders})
                """,
                (idempotency_key, workspace_id, run_id, *expected_statuses),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            return self.get_run(workspace_id, run_id)
        finally:
            self._close(conn)

    def finish_run(
        self, workspace_id: str, run_id: str, status: str, result: dict[str, Any], *, expected_status: str | None = None
    ) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            query = 'UPDATE runs SET status = ?, result_json = ? WHERE workspace_id = ? AND id = ?'
            params = (status, json.dumps(result), workspace_id, run_id)
            if expected_status is not None:
                query += ' AND status = ?'
                params += (expected_status,)
            updated = conn.execute(query, params)
            conn.commit()
            if expected_status is not None and updated.rowcount == 0:
                return None
            run = self.get_run(workspace_id, run_id)
            assert run is not None
            return run
        finally:
            self._close(conn)

    def add_run_events_batch(self, run_id: str, events: list[tuple[str, str, dict[str, Any]]]) -> list[dict[str, Any]]:
        if not events:
            return []
        conn = self._connect()
        try:
            now_iso = _utc_iso()
            inserted_ids: list[int] = []
            for action, ev_status, detail in events:
                cur = conn.execute(
                    """
                    INSERT INTO run_events (run_id, action, status, detail_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (run_id, action, ev_status, json.dumps(detail), now_iso),
                )
                if cur.lastrowid is not None:
                    inserted_ids.append(int(cur.lastrowid))
            conn.commit()
            if not inserted_ids:
                return []
            placeholders = ','.join('?' for _ in inserted_ids)
            rows = conn.execute(
                f'SELECT * FROM run_events WHERE id IN ({placeholders}) ORDER BY id ASC',
                inserted_ids,
            ).fetchall()
            return [self._decode_event(dict(r)) for r in rows]
        finally:
            self._close(conn)

    def add_run_event(self, run_id: str, action: str, status: str, detail: dict[str, Any]) -> dict[str, Any]:
        conn = self._connect()
        try:
            now_iso = _utc_iso()
            cur = conn.execute(
                """
                INSERT INTO run_events (run_id, action, status, detail_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, action, status, json.dumps(detail), now_iso),
            )
            conn.commit()
            row = conn.execute('SELECT * FROM run_events WHERE id = ?', (cur.lastrowid,)).fetchone()
            return self._decode_event(dict(row))
        finally:
            self._close(conn)

    def list_run_events(self, workspace_id: str, run_id: str, verify_ownership: bool = True) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT e.*
                FROM run_events e
                JOIN runs r ON r.id = e.run_id
                WHERE r.workspace_id = ? AND e.run_id = ?
                ORDER BY e.id ASC
                """,
                (workspace_id, run_id),
            ).fetchall()
            return [self._decode_event(dict(r)) for r in rows]
        finally:
            self._close(conn)

    def get_monthly_report_summary(self, workspace_id: str, from_iso: str, to_iso: str) -> dict[str, Any]:
        conn = self._connect()
        try:
            agg = conn.execute(
                """
                SELECT
                  COUNT(*) AS total_transactions,
                  COALESCE(SUM(amount_minor), 0) AS total_amount_minor,
                  COALESCE(SUM(CASE WHEN status = 'succeeded' THEN amount_minor ELSE 0 END), 0) AS succeeded_amount_minor,
                  COALESCE(SUM(CASE WHEN status = 'failed' THEN amount_minor ELSE 0 END), 0) AS failed_amount_minor
                FROM transactions
                WHERE workspace_id = ? AND created_at >= ? AND created_at < ?
                """,
                (workspace_id, from_iso, to_iso),
            ).fetchone()
            status_rows = conn.execute(
                """
                SELECT status, COUNT(*) AS cnt
                FROM transactions
                WHERE workspace_id = ? AND created_at >= ? AND created_at < ?
                GROUP BY status
                """,
                (workspace_id, from_iso, to_iso),
            ).fetchall()
            failure_rows = conn.execute(
                """
                SELECT failure_code, COUNT(*) AS cnt
                FROM transactions
                WHERE workspace_id = ? AND created_at >= ? AND created_at < ?
                  AND status = 'failed' AND failure_code IS NOT NULL
                GROUP BY failure_code
                """,
                (workspace_id, from_iso, to_iso),
            ).fetchall()
            return {
                'total_transactions': int(agg['total_transactions']),
                'total_amount_minor': int(agg['total_amount_minor']),
                'succeeded_amount_minor': int(agg['succeeded_amount_minor']),
                'failed_amount_minor': int(agg['failed_amount_minor']),
                'status_breakdown': {r['status']: int(r['cnt']) for r in status_rows},
                'failure_codes': {r['failure_code']: int(r['cnt']) for r in failure_rows},
            }
        finally:
            self._close(conn)

    def get_overview_metrics(self, workspace_id: str, days: int = 180) -> dict[str, Any]:
        from datetime import timedelta

        now = datetime.now(timezone.utc)
        from_iso = (now - timedelta(days=days)).isoformat()
        to_iso = (now + timedelta(days=1)).isoformat()
        summary = self.get_monthly_report_summary(workspace_id, from_iso, to_iso)
        breakdown = summary.get('status_breakdown') or {}
        total_tx = int(summary.get('total_transactions') or 0)
        failed_tx = int(breakdown.get('failed') or 0)
        succeeded_tx = int(breakdown.get('succeeded') or 0)
        rate = round((succeeded_tx / total_tx) * 100.0, 1) if total_tx > 0 else 0.0

        conn = self._connect()
        try:
            failed_without_tickets = int(
                conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM transactions t
                    LEFT JOIN tickets tk
                      ON tk.workspace_id = t.workspace_id AND tk.transaction_id = t.id
                    WHERE t.workspace_id = ? AND t.status = 'failed'
                      AND t.created_at >= ? AND t.created_at < ?
                      AND tk.id IS NULL
                    """,
                    (workspace_id, from_iso, to_iso),
                ).fetchone()[0]
            )
            open_tickets = int(
                conn.execute(
                    "SELECT COUNT(*) FROM tickets WHERE workspace_id = ? AND status = 'open'",
                    (workspace_id,),
                ).fetchone()[0]
            )
        finally:
            self._close(conn)

        return {
            'workspace_id': workspace_id,
            'period_label': f'Last {days} days (workspace-wide)',
            'total_transactions': total_tx,
            'failed_transactions': failed_tx,
            'succeeded_transactions': succeeded_tx,
            'succeeded_rate_pct': rate,
            'failed_without_tickets': failed_without_tickets,
            'open_tickets': open_tickets,
        }

    @staticmethod
    def _decode_run(row: dict[str, Any]) -> dict[str, Any]:
        row['intent'] = json.loads(row.pop('intent_json'))
        row['plan'] = json.loads(row.pop('plan_json'))
        row['result'] = json.loads(row.pop('result_json') or '{}')
        return row

    @staticmethod
    def _decode_event(row: dict[str, Any]) -> dict[str, Any]:
        row['detail'] = json.loads(row.pop('detail_json') or '{}')
        return row
