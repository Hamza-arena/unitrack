"""UI contract checks for the real portal pairing action."""
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[2]
APP = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
LOCAL_PORTAL = (ROOT / "frontend" / "portal.js").read_text(encoding="utf-8")
PORTAL = (ROOT / "portal.py").read_text(encoding="utf-8")


class PortalPairingUiFollowupTests(unittest.TestCase):
    def test_add_second_action_is_a_real_ui_command_and_sends_add_second(self):
        self.assertIn('data-cmd="add-second-portal"', APP)
        self.assertIn("add_second", APP)
        self.assertIn("portal-add-second", LOCAL_PORTAL)
        self.assertIn("add_second=true", LOCAL_PORTAL)
        self.assertIn("confirm_same_university", LOCAL_PORTAL)
        self.assertIn("add_second", PORTAL)

    def test_non_superior_connection_can_render_the_second_action_after_reload(self):
        self.assertIn("enrollment.confirmed", APP)
        self.assertIn("portalPairOffer", APP)
        self.assertIn("pair_with_existing", APP)


if __name__ == "__main__":
    unittest.main()
