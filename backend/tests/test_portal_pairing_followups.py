"""Regression tests for the follow-up portal-pairing requirements."""
import tempfile
import unittest
from pathlib import Path

from test_portal_scraper import FAKE_CREDENTIAL, FakePortal, CountingGenerator, make
from unitrack.portal_scraper import PortalScraperError
from unitrack.portal_sync import PortalSync
from unitrack.portal_browser import university_id
from unitrack.service import UniTrackService


class PortalPairingFollowupTests(unittest.TestCase):
    def setUp(self):
        self.service, _registry, _fake, self.flow = make(
            fake=FakePortal(), generator=CountingGenerator())
        self.addCleanup(self.service.close)

    def form(self, student, url, **extra):
        data = {
            "uni_name": "Northgate University", "portal_url": url,
            "username": "student1", "password": FAKE_CREDENTIAL,
            **extra,
        }
        return self.flow.start_from_form(student, data)

    def confirm(self, review):
        return self.flow.confirm_review(
            review.review_id, student_id=review.student_id,
            acknowledge_extracted=True)

    def link_two(self, student="alice"):
        first = self.form(student, "https://lms.northgate.example/login")
        self.confirm(first)
        second = self.form(
            student, "https://erp.northgate.example/login",
            pair_with_existing=True, confirm_same_university=True)
        self.confirm(second)
        return first, second

    def test_confirmed_second_source_can_update_without_pair_flag(self):
        self.link_two()
        review = self.form("alice", "https://erp.northgate.example/login")
        self.assertEqual(review.portal_origin, "https://erp.northgate.example:443")

    def test_third_portal_is_rejected_before_login(self):
        self.link_two()
        with self.assertRaises(PortalScraperError):
            self.form("alice", "https://sis.northgate.example/login",
                      pair_with_existing=True, confirm_same_university=True)

    def test_second_link_requires_explicit_same_university_confirmation(self):
        first = self.form("alice", "https://lms.northgate.example/login")
        self.confirm(first)
        with self.assertRaises(PortalScraperError):
            self.form("alice", "https://erp.northgate.example/login",
                      pair_with_existing=True, confirm_same_university=False)

    def test_missing_student_id_is_a_review_warning(self):
        review = self.form("alice", "https://lms.northgate.example/login")
        self.assertTrue(any("identity could not be verified" in warning.casefold()
                            for warning in review.warnings))


class LocalPortalRestartTests(unittest.TestCase):
    def test_portal_links_survive_restart_for_both_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "profile.db")
            service = UniTrackService(path)
            try:
                sync = PortalSync(service, "alice")
                first = university_id("https://lms.northgate.example")
                second = university_id("https://erp.northgate.example")
                sample = (Path(__file__).resolve().parents[1] /
                          "examples/portal_c.html").read_text(encoding="utf-8")
                sync.preview(first, {"portal": sample})
                sync.confirm({"entry": "https://lms.northgate.example/",
                              "portal_origin": "https://lms.northgate.example"})
                sync.allow_pairing(second, confirm_same_university=True)
                sync.preview(second, {"portal": sample})
                sync.confirm({"entry": "https://erp.northgate.example/",
                              "portal_origin": "https://erp.northgate.example"})
            finally:
                service.close()

            reopened = UniTrackService(path)
            try:
                links = reopened.storage.linked_sources("alice", first)
                self.assertEqual(links, {first, second})
                self.assertEqual(reopened.storage.portal_link("alice", second)["origin"],
                                 "https://erp.northgate.example")
            finally:
                reopened.close()
