"""Frontend portal-flow contract: everything happens from the app UI."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
THEME = (ROOT / "frontend" / "theme.js").read_text(encoding="utf-8")
WORKSPACE = (ROOT / "frontend" / "workspace.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend" / "advanced.css").read_text(encoding="utf-8")
STUDENT_CSS = (ROOT / "frontend" / "student.css").read_text(encoding="utf-8")


class PortalFrontendTests(unittest.TestCase):
    def test_connect_form_fields(self):
        for field in ("uni_name", "portal_url", "username",
                      "password"):
            self.assertIn(f'name="{field}"', APP)
        self.assertIn('type="password"', APP)
        self.assertIn("password is never saved", APP)

    def test_origin_from_server_and_password_cleared(self):
        self.assertNotIn('name="uni_id"', APP)
        self.assertIn('data.uni_id=', APP)
        self.assertIn('Enter your portal username / email.', APP)
        self.assertIn('Enter your portal password.', APP)
        self.assertIn("new URL(r.portal_origin).host", APP)
        self.assertIn("data.password=''", APP)
        self.assertNotIn("localStorage.setItem('unitrack-portal", APP)
        self.assertNotIn("sessionStorage.setItem('unitrack-portal", APP)

    def test_progress_and_long_timeout(self):
        self.assertIn("PORTAL_STEPS", APP)
        self.assertIn("portalProgressHtml", APP)
        self.assertIn("timeout:120000", APP)
        self.assertIn(".portal-progress", CSS)

    def test_error_states(self):
        for code in ("captcha_or_otp", "portal_login_failed",
                     "portal_layout_changed", "portal_validation_failed",
                     "portal_rate_limited", "review_not_usable"):
            self.assertIn(code, APP)
        self.assertIn("err.code=payload.code", APP)
        self.assertIn("Nothing was imported.", APP)

    def test_erp_uppercase_hint_is_explicit(self):
        self.assertIn("Login ID baray haroof mein likho", APP)
        self.assertIn("Uppercase letters matter", APP)

    def test_review_confirm_reject_badges(self):
        for text in ("Review before import", "Confirm import",
                     "Numbers look wrong", "Existing adapter reused",
                     "Design change detected", "portal-ack",
                     "Need attendance from ERP too?",
                     "portal-confirm-and-add-second"):
            self.assertIn(text, APP)
        for text in ("portal-pair-gate", "Dashboard output stays hidden"):
            self.assertIn(text, WORKSPACE + (ROOT / "frontend" / "app.js").read_text(encoding="utf-8"))
        self.assertIn("/portal/scrape/confirm", APP)
        self.assertIn("/portal/scrape/reject", APP)

    def test_dashboard_refresh_after_import(self):
        self.assertIn("await loadFromBackend();", APP)
        self.assertIn("navigate('overview')", APP)

    def test_reference_theme_removes_legacy_saved_variant(self):
        self.assertIn("unitrack-reference-theme-v1", THEME)
        self.assertIn("localStorage.removeItem('unitrack-theme')", THEME)
        self.assertIn("localStorage.getItem('unitrack-theme') || 'light'", THEME)

    def test_superior_output_requires_both_portals(self):
        self.assertIn("requiresSuperiorPair", APP + WORKSPACE)
        self.assertIn("Connect LMS and ERP to unlock your dashboard", WORKSPACE)

    def test_paired_lms_erp_forms_share_one_student_session(self):
        self.assertIn('id="portal-form-' + '${id}"', APP)
        self.assertIn("pairedPortalCard('lms'", APP)
        self.assertIn("pairedPortalCard('erp'", APP)
        for text in ("pairedPortalPage", "pairedPortalCard",
                     "Connecting the other portal will not log you out.",
                     "portalMode = 'paired'", "matches('.portal-form')"):
            self.assertIn(text, APP)
        for text in (".paired-portals", ".portal-connection",
                     ".paired-other", ".portal-imported"):
            self.assertIn(text, STUDENT_CSS)


if __name__ == "__main__":
    unittest.main()
