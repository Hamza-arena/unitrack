"""First-run contract: own email, empty account, portal connect.

No demo account/data may appear unless demo mode is explicitly chosen.
"""
import inspect
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.auth import AuthService  # noqa: E402
from unitrack.http_api import make_server, serve  # noqa: E402
from unitrack.portal_scraper import PortalScraperFlow  # noqa: E402
from unitrack.registry import AdapterRegistry  # noqa: E402
from unitrack.service import UniTrackService  # noqa: E402
from test_portal_scraper import FAKE_CREDENTIAL, NOW, PORTAL, FakePortal  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = (ROOT / "frontend" / "app.js").read_text()


class FirstRunFrontendTests(unittest.TestCase):
    def test_signup_first_and_portal_next(self):
        self.assertIn("let view='signup'", APP)
        self.assertIn("Create your account", APP)
        self.assertIn("Create account & connect portal", APP)
        self.assertIn("view=(isSignup||(!courses.length&&!tasks.length))?'portal':'overview'", APP)
        self.assertIn("Skip for now — open empty dashboard", APP)
        self.assertIn("Connect University Portal", APP)

    def test_no_demo_identity_or_sample_data_in_frontend(self):
        for banned in ("student@unitrack.local", "admin@unitrack.local",
                       "Hamza Khan", "BS Computer Science",
                       "Database Systems', code:'CS 301'",
                       "ER Diagram Design','Assignment',soon",
                       "Study activity", "Demo data"):
            self.assertNotIn(banned, APP)
        self.assertIn("let courses = [];", APP)
        self.assertIn("let tasks = [];", APP)
        self.assertIn("const events = [];", APP)

    def test_serve_defaults_to_no_seed(self):
        self.assertIs(inspect.signature(serve).parameters["seed"].default,
                      False)
        run = (ROOT / "run.py").read_text()
        self.assertIn("seed=demo", run)
        self.assertIn('"--demo" in sys.argv', run)


class FirstRunApiTests(unittest.TestCase):
    def setUp(self):
        self.service = UniTrackService(":memory:", clock=lambda: NOW)
        registry = AdapterRegistry(self.service.storage, clock=lambda: NOW)
        flow = PortalScraperFlow(
            self.service, registry, transport=FakePortal(),
            clock=lambda: NOW, sleeper=lambda _s: None, delay_seconds=0,
            min_interval_seconds=0)
        self.server = make_server(
            self.service, port=0, static_dir=ROOT / "frontend",
            portal_flow=flow)
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.service.close()

    def call(self, method, path, payload=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_fresh_signup_empty_then_fake_portal_import(self):
        # Demo login must not exist on a fresh database.
        status, _ = self.call("POST", "/auth/login", {
            "email": "student@unitrack.local", "password": "Student123!"})
        self.assertEqual(status, 401)

        status, auth = self.call("POST", "/auth/signup", {
            "email": "hamza.own@example.com",
            "password": "MyOwnPassword123",
            "display_name": "Hamza Abubaker"})
        self.assertEqual(status, 201, auth)
        token = auth["token"]
        self.assertEqual(auth["user"]["email"], "hamza.own@example.com")

        _, subjects = self.call("GET", "/subjects", token=token)
        _, assignments = self.call("GET", "/assignments", token=token)
        _, dashboard = self.call("GET", "/dashboard", token=token)
        self.assertEqual(subjects["subjects"], [])
        self.assertEqual(assignments["items"], [])
        self.assertEqual(dashboard["counts"],
                         {"pending": 0, "submitted": 0, "missed": 0})
        self.assertEqual(dashboard["attendance"], [])

        status, payload = self.call("POST", "/portal/scrape", {
            "uni_id": "fake-uni", "portal_url": PORTAL,
            "username": "student1", "password": FAKE_CREDENTIAL},
            token=token)
        self.assertEqual(status, 200, payload)
        review = payload["review"]
        self.assertEqual(review["counts"],
                         {"subjects": 3, "work_items": 4, "attendance": 3})

        status, imported = self.call("POST", "/portal/scrape/confirm", {
            "review_id": review["review_id"],
            "acknowledge_extracted": True}, token=token)
        self.assertEqual(status, 200, imported)

        _, subjects = self.call("GET", "/subjects", token=token)
        _, dashboard = self.call("GET", "/dashboard", token=token)
        self.assertEqual(len(subjects["subjects"]), 3)
        self.assertEqual(dashboard["counts"]["pending"], 3)
        names = {s["name"] for s in subjects["subjects"]}
        self.assertNotIn("Database Systems", names)
        self.assertNotIn("Operating Systems", names)

    def test_admin_bootstrap_requires_operator_env(self):
        auth = AuthService(self.service.storage, clock=lambda: NOW,
                           iterations=1_000)
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(auth.ensure_admin_from_env())
        with patch.dict(os.environ,
                        {"UNITRACK_ADMIN_EMAIL": "owner@example.com"},
                        clear=True):
            with self.assertRaises(Exception):
                auth.ensure_admin_from_env()
        with patch.dict(os.environ, {
                "UNITRACK_ADMIN_EMAIL": "owner@example.com",
                "UNITRACK_ADMIN_PASSWORD": "OwnerPassword123"}, clear=True):
            self.assertTrue(auth.ensure_admin_from_env())
            self.assertFalse(auth.ensure_admin_from_env())


if __name__ == "__main__":
    unittest.main()
