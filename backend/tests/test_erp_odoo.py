"""Superior ERP (Odoo) adapter tests on simulated pages matching the
real structure inspected 2026-12-22: Odoo login (uppercase ID case
matters), /student/attendance ACTIVE CLASSES cards by term, detail
pages with conducted/attended.  Hamza's correction is the core rule:
Spring 2027 is next-year enrollment, not attendance -- future-term
courses are excluded/hidden, blank fields are "no classes recorded",
never a real 100%.  No real portal, no real secret.
"""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.erp_odoo import (  # noqa: E402
    is_future_term, parse_attendance_cards, parse_attendance_detail)
from unitrack.portal_scraper import (PortalLoginError, PortalResponse,
                                     PortalScraperFlow)  # noqa: E402
from unitrack.registry import AdapterRegistry, portal_key  # noqa: E402
from unitrack.service import UniTrackService  # noqa: E402

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
CURRENT = [
    (101, "CAI601420", "Machine Learning (Theory)", 20, 18),
    (102, "CSC601424", "Web Development & Design", 16, 12),
    (103, "MKT601426", "Digital Marketing & Freelancing", 10, 10),
]
BLANK_CURRENT = (104, "ENG601425", "Technical & Business Writing")
FUTURE = [(201 + i, f"FUT6014{i:02d}", f"Next Year Course {i + 1}")
          for i in range(10)]


def attendance_page(include_current=True):
    parts = ["<html><body><h1>ACTIVE CLASSES</h1>"]
    if include_current:
        parts.append("<h2>Fall 2026</h2>")
        for cid, code, name, conducted, attended in CURRENT:
            parts.append(
                f'<a class="card" href="/student/attendance/{cid}">'
                f"{code} {name} Conducted {conducted} "
                f"Attended {attended}</a>")
        cid, code, name = BLANK_CURRENT
        parts.append(
            f'<a class="card" href="/student/attendance/{cid}">'
            f"{code} {name} Conducted Attended Percentage 100%</a>")
    parts.append("<h2>Spring 2027</h2>")
    for cid, code, name in FUTURE:
        parts.append(
            f'<a class="card" href="/student/attendance/{cid}">'
            f"{code} {name} Conducted Attended Percentage 100%</a>")
    parts.append("</body></html>")
    return "".join(parts)


def detail_page(conducted, attended):
    if conducted is None:
        return ("<html><body><h1>Attendance</h1>"
                "<p>Classes Conducted</p><p>Classes Attended</p>"
                "<p>Percentage 100%</p>"
                "<table><tr><th>Date</th><th>Status</th></tr></table>"
                "</body></html>")
    rows = "".join(
        f"<tr><td>2026-11-{day:02d}</td>"
        f"<td>{'Present' if day <= attended else 'Absent'}</td></tr>"
        for day in range(1, conducted + 1))
    pct = round(attended / conducted * 100)
    return ("<html><body><h1>Attendance</h1>"
            f"<p>Classes Conducted: {conducted}</p>"
            f"<p>Classes Attended: {attended}</p>"
            f"<p>Percentage {pct}%</p>"
            "<table><tr><th>Date</th><th>Status</th></tr>"
            f"{rows}</table></body></html>")


class FakeErpTransport:
    def __init__(self, include_current=True):
        self.requests = []
        self.include_current = include_current

    def request(self, method, url, *, data=None, headers=None):
        self.requests.append((method, url))
        def resp(status, body, hdrs=None, cookies=None):
            return PortalResponse(status, url, hdrs or {}, body,
                                  cookies or [])
        if url.endswith("/web/login") and method == "GET":
            return resp(200,
                        '<form method="post" action="/web/login">'
                        '<input name="login" type="text">'
                        '<input name="password" type="password">'
                        '<input name="csrf_token" type="hidden" value="tok">'
                        '<input name="redirect" type="hidden" value="">'
                        '<input type="submit" value="Log in"></form>')
        if url.endswith("/web/login") and method == "POST":
            # Uppercase ID case must reach the ERP exactly as typed.
            assert data["login"] == "TEST-ERP-001"
            return resp(303, "", {"location": "/my/home"},
                        ["session_id=abc; Path=/"])
        if url.endswith("/my/home"):
            return resp(200, "<html><body>Welcome "
                             '<a href="/web/session/logout">Log out</a>'
                             "</body></html>")
        if url.endswith("/student/attendance"):
            return resp(200, attendance_page(self.include_current))
        for cid, _code, _name, conducted, attended in CURRENT:
            if url.endswith(f"/student/attendance/{cid}"):
                return resp(200, detail_page(conducted, attended))
        if url.endswith(f"/student/attendance/{BLANK_CURRENT[0]}"):
            return resp(200, detail_page(None, None))
        for cid, _code, _name in FUTURE:
            if url.endswith(f"/student/attendance/{cid}"):
                raise AssertionError(
                    "future-term detail page must never be fetched")
        return resp(404, "not found")


class RejectingErpTransport(FakeErpTransport):
    """ERP fixture that rejects a bad second-portal login."""

    def request(self, method, url, *, data=None, headers=None):
        if method == "POST" and url.endswith("/web/login") \
                and data.get("password") == "wrong-secret":
            self.requests.append((method, url))
            return PortalResponse(
                401, url, {},
                '<form method="post" action="/web/login">'
                '<input name="login" type="text">'
                '<input name="password" type="password"></form>', [])
        return super().request(method, url, data=data, headers=headers)


class ErpAdapterTests(unittest.TestCase):
    def make_flow(self, include_current=True):
        service = UniTrackService(":memory:", clock=lambda: NOW)
        self.addCleanup(service.close)
        registry = AdapterRegistry(service.storage, clock=lambda: NOW)
        transport = FakeErpTransport(include_current)
        flow = PortalScraperFlow(service, registry, transport=transport,
                                 clock=lambda: NOW,
                                 sleeper=lambda s: None, delay_seconds=0)
        return flow, service, transport

    def scrape(self, flow):
        uni = portal_key("https://erp.superior.edu.pk:443")
        return flow.start_scrape(
            "student-1", uni, "https://erp.superior.edu.pk/web/login",
            "TEST-ERP-001", "simulated-secret")

    def test_future_term_detection(self):
        self.assertTrue(is_future_term("Spring 2027", NOW))
        self.assertFalse(is_future_term("Fall 2026", NOW))
        self.assertFalse(is_future_term("Spring 2026", NOW))

    def test_query_course_links_and_unrecognised_layout(self):
        body = ('<h2>Fall 2026</h2><a href="/student/attendance">Attendance</a>'
                '<a href="/student/attendance?course_id=107">Robotics</a>')
        cards = parse_attendance_cards(body, now=NOW)
        self.assertEqual([c.external_id for c in cards], ["erp-course-107"])
        with self.assertRaises(ValueError):
            parse_attendance_cards("<h1>Attendance unavailable</h1>", now=NOW)

    def test_missing_attended_value_is_not_zero(self):
        page = '<p>Classes Conducted: 20</p><p>Classes Attended:</p>'
        row = '<tr><td>2026-11-02</td><td>Present</td></tr>'
        self.assertEqual(parse_attendance_detail(page + row), (20, None, 1))
        self.assertEqual(parse_attendance_detail(page + '0'), (20, 0, 0))
        self.assertEqual(parse_attendance_detail(row.replace("Present", "Unknown")),
                         (None, None, 1))
        flow, service, transport = self.make_flow()
        original = transport.request

        def incomplete(method, url, **kwargs):
            if url.endswith("/attendance/101"):
                return PortalResponse(200, url, {}, page, [])
            return original(method, url, **kwargs)

        transport.request = incomplete
        review = self.scrape(flow)
        self.assertEqual(review.counts["attendance"], 2)
        self.assertTrue(any("missing attended count" in note for note in review.warnings))
        self.assertFalse(service.list_subjects("student-1"))

    def test_cards_tagged_by_term(self):
        courses = parse_attendance_cards(attendance_page(), now=NOW)
        self.assertEqual(len(courses), 14)
        future = [c for c in courses if c.future]
        self.assertEqual(len(future), 10)
        self.assertTrue(all(c.term_label == "Spring 2027" for c in future))

    def test_blank_detail_is_no_classes_not_100(self):
        conducted, attended, rows = parse_attendance_detail(
            detail_page(None, None))
        self.assertIsNone(conducted)
        self.assertIsNone(attended)
        self.assertEqual(rows, 0)
        conducted, attended, rows = parse_attendance_detail(
            detail_page(20, 18))
        self.assertEqual((conducted, attended, rows), (20, 18, 20))

    def test_review_current_only_future_hidden(self):
        flow, service, transport = self.make_flow()
        review = self.scrape(flow)
        self.assertEqual(review.counts,
                         {"subjects": 3, "work_items": 0, "attendance": 3})
        names = {s.name for s in review.snapshot.subjects}
        self.assertIn("Machine Learning (Theory)", names)
        self.assertFalse(any("Next Year" in n for n in names))
        self.assertTrue(any("future-term enrollment" in w
                            and "excluded" in w for w in review.warnings))
        self.assertTrue(any("no classes recorded" in w
                            for w in review.warnings))
        self.assertIn("3 current/past-term", review.warnings[0])
        self.assertIn("10 future-term", review.warnings[0])
        # Future detail pages were never requested.
        fetched = [url for _m, url in transport.requests]
        self.assertFalse(any("/student/attendance/2" in u for u in fetched))
        # Nothing imported before confirm.
        self.assertEqual(service.list_subjects("student-1"), [])
        flow.confirm_review(review.review_id, student_id="student-1",
                            acknowledge_extracted=True)
        report = service.attendance_report("student-1")
        self.assertEqual(len(report), 3)
        ml = next(r for r in report
                  if r["subject_name"] == "Machine Learning (Theory)")
        self.assertEqual((ml["total_classes"], ml["present_classes"]),
                         (20, 18))
        self.assertEqual(ml["percentage"], 90.0)

    def test_future_only_is_honest_zero_review(self):
        flow, service, _transport = self.make_flow(include_current=False)
        review = self.scrape(flow)
        self.assertEqual(review.counts,
                         {"subjects": 0, "work_items": 0, "attendance": 0})
        self.assertTrue(any("10 future-term" in w for w in review.warnings))
        flow.confirm_review(review.review_id, student_id="student-1",
                            acknowledge_extracted=True)
        self.assertEqual(service.attendance_report("student-1"), [])

    def test_erp_attendance_merges_with_lms_course(self):
        from unitrack.adapters import (SourceSnapshot, SourceSubject,
                                       SourceWorkItem)
        from datetime import timedelta
        flow, service, _transport = self.make_flow()
        # LMS side already imported the same course under another id.
        service.import_snapshot(SourceSnapshot(
            source="superior-university-pk",
            subjects=[SourceSubject("moodle-course-53517",
                                    "Machine Learning (Theory)",
                                    "CAI601420")],
            work_items=[SourceWorkItem(
                "moodle-assignment-1", "moodle-course-53517",
                "Assignment 1", "assignment", NOW + timedelta(days=3),
                "pending")]),
            now=NOW, user_id="student-1")
        service.storage.set_current_courses(
            "student-1", "superior-university-pk", ["moodle-course-53517"])
        review = self.scrape(flow)
        flow.confirm_review(review.review_id, student_id="student-1",
                            acknowledge_extracted=True)
        subjects = service.list_subjects("student-1")
        ml_rows = [s for s in subjects
                   if s.name == "Machine Learning (Theory)"]
        self.assertEqual(len(ml_rows), 1)  # one row, not LMS + ERP dupes
        report = service.attendance_report("student-1")
        ml = [r for r in report
              if r["subject_name"] == "Machine Learning (Theory)"]
        self.assertEqual(len(ml), 1)
        self.assertEqual(ml[0]["percentage"], 90.0)
        # LMS task still visible and points at the canonical course.
        tasks = service.assignments(NOW, user_id="student-1")
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["subject_id"], ml_rows[0].id)
        # ERP import did not replace the LMS current-course list.
        keys = service.storage.current_course_keys("student-1")
        self.assertIn(("superior-university-pk", "moodle-course-53517"),
                      keys)

    def test_erp_delivery_suffix_does_not_duplicate_lms_course(self):
        from unitrack.adapters import SourceSnapshot, SourceSubject
        flow, service, _transport = self.make_flow()
        service.import_snapshot(SourceSnapshot(
            source="superior-university-pk",
            subjects=[SourceSubject("moodle-course-53517",
                                    "Machine Learning (Theory)",
                                    "CAI601420")]),
            now=NOW, user_id="student-1")
        service.storage.set_current_courses(
            "student-1", "superior-university-pk", ["moodle-course-53517"])
        erp_rows = [(101, "CAI601420", "Machine Learning (Theory)-lecture", 20, 18),
                    *CURRENT[1:]]
        with patch(__name__ + ".CURRENT", erp_rows):
            review = self.scrape(flow)
        flow.confirm_review(review.review_id, student_id="student-1",
                            acknowledge_extracted=True)
        names = [s.name for s in service.list_subjects("student-1")]
        self.assertEqual(names.count("Machine Learning (Theory)"), 1)
        report = [r for r in service.attendance_report("student-1")
                  if r["subject_name"] == "Machine Learning (Theory)"]
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["percentage"], 90.0)

    def test_current_lms_and_erp_keep_manual_courses_and_hide_retakes(self):
        from unitrack.adapters import SourceSnapshot, SourceSubject, SourceWorkItem
        from unitrack.models import UserSettings
        flow, service, _ = self.make_flow()
        uid, source = "student-1", "superior-university-pk"
        name = "Machine Learning (Theory)"
        service.manual_subject({"name": name, "code": "CAI601420"}, uid)
        service.manual_subject({"name": "Independent study"}, uid)
        service.import_snapshot(SourceSnapshot(
            source=source,
            subjects=[SourceSubject("moodle-course-" + term, name, "CAI601420")
                      for term in ("previous", "current")],
            work_items=[SourceWorkItem(term, "moodle-course-" + term, term,
                                       "assignment", NOW, "pending")
                        for term in ("previous", "current")]), now=NOW, user_id=uid)
        service.storage.set_current_courses(uid, source, ["moodle-course-current"])
        review = self.scrape(flow)
        self.assertTrue(review.summary_dict()["builtin_adapter"])
        self.assertEqual(flow.enrollment(uid)["imported_at"], {})
        flow.confirm_review(review.review_id, student_id=uid, acknowledge_extracted=True)
        self.assertEqual(len(service.list_subjects(uid)), 3)
        self.assertEqual([i["title"] for i in service.assignments(NOW, user_id=uid)],
                         ["current"])
        self.assertEqual(len(service.attendance_report(uid)), 3)
        state = flow.enrollment(uid)
        self.assertEqual(state["imported_at"], {review.portal_origin: NOW.isoformat()})
        self.assertEqual(flow.enrollment("student-2")["imported_at"], {})
        service.update_settings(UserSettings(current_courses_only=False), uid)
        self.assertEqual(len(service.list_subjects(uid)), 6)
        self.assertEqual(len(service.assignments(NOW, user_id=uid)), 2)
        flow.reset_university(uid, admin_id="admin")
        self.assertEqual(service.storage.current_course_keys(uid), set())
        self.assertEqual(len(service.list_subjects(uid)), 2)

    def test_both_simulated_portals_in_either_order_and_repeat_import(self):
        from test_moodle_lms import FakeMoodleTransport
        uid = "student-1"
        for first in ("lms", "erp"):
            with self.subTest(first=first):
                flow, service, _ = self.make_flow()
                lms = PortalScraperFlow(
                    service, AdapterRegistry(service.storage, clock=lambda: NOW),
                    transport=FakeMoodleTransport(), clock=lambda: NOW,
                    sleeper=lambda _: None, delay_seconds=0)
                other = "erp" if first == "lms" else "lms"
                for name in (first, other, first):
                    if name == "lms":
                        review = lms.start_scrape(
                            uid, portal_key("https://lms.superior.edu.pk:443"),
                            "https://lms.superior.edu.pk/local/mycustomlogin/index.php",
                            "student1", "simulated-secret")
                        source = lms
                    else:
                        review = self.scrape(flow)
                        source = flow
                    source.confirm_review(review.review_id, student_id=uid,
                                          acknowledge_extracted=True)
                subjects = service.list_subjects(uid)
                self.assertEqual(len(subjects), 7)
                tasks = service.assignments(NOW, user_id=uid)
                self.assertEqual(len(tasks), 36)
                self.assertEqual(sum(t["kind"] == "quiz" for t in tasks), 18)
                self.assertTrue({t["subject_id"] for t in tasks} <= {s.id for s in subjects})
                report = service.attendance_report(uid)
                self.assertEqual(sum(r["total_classes"] > 0 for r in report), 3)
                self.assertEqual(sum(r["total_classes"] for r in report), 46)
                self.assertEqual(sum(r["present_classes"] for r in report), 40)
                self.assertEqual(len(flow.enrollment(uid)["imported_at"]), 2)
                self.assertEqual(service.list_subjects("student-2"), [])

    def test_failed_second_portal_preserves_first_import(self):
        from test_moodle_lms import FakeMoodleTransport
        flow, service, _transport = self.make_flow()
        lms = PortalScraperFlow(
            service, AdapterRegistry(service.storage, clock=lambda: NOW),
            transport=FakeMoodleTransport(), clock=lambda: NOW,
            sleeper=lambda _: None, delay_seconds=0)
        lms_review = lms.start_scrape(
            "student-1", portal_key("https://lms.superior.edu.pk:443"),
            "https://lms.superior.edu.pk/local/mycustomlogin/index.php",
            "student1", "simulated-secret")
        lms.confirm_review(lms_review.review_id, student_id="student-1",
                           acknowledge_extracted=True)
        before = service.dashboard(NOW, user_id="student-1")
        erp = PortalScraperFlow(
            service, AdapterRegistry(service.storage, clock=lambda: NOW),
            transport=RejectingErpTransport(), clock=lambda: NOW,
            sleeper=lambda _: None, delay_seconds=0)
        with self.assertRaises(PortalLoginError):
            erp.start_scrape(
                "student-1", portal_key("https://erp.superior.edu.pk:443"),
                "https://erp.superior.edu.pk/web/login", "TEST-ERP-001",
                "wrong-secret")
        after = service.dashboard(NOW, user_id="student-1")
        self.assertEqual(after["counts"], before["counts"])
        self.assertEqual(after["last_updated_utc"], before["last_updated_utc"])
        self.assertEqual(len(service.assignments(NOW, user_id="student-1")), 36)
        self.assertEqual(len(service.attendance_report("student-1")), 7)
        self.assertEqual(len(lms.enrollment("student-1")["imported_at"]), 1)


if __name__ == "__main__":
    unittest.main()
