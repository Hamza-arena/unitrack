"""Superior LMS Moodle adapter tests on simulated pages that match the
real structure inspected 2026-12-22: custom login, AJAX course
overview, /mod/assign + /mod/quiz index tables, 7 current-term
courses, 18 assignments, 18 quizzes.  No real portal, no real secret.
"""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.moodle_lms import (  # noqa: E402
    MoodleCourse, fetch_moodle_snapshot, filter_current_term,
    parse_courses_html, parse_index_page, parse_moodle_date)
from unitrack.portal_scraper import PortalResponse, PortalScraperFlow  # noqa: E402
from unitrack.registry import AdapterRegistry, portal_key  # noqa: E402
from unitrack.service import UniTrackService  # noqa: E402

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
COURSES = [
    (53517, "CAI601420-F26-PB-GCL-BSAIM-FALL 2024-2028-BSAI-4B-lecture-Machine Learning (Theory)", 4, 3),
    (55148, "CAI601421-F26-PB-GCL-BSAIM-FALL 2024-2028-BSAI-4B-lab-Machine Learning (Lab)", 3, 0),
    (53608, "CAI601422-F26-PB-GCL-BSAIM-FALL 2024-2028-BSAI-4B-lecture-Generative AI", 0, 2),
    (55210, "CSC601423-F26-PB-GCL-BSAIM-FALL 2024-2028-BSAI-4B-lecture-Analysis of Algorithms", 4, 3),
    (52934, "CSC601424-F26-PB-GCL-BSAIM-FALL 2024-2028-BSAI-4B-lecture-Web Development & Design", 1, 3),
    (52999, "ENG601425-F26-PB-GCL-BSAIM-FALL 2024-2028-BSAI-4B-lecture-Technical & Business Writing", 2, 2),
    (53725, "MKT601426-F26-PB-GCL-BSAIM-FALL 2024-2028-BSAI-4B-lecture-Digital Marketing & Freelancing", 4, 5),
]
OLD = [(10001, "OLD101-F25-PB-GCL-BSAI-3B-lecture-Old Course"),
       (42889, "Introduction to Data Science-BSAI-4B")]


def assign_page(course_id, count, start_cmid):
    if count == 0:
        return "<html><body><p>There are no assignments in this course</p></body></html>"
    rows = []
    for i in range(count):
        title = f"Quiz {i+1}" if i == 0 else f"Assignment {i+1}"  # quiz-named assignment
        rows.append(
            f"<tr><td>Week {i+1}</td>"
            f'<td><a href="https://lms.superior.edu.pk/mod/assign/view.php?id={start_cmid+i}">{title}</a></td>'
            f"<td>Friday, 25 December 2026, 1:00 PM</td><td></td><td></td></tr>")
    # duplicate cmid + blank due date must be deduped / skipped with warning
    rows.append(rows[0])
    rows.append(
        f'<tr><td></td><td><a href="https://lms.superior.edu.pk/mod/assign/view.php?id={start_cmid+900}">No Date Task</a></td>'
        "<td></td><td>No attempt</td><td></td></tr>")
    return ("<html><body><table><tr><th>Week</th><th>Assignments</th>"
            "<th>Due date</th><th>Submission</th><th>Grade</th></tr>"
            + "".join(rows) + "</table></body></html>")


def quiz_page(course_id, count, start_cmid):
    if count == 0:
        return "<html><body><p>There are no quizzes in this course</p></body></html>"
    rows = []
    for i in range(count):
        rows.append(
            f"<tr><td>Week {i+1}</td>"
            f'<td><a href="https://lms.superior.edu.pk/mod/quiz/view.php?id={start_cmid+i}">Quiz {i+1}</a></td>'
            f"<td>Sunday, 20 December 2026, 11:59 PM</td><td></td></tr>")
    return ("<html><body><table><tr><th>Week</th><th>Name</th>"
            "<th>Quiz closes</th><th>Grade</th></tr>"
            + "".join(rows) + "</table></body></html>")


class FakeMoodleTransport:
    def __init__(self):
        self.requests = []

    def request(self, method, url, *, data=None, headers=None):
        self.requests.append((method, url))
        def resp(status, body, hdrs=None, cookies=None):
            return PortalResponse(status, url, hdrs or {}, body, cookies or [])
        if url.endswith("/local/mycustomlogin/index.php") and method == "GET":
            return resp(200, '<form method="post" action="https://lms.superior.edu.pk/login/index.php">'
                             '<input name="username" type="text">'
                             '<input name="password" type="password">'
                             '<input name="logintoken" type="hidden" value="tok">'
                             '<input type="submit" value="Log in"></form>')
        if url.endswith("/login/index.php") and method == "POST":
            assert data["username"] == "student1"
            return resp(303, "", {"location": "https://lms.superior.edu.pk/my/"},
                        ["MoodleSession=abc; Path=/"])
        if url.endswith("/my/"):
            return resp(200, '<html><script>M.cfg={"sesskey":"abc123"}</script>'
                             'Hi, Student <a href="/login/logout.php">Log out</a></html>')
        if "/lib/ajax/service.php" in url:
            courses = [{"id": cid, "fullname": name, "shortname": ""}
                       for cid, name, *_ in COURSES] + \
                      [{"id": cid, "fullname": name, "shortname": ""} for cid, name in OLD]
            return resp(200, json.dumps([{"error": False, "data": {"courses": courses}}]))
        for cid, _name, n_assign, n_quiz in COURSES:
            if url.endswith(f"/mod/assign/index.php?id={cid}"):
                return resp(200, assign_page(cid, n_assign, cid * 10))
            if url.endswith(f"/mod/quiz/index.php?id={cid}"):
                return resp(200, quiz_page(cid, n_quiz, cid * 10 + 500))
        return resp(404, "not found")


class EmptyWorkMoodleTransport(FakeMoodleTransport):
    """Same recognised LMS layout, with no assignments or quizzes yet."""

    def request(self, method, url, *, data=None, headers=None):
        if "/mod/assign/index.php?id=" in url:
            self.requests.append((method, url))
            return PortalResponse(
                200, url, {},
                "<html><body><p>There are no assignments in this course</p>"
                "</body></html>", [])
        if "/mod/quiz/index.php?id=" in url:
            self.requests.append((method, url))
            return PortalResponse(
                200, url, {},
                "<html><body><p>There are no quizzes in this course</p>"
                "</body></html>", [])
        return super().request(method, url, data=data, headers=headers)


class MoodleAdapterTests(unittest.TestCase):
    def make_flow(self):
        service = UniTrackService(":memory:", clock=lambda: NOW)
        self.addCleanup(service.close)
        registry = AdapterRegistry(service.storage, clock=lambda: NOW)
        flow = PortalScraperFlow(service, registry,
                                 transport=FakeMoodleTransport(),
                                 clock=lambda: NOW, sleeper=lambda s: None,
                                 delay_seconds=0)
        return flow, service

    def test_date_parse_karachi(self):
        dt = parse_moodle_date("Friday, 25 December 2026, 1:00 PM")
        self.assertEqual(dt.utcoffset().total_seconds(), 5 * 3600)
        self.assertIsNone(parse_moodle_date(""))

    def test_term_filter(self):
        courses = [MoodleCourse(cid, name) for cid, name, *_ in COURSES] + \
                  [MoodleCourse(cid, name) for cid, name in OLD]
        self.assertEqual(len(filter_current_term(courses)), 7)

    def test_full_flow_review_then_import(self):
        flow, service = self.make_flow()
        uni = portal_key("https://lms.superior.edu.pk:443")
        review = flow.start_scrape(
            "student-1", uni,
            "https://lms.superior.edu.pk/local/mycustomlogin/index.php",
            "student1", "simulated-secret")
        self.assertEqual(review.counts,
                         {"subjects": 7, "work_items": 36, "attendance": 0})
        kinds = [i.kind for i in review.snapshot.work_items]
        self.assertEqual(kinds.count("assignment"), 18)
        self.assertEqual(kinds.count("quiz"), 18)
        # quiz-named item on assign index stays assignment (type, not name)
        self.assertTrue(any(i.title == "Quiz 1" and i.kind == "assignment"
                            for i in review.snapshot.work_items))
        # blank due dates skipped with warnings; old courses left out
        self.assertTrue(any("no due date" in w for w in review.warnings))
        self.assertTrue(any("left out" in w for w in review.warnings))
        names = {s.name for s in review.snapshot.subjects}
        self.assertIn("Machine Learning (Theory)", names)
        # nothing imported before confirm
        self.assertEqual(service.dashboard(NOW, user_id="student-1")["counts"]["pending"], 0)
        flow.confirm_review(review.review_id, student_id="student-1",
                            acknowledge_extracted=True)
        dash = service.dashboard(NOW, user_id="student-1")
        self.assertEqual(dash["counts"]["pending"] + dash["counts"]["missed"], 36)

    def test_genuine_empty_work_items_are_reviewable(self):
        service = UniTrackService(":memory:", clock=lambda: NOW)
        self.addCleanup(service.close)
        registry = AdapterRegistry(service.storage, clock=lambda: NOW)
        flow = PortalScraperFlow(
            service, registry, transport=EmptyWorkMoodleTransport(),
            clock=lambda: NOW, sleeper=lambda s: None, delay_seconds=0)
        review = flow.start_scrape(
            "student-1", portal_key("https://lms.superior.edu.pk:443"),
            "https://lms.superior.edu.pk/local/mycustomlogin/index.php",
            "student1", "simulated-secret")
        self.assertEqual(review.counts,
                         {"subjects": 7, "work_items": 0, "attendance": 0})
        self.assertTrue(any("0 assignments" in warning
                            for warning in review.warnings))
        self.assertEqual(service.list_subjects("student-1"), [])
        flow.confirm_review(review.review_id, student_id="student-1",
                            acknowledge_extracted=True)
        self.assertEqual(len(service.list_subjects("student-1")), 7)
        self.assertEqual(service.assignments(NOW, user_id="student-1"), [])


    def test_current_courses_only_everywhere(self):
        from datetime import timedelta
        from unitrack.adapters import (SourceAttendance, SourceSnapshot,
                                      SourceSubject, SourceWorkItem)
        from unitrack.models import UserSettings
        flow, service = self.make_flow()
        # Pre-existing old-term subject + task + attendance in the DB.
        service.import_snapshot(SourceSnapshot(
            source="superior-university",
            subjects=[SourceSubject("old-course", "Old Course", "OLD101")],
            work_items=[SourceWorkItem(
                "old-task", "old-course", "Old task", "assignment",
                NOW + timedelta(days=2), "pending")],
            attendance=[SourceAttendance("old-course", 20, 10)]),
            now=NOW, user_id="student-1")
        uni = portal_key("https://lms.superior.edu.pk:443")
        review = flow.start_scrape(
            "student-1", uni,
            "https://lms.superior.edu.pk/local/mycustomlogin/index.php",
            "student1", "simulated-secret")
        flow.confirm_review(review.review_id, student_id="student-1",
                            acknowledge_extracted=True)
        # Default ON: only the 7 current courses anywhere.
        self.assertEqual(len(service.list_subjects("student-1")), 7)
        self.assertNotIn("Old Course",
                         {s.name for s in service.list_subjects("student-1")})
        self.assertNotIn("Old task",
                         {i["title"] for i in service.assignments(NOW, user_id="student-1")})
        self.assertNotIn("Old Course",
                         {r["subject_name"] for r in service.attendance_report("student-1")})
        dash = service.dashboard(NOW, user_id="student-1")
        self.assertEqual(len(dash["attendance"]), 7)
        self.assertNotIn("Old task", {i["title"] for i in dash["pending"]})
        # Override OFF: old course visible again (stored, not deleted).
        service.update_settings(UserSettings(current_courses_only=False),
                                "student-1")
        self.assertEqual(len(service.list_subjects("student-1")), 8)
        self.assertIn("Old task",
                      {i["title"] for i in service.assignments(NOW, user_id="student-1")})

    def test_unrecognised_index_page_raises_not_zero(self):
        course = MoodleCourse(53517, COURSES[0][1])
        login_page = ('<html><form><input name="username">'
                      '<input name="password" type="password"></form></html>')
        with self.assertRaises(ValueError):
            parse_index_page(login_page, kind="assignment", course=course, now=NOW)
        # Genuine empty state is recognised as zero, not an error.
        items, warnings = parse_index_page(
            "<p>There are no quizzes in this course</p>",
            kind="quiz", course=course, now=NOW)
        self.assertEqual(items, [])

    def test_header_and_date_variants_and_quiz_grade(self):
        course = MoodleCourse(53517, COURSES[0][1])
        body = ("<table><tr><th>Section</th><th>Quiz name</th>"
                "<th>Closes</th><th>Grade</th></tr>"
                '<tr><td>W1</td><td><a href="https://lms.superior.edu.pk/mod/quiz/view.php?id=42">Quiz 9</a></td>'
                "<td>20 Dec 2026, 11:59 PM</td><td>8.00</td></tr></table>")
        items, _ = parse_index_page(body, kind="quiz", course=course, now=NOW)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].status, "submitted")  # grade present
        self.assertIsNotNone(parse_moodle_date("Friday 25 December 2026 1:00 PM"))

    def test_courses_html_single_quotes(self):
        body = ("<a href='https://lms.superior.edu.pk/course/view.php?id=53517'>"
                + COURSES[0][1] + "</a>")
        courses = parse_courses_html(body)
        self.assertEqual([c.course_id for c in courses], [53517])

    def test_review_summary_warning_counts(self):
        flow, _service = self.make_flow()
        uni = portal_key("https://lms.superior.edu.pk:443")
        review = flow.start_scrape(
            "student-1", uni,
            "https://lms.superior.edu.pk/local/mycustomlogin/index.php",
            "student1", "simulated-secret")
        self.assertIn("7 current-term courses, 18 assignments, 18 quizzes",
                      review.warnings[0])


if __name__ == "__main__":
    unittest.main()
