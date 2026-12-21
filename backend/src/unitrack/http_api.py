"""Optional stdlib HTTP JSON API (local development only, no auth).

Flutter can later talk to a hosted version of this contract, or embed the
same rules natively.  Do not expose this server publicly as-is: it has no
authentication because UniTrack v1 is a personal, single-user backend.

The same server can also serve the UniTrack frontend (``frontend/`` in the
fullstack package) same-origin, so the browser app can call the JSON API
with plain relative ``fetch`` URLs and no CORS is needed.
"""
from __future__ import annotations

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

from .adapters import SampleAdapter
from .models import AttendanceRecord, Subject, UserSettings, ValidationError, WorkItem
from .seed import seed_demo
from .service import UniTrackService

_API_PREFIXES = (
    "/health", "/dashboard", "/assignments", "/attendance", "/subjects",
    "/settings", "/notifications", "/work-items", "/sync", "/seed",
)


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
    }


class _Handler(BaseHTTPRequestHandler):
    service: UniTrackService  # injected by make_server
    static_dir: Optional[Path] = None  # injected by make_server

    def log_message(self, *args: object) -> None:  # keep test output clean
        pass

    def _send(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as exc:
            raise ValidationError("request body must be JSON") from exc
        if not isinstance(data, dict):
            raise ValidationError("request body must be a JSON object")
        return data

    def _send_static(self, url_path: str) -> bool:
        """Serve one file from static_dir; False if not available.

        Only regular files inside static_dir are served (path traversal
        and directory listing are refused), so the frontend's
        index.html/app.js/style.css/art.js/assets/* load same-origin.
        """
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
        self.end_headers()
        self.wfile.write(body)
        return True

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path == "/health":
                self._send(200, {"ok": True, "service": "unitrack-backend"})
            elif parsed.path == "/dashboard":
                self._send(200, self.service.dashboard())
            elif parsed.path == "/assignments":
                include = query.get("include_submitted", ["true"])[0].lower() != "false"
                self._send(200, {"items": self.service.assignments(include_submitted=include)})
            elif parsed.path == "/attendance":
                self._send(200, {"subjects": self.service.attendance_report()})
            elif parsed.path == "/subjects":
                self._send(200, {"subjects": [_subject_dict(s) for s in self.service.list_subjects()]})
            elif parsed.path == "/notifications/due":
                mark = query.get("mark_sent", ["false"])[0].lower() == "true"
                notes = self.service.due_notifications(mark_sent=mark)
                self._send(200, {"notifications": [n.to_dict() for n in notes]})
            elif parsed.path == "/settings":
                self._send(200, _settings_dict(self.service.get_settings()))
            elif not parsed.path.startswith(_API_PREFIXES) and self._send_static(parsed.path):
                pass  # frontend file served same-origin
            else:
                self._send(404, {"error": "not found"})
        except ValidationError as exc:
            self._send(400, {"error": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            data = self._body()
            if parsed.path == "/subjects":
                subject = self.service.add_subject(Subject(**data))
                self._send(201, _subject_dict(subject))
            elif parsed.path == "/work-items":
                item = self.service.add_work_item(WorkItem(**data))
                self._send(201, {"id": item.id, "title": item.title})
            elif parsed.path.startswith("/work-items/") and parsed.path.endswith("/status"):
                item_id = unquote(parsed.path[len("/work-items/"):-len("/status")])
                if not item_id or "/" in item_id:
                    self._send(404, {"error": "not found"})
                    return
                view = self.service.set_work_item_status(item_id, data.get("status", ""))
                self._send(200, view)
            elif parsed.path == "/attendance":
                record = self.service.set_attendance(AttendanceRecord(**data))
                self._send(201, {"subject_id": record.subject_id,
                                 "total_classes": record.total_classes,
                                 "present_classes": record.present_classes,
                                 "absent_classes": record.absent_classes})
            elif parsed.path == "/settings":
                # Partial update: merge over current settings so posting
                # only the attendance threshold cannot reset reminders.
                merged = _settings_dict(self.service.get_settings())
                unknown = set(data) - set(merged)
                if unknown:
                    raise ValidationError(
                        f"unknown settings field(s): {', '.join(sorted(unknown))}")
                merged.update(data)
                merged["reminder_offsets_seconds"] = tuple(
                    merged["reminder_offsets_seconds"])
                settings = self.service.update_settings(UserSettings(**merged))
                self._send(200, _settings_dict(settings))
            elif parsed.path == "/seed/demo":
                self._send(200, seed_demo(self.service))
            elif parsed.path == "/sync/sample":
                result = self.service.sync(SampleAdapter(base_time=self.service.now()))
                self._send(200, result.to_dict())
            else:
                self._send(404, {"error": "not found"})
        except (ValidationError, TypeError) as exc:
            self._send(400, {"error": str(exc)})


def make_server(service: UniTrackService, host: str = "127.0.0.1",
                port: int = 8765,
                static_dir: str | Path | None = None) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (_Handler,), {
        "service": service,
        "static_dir": Path(static_dir) if static_dir else None,
    })
    return ThreadingHTTPServer((host, port), handler)


def _default_frontend_dir() -> Optional[Path]:
    """frontend/ next to backend/ in the fullstack package layout."""
    candidate = Path(__file__).resolve().parents[3] / "frontend"
    return candidate if (candidate / "index.html").is_file() else None


def serve(db_path: str = "unitrack.db", host: str = "127.0.0.1", port: int = 8765,
          static_dir: str | Path | None = None, seed: bool = True) -> None:
    service = UniTrackService(db_path)
    if seed:
        result = seed_demo(service)  # no-op unless the database is empty
        if result["seeded"]:
            print(f"Seeded demo data: {result['subjects']} subjects, "
                  f"{result['work_items']} work items")
    frontend = Path(static_dir) if static_dir else _default_frontend_dir()
    server = make_server(service, host, port, static_dir=frontend)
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
