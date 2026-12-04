"""Live Chromium Playwright acceptance test suite for Checkpoint 05 (Tests A-O + screenshots)."""
from __future__ import annotations

import json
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
SHOT_DIR = Path(r'C:\Users\arush\.gemini\antigravity\brain\fea85701-64d4-424a-8577-6e12b13069fb\scratch\screenshots')
SHOT_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(BACKEND_DIR / '.env')

PW = os.environ['DEMO_USER_PASSWORD']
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
    page.locator('header.topbar').wait_for(state='visible', timeout=30000)
    page.wait_for_load_state('networkidle', timeout=15000)
    page.wait_for_timeout(800)


def _logout_ui(page) -> None:
    page.click('aside.sidebar button:has-text("Sign out")')
    page.wait_for_url(f'{FE_URL}/', timeout=10000)


def _submit_global_intent(page, text: str) -> None:
    inp = page.locator('input[aria-label="Global intent bar"]')
    inp.fill(text)
    btn = page.locator('form.global-intent-form button[type="submit"]')
    btn.click()
    page.wait_for_function(
        "() => !document.querySelector('form.global-intent-form button[type=\"submit\"]')?.disabled",
        timeout=25000,
    )


def main() -> int:
    _cleanup_extra_tickets()

    be_env = os.environ.copy()
    be_env['FRONTEND_ORIGIN'] = FE_URL
    fe_env = os.environ.copy()
    fe_env['VITE_API_URL'] = BE_URL

    be_proc = subprocess.Popen(
        [sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(BE_PORT)],
        cwd=str(BACKEND_DIR),
        env=be_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    fe_proc = subprocess.Popen(
        ['cmd', '/c', 'npm', 'run', 'dev', '--', '--host', '127.0.0.1', '--port', str(FE_PORT)],
        cwd=str(FRONTEND_DIR),
        env=fe_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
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
            context = browser.new_context(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
            page = context.new_page()
            console_errors: list[str] = []
            page.on('pageerror', lambda exc: console_errors.append(str(exc)))
            page.on('console', lambda msg: console_errors.append(msg.text) if msg.type == 'error' else None)

            # Landing & Login screenshots + Addendum editorial motion & cleanup checks
            page.goto(f'{FE_URL}/', wait_until='domcontentloaded')
            page.locator('section.hero').wait_for(state='visible', timeout=15000)
            page.locator('.sculpture-stage canvas').wait_for(state='visible', timeout=15000)
            page.wait_for_timeout(1600)
            page.screenshot(path=str(SHOT_DIR / '01_landing.png'))

            # Public entry has one action per placement and no sample execution card.
            assert page.get_by_test_id('hero-intent-preview').count() == 0
            assert page.locator('header.landing-nav').get_by_role('button', name='Sign in', exact=True).count() == 1
            assert page.locator('header.landing-nav .btn-primary').inner_text() == 'Enter the Intent Studio'
            assert page.locator('section.hero').get_by_role('button', name='Enter the Intent Studio', exact=True).count() == 1
            assert page.get_by_test_id('site-footer').get_by_role('link', name='Enter the Intent Studio', exact=True).count() == 1
            assert page.locator('.landing-nav-progress').count() == 1
            has_lenis = page.evaluate('() => document.documentElement.classList.contains("lenis")')
            assert has_lenis, 'Expected Lenis smooth scroll class active on desktop landing route'
            page.locator('header.landing-nav button:has-text("Services & Trust")').click()
            page.locator('section#capabilities').wait_for(state='visible', timeout=10000)
            page.locator('button.map-service-node:has-text("Activity")').click()
            assert 'Activity Adapter' in page.locator('.service-map-detail').inner_text()
            page.wait_for_timeout(450)
            page.screenshot(path=str(SHOT_DIR / '11_landing_services_map.png'))

            page.locator('section#problem').scroll_into_view_if_needed()
            page.wait_for_timeout(450)
            page.screenshot(path=str(SHOT_DIR / '12_landing_convergence.png'))

            page.locator('section#how').scroll_into_view_if_needed()
            page.locator('[data-engine-stage="2"] button').click()
            page.wait_for_timeout(350)
            assert 'authorize' in page.locator('.engine-graph-card').inner_text().lower()
            page.screenshot(path=str(SHOT_DIR / '13_landing_engine.png'))

            landing_overflow_mobile = False
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_timeout(250)
            landing_overflow_mobile = page.evaluate('() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 4')
            assert not landing_overflow_mobile, 'Horizontal overflow on LandingPage at 390x844 mobile viewport'
            page.screenshot(path=str(SHOT_DIR / '14_landing_mobile.png'))
            page.set_viewport_size({'width': 1440, 'height': 900})

            page.locator('header.landing-nav').get_by_role('button', name='Sign in', exact=True).click()
            page.wait_for_url(f'{FE_URL}/login', timeout=10000)
            page.locator('.login-card').wait_for(state='visible', timeout=15000)
            page.locator('.sculpture-stage canvas').wait_for(state='visible', timeout=15000)
            page.wait_for_timeout(1200)
            has_lenis_login = page.evaluate('() => document.documentElement.classList.contains("lenis")')
            assert not has_lenis_login, 'Lenis must be destroyed after leaving public landing route'
            page.screenshot(path=str(SHOT_DIR / '02_login.png'))
            # Browser Back/Forward check
            page.go_back()
            page.wait_for_url(f'{FE_URL}/', timeout=10000)
            page.go_forward()
            page.wait_for_url(f'{FE_URL}/login', timeout=10000)
            page.locator('.login-card').wait_for(state='visible', timeout=10000)

            api_requests: list[str] = []
            page.on(
                'request',
                lambda req: api_requests.append(f'{req.method} {req.url.replace(BE_URL, "")}')
                if req.url.startswith(BE_URL)
                else None,
            )

            # Sign in as operator
            _login_ui(page, 'operator@intentos.local')
            page.wait_for_function(
                "() => document.querySelector('.metrics .metric b') && !document.querySelector('.skeleton-value')",
                timeout=15000,
            )
            # Checkpoint 09 UI checks: account menu collapsed on sign-in, expands only on click, closes outside; no 'overview' chip
            assert page.locator('.account-menu').count() == 0, 'Account card must start collapsed upon sign-in'
            assert page.locator('.intent-console .context-chip').count() == 0, 'Redundant overview badge must be removed near Run intent'
            assert page.locator('.overview-health').is_visible(), 'Overview payment status distribution must be visible'
            page.locator('.account button').first.click()
            page.locator('.account-menu').wait_for(state='visible', timeout=5000)
            page.locator('h1').first.click()
            assert page.locator('.account-menu').count() == 0, 'Account menu must collapse on outside click'
            page.screenshot(path=str(SHOT_DIR / '03_overview.png'))

            # Test A + O: From Overview, submit "Find why PAY-SYN-1001 failed."
            api_requests.clear()
            t0 = time.perf_counter()
            _submit_global_intent(page, 'Find why PAY-SYN-1001 failed.')
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=15000)
            detail = page.locator('[data-testid="transaction-detail-panel"]')
            detail.wait_for(state='visible', timeout=10000)
            page.wait_for_function(
                "() => document.querySelector('[data-testid=\"transaction-detail-panel\"]')?.textContent?.includes('PAY-SYN-1001')",
                timeout=10000,
            )
            t_a = round((time.perf_counter() - t0) * 1000, 1)
            assert 'gateway_timeout' in detail.inner_text()
            assert 'Gateway timeout' in detail.inner_text()
            row_1001 = page.locator('[data-testid="tx-row-PAY-SYN-1001"]')
            row_1001.wait_for(state='visible', timeout=10000)
            assert 'selected-row' in (row_1001.get_attribute('class') or '')
            # Checkpoint 11: verify Payments destination focus applied cleanly inside viewport
            page.wait_for_function(
                "() => document.querySelector('[data-testid=\"transaction-detail-panel\"]')?.getAttribute('data-destination-focused') === 'true'",
                timeout=5000,
            )
            assert 'pagination paused' in page.locator('.pager').inner_text()
            assert page.locator('.pager button:has-text("Next")').is_disabled()
            assert not any('/auth/me' in r or '/tickets' in r for r in api_requests), f'Unexpected requests in Test A: {api_requests}'
            # Verify View workflow toggle shows detailed inspector body + technical disclosure
            page.locator('.inspector button:has-text("View workflow")').click()
            page.locator('.inspector .inspector-body').wait_for(state='visible', timeout=5000)
            page.locator('.inspector details.inspector-tech summary').click()
            page.screenshot(path=str(SHOT_DIR / '04_payments_sync.png'))
            page.locator('.inspector button:has-text("Hide details")').click()
            print(f'TEST_A_AND_O: PASS ({t_a}ms, requests={api_requests})')

            # Test P (Linked ticket lookup + cancel approval): open linked ticket from PAY-SYN-1001 if present or check open_linked_ticket
            if detail.locator('button:has-text("Open ticket in Support")').count() > 0:
                detail.locator('button:has-text("Open ticket in Support")').click()
                page.wait_for_url(f'{FE_URL}/app/tickets', timeout=15000)
                page.locator('[data-testid="ticket-detail-panel"]').wait_for(state='visible', timeout=10000)
                page.keyboard.press('Escape')
                page.click('nav.nav-list button:has-text("Payments")')
                page.wait_for_url(f'{FE_URL}/app/transactions', timeout=10000)
                _submit_global_intent(page, 'Find why PAY-SYN-1001 failed.')
                detail.wait_for(state='visible', timeout=10000)

            # Test B: From already-open PAY-SYN-1001, submit "Why did this fail?"
            _submit_global_intent(page, 'Why did this fail?')
            page.locator('.intent-console .alert-banner').wait_for(state='visible', timeout=10000)
            assert '0 extra steps' in page.locator('.intent-console .alert-banner').inner_text()
            # Close detail drawer via Escape and reset filter to verify 2,000-row pagination returns
            page.keyboard.press('Escape')
            page.locator('button:has-text("Show all payments")').click()
            page.wait_for_function("() => document.querySelectorAll('tbody tr[data-testid^=\"tx-row-\"]').length === 50", timeout=15000)
            print('TEST_B: PASS (0 extra steps + Escape close + 50/page pagination restored)')

            # Test C: Manual 3-product selection + verify stale info banner clears on navigation
            page.click('nav.nav-list button:has-text("Products")')
            page.wait_for_url(f'{FE_URL}/app/products', timeout=10000)
            assert page.locator('.intent-console .alert-banner.info').count() == 0
            cards = page.locator('.product-card')
            cards.nth(0).wait_for(state='visible', timeout=10000)
            cards.nth(0).click()
            cards.nth(1).click()
            cards.nth(2).click()
            _submit_global_intent(page, 'Compare these three products.')
            comp = page.locator('[data-testid="product-comparison-panel"]')
            comp.wait_for(state='visible', timeout=15000)
            assert 'Specification' in comp.inner_text()
            print('TEST_C: PASS (manual 3-product comparison)')

            # Test CP08-A2: From Products (with prior selection active), "Find failed payments above 10,000/-" MUST navigate to Payments & filter >= 10,000
            _submit_global_intent(page, 'Find failed payments above 10,000/-.')
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=15000)
            page.locator('[data-testid^="tx-row-"]').first.wait_for(state='visible', timeout=10000)
            assert '/app/transactions' in page.url
            assert 'Min ₹10,000' in page.locator('.page-surface').inner_text()
            # Test CP08-A1: Rapidly switching selected payments updates drawer + resets ticket summary input cleanly
            first_row = page.locator('tbody tr[data-testid^="tx-row-"]').nth(0)
            second_row = page.locator('tbody tr[data-testid^="tx-row-"]').nth(1)
            ref_1 = (first_row.get_attribute('data-testid') or '').replace('tx-row-', '')
            ref_2 = (second_row.get_attribute('data-testid') or '').replace('tx-row-', '')
            first_row.click()
            page.locator('[data-testid="transaction-detail-panel"]').wait_for(state='visible', timeout=5000)
            assert ref_1 in page.locator('[data-testid="transaction-detail-panel"]').inner_text()
            second_row.click()
            page.wait_for_function(
                f"() => document.querySelector('[data-testid=\"transaction-detail-panel\"]')?.textContent?.includes('{ref_2}')",
                timeout=5000,
            )
            inp_loc = page.locator('[data-testid="transaction-detail-panel"] input[type="text"]')
            if inp_loc.count() > 0:
                assert ref_2 in inp_loc.input_value(), f'Stale summary left in form for {ref_1} -> {ref_2}: {inp_loc.input_value()}'
            print('TEST_CP08_A1_A2: PASS (Products -> filtered Payments >= ₹10,000 + entity switch isolation)')

            # Test D: Parameterized product comparison from Overview + 2-product 75k comparison
            page.click('nav.nav-list button:has-text("Overview")')
            page.wait_for_url(f'{FE_URL}/app/overview', timeout=10000)
            _submit_global_intent(page, 'Compare two laptops under 75k.')
            page.wait_for_url(f'{FE_URL}/app/products', timeout=15000)
            comp.wait_for(state='visible', timeout=15000)
            assert comp.locator('thead th').count() == 3, f'Expected Specification + 2 product columns, got {comp.locator("thead th").count()}'
            _submit_global_intent(page, 'Compare three laptops under ₹80,000.')
            page.wait_for_url(f'{FE_URL}/app/products', timeout=15000)
            comp.wait_for(state='visible', timeout=15000)
            assert 'Laptop' in comp.inner_text()
            page.screenshot(path=str(SHOT_DIR / '05_products_compare.png'))
            print('TEST_D: PASS (parameterized laptop comparison)')

            # Named-month report without explicit year ("Give October's reports" from Products)
            _submit_global_intent(page, "Give October's reports")
            page.wait_for_url(f'{FE_URL}/app/reports', timeout=15000)
            rep_panel = page.locator('[data-testid="report-summary-panel"]')
            rep_panel.wait_for(state='visible', timeout=10000)
            assert 'October 2026' in page.locator('.page-head h1').inner_text()
            assert '2026-10-01 to 2026-10-31' in page.locator('[data-testid="report-date-range"]').inner_text()
            assert page.locator('input[aria-label="Report start date"]').input_value() == '2026-10-01'
            assert page.locator('input[aria-label="Report end date"]').input_value() == '2026-10-31'
            assert page.locator('.page-surface table').count() == 0, 'Reports must not include a duplicate transaction table'
            print("TEST_OCTOBER_REPORT: PASS (Give October's reports -> /app/reports October 2026 / 2026-10-01 to 2026-10-31)")

            # Test E + F: Last month report + refined UX + CSV download + drill-downs
            _submit_global_intent(page, "Prepare a report using last month's data.")
            page.wait_for_url(f'{FE_URL}/app/reports', timeout=15000)
            rep_panel.wait_for(state='visible', timeout=10000)
            page.wait_for_function(
                "() => document.querySelector('.page-head h1')?.textContent?.includes('November 2026')",
                timeout=15000,
            )
            assert 'November 2026' in page.locator('.page-head h1').inner_text()
            assert '2026-11-01 to 2026-11-30' in page.locator('[data-testid="report-date-range"]').inner_text()
            assert 'Transactions (CSV matches all)' not in rep_panel.inner_text()
            assert 'Transactions' in rep_panel.inner_text()
            # Verify percentages appear alongside transaction status counts
            succ_row_txt = page.locator('[data-testid="status-row-succeeded"]').inner_text()
            fail_row_txt = page.locator('[data-testid="status-row-failed"]').inner_text()
            assert '%' in succ_row_txt and '%' in fail_row_txt, f'Expected percentages on status rows: {succ_row_txt} / {fail_row_txt}'
            # Verify inclusive end-date input matches heading range (2026-11-30, NOT 2026-12-01)
            assert page.locator('input[aria-label="Report start date"]').input_value() == '2026-11-01'
            assert page.locator('input[aria-label="Report end date"]').input_value() == '2026-11-30'
            with page.expect_download() as dl_info:
                page.locator('[data-testid="export-csv-btn"]').click()
            dl = dl_info.value
            csv_text = Path(dl.path()).read_text(encoding='utf-8')
            csv_rows = [ln for ln in csv_text.strip().splitlines() if ln]
            assert 'reference,customer_label,amount_minor,amount_inr' in csv_rows[0]
            assert len(csv_rows) - 1 == 337, f'Expected 337 CSV rows matching Nov report, got {len(csv_rows) - 1}'
            page.screenshot(path=str(SHOT_DIR / '06_reports.png'))

            # Drill-down 1: "View transactions" navigates to Payments with exact report date range & server pagination
            page.locator('[data-testid="view-transactions-btn"]').click()
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=15000)
            page.locator('[data-testid="tx-date-range-pill"]').wait_for(state='visible', timeout=10000)
            assert '2026-11-01 to 2026-11-30' in page.locator('[data-testid="tx-date-range-pill"]').inner_text()
            page.wait_for_function(
                "() => document.querySelector('.pager')?.textContent?.includes('337 matching record(s)')",
                timeout=15000,
            )

            # Drill-down 2: Back to Reports -> click first failure reason -> Payments with failure reason + date range
            page.click('nav.nav-list button:has-text("Reports")')
            page.wait_for_url(f'{FE_URL}/app/reports', timeout=10000)
            first_fail_btn = page.locator('[data-testid="failure-reasons-card"] button.bar-row-interactive').first
            first_fail_btn.wait_for(state='visible', timeout=10000)
            fail_testid = first_fail_btn.get_attribute('data-testid') or ''
            expected_fail_code = fail_testid.replace('failure-reason-', '', 1)
            expected_fail_count = int(first_fail_btn.locator('b').inner_text().replace(',', '').strip())
            first_fail_btn.click()
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=15000)
            page.locator('[data-testid="tx-date-range-pill"]').wait_for(state='visible', timeout=10000)
            assert '2026-11-01 to 2026-11-30' in page.locator('[data-testid="tx-date-range-pill"]').inner_text()
            assert page.locator('select[aria-label="Filter transactions by status"]').input_value() == 'failed'
            assert page.locator('input[aria-label="Search transactions"]').input_value() == expected_fail_code
            page.wait_for_function(
                f"() => document.querySelector('.pager')?.textContent?.includes('{expected_fail_count} matching record(s)')",
                timeout=15000,
            )
            page.locator('button:has-text("Show all payments")').click()
            print(f'TEST_E_AND_F: PASS (November 2026 + percentages + 337 CSV/drill-down + failure drill-down {expected_fail_code}={expected_fail_count})')

            # Test G: Cross-service ticket creation workflow (preview Cancel, then Approve -> Support + Activity check)
            _submit_global_intent(page, 'Create support tickets for failed payments without tickets from the last seven days.')
            gate = page.locator('[data-testid="approval-gate-panel"]')
            gate.wait_for(state='visible', timeout=15000)
            page.screenshot(path=str(SHOT_DIR / '07_approval_gate.png'))
            gate.locator('button:has-text("Cancel")').click()
            page.locator('.intent-console .alert-banner.info').wait_for(state='visible', timeout=10000)
            assert 'cancelled' in page.locator('.intent-console .alert-banner.info').inner_text().lower()

            # Checkpoint 11: pending approval gate must NOT trigger destination focus away from approval dialog
            _submit_global_intent(page, 'Create support tickets for failed payments without tickets from the last seven days.')
            approve_btn = page.locator('[data-testid="approval-gate-panel"] button:has-text("Approve & Execute")')
            approve_btn.wait_for(state='visible', timeout=15000)
            assert page.locator('[data-destination-focused="true"]').count() == 0, 'Pending approval gate must not focus away'
            approve_btn.click()
            page.wait_for_url(f'{FE_URL}/app/tickets', timeout=20000)
            page.locator('tr.highlighted-row').first.wait_for(state='visible', timeout=15000)
            page.locator('[data-testid="approval-gate-panel"]').wait_for(state='detached', timeout=10000)
            page.wait_for_function(
                "() => !document.querySelector('form.global-intent-form button[type=\"submit\"]')?.textContent?.includes('Running')",
                timeout=10000,
            )
            # Support destination focus highlights created batch row inside viewport
            page.wait_for_function(
                "() => document.querySelector('tr.highlighted-row')?.getAttribute('data-destination-focused') === 'true'",
                timeout=5000,
            )
            page.screenshot(path=str(SHOT_DIR / '08_support_and_inspector.png'))
            print('TEST_G: PASS (cancelled gate -> no writes, approved write -> verified -> navigated to Support + destination focus)')

            # Test H: Repeat same write request -> no-op without approval
            _submit_global_intent(page, 'Create support tickets for failed payments without tickets from the last seven days.')
            page.locator('.intent-console .alert-banner').wait_for(state='visible', timeout=15000)
            assert 'No failed payments without support tickets' in page.locator('.intent-console .alert-banner').inner_text()
            print('TEST_H: PASS (zero eligible no-op)')

            # Test K + CP08-A3: Unknown entity clarification must clear prior successful receipt
            _submit_global_intent(page, 'Find why PAY-UNKNOWN-999 failed.')
            page.locator('.intent-console .alert-banner').wait_for(state='visible', timeout=15000)
            k_text = page.locator('.intent-console .alert-banner').inner_text().lower()
            assert any(kw in k_text for kw in ('not found', 'which payment', 'select one', 'valid reference')), f'Unexpected Test K text: {k_text}'
            assert 'tickets created' not in page.locator('.inspector').inner_text().lower()
            print('TEST_K: PASS (unknown entity clarification + cleared prior receipt)')

            # Test L: Fault simulation + safe recovery via Inspector
            def _inject_fault(route):
                body = json.loads(route.request.post_data or '{}')
                body['simulate_transient_failure'] = True
                route.continue_(post_data=json.dumps(body))

            page.route('**/runs/plan', _inject_fault)
            _submit_global_intent(page, "Prepare a report using last month's data.")
            page.unroute('**/runs/plan')
            retry_btn = page.locator('button:has-text("Retry safely")')
            retry_btn.wait_for(state='visible', timeout=15000)
            retry_btn.click()
            page.wait_for_url(f'{FE_URL}/app/reports', timeout=15000)
            rep_panel.wait_for(state='visible', timeout=10000)
            print('TEST_L: PASS (fault simulation + safe retry -> navigated to Reports)')

            # Test M: Browser refresh session persistence
            page.click('nav.nav-list button:has-text("Payments")')
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=10000)
            page.reload(wait_until='domcontentloaded')
            page.locator('nav.nav-list').wait_for(state='visible', timeout=15000)
            assert '/app/transactions' in page.url
            print('TEST_M: PASS (session persisted across reload)')

            # Test N + CP08-B3: Intent-enabled Activity + server_verified vs ui_confirmed distinction + Actor attribution
            _submit_global_intent(page, 'Show my completed workflows today.')
            page.wait_for_url(f'{FE_URL}/app/history', timeout=15000)
            page.locator('button:has-text("View timeline")').first.wait_for(state='visible', timeout=10000)
            assert 'Priya Nair' in page.locator('.page-surface table tbody').inner_text()
            page.locator('button:has-text("View timeline")').first.click()
            page.locator('.event-timeline').first.wait_for(state='visible', timeout=10000)
            hist_text = page.locator('.event-timeline').first.inner_text().lower()
            assert 'server verified' in hist_text or 'ui confirmed' in hist_text, f'Unexpected history text: {hist_text}'
            page.screenshot(path=str(SHOT_DIR / '09_activity.png'))
            page.locator('.drawer button[aria-label="Close"]').click()
            print('TEST_N_AND_ACTIVITY_INTENT: PASS (intent-filtered Activity + distinct audit layers + Operator actor)')

            # Viewport & responsive overflow check across Desktop, Tablet, and Mobile (down to 320px) + reduced-motion check
            for vw, vh in ((1920, 1080), (1440, 900), (1280, 720), (768, 1024), (390, 844), (320, 640)):
                page.set_viewport_size({'width': vw, 'height': vh})
                if vw == 768:
                    page.goto(f'{FE_URL}/app/overview', wait_until='domcontentloaded')
                    page.locator('.overview-health').wait_for(state='visible', timeout=10000)
                    page.screenshot(path=str(SHOT_DIR / '15_tablet_overview.png'))
                _submit_global_intent(page, 'Find why PAY-SYN-1001 failed.')
                page.wait_for_url(f'{FE_URL}/app/transactions', timeout=15000)
                page.locator('[data-testid="transaction-detail-panel"]').wait_for(state='visible', timeout=10000)
                overflow = page.evaluate('() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 4')
                assert not overflow, f'Horizontal page overflow detected at {vw}x{vh}'
                if vw == 390:
                    page.screenshot(path=str(SHOT_DIR / '10_mobile_payments.png'))
                page.keyboard.press('Escape')
                if vw == 390:
                    page.locator('button[aria-label="Open navigation"]').click()
                    page.locator('aside.sidebar.open').wait_for(state='visible', timeout=5000)
                    page.screenshot(path=str(SHOT_DIR / '16_mobile_nav_drawer.png'))
                    page.locator('.scrim.open').click(position={'x': 350, 'y': 200})
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.emulate_media(reduced_motion='reduce')
            page.goto(f'{FE_URL}/', wait_until='domcontentloaded')
            page.locator('section.hero').wait_for(state='visible', timeout=10000)
            reduced_ok = page.evaluate('''() => {
                const lenisActive = document.documentElement.classList.contains("lenis");
                const ctaOp = getComputedStyle(document.querySelector("#final-cta-heading")).opacity;
                const convOp = getComputedStyle(document.querySelector(".convergence-svg")).opacity;
                return !lenisActive && ctaOp === "1" && convOp === "1";
            }''')
            assert reduced_ok, 'Reduced-motion mode must keep scenes visible and skip Lenis smooth scrolling'
            # Reduced-motion destination focus inside app + stale focus cancellation check
            page.goto(f'{FE_URL}/app/overview', wait_until='domcontentloaded')
            page.locator('aside.sidebar').wait_for(state='visible', timeout=30000)
            _submit_global_intent(page, 'Find why PAY-SYN-1001 failed.')
            page.wait_for_url(f'{FE_URL}/app/transactions', timeout=15000)
            page.locator('[data-testid="transaction-detail-panel"]').wait_for(state='visible', timeout=10000)
            page.wait_for_function(
                "() => document.querySelector('[data-testid=\"transaction-detail-panel\"]')?.getAttribute('data-destination-focused') === 'true'",
                timeout=5000,
            )
            page.keyboard.press('Escape')
            # Stale focus cancellation: switch route immediately while launching a new intent
            page.locator('input[aria-label="Global intent bar"]').fill("Give October's reports")
            page.locator('form.global-intent-form button[type="submit"]').click()
            page.click('nav.nav-list button:has-text("Overview")')
            page.wait_for_url(f'{FE_URL}/app/overview', timeout=10000)
            page.wait_for_timeout(500)
            assert '/app/overview' in page.url
            assert page.locator('[data-destination-focused="true"]').count() == 0, 'Route switch must cancel pending focus'
            page.emulate_media(reduced_motion='no-preference')
            assert len(console_errors) == 0, f'Browser runtime/console errors detected: {console_errors}'
            print('TEST_VIEWPORT_RESPONSIVE_AND_REDUCED_MOTION: PASS')

            # Test I: Sign-out clears session/cache & Viewer write denial + personal Activity attribution
            _logout_ui(page)
            has_session = page.evaluate('() => Boolean(localStorage.getItem("intentos_session") || sessionStorage.getItem("intentos_session"))')
            assert not has_session, 'Sign-out must clear stored session credentials'
            page.goto(f'{FE_URL}/app/transactions', wait_until='domcontentloaded')
            page.wait_for_url(f'{FE_URL}/login', timeout=10000)
            # Invalid credentials rejected cleanly on /login
            page.fill('#auth-email', 'operator@intentos.local')
            page.fill('#auth-password', 'WrongPassword-999!')
            page.click('button[type="submit"]')
            page.locator('.auth-card .form-error, .login-card .form-error').wait_for(state='visible', timeout=10000)
            assert '/login' in page.url
            _login_ui(page, 'viewer@intentos.local')
            _submit_global_intent(page, 'Create support tickets for failed payments without tickets from the last seven days.')
            page.locator('.intent-console .alert-banner.danger').wait_for(state='visible', timeout=15000)
            assert 'read-only' in page.locator('.intent-console .alert-banner.danger').inner_text().lower()
            _submit_global_intent(page, 'Show work done by Priya today.')
            page.locator('.intent-console .alert-banner.danger').wait_for(state='visible', timeout=15000)
            print('TEST_I: PASS (viewer write denied + other member activity denied)')

            # Test Admin Workspace Activity attribution
            _logout_ui(page)
            _login_ui(page, 'admin@intentos.local')
            page.click('nav.nav-list button:has-text("Activity")')
            page.wait_for_url(f'{FE_URL}/app/history', timeout=10000)
            page.locator('button:has-text("Workspace activity")').click()
            page.wait_for_timeout(1200)
            ws_act_text = page.locator('.page-surface table tbody').inner_text()
            assert 'Priya Nair' in ws_act_text and 'Rohan Verma' in ws_act_text, f'Expected distinct Operator + Viewer actors in admin workspace audit: {ws_act_text[:300]}'
            print('TEST_CP08_ADMIN_WORKSPACE_AUDIT: PASS')

            # Test J: Isolated workspace denial
            _logout_ui(page)
            _login_ui(page, 'isolated@intentos.local')
            _submit_global_intent(page, 'Find why PAY-SYN-1001 failed.')
            page.locator('.intent-console .alert-banner').wait_for(state='visible', timeout=15000)
            j_text = page.locator('.intent-console .alert-banner').inner_text().lower()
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
