"""Playwright browser check for the private portal.py two-portal flow.

Every university response is fulfilled in memory; this script never contacts a
real university and never types a real password.  Run it from the repository
root with ``python backend/check_portal_pairing_ui.py``.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend" / "src"))

from portal import private_app
from unitrack.service import UniTrackService


SAMPLE = (ROOT / "backend" / "examples" / "portal_c.html").read_text(encoding="utf-8")


async def fake_university(route):
    host = route.request.url.split("/", 3)[2]
    if host not in {"lms.northgate.example", "erp.northgate.example"}:
        return await route.abort()
    # Deliberately use different labels for the two simulated portals. The
    # local connector must scope the saved marker by origin, not reject one
    # portal because the other portal was saved most recently.
    marker = "NG-LMS-100" if host.startswith("lms.") else "NG-ERP-200"
    body = SAMPLE.replace("<body>",
                         f'<body><p>Student ID <b>{marker}</b></p>')
    await route.fulfill(content_type="text/html; charset=utf-8", body=body)


def watch_page(page, diagnostics):
    """Collect browser failures without hiding them behind the UI."""
    page.on("pageerror", lambda error: diagnostics["pageerrors"].append(str(error)))
    page.on("console", lambda message: diagnostics["console"].append(message.text)
            if message.type == "error" else None)


def watch_context(context, diagnostics):
    context.on("page", lambda page: watch_page(page, diagnostics))
    for page in context.pages:
        watch_page(page, diagnostics)


async def assert_clean(page, diagnostics, label):
    if diagnostics["pageerrors"]:
        raise AssertionError(f"{label}: pageerror(s): {diagnostics['pageerrors']}")
    if diagnostics["console"]:
        raise AssertionError(f"{label}: console error(s): {diagnostics['console']}")
    state = await page.evaluate("({error: portalState.error, message: portalState.message})")
    if state.get("error"):
        raise AssertionError(f"{label}: portal error state: {state['error']}")
    visible = await page.locator(".portal-error:visible").all_inner_texts()
    if visible:
        raise AssertionError(f"{label}: visible portal error: {visible}")


async def assert_dashboard(page, diagnostics, label):
    await assert_clean(page, diagnostics, label)
    # text_content also checks compact desktop sections that may be visually
    # collapsed by the responsive stylesheet while still being on the page.
    text = await page.locator("#screen").text_content() or ""
    if "Software Engineering" not in text:
        state = await page.evaluate("({view, courses: typeof courses !== 'undefined' ? courses.map(c => c.name) : [], tasks: typeof tasks !== 'undefined' ? tasks.map(t => t.title) : [], error: portalState.error, message: portalState.message})")
        raise AssertionError(f"{label}: imported subject is not on dashboard; state={state}; text={text[:1000]}")
    if "UML Diagrams" not in text:
        raise AssertionError(f"{label}: imported task is not on dashboard")
    if await page.locator(".safety-line").count() < 2:
        raise AssertionError(f"{label}: dashboard did not render imported subjects")
    if await page.locator(".deadline-line").count() < 2:
        raise AssertionError(f"{label}: dashboard did not render imported tasks")


async def wait_idle(page):
    for _ in range(300):
        if not await page.evaluate("portalState.busy"):
            return
        await asyncio.sleep(0.1)
    raise AssertionError("portal operation did not become idle")


async def login_and_confirm(page, url, diagnostics):
    await page.locator("#portal-url").fill(url)
    await page.locator("[data-cmd=portal-login]").click()
    await wait_idle(page)
    if await page.locator(".portal-results tbody").count():
        if await page.locator("#portal-ack").count():
            await page.locator("#portal-ack").check()
        await page.locator("[data-cmd=portal-confirm]").click()
    await wait_idle(page)
    await assert_dashboard(page, diagnostics, f"sync {url}")


async def check():
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=False)
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "pair-ui.db")
            service = UniTrackService(db_path)
            try:
                diagnostics = {"pageerrors": [], "console": []}
                async with private_app(browser, service, "pair-ui", False,
                                       portal_route=fake_university,
                                       page_observer=lambda context: watch_context(context, diagnostics)) as (app, connectors):
                    app.set_default_timeout(15000)
                    await app.wait_for_timeout(500)
                    if await app.locator("[data-cmd=portal-login]").count() == 0:
                        raise AssertionError("private portal UI did not load (binding=" +
                                             str(await app.evaluate("typeof window.uniTrackPortal")) +
                                             ", local=" + str(await app.evaluate("typeof window.localPortalPage")) + "): " +
                                             (await app.locator("body").inner_text()) +
                                             " portal.js=" + str((await app.request.get(
                                                 app.url + "portal.js")).status))
                    await app.screenshot(path=str(ROOT / "docs/screenshots/phase2-followup-before.png"),
                                         full_page=True)

                    # First portal: this is the real button rendered by portal.js.
                    await login_and_confirm(app, "https://lms.northgate.example/", diagnostics)
                    await app.evaluate("navigate('portal')")
                    if await app.locator("[data-cmd=portal-add-second]").count() == 0:
                        raise AssertionError("first portal did not expose add-second: " +
                                             str(await app.evaluate("JSON.stringify(portalState)")) +
                                             " body=" + await app.locator("body").inner_text())
                    await app.locator("[data-cmd=portal-add-second]").click()
                    pair_text = await app.locator(".portal-pair-confirm").inner_text()
                    assert "https://lms.northgate.example" in pair_text
                    assert "same university" in pair_text.casefold()
                    await app.locator("#portal-same-university").check()

                    # Second portal: the button sends add_second=true through the
                    # private binding and keeps the first connector alive.
                    await login_and_confirm(app, "https://erp.northgate.example/", diagnostics)
                    origins = await app.evaluate("portalState.origins")
                    if len(origins) != 2:
                        raise AssertionError("second portal was not linked: " +
                                             str(await app.evaluate("JSON.stringify(portalState)")))
                    options = json.loads(service.storage.get_metadata("portal_options") or "{}")
                    records = options.get("portals", {})
                    if set(records) != {"https://lms.northgate.example", "https://erp.northgate.example"}:
                        raise AssertionError(f"portal_options lost an origin record: {options}")
                    if records["https://lms.northgate.example"].get("marker") == records["https://erp.northgate.example"].get("marker"):
                        raise AssertionError("portal_options did not retain distinct account markers")
                    if any(key.casefold() in {"password", "token", "cookie"}
                           for key in options):
                        raise AssertionError("portal_options contains a credential-like key")
                    assert "lms.northgate.example" in connectors
                    assert "erp.northgate.example" in connectors
                    assert not connectors["lms.northgate.example"].context.is_closed()
                    await assert_clean(app, diagnostics, "paired portals")
                    await app.screenshot(path=str(ROOT / "docs/screenshots/phase2-followup-after.png"),
                                         full_page=True)

            finally:
                service.close()

            # Re-open both the service and portal.py with the same local
            # database. Both links load before sign-in, and the second source
            # updates without pairing again.
            service = UniTrackService(db_path)
            try:
                diagnostics = {"pageerrors": [], "console": []}
                async with private_app(browser, service, "pair-ui", False,
                                       portal_route=fake_university,
                                       page_observer=lambda context: watch_context(context, diagnostics)) as (app, connectors):
                    app.set_default_timeout(15000)
                    await wait_idle(app)
                    assert len(await app.evaluate("portalState.origins")) == 2
                    # Exercise the second portal first after a restart, then
                    # the first one. Both must auto-reuse their own saved
                    # review rules and marker despite different account labels.
                    await app.locator("#portal-url").fill("https://erp.northgate.example/")
                    await app.locator("[data-cmd=portal-login]").click()
                    await wait_idle(app)
                    await assert_dashboard(app, diagnostics, "ERP sync after restart")
                    if not (await app.evaluate("portalState.account")).endswith("200"):
                        raise AssertionError("ERP account label was not retained after restart")
                    assert len(await app.evaluate("portalState.origins")) == 2
                    await app.evaluate("navigate('portal')")
                    await login_and_confirm(app, "https://lms.northgate.example/", diagnostics)
                    assert len(await app.evaluate("portalState.origins")) == 2
                    await assert_dashboard(app, diagnostics, "LMS sync after restart")
                    if not (await app.evaluate("portalState.account")).endswith("100"):
                        raise AssertionError("LMS account label was not retained after restart")
                    required = {"lms.northgate.example", "erp.northgate.example"}
                    if not required.issubset(connectors):
                        raise AssertionError(f"restart lost a portal connector: {set(connectors)}")
                    if any(connectors[name].context.is_closed() for name in required):
                        raise AssertionError("one portal connector closed while syncing the other")
            finally:
                service.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(check())
    print("portal.py two-portal UI and restart checks passed")
