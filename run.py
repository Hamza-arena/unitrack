#!/usr/bin/env python3
"""Run UniTrack fullstack locally: backend API + frontend, same origin.

Usage:
    python3 run.py [port] [db-path] [--lan] [--demo]

--lan binds 0.0.0.0 so a phone on the same Wi-Fi can open the app
(http://<PC-LAN-IP>:<port>).  Plain HTTP on LAN only — never expose
publicly; PWA install needs HTTPS or localhost (secure context).

Defaults: port 8765, database ./unitrack.db (created empty on first
run).  First screen is signup with your own email, then Connect
University Portal.  No demo account or demo data is created unless you
explicitly pass --demo.  Optional first admin: set
UNITRACK_ADMIN_EMAIL + UNITRACK_ADMIN_PASSWORD in the environment.
Do not expose publicly over plain HTTP — use HTTPS first.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend" / "src"))


def _bypass_university_proxy() -> None:
    """Keep portal requests direct when a local development proxy is set.

    Some managed shells export a loopback proxy that is unavailable to the
    local app. The portal scraper uses urllib's environment proxy discovery,
    so bypass only the two configured Superior hosts while leaving any other
    proxy settings intact.
    """
    hosts = ("lms.superior.edu.pk", "erp.superior.edu.pk")
    for name in ("NO_PROXY", "no_proxy"):
        current = os.environ.get(name, "")
        values = [part.strip() for part in current.split(",") if part.strip()]
        for host in hosts:
            if host not in values:
                values.append(host)
        os.environ[name] = ",".join(values)


_bypass_university_proxy()

from unitrack.http_api import serve  # noqa: E402

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a not in ("--lan", "--demo")]
    lan = "--lan" in sys.argv[1:]
    demo = "--demo" in sys.argv[1:]
    port = int(args[0]) if args else 8765
    if demo and lan:
        sys.exit("Demo accounts are for local testing only. Remove --lan.")
    default_db = "unitrack-demo.db" if demo else "unitrack.db"
    db = args[1] if len(args) > 1 else str(ROOT / default_db)
    host = "0.0.0.0" if lan else "127.0.0.1"
    print(f"Open http://127.0.0.1:{port} in your browser")
    if lan:
        print("LAN mode: phone on same Wi-Fi -> http://<PC-LAN-IP>:%d" % port)
    serve(db, host=host, port=port, static_dir=ROOT / "frontend", seed=demo)
