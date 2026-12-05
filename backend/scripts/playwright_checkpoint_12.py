"""Checkpoint 12 browser acceptance. Starts local servers with seeded in-memory SQLite."""
from __future__ import annotations

import argparse
import csv
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
WEB = 'http://127.0.0.1:6084'
API = 'http://127.0.0.1:9084'


def verify(screenshots: Path) -> None:
    screenshots.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=['--enable-unsafe-swiftshader'])
        page = browser.new_page(viewport={'width': 1440, 'height': 960}, reduced_motion='reduce')
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
        page.goto(WEB + '/login')
        page.get_by_role('button', name='Priya Nair (Operator) operator', exact=True).click()
        expect(page).to_have_url(WEB + '/app/overview')
        page.screenshot(path=screenshots / 'overview-desktop.png')
        page.locator('.overview-stage').screenshot(path=screenshots / 'studio-desktop.png')
        field = page.get_by_role('textbox', name='Global intent bar')

        def submit(prompt: str) -> None:
            field.fill(prompt)
            field.press('Enter')

        submit('Find why payment PAY-SYN-1002 failed.')
        expect(page).to_have_url(WEB + '/app/transactions')
        detail = page.get_by_test_id('transaction-detail-panel')
        expect(detail).to_have_attribute('data-record-reference', 'PAY-SYN-1002')
        expect(page.get_by_role('button', name='Payment: PAY-SYN-1002', exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='Run intent')).to_be_enabled()
        field.scroll_into_view_if_needed()
        page.evaluate('''() => {
            window.destinationProbe = { calls: [], y: scrollY, url: location.href };
            for (const [object, name] of [
                [window, 'scrollTo'], [Element.prototype, 'scrollIntoView'], [history, 'pushState'],
            ]) {
                const original = object[name];
                object[name] = function (...args) {
                    window.destinationProbe.calls.push(name);
                    return original.apply(this, args);
                };
            }
        }''')
        field.click()
        expect(field).to_be_focused()
        field.fill('')
        field.press_sequentially('Show its related support ticket.')
        expect(field).to_have_value('Show its related support ticket.')
        expect(field).to_be_focused()
        assert page.evaluate('''() => destinationProbe.calls.length === 0 &&
            scrollY === destinationProbe.y && location.href === destinationProbe.url''')
        expect(detail).to_have_attribute('data-record-reference', 'PAY-SYN-1002')
        expect(page.get_by_role('button', name='Payment: PAY-SYN-1002', exact=True)).to_be_visible()
        print('PASS completed payment destination leaves focus, scroll and context intact while typing')
        page.get_by_role('button', name='Clear objective context').click()
        expect(page.get_by_role('button', name='Use context', exact=True)).to_have_attribute('aria-pressed', 'false')
        submit('Show its related support ticket.')
        expect(page.get_by_text('The referenced payment could not be identified', exact=False).first).to_be_visible()
        expect(detail).to_have_attribute('data-record-reference', 'PAY-SYN-1002')

        # The same explicit objective can reuse the visible payment even after its reference is cleared.
        submit('Find why payment PAY-SYN-1002 failed.')
        expect(page.get_by_role('button', name='View workflow', exact=True)).to_be_visible()
        page.get_by_role('button', name='View workflow', exact=True).click()
        evidence = page.locator('.workflow-optimization')
        expect(evidence).to_contain_text('0 steps')
        expect(evidence).to_contain_text('Same goal without view state')
        expect(evidence).to_contain_text('navigate to service')
        page.locator('.inspector').screenshot(path=screenshots / '02-planner-evidence.png')

        page.get_by_role('button', name='Use context', exact=True).click()
        expect(page.get_by_role('button', name='Payment: PAY-SYN-1002', exact=True)).to_be_visible()
        page.locator('.intent-console').screenshot(path=screenshots / '01-reference-context.png')
        submit('Show its related support ticket.')
        expect(page).to_have_url(WEB + '/app/tickets')
        expect(page.get_by_test_id('ticket-detail-panel')).to_contain_text('PAY-SYN-1002')
        expect(page.get_by_role('button', name='Ticket: PAY-SYN-1002', exact=True)).to_be_visible()
        suggestion = page.get_by_role('button', name='Resolve this ticket', exact=True)
        suggestion.click()
        expect(field).to_have_value(re.compile(r'^Resolve ticket '))
        expect(page.get_by_test_id('approval-gate-panel')).to_have_count(0)
        submit('Resolve this ticket.')
        approval = page.get_by_test_id('approval-gate-panel')
        expect(approval).to_contain_text('Resolve 1 support ticket')
        expect(approval).not_to_contain_text('Failed in range')
        expect(approval).to_contain_text('PAY-SYN-1002')
        approval.screenshot(path=screenshots / '03-exact-resolution-approval.png')
        viewer = browser.new_page(viewport={'width': 320, 'height': 844}, has_touch=True, reduced_motion='reduce')
        viewer.on('pageerror', lambda error: errors.append(str(error)))
        viewer.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
        viewer.goto(WEB + '/login')
        viewer.get_by_role('button', name='Rohan Verma (Viewer) viewer', exact=True).click()
        expect(viewer).to_have_url(WEB + '/app/overview')
        assert viewer.evaluate('document.documentElement.scrollWidth <= innerWidth')
        expect(viewer.get_by_role('button', name='References on', exact=True)).to_be_visible()
        viewer.locator('.intent-console').screenshot(path=screenshots / '05-mobile-context.png')
        viewer.screenshot(path=screenshots / 'studio-mobile.png')
        viewer_field = viewer.get_by_role('textbox', name='Global intent bar')
        viewer_field.fill('Open the ticket linked to PAY-SYN-1002.')
        viewer_field.press('Enter')
        expect(viewer).to_have_url(WEB + '/app/tickets')
        expect(viewer.get_by_test_id('ticket-detail-panel')).to_contain_text('PAY-SYN-1002')
        expect(viewer.get_by_role('button', name='Resolve this ticket', exact=True)).to_have_count(0)
        viewer_field.fill('Resolve this ticket.')
        viewer_field.press('Enter')
        expect(viewer.get_by_role('status').filter(has_text='read-only').first).to_be_visible()
        expect(viewer.get_by_test_id('approval-gate-panel')).to_have_count(0)
        viewer.close()

        with page.expect_response(lambda response: response.url.endswith('/approve-and-execute')) as execution:
            approval.get_by_role('button', name='Approve & Execute (1)', exact=True).click()
        assert execution.value.ok
        expect(page.get_by_test_id('ticket-detail-panel')).to_contain_text('resolved', ignore_case=True)
        expect(page.get_by_role('button', name='Resolve this ticket', exact=True)).to_have_count(0)
        page.get_by_test_id('ticket-detail-panel').screenshot(path=screenshots / '04-verified-ticket.png')
        page.locator('aside.sidebar').get_by_role('button', name='Sign out', exact=True).click()
        expect(page).to_have_url(WEB + '/')
        page.locator('header.landing-nav').get_by_role('button', name='Sign in', exact=True).click()
        page.get_by_role('button', name='Rohan Verma (Viewer) viewer', exact=True).click()
        expect(page).to_have_url(WEB + '/app/overview')
        expect(page.get_by_role('button', name='References on', exact=True)).to_be_visible()
        expect(page.locator('.objective-reference-chip')).not_to_contain_text('PAY-SYN-1002')

        page.get_by_role('navigation', name='Main navigation').get_by_role('button', name='Reports', exact=True).click()
        expect(page).to_have_url(WEB + '/app/reports')
        report_url = '**/reports/monthly'
        pending = []
        page.route(report_url, lambda route: pending.append(route))
        page.get_by_role('button', name='Previous calendar month', exact=True).click()
        expect(page.get_by_role('button', name='Loading…', exact=True)).to_be_disabled()
        assert len(pending) == 1
        with page.expect_response(lambda response: response.url == API + '/reports/monthly') as response:
            pending.pop().continue_()
        page.unroute(report_url)
        expect(page.get_by_test_id('report-summary-panel')).to_be_visible()
        expected_rows = response.value.json()['total_transactions']
        assert expected_rows > 0
        with page.expect_download() as downloaded:
            page.get_by_test_id('export-csv-btn').click()
        target = screenshots / downloaded.value.suggested_filename
        downloaded.value.save_as(target)
        with target.open(encoding='utf-8-sig', newline='') as file:
            report_csv = csv.DictReader(file)
            assert report_csv.fieldnames[:3] == ['reference', 'customer_label', 'amount_minor']
            assert sum(1 for _ in report_csv) == expected_rows

        page.get_by_label('Report start date').fill('2020-02-01')
        page.get_by_label('Report end date').fill('2020-01-01')
        page.get_by_role('button', name='Apply range', exact=True).click()
        expect(page.get_by_role('alert').filter(has_text='Start date must be on or before end date.')).to_be_visible()
        page.get_by_label('Report end date').fill('2020-02-02')
        page.get_by_role('button', name='Apply range', exact=True).click()
        expect(page.get_by_text('No authorized payment activity in this period.', exact=True)).to_be_visible()
        page.get_by_test_id('report-summary-panel').screenshot(path=screenshots / '06-empty-report.png')

        assert not errors, errors
        browser.close()
    print('PASS reference continuity, clear and reuse, computed optimization, suggestion staging, exact approval, viewer write denial and 320px layout')
    print('PASS report loading state, downloaded CSV matches totals, invalid range error, and genuine empty state')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path, default=Path('checkpoint-12-screenshots'))
    args = parser.parse_args()
    env = os.environ | {
        'SUPABASE_URL': '', 'SUPABASE_SERVICE_ROLE_KEY': '', 'SUPABASE_PUBLISHABLE_KEY': '', 'GEMINI_API_KEY': '',
        'DEV_AUTH_MODE': 'true', 'APP_ENV': 'development', 'INTENTOS_DB_PATH': ':memory:',
        'FRONTEND_ORIGIN': WEB, 'VITE_API_URL': API,
    }
    commands = [
        ([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '9084'], ROOT / 'backend'),
        (['node', 'node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '6084', '--strictPort'], ROOT / 'frontend'),
    ]
    processes = []
    try:
        for command, cwd in commands:
            processes.append(subprocess.Popen(command, cwd=cwd, env=env))
        deadline = time.monotonic() + 25
        while True:
            if any(process.poll() is not None for process in processes):
                raise RuntimeError('Local test server failed to start.')
            try:
                if httpx.get(API + '/health', timeout=1).json()['database_backend'] == 'sqlite_dev' and httpx.get(WEB, timeout=1).is_success:
                    break
            except httpx.RequestError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError('Local test servers did not become ready.')
            time.sleep(0.25)
        verify(args.screenshots)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)


if __name__ == '__main__':
    main()
