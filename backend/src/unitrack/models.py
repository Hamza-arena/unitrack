"""Domain models for UniTrack's backend.

All datetimes crossing this layer must be timezone-aware.  Storage converts
them to UTC; dashboard calculations convert them to the user's timezone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from fractions import Fraction
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ValidationError(ValueError):
    """Raised when domain input is invalid."""


class WorkKind(str, Enum):
    ASSIGNMENT = "assignment"
    QUIZ = "quiz"


class WorkStatus(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    MISSED = "missed"


class AttendanceState(str, Enum):
    SAFE = "safe"
    WARNING = "warning"
    SHORT = "short"
    UNKNOWN = "unknown"


def require_aware(value: datetime, field_name: str = "datetime") -> datetime:
    if not isinstance(value, datetime):
        raise ValidationError(f"{field_name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValidationError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def parse_datetime(value: datetime | str, field_name: str = "datetime") -> datetime:
    """Parse an aware datetime or ISO-8601 string; reject naive values."""
    if isinstance(value, datetime):
        return require_aware(value, field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be an ISO-8601 datetime string")
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"{field_name} is not valid ISO-8601: {value!r}") from exc
    return require_aware(parsed, field_name)


def clean_text(value: object, field_name: str, *, required: bool = True) -> Optional[str]:
    if value is None:
        if required:
            raise ValidationError(f"{field_name} is required")
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"{field_name} must not be empty")
    return value or None


def threshold_fraction(value: float | int | str | Fraction) -> Fraction:
    """Return an exact threshold fraction in the open interval (0, 1).

    Floats are converted through ``str`` so 0.75 and 0.8 mean the decimal
    values a user typed, rather than their binary approximations.
    """
    try:
        result = value if isinstance(value, Fraction) else Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValidationError("attendance_threshold must be a number between 0 and 1") from exc
    if result <= 0 or result >= 1:
        raise ValidationError("attendance_threshold must be greater than 0 and less than 1")
    return result


@dataclass(slots=True)
class Subject:
    id: str
    name: str
    code: Optional[str] = None
    teacher: Optional[str] = None
    source: str = "manual"
    external_id: Optional[str] = None

    def __post_init__(self) -> None:
        self.id = clean_text(self.id, "subject.id")  # type: ignore[assignment]
        self.name = clean_text(self.name, "subject.name")  # type: ignore[assignment]
        self.code = clean_text(self.code, "subject.code", required=False)
        self.teacher = clean_text(self.teacher, "subject.teacher", required=False)
        self.source = clean_text(self.source, "subject.source")  # type: ignore[assignment]
        self.external_id = clean_text(self.external_id, "subject.external_id", required=False)


@dataclass(slots=True)
class WorkItem:
    id: str
    subject_id: str
    title: str
    kind: WorkKind | str
    deadline: datetime | str
    status: WorkStatus | str = WorkStatus.PENDING
    description: Optional[str] = None
    source: str = "manual"
    external_id: Optional[str] = None
    created_at: Optional[datetime | str] = None
    updated_at: Optional[datetime | str] = None

    def __post_init__(self) -> None:
        self.id = clean_text(self.id, "work_item.id")  # type: ignore[assignment]
        self.subject_id = clean_text(self.subject_id, "work_item.subject_id")  # type: ignore[assignment]
        self.title = clean_text(self.title, "work_item.title")  # type: ignore[assignment]
        try:
            self.kind = WorkKind(self.kind)
            self.status = WorkStatus(self.status)
        except ValueError as exc:
            raise ValidationError("work_item kind/status is not recognised") from exc
        self.deadline = parse_datetime(self.deadline, "work_item.deadline")
        self.description = clean_text(self.description, "work_item.description", required=False)
        self.source = clean_text(self.source, "work_item.source")  # type: ignore[assignment]
        self.external_id = clean_text(self.external_id, "work_item.external_id", required=False)
        if self.created_at is not None:
            self.created_at = parse_datetime(self.created_at, "work_item.created_at")
        if self.updated_at is not None:
            self.updated_at = parse_datetime(self.updated_at, "work_item.updated_at")


@dataclass(slots=True)
class AttendanceRecord:
    subject_id: str
    total_classes: int
    present_classes: int
    absent_classes: Optional[int] = None
    source: str = "manual"
    external_id: Optional[str] = None
    updated_at: Optional[datetime | str] = None

    def __post_init__(self) -> None:
        self.subject_id = clean_text(self.subject_id, "attendance.subject_id")  # type: ignore[assignment]
        for name in ("total_classes", "present_classes", "absent_classes"):
            value = getattr(self, name)
            if value is None and name == "absent_classes":
                continue
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError(f"attendance.{name} must be an integer")
            if value < 0:
                raise ValidationError(f"attendance.{name} must not be negative")
        if self.present_classes > self.total_classes:
            raise ValidationError("present_classes cannot exceed total_classes")
        if self.absent_classes is None:
            self.absent_classes = self.total_classes - self.present_classes
        if self.present_classes + self.absent_classes > self.total_classes:
            raise ValidationError("present_classes + absent_classes cannot exceed total_classes")
        self.source = clean_text(self.source, "attendance.source")  # type: ignore[assignment]
        self.external_id = clean_text(self.external_id, "attendance.external_id", required=False)
        if self.updated_at is not None:
            self.updated_at = parse_datetime(self.updated_at, "attendance.updated_at")


@dataclass(slots=True)
class UserSettings:
    attendance_threshold: float = 0.75
    # Seconds before a deadline.  Defaults: 1 day and 3 hours.
    reminder_offsets_seconds: tuple[int, ...] = (24 * 60 * 60, 3 * 60 * 60)
    # Percentage points above the threshold that still count as Warning.
    warning_margin_points: float = 5.0
    timezone_name: str = "Asia/Karachi"
    attendance_warnings_enabled: bool = True
    new_item_alerts_enabled: bool = True
    current_courses_only: bool = True

    def __post_init__(self) -> None:
        threshold_fraction(self.attendance_threshold)
        offsets: list[int] = []
        for offset in self.reminder_offsets_seconds:
            if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
                raise ValidationError("reminder offsets must be non-negative integer seconds")
            if offset not in offsets:
                offsets.append(offset)
        # Largest first: 1 day, then 3 hours.
        self.reminder_offsets_seconds = tuple(sorted(offsets, reverse=True))
        if isinstance(self.warning_margin_points, bool) or not isinstance(
            self.warning_margin_points, (int, float)
        ):
            raise ValidationError("warning_margin_points must be a number")
        if not 0 <= float(self.warning_margin_points) <= 100:
            raise ValidationError("warning_margin_points must be between 0 and 100")
        self.timezone_name = clean_text(self.timezone_name, "settings.timezone_name")  # type: ignore[assignment]
        try:
            ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValidationError(f"unknown timezone: {self.timezone_name}") from exc

    @property
    def threshold(self) -> Fraction:
        return threshold_fraction(self.attendance_threshold)

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)

    @property
    def reminder_offsets(self) -> tuple[timedelta, ...]:
        return tuple(timedelta(seconds=s) for s in self.reminder_offsets_seconds)
