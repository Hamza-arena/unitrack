"""Two different portal layouts, one backend: the adapter-boundary proof.

Layout A and Layout B carry the same truth in different shapes.  Each
parser is layout-specific (that part of Hamza's worry is correct); the
backend after parsing is shared, so both dashboards must agree exactly.
A page matching neither layout must fail loudly before import and leave
previously stored data untouched.
"""
import unittest
from datetime import datetime, timezone
from pathlib import Path

from unitrack.portal_parsers import AdapterLayoutError, parse_portal_a, parse_portal_b
from unitrack.service import UniTrackService

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
NOW = datetime(2026, 12, 21, 6, 56, tzinfo=timezone.utc)  # 11:56 PKT


def load(name: str) -> str:
    return (EXAMPLES / name).read_text(encoding="utf-8")


def dashboard_for(snapshot) -> dict:
    service = UniTrackService(":memory:", clock=lambda: NOW)
    try:
        service.import_snapshot(snapshot, now=NOW)
        return service.dashboard(now=NOW)
    finally:
        service.close()


def comparable(dash: dict) -> dict:
    """Dashboard minus fields that legitimately differ per source."""
    return {
        "counts": dash["counts"],
        "pending": [(i["title"], i["subject_name"], i["deadline_utc"], i["status"])
                    for i in dash["pending"]],
        "attendance": [(r["subject_name"], r["total_classes"], r["present_classes"],
                        r["state"]) for r in dash["attendance"]],
    }


class PortalParserProofTests(unittest.TestCase):
    def test_both_layouts_produce_the_same_dashboard(self):
        dash_a = dashboard_for(parse_portal_a(load("portal_a.html")))
        dash_b = dashboard_for(parse_portal_b(load("portal_b.html")))
        self.assertEqual(comparable(dash_a), comparable(dash_b))

    def test_numbers_are_the_portal_numbers(self):
        dash = dashboard_for(parse_portal_b(load("portal_b.html")))
        by_name = {r["subject_name"]: r for r in dash["attendance"]}
        # Layout B never prints "present": 20 held - 2 absent = 18.
        self.assertEqual(by_name["Data Structures"]["present_classes"], 18)
        self.assertEqual(by_name["Artificial Intelligence"]["present_classes"], 12)
        self.assertEqual(by_name["Calculus"]["present_classes"], 13)
        self.assertEqual(by_name["Data Structures"]["state"], "safe")
        self.assertEqual(by_name["Artificial Intelligence"]["state"], "warning")
        self.assertEqual(by_name["Calculus"]["state"], "short")
        # Nearest deadline first, submitted item not pending.
        self.assertEqual([i["title"] for i in dash["pending"]],
                         ["Linked List Lab", "Search Algorithms Quiz"])

    def test_wrong_layout_parser_fails_loudly(self):
        # Each parser on the other university's page: stuck, as Hamza said --
        # but it says so instead of importing garbage.
        with self.assertRaises(AdapterLayoutError):
            parse_portal_a(load("portal_b.html"))
        with self.assertRaises(AdapterLayoutError):
            parse_portal_b(load("portal_a.html"))

    def test_broken_layout_leaves_old_data_untouched(self):
        service = UniTrackService(":memory:", clock=lambda: NOW)
        try:
            service.import_snapshot(parse_portal_a(load("portal_a.html")), now=NOW)
            before = comparable(service.dashboard(now=NOW))
            broken = load("portal_a.html").replace(
                "<th>Total</th><th>Present</th>", "<th>Classes</th><th>Attended</th>")
            with self.assertRaises(AdapterLayoutError):
                parse_portal_a(broken)
            # Parse failed before import: dashboard is exactly as before.
            self.assertEqual(comparable(service.dashboard(now=NOW)), before)
        finally:
            service.close()

    def test_impossible_numbers_fail_loudly(self):
        broken = load("portal_b.html").replace(
            "<td>2</td><td>20</td><td>CS201</td>",
            "<td>25</td><td>20</td><td>CS201</td>")  # absent > held
        with self.assertRaises(AdapterLayoutError):
            parse_portal_b(broken)


if __name__ == "__main__":
    unittest.main()
