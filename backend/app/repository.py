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
            conn = self._memory_conn
        else:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON;')
        return conn

    def _close(self, conn: sqlite3.Connection) -> None:
        if self._memory_conn is None:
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
                  settlement_sla_hours INTEGER NOT NULL,
                  transaction_fee_bps INTEGER NOT NULL,
                  supported_rails TEXT NOT NULL,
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
                ('PROD-SYN-01', 'Starter Checkout', 'Payment Gateway', 199900, 48, 195, 'UPI, Cards, NetBanking', 0),
                ('PROD-SYN-02', 'Growth Orchestrator', 'Smart Routing', 499900, 24, 165, 'UPI, Cards, NetBanking, Wallets', 1),
                ('PROD-SYN-03', 'Enterprise Vault', 'High-Volume Treasury', 1299900, 4, 130, 'UPI, Cards, RTGS, NEFT, International', 1),
                ('PROD-SYN-04', 'Instant UPI Rail', 'Real-Time Settlement', 299900, 1, 95, 'UPI AutoPay, QR, Intent', 0),
                ('PROD-SYN-05', 'Global Payouts Pro', 'Cross-Border Ops', 899900, 12, 175, 'SWIFT, SEPA, ACH, UPI', 1),
            ]
            for idx, (sku, name, cat, price, sla, bps, rails, shield) in enumerate(products, start=1):
                conn.execute(
                    """
                    INSERT INTO products (
                      id, workspace_id, sku, name, category, monthly_price_minor, currency,
                      settlement_sla_hours, transaction_fee_bps, supported_rails, fraud_shield_included, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'INR', ?, ?, ?, ?, ?)
                    """,
                    (
                        f'40000000-0000-4000-8000-{idx:012d}',
                        DEMO_WORKSPACE_ID,
                        sku,
                        name,
                        cat,
                        price,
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
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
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
                clauses.append('t.created_at <= ?')
                params.append(to_iso)
            if search:
                clauses.append('(LOWER(t.reference) LIKE ? OR LOWER(t.customer_label) LIKE ? OR LOWER(COALESCE(t.failure_code, \'\')) LIKE ?)')
                term = f'%{search.strip().lower()}%'
                params.extend([term, term, term])

            where_sql = ' AND '.join(clauses)
            params.extend([max(1, min(limit, 200)), max(0, offset)])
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
                params,
            ).fetchall()
            return [dict(r) for r in rows]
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
                  tk.status AS ticket_status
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

    def list_products(self, workspace_id: str) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                'SELECT * FROM products WHERE workspace_id = ? ORDER BY monthly_price_minor ASC',
                (workspace_id,),
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d['fraud_shield_included'] = bool(d['fraud_shield_included'])
                result.append(d)
            return result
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
            result = []
            for r in rows:
                d = dict(r)
                d['fraud_shield_included'] = bool(d['fraud_shield_included'])
                result.append(d)
            return result
        finally:
            self._close(conn)

    def list_tickets(self, workspace_id: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT
                  tk.*,
                  t.reference AS transaction_reference,
                  t.customer_label,
                  t.amount_minor,
                  t.currency,
                  t.status AS transaction_status,
                  t.failure_code,
                  u.name AS created_by_name
                FROM tickets tk
                JOIN transactions t
                  ON t.workspace_id = tk.workspace_id AND t.id = tk.transaction_id
                JOIN users u ON u.id = tk.created_by
                WHERE tk.workspace_id = ?
                ORDER BY tk.created_at DESC
                """,
                (workspace_id,),
            ).fetchall()
            return [dict(r) for r in rows]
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
                SELECT r.*, u.name AS actor_name, u.email AS actor_email
                FROM runs r
                JOIN users u ON u.id = r.actor_id
                WHERE r.workspace_id = ? AND r.id = ?
                """,
                (workspace_id, run_id),
            ).fetchone()
            if not row:
                return None
            return self._decode_run(dict(row))
        finally:
            self._close(conn)

    def list_runs(self, workspace_id: str, limit: int = 20, offset: int = 0) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT r.*, u.name AS actor_name, u.email AS actor_email
                FROM runs r
                JOIN users u ON u.id = r.actor_id
                WHERE r.workspace_id = ?
                ORDER BY r.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (workspace_id, max(1, min(limit, 100)), max(0, offset)),
            ).fetchall()
            return [self._decode_run(dict(r)) for r in rows]
        finally:
            self._close(conn)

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

    def finish_run(self, workspace_id: str, run_id: str, status: str, result: dict[str, Any]) -> dict[str, Any]:
        conn = self._connect()
        try:
            conn.execute(
                """
                UPDATE runs
                SET status = ?, result_json = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (status, json.dumps(result), workspace_id, run_id),
            )
            conn.commit()
            run = self.get_run(workspace_id, run_id)
            assert run is not None
            return run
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
