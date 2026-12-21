"""CLI: `python -m unitrack demo|onboard-demo` or `serve [db] [port] [frontend-dir]`."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from .adapters import SampleAdapter
from .http_api import serve
from .service import UniTrackService


def demo() -> None:
    now = datetime.now(timezone.utc)
    service = UniTrackService(":memory:", clock=lambda: now)
    result = service.sync(SampleAdapter(base_time=now), now=now)
    print("Import:", json.dumps(result.to_dict(), indent=2))
    print("Dashboard:", json.dumps(service.dashboard(now), indent=2))
    print("Due notifications:",
          json.dumps([n.to_dict() for n in service.due_notifications(now)], indent=2))
    service.close()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else "demo"
    if command == "demo":
        demo()
        return 0
    if command == "onboard-demo":
        from .onboarding import main as onboard_main
        onboard_main()
        return 0
    if command == "serve":
        db = args[1] if len(args) > 1 else "unitrack.db"
        port = int(args[2]) if len(args) > 2 else 8765
        frontend = args[3] if len(args) > 3 else None
        serve(db, port=port, static_dir=frontend)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
