"""Launch a private UniTrack dashboard and an isolated university browser."""
from __future__ import annotations

import argparse
import asyncio
import re
import secrets
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from unitrack.http_api import make_server
from unitrack.models import ValidationError
from unitrack.portal_browser import PortalBrowser
from unitrack.service import UniTrackService


def dashboard_data(service, user_id=None):
    """Return dashboard data for the bound local profile after an import."""
    uid = user_id or service.bound_student or "local"
    # Older desktop imports went through SyncEngine's legacy ``local`` data
    # scope. Keep those records visible to the one bound local profile while
    # newer profile-scoped records continue to use their own id.
    if uid != "local" and service.bound_student == uid:
        if not service.list_subjects(user_id=uid) and not service.assignments(user_id=uid):
            uid = "local"
    data = service.dashboard(user_id=uid)
    # The desktop binding has no hosted API calls for the dashboard. Include
    # complete subject/task views so portal.js can reuse the normal app.js
    # renderers after an import, including submitted and missed work.
    data["subjects"] = [
        {"id": subject.id, "name": subject.name, "code": subject.code,
         "teacher": subject.teacher, "source": subject.source,
         "external_id": subject.external_id}
        for subject in service.list_subjects(user_id=uid)
    ]
    data["assignments"] = service.assignments(user_id=uid)
    data["attendance"] = service.attendance_report(user_id=uid)
    return data


async def demo_portal(route):
    """Everything in this context is local, including the login simulation."""
    address = route.request.url
    if address == "https://campus.example/":
        body = """<!doctype html><title>Sample university</title>
        <main style="margin:10vh auto;max-width:34rem;font:18px system-ui;color:#16483c">
        <h1>Northgate University</h1><p>Offline portal demonstration</p>
        <a href="/courses">Continue as sample student</a></main>"""
    elif address == "https://campus.example/courses":
        body = (ROOT / "backend/examples/portal_c.html").read_text(encoding="utf-8")
        body = body.replace("<body>", '<body style="font:16px system-ui;margin:4%;color:#16483c">'
                            '<style>td,th{padding:8px;text-align:left}</style>'
                            '<p>Student ID <b>DEMO-01</b></p><p>UniTrack will return to your dashboard.</p>')
    else:
        return await route.abort()
    await route.fulfill(content_type="text/html; charset=utf-8", body=body)


@asynccontextmanager
async def private_app(browser, service, profile, demo, portal_route=None, page_observer=None):
    # Only the dashboard page can contact this server. University pages run
    # in their own temporary context without the binding or dashboard key.
    # The local dashboard binding is the only privileged path.  The current
    # HTTP server already protects API routes with its auth layer; no separate
    # dashboard-key argument is needed (and older servers do not accept one).
    key = secrets.token_urlsafe(32)
    server = make_server(service, port=0, static_dir=ROOT / "frontend")
    base = f"http://127.0.0.1:{server.server_port}/"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        async def new_connector():
            portal = await browser.new_context(no_viewport=True, accept_downloads=False,
                                               service_workers="block")
            if demo:
                await portal.route("**/*", demo_portal)
            elif portal_route:
                await portal.route("**/*", portal_route)
            if page_observer:
                page_observer(portal)
            return PortalBrowser(portal, service, profile, demo)

        # Keep one browser context (and in-memory cookie jar) per explicitly
        # selected portal.  Logging out of LMS must not close ERP's session.
        connectors = {}
        active_portal = "default"
        connectors[active_portal] = await new_connector()
        ui = await browser.new_context(no_viewport=True, service_workers="block")
        if page_observer:
            page_observer(ui)
        app = await ui.new_page()

        async def local_only(route):
            if not route.request.url.startswith(base):
                return await route.abort()
            await route.continue_(headers={**route.request.headers, "X-UniTrack": key})

        async def dispatch(source, command, args=None):
            nonlocal active_portal
            if source["frame"] != app.main_frame or app.url != base:
                return {"error": "Open the UniTrack dashboard."}
            args = args or {}
            # The local portal page uses this explicit flag for the optional
            # second connector; it is never inferred from a hostname.
            if command == "login" and args.get("add_second") is True:
                args["add_second"] = True
            requested = args.get("portal_origin") or args.get("origin")
            if not requested and command == "login":
                requested = args.get("url")
            if requested:
                try:
                    requested = requested.split("/", 3)[2].lower()
                except (AttributeError, IndexError):
                    requested = active_portal
            requested = requested or active_portal
            if requested not in connectors:
                connectors[requested] = await new_connector()
            active_portal = requested
            connector = connectors[active_portal]
            try:
                if command == "logout":
                    if connector.lock.locked():
                        raise ValidationError("Finish the current operation before ending the session.")
                    await connector.context.close()
                    connectors[active_portal] = await new_connector()
                    return {}
                result = await connector.action(command, args)
                if result.get("import") or (command == "status" and connector.approved):
                    result["dashboard"] = dashboard_data(service)
                return result
            except ValidationError as exc:
                return {"error": str(exc)[:500]}
            except Exception:
                # Browser exceptions can contain full URLs, including SSO data.
                return {"error": "Could not read the portal. Check your connection and sign in again."}
            finally:
                if command == "login" and not app.is_closed():
                    await app.bring_to_front()

        await app.route("**/*", local_only)
        await app.expose_binding("uniTrackPortal", dispatch)
        await app.goto(base)
        try:
            yield app, connectors
        finally:
            if browser.is_connected():
                for connector in connectors.values():
                    await connector.context.close()
                await ui.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


async def launch(args):
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            channel=args.browser, headless=False, chromium_sandbox=True)
        db = ":memory:" if args.demo else ROOT / f"portal-{args.profile}.db"
        service = UniTrackService(db)
        try:
            async with private_app(browser, service, args.profile, args.demo) as (app, _):
                print("UniTrack is open. Close the dashboard to end the private session.", flush=True)
                await app.wait_for_event("close", timeout=0)
        finally:
            await browser.close()
            service.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="personal", help="separate local name for each student and portal")
    parser.add_argument("--demo", action="store_true", help="sample login and temporary database")
    parser.add_argument("--browser", choices=["chrome", "msedge"], default="chrome")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", args.profile):
        parser.error("Use 1–40 lowercase letters, numbers or hyphens for the profile.")
    try:
        asyncio.run(launch(args))
    except ModuleNotFoundError as exc:
        sys.exit(f"Missing {exc.name}. Install requirements-portal.txt in this Python environment.")
    except KeyboardInterrupt:
        pass
