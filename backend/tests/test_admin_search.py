"""Admin accounts search: query, role/status filters, sort, pagination.

Also covers the security edges: non-admins get 403, LIKE wildcards in
the query match literally (no wildcard enumeration), invalid filter
values are 400, and limit/offset are clamped.
"""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("UNITRACK_PBKDF2_ITERATIONS", "1000")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.auth import AuthError, AuthService  # noqa: E402
from unitrack.http_api import make_server  # noqa: E402
from unitrack.models import Subject, ValidationError  # noqa: E402
from unitrack.service import UniTrackService  # noqa: E402

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class AdminSearchUnitTests(unittest.TestCase):
    def setUp(self):
        self.clock = [NOW]
        self.service = UniTrackService(":memory:", clock=lambda: self.clock[0])
        self.auth = AuthService(self.service.storage,
                                clock=lambda: self.clock[0], iterations=1000)
        accounts = self.auth.ensure_demo_accounts()
        self.admin = self.auth.accounts.by_id(accounts["admin_id"])
        self.student = self.auth.accounts.by_id(accounts["user_id"])
        # A few extra students, created at increasing times.
        self.people = {}
        for i, (email, name) in enumerate((
                ("ayesha@example.com", "Ayesha Khan"),
                ("bilal@example.com", "Bilal Ahmed"),
                ("ayesha.two@example.com", "Ayesha Tariq"))):
            self.clock[0] = NOW + timedelta(hours=i + 1)
            self.people[email] = self.auth.signup(email, "Password123", name)
        # Bilal has the most data, Ayesha Khan some, the rest none.
        for n in range(3):
            self.service.add_subject(
                Subject(id=f"b{n}", name=f"Subject {n}"),
                user_id=self.people["bilal@example.com"].id)
        self.service.add_subject(
            Subject(id="a0", name="Subject A"),
            user_id=self.people["ayesha@example.com"].id)
        # One disabled account.
        self.auth.admin_set_status(
            self.admin, self.people["ayesha.two@example.com"].id, "disabled")

    def tearDown(self):
        self.service.close()

    def emails(self, result):
        return [u["email"] for u in result["users"]]

    def test_search_by_email_and_name_case_insensitive(self):
        by_email = self.auth.admin_search_users(self.admin, query="BILAL@")
        self.assertEqual(self.emails(by_email), ["bilal@example.com"])
        by_name = self.auth.admin_search_users(self.admin, query="ayesha")
        self.assertEqual(set(self.emails(by_name)),
                         {"ayesha@example.com", "ayesha.two@example.com"})
        self.assertEqual(by_name["total"], 2)
        none = self.auth.admin_search_users(self.admin, query="nobody-xyz")
        self.assertEqual((none["users"], none["total"]), ([], 0))

    def test_role_and_status_filters(self):
        admins = self.auth.admin_search_users(self.admin, role="admin")
        self.assertEqual(self.emails(admins), ["admin@unitrack.local"])
        disabled = self.auth.admin_search_users(self.admin, status="disabled")
        self.assertEqual(self.emails(disabled), ["ayesha.two@example.com"])
        combo = self.auth.admin_search_users(
            self.admin, query="ayesha", status="active")
        self.assertEqual(self.emails(combo), ["ayesha@example.com"])

    def test_sort_newest_email_name_and_data(self):
        newest = self.auth.admin_search_users(self.admin, sort="newest")
        self.assertEqual(self.emails(newest)[0], "ayesha.two@example.com")
        by_email = self.auth.admin_search_users(self.admin, sort="email")
        self.assertEqual(self.emails(by_email),
                         sorted(self.emails(by_email)))
        by_data = self.auth.admin_search_users(self.admin, sort="data")
        self.assertEqual(self.emails(by_data)[:2],
                         ["bilal@example.com", "ayesha@example.com"])
        self.assertEqual(by_data["users"][0]["data"]["subjects"], 3)

    def test_pagination_and_clamping(self):
        page1 = self.auth.admin_search_users(self.admin, limit=2, offset=0)
        page2 = self.auth.admin_search_users(self.admin, limit=2, offset=2)
        self.assertEqual(page1["total"], 5)
        self.assertEqual(len(page1["users"]), 2)
        self.assertFalse(set(self.emails(page1)) & set(self.emails(page2)))
        clamped = self.auth.admin_search_users(
            self.admin, limit=10000, offset=-5)
        self.assertEqual((clamped["limit"], clamped["offset"]), (100, 0))

    def test_invalid_filters_rejected_and_non_admin_blocked(self):
        for kwargs in ({"role": "superuser"}, {"status": "banned"},
                       {"sort": "password_hash"}):
            with self.assertRaises(ValidationError):
                self.auth.admin_search_users(self.admin, **kwargs)
        with self.assertRaises(AuthError):
            self.auth.admin_search_users(self.student, query="ayesha")

    def test_like_wildcards_match_literally(self):
        # '%' must not enumerate every account.
        result = self.auth.admin_search_users(self.admin, query="%")
        self.assertEqual(result["total"], 0)
        result = self.auth.admin_search_users(self.admin, query="_dmin")
        self.assertEqual(result["total"], 0)


class AdminSearchHttpTests(unittest.TestCase):
    def setUp(self):
        self.service = UniTrackService(":memory:")
        self.auth = AuthService(self.service.storage, iterations=1000)
        self.auth.ensure_demo_accounts()
        self.server = make_server(self.service, port=0, static_dir=FRONTEND,
                                  auth=self.auth)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.service.close()

    def call(self, method, path, payload=None, token=""):
        data = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(self.base + path, data=data,
                                     method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def admin_token(self):
        status, payload = self.call(
            "POST", "/auth/login",
            {"email": "admin@unitrack.local", "password": "ChangeMe123!"})
        self.assertEqual(status, 200, payload)
        token = payload["token"]
        status, _ = self.call(
            "POST", "/auth/change-password",
            {"current_password": "ChangeMe123!",
             "new_password": "NewAdminPass123"}, token=token)
        self.assertEqual(status, 200)
        return token

    def test_http_search_params_and_pagination_shape(self):
        token = self.admin_token()
        self.call("POST", "/auth/signup",
                  {"email": "zoya@example.com", "password": "Password123",
                   "display_name": "Zoya"})
        status, payload = self.call(
            "GET", "/admin/users?q=zoya&role=user&status=active"
                   "&sort=email&limit=10&offset=0", token=token)
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["users"][0]["email"], "zoya@example.com")
        self.assertEqual((payload["limit"], payload["offset"]), (10, 0))

    def test_http_search_requires_admin_and_valid_params(self):
        token = self.admin_token()
        status, student = self.call(
            "POST", "/auth/login",
            {"email": "student@unitrack.local", "password": "Student123!"})
        self.assertEqual(status, 200, student)
        status, _ = self.call("GET", "/admin/users?q=a",
                              token=student["token"])
        self.assertEqual(status, 403)
        status, _ = self.call("GET", "/admin/users?q=a")
        self.assertEqual(status, 401)
        for path in ("/admin/users?role=root", "/admin/users?sort=x",
                     "/admin/users?limit=abc", "/admin/users?offset=1.5"):
            status, _ = self.call("GET", path, token=token)
            self.assertEqual(status, 400, path)


if __name__ == "__main__":
    unittest.main()
