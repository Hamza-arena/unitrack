"""Integration of browser captures, versioned rules and dashboard updates."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.models import ValidationError
from unitrack.portal_browser import (
    academic_html, academic_path, discovery_paths, entry_address, portal_origin, university_id,
)
from unitrack.portal_sync import PortalSync
from unitrack.service import UniTrackService


SITE = university_id("https://lms.example.edu")
SAMPLE = (Path(__file__).resolve().parents[1] / "examples/portal_c.html").read_text(encoding="utf-8")


class BrowserSyncTests(unittest.TestCase):
    def setUp(self):
        self.service = UniTrackService()
        self.addCleanup(self.service.close)
        self.sync = PortalSync(self.service, "alice")

    def start(self):
        self.sync.preview(SITE, {"portal": SAMPLE})
        return self.sync.confirm()

    def test_login_remembers_only_public_entry_paths(self):
        origin = "https://lms.example.edu"
        self.assertEqual(entry_address(origin + "/Student/Login.aspx?ticket=temp#abc"),
                         origin + "/Student/Login.aspx")
        for path in ("/auth/callback/private", "/student/ID123", "/logout", "/login;session=x"):
            self.assertEqual(entry_address(origin + path), origin + "/")

    def test_only_direct_academic_links_are_eligible(self):
        self.assertTrue(academic_path("attendance", "/Student/MyAttendance.aspx"))
        self.assertTrue(academic_path("work", "/lms/assignments"))
        for path in ("/logout", "/delete/attendance", "/tasks?action=submit", "/../tasks",
                     "//other.example/tasks", "/tasks#submit", "/portal/checkout", "/search"):
            self.assertFalse(academic_path("work", path))
        links = [{"kind": "work", "path": "/tasks"}, {"kind": "work", "path": "/assignments"},
                 {"kind": "attendance", "path": "/attendance"}]
        self.assertEqual(discovery_paths({"kinds": ["work"], "links": links}), ["/attendance"])
        with self.assertRaisesRegex(ValidationError, "Multiple"):
            discovery_paths({"kinds": [], "links": links})

    def test_preview_confirmation_and_reuse(self):
        preview = self.sync.preview(SITE, {"p": SAMPLE})
        self.assertEqual(preview["tasks"][0][-1], "2026-12-28 23:59:00")
        self.assertFalse(preview["reused"])
        self.assertFalse(self.service.list_subjects())
        self.assertIsNone(self.sync.registry.latest(SITE))
        with self.assertRaises(ValidationError):
            self.sync.refresh(SITE, {"p": SAMPLE})
        self.assertEqual(self.sync.confirm()["items_created"], 3)
        with self.assertRaises(ValidationError):
            self.sync.confirm()
        next_session = PortalSync(self.service, "alice")
        self.assertTrue(next_session.preview(SITE, {"another": SAMPLE})["reused"])
        self.assertEqual(next_session.confirm()["items_unchanged"], 3)
        self.assertEqual(len(next_session.registry.list_versions(SITE)), 1)

    def test_only_known_profile_and_portal(self):
        self.start()
        for bad in ("http://lms.example", "file:///x", "https://x:y@example.org", "javascript:alert(1)"):
            with self.assertRaises(ValidationError):
                portal_origin(bad)
        with self.assertRaises(ValidationError):
            PortalSync(self.service, "bob")
        with self.assertRaises(ValidationError):
            self.sync.preview("other-uni", {"page": SAMPLE})
        with self.assertRaises(ValidationError):
            self.sync.refresh("other-uni", {"page": SAMPLE})

    def test_invalid_or_partial_refresh_preserves_data(self):
        self.start()
        before = self.service.storage.last_updated()
        for bad in (SAMPLE.replace(">21<", ">30<"), SAMPLE.replace("Open", "maybe"),
                    SAMPLE + "<p>Enter OTP</p>", SAMPLE.replace("ng-1", "ng-2"),
                    SAMPLE.replace("ng-1", "unknown")):
            with self.assertRaises(ValidationError):
                self.sync.refresh(SITE, {"page": bad})
            self.assertEqual(before, self.service.storage.last_updated())
            self.assertEqual(len(self.service.assignments()), 3)

    def test_new_layout_requires_second_review(self):
        self.start()
        changed = SAMPLE.replace("Classes Held", "Total Lectures")
        with self.assertRaisesRegex(ValidationError, "layout"):
            self.sync.refresh(SITE, {"p": changed})
        self.assertTrue(self.sync.registry.regeneration_needed(SITE))
        self.sync.preview(SITE, {"p": changed})
        self.assertEqual(self.sync.confirm()["items_unchanged"], 3)
        self.assertEqual(self.sync.registry.active_adapter(SITE).version, 2)

    def test_history_is_preserved_after_confirming_a_new_view(self):
        self.start()
        newer = {"portal": SAMPLE.replace("ng-1", "ng-4")}
        preview = self.sync.preview(SITE, newer)
        self.assertTrue(any("absent from this view" in n for n in preview["notes"]))
        self.sync.confirm()
        self.assertEqual(self.sync.refresh(SITE, newer)["items_unchanged"], 3)
        self.assertEqual(len(self.service.assignments()), 4)

    def test_ambiguous_dates_and_extension_without_id(self):
        def pages(date):
            return {"tasks": academic_html([[["Module", "Quiz title", "Due on"],
                                            ["CS101", "Safety & data", date]]])}
        sample = pages("03/04/2027 9:20 PM")
        with self.assertRaisesRegex(ValidationError, "Ambiguous"):
            self.sync.preview(SITE, sample)
        result = self.sync.preview(SITE, sample, date_order="mdy")
        self.assertEqual(result["tasks"][0][2], "quiz")
        self.assertEqual(result["tasks"][0][-1], "2027-03-04 21:20:00")
        self.sync.confirm()
        update = self.sync.refresh(SITE, pages("04/15/2027 9:20 PM"))
        self.assertEqual(update["items_updated"], 1)
        self.assertEqual(len(self.service.assignments()), 1)

    def test_inconsistent_counts_and_duplicate_rows(self):
        with self.assertRaisesRegex(ValidationError, "percentage"):
            academic_html([[["Course","Held","Attended","Percentage"],["DS","10","8","75%"]]])
        with self.assertRaisesRegex(ValidationError, "add up"):
            self.sync.preview(SITE, {"p": academic_html([[["Course","Held","Present","Absent"],
                                                         ["DS","10","7","1"]]])})
        with self.assertRaisesRegex(ValidationError, "duplicate"):
            self.sync.preview(SITE, {"p": academic_html([[["Course","Held","Present"],
                                                         ["DS","10","8"],["DS","10","8"]]])})

    def test_atomic_if_import_fails_after_activation(self):
        self.sync.preview(SITE, {"p": SAMPLE})
        with patch.object(self.service.storage, "record_sync_run", side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                self.sync.confirm()
        self.assertFalse(self.service.list_subjects())
        self.assertIsNone(self.service.bound_student)
        self.assertIsNone(self.sync.registry.latest(SITE))
        self.assertEqual(self.start()["items_created"], 3)
