"""Sync engine: fetch only the student's own university portal, safely.

- A student syncs only through the adapter of the university they are
  enrolled in; cross-university sync is refused.
- The fetcher is injected (client/browser layer in production, fake in
  tests).  It receives a session handle from secure storage, never a
  password, and returns sample/current portal HTML pages.
- CAPTCHA/OTP appearing at sync time -> manual route flag, no bypass.
- Layout fingerprint mismatch -> adapter stale, regeneration needed,
  old data kept untouched.
- Transient fetch failures retry with exponential backoff (injectable
  sleeper; tests never actually sleep).  Exhausted retries keep old data
  and old last_updated -- stale truth beats fresh garbage.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional, Protocol, runtime_checkable

from .generation import assert_html_size, detect_captcha_otp
from .models import ValidationError
from .parser_config import run_parser_config
from .registry import AdapterRegistry, normalise_uni_id
from .security import CredentialStore, DictCredentialStore
from .service import ImportResult, UniTrackService

Clock = Callable[[], datetime]
Sleeper = Callable[[float], None]


class TransientFetchError(Exception):
    """Network/timeout style failure worth retrying."""


@runtime_checkable
class PortalFetcher(Protocol):
    """Client-side page fetcher.  Session handle in, HTML pages out."""

    def fetch_pages(self, uni_id: str,
                    session_handle: Optional[str]) -> dict[str, str]: ...


@dataclass(slots=True)
class SyncOutcome:
    status: str  # ok | manual_only | stale_layout | failed | no_adapter
    uni_id: str
    attempts: int = 0
    detail: str = ""
    import_result: Optional[ImportResult] = None
    regeneration_needed: bool = False
    next_retry_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        return {"status": self.status, "uni_id": self.uni_id,
                "attempts": self.attempts, "detail": self.detail,
                "regeneration_needed": self.regeneration_needed,
                "next_retry_at": (self.next_retry_at.isoformat()
                                  if self.next_retry_at else None),
                "import": self.import_result.to_dict() if self.import_result else None}


def backoff_seconds(attempt: int, *, base: float = 60.0, cap: float = 3600.0) -> float:
    """Exponential backoff for retry attempt 1,2,3... (60s, 120s, 240s...)."""
    if attempt < 1:
        raise ValidationError("attempt must be >= 1")
    return min(cap, base * (2 ** (attempt - 1)))


def next_sync_due(last_success: Optional[datetime], *, now: datetime,
                  interval: timedelta = timedelta(hours=6),
                  consecutive_failures: int = 0) -> datetime:
    """When the next sync should run.  Pure schedule logic."""
    if last_success is None:
        return now
    due = last_success + interval
    if consecutive_failures:
        due = max(due, now + timedelta(seconds=backoff_seconds(consecutive_failures)))
    return due


class SyncEngine:
    def __init__(self, service: UniTrackService, registry: AdapterRegistry,
                 fetcher: PortalFetcher,
                 credential_store: CredentialStore | None = None,
                 clock: Clock | None = None,
                 sleeper: Sleeper | None = None,
                 max_attempts: int = 3,
                 require_session_handle: bool = False,
                 min_interval_seconds: float = 60.0) -> None:
        self.service = service
        self.registry = registry
        self.fetcher = fetcher
        self.credentials = credential_store or DictCredentialStore()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.sleeper = sleeper or time.sleep
        self.max_attempts = min(5, max(1, max_attempts))
        self.require_session_handle = require_session_handle
        self.min_interval_seconds = min_interval_seconds
        self._last_sync_at: dict[str, datetime] = {}

    def sync_student(self, student_id: str,
                     uni_id: Optional[str] = None) -> SyncOutcome:
        now = self.clock()
        enrolled = self.registry.student_uni(student_id)
        if enrolled is None:
            raise ValidationError(f"student {student_id} is not enrolled in any university")
        uni_id = normalise_uni_id(uni_id) if uni_id else enrolled
        if uni_id != enrolled:
            # Connect only to the student's own portal -- nothing else.
            raise ValidationError(
                f"student {student_id} belongs to {enrolled}; "
                f"refusing to sync against {uni_id}")

        if self.registry.is_manual_only(uni_id):
            return SyncOutcome("manual_only", uni_id,
                               detail="CAPTCHA/OTP university: use manual import")
        adapter = self.registry.active_adapter(uni_id)
        if adapter is None:
            needed = self.registry.regeneration_needed(uni_id)
            return SyncOutcome(
                "stale_layout" if needed else "no_adapter", uni_id,
                detail=("adapter stale; regeneration + confirmation needed"
                        if needed else "no active adapter; onboarding needed"),
                regeneration_needed=needed)

        self.service.bind_student(student_id)
        last = self._last_sync_at.get(student_id)
        if last is not None and (now - last).total_seconds() < self.min_interval_seconds:
            return SyncOutcome(
                "failed", uni_id, attempts=0,
                detail="rate limited: sync already ran moments ago",
                next_retry_at=last + timedelta(seconds=self.min_interval_seconds))
        self._last_sync_at[student_id] = now
        handle = self.credentials.session_handle(student_id, uni_id)
        if self.require_session_handle and not handle:
            return SyncOutcome(
                "failed", uni_id, attempts=0,
                detail="no session handle in secure storage; student must "
                       "log in themselves first")
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                pages = self.fetcher.fetch_pages(uni_id, handle)
                if not isinstance(pages, dict) or not pages or \
                        any(not isinstance(v, str) for v in pages.values()):
                    return SyncOutcome(
                        "failed", uni_id, attempts=attempt,
                        detail="fetcher returned invalid pages; old data kept")
            except TransientFetchError as exc:
                last_error = exc
                self.service.storage.audit(
                    self.clock(), student_id, "sync_fetch_failed",
                    {"uni_id": uni_id, "attempt": attempt, "error": str(exc)})
                if attempt < self.max_attempts:
                    self.sleeper(backoff_seconds(attempt))
                continue
            except Exception as exc:  # non-transient: do not retry blindly
                last_error = exc
                break

            try:
                assert_html_size(pages)
            except Exception as exc:
                return SyncOutcome("failed", uni_id, attempts=attempt,
                                   detail=f"portal HTML refused, old data kept: {exc}")
            access = detect_captcha_otp(pages)
            if not access.auto_sync_allowed:
                self.service.storage.audit(
                    self.clock(), student_id, "sync_captcha_otp_detected",
                    {"uni_id": uni_id, "captcha": access.captcha, "otp": access.otp})
                return SyncOutcome(
                    "manual_only", uni_id, attempts=attempt,
                    detail="portal now demands CAPTCHA/OTP; manual import route, "
                           "old data kept")

            if not self.registry.check_layout(uni_id, pages, actor=student_id):
                return SyncOutcome(
                    "stale_layout", uni_id, attempts=attempt,
                    detail="portal layout changed; adapter marked stale, "
                           "old dashboard kept, regeneration needed",
                    regeneration_needed=True)

            try:
                snapshot = run_parser_config(adapter.parser_config, pages)
                snapshot.fetched_at = self.clock()
                result = self.service.import_snapshot(snapshot, now=self.clock())
            except Exception as exc:
                self.service.storage.record_sync_run(
                    uni_id, now, self.clock(), "failed", {"error": str(exc)})
                self.service.storage.audit(
                    self.clock(), student_id, "sync_parse_failed",
                    {"uni_id": uni_id, "error": str(exc)})
                return SyncOutcome("failed", uni_id, attempts=attempt,
                                   detail=f"parse/import failed, old data kept: {exc}")
            self.service.storage.record_sync_run(
                uni_id, now, self.clock(), "ok", result.to_dict())
            self.service.storage.audit(
                self.clock(), student_id, "sync_ok",
                {"uni_id": uni_id, "adapter_version": adapter.version,
                 **result.to_dict()})
            return SyncOutcome("ok", uni_id, attempts=attempt,
                               detail="synced", import_result=result)

        failures = attempt if 'attempt' in dir() else self.max_attempts
        self.service.storage.record_sync_run(
            uni_id, now, self.clock(), "failed",
            {"error": str(last_error), "attempts": failures})
        return SyncOutcome(
            "failed", uni_id, attempts=failures,
            detail=f"fetch failed after {failures} attempts; old data kept: {last_error}",
            next_retry_at=self.clock() + timedelta(seconds=backoff_seconds(failures)))
