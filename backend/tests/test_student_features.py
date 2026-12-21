"""Local HTTP integration with two separate students and an injected fake portal."""
import json
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import test_first_run as fixtures
from test_portal_scraper import FAKE_CREDENTIAL, NOW, PORTAL
from unitrack.manual_import import CSV_TEMPLATE
from unitrack.service import UniTrackService


class StudentApi(unittest.TestCase):
    call = fixtures.FirstRunApiTests.call
    tearDown = fixtures.FirstRunApiTests.tearDown

    def setUp(self):
        fixtures.FirstRunApiTests.setUp(self)
        self.auth = self.server.RequestHandlerClass.auth
        self.auth.iterations = 1000
        self.a, self.b = [self.call("POST", "/auth/signup", {
            "email": name+"@example.com", "password": "Testing123!"})[1]["token"]
            for name in ("alice", "bob")]

    def post(self, path, body, token=None, status=200):
        code, result = self.call("POST", path, body, token or self.a)
        self.assertEqual(code, status, result)
        return result

    def get(self, path, token=None):
        code, result = self.call("GET", path, token=token or self.a)
        self.assertEqual(code, 200, result)
        return result

    def accept(self, rid, token=None, status=200):
        return self.post("/portal/scrape/confirm", {
            "review_id": rid, "acknowledge_extracted": True}, token, status)

    def subject(self):
        return self.post("/subjects", {"name": "Robotics", "code": "RO1"}, status=201)["id"]

    def task(self, sid, hours):
        return {"subject_id": sid, "title": "Lab", "kind": "quiz",
                "deadline": (NOW+timedelta(hours=hours)).isoformat()}

    def test_manual_dashboard_then_portal(self):
        sid = self.subject()
        self.post("/work-items", self.task(sid, 5), status=201)
        self.post("/attendance", {"subject_id": sid, "present_classes": 18,
                                  "total_classes": 20}, status=201)
        self.assertEqual(self.get("/dashboard")["attendance"][0]["can_miss"], 4)
        self.assertEqual(self.get("/assignments")["items"][0]["source"], "manual")
        review = self.post("/portal/scrape", {"uni_id": "fake-uni", "portal_url": PORTAL,
                           "username": "student1", "password": FAKE_CREDENTIAL})["review"]
        self.accept(review["review_id"])
        self.assertEqual(len(self.get("/subjects")["subjects"]), 4)
        self.assertEqual(len(self.get("/assignments")["items"]), 5)
        self.assertFalse(self.get("/subjects", self.b)["subjects"])

    def test_challenge_returns_manual_route_without_login_or_enrollment(self):
        fake = self.server.RequestHandlerClass.portal_flow.transport
        fake.captcha = True
        result = self.post("/portal/scrape", {"uni_id": "test-uni", "portal_url": PORTAL,
                           "username": "student1", "password": FAKE_CREDENTIAL})
        self.assertEqual(result["route"], "manual")
        self.assertNotIn("review", result)
        self.assertNotIn(FAKE_CREDENTIAL, str(result))
        self.assertIsNone(self.get("/portal/enrollment")["university"])
        self.assertEqual([m for m, _, _ in fake.requests], ["GET"])

    def test_field_errors_and_ownership(self):
        sid = self.subject()
        for path, body, field in [
            ("/subjects", {}, "name"), ("/subjects", {"name": "Other", "code": "ro1"}, "duplicate"),
            ("/subjects", {"name": "robotics"}, "duplicate"),
            ("/subjects", {"name": "X", "id": sid}, "id"),
            ("/subjects", {"name": "X", "user_id": "other"}, "user_id"),
            ("/work-items", dict(self.task(sid, 2), deadline="no"), "deadline"),
            ("/work-items", dict(self.task(sid, 2), source="other"), "source"),
            ("/attendance", {"subject_id": sid, "total_classes": True}, "total_classes"),
            ("/attendance", {"subject_id": sid, "total_classes": 2, "present_classes": 3}, "present_classes")]:
            self.assertEqual(self.post(path, body, status=400)["field"], field)
        self.post("/work-items", self.task(sid, 2), self.b, 400)
        self.post("/attendance", {"subject_id": sid, "total_classes": 2, "present_classes": 1},
                  self.b, 400)
        self.assertEqual(self.get("/attendance")["subjects"][0]["total_classes"], 0)

    def upload(self, text=CSV_TEMPLATE, fmt="csv", status=200):
        return self.post("/manual/import", {"format": fmt, "content": text}, status=status)

    def test_csv_dedupe_reject_and_confirmation_owner(self):
        self.assertEqual(self.get("/manual/template")["csv"], CSV_TEMPLATE)
        review = self.upload(CSV_TEMPLATE+CSV_TEMPLATE.splitlines(True)[2])["review"]
        self.assertEqual(review["counts"], {"subjects": 1, "work_items": 1, "attendance": 1})
        self.assertEqual(review["attendance"][0]["absent_classes"], 2)
        rid = review["review_id"]
        self.accept(rid, self.b, 409)
        self.post("/portal/scrape/reject", {"review_id": rid}, self.b, 409)
        self.assertFalse(self.get("/subjects")["subjects"])
        self.post("/portal/scrape/reject", {"review_id": rid})
        self.accept(rid, status=409)
        self.assertFalse(self.get("/subjects")["subjects"])
        for _ in range(2):
            self.accept(self.upload()["review"]["review_id"])
        self.assertEqual(len(self.get("/assignments")["items"]), 1)
        self.assertIsNone(self.get("/portal/enrollment")["university"])

    def test_json_review_and_formula_guard(self):
        row = {"name": "=formula", "external_id": "js"}
        review = self.upload(json.dumps({"subjects": [row, row]}), "json")["review"]
        self.assertEqual(review["subjects"][0]["name"], "'=formula")
        self.assertFalse(self.get("/subjects")["subjects"])
        self.accept(review["review_id"])
        self.assertEqual(len(self.get("/subjects")["subjects"]), 1)

    def test_bad_imports_and_limits(self):
        for text in ["{", "{}", '{"subjects":[null]}', '{"subjects":true}',
                     json.dumps({"subjects": [{}]*5001})]:
            self.upload(text, "json", 400)
        for text in ["bad", 'record_type,name\nsubject,"', CSV_TEMPLATE+"subject,CS201,,Other,,,,,,\n"]:
            self.upload(text, status=400)
        self.upload("x"*1000001, status=413)
        self.assertEqual(self.upload(CSV_TEMPLATE+"\n"*70000)["review"]["counts"]["subjects"], 1)
        self.assertEqual(self.call("POST", "/subjects", {"name": "x"*70000}, self.a)[0], 413)

    def test_inbox_read_after_display_dedupe_and_isolation(self):
        sid = self.subject()
        self.post("/work-items", self.task(sid, 2), status=201)
        path = "/notifications/due"
        inbox = self.get(path+"?mark_sent=true")
        self.assertEqual(inbox["unread_count"], 1)
        note = inbox["notifications"][0]
        self.assertIn("3-hour", note["title"])
        body = {"keys": [note["dedupe_key"]]}
        mark = "/notifications/mark-sent"
        self.assertEqual(self.post(mark, body, self.b)["marked"], 0)
        self.assertEqual(self.get(path), inbox)
        self.assertEqual(self.post(mark, body)["marked"], 1)
        self.assertEqual(self.post(mark, body)["marked"], 0)
        self.assertFalse(self.get(path)["notifications"])
        self.post("/work-items", self.task(sid, -2), status=201)
        self.post("/attendance", {"subject_id": sid, "total_classes": 20, "present_classes": 10},
                  status=201)
        self.assertEqual({n["kind"] for n in self.get(path)["notifications"]},
                         {"attendance_warning", "deadline_missed"})

    def test_new_item_alert_only_from_confirmed_diff(self):
        for i in range(2):
            rid = self.upload()["review"]["review_id"]
            self.assertEqual(self.get("/notifications/due")["unread_count"], 0)
            self.accept(rid)
            notes = self.get("/notifications/due")["notifications"]
            self.assertEqual([n["kind"] for n in notes], ["new_item"] if not i else [])
            self.post("/notifications/mark-sent", {"keys": [n["dedupe_key"] for n in notes]})

    def test_no_frontend_reminder_algorithm(self):
        self.assertNotIn("freshQuiz", fixtures.APP)
        self.assertNotIn("hrs<=3", fixtures.APP)
        self.assertIn("/notifications/mark-sent", fixtures.APP)

    def test_events_same_account_second_login_crud_and_isolation(self):
        data = {"title": "Review", "starts_at": "2027-02-04T00:01:00+05:00", "detail": "Room 5"}
        event = self.post("/events", data, status=201)
        self.assertEqual(event["starts_at"], "2027-02-03T19:01:00+00:00")
        route = "/events/"+event["id"]
        key = self.post("/auth/login", {"email": "alice@example.com",
                                      "password": "Testing123!"})["token"]
        self.assertEqual(self.get("/events", key)["events"], [event])
        self.assertFalse(self.get("/events", self.b)["events"])
        self.assertEqual(self.call("PUT", route, data, self.b)[0], 404)
        self.assertEqual(self.call("DELETE", route, token=self.b)[0], 404)
        self.post("/events", dict(data, user_id="other"), status=400)
        self.post("/events", dict(data, starts_at="yesterday"), status=400)
        self.assertEqual(self.call("PUT", route, dict(data, title="Class"), key)[0], 200)
        self.assertEqual(self.get("/events")["events"][0]["title"], "Class")
        self.assertEqual(self.call("DELETE", route, token=key)[0], 200)
        self.assertFalse(self.get("/events")["events"])

    def test_admin_read_only_data_requires_admin_and_logs_view(self):
        self.subject()
        uid = self.auth.authenticate(self.a).id
        url = f"/admin/users/{uid}/data"
        self.assertEqual(self.call("GET", url, token=self.b)[0], 403)
        self.auth.ensure_demo_accounts()
        admin, key, _ = self.auth.login("admin@unitrack.local", "ChangeMe123!", "local")
        self.auth.change_password(admin, "ChangeMe123!", "Testing456!", keep_token=key)
        data = self.get(url, key)
        self.assertEqual(data["counts"]["subjects"], 1)
        self.assertEqual(data["subjects"][0]["name"], "Robotics")
        audit = self.service.storage.list_audit("admin.user_data_viewed")
        self.assertEqual(audit[0]["detail"]["target"], uid)
        self.assertEqual(audit[0]["actor"], admin.id)
        self.post(url, {}, key, 404)


class MigrationTests(unittest.TestCase):
    def test_v3_fixture_preserved_on_repeated_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"existing.db"
            conn = sqlite3.connect(path)
            conn.executescript("""
                CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO metadata VALUES('schema_version','3');
                CREATE TABLE subjects(user_id TEXT, id TEXT, name TEXT, code TEXT, teacher TEXT,
                                      source TEXT, external_id TEXT, PRIMARY KEY(user_id,id));
                INSERT INTO subjects VALUES('kept','cs','Robotics',NULL,NULL,'manual',NULL);
                CREATE TABLE notification_log(user_id TEXT,dedupe_key TEXT,kind TEXT,title TEXT,
                    body TEXT,fired_at_utc TEXT,PRIMARY KEY(user_id,dedupe_key));
                INSERT INTO notification_log VALUES('kept','existing','new_item','A','B','2026-01-01');
            """)
            conn.close()
            for _ in range(2):
                service = UniTrackService(path)
                try:
                    self.assertEqual(service.storage.get_metadata("schema_version"), "4")
                    self.assertEqual(service.events("kept"), [])
                    self.assertEqual(service.list_subjects("kept")[0].name, "Robotics")
                    self.assertEqual(service.storage.sent_notification_keys("kept"), {"existing"})
                    self.assertFalse(service.storage.read_all("PRAGMA foreign_key_check"))
                finally:
                    service.close()
