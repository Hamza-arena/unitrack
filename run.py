#!/usr/bin/env python3
"""Run UniTrack fullstack locally: backend API + frontend, same origin.

Usage:
    python3 run.py [port] [db-path]

Defaults: port 8765, database ./unitrack.db (created on first run and
seeded with the demo subjects/tasks only if it is empty).

Local development only — the API has no authentication, so do not expose
this server publicly as-is.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from unitrack.http_api import serve  # noqa: E402

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    db = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "unitrack.db")
    print(f"Open http://127.0.0.1:{port} in your browser")
    serve(db, port=port, static_dir=ROOT / "frontend")
