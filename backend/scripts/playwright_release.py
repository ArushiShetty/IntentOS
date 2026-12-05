"""All-module browser acceptance against a local, seeded IntentOS instance."""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

WEB = "http://127.0.0.1:5773"
API = "http://127.0.0.1:8773"
ROOT = Path(__file__).resolve().parents[2]

def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
    overflow = page.evaluate("""() => [...document.querySelectorAll('main, .canvas, .page, .shell, .hero, .landing-nav, footer')]
        .filter(e => e.getBoundingClientRect().right > innerWidth + 1).map(e => e.className)""")
    assert not overflow, (page.url, overflow)

def login(page, role):
    page.goto(WEB + "/login")
    page.get_by_role("button", name={"operator": "Priya Nair (Operator) operator", "viewer": "Rohan Verma (Viewer) viewer"}[role], exact=True).click()
    expect(page.locator(".topbar")).to_be_visible(timeout=15000)
    expect(page).to_have_url(WEB + "/app/overview")
    expect(page.locator(".overview-health")).to_be_visible()
    assert page.evaluate("window.scrollY") == 0

def submit(page, objective, route=None, target=None, acknowledgement=True):
    field = page.get_by_role("textbox", name="Global intent bar")
    field.fill(objective)
    if acknowledgement:
        with page.expect_response(lambda r: r.url.endswith("/ui-ack"), timeout=20000) as evt:
            field.press("Enter")
        response = evt.value
        assert response.ok, response.text()
        payload = response.json()
        assert any(ev["status"] == "ui_confirmed" for ev in payload["events"]), payload
    else:
        field.press("Enter")
    if route:
        expect(page).to_have_url(WEB + "/app/" + route)
    if target:
        expect(page.get_by_test_id(target)).to_have_attribute("data-destination-focused", "true", timeout=5000)
        expect(page.get_by_test_id(target)).to_be_in_viewport(timeout=8000)
        if target == "transaction-detail-panel":
            expect(page.get_by_test_id(target)).to_have_attribute("data-record-reference", "PAY-SYN-1001")
    expect(page.get_by_role("button", name="Run intent")).to_be_enabled()
    no_overflow(page)
    print("PASS", objective, flush=True)

def attach_errors(page, errors):
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda event: errors.append(event.text) if event.type == "error" else None)

def verify(screenshots):
    assert httpx.get(API + "/health", timeout=5).json()["database_backend"] == "sqlite_dev"
    assert httpx.get(API + "/transactions", timeout=5).status_code == 401
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--enable-unsafe-swiftshader"])
        context = browser.new_context(viewport={"width": 1440, "height": 960}, accept_downloads=True)
        page = context.new_page()
        attach_errors(page, errors)
        login(page, "operator")
        nav = page.get_by_role("navigation", name="Main navigation")

        def capture(name):
            page.evaluate("window.scrollTo(0, 0)")
            no_overflow(page)
            page.screenshot(path=screenshots / (name + ".png"), animations="disabled")

        expect(page.get_by_role("group", name="Explore payment statuses")).to_be_visible()
        capture("01-overview")
        page.locator(".intent-console").screenshot(path=screenshots / "07-intent-console.png", animations="disabled")
        for label, route, testid, name in [
            ("Products", "products", "products-grid", "02-products"),
            ("Payments", "transactions", "payments-results", "03-payments"),
            ("Support", "tickets", "support-results", "04-support"),
            ("Reports", "reports", None, "05-reports"),
            ("Activity", "history", "activity-results", "06-activity"),
        ]:
            nav.get_by_role("button", name=label, exact=True).click()
            expect(page).to_have_url(WEB + "/app/" + route)
            if testid:
                expect(page.get_by_test_id(testid)).to_be_visible()
            if route == "reports":
                page.get_by_role("button", name="Previous calendar month").click()
                expect(page.get_by_test_id("report-summary-panel")).to_be_visible()
            capture(name)
        assert not errors, errors
        print("PASS screenshots for all six workspace views and Intent Console", flush=True)

        nav.get_by_role("button", name="Overview", exact=True).click()
        orbit = page.get_by_test_id("studio-orbit")
        expect(orbit).to_have_attribute("data-phase", "idle")
        expect(orbit).to_have_attribute("data-in-view", "true")
        assert page.locator(".canvas canvas").count() == 0
        orbit_animation = orbit.locator(".studio-orbit-track").first
        expect(orbit_animation).to_have_css("animation-play-state", "running")
        page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, value: true}); document.dispatchEvent(new Event('visibilitychange'))")
        expect(orbit_animation).to_have_css("animation-play-state", "paused")
        page.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))")
        expect(orbit_animation).to_have_css("animation-play-state", "running")
        page.locator(".account > button").click()
        expect(page.locator(".account-menu")).to_be_visible()
        account_box = page.locator(".account-menu").bounding_box()
        assert account_box["x"] >= 0 and account_box["x"] + account_box["width"] <= 1440
        page.keyboard.press("Escape")
        expect(page.locator(".account-menu")).to_have_count(0)
        page.get_by_role("group", name="Explore payment statuses").get_by_role("button", name="Failed 11").click()
        expect(page.locator(".overview-payment-center strong")).to_have_text("42.3%")
        page.set_viewport_size({"width": 1440, "height": 460})
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        expect(orbit_animation).to_have_css("animation-play-state", "paused")
        page.evaluate("window.scrollTo(0, 0)")
        expect(orbit_animation).to_have_css("animation-play-state", "running")
        page.set_viewport_size({"width": 1440, "height": 960})

        nav.get_by_role("button", name="Products", exact=True).click()
        first = page.get_by_test_id("product-card-POS-SYN-06")
        first.get_by_role("button", name="Details", exact=False).focus()
        page.keyboard.press("Enter")
        dialog = page.get_by_role("dialog", name=first.locator("h3").inner_text(), exact=True)
        expect(dialog).to_be_visible()
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(first.get_by_role("button", name="Details", exact=False)).to_be_focused()
        select = first.get_by_role("button", name="Select for comparison", exact=False)
        select.press("Space")
        expect(select).to_have_attribute("aria-pressed", "true")
        select.press("Space")
        expect(select).to_have_attribute("aria-pressed", "false")
        page.get_by_role("searchbox", name="Search products").fill("absent-example")
        expect(page.get_by_test_id("products-empty")).to_be_visible()
        page.get_by_role("button", name="Clear", exact=True).click()
        expect(first).to_be_visible()

        nav.get_by_role("button", name="Overview", exact=True).click()
        interpretation_requests, plan_requests = [], []
        page.route("**/intents/interpret", lambda route: interpretation_requests.append(route))
        page.route("**/runs/plan", lambda route: plan_requests.append(route))
        field = page.get_by_role("textbox", name="Global intent bar")
        field.fill("Find why PAY-SYN-1001 failed.")
        field.press("Enter")
        expect(orbit).to_have_attribute("data-phase", "interpreting")
        expect(page.get_by_text("Interpreting objective", exact=False)).to_be_visible()
        assert interpretation_requests
        interpretation_requests[0].continue_()
        expect(orbit).to_have_attribute("data-phase", "planning")
        expect(page.get_by_text("Planning workflow", exact=False)).to_be_visible()
        assert plan_requests
        with page.expect_response(lambda response: response.url.endswith("/ui-ack")) as refreshed:
            plan_requests[0].continue_()
        assert refreshed.value.ok
        page.unroute("**/intents/interpret")
        page.unroute("**/runs/plan")
        expect(page.get_by_test_id("transaction-detail-panel")).to_have_attribute("data-destination-focused", "true")
        expect(page.get_by_test_id("transaction-detail-panel")).to_have_attribute("data-record-reference", "PAY-SYN-1001")
        page.get_by_role("button", name="View workflow").click()
        expect(page.locator(".workflow-step-row").first).to_be_visible()
        capture("08-verified-workflow")
        submit(page, "Open the ticket linked to PAY-SYN-1002.", "tickets", "ticket-detail-panel")
        submit(page, "Compare three laptops under INR 80,000.", "products", "product-comparison-panel")
        submit(page, "Give October's reports.", "reports", "report-summary-panel")
        submit(page, "Show my activity today.", "history", "activity-results")

        nav.get_by_role("button", name="Overview", exact=True).click()
        submit(page, "Create a support ticket for PAY-SYN-1001.", acknowledgement=False)
        expect(orbit).to_have_attribute("data-phase", "approval")
        expect(orbit_animation).to_have_css("animation-play-state", "paused")
        approval = page.get_by_test_id("approval-gate-panel")
        expect(approval).to_contain_text("PAY-SYN-1001")
        capture("09-approval")
        approval_requests = []
        page.route("**/approve-and-execute", lambda route: approval_requests.append(route))
        approval.get_by_role("button", name="Approve & Execute", exact=False).click()
        expect(orbit).to_have_attribute("data-phase", "executing")
        expect(page.get_by_text("Executing approved workflow", exact=False)).to_be_visible()
        assert approval_requests
        with page.expect_response(lambda response: response.url.endswith("/ui-ack")) as acknowledged:
            approval_requests[0].continue_()
        assert acknowledged.value.ok
        page.unroute("**/approve-and-execute")
        expect(page.get_by_test_id("ticket-detail-panel")).to_contain_text("PAY-SYN-1001")
        page.reload()
        expect(page.get_by_test_id("support-results")).to_contain_text("PAY-SYN-1001")
        print("PASS workflow destinations, approved write, and persistence", flush=True)
        context.close()

        for width in (768, 390, 320):
            context = browser.new_context(viewport={"width": width, "height": 900}, has_touch=True, reduced_motion="reduce")
            page = context.new_page()
            attach_errors(page, errors)
            login(page, "viewer")
            no_overflow(page)
            expect(page.get_by_test_id("studio-orbit").locator(".studio-orbit-track").first).to_have_css("animation-name", "none")
            page.locator(".account > button").tap()
            expect(page.locator(".account-menu")).to_be_visible()
            account_box = page.locator(".account-menu").bounding_box()
            assert account_box["x"] >= 0 and account_box["x"] + account_box["width"] <= width
            page.locator(".account > button").tap()
            page.screenshot(path=screenshots / f"overview-{width}.png", animations="disabled")
            nav = page.get_by_role("navigation", name="Main navigation")
            for label, route in [("Products","products"), ("Support","tickets"), ("Reports","reports"), ("Activity","history")]:
                page.get_by_role("button", name="Open navigation").click()
                nav.get_by_role("button", name=label, exact=True).click()
                expect(page).to_have_url(WEB + "/app/" + route)
                no_overflow(page)
            submit(page, "Find why PAY-SYN-1001 failed.", "transactions", "transaction-detail-panel")
            page.get_by_role("button", name="Close detail").click()
            if width == 320:
                submit(page, "Create a support ticket for PAY-SYN-1003.", acknowledgement=False)
                expect(page.locator(".alert-banner.danger")).to_contain_text("is read-only and cannot execute write actions")
            print(f"PASS route layout, touch controls and reduced motion at {width}px", flush=True)
            context.close()
        browser.close()
    assert not errors, errors
    print("PASS console and page error checks", flush=True)

def run_local(screenshots):
    screenshots.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_PUBLISHABLE_KEY", "GEMINI_API_KEY"):
        env.pop(name, None)
    env.update(APP_ENV="development", DEV_AUTH_MODE="true", FRONTEND_ORIGIN=WEB, VITE_API_URL=API, INTENTOS_DB_PATH=":memory:")
    commands = [
        ([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8773"], ROOT / "backend"),
        (["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5773", "--strictPort"], ROOT / "frontend"),
    ]
    processes = []
    logs = []
    try:
        for args, cwd in commands:
            log = (screenshots / (cwd.name + ".log")).open("w", encoding="utf-8")
            logs.append(log)
            processes.append(subprocess.Popen(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        deadline = time.monotonic() + 25
        while True:
            try:
                if httpx.get(API + "/health", timeout=1).is_success and httpx.get(WEB, timeout=1).is_success:
                    break
            except httpx.RequestError:
                pass
            if any(p.poll() is not None for p in processes) or time.monotonic() > deadline:
                    raise RuntimeError(f"Local servers did not start: {[p.poll() for p in processes]}; inspect the logs in {screenshots}")
            time.sleep(0.25)
        verify(screenshots)
    finally:
        for process in processes:
            process.terminate()
            process.wait(timeout=10)
        for log in logs:
            log.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path, required=True)
    run_local(parser.parse_args().screenshots)
