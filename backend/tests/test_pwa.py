"""PWA installability checks: manifest, icons, service worker safety."""
import json
import struct
import unittest
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def png_size(path: Path):
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    return struct.unpack(">II", data[16:24])


class PwaTest(unittest.TestCase):
    def test_manifest_valid_and_icons_exist(self):
        manifest = json.loads((FRONTEND / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(manifest["short_name"], "UniTrack")
        self.assertEqual(manifest["display"], "standalone")
        sizes = {icon["sizes"] for icon in manifest["icons"]}
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)
        for icon in manifest["icons"]:
            path = FRONTEND / icon["src"]
            self.assertTrue(path.is_file(), icon["src"])
            expected = tuple(int(n) for n in icon["sizes"].split("x"))
            self.assertEqual(png_size(path), expected, icon["src"])

    def test_index_links_manifest_and_apple_icon(self):
        html = (FRONTEND / "index.html").read_text(encoding="utf-8")
        self.assertIn('rel="manifest"', html)
        self.assertIn("apple-touch-icon", html)
        self.assertTrue((FRONTEND / "assets" / "apple-touch-icon.png").is_file())

    def test_service_worker_never_caches_api(self):
        sw = (FRONTEND / "sw.js").read_text(encoding="utf-8")
        for prefix in ("/auth/", "/admin/", "/dashboard", "/portal/"):
            self.assertIn(prefix, sw)
        self.assertIn("API_PREFIXES", sw)
        self.assertIn("network only", sw)

    def test_app_registers_sw_only_in_secure_context(self):
        app = (FRONTEND / "app.js").read_text(encoding="utf-8")
        self.assertIn("serviceWorker", app)
        self.assertIn("isSecureContext", app)
        self.assertIn("beforeinstallprompt", app)


if __name__ == "__main__":
    unittest.main()
