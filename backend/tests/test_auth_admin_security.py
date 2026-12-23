"""Auth/admin/security adversarial tests (attacker round).

Covers: password hashing, generic login errors, brute-force lockout,
token expiry/revoke/fixation, IDOR between users, SQL injection strings,
XSS payloads staying data, admin privilege escalation via signup,
disabled-account blocking, must-change-password gate, admin self/last
admin protection, audit log, and per-user data isolation.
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

from unitrack.auth import AuthError, AuthService, hash_password, verify_password  # noqa: E402
from unitrack.http_api import make_server  # noqa: E402
from unitrack.seed import seed_demo  # noqa: E402
from unitrack.service import UniTrackService  # noqa: E402

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class AuthUnitTests(unittest.TestCase):
    def setUp(self):
        self.clock = [NOW]
        self.service = UniTrackService(":memory:", clock=lambda: self.clock[0])
        self.auth = AuthService(self.service.storage,
                                clock=lambda: self.clock[0], iterations=1000)

    def tearDown(self):
        self.service.close()

    def test_password_hashing_salted_and_verifiable(self):
        h1, h2 = hash_password("Password123", iterations=1000), \
            hash_password("Password123", iterations=1000)
        self.assertNotEqual(h1, h2)  # random salt
        self.assertNotIn("Password123", h1)
        self.assertTrue(verify_password("Password123", h1))
        self.assertFalse(verify_password("Password124", h1))
        self.assertFalse(verify_password("Password123", "garbage"))

    def test_signup_cannot_mint_admin_and_email_unique(self):
        user = self.auth.signup("A@Example.com", "Password123", "A")
        self.assertEqual(user.role, "user")
        self.assertEqual(user.email, "a@example.com")
        with self.assertRaises(AuthError):
            self.auth.signup("a@example.com", "Password123", "Again")
        with self.assertRaises(Exception):
            self.auth.signup("not-an-email", "Password123")
        with self.assertRaises(Exception):
            self.auth.signup("b@example.com", "short")

    def test_generic_login_error_and_lockout(self):
        self.auth.signup("a@example.com", "Password123", "A")
        for email in ("a@example.com", "ghost@example.com"):
            with self.assertRaises(AuthError) as ctx:
                self.auth.login(email, "WrongPass123", "1.2.3.4")
            self.assertEqual(str(ctx.exception),
                             "email or password is incorrect")
        for _ in range(4):
            with self.assertRaises(AuthError):
                self.auth.login("a@example.com", "WrongPass123", "1.2.3.4")
        # 5 failures total for this email+IP: now even the right password
        # is refused during the cooling-off window.
        with self.assertRaises(AuthError) as ctx:
            self.auth.login("a@example.com", "Password123", "1.2.3.4")
        self.assertEqual(ctx.exception.status, 429)
        # A different IP is not locked out; after the window, login works.
        user, token, _ = self.auth.login("a@example.com", "Password123", "5.6.7.8")
        self.assertEqual(self.auth.authenticate(token).id, user.id)
        self.clock[0] += timedelta(minutes=16)
        self.auth.login("a@example.com", "Password123", "1.2.3.4")

    def test_token_expiry_revoke_and_fixation(self):
        self.auth.signup("a@example.com", "Password123", "A")
        _, token1, _ = self.auth.login("a@example.com", "Password123")
        _, token2, _ = self.auth.login("a@example.com", "Password123")
        self.assertNotEqual(token1, token2)  # fresh token every login
        # Only the hash is stored.
        rows = self.service.storage._conn.execute(
            "SELECT token_hash FROM sessions").fetchall()
        self.assertNotIn(token1, [r[0] for r in rows])
        self.auth.logout(token1)
        with self.assertRaises(AuthError):
            self.auth.authenticate(token1)
        self.clock[0] += timedelta(days=31)
        with self.assertRaises(AuthError):
            self.auth.authenticate(token2)  # expired
        with self.assertRaises(AuthError):
            self.auth.authenticate("attacker-chosen-token")

    def test_disabled_account_blocked_and_sessions_revoked(self):
        accounts = self.auth.ensure_demo_accounts()
        admin = self.auth.accounts.by_id(accounts["admin_id"])
        user = self.auth.signup("a@example.com", "Password123", "A")
        _, token, _ = self.auth.login("a@example.com", "Password123")
        self.auth.admin_set_status(admin, user.id, "disabled")
        with self.assertRaises(AuthError):
            self.auth.authenticate(token)
        with self.assertRaises(AuthError) as ctx:
            self.auth.login("a@example.com", "Password123")
        self.assertEqual(ctx.exception.status, 403)
        self.auth.admin_set_status(admin, user.id, "active")
        self.auth.login("a@example.com", "Password123")

    def test_admin_guards_self_and_last_admin(self):
        accounts = self.auth.ensure_demo_accounts()
        admin = self.auth.accounts.by_id(accounts["admin_id"])
        with self.assertRaises(AuthError):
            self.auth.admin_set_status(admin, admin.id, "disabled")
        plain = self.auth.signup("a@example.com", "Password123", "A")
        with self.assertRaises(AuthError):
            self.auth.admin_list_users(plain)
        with self.assertRaises(AuthError):
            self.auth.admin_set_status(plain, admin.id, "disabled")

    def test_change_password_revokes_other_sessions(self):
        user = self.auth.signup("a@example.com", "Password123", "A")
        _, keep, _ = self.auth.login("a@example.com", "Password123")
        _, other, _ = self.auth.login("a@example.com", "Password123")
        self.auth.change_password(user, "Password123", "NewPassword456",
                                  keep_token=keep)
        self.assertEqual(self.auth.authenticate(keep).id, user.id)
        with self.assertRaises(AuthError):
            self.auth.authenticate(other)
        with self.assertRaises(AuthError):
            self.auth.login("a@example.com", "Password123")
        self.auth.login("a@example.com", "NewPassword456")


class HttpSecurityTests(unittest.TestCase):
    def setUp(self):
        self.service = UniTrackService(":memory:")
        self.auth = AuthService(self.service.storage, iterations=1000)
        self.accounts = self.auth.ensure_demo_accounts()
        seed_demo(self.service, self.accounts["user_id"])
        self.server = make_server(self.service, port=0, static_dir=FRONTEND,
                                  auth=self.auth, demo=True)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.service.close()

    def call(self, method, path, payload=None, token=None, headers=None):
        data = json.dumps(payload).encode() if payload is not None else None
        hdrs = {"Content-Type": "application/json"}
        if token:
            hdrs["Authorization"] = "Bearer " + token
        hdrs.update(headers or {})
        req = urllib.request.Request(self.base + path, data=data,
                                     method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                body = response.read()
                try:
                    return response.status, json.loads(body), response.headers
                except json.JSONDecodeError:
                    return response.status, body.decode(), response.headers
        except urllib.error.HTTPError as exc:
            body = exc.read()
            try:
                return exc.code, json.loads(body), exc.headers
            except json.JSONDecodeError:
                return exc.code, body.decode(), exc.headers

    def signup(self, email, name="User", **extra):
        status, payload, _ = self.call(
            "POST", "/auth/signup",
            {"email": email, "password": "Password123",
             "display_name": name, **extra})
        self.assertEqual(status, 201, payload)
        return payload

    def test_unauthenticated_data_blocked_static_public(self):
        for path in ("/dashboard", "/subjects", "/assignments",
                     "/attendance", "/settings", "/admin/users"):
            status, _, _ = self.call("GET", path)
            self.assertEqual(status, 401, path)
        status, _, headers = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("UniTrack", _)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("frame-ancestors 'none'",
                      headers.get("Content-Security-Policy", ""))

    def test_idor_users_cannot_see_or_touch_each_others_data(self):
        alice = self.signup("alice@example.com", "Alice")
        bob = self.signup("bob@example.com", "Bob")
        status, _, _ = self.call(
            "POST", "/seed/demo", {}, token=alice["token"])
        self.assertEqual(status, 200)
        _, bob_subjects, _ = self.call("GET", "/subjects", token=bob["token"])
        self.assertEqual(bob_subjects["subjects"], [])
        # Bob tries to flip Alice's seeded task: not found in his scope.
        status, _, _ = self.call(
            "POST", "/work-items/seed-task-0/status",
            {"status": "submitted"}, token=bob["token"])
        self.assertEqual(status, 400)
        _, alice_items, _ = self.call(
            "GET", "/assignments", token=alice["token"])
        task0 = [i for i in alice_items["items"]
                 if i["id"] == "seed-task-0"][0]
        self.assertEqual(task0["status"], "pending")
        # Same ids for Bob are his own rows, not Alice's.
        self.call("POST", "/seed/demo", {}, token=bob["token"])
        _, bob_items, _ = self.call("GET", "/assignments", token=bob["token"])
        self.assertEqual(len(bob_items["items"]), 9)
        self.assertEqual(len(alice_items["items"]), 9)

    def test_signup_role_escalation_ignored(self):
        payload = self.signup("mallory@example.com", "Mallory",
                              role="admin", status="active",
                              must_change_password=False)
        self.assertEqual(payload["user"]["role"], "user")
        status, _, _ = self.call("GET", "/admin/users",
                                 token=payload["token"])
        self.assertEqual(status, 403)

    def test_sql_injection_and_xss_payloads_are_data(self):
        payload = self.signup("eve@example.com",
                              "<script>alert(1)</script>")
        token = payload["token"]
        status, _, _ = self.call(
            "POST", "/subjects",
            {"code": "x'; DROP TABLE users;--",
             "name": "<img src=x onerror=alert(1)>"}, token=token)
        self.assertEqual(status, 201)
        status, subjects, _ = self.call("GET", "/subjects", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(subjects["subjects"][0]["name"],
                         "<img src=x onerror=alert(1)>")  # stored as data;
        self.assertEqual(subjects["subjects"][0]["code"], "x'; DROP TABLE users;--")
        # frontend esc() renders it as text (checked in app.js source).
        app_js = (FRONTEND / "app.js").read_text(encoding="utf-8")
        self.assertIn("esc(u.display_name)", app_js)
        self.assertIn("esc(t.title)", app_js)
        # Login injection does not authenticate.
        status, _, _ = self.call(
            "POST", "/auth/login",
            {"email": "eve@example.com' OR '1'='1",
             "password": "whatever123"})
        self.assertIn(status, (400, 401))
        # Users table still exists.
        self.assertIsNotNone(self.auth.accounts.by_email_norm("eve@example.com"))

    def test_admin_flow_disable_enable_audit_and_must_change(self):
        # Demo admin must change password before anything else.
        status, admin_login, _ = self.call(
            "POST", "/auth/login",
            {"email": "admin@unitrack.local", "password": "ChangeMe123!"})
        self.assertEqual(status, 200)
        self.assertTrue(admin_login["user"]["must_change_password"])
        admin_token = admin_login["token"]
        status, _, _ = self.call("GET", "/admin/users", token=admin_token)
        self.assertEqual(status, 403)  # gated until password change
        status, changed, _ = self.call(
            "POST", "/auth/change-password",
            {"current_password": "ChangeMe123!",
             "new_password": "AdminNewPass123"}, token=admin_token)
        self.assertEqual(status, 200)
        self.assertFalse(changed["user"]["must_change_password"])

        victim = self.signup("victim@example.com", "Victim")
        status, users, _ = self.call("GET", "/admin/users", token=admin_token)
        self.assertEqual(status, 200)
        emails = {u["email"] for u in users["users"]}
        self.assertIn("victim@example.com", emails)
        self.assertIn("student@unitrack.local", emails)
        for row in users["users"]:
            self.assertNotIn("password_hash", row)

        status, data, _ = self.call(
            "GET", f"/admin/users/{victim['user']['id']}/data",
            token=admin_token)
        self.assertEqual(status, 200)
        self.assertEqual(data["counts"]["subjects"], 0)

        status, _, _ = self.call(
            "POST", f"/admin/users/{victim['user']['id']}/disable", {},
            token=admin_token)
        self.assertEqual(status, 200)
        status, _, _ = self.call("GET", "/dashboard", token=victim["token"])
        self.assertIn(status, (401, 403))  # session revoked on disable
        status, _, _ = self.call(
            "POST", "/auth/login",
            {"email": "victim@example.com", "password": "Password123"})
        self.assertEqual(status, 403)

        status, _, _ = self.call(
            "POST", f"/admin/users/{victim['user']['id']}/enable", {},
            token=admin_token)
        self.assertEqual(status, 200)
        status, _, _ = self.call(
            "POST", "/auth/login",
            {"email": "victim@example.com", "password": "Password123"})
        self.assertEqual(status, 200)

        status, audit, _ = self.call("GET", "/admin/audit", token=admin_token)
        events = {a["event"] for a in audit["audit"]}
        self.assertIn("admin.user_disabled", events)
        self.assertIn("admin.user_active", events)
        self.assertIn("auth.login", events)
        blob = json.dumps(audit)
        self.assertNotIn("Password123", blob)
        self.assertNotIn(admin_token, blob)

    def test_logout_revokes_and_query_token_not_accepted(self):
        payload = self.signup("sam@example.com", "Sam")
        token = payload["token"]
        status, _, _ = self.call("GET", f"/dashboard?token={token}")
        self.assertEqual(status, 401)
        status, _, _ = self.call("POST", "/auth/logout", {}, token=token)
        self.assertEqual(status, 200)
        status, _, _ = self.call("GET", "/dashboard", token=token)
        self.assertEqual(status, 401)

    def test_parallel_frontend_calls_do_not_race_sqlite(self):
        # Attacker find: loadFromBackend fires 4 calls at once; the shared
        # SQLite connection used to throw InterfaceError under threads.
        import concurrent.futures
        payload = self.signup("para@example.com", "Para")
        self.call("POST", "/seed/demo", {}, token=payload["token"])
        paths = ["/subjects", "/attendance", "/assignments", "/settings"] * 3
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(
                lambda path: self.call("GET", path, token=payload["token"])[0],
                paths))
        self.assertEqual(results, [200] * len(paths))

    def test_demo_student_sees_seeded_portal(self):
        status, login, _ = self.call(
            "POST", "/auth/login",
            {"email": "student@unitrack.local", "password": "Student123!"})
        self.assertEqual(status, 200)
        status, dashboard, _ = self.call(
            "GET", "/dashboard", token=login["token"])
        self.assertEqual(status, 200)
        self.assertEqual(dashboard["counts"],
                         {"pending": 5, "submitted": 3, "missed": 1})


if __name__ == "__main__":
    unittest.main()
