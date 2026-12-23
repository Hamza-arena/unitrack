"""Phase 2 pairing regressions using simulated portals only."""
import urllib.parse
import unittest

from test_portal_scraper import (
    FAKE_CREDENTIAL, FakePortal, CountingGenerator, make,
)
from unitrack.portal_scraper import PortalLoginError, ReviewError


class IdentityFake(FakePortal):
    def __init__(self, identities):
        super().__init__()
        self.identities = identities

    def request(self, method, url, *, data=None, headers=None):
        response = super().request(method, url, data=data, headers=headers)
        host = urllib.parse.urlsplit(url).hostname
        if (response.status == 200 and
                urllib.parse.urlsplit(response.url).path in
                ("/dashboard", "/assignments", "/attendance")):
            identity = self.identities.get(host)
            if identity:
                response.body = response.body.replace(
                    "<h1>Dashboard</h1>",
                    f"<h1>Dashboard</h1><p>Student ID {identity}</p>")
        return response


class PortalPairingPhase2Tests(unittest.TestCase):
    def setUp(self):
        self.service, _registry, self.fake, self.flow = make(
            fake=FakePortal(), generator=CountingGenerator())
        self.addCleanup(self.service.close)

    def form(self, student, url, **extra):
        return self.flow.start_from_form(student, {
            "uni_name": "Northgate University", "portal_url": url,
            "username": "student1", "password": FAKE_CREDENTIAL, **extra})

    def confirm(self, review):
        return self.flow.confirm_review(
            review.review_id, student_id=review.student_id,
            acknowledge_extracted=True)

    def test_one_portal_can_stay_one_portal(self):
        review = self.form("alice", "https://lms.northgate.example/login")
        self.confirm(review)
        state = self.flow.enrollment("alice")
        self.assertEqual(state["origins"], ["https://lms.northgate.example:443"])

    def test_non_superior_second_address_is_explicit_and_account_scoped(self):
        first = self.form("alice", "https://lms.northgate.example/login")
        self.confirm(first)
        second = self.form(
            "alice", "https://erp.northgate.example/login",
            pair_with_existing=True, confirm_same_university=True)
        self.assertEqual(second.paired_institution, first.uni_id)
        self.confirm(second)
        self.assertEqual(self.flow.enrollment("alice")["origins"], [
            "https://erp.northgate.example:443",
            "https://lms.northgate.example:443",
        ])

        other = self.form("bob", "https://erp.northgate.example/login")
        self.confirm(other)
        self.assertEqual(self.flow.enrollment("bob")["origins"],
                         ["https://erp.northgate.example:443"])

    def test_failed_second_login_keeps_first_import(self):
        first = self.form("alice", "https://lms.northgate.example/login")
        self.confirm(first)
        with self.assertRaises(PortalLoginError):
            self.form("alice", "https://erp.northgate.example/login",
                      password="wrong", pair_with_existing=True,
                      confirm_same_university=True)
        self.assertEqual(self.flow.enrollment("alice")["origins"],
                         ["https://lms.northgate.example:443"])
        self.assertEqual(len(self.service.list_subjects("alice")), 3)

    def test_mismatched_student_ids_stop_before_second_import(self):
        self.service.close()
        self.service, _registry, self.fake, self.flow = make(
            fake=IdentityFake({"lms.northgate.example": "NG-001",
                               "erp.northgate.example": "NG-999"}),
            generator=CountingGenerator())
        self.addCleanup(self.service.close)
        first = self.form("alice", "https://lms.northgate.example/login")
        self.confirm(first)
        second = self.form("alice", "https://erp.northgate.example/login",
                           pair_with_existing=True, confirm_same_university=True)
        with self.assertRaises(ReviewError):
            self.confirm(second)
        self.assertEqual(self.flow.enrollment("alice")["origins"],
                         ["https://lms.northgate.example:443"])


if __name__ == "__main__":
    unittest.main()
