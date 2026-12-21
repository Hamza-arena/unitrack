"""Attendance ('chutti') calculations and work-item status transitions."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from typing import Optional

from .models import (
    AttendanceRecord,
    AttendanceState,
    UserSettings,
    ValidationError,
    WorkItem,
    WorkStatus,
    require_aware,
    threshold_fraction,
)


def _validate_counts(total: int, present: int) -> None:
    for name, value in (("total_classes", total), ("present_classes", present)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(f"{name} must be an integer")
        if value < 0:
            raise ValidationError(f"{name} must not be negative")
    if present > total:
        raise ValidationError("present_classes cannot exceed total_classes")


def attendance_percentage(total: int, present: int) -> Optional[float]:
    _validate_counts(total, present)
    if total == 0:
        return None
    return present * 100.0 / total


def can_miss_classes(total: int, present: int, threshold: float | Fraction = 0.75) -> int:
    """How many *future* classes can be missed while staying at/above threshold.

    Exact formula: ``floor(P / threshold - T)``, never below zero.
    Example at 75%: T=20, P=18 -> floor(24 - 20) = 4.
    """
    _validate_counts(total, present)
    limit = threshold_fraction(threshold)
    return max(0, math.floor(Fraction(present, 1) / limit - total))


def classes_needed_if_short(total: int, present: int, threshold: float | Fraction = 0.75) -> int:
    """Consecutive future classes needed to climb back to the threshold.

    Exact formula: ``ceil((threshold*T - P) / (1 - threshold))``.
    At 75% this is exactly ``3*T - 4*P`` when positive.
    """
    _validate_counts(total, present)
    limit = threshold_fraction(threshold)
    missing = limit * total - present
    if missing <= 0:
        return 0
    return math.ceil(missing / (1 - limit))


@dataclass(frozen=True, slots=True)
class AttendanceSummary:
    subject_id: str
    total_classes: int
    present_classes: int
    absent_classes: int
    percentage: Optional[float]
    threshold_percentage: float
    can_miss: int
    classes_needed: int
    state: AttendanceState

    def to_dict(self) -> dict:
        return {
            "subject_id": self.subject_id,
            "total_classes": self.total_classes,
            "present_classes": self.present_classes,
            "absent_classes": self.absent_classes,
            "percentage": None if self.percentage is None else round(self.percentage, 2),
            "threshold_percentage": round(self.threshold_percentage, 2),
            "can_miss": self.can_miss,
            "classes_needed": self.classes_needed,
            "state": self.state.value,
        }


def summarise_attendance(record: AttendanceRecord, settings: UserSettings) -> AttendanceSummary:
    """Classify a subject Safe / Warning / Short / Unknown.

    * Short: percentage is below the threshold.
    * Warning: at/above threshold but within ``warning_margin_points``
      (default 5 points, e.g. 75–<80%), or only 0–1 further misses are safe.
    * Safe: above that band and at least 2 further misses are safe.
    * Unknown: no classes have been held yet (T=0).
    """
    total, present = record.total_classes, record.present_classes
    percentage = attendance_percentage(total, present)
    threshold_pct = float(settings.threshold * 100)
    can_miss = can_miss_classes(total, present, settings.threshold)
    needed = classes_needed_if_short(total, present, settings.threshold)

    if percentage is None:
        state = AttendanceState.UNKNOWN
    elif percentage < threshold_pct:
        state = AttendanceState.SHORT
    elif percentage < threshold_pct + float(settings.warning_margin_points) or can_miss <= 1:
        state = AttendanceState.WARNING
    else:
        state = AttendanceState.SAFE

    return AttendanceSummary(
        subject_id=record.subject_id,
        total_classes=total,
        present_classes=present,
        absent_classes=int(record.absent_classes or 0),
        percentage=percentage,
        threshold_percentage=threshold_pct,
        can_miss=can_miss,
        classes_needed=needed,
        state=state,
    )


def effective_status(item: WorkItem, now: datetime) -> WorkStatus:
    """Pending becomes Missed strictly after its deadline.

    Submitted work never flips to Missed.  At the exact deadline instant the
    item is still Pending (the deadline has not passed yet).
    """
    now_utc = require_aware(now, "now")
    if item.status is WorkStatus.PENDING and item.deadline < now_utc:  # type: ignore[operator]
        return WorkStatus.MISSED
    return item.status  # type: ignore[return-value]


def refresh_status(item: WorkItem, now: datetime) -> bool:
    """Apply the pending->missed transition in place; return True if changed."""
    new_status = effective_status(item, now)
    if new_status is not item.status:
        item.status = new_status
        return True
    return False
