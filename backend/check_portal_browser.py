"""Offline, optional Chrome integration check. Run from the project root."""
import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from portal import private_app
from unitrack.portal_browser import academic_html, CAPTURE, ROLES
from unitrack.portal_sync import PortalSync
from unitrack.service import UniTrackService


async def check_returning_login(browser):
    """Simulate fresh sessions with an SSO callback and two academic links."""
    service = UniTrackService()
    origin = "https://student.example"
    tasks, attendance = (ROOT / "backend/examples/portal_c.html").read_text(
        encoding="utf-8").split("<h2>Attendance</h2>")
    try:
        for attempt in range(3):
            student = "ST-100" if attempt < 2 else "ST-999"
            requested = []

            async def campus(route):
                url = route.request.url
                requested.append(url)
                if url == origin + "/login":
                    content = '<input type="password"><a href="/home?ticket=temporary">Sign in</a>'
                elif url == origin + "/home?ticket=temporary":
                    content = f"""<p>Roll No: {student}</p>
                        <a href="/student/tasks">My assignments</a>
                        <a href="/attendance">Attendance</a>
                        <a href="https://external.example/tasks">Tasks</a>
                        <a href="/delete">Assignments</a>
                        <a href="/tasks?key=private">Tasks</a>"""
                elif url == origin + "/student/tasks":
                    content = tasks.replace("UML Diagrams", f"Updated task {attempt}")
                elif url == origin + "/attendance":
                    content = attendance
                else:
                    return await route.abort()
                await route.fulfill(content_type="text/html", body=content)

            async with private_app(browser, service, "returning", False) as (app, connector):
                app.set_default_timeout(15000)
                await connector.context.route("**/*", campus)
                await app.wait_for_function("!portalState.busy")
                address = app.locator("#portal-url")
                if not attempt:
                    await address.fill(origin + "/login")
                else:
                    assert await address.input_value() == origin + "/login"
                    assert await app.evaluate("tasks.length") == 0
                async with connector.context.expect_page() as window:
                    await app.locator('[data-cmd=portal-login]').click()
                page = await window.value
                await page.get_by_role("link", name="Sign in").click()
                await app.wait_for_function("!portalState.busy")
                if attempt == 2:
                    assert "same student ID" in await app.locator(".portal-feedback").inner_text()
                    assert len(requested) == 2
                    assert await app.evaluate("tasks.length") == 0
                    assert any(t["title"] == "Updated task 1" for t in service.assignments())
                    continue
                assert set(requested) == {origin + path for path in (
                    "/login", "/home?ticket=temporary", "/student/tasks", "/attendance")}
                if not attempt:
                    assert not service.list_subjects()
                    await app.locator('[data-cmd=portal-confirm]').click()
                    await app.wait_for_function("!portalState.busy")
                assert await app.evaluate("view") == "overview"
                assert await app.locator(".summary-line").count() == 2
                assert await app.evaluate("tasks.length") == 3
                assert await app.evaluate("title => tasks.some(t => t.title === title)", f"Updated task {attempt}")
                assert len(connector.sync.registry.list_versions(connector.sync.source)) == 1
                saved = service.storage.get_metadata("portal_options")
                assert "temporary" not in saved and "ST-100" not in saved
                if attempt == 1:
                    await app.locator("[data-go=portal]").click()
                    async with app.expect_navigation():
                        await app.locator("[data-cmd=portal-logout]").click()
                    await app.wait_for_function("!portalState.busy")
                    assert page.is_closed()
                    assert await app.evaluate("tasks.length") == 0
        print("Fresh login, discovery, returning sync, sign-out and student isolation passed.")
    finally:
        service.close()


async def check():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="chrome", chromium_sandbox=True)
        service = UniTrackService()
        try:
            async with private_app(browser, service, "sample", True) as (app, connector):
                errors = []
                app.on("pageerror", lambda exc: errors.append(str(exc)))
                app.set_default_timeout(10000)
                await app.set_viewport_size({"width": 1440, "height": 1050})

                async def click(command):
                    await app.locator(f'[data-cmd="{command}"]:visible').first.click()
                    await app.wait_for_function("!portalState.busy")
                    message = await app.evaluate("portalState.error || portalState.message")
                    print(command, message, flush=True)

                assert (await app.request.get(app.url + "subjects")).status == 403
                await app.wait_for_function("!portalState.busy")
                async with connector.context.expect_page() as opened:
                    await app.locator('[data-cmd="portal-login"]').click()
                tab = await opened.value
                await tab.get_by_role("link").wait_for()
                assert await tab.evaluate("typeof window.uniTrackPortal") == "undefined"
                await tab.get_by_role("link").click()
                await app.wait_for_function("!portalState.busy")
                assert not service.list_subjects()
                assert await app.evaluate("portalState.account") == "•••-01"
                assert await app.locator(".portal-results tbody tr").count() == 7
                if "--screenshots" in sys.argv:
                    await app.wait_for_timeout(600)
                    await app.screenshot(path=str(ROOT / "portal-preview.png"), full_page=True)
                await click("portal-confirm")
                assert len(service.assignments()) == 3
                await app.locator('[data-go=portal]').click()
                await app.locator("#portal-auto").check()
                assert await app.evaluate("!!portalState.schedule")
                await click("portal-sync")
                assert len(service.assignments()) == 3
                assert await app.evaluate("portalState.import.items_unchanged") == 3
                path = ROOT / "backend/examples/portal_c.html"
                changed = path.read_text(encoding="utf-8").replace("<body>", "<body>Student ID <b>DEMO-01</b>")
                changed = changed.replace(">21<", ">22<").replace(">87.5<", ">91.7<")
                changed = changed.replace("UML Diagrams", "UML <em>Updated</em>")
                url = tab.url
                await tab.route(url, lambda route: route.fulfill(content_type="text/html", body=changed))
                await click("portal-sync")
                assert any(a["present_classes"] == 22 for a in service.attendance_report())
                assert any(i["title"] == "UML Updated" for i in service.assignments())
                assert len(service.assignments()) == 3
                await app.locator(".portal-results [data-go=overview]").click()
                await app.wait_for_selector(".summary-line")
                assert await app.locator(".summary-line").count() == 2
                assert "91.7%" in await app.locator(".summary").inner_text()
                assert await app.evaluate("tasks.some(t => t.title === 'UML Updated')")
                assert "Data Structures" not in await app.locator("#screen").inner_text()
                if "--screenshots" in sys.argv:
                    await app.wait_for_timeout(1100)
                    await app.screenshot(path=str(ROOT / "portal-dashboard.png"), full_page=True)
                await app.locator('[data-go=portal]').click()
                stamp = service.storage.last_updated()
                await tab.route(url, lambda route: route.fulfill(
                    content_type="text/html", body='<input type="password">'))
                await click("portal-sync")
                assert not await app.evaluate("!!portalState.schedule")
                assert "verification" in await app.locator(".portal-feedback").inner_text()
                assert service.storage.last_updated() == stamp
                assert len(service.assignments()) == 3
                for letter in "abc":
                    source = (ROOT / f"backend/examples/portal_{letter}.html").read_text(encoding="utf-8")
                    await tab.set_content(source + '<input type=hidden value="private">' +
                                          '<table><tr><th>Private</th></tr><tr><td>private</td></tr></table>')
                    capture = await tab.evaluate(CAPTURE, {"roles": ROLES, "expected": url, "marker": ""})
                    clean = academic_html(capture["tables"])
                    assert "private" not in clean
                    with_service = UniTrackService()
                    try:
                        preview = PortalSync(with_service, "me").preview("example", {"p": clean})
                        assert len(preview["tasks"]) == 3
                        assert len(preview["attendance"]) == (2 if letter == "c" else 3)
                    finally:
                        with_service.close()
                assert not errors, errors
            # No real domain is contacted. Simulate two authenticated pages
            # from an unfamiliar portal with a custom date heading.
            service.close()
            service = UniTrackService()
            async with private_app(browser, service, "other", False) as (app, connector):
                app.set_default_timeout(10000)
                await app.wait_for_function("!portalState.busy")
                sample = path.read_text(encoding="utf-8").replace("Due Date", "Cutoff stamp")
                tasks, attendance = sample.split("<h2>Attendance</h2>")

                async def new_site(route):
                    url = route.request.url
                    if not url.startswith("https://university.example/"):
                        return await route.abort()
                    body = tasks if url.endswith("/tasks") else attendance
                    await route.fulfill(content_type="text/html", body="<b>STU-77</b>" + body)

                await connector.context.route("**/*", new_site)
                await app.locator(".portal-manual>summary").click()
                for name in ("tasks", "attendance"):
                    await app.locator("#portal-url").fill("https://university.example/" + name)
                    await click("portal-open")
                await click("portal-tabs")
                for box in await app.locator("[name=portal-tab]").all():
                    await box.check()
                await app.locator("#portal-marker").fill("STU-77")
                await app.locator(".portal-fields>summary").click()
                await app.locator('[data-field="deadline"]').fill("Cutoff stamp")
                await click("portal-preview")
                assert await app.locator(".portal-results tbody tr").count() == 7
                await click("portal-confirm")
                await click("portal-sync")
                assert len(service.assignments()) == 3
                metadata = service.storage.get_metadata("portal_options")
                assert "STU-77" not in metadata and "cutoff stamp" in metadata
                await app.reload()
                await app.wait_for_function("!portalState.busy")
                assert await app.locator('[data-field="deadline"]').input_value() == "cutoff stamp"
                await app.locator(".portal-manual>summary").click()
                await click("portal-tabs")
                for box in await app.locator("[name=portal-tab]").all():
                    await box.check()
                await app.locator("#portal-marker").fill("STU-88")
                await click("portal-preview")
                assert "same student ID" in await app.locator(".portal-feedback").inner_text()
            await check_returning_login(browser)
            print("Portal browser checks passed.")
        finally:
            await browser.close()
            service.close()


if __name__ == "__main__":
    asyncio.run(check())
