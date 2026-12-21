"""Fullstack connection tests: static frontend, seed, status, settings merge."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.http_api import make_server  # noqa: E402
from unitrack.seed import seed_demo  # noqa: E402
from unitrack.service import UniTrackService  # noqa: E402

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


class FullstackApiTests(unittest.TestCase):
    def setUp(self):
        self.service = UniTrackService(":memory:")
        self.server = make_server(self.service, port=0, static_dir=FRONTEND, demo=True)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.token = None
        status, auth = self.call("POST", "/auth/signup",
                                 {"email": "hamza@example.com",
                                  "password": "Password123",
                                  "display_name": "Hamza"})
        assert status == 201, auth
        self.token = auth["token"]
        self.user_id = auth["user"]["id"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.service.close()

    def call(self, method, path, payload=None, token=None):
        data = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json"}
        use = token if token is not None else getattr(self, "token", None)
        if use:
            headers["Authorization"] = "Bearer " + use
        req = urllib.request.Request(
            self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                body = response.read()
                try:
                    return response.status, json.loads(body)
                except json.JSONDecodeError:
                    return response.status, body.decode()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            try:
                return exc.code, json.loads(body)
            except json.JSONDecodeError:
                return exc.code, body.decode()

    def test_seed_demo_once_then_noop(self):
        self.assertIs(self.call("GET", "/health")[1]["demo"], True)
        status, result = self.call("POST", "/seed/demo", {})
        self.assertEqual(status, 200)
        self.assertTrue(result["seeded"])
        self.assertEqual(result["subjects"], 5)
        self.assertEqual(result["work_items"], 9)

        _, subjects = self.call("GET", "/subjects")
        names = {s["name"] for s in subjects["subjects"]}
        self.assertIn("Database Systems", names)
        self.assertIn("Operating Systems", names)

        _, attendance = self.call("GET", "/attendance")
        by_name = {r["subject_name"]: r for r in attendance["subjects"]}
        self.assertEqual(by_name["Database Systems"]["present_classes"], 18)
        self.assertEqual(by_name["Database Systems"]["can_miss"], 4)
        self.assertEqual(by_name["Operating Systems"]["state"], "short")
        self.assertEqual(by_name["Operating Systems"]["classes_needed"], 4)

        _, assignments = self.call("GET", "/assignments")
        self.assertEqual(len(assignments["items"]), 9)
        statuses = {i["title"]: i["status"] for i in assignments["items"]}
        self.assertEqual(statuses["Series & Sequences"], "missed")
        self.assertEqual(statuses["Linked Lists"], "submitted")
        self.assertEqual(statuses["ER Diagram Design"], "pending")

        # Second seed must not duplicate or overwrite.
        _, again = self.call("POST", "/seed/demo", {})
        self.assertFalse(again["seeded"])
        _, assignments = self.call("GET", "/assignments")
        self.assertEqual(len(assignments["items"]), 9)

    def test_work_item_status_roundtrip_and_validation(self):
        seed_demo(self.service, self.user_id)
        status, view = self.call(
            "POST", "/work-items/seed-task-0/status", {"status": "submitted"})
        self.assertEqual(status, 200)
        self.assertEqual(view["status"], "submitted")

        status, view = self.call(
            "POST", "/work-items/seed-task-0/status", {"status": "pending"})
        self.assertEqual(status, 200)
        self.assertEqual(view["status"], "pending")

        status, _ = self.call(
            "POST", "/work-items/seed-task-0/status", {"status": "missed"})
        self.assertEqual(status, 400)
        status, _ = self.call(
            "POST", "/work-items/nope/status", {"status": "submitted"})
        self.assertEqual(status, 400)
        status, _ = self.call(
            "POST", "/work-items/seed-task-0/status", {"status": "bogus"})
        self.assertEqual(status, 400)

    def test_settings_partial_update_keeps_other_fields(self):
        _, before = self.call("GET", "/settings")
        self.assertEqual(before["reminder_offsets_seconds"], [86400, 10800])
        self.assertTrue(before["attendance_warnings_enabled"])

        status, after = self.call("POST", "/settings", {"attendance_threshold": 0.8})
        self.assertEqual(status, 200)
        self.assertEqual(after["attendance_threshold"], 0.8)
        self.assertEqual(after["reminder_offsets_seconds"], [86400, 10800])
        self.assertEqual(after["timezone_name"], before["timezone_name"])

        status, after = self.call(
            "POST", "/settings", {"reminder_offsets_seconds": [10800]})
        self.assertEqual(status, 200)
        self.assertEqual(after["attendance_threshold"], 0.8)
        self.assertEqual(after["reminder_offsets_seconds"], [10800])

        status, _ = self.call("POST", "/settings", {"nonsense": 1})
        self.assertEqual(status, 400)

    def test_static_frontend_same_origin(self):
        status, index = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("UniTrack", index)
        for asset in ("/index.html", "/app.js", "/style.css", "/art.js"):
            status, _ = self.call("GET", asset)
            self.assertEqual(status, 200, asset)
        # API still wins over static; unknown paths 404 as JSON.
        status, health = self.call("GET", "/health")
        self.assertEqual((status, health["ok"]), (200, True))
        status, _ = self.call("GET", "/does-not-exist.txt")
        self.assertEqual(status, 404)
        status, _ = self.call("GET", "/../backend/pyproject.toml")
        self.assertEqual(status, 404)

    def test_dashboard_counts_after_seed(self):
        seed_demo(self.service, self.user_id)
        _, dashboard = self.call("GET", "/dashboard")
        self.assertEqual(dashboard["counts"],
                         {"pending": 5, "submitted": 3, "missed": 1})
        self.assertEqual(len(dashboard["attendance"]), 5)


if __name__ == "__main__":
    unittest.main()
