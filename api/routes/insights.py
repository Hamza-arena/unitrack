"""FastAPI routes for the UniTrack scraping and insights pipeline."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from extractor.required_data import extract_required
from insights.engine import generate_insights
from scraper.raw_grabber import grab_raw

LOGGER = logging.getLogger(__name__)
_CACHE_TTL = 15 * 60
_RATE_LIMIT = 60.0
_FIELDS = ("attendance", "deadlines", "grades", "fees")


class InsightResponse(BaseModel):
    """Public response shape for cached and freshly scraped insights."""

    student_id: str
    scraped_at: str
    data_confidence: float
    required_data: dict[str, Any]
    insights: list[dict[str, Any]]
    priority_score: int


class ScrapeRequest(BaseModel):
    """Portal URL and browser cookies supplied for an explicit scrape."""

    portal_url: str = Field(min_length=1)
    cookies: list[dict[str, Any]] = Field(default_factory=list)


class TTLCache:
    """Small thread-safe in-memory cache with timestamp-based expiration."""

    def __init__(self, ttl_seconds: float = _CACHE_TTL) -> None:
        """Create an empty cache with a fixed TTL."""
        self.ttl_seconds = max(0.0, float(ttl_seconds))
        self._values: dict[str, dict[str, Any]] = {}
        self._timestamps: dict[str, float] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> dict[str, Any] | None:
        """Return a live value, removing and returning None for expired data."""
        now = time.monotonic()
        with self._lock:
            value = self._values.get(key)
            timestamp = self._timestamps.get(key)
            if value is None or timestamp is None:
                return None
            if now - timestamp >= self.ttl_seconds:
                self._values.pop(key, None)
                self._timestamps.pop(key, None)
                return None
            return dict(value)

    def set(self, key: str, value: dict[str, Any]) -> None:
        """Store a shallow copy and refresh its timestamp."""
        with self._lock:
            self._values[key] = dict(value)
            self._timestamps[key] = time.monotonic()

    def clear(self) -> None:
        """Remove every cached entry."""
        with self._lock:
            self._values.clear()
            self._timestamps.clear()


router = APIRouter()
cache = TTLCache()
_sessions: dict[str, dict[str, Any]] = {}
_sessions_lock = threading.Lock()
_last_scrapes: dict[str, float] = {}
_rate_lock = threading.Lock()


def register_student(
    student_id: str,
    portal_url: str,
    profile: dict[str, Any] | None = None,
    cookies: list[dict[str, Any]] | None = None,
) -> None:
    """Register local portal details used by a later GET refresh."""
    profile_data = dict(profile or {})
    profile_data.setdefault("student_id", student_id)
    profile_data.setdefault("total_classes", 0)
    profile_data.setdefault("min_attendance", 75.0)
    with _sessions_lock:
        _sessions[student_id] = {
            "portal_url": portal_url,
            "cookies": list(cookies or []),
            "profile": profile_data,
        }


def _get_session(student_id: str) -> dict[str, Any] | None:
    """Return a copy of a student's registered local session."""
    with _sessions_lock:
        session = _sessions.get(student_id)
        return dict(session) if session is not None else None


def _check_rate_limit(student_id: str) -> None:
    """Enforce one explicit POST scrape per student every 60 seconds."""
    now = time.monotonic()
    with _rate_lock:
        previous = _last_scrapes.get(student_id)
        if previous is not None:
            remaining = _RATE_LIMIT - (now - previous)
            if remaining > 0:
                retry_after = max(1, int(remaining) + 1)
                raise HTTPException(
                    status_code=429,
                    detail=f"Try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )
        _last_scrapes[student_id] = now


def _response_payload(
    student_id: str,
    raw: dict[str, Any],
    extracted: dict[str, Any],
    generated: dict[str, Any],
) -> dict[str, Any]:
    """Build the exact public response shape from pipeline outputs."""
    confidence = generated.get("raw_data_confidence", 0.0)
    try:
        confidence = max(0.0, min(1.0, float(confidence)))
    except (TypeError, ValueError):
        confidence = 0.0
    try:
        priority = max(0, min(100, int(generated.get("priority_score", 0))))
    except (TypeError, ValueError):
        priority = 0
    timestamp = raw.get("timestamp") or generated.get("generated_at")
    if not isinstance(timestamp, str) or not timestamp.strip():
        timestamp = datetime.now(timezone.utc).isoformat()
    return {
        "student_id": student_id,
        "scraped_at": timestamp,
        "data_confidence": confidence,
        "required_data": {
            field: extracted.get(field, [])
            if isinstance(extracted.get(field, []), list)
            else []
            for field in _FIELDS
        },
        "insights": generated.get("insights", [])
        if isinstance(generated.get("insights", []), list)
        else [],
        "priority_score": priority,
    }


async def _run_pipeline(
    student_id: str,
    portal_url: str,
    cookies: list[dict[str, Any]],
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Run grab, extraction, and insight generation in request scope."""
    raw = await grab_raw(portal_url, cookies)
    if not isinstance(raw, dict):
        raise RuntimeError("The scraper returned an invalid response.")
    if raw.get("error"):
        raise RuntimeError(str(raw["error"]))
    extracted = extract_required(raw)
    if not isinstance(extracted, dict):
        raise RuntimeError("The extractor returned an invalid response.")
    generated = generate_insights(extracted, profile)
    if not isinstance(generated, dict):
        raise RuntimeError("The insights engine returned an invalid response.")
    return _response_payload(student_id, raw, extracted, generated)


async def _scrape_or_502(
    student_id: str,
    portal_url: str,
    cookies: list[dict[str, Any]],
    profile: dict[str, Any],
) -> InsightResponse:
    """Run the pipeline and convert every scraper failure into HTTP 502."""
    try:
        payload = await _run_pipeline(student_id, portal_url, cookies, profile)
    except Exception as error:
        LOGGER.exception(
            "Scraper failed student_id=%s url=%s error=%s",
            student_id,
            portal_url,
            error,
        )
        raise HTTPException(
            status_code=502,
            detail="Unable to scrape the student portal.",
        ) from error
    cache.set(student_id, payload)
    return InsightResponse(**payload)


@router.get(
    "/api/students/{student_id}/insights",
    response_model=InsightResponse,
    status_code=200,
)
async def get_insights(
    student_id: str,
    refresh: bool = Query(default=False),
) -> InsightResponse:
    """Return a fresh result or a cache entry younger than fifteen minutes."""
    if not refresh:
        cached = cache.get(student_id)
        if cached is not None:
            return InsightResponse(**cached)

    session = _get_session(student_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Student not found.")

    profile = session.get("profile", {"student_id": student_id})
    return await _scrape_or_502(
        student_id,
        str(session.get("portal_url", "")),
        list(session.get("cookies", [])),
        dict(profile) if isinstance(profile, dict) else {"student_id": student_id},
    )


@router.post(
    "/api/students/{student_id}/scrape",
    response_model=InsightResponse,
    status_code=200,
)
async def scrape_student(student_id: str, request: ScrapeRequest) -> InsightResponse:
    """Run a synchronous scrape subject to the per-student rate limit."""
    _check_rate_limit(student_id)
    existing = _get_session(student_id)
    profile = (
        dict(existing["profile"])
        if existing and isinstance(existing.get("profile"), dict)
        else {
            "student_id": student_id,
            "total_classes": 0,
            "min_attendance": 75.0,
        }
    )
    register_student(student_id, request.portal_url, profile, request.cookies)
    return await _scrape_or_502(
        student_id,
        request.portal_url,
        list(request.cookies),
        profile,
    )


__all__ = ["InsightResponse", "ScrapeRequest", "TTLCache", "register_student", "router"]
