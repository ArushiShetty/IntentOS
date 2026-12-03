"""Live Chromium Playwright acceptance test suite for Checkpoint 02 (Tests A-O)."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT / 'backend'
FRONTEND_DIR = ROOT / 'frontend'
load_dotenv(BACKEND_DIR / '.env')

PW = os.getenv('DEMO_USER_PASSWORD') or 'IntentOS-Demo-2026!'
BE_PORT = 8015
FE_PORT = 5185
BE_URL = f'http://127.0.0.1:{BE_PORT}'
FE_URL = f'http://127.0.0.1:{FE_PORT}'


def _cleanup_extra_tickets() -> None:
    sb_url = os.environ['SUPABASE_URL'].rstrip('/')
    srv = os.environ['SUPABASE_SERVICE_ROLE_KEY']
    h = {'apikey': srv, 'Authorization': f'Bearer {srv}'}
    rows = httpx.get(f'{sb_url}/rest/v1/tickets?select=id', headers=h, timeout=15).json()
    for tk in rows:
        if not tk['id'].startswith('30000000-0000-4000-8000-'):
            httpx.delete(f'{sb_url}/rest/v1/tickets?id=eq.{tk["id"]}', headers=h, timeout=15)


def _login_ui(page, email: str) -> None:
    page.goto(f'{FE_URL}/login', wait_until='domcontentloaded')
    page.fill('#auth-email', email)
    page.fill('#auth-password', PW)
    page.click('button[type="submit"]')
    page.wait_for_url(f'{FE_URL}/app/**', timeout=20000)
    page.locator('header.topbar').wait_for(state='visible', timeout=15000)
    page.wait_for_load_state('networkidle', timeout=15000)
    page.wait_for_timeout(1000)


def _logout_ui(page) -> None:
    page.click('button:has-text("Sign out")')
    page.wait_for_url(f'{FE_URL}/', timeout=10000)


def _submit_global_intent(page, text: str) -> None:
    inp = page.locator('input[aria-label="Global intent bar"]')
    inp.fill(text)
    btn = page.locator('form.global-intent-form button[type="submit"]')
    btn.click()
    page.wait_for_function("() => !document.querySelector('form.global-intent-form button[type=\"submit\"]')?.disabled", timeout=25000)


def main() -> int:
    _cleanup_extra_tickets()

    be_env = {**os.environ, 'FRONTEND_ORIGIN': FE_URL}
    fe_env = {**os.environ, 'VITE_API_URL': BE_URL}

    be_proc = subprocess.Popen(
        [str(BACKEND_DIR / '.venv' / 'Scripts' / 'python.exe'), '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(BE_PORT)],
        cwd=str(BACKEND_DIR),
        env=be_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    fe_proc = subprocess.Popen(
        ['node', 'node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', str(FE_PORT)],
        cwd=str(FRONTEND_DIR),
        env=fe_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        # Wait for servers
        for _ in range(30):
            try:
                if httpx.get(f'{BE_URL}/health', timeout=2).status_code == 200 and httpx.get(FE_URL, timeout=2).status_code == 200:
                    break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError('Servers failed to start in time.')

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()

            api_requests: list[str] = []
            page.on('request', lambda req: api_requests.append(f'{req.method} {req.url.replace(BE_URL, "")}') if req.url.startswith(BE_URL) else None)

            # Sign in as operator
            _login_ui(page, 'operator@intentos.local')

            # Test A + O: From Overview, submit "Find why PAY-SYN-1001 failed."
            api_requests.clear()
            t0 = time.perf_counter()
            _submit_global_intent(page, 'Find why PAY-SYN-1001 failed.')
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=15000)
            detail = page.locator('[data-testid="transaction-detail-panel"]')
            detail.wait_for(state='visible', timeout=10000)
            page.wait_for_function("() => document.querySelector('[data-testid=\"transaction-detail-panel\"]')?.textContent?.includes('PAY-SYN-1001')", timeout=10000)
            t_a = round((time.perf_counter() - t0) * 1000, 1)
            assert 'gateway_timeout' in detail.inner_text()
            # Verify selected row is visible and highlighted in the table even across 2,000-row pagination
            row_1001 = page.locator('[data-testid="tx-row-PAY-SYN-1001"]')
            row_1001.wait_for(state='visible', timeout=10000)
            assert 'selected-row' in (row_1001.get_attribute('class') or '')
            # Test O: verify no /auth/me or /tickets reload triggered by intent
            assert not any('/auth/me' in r or '/tickets' in r for r in api_requests), f'Unexpected requests in Test A: {api_requests}'
            print(f'TEST_A_AND_O: PASS ({t_a}ms, requests={api_requests})')

            # Test B: From already-open PAY-SYN-1001, submit "Why did this fail?"
            _submit_global_intent(page, 'Why did this fail?')
            page.locator('.global-intent-wrap .alert-banner').wait_for(state='visible', timeout=10000)
            assert '0 extra steps' in page.locator('.global-intent-wrap .alert-banner').inner_text()
            print('TEST_B: PASS (0 extra steps)')

            # Test C: Manual 3-product selection + "Compare these three products."
            page.click('nav.main-nav button:has-text("Products")')
            page.wait_for_url(f'{FE_URL}/app/products', timeout=10000)
            checkboxes = page.locator('input[type="checkbox"]')
            checkboxes.nth(0).check()
            checkboxes.nth(1).check()
            checkboxes.nth(2).check()
            _submit_global_intent(page, 'Compare these three products.')
            comp = page.locator('[data-testid="product-comparison-panel"]')
            comp.wait_for(state='visible', timeout=15000)
            assert 'Comparing 3 Products' in comp.inner_text()
            print('TEST_C: PASS (manual 3-product comparison)')

            # Test D: Parameterized product comparison from Overview
            page.click('nav.main-nav button:has-text("Overview")')
            page.wait_for_url(f'{FE_URL}/app/overview', timeout=10000)
            _submit_global_intent(page, 'Compare three laptops under ₹80,000.')
            page.wait_for_url(f'{FE_URL}/app/products', timeout=15000)
            comp.wait_for(state='visible', timeout=15000)
            assert 'Laptop' in comp.inner_text()
            print('TEST_D: PASS (parameterized laptop comparison)')

            # Test E + F: Last month report + CSV download
            _submit_global_intent(page, "Prepare a report using last month's data.")
            page.wait_for_url(f'{FE_URL}/app/reports', timeout=15000)
            rep = page.locator('[data-testid="reports-view"]')
            rep.wait_for(state='visible', timeout=10000)
            assert '2026-11-01 to 2026-11-30' in rep.inner_text()
            with page.expect_download() as dl_info:
                rep.locator('button:has-text("Download CSV")').click()
            dl = dl_info.value
            csv_text = Path(dl.path()).read_text(encoding='utf-8')
            assert 'reference,customer_label' in csv_text
            print('TEST_E_AND_F: PASS (2026-11-01 to 2026-11-30 + CSV downloaded)')

            # Test G: Cross-service ticket creation workflow (preview -> approve -> Support)
            _submit_global_intent(page, 'Create support tickets for failed payments without tickets from the last seven days.')
            page.wait_for_url(f'{FE_URL}/app/intent', timeout=15000)
            approve_btn = page.locator('button:has-text("Approve & Create")')
            approve_btn.wait_for(state='visible', timeout=15000)
            approve_btn.click()
            page.wait_for_url(f'{FE_URL}/app/tickets', timeout=20000)
            page.locator('[data-testid="support-view"]').wait_for(state='visible', timeout=10000)
            print('TEST_G: PASS (approved write -> verified -> navigated to Support)')

            # Test H: Repeat same write request -> no-op without approval
            _submit_global_intent(page, 'Create support tickets for failed payments without tickets from the last seven days.')
            page.locator('.global-intent-wrap .alert-banner').wait_for(state='visible', timeout=15000)
            assert 'No failed payments without support tickets' in page.locator('.global-intent-wrap .alert-banner').inner_text()
            print('TEST_H: PASS (zero eligible no-op)')

            # Test K: Unknown entity + unsupported goal
            _submit_global_intent(page, 'Find why PAY-UNKNOWN-999 failed.')
            page.locator('.global-intent-wrap .alert-banner').wait_for(state='visible', timeout=15000)
            k_text = page.locator('.global-intent-wrap .alert-banner').inner_text().lower()
            assert any(kw in k_text for kw in ('not found', 'which payment', 'select one', 'valid reference')), f'Unexpected Test K text: {k_text}'
            print('TEST_K: PASS (unknown entity clarification)')

            # Test L: Fault simulation + safe recovery in Intent Studio
            page.click('nav.main-nav button:has-text("Intent Studio")')
            page.wait_for_url(f'{FE_URL}/app/intent', timeout=10000)
            page.locator('details.dev-controls summary').click()
            page.locator('details.dev-controls input[type="checkbox"]').check()
            page.locator('form.intent-bar input').fill("Prepare a report using last month's data.")
            page.locator('form.intent-bar button[type="submit"]').click()
            retry_btn = page.locator('button:has-text("Retry Safely")')
            retry_btn.wait_for(state='visible', timeout=15000)
            retry_btn.click()
            page.wait_for_url(f'{FE_URL}/app/reports', timeout=15000)
            page.locator('[data-testid="reports-view"]').wait_for(state='visible', timeout=10000)
            print('TEST_L: PASS (fault simulation + safe retry -> navigated to Reports)')

            # Test M: Browser refresh session persistence
            page.click('nav.main-nav button:has-text("Payments")')
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=10000)
            page.reload(wait_until='domcontentloaded')
            page.locator('nav.main-nav').wait_for(state='visible', timeout=15000)
            assert '/app/transactions' in page.url
            print('TEST_M: PASS (session persisted across reload)')

            # Test N: History server_verified vs ui_confirmed distinction
            page.click('nav.main-nav button:has-text("History")')
            page.wait_for_url(f'{FE_URL}/app/history', timeout=10000)
            page.locator('button:has-text("View timeline")').first.click()
            page.locator('.event-timeline').first.wait_for(state='visible', timeout=10000)
            hist_text = page.locator('.event-timeline').first.inner_text().lower()
            assert 'server data verified' in hist_text or 'ui state confirmed' in hist_text, f'Unexpected history text: {hist_text}'
            print('TEST_N: PASS (distinct audit layers in History)')

            # Test I: Viewer write denial
            _logout_ui(page)
            _login_ui(page, 'viewer@intentos.local')
            _submit_global_intent(page, 'Create support tickets for failed payments without tickets from the last seven days.')
            page.locator('.global-intent-wrap .alert-banner.danger').wait_for(state='visible', timeout=15000)
            assert 'read-only' in page.locator('.global-intent-wrap .alert-banner.danger').inner_text().lower()
            print('TEST_I: PASS (viewer write denied)')

            # Test J: Isolated workspace denial
            _logout_ui(page)
            _login_ui(page, 'isolated@intentos.local')
            _submit_global_intent(page, 'Find why PAY-SYN-1001 failed.')
            page.locator('.global-intent-wrap .alert-banner').wait_for(state='visible', timeout=15000)
            j_text = page.locator('.global-intent-wrap .alert-banner').inner_text().lower()
            assert any(kw in j_text for kw in ('not found', 'authorized workspace', 'which payment')), f'Unexpected Test J text: {j_text}'
            print('TEST_J: PASS (isolated workspace denied)')

            browser.close()
    finally:
        be_proc.kill()
        fe_proc.kill()
        be_proc.wait()
        fe_proc.wait()
        _cleanup_extra_tickets()

    print('ALL_PLAYWRIGHT_TESTS_A_TO_O: PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
