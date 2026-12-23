"""Stdlib HTTP JSON API with email login, tokens and an admin portal.

Pipeline: frontend -> this API -> services (UniTrackService/AuthService)
-> repositories -> SQLite.  Every student-data endpoint requires a Bearer
session token and is scoped to that token's user; admin endpoints require
an active admin.  Only /health, /auth/signup, /auth/login and the static
frontend files are public.

Still local-first: run it on your own machine/LAN.  Before any public
hosting add HTTPS (tokens must never travel over plain HTTP in public).
"""
from __future__ import annotations

import json
import mimetypes
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

from .adapters import SampleAdapter
from .auth import (AuthError, AuthService, DEMO_ADMIN_EMAIL, DEMO_ADMIN_PASSWORD,
                   DEMO_STUDENT_EMAIL, DEMO_STUDENT_PASSWORD)
from .models import Subject, UserSettings, ValidationError
from .manual_import import CSV_TEMPLATE, MAX_IMPORT_BYTES
from .portal_scraper import CaptchaOtpError, PortalScraperError, PortalScraperFlow
from .registry import AdapterRegistry
from .repositories import User
from .seed import seed_demo
from .service import FieldError, UniTrackService

_API_PREFIXES = (
    "/health", "/dashboard", "/assignments", "/attendance", "/subjects",
    "/settings", "/notifications", "/work-items", "/sync", "/seed",
    "/portal", "/manual", "/events",
    "/auth", "/admin",
)
_PUBLIC_POSTS = {"/auth/signup", "/auth/login"}
_MAX_BODY = 64 * 1024


def _is_api_path(path: str) -> bool:
    """Match API routes without mistaking a static file such as portal.js for /portal."""
    return any(path == prefix.rstrip("/") or
               path.startswith(prefix.rstrip("/") + "/")
               for prefix in _API_PREFIXES)


def _subject_dict(subject: Subject) -> dict:
    return {"id": subject.id, "name": subject.name, "code": subject.code,
            "teacher": subject.teacher, "source": subject.source,
            "external_id": subject.external_id}


def _settings_dict(settings: UserSettings) -> dict:
    return {
        "attendance_threshold": settings.attendance_threshold,
        "reminder_offsets_seconds": list(settings.reminder_offsets_seconds),
        "warning_margin_points": settings.warning_margin_points,
        "timezone_name": settings.timezone_name,
        "attendance_warnings_enabled": settings.attendance_warnings_enabled,
        "new_item_alerts_enabled": settings.new_item_alerts_enabled,
        "current_courses_only": settings.current_courses_only,
    }


class _Handler(BaseHTTPRequestHandler):
    service: UniTrackService  # injected by make_server
    auth: AuthService         # injected by make_server
    portal_flow: PortalScraperFlow  # injected by make_server
    static_dir: Optional[Path] = None
    demo = False

    def log_message(self, *args: object) -> None:
        pass

    # -- plumbing -----------------------------------------------------------
    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "worker-src 'self'; manifest-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")

    def _send(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _body(self, max_bytes: int = _MAX_BODY) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length < 0 or length > max_bytes:
            # Windows can reset the connection before the client receives 413
            # if the socket closes over unread request bytes. Drain briefly,
            # never allocating or parsing the oversized body.
            remaining = min(length, max_bytes + 65536)
            until = time.monotonic() + 0.25
            self.connection.settimeout(0.1)
            try:
                while remaining > 0 and time.monotonic() < until:
                    chunk = self.rfile.read1(min(remaining, 8192))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except OSError:
                pass
            finally:
                self.connection.settimeout(None)
            raise AuthError("request body too large", 413)
        if length == 0:
            return {}
        content_type = (self.headers.get("Content-Type") or "").split(";")[0]
        if content_type != "application/json":
            raise AuthError("Content-Type must be application/json", 415)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as exc:
            raise ValidationError("request body must be JSON") from exc
        if not isinstance(data, dict):
            raise ValidationError("request body must be a JSON object")
        return data

    def _token(self) -> str:
        header = self.headers.get("Authorization") or ""
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return ""

    def _require_user(self, *, allow_must_change: bool = False) -> User:
        user = self.auth.authenticate(self._token())
        if user.must_change_password and not allow_must_change:
            raise AuthError(
                "change your password before using the app", 403)
        return user

    def _client_ip(self) -> str:
        return self.client_address[0] if self.client_address else "local"

    def _send_static(self, url_path: str) -> bool:
        if self.static_dir is None:
            return False
        relative = "index.html" if url_path in ("", "/") else unquote(url_path).lstrip("/")
        root = self.static_dir.resolve()
        target = (root / relative).resolve()
        if target != root and root not in target.parents:
            return False
        if not target.is_file():
            return False
        body = target.read_bytes()
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix in (".html", ".js", ".css", ".svg"):
            content_type += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)
        return True

    # -- GET ------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path == "/health":
                health = {"ok": True, "service": "unitrack-backend", "demo": self.demo}
                if self.demo:
                    health["demo_login"] = {"email": DEMO_STUDENT_EMAIL,
                                            "password": DEMO_STUDENT_PASSWORD}
                self._send(200, health)
                return
            if not _is_api_path(parsed.path):
                if self._send_static(parsed.path):
                    return
                self._send(404, {"error": "not found"})
                return
            if parsed.path == "/auth/me":
                user = self._require_user(allow_must_change=True)
                self._send(200, {"user": user.public()})
                return
            user = self._require_user()
            uid = user.id
            if parsed.path == "/dashboard":
                self._send(200, self.service.dashboard(user_id=uid))
            elif parsed.path == "/portal/enrollment":
                self._send(200, self.portal_flow.enrollment(uid))
            elif parsed.path == "/manual/template":
                self._send(200, {"csv": CSV_TEMPLATE})
            elif parsed.path == "/events":
                self._send(200, {"events": self.service.events(uid)})
            elif parsed.path == "/assignments":
                include = query.get("include_submitted", ["true"])[0].lower() != "false"
                self._send(200, {"items": self.service.assignments(
                    include_submitted=include, user_id=uid)})
            elif parsed.path == "/attendance":
                self._send(200, {"subjects": self.service.attendance_report(uid)})
            elif parsed.path == "/subjects":
                self._send(200, {"subjects": [
                    _subject_dict(s) for s in self.service.list_subjects(uid)]})
            elif parsed.path == "/notifications/due":
                self._send(200, self.service.inbox(uid))
            elif parsed.path == "/settings":
                self._send(200, _settings_dict(self.service.get_settings(uid)))
            elif parsed.path == "/admin/users":
                # Search/filter/sort/paginate; admin auth inside auth.py.
                # Bad limit/offset raise ValueError -> 400 below.
                self._send(200, self.auth.admin_search_users(
                    user,
                    query=query.get("q", [""])[0],
                    role=query.get("role", [""])[0],
                    status=query.get("status", [""])[0],
                    sort=query.get("sort", ["newest"])[0],
                    limit=int(query.get("limit", ["20"])[0]),
                    offset=int(query.get("offset", ["0"])[0])))
            elif parsed.path == "/admin/audit":
                limit = int(query.get("limit", ["100"])[0])
                self._send(200, {"audit": self.auth.admin_audit(user, limit)})
            elif parsed.path.startswith("/admin/users/") and \
                    parsed.path.endswith("/data"):
                target = unquote(parsed.path[len("/admin/users/"):-len("/data")])
                self._send(200, self.auth.admin_user_data(user, target))
            else:
                self._send(404, {"error": "not found"})
        except AuthError as exc:
            self._send(exc.status, {"error": str(exc)})
        except PortalScraperError as exc:
            self._send(exc.status, {"error": str(exc), "code": exc.code})
        except (ValidationError, ValueError) as exc:
            self._send(400, {"error": str(exc)})

    def _event_request(self, *, delete: bool) -> None:
        path = urlparse(self.path).path
        if not path.startswith("/events/") or path.count("/") != 2 or not path[8:]:
            self._send(404, {"error": "not found"})
            return
        try:
            uid = self._require_user().id
            event_id = path[8:]
            if delete:
                result = {"ok": True} if self.service.delete_event(uid, event_id) else None
            else:
                result = self.service.save_event(uid, self._body(), event_id)
            self._send(200 if result else 404, result or {"error": "Event not found."})
        except AuthError as exc:
            self._send(exc.status, {"error": str(exc)})
        except FieldError as exc:
            self._send(400, {"error": str(exc), "field": exc.field})
        except (ValueError, RecursionError):
            self._send(400, {"error": "Invalid event request."})

    def do_PUT(self) -> None:
        self._event_request(delete=False)

    def do_DELETE(self) -> None:
        self._event_request(delete=True)

    # -- POST -------------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/manual/import":
                user = self._require_user()
                # Allow escaped JSON overhead only here. Recheck decoded file bytes.
                data = self._body(6 * MAX_IMPORT_BYTES + 128)
                if isinstance(data.get("content"), str) and len(data["content"].encode()) > MAX_IMPORT_BYTES:
                    raise AuthError("File exceeds 1 MB", 413)
                review = self.portal_flow.start_manual_review(user.id, data)
                self._send(200, {"review": review.summary_dict()})
                return
            data = self._body()
            if parsed.path == "/auth/signup":
                user = self.auth.signup(
                    data.get("email"), data.get("password"),
                    data.get("display_name"))
                # Fresh account gets its own empty portal; log straight in.
                user, token, expires = self.auth.login(
                    data.get("email"), data.get("password"), self._client_ip())
                self._send(201, {"user": user.public(), "token": token,
                                 "expires_at_utc": expires.isoformat()})
                return
            if parsed.path == "/auth/login":
                user, token, expires = self.auth.login(
                    data.get("email"), data.get("password"), self._client_ip())
                self._send(200, {"user": user.public(), "token": token,
                                 "expires_at_utc": expires.isoformat()})
                return
            if parsed.path == "/auth/logout":
                self.auth.logout(self._token())
                self._send(200, {"ok": True})
                return
            if parsed.path == "/auth/change-password":
                user = self._require_user(allow_must_change=True)
                self.auth.change_password(
                    user, data.get("current_password"),
                    data.get("new_password"), keep_token=self._token())
                fresh = self.auth.accounts.by_id(user.id)
                self._send(200, {"user": fresh.public() if fresh else None})
                return

            user = self._require_user()
            uid = user.id
            if parsed.path == "/events":
                self._send(201, self.service.save_event(uid, data))
            elif parsed.path == "/subjects":
                subject = self.service.manual_subject(data, uid)
                self._send(201, _subject_dict(subject))
            elif parsed.path == "/work-items":
                item = self.service.manual_task(data, uid)
                self._send(201, {"id": item.id, "title": item.title})
            elif parsed.path.startswith("/work-items/") and \
                    parsed.path.endswith("/status"):
                item_id = unquote(parsed.path[len("/work-items/"):-len("/status")])
                if not item_id or "/" in item_id:
                    self._send(404, {"error": "not found"})
                    return
                view = self.service.set_work_item_status(
                    item_id, data.get("status", ""), uid)
                self._send(200, view)
            elif parsed.path == "/attendance":
                record = self.service.manual_attendance(data, uid)
                self._send(201, {"subject_id": record.subject_id,
                                 "total_classes": record.total_classes,
                                 "present_classes": record.present_classes,
                                 "absent_classes": record.absent_classes})
            elif parsed.path == "/settings":
                merged = _settings_dict(self.service.get_settings(uid))
                unknown = set(data) - set(merged)
                if unknown:
                    raise ValidationError(
                        f"unknown settings field(s): {', '.join(sorted(unknown))}")
                merged.update(data)
                merged["reminder_offsets_seconds"] = tuple(
                    merged["reminder_offsets_seconds"])
                settings = self.service.update_settings(
                    UserSettings(**merged), uid)
                self._send(200, _settings_dict(settings))
            elif parsed.path == "/notifications/mark-sent":
                if set(data) != {"keys"} or data["keys"] is None:
                    raise FieldError("keys", "Provide the displayed notification keys.")
                self._send(200, self.service.inbox(uid, data["keys"]))
            elif parsed.path == "/portal/change-university":
                if data != {"confirm": True} or data["confirm"] is not True:
                    raise ValidationError("Confirm the university change first.")
                self.portal_flow.reset_university(uid)
                self._send(200, {"ok": True})
            elif parsed.path.startswith("/admin/users/") and parsed.path.endswith("/reset-university"):
                self.auth.require_admin(user)
                target = unquote(parsed.path[len("/admin/users/"):-len("/reset-university")])
                if not self.auth.accounts.by_id(target):
                    raise AuthError("user not found", 404)
                if data.get("confirm") is not True:
                    raise ValidationError("Confirm the reset first.")
                self.portal_flow.reset_university(target, admin_id=uid)
                self._send(200, {"ok": True})
            elif parsed.path == "/portal/scrape":
                # Portal secret is used for this one login only: never
                # stored, logged, or echoed back.  Imports nothing --
                # the student reviews the numbers first.
                try:
                    review = self.portal_flow.start_from_form(uid, data)
                except CaptchaOtpError as exc:
                    # A supported manual-only portal is a routing decision.
                    self._send(200, {"route": "manual", "code": exc.code, "message": str(exc)})
                    return
                finally:
                    data.clear()
                self._send(200, {"review": review.summary_dict()})
            elif parsed.path == "/portal/scrape/confirm":
                result = self.portal_flow.confirm_review(
                    data.get("review_id", ""), student_id=uid,
                    acknowledge_extracted=data.get("acknowledge_extracted") is True)
                self._send(200, {"import": result.to_dict()})
            elif parsed.path == "/portal/scrape/reject":
                self.portal_flow.reject_review(
                    data.get("review_id", ""), student_id=uid)
                self._send(200, {"ok": True})
            elif self.demo and parsed.path == "/seed/demo":
                self._send(200, seed_demo(self.service, uid))
            elif self.demo and parsed.path == "/sync/sample":
                result = self.service.sync(
                    SampleAdapter(base_time=self.service.now()), user_id=uid)
                self._send(200, result.to_dict())
            elif parsed.path.startswith("/admin/users/") and \
                    (parsed.path.endswith("/disable")
                     or parsed.path.endswith("/enable")):
                action = parsed.path.rsplit("/", 1)[-1]
                target = unquote(parsed.path[
                    len("/admin/users/"):-(len(action) + 1)])
                updated = self.auth.admin_set_status(
                    user, target,
                    "disabled" if action == "disable" else "active")
                self._send(200, {"user": updated.public()})
            else:
                self._send(404, {"error": "not found"})
        except AuthError as exc:
            self._send(exc.status, {"error": str(exc)})
        except PortalScraperError as exc:
            self._send(exc.status, {"error": str(exc), "code": exc.code})
        except FieldError as exc:
            self._send(400, {"error": str(exc), "field": exc.field})
        except (ValueError, TypeError, RecursionError) as exc:
            self._send(400, {"error": str(exc)})


class _Server(HTTPServer):
    def service_actions(self):
        self.RequestHandlerClass.portal_flow.expire_reviews()


def make_server(service: UniTrackService, host: str = "127.0.0.1",
                port: int = 8765,
                static_dir: str | Path | None = None,
                auth: AuthService | None = None,
                portal_flow: PortalScraperFlow | None = None,
                demo: bool = False) -> HTTPServer:
    handler = type("BoundHandler", (_Handler,), {
        "service": service,
        "demo": demo,
        "auth": auth or AuthService(service.storage, clock=service.clock),
        # One flow per server so pending reviews survive between the
        # scrape and confirm calls (in memory only, short-lived).
        "portal_flow": portal_flow or PortalScraperFlow(
            service,
            AdapterRegistry(service.storage, clock=service.clock),
            clock=service.clock, min_interval_seconds=10.0),
        "static_dir": Path(static_dir) if static_dir else None,
    })
    # Single-threaded on purpose: one SQLite connection, requests
    # queue instead of racing it.  Plenty for a local/LAN student app.
    return _Server((host, port), handler)


def _default_frontend_dir() -> Optional[Path]:
    candidate = Path(__file__).resolve().parents[3] / "frontend"
    return candidate if (candidate / "index.html").is_file() else None


def serve(db_path: str = "unitrack.db", host: str = "127.0.0.1",
          port: int = 8765, static_dir: str | Path | None = None,
          seed: bool = False) -> None:
    service = UniTrackService(db_path)
    auth = AuthService(service.storage, clock=service.clock)
    if auth.ensure_admin_from_env():
        print("Admin account created from UNITRACK_ADMIN_EMAIL "
              "(password change required on first login)")
    if seed:
        accounts = auth.ensure_demo_accounts()
        result = seed_demo(service, accounts["user_id"])
        if result["seeded"]:
            print(f"Seeded demo data: {result['subjects']} subjects, "
                  f"{result['work_items']} work items")
        print("DEMO MODE (explicit --demo): demo accounts/data seeded. "
              "Never use for a real account.")
        print(f"Demo student: {DEMO_STUDENT_EMAIL} / {DEMO_STUDENT_PASSWORD}")
        print(f"Demo admin: {DEMO_ADMIN_EMAIL} / {DEMO_ADMIN_PASSWORD} (change on first login)")
    frontend = Path(static_dir) if static_dir else _default_frontend_dir()
    server = make_server(service, host, port, static_dir=frontend, auth=auth, demo=seed)
    print(f"UniTrack on http://{host}:{port} (Ctrl+C to stop)")
    if frontend:
        print(f"Serving frontend from {frontend}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.close()
