"""Turn extracted UniTrack data into actionable student insights."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


_FIELDS = ("attendance", "subjects", "deadlines", "grades", "fees")


def _parse_date(s: str) -> datetime | None:
    """Parse the supported portal date formats, returning None on failure."""
    if not isinstance(s, str):
        return None
    value = " ".join(s.strip().split())
    formats = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y")
    for date_format in formats:
        try:
            return datetime.strptime(value, date_format)
        except ValueError:
            continue
    return None


def _number(value: Any) -> float | None:
    """Convert a numeric value or numeric text into a float."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        value = value.replace(",", "")
        for token in value.replace("%", " ").split():
            try:
                return float(token)
            except ValueError:
                continue
    return None


def _minimum_attendance(profile: dict) -> float:
    """Read and clamp the configured minimum attendance percentage."""
    value = _number(profile.get("min_attendance", 75))
    return 75.0 if value is None else max(0.0, min(100.0, value))


def _total_classes(profile: dict) -> int:
    """Read the profile fallback class count as a non-negative integer."""
    value = _number(profile.get("total_classes", 0))
    return max(0, int(value or 0))


def _attendance_counts(record: dict, percent: float, fallback_total: int) -> tuple[int, int]:
    """Resolve attended and total classes from a record or profile fallback."""
    total_value = record.get("total") or record.get("total_classes") or record.get("classes")
    attended_value = (
        record.get("attended")
        or record.get("present")
        or record.get("present_classes")
        or record.get("classes_attended")
    )
    total_number = _number(total_value)
    attended_number = _number(attended_value)
    total = max(0, int(total_number)) if total_number is not None else fallback_total
    attended = (
        int(round(attended_number))
        if attended_number is not None
        else int(round(percent * total / 100)) if total else 0
    )
    return min(max(0, attended), total), total


def _needed_classes(attended: int, total: int, minimum: float) -> int:
    """Calculate the smallest consecutive-attendance count reaching minimum."""
    if total <= 0 or minimum <= 0 or attended * 100 >= minimum * total:
        return 0
    if minimum >= 100:
        return 0
    quotient = (minimum * total - 100 * attended) / (100 - minimum)
    result = int(quotient)
    return result + 1 if quotient > result else result


def _attendance_risks(data: dict, minimum: float, fallback_total: int) -> list[dict]:
    """Generate medium/high insights for subjects below minimum attendance."""
    records = data.get("attendance", [])
    if not isinstance(records, list):
        return []
    result: list[dict] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        subject = str(record.get("subject", "")).strip()
        percent = _number(record.get("percent"))
        if not subject or percent is None or percent >= minimum:
            continue
        percent = max(0.0, min(100.0, percent))
        attended, total = _attendance_counts(record, percent, fallback_total)
        needed = _needed_classes(attended, total, minimum)
        action = (
            f"Attend the next {needed} consecutive "
            f"{'class' if needed == 1 else 'classes'} to reach {minimum:.1f}%."
            if needed
            else "Review the attendance record with your department."
        )
        result.append({
            "type": "attendance_risk",
            "severity": "high" if percent < 65 else "medium",
            "subject": subject,
            "message": f"{subject} attendance is {percent:.1f}%, below {minimum:.1f}%.",
            "action": action,
        })
    return result


def _workload_spikes(data: dict, now: datetime) -> list[dict]:
    """Generate a high-priority insight for three or more seven-day deadlines."""
    deadlines = data.get("deadlines", [])
    if not isinstance(deadlines, list):
        return []
    start = now.date()
    end = start + timedelta(days=7)
    count = sum(
        1
        for value in deadlines
        if (parsed := _parse_date(str(value))) is not None
        and start <= parsed.date() <= end
    )
    return [
        {
            "type": "workload_spike",
            "severity": "high",
            "message": f"{count} deadlines in 7 days",
            "action": "Use study planner",
        }
    ] if count >= 3 else []


def _grade_trend(data: dict) -> list[dict]:
    """Generate an average and first-to-last grade trend insight."""
    grades = data.get("grades", [])
    if not isinstance(grades, list):
        return []
    percentages: list[float] = []
    for grade in grades:
        if not isinstance(grade, dict):
            continue
        score = _number(grade.get("score"))
        maximum = _number(grade.get("max_score")) or 100.0
        if score is not None and maximum > 0 and 0 <= score <= maximum:
            percentages.append(score * 100 / maximum)
    if not percentages:
        return []
    first, last = percentages[0], percentages[-1]
    trend = "up" if last > first else "down" if last < first else "stable"
    return [{
        "type": "grade_trend",
        "severity": "info",
        "message": f"Average {sum(percentages) / len(percentages):.1f}% — trend {trend}",
    }]


def _fee_reminders(data: dict, now: datetime) -> list[dict]:
    """Generate high-priority reminders for fees due within three days."""
    fees = data.get("fees", [])
    if not isinstance(fees, list):
        return []
    start = now.date()
    end = start + timedelta(days=3)
    result: list[dict] = []
    for fee in fees:
        if not isinstance(fee, dict):
            continue
        due_text = str(fee.get("due_date", "")).strip()
        due = _parse_date(due_text)
        if due is None or not start <= due.date() <= end:
            continue
        amount = fee.get("amount")
        result.append({
            "type": "fee_due",
            "severity": "high",
            "message": f"Fee of {amount} is due on {due_text}",
            "amount": amount,
        })
    return result


def _leave_budget(data: dict, minimum: float, fallback_total: int) -> list[dict]:
    """Generate a leave budget for the subject with the lowest percentage."""
    records = data.get("attendance", [])
    if not isinstance(records, list):
        return []
    worst_percent: float | None = None
    worst_attended = 0
    worst_total = 0
    for record in records:
        if not isinstance(record, dict):
            continue
        percent = _number(record.get("percent"))
        if percent is None:
            continue
        attended, total = _attendance_counts(record, percent, fallback_total)
        if worst_percent is None or percent < worst_percent:
            worst_percent = percent
            worst_attended = attended
            worst_total = total
    if worst_percent is None:
        return []
    if minimum <= 0 or worst_total <= 0:
        leaves = 0
    else:
        leaves = max(0, int(worst_attended * 100 / minimum - worst_total))
    return [{
        "type": "leave_budget",
        "severity": "info",
        "message": f"You can take {leaves} more leaves",
    }]


def _confidence(data: dict) -> float:
    """Return the proportion of extracted fields that contain data."""
    return sum(1 for field in _FIELDS if data.get(field)) / len(_FIELDS)


def generate_insights(data: dict, user_profile: dict) -> dict:
    """Generate attendance, workload, grade, fee, and leave insights."""
    now = datetime.now(timezone.utc)
    minimum = _minimum_attendance(user_profile)
    fallback_total = _total_classes(user_profile)
    insights: list[dict] = []
    insights.extend(_attendance_risks(data, minimum, fallback_total))
    insights.extend(_workload_spikes(data, now))
    insights.extend(_grade_trend(data))
    insights.extend(_fee_reminders(data, now))
    insights.extend(_leave_budget(data, minimum, fallback_total))
    high_count = sum(1 for insight in insights if insight.get("severity") == "high")
    return {
        "generated_at": now.isoformat(),
        "insights": insights,
        "priority_score": min(100, high_count * 25),
        "raw_data_confidence": _confidence(data),
    }


__all__ = ["generate_insights", "_parse_date"]
