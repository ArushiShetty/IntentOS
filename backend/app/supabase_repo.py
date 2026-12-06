"""Supabase PostgreSQL repository using persistent pooled PostgREST connections."""
from __future__ import annotations

import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from app.repository import DuplicateTicketError


def _utc_iso(dt: datetime | None = None) -> str:
    value = dt or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _literal_search(term: str, *, whole_value: bool = False) -> str:
    # PostgreSQL matches this as a literal regex substring. Quote it again for
    # PostgREST's filter grammar, where commas and parentheses delimit clauses.
    pattern = re.sub(r'([\\.^$*+?{}\[\]|()])', r'\\\1', term.strip())
    if whole_value:
        pattern = f'^{pattern}$'
    quoted = pattern.replace('\\', '\\\\').replace('"', '\\"')
    return f'"{quoted}"'


class SupabaseRepository:
    """PostgreSQL-backed repository using Supabase PostgREST with HTTP keep-alive pooling."""

    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self.base_url = supabase_url.rstrip('/') + '/rest/v1'
        self.auth_admin_url = supabase_url.rstrip('/') + '/auth/v1/admin'
        self._actor_cache: dict[str, tuple[float, dict[str, dict[str, Any]]]] = {}
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=10.0,
            limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
            headers={
                'apikey': service_role_key,
                'Authorization': f'Bearer {service_role_key}',
                'Content-Type': 'application/json',
            },
        )

    def _get_actor_directory(self, workspace_id: str) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        cached = self._actor_cache.get(workspace_id)
        if cached and now - cached[0] < 120.0:
            return cached[1]
        mem_resp = self._request(
            'GET',
            '/memberships',
            params=[('workspace_id', f'eq.{workspace_id}'), ('select', 'user_id,role')],
        )
        mem_rows = mem_resp.json() if mem_resp.status_code == 200 else []
        role_by_id = {r['user_id']: r['role'] for r in mem_rows}

        auth_users: dict[str, dict[str, Any]] = {}
        try:
            auth_resp = self._client.get(
                f'{self.auth_admin_url}/users',
                params={'page': '1', 'per_page': '200'},
            )
            if auth_resp.status_code == 200:
                for u in auth_resp.json().get('users', []):
                    uid = u.get('id')
                    if uid in role_by_id:
                        meta = u.get('user_metadata') or {}
                        email = u.get('email') or ''
                        name = str(meta.get('name') or email or uid)
                        auth_users[uid] = {
                            'user_id': uid,
                            'email': email,
                            'name': name,
                            'role': role_by_id[uid],
                        }
        except Exception:
            pass

        for uid, role in role_by_id.items():
            if uid not in auth_users:
                auth_users[uid] = {'user_id': uid, 'email': '', 'name': uid[:8], 'role': role}

        self._actor_cache[workspace_id] = (now, auth_users)
        return auth_users

    def list_workspace_members(self, workspace_id: str) -> list[dict[str, Any]]:
        directory = self._get_actor_directory(workspace_id)
        return sorted(directory.values(), key=lambda m: (m.get('role', ''), m.get('name', '')))

    def _enrich_run_actor(self, run: dict[str, Any], directory: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
        ws_id = run.get('workspace_id', '')
        actor_id = run.get('actor_id', '')
        info = (directory if directory is not None else self._get_actor_directory(ws_id)).get(actor_id)
        if info:
            run['actor_name'] = info.get('name') or info.get('email') or actor_id
            run['actor_email'] = info.get('email') or ''
            run['actor_role'] = info.get('role') or ''
        return run

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, str] | list[tuple[str, str]] | None = None,
        json_body: Any = None,
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        return self._client.request(
            method,
            path,
            params=params,
            json=json_body,
            headers=extra_headers,
        )

    def list_demo_users(self) -> list[dict[str, Any]]:
        return []

    def get_user_membership(self, user_id: str, workspace_id: str | None = None) -> dict[str, Any] | None:
        params: list[tuple[str, str]] = [
            ('user_id', f'eq.{user_id}'),
            ('select', 'workspace_id,role,workspaces(name)'),
            ('limit', '1'),
        ]
        if workspace_id:
            params.append(('workspace_id', f'eq.{workspace_id}'))
        resp = self._request('GET', '/memberships', params=params)
        if resp.status_code != 200:
            return None
        rows = resp.json()
        if not rows:
            return None
        row = rows[0]
        ws = row.get('workspaces') or {}
        return {
            'id': user_id,
            'email': '',
            'name': '',
            'workspace_id': row['workspace_id'],
            'workspace_name': ws.get('name', 'Workspace'),
            'role': row['role'],
        }

    # --- Transactions ---

    @staticmethod
    def _normalize_tx(row: dict[str, Any]) -> dict[str, Any]:
        tickets_rel = row.pop('tickets', None)
        first_ticket = None
        if isinstance(tickets_rel, list) and tickets_rel:
            first_ticket = tickets_rel[0]
        elif isinstance(tickets_rel, dict):
            first_ticket = tickets_rel
        row['ticket_id'] = first_ticket['id'] if first_ticket else None
        row['ticket_status'] = first_ticket['status'] if first_ticket else None
        if first_ticket and 'summary' in first_ticket:
            row['ticket_summary'] = first_ticket['summary']
        return row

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
        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('select', '*,tickets(id,status)'),
            ('order', 'created_at.desc,reference.asc'),
            ('limit', str(max(1, min(limit, 200)))),
            ('offset', str(max(0, offset))),
        ]
        if unresolved_only:
            params.append(('status', 'eq.failed'))
            params.append(('tickets', 'is.null'))
        elif status and status != 'all':
            params.append(('status', f'eq.{status}'))
        if from_iso:
            params.append(('created_at', f'gte.{from_iso}'))
        if to_iso:
            params.append(('created_at', f'lt.{to_iso}'))
        if min_amount_minor is not None:
            params.append(('amount_minor', f'gte.{min_amount_minor}'))
        if max_amount_minor is not None:
            params.append(('amount_minor', f'lte.{max_amount_minor}'))
        if search and search.strip():
            term = _literal_search(search)
            params.append(('or', f'(reference.imatch.{term},customer_label.imatch.{term},failure_code.imatch.{term})'))
        resp = self._request('GET', '/transactions', params=params, extra_headers={'Prefer': 'count=exact'})
        resp.raise_for_status()
        rows = [self._normalize_tx(r) for r in resp.json()]
        if unresolved_only:
            rows = [r for r in rows if not r.get('ticket_id')]
        cr = resp.headers.get('content-range', '')
        total_count = int(cr.split('/')[-1]) if '/' in cr and cr.split('/')[-1].isdigit() else len(rows)
        return rows, total_count

    def get_transaction(self, workspace_id: str, transaction_id: str) -> dict[str, Any] | None:
        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('id', f'eq.{transaction_id}'),
            ('select', '*,tickets(id,status,summary)'),
            ('limit', '1'),
        ]
        resp = self._request('GET', '/transactions', params=params)
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return self._normalize_tx(rows[0]) if rows else None

    def get_transaction_by_reference(self, workspace_id: str, reference: str) -> dict[str, Any] | None:
        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('or', f'(reference.imatch.{_literal_search(reference, whole_value=True)})'),
            ('select', '*,tickets(id,status,summary)'),
            ('limit', '1'),
        ]
        resp = self._request('GET', '/transactions', params=params)
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return self._normalize_tx(rows[0]) if rows else None

    # --- Tickets ---

    @staticmethod
    def _normalize_ticket(row: dict[str, Any]) -> dict[str, Any]:
        tx = row.pop('transactions', None) or {}
        row['transaction_reference'] = tx.get('reference')
        row['customer_label'] = tx.get('customer_label')
        row['amount_minor'] = tx.get('amount_minor')
        row['currency'] = tx.get('currency')
        row['transaction_status'] = tx.get('status')
        row['failure_code'] = tx.get('failure_code')
        return row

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
        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('select', '*,transactions(reference,customer_label,amount_minor,currency,status,failure_code)'),
            ('order', 'created_at.desc,id.asc'),
            ('limit', str(max(1, min(limit, 200)))),
            ('offset', str(max(0, offset))),
        ]
        if status and status != 'all':
            params.append(('status', f'eq.{status}'))
        if search and search.strip():
            term = _literal_search(search)
            params[1] = ('select', params[1][1] + ',payment_match:transactions()')
            params.extend([
                ('payment_match.or', f'(reference.imatch.{term},customer_label.imatch.{term},failure_code.imatch.{term})'),
                ('or', f'(summary.imatch.{term},payment_match.not.is.null)'),
            ])
        if ticket_ids is not None:
            if not ticket_ids:
                return [], 0
            params.append(('id', f'in.({",".join(ticket_ids)})'))
        headers = {'Prefer': 'count=exact'} if include_count else None
        resp = self._request('GET', '/tickets', params=params, extra_headers=headers)
        resp.raise_for_status()
        rows = [self._normalize_ticket(row) for row in resp.json()]
        if not include_count:
            return rows, None
        count = resp.headers.get('content-range', '').rsplit('/', 1)[-1]
        if not count.isdecimal():
            raise RuntimeError('Exact ticket count was not returned by the data provider.')
        return rows, int(count)

    def update_ticket_status(
        self, workspace_id: str, ticket_id: str, status: str, *, expected_status: str | None = None
    ) -> dict[str, Any] | None:
        params = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('id', f'eq.{ticket_id}'),
            ('select', '*,transactions(reference,customer_label,amount_minor,currency,status,failure_code)'),
        ]
        if expected_status is not None:
            params.append(('status', f'eq.{expected_status}'))
        resp = self._request(
            'PATCH',
            '/tickets',
            params=params,
            json_body={'status': status},
            extra_headers={'Prefer': 'return=representation'},
        )
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return self._normalize_ticket(rows[0]) if rows else None

    def get_ticket_by_transaction(self, workspace_id: str, transaction_id: str) -> dict[str, Any] | None:
        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('transaction_id', f'eq.{transaction_id}'),
            ('select', '*,transactions(reference,customer_label,amount_minor,currency,status,failure_code)'),
            ('limit', '1'),
        ]
        resp = self._request('GET', '/tickets', params=params)
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return self._normalize_ticket(rows[0]) if rows else None

    def get_ticket(self, workspace_id: str, ticket_id: str) -> dict[str, Any] | None:
        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('id', f'eq.{ticket_id}'),
            ('select', '*,transactions(reference,customer_label,amount_minor,currency,status,failure_code)'),
            ('limit', '1'),
        ]
        resp = self._request('GET', '/tickets', params=params)
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return self._normalize_ticket(rows[0]) if rows else None

    def create_ticket(
        self,
        workspace_id: str,
        transaction_id: str,
        created_by: str,
        summary: str,
    ) -> dict[str, Any]:
        payload = {
            'id': str(uuid.uuid4()),
            'workspace_id': workspace_id,
            'transaction_id': transaction_id,
            'summary': summary,
            'status': 'open',
            'created_by': created_by,
        }
        resp = self._request(
            'POST',
            '/tickets',
            params=[('select', '*,transactions(reference,customer_label,amount_minor,currency,status,failure_code)')],
            json_body=payload,
            extra_headers={'Prefer': 'return=representation'},
        )
        if resp.status_code == 409:
            raise DuplicateTicketError('Ticket already exists for this transaction.')
        if resp.status_code >= 400:
            body_text = resp.text.lower()
            if 'duplicate' in body_text or 'unique' in body_text or '23505' in body_text:
                raise DuplicateTicketError('Ticket already exists for this transaction.')
            resp.raise_for_status()
        rows = resp.json()
        if rows:
            return self._normalize_ticket(rows[0])
        created = self.get_ticket(workspace_id, payload['id'])
        assert created is not None
        return created

    # --- Products ---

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
        order_col = 'monthly_price_minor.asc,name.asc'
        if sort_by == 'price_desc':
            order_col = 'monthly_price_minor.desc,name.asc'
        elif sort_by == 'name':
            order_col = 'name.asc'

        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('order', order_col),
            ('limit', str(max(1, min(limit, 200)))),
            ('offset', str(max(0, offset))),
        ]
        if category and category != 'all':
            params.append(('and', f'(category.imatch.{_literal_search(category, whole_value=True)})'))
        if max_price_minor is not None:
            params.append(('monthly_price_minor', f'lte.{max_price_minor}'))
        if availability and availability != 'all':
            params.append(('availability', f'eq.{availability}'))
        if search and search.strip():
            term = _literal_search(search)
            params.append(('or', f'(name.imatch.{term},sku.imatch.{term},description.imatch.{term})'))

        resp = self._request('GET', '/products', params=params)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return resp.json()

    def get_product(self, workspace_id: str, product_id: str) -> dict[str, Any] | None:
        resp = self._request(
            'GET',
            '/products',
            params=[('workspace_id', f'eq.{workspace_id}'), ('id', f'eq.{product_id}'), ('limit', '1')],
        )
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return rows[0] if rows else None

    def get_products_by_ids(self, workspace_id: str, product_ids: list[str]) -> list[dict[str, Any]]:
        if not product_ids:
            return []
        ids_csv = ','.join(product_ids)
        resp = self._request(
            'GET',
            '/products',
            params=[('workspace_id', f'eq.{workspace_id}'), ('id', f'in.({ids_csv})')],
        )
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return resp.json()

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
        payload = {
            'id': str(uuid.uuid4()),
            'workspace_id': workspace_id,
            'actor_id': actor_id,
            'intent': intent,
            'plan': plan,
            'plan_hash': plan_hash,
            'status': status,
            'expires_at': expires_at,
            'result': {},
        }
        resp = self._request(
            'POST',
            '/runs',
            json_body=payload,
            extra_headers={'Prefer': 'return=representation'},
        )
        resp.raise_for_status()
        return self._enrich_run_actor(resp.json()[0])

    def get_run(self, workspace_id: str, run_id: str) -> dict[str, Any] | None:
        resp = self._request(
            'GET',
            '/runs',
            params=[('workspace_id', f'eq.{workspace_id}'), ('id', f'eq.{run_id}'), ('limit', '1')],
        )
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return self._enrich_run_actor(rows[0]) if rows else None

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
        directory = self._get_actor_directory(workspace_id)
        params: list[tuple[str, str]] = [
            ('workspace_id', f'eq.{workspace_id}'),
            ('select', 'id,workspace_id,actor_id,intent,plan,status,created_at,approved_at'),
            ('order', 'created_at.desc,id.asc'),
            ('limit', str(max(1, min(limit, 100)))),
            ('offset', str(max(0, offset))),
        ]
        if actor_id:
            params.append(('actor_id', f'eq.{actor_id}'))
        if status and status != 'all':
            params.append(('status', f'eq.{status}'))
        if source == 'manual':
            params.append(('intent->>objective', 'like.manual_%'))
        elif source == 'intent':
            params.append(('intent->>objective', 'not.like.manual_%'))
        if objective and objective != 'all':
            params.append(('intent->>objective', f'eq.{objective}'))
        if from_iso:
            params.append(('created_at', f'gte.{from_iso}'))
        if to_iso:
            params.append(('created_at', f'lt.{to_iso}'))

        if search and search.strip():
            folded = search.strip().casefold()
            term = _literal_search(search)
            filters = [f'intent->>raw_text.imatch.{term}', f'intent->>objective.imatch.{term}']
            matching_actors = [
                user_id for user_id, actor in directory.items()
                if (actor_id is None or user_id == actor_id)
                and (folded in actor['name'].casefold() or folded in actor['email'].casefold())
            ]
            if matching_actors:
                filters.append(f'actor_id.in.({",".join(matching_actors)})')
            params.append(('or', f'({",".join(filters)})'))
        resp = self._request('GET', '/runs', params=params, extra_headers={'Prefer': 'count=exact'})
        resp.raise_for_status()
        rows = [self._enrich_run_actor(row, directory) for row in resp.json()]
        count = resp.headers.get('content-range', '').rsplit('/', 1)[-1]
        return rows, int(count) if count.isdecimal() else len(rows)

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
        resp = self._request(
            'PATCH',
            '/runs',
            params=[('workspace_id', f'eq.{workspace_id}'), ('id', f'eq.{run_id}'), ('status', 'eq.planned')],
            json_body={'status': 'approved', 'approved_by': approved_by, 'approved_at': _utc_iso()},
            extra_headers={'Prefer': 'return=representation'},
        )
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return rows[0] if rows else None

    def transition_run_to_running(
        self,
        workspace_id: str,
        run_id: str,
        expected_statuses: tuple[str, ...],
        idempotency_key: str | None = None,
    ) -> dict[str, Any] | None:
        status_list = ','.join(expected_statuses)
        patch_body: dict[str, Any] = {'status': 'running'}
        if idempotency_key is not None:
            patch_body['idempotency_key'] = idempotency_key
        resp = self._request(
            'PATCH',
            '/runs',
            params=[
                ('workspace_id', f'eq.{workspace_id}'),
                ('id', f'eq.{run_id}'),
                ('status', f'in.({status_list})'),
            ],
            json_body=patch_body,
            extra_headers={'Prefer': 'return=representation'},
        )
        if resp.status_code != 200:
            return None
        rows = resp.json()
        return rows[0] if rows else None

    def finish_run(
        self, workspace_id: str, run_id: str, status: str, result: dict[str, Any], *, expected_status: str | None = None
    ) -> dict[str, Any] | None:
        params = [('workspace_id', f'eq.{workspace_id}'), ('id', f'eq.{run_id}')]
        if expected_status is not None:
            params.append(('status', f'eq.{expected_status}'))
        resp = self._request(
            'PATCH',
            '/runs',
            params=params,
            json_body={'status': status, 'result': result},
            extra_headers={'Prefer': 'return=representation'},
        )
        resp.raise_for_status()
        rows = resp.json()
        if expected_status is not None and not rows:
            return None
        return self._enrich_run_actor(rows[0])

    def get_monthly_report_summary(self, workspace_id: str, from_iso: str, to_iso: str) -> dict[str, Any]:
        resp = self._request(
            'POST',
            '/rpc/get_monthly_report_summary',
            json_body={'p_workspace_id': workspace_id, 'p_from': from_iso, 'p_to': to_iso},
        )
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}

    def get_overview_metrics(self, workspace_id: str, days: int = 180) -> dict[str, Any]:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        from_iso = (now - timedelta(days=days)).isoformat()
        to_iso = (now + timedelta(days=1)).isoformat()
        summary = self.get_monthly_report_summary(workspace_id, from_iso, to_iso)
        breakdown = summary.get('status_breakdown') or {}
        total_tx = int(summary.get('total_transactions') or 0)
        failed_tx = int(breakdown.get('failed') or 0)
        succeeded_tx = int(breakdown.get('succeeded') or 0)
        rate = round((succeeded_tx / total_tx) * 100.0, 1) if total_tx > 0 else 0.0

        tk_resp = self._request(
            'GET',
            '/tickets',
            params=[('workspace_id', f'eq.{workspace_id}'), ('status', 'eq.open'), ('select', 'id'), ('limit', '1')],
            extra_headers={'Prefer': 'count=exact'},
        )
        tk_resp.raise_for_status()
        cr_open = tk_resp.headers.get('content-range', '')
        open_tickets = int(cr_open.split('/')[-1]) if '/' in cr_open and cr_open.split('/')[-1].isdigit() else 0

        ticketed_failed_resp = self._request(
            'GET',
            '/transactions',
            params=[
                ('workspace_id', f'eq.{workspace_id}'),
                ('status', 'eq.failed'),
                ('created_at', f'gte.{from_iso}'),
                ('created_at', f'lt.{to_iso}'),
                ('select', 'id,tickets!inner(id)'),
                ('limit', '1'),
            ],
            extra_headers={'Prefer': 'count=exact'},
        )
        ticketed_failed_resp.raise_for_status()
        cr_tf = ticketed_failed_resp.headers.get('content-range', '')
        ticketed_failed = int(cr_tf.split('/')[-1]) if '/' in cr_tf and cr_tf.split('/')[-1].isdigit() else 0
        failed_without_tickets = max(0, failed_tx - ticketed_failed)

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

    def add_run_events_batch(self, run_id: str, events: list[tuple[str, str, dict[str, Any]]]) -> list[dict[str, Any]]:
        if not events:
            return []
        payload = [
            {'run_id': run_id, 'action': action, 'status': ev_status, 'detail': detail}
            for action, ev_status, detail in events
        ]
        resp = self._request(
            'POST',
            '/run_events',
            json_body=payload,
            extra_headers={'Prefer': 'return=representation'},
        )
        resp.raise_for_status()
        return resp.json()

    def add_run_event(self, run_id: str, action: str, status: str, detail: dict[str, Any]) -> dict[str, Any]:
        resp = self._request(
            'POST',
            '/run_events',
            json_body={'run_id': run_id, 'action': action, 'status': status, 'detail': detail},
            extra_headers={'Prefer': 'return=representation'},
        )
        resp.raise_for_status()
        return resp.json()[0]

    def list_run_events(self, workspace_id: str, run_id: str, verify_ownership: bool = True) -> list[dict[str, Any]]:
        if verify_ownership:
            run = self.get_run(workspace_id, run_id)
            if not run:
                return []
        resp = self._request(
            'GET',
            '/run_events',
            params=[('run_id', f'eq.{run_id}'), ('order', 'id.asc')],
        )
        resp.raise_for_status()
        return resp.json()


def is_supabase_configured() -> bool:
    return bool((os.getenv('SUPABASE_URL') or '').strip() and (os.getenv('SUPABASE_SERVICE_ROLE_KEY') or '').strip())
