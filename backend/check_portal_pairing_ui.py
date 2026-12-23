"""Playwright browser check for the private portal.py two-portal flow.

Every university response is fulfilled in memory; this script never contacts a
real university and never types a real password.  Run it from the repository
root with ``python backend/check_portal_pairing_ui.py``.
"""
from __future__ import annotations

import asyncio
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
    body = SAMPLE.replace("<body>",
                         '<body><p>Student ID <b>NG-100</b></p>')
    await route.fulfill(content_type="text/html; charset=utf-8", body=body)


async def wait_idle(page):
    for _ in range(300):
        if not await page.evaluate("portalState.busy"):
            return
        await asyncio.sleep(0.1)
    raise AssertionError("portal operation did not become idle")


async def login_and_confirm(page, url):
    await page.locator("#portal-url").fill(url)
    await page.locator("[data-cmd=portal-login]").click()
    await page.locator(".portal-results tbody").first.wait_for()
    if await page.locator("#portal-ack").count():
        await page.locator("#portal-ack").check()
    await page.locator("[data-cmd=portal-confirm]").click()
    await wait_idle(page)


async def check():
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=False)
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "pair-ui.db")
            service = UniTrackService(db_path)
            try:
                async with private_app(browser, service, "pair-ui", False,
                                       portal_route=fake_university) as (app, connectors):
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
                    await login_and_confirm(app, "https://lms.northgate.example/")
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
                    await login_and_confirm(app, "https://erp.northgate.example/")
                    origins = await app.evaluate("portalState.origins")
                    if len(origins) != 2:
                        raise AssertionError("second portal was not linked: " +
                                             str(await app.evaluate("JSON.stringify(portalState)")))
                    assert "lms.northgate.example" in connectors
                    assert "erp.northgate.example" in connectors
                    assert not connectors["lms.northgate.example"].context.is_closed()
                    await app.screenshot(path=str(ROOT / "docs/screenshots/phase2-followup-after.png"),
                                         full_page=True)

            finally:
                service.close()

            # Re-open both the service and portal.py with the same local
            # database. Both links load before sign-in, and the second source
            # updates without pairing again.
            service = UniTrackService(db_path)
            try:
                async with private_app(browser, service, "pair-ui", False,
                                       portal_route=fake_university) as (app, _):
                    app.set_default_timeout(15000)
                    await wait_idle(app)
                    assert len(await app.evaluate("portalState.origins")) == 2
                    await app.locator("#portal-url").fill("https://erp.northgate.example/")
                    await app.locator("[data-cmd=portal-login]").click()
                    await wait_idle(app)
                    assert len(await app.evaluate("portalState.origins")) == 2
            finally:
                service.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(check())
    print("portal.py two-portal UI and restart checks passed")
