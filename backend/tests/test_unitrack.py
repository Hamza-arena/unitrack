import json
import sys
import threading
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack import (  # noqa: E402
    AttendanceRecord, SampleAdapter, Subject, UniTrackService, UserSettings,
    ValidationError, WorkItem, can_miss_classes, classes_needed_if_short,
    effective_status, summarise_attendance,
)
from unitrack.adapters import SourceSnapshot, SourceSubject, SourceWorkItem  # noqa: E402
from unitrack.http_api import make_server  # noqa: E402
from unitrack.models import AttendanceState, WorkStatus  # noqa: E402

PKT = ZoneInfo("Asia/Karachi")
# Monday 2026-12-21 09:00 PKT
NOW = datetime(2026, 12, 21, 9, 0, tzinfo=PKT)


def make_service(now=NOW):
    return UniTrackService(":memory:", clock=lambda: now)


def seed_subject(service, sid="cs", name="Data Structures"):
    return service.add_subject(Subject(id=sid, name=name))


class CalculatorTests(unittest.TestCase):
    def test_spec_example(self):
        self.assertEqual(can_miss_classes(20, 18, 0.75), 4)

    def test_needed_formula_matches_3t_minus_4p(self):
        for total, present in [(20, 13), (16, 11), (10, 0), (7, 5), (100, 74)]:
            self.assertEqual(classes_needed_if_short(total, present, 0.75),
                             max(0, 3 * total - 4 * present))

    def test_general_threshold(self):
        # 80%: P=18,T=20 -> floor(22.5-20)=2 ; short P=15 -> ceil((16-15)/.2)=5
        self.assertEqual(can_miss_classes(20, 18, 0.80), 2)
        self.assertEqual(classes_needed_if_short(20, 15, 0.80), 5)

    def test_edge_zero_total(self):
        self.assertEqual(can_miss_classes(0, 0), 0)
        self.assertEqual(classes_needed_if_short(0, 0), 0)
        summary = summarise_attendance(
            AttendanceRecord("s", 0, 0), UserSettings())
        self.assertIsNone(summary.percentage)
        self.assertEqual(summary.state, AttendanceState.UNKNOWN)

    def test_edge_perfect_and_zero_present(self):
        self.assertEqual(can_miss_classes(12, 12), 4)
        self.assertEqual(classes_needed_if_short(10, 0), 30)
        self.assertEqual(can_miss_classes(10, 0), 0)

    def test_exact_boundary(self):
        # Exactly 75%: cannot miss any, needs none, state Warning.
        self.assertEqual(can_miss_classes(16, 12), 0)
        self.assertEqual(classes_needed_if_short(16, 12), 0)
        summary = summarise_attendance(AttendanceRecord("s", 16, 12), UserSettings())
        self.assertEqual(summary.percentage, 75.0)
        self.assertEqual(summary.state, AttendanceState.WARNING)

    def test_already_short(self):
        summary = summarise_attendance(AttendanceRecord("s", 20, 13), UserSettings())
        self.assertEqual(summary.state, AttendanceState.SHORT)
        self.assertEqual(summary.classes_needed, 8)
        self.assertEqual(summary.can_miss, 0)

    def test_safe_and_warning_bands(self):
        safe = summarise_attendance(AttendanceRecord("s", 20, 19), UserSettings())
        self.assertEqual(safe.state, AttendanceState.SAFE)
        warn = summarise_attendance(AttendanceRecord("s", 20, 15), UserSettings())
        self.assertEqual(warn.state, AttendanceState.WARNING)  # exactly 75

    def test_invalid_counts(self):
        for total, present in [(10, 11), (-1, 0), (10, -1), (10.5, 5), (True, 1)]:
            with self.assertRaises(ValidationError):
                can_miss_classes(total, present)  # type: ignore[arg-type]

    def test_invalid_thresholds(self):
        for threshold in (0, 1, 1.5, -0.5, "abc"):
            with self.assertRaises(ValidationError):
                can_miss_classes(20, 18, threshold)  # type: ignore[arg-type]
            with self.assertRaises(ValidationError):
                UserSettings(attendance_threshold=threshold)  # type: ignore[arg-type]

    def test_absent_derivation_and_validation(self):
        record = AttendanceRecord("s", 20, 18)
        self.assertEqual(record.absent_classes, 2)
        with self.assertRaises(ValidationError):
            AttendanceRecord("s", 20, 18, absent_classes=5)
        with self.assertRaises(ValidationError):
            AttendanceRecord("s", 20, 21)


class StatusTests(unittest.TestCase):
    def item(self, deadline, status="pending"):
        return WorkItem(id="i1", subject_id="cs", title="Lab", kind="assignment",
                        deadline=deadline, status=status)

    def test_pending_becomes_missed_after_deadline(self):
        item = self.item(NOW - timedelta(seconds=1))
        self.assertEqual(effective_status(item, NOW), WorkStatus.MISSED)

    def test_exact_deadline_still_pending(self):
        self.assertEqual(effective_status(self.item(NOW), NOW), WorkStatus.PENDING)

    def test_submitted_never_missed(self):
        item = self.item(NOW - timedelta(days=3), status="submitted")
        self.assertEqual(effective_status(item, NOW), WorkStatus.SUBMITTED)

    def test_naive_deadline_rejected(self):
        with self.assertRaises(ValidationError):
            self.item(datetime(2026, 12, 22, 9, 0))

    def test_timezone_equivalent_deadlines(self):
        # 09:00 PKT == 04:00 UTC; both must behave identically.
        pkt_item = self.item(datetime(2026, 12, 21, 9, 0, tzinfo=PKT))
        utc_item = self.item(datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc))
        self.assertEqual(pkt_item.deadline, utc_item.deadline)
        self.assertEqual(effective_status(pkt_item, NOW), WorkStatus.PENDING)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.service = make_service()
        seed_subject(self.service)
        seed_subject(self.service, "ai", "Artificial Intelligence")

    def tearDown(self):
        self.service.close()

    def add(self, iid, deadline, status="pending", subject="cs", kind="assignment"):
        return self.service.add_work_item(WorkItem(
            id=iid, subject_id=subject, title=f"Task {iid}", kind=kind,
            deadline=deadline, status=status))

    def test_nearest_deadline_first(self):
        self.add("late", NOW + timedelta(days=3))
        self.add("soon", NOW + timedelta(hours=2))
        self.add("mid", NOW + timedelta(days=1))
        pending = self.service.dashboard(NOW)["pending"]
        self.assertEqual([p["id"] for p in pending], ["soon", "mid", "late"])

    def test_today_week_overdue_buckets(self):
        self.add("today", NOW + timedelta(hours=5))
        self.add("sunday", NOW + timedelta(days=6))       # Sunday, same ISO week
        self.add("nextweek", NOW + timedelta(days=8))     # next week
        self.add("overdue", NOW - timedelta(hours=1))
        self.add("done", NOW + timedelta(hours=1), status="submitted")
        dash = self.service.dashboard(NOW)
        self.assertEqual([p["id"] for p in dash["today"]], ["today"])
        self.assertEqual([p["id"] for p in dash["this_week"]], ["sunday"])
        self.assertEqual([p["id"] for p in dash["overdue"]], ["overdue"])
        self.assertEqual(dash["counts"], {"pending": 3, "submitted": 1, "missed": 1})

    def test_time_remaining_and_local_deadline(self):
        self.add("soon", NOW + timedelta(hours=2, minutes=30))
        view = self.service.dashboard(NOW)["pending"][0]
        self.assertEqual(view["seconds_remaining"], 9000)
        self.assertEqual(view["time_remaining"], "2h 30m")
        self.assertIn("+05:00", view["deadline_local"])

    def test_attendance_unknown_subject_included(self):
        report = self.service.attendance_report()
        self.assertEqual(len(report), 2)
        self.assertTrue(all(r["state"] == "unknown" for r in report))

    def test_last_updated_tracked(self):
        self.assertIsNotNone(self.service.dashboard(NOW)["last_updated_utc"])


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.service = make_service()
        seed_subject(self.service)

    def tearDown(self):
        self.service.close()

    def add(self, deadline, status="pending"):
        return self.service.add_work_item(WorkItem(
            id="i1", subject_id="cs", title="Lab", kind="quiz",
            deadline=deadline, status=status))

    def test_one_day_and_three_hour_reminders(self):
        self.add(NOW + timedelta(hours=20))
        notes = self.service.due_notifications(NOW)
        kinds = [n.dedupe_key.split(":")[2] for n in notes]
        self.assertEqual(kinds, ["86400"])  # only 1-day moment passed
        later = NOW + timedelta(hours=18)
        notes = self.service.due_notifications(later)
        self.assertEqual(len(notes), 2)  # both moments passed, neither sent

    def test_dedupe_after_mark_sent(self):
        self.add(NOW + timedelta(hours=2))
        first = self.service.due_notifications(NOW, mark_sent=True)
        self.assertEqual(len(first), 2)
        self.assertEqual(self.service.due_notifications(NOW), [])

    def test_no_reminder_before_window_or_for_submitted(self):
        self.add(NOW + timedelta(days=5))
        self.assertEqual(self.service.due_notifications(NOW), [])
        service2 = make_service()
        seed_subject(service2)
        service2.add_work_item(WorkItem(
            id="x", subject_id="cs", title="Done", kind="assignment",
            deadline=NOW + timedelta(hours=1), status="submitted"))
        self.assertEqual(service2.due_notifications(NOW), [])
        service2.close()

    def test_missed_notification_once(self):
        self.add(NOW - timedelta(hours=1))
        notes = self.service.due_notifications(NOW, mark_sent=True)
        self.assertEqual([n.kind for n in notes], ["deadline_missed"])
        self.assertEqual(self.service.due_notifications(NOW), [])

    def test_attendance_warning_dedupe_and_refire_on_change(self):
        self.service.set_attendance(AttendanceRecord("cs", 20, 13))  # short
        notes = self.service.due_notifications(NOW, mark_sent=True)
        self.assertEqual([n.kind for n in notes], ["attendance_warning"])
        self.assertIn("next 8", notes[0].body)
        self.assertEqual(self.service.due_notifications(NOW), [])
        self.service.set_attendance(AttendanceRecord("cs", 21, 13))  # changed
        self.assertEqual(len(self.service.due_notifications(NOW)), 1)

    def test_safe_attendance_no_warning(self):
        self.service.set_attendance(AttendanceRecord("cs", 20, 19))
        self.assertEqual(self.service.due_notifications(NOW), [])


class StorageAndImportTests(unittest.TestCase):
    def test_storage_roundtrip_file(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "unitrack.db")
            service = UniTrackService(path, clock=lambda: NOW)
            seed_subject(service)
            service.add_work_item(WorkItem(
                id="i1", subject_id="cs", title="Lab", kind="assignment",
                deadline=NOW + timedelta(days=1)))
            service.set_attendance(AttendanceRecord("cs", 20, 18))
            service.update_settings(UserSettings(attendance_threshold=0.8))
            service.close()

            reopened = UniTrackService(path, clock=lambda: NOW)
            self.assertEqual(reopened.get_settings().attendance_threshold, 0.8)
            dash = reopened.dashboard(NOW)
            self.assertEqual(dash["pending"][0]["title"], "Lab")
            self.assertEqual(dash["attendance"][0]["can_miss"], 2)  # 80% rule
            reopened.close()

    def test_sample_import_and_duplicate_import(self):
        service = make_service()
        first = service.sync(SampleAdapter(base_time=NOW), now=NOW)
        self.assertEqual((first.subjects_created, first.items_created), (3, 3))
        second = service.sync(SampleAdapter(base_time=NOW), now=NOW)
        self.assertEqual(second.items_created, 0)
        self.assertEqual(second.items_unchanged, 3)
        self.assertEqual(len(service.assignments(NOW)), 3)
        service.close()

    def test_import_diff_update_and_new_item_alert(self):
        service = make_service()
        service.sync(SampleAdapter(base_time=NOW), now=NOW)
        snapshot = SampleAdapter(base_time=NOW).fetch_snapshot()
        snapshot.work_items[0].title = "Linked List Lab (extended)"
        snapshot.work_items.append(SourceWorkItem(
            "a9", "AI-301", "New Assignment", "assignment", NOW + timedelta(days=4)))
        result = service.import_snapshot(snapshot, now=NOW)
        self.assertEqual(result.items_updated, 1)
        self.assertEqual(result.items_created, 1)
        notes = service.due_notifications(NOW, new_items=result.new_items)
        self.assertIn("new_item", [n.kind for n in notes])
        service.close()

    def test_import_validation_rejects_unknown_subject(self):
        service = make_service()
        snapshot = SourceSnapshot(
            source="lms",
            subjects=[SourceSubject("S1", "Subject One")],
            work_items=[SourceWorkItem("w1", "NOPE", "Task", "assignment",
                                       NOW + timedelta(days=1))],
        )
        with self.assertRaises(ValidationError):
            service.import_snapshot(snapshot, now=NOW)
        service.close()

    def test_import_validation_rejects_duplicates_and_bad_attendance(self):
        service = make_service()
        dup = SourceSnapshot(
            source="lms",
            subjects=[SourceSubject("S1", "One"), SourceSubject("S1", "Again")])
        with self.assertRaises(ValidationError):
            service.import_snapshot(dup, now=NOW)
        from unitrack.adapters import SourceAttendance
        bad = SourceSnapshot(
            source="erp", subjects=[SourceSubject("S1", "One")],
            attendance=[SourceAttendance("S1", total_classes=10, present_classes=11)])
        with self.assertRaises(ValidationError):
            service.import_snapshot(bad, now=NOW)
        service.close()

    def test_unknown_subject_manual_item_rejected(self):
        service = make_service()
        with self.assertRaises(ValidationError):
            service.add_work_item(WorkItem(
                id="i", subject_id="ghost", title="T", kind="quiz",
                deadline=NOW + timedelta(days=1)))
        service.close()


class HttpApiTests(unittest.TestCase):
    def test_http_roundtrip(self):
        service = make_service()
        server = make_server(service, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            token = {}

            def call(method, path, payload=None):
                data = json.dumps(payload).encode() if payload is not None else None
                headers = {"Content-Type": "application/json"}
                if token.get("value"):
                    headers["Authorization"] = "Bearer " + token["value"]
                req = urllib.request.Request(base + path, data=data, method=method,
                                             headers=headers)
                with urllib.request.urlopen(req, timeout=5) as response:
                    return response.status, json.loads(response.read())

            self.assertEqual(call("GET", "/health")[1]["ok"], True)
            _, auth = call("POST", "/auth/signup",
                           {"email": "student@example.com",
                            "password": "Password123", "display_name": "Student"})
            token["value"] = auth["token"]
            status, subject = call("POST", "/subjects", {"name": "Data Structures"})
            self.assertEqual(status, 201)
            status, _ = call("POST", "/attendance",
                             {"subject_id": subject["id"], "total_classes": 20, "present_classes": 18})
            self.assertEqual(status, 201)
            _, attendance = call("GET", "/attendance")
            self.assertEqual(attendance["subjects"][0]["can_miss"], 4)
            _, dashboard = call("GET", "/dashboard")
            self.assertIn("pending", dashboard)
        finally:
            server.shutdown()
            server.server_close()
            service.close()


if __name__ == "__main__":
    unittest.main()
