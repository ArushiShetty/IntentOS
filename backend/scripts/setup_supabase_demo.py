"""Provision the 4 synthetic test users, memberships, and initial tickets in Supabase.

Run ONLY after applying 001_initial.sql, 002_rls_policies.sql, and 003_seed_demo.sql
in the Supabase SQL Editor. Never prints credentials or tokens.
"""
from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')

DEMO_WS = '00000000-0000-4000-8000-000000000001'
ISOLATED_WS = '00000000-0000-4000-8000-000000000002'

USERS = [
    ('admin@intentos.local', 'Aarav Mehta (Admin)', DEMO_WS, 'admin'),
    ('operator@intentos.local', 'Priya Nair (Operator)', DEMO_WS, 'operator'),
    ('viewer@intentos.local', 'Rohan Verma (Viewer)', DEMO_WS, 'viewer'),
    ('isolated@intentos.local', 'Maya Lin (Isolated Org)', ISOLATED_WS, 'operator'),
]


def main() -> int:
    sb_url = (os.getenv('SUPABASE_URL') or '').rstrip('/')
    srv_key = (os.getenv('SUPABASE_SERVICE_ROLE_KEY') or '').strip()
    if not sb_url or not srv_key:
        print('ERROR: SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in backend/.env')
        return 1

    demo_password = os.getenv('DEMO_USER_PASSWORD') or f'IntentOS!{secrets.token_hex(6)}'
    headers = {'apikey': srv_key, 'Authorization': f'Bearer {srv_key}', 'Content-Type': 'application/json'}

    user_ids: dict[str, str] = {}
    for email, name, ws_id, role in USERS:
        # Check if user already exists
        list_resp = httpx.get(f'{sb_url}/auth/v1/admin/users', headers=headers, params={'page': '1', 'per_page': '200'}, timeout=10.0)
        list_resp.raise_for_status()
        existing = next((u for u in list_resp.json().get('users', []) if u.get('email') == email), None)
        if existing:
            uid = existing['id']
            print(f'User exists: {email} -> role={role}')
        else:
            create_resp = httpx.post(
                f'{sb_url}/auth/v1/admin/users',
                headers=headers,
                json={
                    'email': email,
                    'password': demo_password,
                    'email_confirm': True,
                    'user_metadata': {'name': name},
                },
                timeout=10.0,
            )
            create_resp.raise_for_status()
            uid = create_resp.json()['id']
            print(f'Created user: {email} -> role={role}')
        user_ids[email] = uid

        # Upsert membership
        mem_resp = httpx.post(
            f'{sb_url}/rest/v1/memberships',
            headers={**headers, 'Prefer': 'resolution=merge-duplicates'},
            json={'workspace_id': ws_id, 'user_id': uid, 'role': role},
            timeout=10.0,
        )
        mem_resp.raise_for_status()

    # Seed 3 initial tickets for operator@intentos.local if not already present
    op_id = user_ids['operator@intentos.local']
    for ref, summary in [
        ('PAY-SYN-1002', 'Follow up with Northstar Logistics on insufficient funds.'),
        ('PAY-SYN-1004', 'Request updated mandate card from Kiteworks Studio.'),
        ('PAY-SYN-1008', 'Customer replaced expired virtual card.'),
    ]:
        tx_resp = httpx.get(
            f'{sb_url}/rest/v1/transactions',
            headers=headers,
            params={'workspace_id': f'eq.{DEMO_WS}', 'reference': f'eq.{ref}', 'select': 'id'},
            timeout=10.0,
        )
        tx_resp.raise_for_status()
        tx_rows = tx_resp.json()
        if not tx_rows:
            continue
        tx_id = tx_rows[0]['id']
        httpx.post(
            f'{sb_url}/rest/v1/tickets',
            headers={**headers, 'Prefer': 'resolution=ignore-duplicates'},
            json={
                'workspace_id': DEMO_WS,
                'transaction_id': tx_id,
                'summary': summary,
                'status': 'resolved' if ref == 'PAY-SYN-1008' else 'open',
                'created_by': op_id,
            },
            timeout=10.0,
        )

    print('Done. Memberships and initial synthetic tickets provisioned.')
    if not os.getenv('DEMO_USER_PASSWORD'):
        print('Note: Set DEMO_USER_PASSWORD in your local shell before running if you want a known password for login.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
