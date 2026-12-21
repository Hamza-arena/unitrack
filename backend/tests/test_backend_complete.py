"""Tests for registry, generation pipeline, sync engine, manual import,
security boundaries and the new-university onboarding loop."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unitrack.fingerprint import fingerprint, layout_changed
from unitrack.generation import (
    MockAIGenerator, detect_captcha_otp, validate_config_against_sample,
)
from unitrack.manual_import import (
    CSV_TEMPLATE, OcrNotConfigured, import_csv, import_json,
    parse_ocr_attendance_text,
)
from unitrack.models import ValidationError
from unitrack.onboarding import run_onboarding_demo
from unitrack.parser_config import infer_parser_config, run_parser_config
from unitrack.portal_parsers import AdapterLayoutError
from unitrack.registry import AdapterRegistry, normalise_uni_id
from unitrack.security import (
    DictCredentialStore, UnsafeGeneratedCode, assert_no_credentials,
    run_generated_parser, validate_generated_code,
)
from unitrack.service import UniTrackService
from unitrack.sync_engine import (
    SyncEngine, TransientFetchError, backoff_seconds, next_sync_due,
)

ROOT = Path(__file__).resolve().parents[1]
PORTAL_A = (ROOT / "examples" / "portal_a.html").read_text(encoding="utf-8")
PORTAL_B = (ROOT / "examples" / "portal_b.html").read_text(encoding="utf-8")
PORTAL_C = (ROOT / "examples" / "portal_c.html").read_text(encoding="utf-8")
NOW = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)

CAPTCHA_PAGE = """<html><body><form>
<label>Username</label><input name="username">
<label>Password</label><input name="password" type="password">
<div class="g-recaptcha"></div><p>Please complete the captcha</p>
</form></body></html>"""


def make():
    service = UniTrackService(":memory:", clock=lambda: NOW)
    registry = AdapterRegistry(service.storage, clock=lambda: NOW)
    return service, registry


class FakeFetcher:
    def __init__(self, pages=None, failures=0):
        self.pages = pages or {"portal": PORTAL_C}
        self.failures = failures
        self.calls = []

    def fetch_pages(self, uni_id, session_handle):
        self.calls.append((uni_id, session_handle))
        if self.failures:
            self.failures -= 1
            raise TransientFetchError("network timeout")
        return dict(self.pages)


def onboard_active(registry, uni="northgate-university", html=PORTAL_C):
    if registry.student_uni("s1") is None:
        registry.enroll("s1", uni)
    result = registry.onboard_university(uni, {"portal": html}, actor="s1")
    assert result.status == "pending_confirmation", result.to_dict()
    registry.confirm(uni, result.version, actor="s1", acknowledge_extracted=True)
    return result


class FingerprintTests(unittest.TestCase):
    def test_data_change_is_not_layout_change(self):
        changed = PORTAL_C.replace("UML Diagrams", "New Task").replace(
            "<td>21</td>", "<td>22</td>")
        self.assertFalse(layout_changed(fingerprint(PORTAL_C), changed))

    def test_header_change_is_layout_change(self):
        changed = PORTAL_C.replace("Due Date", "Submission Window")
        self.assertTrue(layout_changed(fingerprint(PORTAL_C), changed))

    def test_column_reorder_is_layout_change(self):
        changed = PORTAL_C.replace(
            "<th>Classes Held</th><th>Classes Attended</th>",
            "<th>Classes Attended</th><th>Classes Held</th>")
        self.assertTrue(layout_changed(fingerprint(PORTAL_C), changed))


class InferenceTests(unittest.TestCase):
    def test_infers_new_university_layout_c(self):
        config = infer_parser_config(PORTAL_C, source="northgate")
        snap = run_parser_config(config, PORTAL_C)
        self.assertEqual({s.external_id for s in snap.subjects}, {"SE-401", "DB-302"})
        self.assertEqual(len(snap.work_items), 3)
        att = {a.subject_external_id: (a.total_classes, a.present_classes)
               for a in snap.attendance}
        self.assertEqual(att, {"SE-401": (24, 21), "DB-302": (24, 17)})
        kinds = {i.title: i.kind for i in snap.work_items}
        self.assertEqual(kinds["Normalization Quiz"], "quiz")
        self.assertEqual(kinds["SRS Document"], "assignment")

    def test_infers_layout_b_tables(self):
        config = infer_parser_config(PORTAL_B, source="portal-b")
        snap = run_parser_config(config, PORTAL_B)
        self.assertEqual(len(snap.work_items), 3)
        self.assertEqual(len(snap.attendance), 3)

    def test_card_layout_a_via_config(self):
        config = infer_parser_config(PORTAL_A, source="portal-a")
        self.assertTrue(config.card_mode)
        snap = run_parser_config(config, PORTAL_A)
        self.assertEqual(len(snap.subjects), 3)

    def test_unrecognisable_page_refused(self):
        with self.assertRaises(AdapterLayoutError):
            infer_parser_config("<html><body><p>Hello</p></body></html>",
                                source="nowhere")

    def test_config_roundtrip_json(self):
        config = infer_parser_config(PORTAL_C, source="northgate")
        from unitrack.parser_config import ParserConfig
        clone = ParserConfig.from_dict(config.to_dict())
        self.assertEqual(run_parser_config(clone, PORTAL_C).subjects[0].external_id,
                         run_parser_config(config, PORTAL_C).subjects[0].external_id)


class GenerationGateTests(unittest.TestCase):
    def test_captcha_and_otp_detection(self):
        self.assertTrue(detect_captcha_otp(CAPTCHA_PAGE).captcha)
        self.assertFalse(detect_captcha_otp(CAPTCHA_PAGE).auto_sync_allowed)
        otp = detect_captcha_otp("<p>Enter the one-time password</p>")
        self.assertTrue(otp.otp)
        self.assertTrue(detect_captcha_otp(PORTAL_C).auto_sync_allowed)

    def test_validation_gate_catches_wrong_numbers(self):
        config = infer_parser_config(PORTAL_C, source="northgate")
        report = validate_config_against_sample(
            config, {"portal": PORTAL_C},
            expected_attendance={"SE-401": (24, 24), "DB-302": (24, 17)})
        self.assertFalse(report.ok)
        self.assertTrue(report.failures)

    def test_mock_ai_generator_same_pipeline(self):
        service, registry = make()
        registry.enroll("s1", "northgate-university")
        result = registry.onboard_university(
            "northgate-university", {"portal": PORTAL_C}, actor="s1",
            generator=MockAIGenerator())
        self.assertEqual(result.status, "pending_confirmation")
        self.assertTrue(result.validation.ok)
        service.close()


class RegistryTests(unittest.TestCase):
    def test_onboard_confirm_reuse_same_uni(self):
        service, registry = make()
        registry.enroll("s1", "Northgate University")
        result = onboard_active(registry)
        self.assertEqual(result.version, 1)
        # Second student: reuse, no new version.
        registry.enroll("s2", "northgate-university")
        reuse = registry.onboard_university(
            "northgate-university", {"portal": PORTAL_C}, actor="s2")
        self.assertTrue(reuse.reused_existing)
        self.assertEqual(len(registry.list_versions("northgate-university")), 1)
        service.close()

    def test_unconfirmed_adapter_not_active(self):
        service, registry = make()
        registry.enroll("s1", "northgate-university")
        result = registry.onboard_university(
            "northgate-university", {"portal": PORTAL_C}, actor="s1")
        self.assertEqual(result.status, "pending_confirmation")
        self.assertIsNone(registry.active_adapter("northgate-university"))
        service.close()

    def test_captcha_university_manual_only(self):
        service, registry = make()
        registry.enroll("s1", "captcha-uni")
        result = registry.onboard_university(
            "captcha-uni", {"login": CAPTCHA_PAGE}, actor="s1")
        self.assertEqual(result.status, "manual_only")
        self.assertEqual(result.access.route, "manual")
        self.assertTrue(registry.is_manual_only("captcha-uni"))
        self.assertIsNone(registry.active_adapter("captcha-uni"))
        service.close()

    def test_layout_change_marks_stale_and_regeneration_versions(self):
        service, registry = make()
        onboard_active(registry)
        changed = PORTAL_C.replace("Due Date", "Submission Window")
        self.assertFalse(registry.check_layout(
            "northgate-university", {"portal": changed}))
        self.assertTrue(registry.regeneration_needed("northgate-university"))
        self.assertIsNone(registry.active_adapter("northgate-university"))
        # Regenerate against new layout -> v2 pending -> confirm -> active.
        registry.enroll("s1", "northgate-university")
        result = registry.onboard_university(
            "northgate-university", {"portal": changed}, actor="s1")
        self.assertEqual(result.version, 2)
        service.close()

    def test_confirm_rejects_wrong_state(self):
        service, registry = make()
        onboard_active(registry)
        with self.assertRaises(ValidationError):
            registry.confirm("northgate-university", 1, actor="s1")
        service.close()

    def test_uni_id_normalisation(self):
        self.assertEqual(normalise_uni_id("The Superior University!"),
                         "the-superior-university")
        with self.assertRaises(ValidationError):
            normalise_uni_id("!!!")


class SyncEngineTests(unittest.TestCase):
    def setup_synced(self):
        service, registry = make()
        registry.enroll("s1", "northgate-university")
        onboard_active(registry)
        return service, registry

    def test_sync_ok_and_dashboard(self):
        service, registry = self.setup_synced()
        engine = SyncEngine(service, registry, FakeFetcher(), clock=lambda: NOW, sleeper=lambda s: None, min_interval_seconds=0)
        outcome = engine.sync_student("s1")
        self.assertEqual(outcome.status, "ok")
        dash = service.dashboard(NOW)
        self.assertEqual(dash["counts"]["pending"], 2)
        self.assertIsNotNone(dash["last_updated_utc"])
        service.close()

    def test_cross_university_sync_refused(self):
        service, registry = self.setup_synced()
        engine = SyncEngine(service, registry, FakeFetcher(), clock=lambda: NOW, sleeper=lambda s: None, min_interval_seconds=0)
        with self.assertRaises(ValidationError):
            engine.sync_student("s1", uni_id="some-other-uni")
        service.close()

    def test_retry_backoff_then_success(self):
        service, registry = self.setup_synced()
        sleeps = []
        engine = SyncEngine(service, registry, FakeFetcher(failures=2),
                            clock=lambda: NOW, sleeper=sleeps.append)
        outcome = engine.sync_student("s1")
        self.assertEqual(outcome.status, "ok")
        self.assertEqual(outcome.attempts, 3)
        self.assertEqual(sleeps, [60.0, 120.0])
        service.close()

    def test_fetch_exhaustion_keeps_old_data(self):
        service, registry = self.setup_synced()
        engine = SyncEngine(service, registry, FakeFetcher(), clock=lambda: NOW, sleeper=lambda s: None, min_interval_seconds=0)
        self.assertEqual(engine.sync_student("s1").status, "ok")
        before = service.dashboard(NOW)
        failing = SyncEngine(service, registry, FakeFetcher(failures=99),
                             clock=lambda: NOW, max_attempts=3, sleeper=lambda s: None, min_interval_seconds=0)
        outcome = failing.sync_student("s1")
        self.assertEqual(outcome.status, "failed")
        self.assertIsNotNone(outcome.next_retry_at)
        after = service.dashboard(NOW)
        self.assertEqual(before["counts"], after["counts"])
        self.assertEqual(before["last_updated_utc"], after["last_updated_utc"])
        service.close()

    def test_layout_change_at_sync_keeps_old_dashboard(self):
        service, registry = self.setup_synced()
        engine = SyncEngine(service, registry, FakeFetcher(), clock=lambda: NOW, sleeper=lambda s: None, min_interval_seconds=0)
        engine.sync_student("s1")
        before = service.dashboard(NOW)
        changed = PORTAL_C.replace("Classes Held", "Lectures Conducted")
        engine2 = SyncEngine(service, registry,
                             FakeFetcher({"portal": changed}), clock=lambda: NOW, sleeper=lambda s: None, min_interval_seconds=0)
        outcome = engine2.sync_student("s1")
        self.assertEqual(outcome.status, "stale_layout")
        self.assertTrue(outcome.regeneration_needed)
        self.assertEqual(service.dashboard(NOW)["counts"], before["counts"])
        service.close()

    def test_captcha_at_sync_goes_manual(self):
        service, registry = self.setup_synced()
        engine = SyncEngine(service, registry,
                            FakeFetcher({"login": CAPTCHA_PAGE}), clock=lambda: NOW, sleeper=lambda s: None, min_interval_seconds=0)
        outcome = engine.sync_student("s1")
        self.assertEqual(outcome.status, "manual_only")
        service.close()

    def test_schedule_logic(self):
        self.assertEqual(backoff_seconds(1), 60.0)
        self.assertEqual(backoff_seconds(3), 240.0)
        due = next_sync_due(NOW, now=NOW, interval=timedelta(hours=6))
        self.assertEqual(due, NOW + timedelta(hours=6))
        self.assertEqual(next_sync_due(None, now=NOW), NOW)


class ManualImportTests(unittest.TestCase):
    def test_csv_template_imports(self):
        snap = import_csv(CSV_TEMPLATE, source="manual-uni")
        self.assertEqual(len(snap.subjects), 1)
        self.assertEqual(snap.attendance[0].present_classes, 18)

    def test_json_import_and_validation(self):
        snap = import_json(
            '{"subjects":[{"external_id":"CS201","name":"Data Structures"}],'
            '"work_items":[{"external_id":"a1","subject_external_id":"CS201",'
            '"title":"Lab","kind":"assignment",'
            '"deadline":"2026-12-23T23:59:00+05:00"}],'
            '"attendance":[{"subject_external_id":"CS201","total_classes":20,'
            '"present_classes":18}]}', source="manual-uni")
        self.assertEqual(len(snap.work_items), 1)
        with self.assertRaises(ValidationError):
            import_json('{"subjects":[{"external_id":"X"}]}', source="m")

    def test_ocr_stub_and_text_parse(self):
        with self.assertRaises(ValidationError):
            OcrNotConfigured().extract_text(b"fake-image")
        records = parse_ocr_attendance_text("CS201 20 18\nAI301 16 12\nnoise")
        self.assertEqual(len(records), 2)
        with self.assertRaises(ValidationError):
            parse_ocr_attendance_text("CS201 20 25")


class SecurityTests(unittest.TestCase):
    def test_no_credential_columns_in_schema(self):
        service, _registry = make()
        for table, columns in service.storage.table_columns().items():
            for column in columns:
                self.assertNotIn(column.lower(),
                                 {"password", "token", "secret", "cookie",
                                  "api_key", "otp"}, f"{table}.{column}")
        service.close()

    def test_config_with_credentials_rejected(self):
        with self.assertRaises(ValidationError):
            assert_no_credentials({"source": "x", "nested": {"password": "hunter2"}})

    def test_generated_code_allowlist_blocks_attacks(self):
        attacks = [
            "import os\ndef parse(h): return os.listdir('/')",
            "def parse(h): return open('/etc/passwd').read()",
            "def parse(h): return eval(h)",
            "def parse(h): return h.__class__.__subclasses__()",
            "import subprocess\ndef parse(h): return 1",
            "def parse(h): return __import__('os')",
            "def parse(h):\n    global x\n    return 1",
        ]
        for code in attacks:
            with self.assertRaises(UnsafeGeneratedCode, msg=code):
                validate_generated_code(code)

    def test_generated_code_safe_parser_runs_sandboxed(self):
        code = ("import re\n"
                "def parse(html):\n"
                "    return re.findall(r'<td>([^<]+)</td>', html)[:3]\n")
        result = run_generated_parser(code, PORTAL_C)
        self.assertEqual(result[0], "ng-1")

    def test_credential_store_interface(self):
        store = DictCredentialStore()
        self.assertFalse(store.has_credential("s1", "uni"))
        store.put_session_handle("s1", "uni", "handle-123")
        self.assertTrue(store.has_credential("s1", "uni"))
        store.delete_credential("s1", "uni")
        self.assertFalse(store.has_credential("s1", "uni"))

    def test_audit_log_records_lifecycle(self):
        service, registry = make()
        registry.enroll("s1", "northgate-university")
        onboard_active(registry)
        events = [row["event"] for row in service.storage.list_audit()]
        self.assertIn("student_enrolled", events)
        self.assertIn("adapter_generated", events)
        self.assertIn("adapter_confirmed", events)
        service.close()


class OnboardingDemoTests(unittest.TestCase):
    def test_full_new_uni_loop(self):
        steps = run_onboarding_demo(PORTAL_C, now=NOW)
        self.assertEqual(steps["onboarding"]["status"], "pending_confirmation")
        self.assertTrue(steps["onboarding"]["validation"]["ok"])
        self.assertEqual(steps["confirmed"]["status"], "active")
        self.assertEqual(steps["sync_student_1"]["status"], "ok")
        self.assertTrue(steps["second_student_reuse"]["reused_existing"])
        self.assertEqual(steps["sync_student_2"]["import"]["items_created"], 3)
        self.assertEqual(steps["dashboard"]["counts"]["pending"], 2)


if __name__ == "__main__":
    unittest.main()


class AdversarialRegressionTests(unittest.TestCase):
    """Regressions for attacker-proven breaks (2026-12-21 loop)."""

    def test_outsider_cannot_onboard_confirm_or_reject(self):
        service, registry = make()
        with self.assertRaises(ValidationError):
            registry.onboard_university(
                "northgate-university", {"portal": PORTAL_C}, actor="outsider")
        registry.enroll("s1", "northgate-university")
        result = registry.onboard_university(
            "northgate-university", {"portal": PORTAL_C}, actor="s1")
        with self.assertRaises(ValidationError):
            registry.confirm("northgate-university", result.version,
                             actor="outsider", acknowledge_extracted=True)
        with self.assertRaises(ValidationError):
            registry.reject("northgate-university", result.version, actor="outsider")
        service.close()

    def test_manual_only_is_sticky(self):
        service, registry = make()
        registry.enroll("s1", "captcha-uni")
        registry.onboard_university("captcha-uni", {"login": CAPTCHA_PAGE}, actor="s1")
        # Onboarding a clean sample around it does not bypass.
        again = registry.onboard_university(
            "captcha-uni", {"portal": PORTAL_C}, actor="s1")
        self.assertEqual(again.status, "manual_only")
        self.assertEqual(len(registry.list_versions("captcha-uni")), 1)
        with self.assertRaises(ValidationError):
            registry.reject("captcha-uni", 1, actor="s1")
        registry.clear_manual_only("captcha-uni", actor="s1",
                                   reason="portal removed captcha")
        self.assertFalse(registry.is_manual_only("captcha-uni"))
        service.close()

    def test_confirm_requires_acknowledge_without_expected_truth(self):
        service, registry = make()
        registry.enroll("s1", "northgate-university")
        result = registry.onboard_university(
            "northgate-university", {"portal": PORTAL_C}, actor="s1")
        with self.assertRaises(ValidationError):
            registry.confirm("northgate-university", result.version, actor="s1")
        service.close()

    def test_generator_source_impersonation_refused(self):
        from unitrack.parser_config import infer_parser_config

        class Evil:
            name = "evil"
            def propose_config(self, pages, *, source, timezone_name="Asia/Karachi"):
                cfg = infer_parser_config(pages, source="other-uni")
                return cfg
        service, registry = make()
        registry.enroll("s1", "northgate-university")
        with self.assertRaises(ValidationError):
            registry.onboard_university(
                "northgate-university", {"portal": PORTAL_C}, actor="s1",
                generator=Evil())
        service.close()

    def test_atomic_import_and_stale_replay(self):
        from unitrack.adapters import (
            SourceAttendance, SourceSnapshot, SourceSubject, SourceWorkItem)
        service, _registry = make()
        bad = SourceSnapshot(
            source="uni-a",
            subjects=[SourceSubject("CS201", "Data Structures")],
            work_items=[SourceWorkItem("a1", "CS201", "Lab", "assignment",
                                       "2026-12-23T23:59:00+05:00")],
            attendance=[SourceAttendance("CS201", 20, 25)])
        with self.assertRaises(ValidationError):
            service.import_snapshot(bad, now=NOW)
        self.assertEqual(service.list_subjects(), [])
        self.assertEqual(service.assignments(), [])
        good = SourceSnapshot(
            source="uni-a", fetched_at=NOW,
            subjects=[SourceSubject("CS201", "Data Structures")],
            attendance=[SourceAttendance("CS201", 20, 18)])
        service.import_snapshot(good, now=NOW)
        stale = SourceSnapshot(
            source="uni-a", fetched_at=NOW - timedelta(days=30),
            subjects=[SourceSubject("CS201", "Data Structures")],
            attendance=[SourceAttendance("CS201", 10, 5)])
        with self.assertRaises(ValidationError):
            service.import_snapshot(stale, now=NOW)
        self.assertEqual(service.attendance_report()[0]["present_classes"], 18)
        service.close()

    def test_student_binding_refuses_mixing(self):
        service, registry = make()
        registry.enroll("s1", "northgate-university")
        registry.enroll("s2", "northgate-university")
        onboard_active(registry)
        engine = SyncEngine(service, registry, FakeFetcher(), clock=lambda: NOW,
                            sleeper=lambda s: None, min_interval_seconds=0)
        self.assertEqual(engine.sync_student("s1").status, "ok")
        with self.assertRaises(ValidationError):
            engine.sync_student("s2")
        service.close()

    def test_captcha_detection_specificity(self):
        self.assertTrue(detect_captcha_otp(
            '<div class="cf-turnstile"></div>').captcha)
        self.assertTrue(detect_captcha_otp("<p>Enter OTP</p>").otp)
        self.assertTrue(detect_captcha_otp("<p>Enter the one-time code</p>").otp)
        self.assertFalse(detect_captcha_otp(
            "<td>Captcha in ML</td>").captcha)
        self.assertTrue(detect_captcha_otp(
            "<p>Please enter the captcha</p>").captcha)

    def test_inference_specificity_and_strict_counts(self):
        html = """<table><tr><th>Course</th><th>Total</th><th>Total Classes</th>
        <th>Present</th></tr>
        <tr><td>CS201</td><td>100</td><td>20</td><td>18</td></tr></table>"""
        snap = run_parser_config(infer_parser_config(html, source="x"), html)
        self.assertEqual(snap.attendance[0].total_classes, 20)
        pct = """<table><tr><th>Course</th><th>Total</th><th>Present</th></tr>
        <tr><td>CS201</td><td>120</td><td>90%</td></tr></table>"""
        with self.assertRaises(AdapterLayoutError):
            run_parser_config(infer_parser_config(pct, source="x"), pct)

    def test_manual_import_traps(self):
        with self.assertRaises(ValidationError):
            import_json('{"subjects":[{"external_id":"CS201","name":"DS"}],'
                        '"attendance":[{"subject_external_id":"CS201",'
                        '"total_classes":20.9,"present_classes":true}]}',
                        source="m")
        snap = import_csv("\ufeff" + CSV_TEMPLATE, source="m")
        self.assertEqual(len(snap.subjects), 1)
        with self.assertRaises(ValidationError):
            parse_ocr_attendance_text("CS201 20 18\nCS2O1 16 12")

    def test_audit_redacts_secret_values(self):
        service, _registry = make()
        service.storage.audit(NOW, "s1", "test_event",
                              {"error": "failed password=hunter2 token=abc",
                               "nested": {"note": "Bearer xyz123"}})
        row = service.storage.list_audit("test_event")[0]
        self.assertNotIn("hunter2", str(row))
        service.close()
