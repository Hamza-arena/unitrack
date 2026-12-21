"""Portal scraper flow tests against a fake portal (no real university).

The fake implements the injected transport interface and records every
request, so tests can prove: login form + CSRF handling, same-origin
only, relevant-pages-only crawl, CAPTCHA/OTP stop, generate-once /
reuse-per-university, layout-change stale + regenerate + re-confirm,
review-before-import, and that the portal secret is never stored.
"""
import json
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.generation import DeterministicGenerator
from unitrack.models import ValidationError
from unitrack.http_api import make_server
from unitrack.portal_scraper import (
    CaptchaOtpError,
    PortalLayoutError,
    PortalLoginError,
    PortalRateLimitedError,
    PortalResponse,
    PortalScraperError,
    PortalScraperFlow,
    ReviewError,
)
from unitrack.registry import AdapterRegistry, CampusPortal, PAIRED_PORTALS, portal_key
from unitrack.service import UniTrackService

NOW = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
PORTAL = "https://portal.fake-uni.example/login"
FAKE_CREDENTIAL = "Fake-Portal-Credential-123!"
UNI = "fake-uni"

WORK_ROWS = [
    ("a1", "CS201", "Linked List Lab", "assignment",
     "2026-12-23 23:59", "23/12/2026 23:59", "pending"),
    ("q1", "AI301", "Search Algorithms Quiz", "quiz",
     "2026-12-25 09:00", "25/12/2026 09:00", "pending"),
    ("a2", "MTH101", "Limits Worksheet", "assignment",
     "2026-12-27 23:59", "27/12/2026 23:59", "submitted"),
]
SUBJECT_ROW = ("a3", "CS201", "Trees Lab", "assignment",
               "2026-12-29 23:59", "29/12/2026 23:59", "pending")
ATTENDANCE_ROWS = [
    ("CS201", "Data Structures", 20, 18),
    ("AI301", "Artificial Intelligence", 16, 12),
    ("MTH101", "Calculus", 20, 13),
]


def work_table(rows, layout):
    if layout == "v2":
        head = ("<tr><th>Ref</th><th>Subject Code</th><th>Assignment</th>"
                "<th>Category</th><th>Due Date</th><th>State</th></tr>")
        kind = {"assignment": "Homework", "quiz": "Test"}
        state = {"pending": "Open", "submitted": "Turned in"}
        body = "".join(
            f"<tr><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td>"
            f"<td>{kind[r[3]]}</td><td>{r[5]}</td>"
            f"<td>{state[r[6]]}</td></tr>" for r in rows)
    else:
        deadline_head = ("Submission Window" if layout == "broken"
                         else "Deadline")
        head = (f"<tr><th>ID</th><th>Course</th><th>Task</th><th>Type</th>"
                f"<th>{deadline_head}</th><th>Status</th></tr>")
        state = {"pending": "Not submitted", "submitted": "Done"}
        body = "".join(
            f"<tr><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td>"
            f"<td>{r[3].title()}</td><td>{r[4]}</td>"
            f"<td>{state[r[6]]}</td></tr>" for r in rows)
    return f"<table>{head}{body}</table>"


def attendance_table(layout):
    if layout == "v2":
        head = ("<tr><th>Course Name</th><th>Course Code</th>"
                "<th>Classes Held</th><th>Classes Attended</th></tr>")
        body = "".join(
            f"<tr><td>{name}</td><td>{code}</td><td>{total}</td>"
            f"<td>{present}</td></tr>"
            for code, name, total, present in ATTENDANCE_ROWS)
    else:
        head = ("<tr><th>Course Code</th><th>Course Name</th>"
                "<th>Total</th><th>Present</th></tr>")
        body = "".join(
            f"<tr><td>{code}</td><td>{name}</td><td>{total}</td>"
            f"<td>{present}</td></tr>"
            for code, name, total, present in ATTENDANCE_ROWS)
    return f"<table>{head}{body}</table>"


class FakePortal:
    """In-process fake university portal behind the transport interface."""

    def __init__(self):
        self.layout = "v1"          # v1 | v2 | broken | ambiguous
        self.captcha = False
        self.otp = False
        self.rate_limit = False
        self.expire = False
        self.cross_redirect = False
        self.users = {"student1": FAKE_CREDENTIAL,
                      "student2": FAKE_CREDENTIAL}
        self.requests = []          # (method, host, path)
        self.csrf_ok = None
        self.login_fields = None

    def request(self, method, url, *, data=None, headers=None):
        parts = urllib.parse.urlsplit(url)
        path = parts.path
        self.requests.append((method, parts.hostname, path))
        headers = headers or {}
        authed = "portal_session=abc" in headers.get("Cookie", "")

        def respond(status, body, extra=None, cookies=None):
            return PortalResponse(status=status, url=url,
                                  headers=extra or {}, body=body,
                                  set_cookies=cookies or [])

        if path == "/login" and method == "GET":
            challenge = ('<div class="g-recaptcha"></div>'
                         "<p>Enter the captcha</p>") if self.captcha else ""
            return respond(200, f"""<html><body><h1>Student Portal</h1>
              <form action="/login" method="post">
                <input type="hidden" name="csrf_token" value="csrf-123">
                <input type="hidden" name="next" value="/dashboard">
                <label>Username</label><input name="username" type="text">
                <label>Password</label>
                <input name="password" type="password">
                {challenge}
                <input type="submit" name="login_btn" value="Sign in">
              </form></body></html>""")
        if path == "/login" and method == "POST":
            data = data or {}
            self.csrf_ok = data.get("csrf_token") == "csrf-123"
            self.login_fields = sorted(data)
            if self.users.get(data.get("username", "")) != data.get(
                    "password"):
                return respond(200, """<html><body><p>Invalid credentials</p>
                  <form action="/login" method="post">
                    <input name="username"><input name="password"
                      type="password">
                  </form></body></html>""")
            if self.otp:
                return respond(200, "<html><body><p>Enter the one-time "
                                    "password sent to your phone.</p>"
                                    "</body></html>")
            target = ("https://evil.example/dashboard"
                      if self.cross_redirect else "/dashboard")
            return respond(302, "", {"location": target},
                           ["portal_session=abc; Path=/; HttpOnly"])
        if not authed:
            return respond(302, "", {"location": "/login"})
        if path == "/dashboard":
            return respond(200, """<html><body><h1>Dashboard</h1>
              <a href="/assignments">My Assignments</a>
              <a href="/attendance">Attendance</a>
              <a href="/assignments">Assignments again</a>
              <a href="https://evil.example/assignments">External</a>
              <a href="/logout">Logout</a>
              <a href="/fees">Fees</a>
              <a href="mailto:help@fake-uni.example">Help</a>
              </body></html>""")
        if path == "/assignments":
            if self.expire:
                return respond(200, """<html><body>
                  <form action="/login" method="post">
                    <input name="username"><input name="password"
                      type="password"></form></body></html>""")
            rows = WORK_ROWS
            if self.layout == "ambiguous":
                rows = [r[:4] + (f"0{3 + 2 * i}/04/2026 23:59", r[5], r[6])
                        for i, r in enumerate(WORK_ROWS)]
            return respond(200, "<html><body><h1>Assignments</h1>"
                           + work_table(rows, self.layout)
                           + '<a href="/subject/cs201">CS201 subject tasks</a>'
                           + '<a href="/attendance">Attendance</a>'
                           + "</body></html>")
        if path == "/subject/cs201":
            row = SUBJECT_ROW
            if self.layout == "ambiguous":
                row = row[:4] + ("09/04/2026 23:59", row[5], row[6])
            return respond(200, "<html><body><h1>CS201</h1>"
                           + work_table([row], self.layout)
                           + '<a href="/assignments">All assignments</a>'
                           + "</body></html>")
        if path == "/attendance":
            if self.rate_limit:
                return respond(429, "slow down")
            return respond(200, "<html><body><h1>Attendance</h1>"
                           + attendance_table(self.layout)
                           + "</body></html>")
        return respond(404, "<html><body>not found</body></html>")

    def paths(self):
        return [path for _m, _h, path in self.requests]


class CountingGenerator:
    name = "counting-deterministic"

    def __init__(self):
        self.calls = 0
        self.inner = DeterministicGenerator()

    def propose_config(self, html_pages, *, source,
                       timezone_name="Asia/Karachi"):
        self.calls += 1
        return self.inner.propose_config(
            html_pages, source=source, timezone_name=timezone_name)


def make(fake=None, generator=None, clock=None, **flow_kwargs):
    service = UniTrackService(":memory:", clock=clock or (lambda: NOW))
    registry = AdapterRegistry(service.storage, clock=clock or (lambda: NOW))
    fake = fake or FakePortal()
    flow = PortalScraperFlow(
        service, registry, transport=fake, generator=generator,
        clock=clock or (lambda: NOW), sleeper=lambda _s: None,
        delay_seconds=0, **flow_kwargs)
    return service, registry, fake, flow


def scrape(flow, student="s1", user="u1", username="student1"):
    return flow.start_scrape(student, UNI, PORTAL, username,
                             FAKE_CREDENTIAL, user_id=user)


class PendingEnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.service, self.registry, self.fake, self.flow = make(clock=lambda: self.now)
        self.addCleanup(self.service.close)
        self.db = self.service.storage

    def start(self, uni=UNI, secret=FAKE_CREDENTIAL):
        return self.flow.start_scrape("alice", uni, PORTAL, "student1", secret)

    def assert_clean(self):
        self.assertIsNone(self.registry.student_uni("alice"))
        self.assertFalse(self.db.read_one("SELECT 1 FROM pending_enrollments"))
        self.assertFalse(self.service.list_subjects("alice"))

    def test_wrong_password_then_correct_name(self):
        with self.assertRaises(PortalLoginError):
            self.start("typo", "wrong")
        self.assert_clean()
        self.assertEqual(self.start().counts["subjects"], 3)
        self.assertIsNone(self.registry.student_uni("alice"))

    def test_captcha_then_other_university(self):
        self.fake.captcha = True
        with self.assertRaises(CaptchaOtpError):
            self.start("typo")
        self.assert_clean()
        self.fake.captcha = False
        self.assertEqual(self.start().uni_id, UNI)
        self.assertTrue(self.registry.is_manual_only("typo"))

    def test_pending_permission_bound_to_actor_university_version_and_review(self):
        review = self.start()
        for actor, uni, version, rid in [
            ("other", UNI, 1, review.review_id), ("alice", "other", 1, review.review_id),
            ("alice", UNI, 2, review.review_id), ("alice", UNI, 1, None)]:
            with self.assertRaises(ValidationError):
                self.registry.confirm(uni, version, actor=actor, review_id=rid,
                                      acknowledge_extracted=True)
        with self.assertRaises(ReviewError):
            self.flow.reject_review(review.review_id, student_id="other")
        self.flow.reject_review(review.review_id, student_id="alice")
        self.assert_clean()
        self.assertEqual(self.start("different").uni_id, "different")

    def test_superseded_and_expired_reviews_cannot_enroll(self):
        old = self.start()
        fresh = self.start("different")
        with self.assertRaises(ReviewError):
            self.flow.confirm_review(old.review_id, student_id="alice", acknowledge_extracted=True)
        self.now += timedelta(minutes=30)
        self.flow.expire_reviews()
        with self.assertRaises(ReviewError):
            self.flow.confirm_review(fresh.review_id, student_id="alice", acknowledge_extracted=True)
        self.assert_clean()

    def test_failure_after_import_rolls_back_activation_and_writes(self):
        review = self.start()
        with patch.object(self.registry, "enroll", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.flow.confirm_review(review.review_id, student_id="alice", acknowledge_extracted=True)
        self.assert_clean()
        self.assertIsNone(self.registry.active_adapter(UNI))
        self.assertIsNone(self.db.last_updated(user_id="alice"))

    def test_confirmed_university_rejects_mismatched_address_before_login(self):
        self.flow.confirm_review(self.start().review_id, student_id="alice", acknowledge_extracted=True)
        count = len(self.fake.requests)
        with self.assertRaises(PortalScraperError):
            self.flow.start_scrape("alice", UNI, "https://other.example/login", "student1", FAKE_CREDENTIAL)
        self.assertEqual(len(self.fake.requests), count)


class PairedFakePortal(FakePortal):
    """Public form shapes with synthetic tokens and fake post-login records."""
    def request(self, method, url, *, data=None, headers=None):
        host = urllib.parse.urlsplit(url).hostname
        erp = host.startswith("erp.")
        if not (erp or host.startswith("lms.")):
            return super().request(method, url, data=data, headers=headers)
        login = "/web/login" if erp else "/login/index.php"
        user_field = "login" if erp else "username"
        hidden = "csrf_token" if erp else "logintoken"
        path = urllib.parse.urlsplit(url).path
        if method == "GET" and path in ("/login", "/web/login", "/local/mycustomlogin/index.php"):
            body = (f'<form method="post" action="{login}">'
                    f'<input type="hidden" name="{hidden}" value="fixture">'
                    f'<input type="text" name="{user_field}">'
                    '<input type="password" name="password">'
                    '<button type="submit">Sign in</button></form>')
            return PortalResponse(200, url, {}, body)
        if method == "POST":
            if path != login or data.get(hidden) != "fixture" or not data.get(user_field):
                raise AssertionError("Wrong form action or fields")
            data = dict(data, username=data[user_field], csrf_token="csrf-123")
            url = urllib.parse.urljoin(url, "/login")
        return super().request(method, url, data=data, headers=headers)


class PortalIdentityTests(unittest.TestCase):
    def setUp(self):
        self.generator = CountingGenerator()
        self.service, self.reg, self.fake, self.flow = make(
            fake=PairedFakePortal(), generator=self.generator)
        self.addCleanup(self.service.close)

    def review(self, name, url=PORTAL, student="alice"):
        return self.flow.start_from_form(student, {
            "uni_id": name, "portal_url": url, "username": "student1",
            "password": FAKE_CREDENTIAL})

    def confirm(self, review):
        self.flow.confirm_review(review.review_id, student_id=review.student_id,
                                 acknowledge_extracted=True)

    def test_empty_fields_give_clear_errors_not_invalid_uni_id(self):
        base={"uni_name":"Superior University","uni_id":"superior-university",
              "portal_url":PORTAL,"username":"student1","password":FAKE_CREDENTIAL}
        for field,msg in (("username","username"),("password","password"),
                          ("portal_url","portal link")):
            with self.assertRaises(PortalScraperError) as ctx:
                self.flow.start_from_form("alice",dict(base,**{field:""}))
            self.assertIn(msg,str(ctx.exception))
            self.assertNotIn("invalid uni_id",str(ctx.exception))
        with self.assertRaises(PortalScraperError) as ctx:
            self.flow.start_from_form("alice",dict(base,uni_name="",uni_id=""))
        self.assertIn("university name",str(ctx.exception))

    def test_spelling_default_port_and_query_do_not_fork_adapter(self):
        first = self.review("Fake School", "https://PORTAL.fake-uni.example:443/login?lang=en")
        self.confirm(first)
        second = self.review("fake-school-university", student="bob")
        self.assertTrue(second.reused_existing)
        self.assertEqual(first.uni_id, second.uni_id)
        self.assertEqual(self.generator.calls, 1)
        self.assertNotIn("lang", first.portal_origin)
        with self.assertRaises(PortalScraperError):
            self.review(first.uni_id, "https://different.example/login")

    def test_legacy_confirmed_origin_preserves_adapter_and_rows(self):
        legacy = self.flow.start_scrape("alice", "former-name", PORTAL, "student1", FAKE_CREDENTIAL)
        self.confirm(legacy)
        ids = [s.id for s in self.service.list_subjects("alice")]
        review = self.review("another-spelling")
        self.assertEqual(review.uni_id, "former-name")
        self.confirm(review)
        self.assertEqual([s.id for s in self.service.list_subjects("alice")], ids)
        self.assertEqual(self.generator.calls, 1)

    def test_unknown_legacy_origin_cannot_be_claimed_by_name(self):
        self.reg.enroll("alice", "old-id")
        with self.assertRaises(PortalScraperError):
            self.review("old-id")
        self.assertFalse(self.fake.requests)

    def test_two_explicitly_paired_origins_require_separate_reviews(self):
        erp, lms = "https://erp.school.example:443", "https://lms.school.example:443"
        pair = {portal_key(erp): CampusPortal("school", erp, "attendance"),
                portal_key(lms): CampusPortal("school", lms, "work")}
        with patch.dict(PAIRED_PORTALS, pair):
            first = self.review("School", erp+"/login")
            self.assertEqual(first.counts, {"subjects": 3, "attendance": 3, "work_items": 0})
            self.confirm(first)
            self.assertEqual(self.reg.student_uni("alice"), "school")
            second = self.review("School", lms+"/login")
            self.assertEqual(second.counts, {"subjects": 3, "attendance": 0, "work_items": 4})
            self.assertFalse(self.service.assignments(user_id="alice"))
            self.assertEqual(self.flow.enrollment("alice")["origins"], [erp])
            with self.assertRaises(ValidationError):
                self.reg.confirm(first.uni_id, 1, actor="alice", review_id=second.review_id,
                                 acknowledge_extracted=True)
            self.confirm(second)
            self.assertEqual(self.flow.enrollment("alice")["origins"], [erp, lms])
            self.assertEqual(self.generator.calls, 2)
            self.assertEqual(len(self.service.list_subjects("alice")), 3)
            self.assertEqual(len(self.service.storage.list_attendance("alice")), 3)
            self.assertEqual(len(self.service.assignments(user_id="alice")), 4)
            with self.assertRaises(PortalScraperError):
                self.review("School", "https://lookalike.school.example/login")
            with self.assertRaises(ReviewError):
                self.flow.reset_university("alice")
            self.flow.reset_university("alice", admin_id="admin")
            self.assertFalse(self.service.list_subjects("alice"))

    def test_challenge_cannot_be_retried_by_renaming_school(self):
        self.fake.captcha = True
        with self.assertRaises(CaptchaOtpError):
            self.review("School")
        with self.assertRaises(CaptchaOtpError):
            self.review("Other spelling")
        self.assertEqual(self.fake.paths(), ["/login"])

    def test_paired_conflicting_subjects_preserve_first_review(self):
        first = self.review("University", "https://erp.superior.edu.pk/web/login")
        self.confirm(first)
        before = self.service.dashboard(NOW, user_id="alice")
        changed = [("CS201", "Different course", 20, 18), *ATTENDANCE_ROWS[1:]]
        with patch(__name__+".ATTENDANCE_ROWS", changed):
            with self.assertRaisesRegex(PortalScraperError, "different names"):
                self.review("University", "https://lms.superior.edu.pk/local/mycustomlogin/index.php")
        self.assertEqual(self.service.dashboard(NOW, user_id="alice"), before)
        self.assertEqual(len(self.flow.enrollment("alice")["origins"]), 1)


class LoginAndCrawlTests(unittest.TestCase):
    def test_login_crawl_collect_exact_numbers_and_review_first(self):
        service, registry, fake, flow = make(generator=CountingGenerator())
        review = scrape(flow)
        # Login form discovery: CSRF hidden field + submit button sent.
        self.assertTrue(fake.csrf_ok)
        self.assertEqual(fake.login_fields,
                         ["csrf_token", "login_btn", "next",
                          "password", "username"])
        self.assertEqual(review.landing_path, "/dashboard")
        self.assertEqual(review.pages_crawled,
                         ["/dashboard", "/assignments", "/attendance",
                          "/subject/cs201"])
        # Same-origin + relevant only: evil/logout/fees never fetched,
        # every page fetched once.
        self.assertTrue(all(host == "portal.fake-uni.example"
                            for _m, host, _p in fake.requests))
        for banned in ("/logout", "/fees"):
            self.assertNotIn(banned, fake.paths())
        self.assertEqual(fake.paths().count("/assignments"), 1)
        self.assertEqual(fake.paths().count("/attendance"), 1)
        # Exact collected numbers.
        self.assertEqual(review.counts,
                         {"subjects": 3, "work_items": 4, "attendance": 3})
        att = {a.subject_external_id: (a.total_classes, a.present_classes)
               for a in review.snapshot.attendance}
        self.assertEqual(att, {"CS201": (20, 18), "AI301": (16, 12),
                               "MTH101": (20, 13)})
        items = {i.external_id: i for i in review.snapshot.work_items}
        self.assertEqual(set(items), {"a1", "q1", "a2", "a3"})
        self.assertEqual(items["q1"].kind, "quiz")
        self.assertEqual(items["a2"].status, "submitted")
        self.assertFalse(review.reused_existing)
        self.assertFalse(review.regenerated)
        self.assertTrue(review.validation.ok)
        # Review before import: dashboard still empty.
        self.assertEqual(service.list_subjects("u1"), [])
        result = flow.confirm_review(
            review.review_id, student_id="s1", acknowledge_extracted=True)
        self.assertEqual(result.subjects_created, 3)
        self.assertEqual(result.items_created, 4)
        self.assertEqual(result.attendance_updated, 3)
        dash = service.dashboard(NOW, user_id="u1")
        self.assertEqual(dash["counts"]["pending"], 3)
        self.assertEqual(dash["counts"]["submitted"], 1)
        service.close()

    def test_deadlines_timezone_aware_asia_karachi(self):
        service, _r, _f, flow = make()
        review = scrape(flow)
        a1 = next(i for i in review.snapshot.work_items
                  if i.external_id == "a1")
        # Portal wall time 23:59 is read as Asia/Karachi; the snapshot
        # stores that exact instant timezone-aware (normalised to UTC
        # by the existing models), never as a naive local time.
        karachi = ZoneInfo("Asia/Karachi")
        self.assertEqual(a1.deadline,
                         datetime(2026, 12, 23, 23, 59, tzinfo=karachi))
        self.assertIsNotNone(a1.deadline.utcoffset())
        self.assertEqual(a1.deadline.astimezone(karachi).isoformat(),
                         "2026-12-23T23:59:00+05:00")
        summary_item = next(i for i in review.summary_dict()["work_items"]
                            if i["external_id"] == "a1")
        self.assertEqual(summary_item["deadline_local"],
                         "2026-12-23T23:59:00+05:00")
        service.close()

    def test_login_failure_imports_nothing(self):
        service, _r, _f, flow = make()
        with self.assertRaises(PortalLoginError):
            flow.start_scrape("s1", UNI, PORTAL, "student1",
                              "wrong-credential", user_id="u1")
        self.assertEqual(service.list_subjects("u1"), [])
        service.close()

    def test_captcha_stops_before_secret_is_submitted(self):
        fake = FakePortal()
        fake.captcha = True
        service, registry, fake, flow = make(fake)
        with self.assertRaises(CaptchaOtpError):
            scrape(flow)
        self.assertNotIn(("POST", "portal.fake-uni.example", "/login"),
                         fake.requests)
        self.assertTrue(registry.is_manual_only(UNI))
        self.assertEqual(service.list_subjects("u1"), [])
        # Later students get the manual route immediately, no login try.
        fake.requests.clear()
        with self.assertRaises(CaptchaOtpError):
            scrape(flow, student="s2", user="u2", username="student2")
        self.assertEqual(fake.requests, [])
        service.close()

    def test_otp_after_login_stops_and_marks_manual_only(self):
        fake = FakePortal()
        fake.otp = True
        service, registry, _f, flow = make(fake)
        with self.assertRaises(CaptchaOtpError):
            scrape(flow)
        self.assertTrue(registry.is_manual_only(UNI))
        self.assertEqual(service.list_subjects("u1"), [])
        service.close()

    def test_cross_origin_redirect_refused(self):
        fake = FakePortal()
        fake.cross_redirect = True
        service, _r, fake, flow = make(fake)
        with self.assertRaises(PortalScraperError):
            scrape(flow)
        self.assertTrue(all(host == "portal.fake-uni.example"
                            for _m, host, _p in fake.requests))
        self.assertEqual(service.list_subjects("u1"), [])
        service.close()

    def test_rate_limit_429_stops_crawl(self):
        fake = FakePortal()
        fake.rate_limit = True
        service, _r, fake, flow = make(fake)
        with self.assertRaises(PortalRateLimitedError):
            scrape(flow)
        self.assertEqual(fake.paths()[-1], "/attendance")
        self.assertEqual(service.list_subjects("u1"), [])
        service.close()

    def test_session_expiry_mid_crawl_imports_nothing(self):
        fake = FakePortal()
        fake.expire = True
        service, _r, _f, flow = make(fake)
        with self.assertRaises(PortalLoginError):
            scrape(flow)
        self.assertEqual(service.list_subjects("u1"), [])
        service.close()

    def test_plain_http_portal_refused_before_any_request(self):
        service, _r, fake, flow = make()
        with self.assertRaises(PortalScraperError):
            flow.start_scrape("s1", UNI, "http://portal.fake-uni.example/login",
                              "student1", FAKE_CREDENTIAL, user_id="u1")
        self.assertEqual(fake.requests, [])
        service.close()

    def test_bounded_crawl_and_polite_delay(self):
        delays = []
        service = UniTrackService(":memory:", clock=lambda: NOW)
        registry = AdapterRegistry(service.storage, clock=lambda: NOW)
        flow = PortalScraperFlow(
            service, registry, transport=FakePortal(),
            clock=lambda: NOW, sleeper=delays.append,
            delay_seconds=0.25, max_pages=2, max_depth=2)
        review = scrape(flow)
        self.assertEqual(len(review.pages_crawled), 2)
        self.assertTrue(any("safety limit" in w for w in review.warnings))
        self.assertTrue(delays and all(d == 0.25 for d in delays))
        service.close()


class GenerateOnceReuseTests(unittest.TestCase):
    def test_second_student_reuses_config_generated_once(self):
        generator = CountingGenerator()
        service, registry, _f, flow = make(generator=generator)
        first = scrape(flow)
        flow.confirm_review(first.review_id, student_id="s1",
                            acknowledge_extracted=True)
        second = scrape(flow, student="s2", user="u2", username="student2")
        self.assertTrue(second.reused_existing)
        self.assertEqual(second.adapter_version, 1)
        self.assertEqual(generator.calls, 1)
        self.assertEqual(len(registry.list_versions(UNI)), 1)
        result = flow.confirm_review(second.review_id, student_id="s2",
                                     acknowledge_extracted=True)
        self.assertEqual(result.items_created, 4)
        # Each student imports into their own portal only.
        self.assertEqual(len(service.list_subjects("u1")), 3)
        self.assertEqual(len(service.list_subjects("u2")), 3)
        service.close()

    def test_pending_version_reused_not_regenerated(self):
        generator = CountingGenerator()
        service, registry, _f, flow = make(generator=generator)
        scrape(flow)  # generated, not confirmed
        second = scrape(flow, student="s2", user="u2", username="student2")
        self.assertTrue(second.reused_existing)
        self.assertEqual(generator.calls, 1)
        self.assertEqual(len(registry.list_versions(UNI)), 1)
        service.close()

    def test_rescrape_same_student_dedupes_stable_ids(self):
        service, _r, _f, flow = make()
        flow.confirm_review(scrape(flow).review_id, student_id="s1",
                            acknowledge_extracted=True)
        again = scrape(flow)
        result = flow.confirm_review(again.review_id, student_id="s1",
                                     acknowledge_extracted=True)
        self.assertEqual(result.items_created, 0)
        self.assertEqual(result.items_unchanged, 4)
        self.assertEqual(result.subjects_created, 0)
        service.close()

    def test_confirm_requires_acknowledgement_and_reject_discards(self):
        generator = CountingGenerator()
        service, registry, _f, flow = make(generator=generator)
        review = scrape(flow)
        with self.assertRaises(ReviewError):
            flow.confirm_review(review.review_id, student_id="s1")
        self.assertEqual(service.list_subjects("u1"), [])
        flow.reject_review(review.review_id, student_id="s1")
        self.assertEqual(registry.latest(UNI).status, "disabled")
        with self.assertRaises(ReviewError):
            flow.confirm_review(review.review_id, student_id="s1",
                                acknowledge_extracted=True)
        # Next scrape regenerates a fresh version.
        fresh = scrape(flow)
        self.assertEqual(fresh.adapter_version, 2)
        self.assertEqual(generator.calls, 2)
        service.close()

    def test_review_expires(self):
        moments = [NOW]
        service, _r, _f, flow = make(clock=lambda: moments[0])
        review = scrape(flow)
        moments[0] = NOW + timedelta(minutes=31)
        with self.assertRaises(ReviewError):
            flow.confirm_review(review.review_id, student_id="s1",
                                acknowledge_extracted=True)
        self.assertEqual(service.list_subjects("u1"), [])
        service.close()

    def test_validation_gate_ambiguous_dates_import_nothing(self):
        fake = FakePortal()
        fake.layout = "ambiguous"
        service, registry, _f, flow = make(fake)
        with self.assertRaises(PortalScraperError):
            scrape(flow)
        self.assertEqual(registry.latest(UNI).status, "draft")
        self.assertEqual(service.list_subjects("u1"), [])
        service.close()


class LayoutChangeTests(unittest.TestCase):
    def _confirmed_v1(self):
        generator = CountingGenerator()
        service, registry, fake, flow = make(generator=generator)
        flow.confirm_review(scrape(flow).review_id, student_id="s1",
                            acknowledge_extracted=True)
        return service, registry, fake, flow, generator

    def test_design_change_stale_regenerate_reconfirm(self):
        service, registry, fake, flow, generator = self._confirmed_v1()
        fake.layout = "v2"
        review = scrape(flow)
        self.assertTrue(review.regenerated)
        self.assertFalse(review.reused_existing)
        self.assertEqual(review.adapter_version, 2)
        self.assertEqual(generator.calls, 2)
        versions = {r.version: r.status
                    for r in registry.list_versions(UNI)}
        self.assertEqual(versions, {1: "stale", 2: "pending_confirmation"})
        # Old dashboard intact until re-confirmation.
        self.assertEqual(len(service.list_subjects("u1")), 3)
        result = flow.confirm_review(review.review_id, student_id="s1",
                                     acknowledge_extracted=True)
        self.assertEqual(result.items_unchanged, 4)
        self.assertEqual(registry.active_adapter(UNI).version, 2)
        # And the regenerated config is now the reused one.
        again = scrape(flow, student="s2", user="u2", username="student2")
        self.assertTrue(again.reused_existing)
        self.assertEqual(generator.calls, 2)
        service.close()

    def test_broken_layout_error_imports_nothing_old_data_kept(self):
        service, registry, fake, flow, generator = self._confirmed_v1()
        before = service.dashboard(NOW, user_id="u1")
        fake.layout = "broken"
        with self.assertRaises(PortalLayoutError):
            scrape(flow)
        self.assertTrue(registry.regeneration_needed(UNI))
        self.assertEqual(generator.calls, 1)  # no guessy regeneration
        after = service.dashboard(NOW, user_id="u1")
        self.assertEqual(after["counts"], before["counts"])
        self.assertEqual(after["last_updated_utc"],
                         before["last_updated_utc"])
        # A recognisable redesign afterwards regenerates and re-confirms.
        fake.layout = "v2"
        review = scrape(flow)
        self.assertTrue(review.regenerated)
        self.assertEqual(review.adapter_version, 2)
        flow.confirm_review(review.review_id, student_id="s1",
                            acknowledge_extracted=True)
        self.assertEqual(registry.active_adapter(UNI).version, 2)
        service.close()


class SecretHygieneTests(unittest.TestCase):
    def test_secret_and_username_nowhere_in_db_audit_or_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "unitrack.db")
            service = UniTrackService(db_path, clock=lambda: NOW)
            registry = AdapterRegistry(service.storage, clock=lambda: NOW)
            flow = PortalScraperFlow(
                service, registry, transport=FakePortal(),
                clock=lambda: NOW, sleeper=lambda _s: None,
                delay_seconds=0)
            review = scrape(flow)
            summary = json.dumps(review.summary_dict())
            flow.confirm_review(review.review_id, student_id="s1",
                                acknowledge_extracted=True)
            audit = json.dumps(service.storage.list_audit())
            config = json.dumps(registry.latest(UNI).config)
            service.close()
            raw = Path(db_path).read_bytes()
            for blob in (summary, audit, config):
                self.assertNotIn(FAKE_CREDENTIAL, blob)
                self.assertNotIn("student1", blob)
            self.assertNotIn(FAKE_CREDENTIAL.encode(), raw)
            self.assertNotIn(b"student1", raw)

    def test_scraper_module_has_no_logging_or_printing(self):
        source = (Path(__file__).resolve().parents[1] / "src" / "unitrack"
                  / "portal_scraper.py").read_text(encoding="utf-8")
        self.assertNotIn("import logging", source)
        self.assertNotRegex(source, r"(?<![A-Za-z_])print\(")


class HttpApiTests(unittest.TestCase):
    def test_scrape_review_confirm_over_http_with_auth(self):
        service = UniTrackService(":memory:", clock=lambda: NOW)
        registry = AdapterRegistry(service.storage, clock=lambda: NOW)
        flow = PortalScraperFlow(
            service, registry, transport=FakePortal(),
            clock=lambda: NOW, sleeper=lambda _s: None, delay_seconds=0)
        server = make_server(service, port=0, portal_flow=flow)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def call(path, payload, auth=None):
            request = urllib.request.Request(
                base + path, method="POST",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json",
                         **({"Authorization": f"Bearer {auth}"}
                            if auth else {})})
            try:
                with urllib.request.urlopen(request, timeout=10) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())

        try:
            status, body = call("/auth/signup", {
                "email": "s1@example.com", "password": "Student123!",
                "display_name": "S One"})
            self.assertEqual(status, 201)
            auth = body["token"]
            payload = {"uni_id": UNI, "portal_url": PORTAL,
                       "username": "student1", "password": FAKE_CREDENTIAL}
            status, _body = call("/portal/scrape", payload)
            self.assertEqual(status, 401)  # app login required first
            status, body = call("/portal/scrape", payload, auth)
            self.assertEqual(status, 200)
            self.assertNotIn(FAKE_CREDENTIAL, json.dumps(body))
            review = body["review"]
            self.assertEqual(review["counts"],
                             {"subjects": 3, "work_items": 4,
                              "attendance": 3})
            uid = service.storage._conn.execute(
                "SELECT id FROM users").fetchone()[0]
            self.assertEqual(service.list_subjects(uid), [])
            status, body = call("/portal/scrape/confirm", {
                "review_id": review["review_id"],
                "acknowledge_extracted": True}, auth)
            self.assertEqual(status, 200)
            self.assertEqual(body["import"]["items_created"], 4)
            self.assertEqual(len(service.list_subjects(uid)), 3)
        finally:
            server.shutdown()
            server.server_close()
            service.close()


class RealUrllibTransportTests(unittest.TestCase):
    def test_default_transport_against_localhost_fake_portal(self):
        fake = FakePortal()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _handle(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode() if length else ""
                data = {k: v[0] for k, v in
                        urllib.parse.parse_qs(raw).items()} or None
                url = f"http://127.0.0.1:{self.server.server_address[1]}" \
                      + self.path
                response = fake.request(
                    method, url, data=data,
                    headers={"Cookie": self.headers.get("Cookie", "")})
                self.send_response(response.status)
                for name, value in response.headers.items():
                    self.send_header(name.title(), value)
                for cookie in response.set_cookies:
                    self.send_header("Set-Cookie", cookie)
                body = response.body.encode()
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        service = UniTrackService(":memory:", clock=lambda: NOW)
        registry = AdapterRegistry(service.storage, clock=lambda: NOW)
        flow = PortalScraperFlow(  # no transport: real urllib + cookies
            service, registry, clock=lambda: NOW,
            sleeper=lambda _s: None, delay_seconds=0)
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/login"
            review = flow.start_scrape("s1", UNI, url, "student1",
                                       FAKE_CREDENTIAL, user_id="u1")
            self.assertEqual(review.counts,
                             {"subjects": 3, "work_items": 4,
                              "attendance": 3})
            result = flow.confirm_review(
                review.review_id, student_id="s1",
                acknowledge_extracted=True)
            self.assertEqual(result.items_created, 4)
        finally:
            server.shutdown()
            server.server_close()
            service.close()


if __name__ == "__main__":
    unittest.main()
