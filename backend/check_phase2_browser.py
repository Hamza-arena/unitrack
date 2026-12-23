"""Run the hosted two-portal browser check against simulated LMS/ERP pages."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend" / "src"), str(ROOT / "backend" / "tests")]

from test_erp_odoo import FakeErpTransport
from test_moodle_lms import FakeMoodleTransport
from test_portal_scraper import FakePortal
from unitrack.auth import AuthService
from unitrack.http_api import make_server
from unitrack.portal_scraper import PortalScraperFlow
from unitrack.registry import AdapterRegistry
from unitrack.service import UniTrackService


class CombinedTransport:
    def __init__(self):
        self.lms = FakeMoodleTransport()
        self.erp = FakeErpTransport()
        self.generic = FakePortal()
        self.generic.users = {"student1": "simulated-secret"}

    def request(self, method, url, **kwargs):
        host = urlsplit(url).hostname
        if host == "lms.superior.edu.pk":
            return self.lms.request(method, url, **kwargs)
        if host == "erp.superior.edu.pk":
            return self.erp.request(method, url, **kwargs)
        if host and host.endswith("northgate.example"):
            return self.generic.request(method, url, **kwargs)
        raise AssertionError(f"Unexpected simulated host: {host}")


service = UniTrackService(":memory:")
registry = AdapterRegistry(service.storage)
auth = AuthService(service.storage, iterations=1000)
flow = PortalScraperFlow(service, registry, transport=CombinedTransport(), delay_seconds=0)
server = make_server(service, port=0, static_dir=ROOT / "frontend", auth=auth,
                     portal_flow=flow)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    env = dict(os.environ)
    env["PAIR_PORT"] = str(server.server_port)
    bundled_node = ROOT / ".check" / "node_modules"
    if bundled_node.is_dir():
        env["NODE_PATH"] = str(bundled_node)
    subprocess.run(["node", str(ROOT / "backend" / "check_phase2_browser.cjs")],
                   check=True, cwd=ROOT, env=env)
finally:
    server.shutdown()
    server.server_close()
    thread.join()
    service.close()
