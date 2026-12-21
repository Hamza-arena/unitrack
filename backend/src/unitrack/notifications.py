"""Pure notification computation with an injectable clock.

Nothing here sends anything.  It computes which notifications are due at a
given instant; the caller (later: Flutter local notifications) displays them
and records them via storage so the same reminder never fires twice.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Optional

from .calculator import effective_status, summarise_attendance
from .models import (
    AttendanceRecord,
    AttendanceState,
    Subject,
    UserSettings,
    WorkItem,
    WorkStatus,
    require_aware,
)


@dataclass(frozen=True, slots=True)
class Notification:
    dedupe_key: str
    kind: str  # deadline_reminder | deadline_missed | new_item | attendance_warning
    title: str
    body: str
    due_at: datetime
    subject_id: Optional[str] = None
    work_item_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "dedupe_key": self.dedupe_key,
            "kind": self.kind,
            "title": self.title,
            "body": self.body,
            "due_at": self.due_at.isoformat(),
            "subject_id": self.subject_id,
            "work_item_id": self.work_item_id,
        }


def _offset_label(offset: timedelta) -> str:
    seconds = int(offset.total_seconds())
    if seconds % 86400 == 0 and seconds:
        days = seconds // 86400
        return f"{days} day" + ("s" if days != 1 else "")
    if seconds % 3600 == 0 and seconds:
        hours = seconds // 3600
        return f"{hours} hour" + ("s" if hours != 1 else "")
    if seconds % 60 == 0 and seconds:
        minutes = seconds // 60
        return f"{minutes} minute" + ("s" if minutes != 1 else "")
    return f"{seconds} seconds"


def due_deadline_notifications(
    items: Iterable[WorkItem],
    subjects_by_id: dict[str, Subject],
    settings: UserSettings,
    now: datetime,
    already_sent: Iterable[str] = (),
) -> list[Notification]:
    """Reminders whose moment has arrived and whose deadline is still ahead.

    A reminder for offset X is due when ``deadline - X <= now < deadline``.
    If the app was closed through both reminder moments, both are returned
    once (the UI may collapse them); dedupe keys stop any repeat.  After the
    deadline, a single ``deadline_missed`` notification replaces reminders.
    Submitted items never notify.
    """
    now_utc = require_aware(now, "now")
    sent = set(already_sent)
    result: list[Notification] = []

    for item in items:
        status = effective_status(item, now_utc)
        subject = subjects_by_id.get(item.subject_id)
        subject_name = subject.name if subject else item.subject_id
        deadline: datetime = item.deadline  # type: ignore[assignment]

        if status is WorkStatus.MISSED and item.status is WorkStatus.PENDING:
            key = f"missed:{item.id}:{deadline.isoformat()}"
            if key not in sent:
                result.append(Notification(
                    dedupe_key=key, kind="deadline_missed",
                    title=f"Missed: {item.title}",
                    body=f"{subject_name} {item.kind.value} deadline has passed.",  # type: ignore[union-attr]
                    due_at=deadline, subject_id=item.subject_id, work_item_id=item.id,
                ))
            continue
        if status is not WorkStatus.PENDING:
            continue

        for offset in settings.reminder_offsets:
            fire_at = deadline - offset
            if fire_at <= now_utc < deadline:
                key = f"reminder:{item.id}:{int(offset.total_seconds())}:{deadline.isoformat()}"
                if key in sent:
                    continue
                result.append(Notification(
                    dedupe_key=key, kind="deadline_reminder",
                    title=f"{_offset_label(offset).replace(' ', '-').rstrip('s')} reminder · {item.title}",
                    body=f"{subject_name} · Due {deadline.astimezone(settings.timezone):%d %b, %H:%M} {settings.timezone_name}",
                    due_at=fire_at, subject_id=item.subject_id, work_item_id=item.id,
                ))

    return sorted(result, key=lambda n: (n.due_at, n.dedupe_key))


def new_item_notifications(
    new_items: Iterable[WorkItem],
    subjects_by_id: dict[str, Subject],
    settings: UserSettings,
    now: datetime,
    already_sent: Iterable[str] = (),
) -> list[Notification]:
    if not settings.new_item_alerts_enabled:
        return []
    now_utc = require_aware(now, "now")
    sent = set(already_sent)
    result = []
    for item in new_items:
        key = f"new:{item.source}:{item.external_id or item.id}"
        if key in sent:
            continue
        subject = subjects_by_id.get(item.subject_id)
        subject_name = subject.name if subject else item.subject_id
        result.append(Notification(
            dedupe_key=key, kind="new_item",
            title=f"New {item.kind.value}: {item.title}",  # type: ignore[union-attr]
            body=f"{subject_name} · Due {item.deadline.astimezone(settings.timezone):%d %b, %H:%M} {settings.timezone_name}",
            due_at=item.created_at or now_utc, subject_id=item.subject_id, work_item_id=item.id,
        ))
    return result


def attendance_notifications(
    records: Iterable[AttendanceRecord],
    subjects_by_id: dict[str, Subject],
    settings: UserSettings,
    now: datetime,
    already_sent: Iterable[str] = (),
) -> list[Notification]:
    """Warning/Short alerts, deduped per exact attendance snapshot.

    The key contains total/present/threshold/state, so the alert fires once
    for a given situation and again only when the numbers actually change.
    """
    if not settings.attendance_warnings_enabled:
        return []
    now_utc = require_aware(now, "now")
    sent = set(already_sent)
    result = []
    for record in records:
        summary = summarise_attendance(record, settings)
        if summary.state not in (AttendanceState.WARNING, AttendanceState.SHORT):
            continue
        key = (
            f"attendance:{record.subject_id}:{record.total_classes}:"
            f"{record.present_classes}:{settings.attendance_threshold}:{summary.state.value}"
        )
        if key in sent:
            continue
        subject = subjects_by_id.get(record.subject_id)
        subject_name = subject.name if subject else record.subject_id
        if summary.state is AttendanceState.SHORT:
            body = (
                f"Attendance {summary.percentage:.1f}% is below "
                f"{summary.threshold_percentage:.0f}%. Attend the next "
                f"{summary.classes_needed} class(es) to recover."
            )
            title = f"Attendance short: {subject_name}"
        else:
            body = (
                f"Attendance {summary.percentage:.1f}% is near the "
                f"{summary.threshold_percentage:.0f}% limit. "
                f"You can miss {summary.can_miss} more class(es)."
            )
            title = f"Attendance warning: {subject_name}"
        result.append(Notification(
            dedupe_key=key, kind="attendance_warning", title=title, body=body,
            due_at=now_utc, subject_id=record.subject_id,
        ))
    return result
