"""Direct Supabase PostgREST + Auth RLS verification (bypassing FastAPI)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')

DEMO_WS = '00000000-0000-4000-8000-000000000001'
BENCH_WS = '00000000-0000-4000-8000-000000000004'


def _sign_in(client: httpx.Client, url: str, pub_key: str, email: str, password: str) -> str:
    r = client.post(
        f'{url}/auth/v1/token?grant_type=password',
        headers={'apikey': pub_key, 'Content-Type': 'application/json'},
        json={'email': email, 'password': password},
    )
    r.raise_for_status()
    return r.json()['access_token']


def main() -> int:
    url = (os.getenv('SUPABASE_URL') or '').strip().rstrip('/')
    pub_key = (os.getenv('SUPABASE_PUBLISHABLE_KEY') or '').strip()
    pw = os.getenv('DEMO_USER_PASSWORD', 'IntentOS-Demo-2026!')
    if not url or not pub_key:
        print('Missing SUPABASE_URL or SUPABASE_PUBLISHABLE_KEY', file=sys.stderr)
        return 1

    with httpx.Client(timeout=20.0) as client:
        # 1. Anon direct query -> 0 rows
        anon_r = client.get(
            f'{url}/rest/v1/transactions?workspace_id=eq.{DEMO_WS}&select=id&limit=5',
            headers={'apikey': pub_key, 'Authorization': f'Bearer {pub_key}'},
        )
        assert anon_r.status_code == 200 and anon_r.json() == [], f'Anon leak: {anon_r.text}'
        print('RLS_ANON_DIRECT_READ_BLOCKED: PASS (0 rows)')

        # 2. Viewer direct login + RLS checks
        vw_jwt = _sign_in(client, url, pub_key, 'viewer@intentos.local', pw)
        vw_h = {'apikey': pub_key, 'Authorization': f'Bearer {vw_jwt}', 'Content-Type': 'application/json'}

        own_r = client.get(f'{url}/rest/v1/transactions?workspace_id=eq.{DEMO_WS}&select=id&limit=5', headers=vw_h)
        assert own_r.status_code == 200 and len(own_r.json()) == 5
        print('RLS_VIEWER_OWN_WORKSPACE_READ: PASS (5 rows)')

        cross_r = client.get(f'{url}/rest/v1/transactions?workspace_id=eq.{BENCH_WS}&select=id&limit=5', headers=vw_h)
        assert cross_r.status_code == 200 and cross_r.json() == []
        print('RLS_VIEWER_CROSS_WORKSPACE_BLOCKED: PASS (0 rows)')

        # Viewer direct ticket insert -> 403 RLS violation
        tx_id = own_r.json()[0]['id']
        ins_r = client.post(
            f'{url}/rest/v1/tickets',
            headers=vw_h,
            json={
                'workspace_id': DEMO_WS,
                'transaction_id': tx_id,
                'summary': 'Direct RLS bypass attempt',
                'created_by': '1fb6f271-7919-4914-88a4-b935fa2d8dd6',
            },
        )
        assert ins_r.status_code in (401, 403), f'Viewer direct insert allowed! {ins_r.status_code} {ins_r.text}'
        print(f'RLS_VIEWER_DIRECT_TICKET_INSERT_BLOCKED: PASS ({ins_r.status_code})')

        # 3. Operator direct RPC call against unrelated benchmark workspace -> 0 rows due to security invoker
        op_jwt = _sign_in(client, url, pub_key, 'operator@intentos.local', pw)
        op_h = {'apikey': pub_key, 'Authorization': f'Bearer {op_jwt}', 'Content-Type': 'application/json'}
        rpc_r = client.post(
            f'{url}/rest/v1/rpc/get_monthly_report_summary',
            headers=op_h,
            json={
                'p_workspace_id': BENCH_WS,
                'p_from': '2026-01-01T00:00:00Z',
                'p_to': '2027-01-01T00:00:00Z',
            },
        )
        assert rpc_r.status_code == 200 and rpc_r.json().get('total_transactions') == 0, f'RPC cross-tenant leak: {rpc_r.text}'
        print('RLS_RPC_SECURITY_INVOKER_ISOLATION: PASS (0 rows on foreign workspace)')

        # 4. Audit trail RLS immutability & spoofed actor_id prevention
        spoof_run = client.post(
            f'{url}/rest/v1/runs',
            headers=vw_h,
            json={
                'workspace_id': DEMO_WS,
                'actor_id': '00000000-0000-4000-8000-000000000002',
                'intent': {'objective': 'spoof'},
                'plan': {'steps': []},
                'status': 'completed',
            },
        )
        assert spoof_run.status_code in (401, 403), f'Spoofed actor_id run insert allowed! {spoof_run.status_code} {spoof_run.text}'
        print(f'RLS_RUNS_SPOOFED_ACTOR_BLOCKED: PASS ({spoof_run.status_code})')

        before_runs = client.get(
            f'{url}/rest/v1/runs?workspace_id=eq.{DEMO_WS}&select=id&limit=1',
            headers={'apikey': pub_key, 'Authorization': f'Bearer {op_jwt}', 'Prefer': 'count=exact'},
        )
        before_cr = before_runs.headers.get('content-range', '')
        before_count = int(before_cr.split('/')[-1]) if '/' in before_cr and before_cr.split('/')[-1].isdigit() else 0

        del_run = client.delete(
            f'{url}/rest/v1/runs?workspace_id=eq.{DEMO_WS}',
            headers={**op_h, 'Prefer': 'return=representation'},
        )
        after_runs = client.get(
            f'{url}/rest/v1/runs?workspace_id=eq.{DEMO_WS}&select=id&limit=1',
            headers={'apikey': pub_key, 'Authorization': f'Bearer {op_jwt}', 'Prefer': 'count=exact'},
        )
        after_cr = after_runs.headers.get('content-range', '')
        after_count = int(after_cr.split('/')[-1]) if '/' in after_cr and after_cr.split('/')[-1].isdigit() else 0
        assert after_count == before_count, f'Audit rows changed on delete attempt! {before_count} -> {after_count} ({del_run.status_code} {del_run.text})'
        print(f'RLS_RUNS_AUDIT_IMMUTABLE: PASS ({before_count} runs preserved; delete blocked status={del_run.status_code})')

        # 5. Live read-only workspace row counts
        counts: dict[str, int] = {}
        for tbl in ('transactions', 'products', 'tickets', 'runs'):
            cr_r = client.get(
                f'{url}/rest/v1/{tbl}?workspace_id=eq.{DEMO_WS}&select=id&limit=1',
                headers={'apikey': pub_key, 'Authorization': f'Bearer {op_jwt}', 'Prefer': 'count=exact'},
            )
            cr = cr_r.headers.get('content-range', '')
            counts[tbl] = int(cr.split('/')[-1]) if '/' in cr and cr.split('/')[-1].isdigit() else 0
        print(f'LIVE_DEMO_WORKSPACE_COUNTS: {counts}')

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
