"""End-to-end new-university onboarding demo with a fake portal.

Shows the whole loop Hamza asked for: a student at a university UniTrack
has never seen -> adapter generated from sample HTML -> validation gate ->
student confirmation -> active adapter -> second student of the same
university reuses it -> sync -> dashboard.  No real university, no
credentials, no network.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .registry import AdapterRegistry
from .service import UniTrackService
from .sync_engine import SyncEngine


class _FakeFetcher:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def fetch_pages(self, uni_id: str, session_handle) -> dict[str, str]:
        self.calls.append(uni_id)
        return dict(self.pages)


def run_onboarding_demo(html: str, *, now: datetime | None = None) -> dict:
    now = now or datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
    pages = {"portal": html}
    service = UniTrackService(":memory:", clock=lambda: now)
    registry = AdapterRegistry(service.storage, clock=lambda: now)

    # 1. First student of a brand-new university onboards it.
    registry.enroll("student-1", "northgate-university")
    result = registry.onboard_university(
        "northgate-university", pages, actor="student-1",
        expected_attendance={"SE-401": (24, 21), "DB-302": (24, 17)},
        expected_titles=["UML Diagrams", "Normalization Quiz", "SRS Document"],
        expected_subjects=["DB-302", "SE-401"])
    steps = {"onboarding": result.to_dict()}

    # 2. Student confirms the extracted numbers -> adapter active.
    record = registry.confirm("northgate-university", result.version,
                              actor="student-1")
    steps["confirmed"] = {"version": record.version, "status": record.status,
                          "origin": record.origin}

    # 3. Sync student-1 through the generated adapter.
    fetcher = _FakeFetcher(pages)
    engine = SyncEngine(service, registry, fetcher, clock=lambda: now,
                        sleeper=lambda s: None, min_interval_seconds=0)
    steps["sync_student_1"] = engine.sync_student("student-1").to_dict()

    # 4. Second student, same university: adapter reused, no regeneration.
    registry.enroll("student-2", "northgate-university")
    reuse = registry.onboard_university(
        "northgate-university", pages, actor="student-2")
    steps["second_student_reuse"] = reuse.to_dict()
    # Each student's imported data lives in their own database; only the
    # adapter registry is shared.
    service2 = UniTrackService(":memory:", clock=lambda: now)
    engine2 = SyncEngine(service2, registry, fetcher, clock=lambda: now,
                         sleeper=lambda s: None, min_interval_seconds=0)
    steps["sync_student_2"] = engine2.sync_student("student-2").to_dict()
    service2.close()

    steps["dashboard"] = service.dashboard(now)
    steps["audit_events"] = [row["event"] for row in service.storage.list_audit()]
    service.close()
    return steps


def main() -> None:
    html = (Path(__file__).resolve().parents[2] / "examples" / "portal_c.html"
            ).read_text(encoding="utf-8")
    print(json.dumps(run_onboarding_demo(html), indent=2, default=str))


if __name__ == "__main__":
    main()
