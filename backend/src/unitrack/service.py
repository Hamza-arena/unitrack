"""Framework-agnostic service/API layer.

Flutter (or the optional stdlib HTTP server) calls these pure-ish functions;
all rules live here and in the calculator/notifications modules.
"""
from __future__ import annotations

import hashlib
from uuid import uuid4
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from .adapters import SourceAdapter, SourceSnapshot
from .calculator import effective_status, summarise_attendance
from .models import (
    AttendanceRecord,
    Subject,
    UserSettings,
    ValidationError,
    WorkItem,
    WorkStatus,
    parse_datetime,
    require_aware,
)
from .notifications import (
    Notification,
    attendance_notifications,
    due_deadline_notifications,
    new_item_notifications,
)
from .repositories import StudentDataRepository
from .storage import LEGACY_USER_ID, Storage

Clock = Callable[[], datetime]


class FieldError(ValidationError):
    def __init__(self, name: str, message: str):
        super().__init__(message)
        self.field = name


def _allow_fields(data: dict, *fields: str) -> None:
    unknown = set(data) - set(fields)
    if unknown:
        name = sorted(unknown)[0]
        raise FieldError(name, f"Unknown field {name}")


def _text(data: dict, name: str, length: int, required: bool = True) -> str:
    value = data.get(name, "")
    if (not isinstance(value, str) or len(value.strip()) > length
            or (required and not value.strip())):
        raise FieldError(name, f"Enter {name.replace('_', ' ')} (up to {length} characters).")
    return value.strip()


def _instant(data: dict, field: str) -> datetime:
    try:
        return parse_datetime(data.get(field), field)
    except (ValidationError, OverflowError) as exc:
        raise FieldError(field, "Enter a valid date and time with a time zone.") from exc


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def humanise_remaining(seconds: float) -> str:
    if seconds < 0:
        return "overdue"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} minute" + ("s" if minutes != 1 else "")
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"


@dataclass(slots=True)
class ImportResult:
    source: str
    subjects_created: int = 0
    subjects_updated: int = 0
    items_created: int = 0
    items_updated: int = 0
    items_unchanged: int = 0
    attendance_updated: int = 0
    new_items: list[WorkItem] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "subjects_created": self.subjects_created,
            "subjects_updated": self.subjects_updated,
            "items_created": self.items_created,
            "items_updated": self.items_updated,
            "items_unchanged": self.items_unchanged,
            "attendance_updated": self.attendance_updated,
            "new_item_ids": [item.id for item in self.new_items],
        }


class UniTrackService:
    def __init__(self, db_path: str | Path = ":memory:", clock: Clock = _utc_now) -> None:
        self.storage = Storage(db_path)
        # Database pipeline: services talk to repositories, repositories
        # own the SQL.  Swapping the frontend or this service layer does
        # not touch the pipeline underneath.
        self.data = StudentDataRepository(self.storage)
        self.clock = clock

    def close(self) -> None:
        self.storage.close()

    # One student per database (the phone's DB).  The adapter registry is
    # shared conceptually across students; imported data is not.
    def bind_student(self, student_id: str) -> str:
        bound = self.storage.get_metadata("bound_student_id")
        if bound and bound != student_id:
            raise ValidationError(
                f"this database belongs to student {bound}; refusing to "
                f"mix in student {student_id} data")
        if not bound:
            self.storage.set_metadata("bound_student_id", student_id)
        return student_id

    @property
    def bound_student(self) -> Optional[str]:
        return self.storage.get_metadata("bound_student_id")

    def now(self) -> datetime:
        return require_aware(self.clock(), "clock")

    # -- settings ---------------------------------------------------------
    def get_settings(self, user_id: str = LEGACY_USER_ID) -> UserSettings:
        return self.storage.load_settings(user_id)

    def update_settings(self, settings: UserSettings,
                        user_id: str = LEGACY_USER_ID) -> UserSettings:
        return self.storage.save_settings(settings, user_id)

    def _subject_groups(self, user_id):
        """Group same-source subjects that are the same course.

        LMS tasks and ERP attendance carry the same course under
        different external ids; grouping by normalised name/code lets
        the app show one course row with both, not duplicates.
        """
        subjects = self.data.subjects(user_id)
        parent = {s.id: s.id for s in subjects}
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        by_key = {}
        for subject in subjects:
            keys = [(subject.source, "name", subject.name.strip().lower())]
            if subject.code:
                keys.append((subject.source, "code",
                             subject.code.strip().lower()))
            for key in keys:
                if key in by_key:
                    a, b = find(subject.id), find(by_key[key])
                    if a != b:
                        parent[b] = a
                else:
                    by_key[key] = subject.id
        groups = {}
        for subject in subjects:
            groups.setdefault(find(subject.id), []).append(subject)
        return list(groups.values())

    def _visible_subjects(self, user_id):
        subjects = self.data.subjects(user_id)
        if self.get_settings(user_id).current_courses_only:
            keys = self.storage.current_course_keys(user_id)
            if keys:
                current = [s for s in subjects
                           if (s.source, s.external_id) in keys]
                # ERP attendance may carry the same course under a
                # different external id; match by name/code so the
                # attendance stays visible with the current courses.
                names = {s.name.strip().lower() for s in current}
                codes = {s.code.strip().lower() for s in current if s.code}
                subjects = [s for s in subjects
                            if (s.source, s.external_id) in keys
                            or s.name.strip().lower() in names
                            or (s.code and s.code.strip().lower() in codes)]
        # One row per course: prefer the copy carrying attendance,
        # then the copy carrying tasks.
        attendance_ids = {r.subject_id for r in self.data.attendance(user_id)
                          if r.total_classes > 0}
        work_ids = {i.subject_id for i in self.data.work_items(user_id)}
        visible_ids = {s.id for s in subjects}
        canonical = []
        for group in self._subject_groups(user_id):
            members = [s for s in group if s.id in visible_ids]
            if not members:
                continue
            members.sort(key=lambda s: (s.id not in attendance_ids,
                                        s.id not in work_ids,
                                        s.name.lower()))
            canonical.append(members[0])
        return sorted(canonical, key=lambda s: s.name.lower())

    def _visible_subject_ids(self, user_id):
        """Canonical visible ids plus their duplicate-copy aliases."""
        canonical = {s.id for s in self._visible_subjects(user_id)}
        expanded = set(canonical)
        for group in self._subject_groups(user_id):
            if any(s.id in canonical for s in group):
                expanded.update(s.id for s in group)
        return expanded

    def _subject_alias_map(self, user_id):
        """Every duplicate-copy subject id -> canonical visible subject."""
        canonical = {s.id: s for s in self._visible_subjects(user_id)}
        alias = {}
        for group in self._subject_groups(user_id):
            chosen = next((s for s in group if s.id in canonical), None)
            if chosen is not None:
                for member in group:
                    alias[member.id] = canonical[chosen.id]
        return alias

    def _visible_items(self, user_id):
        visible = self._visible_subject_ids(user_id)
        return [i for i in self.data.work_items(user_id)
                if i.subject_id in visible]

    def _visible_attendance(self, user_id):
        visible = self._visible_subject_ids(user_id)
        return [r for r in self.data.attendance(user_id)
                if r.subject_id in visible]

    # -- manual CRUD ------------------------------------------------------
    def manual_subject(self, data: dict, uid: str) -> Subject:
        _allow_fields(data, "name", "code", "teacher", "allow_duplicate")
        name = _text(data, "name", 150)
        code = _text(data, "code", 40, False)
        teacher = _text(data, "teacher", 100, False)
        if data.get("allow_duplicate") is not True:
            for row in self.list_subjects(uid):
                if (row.name.casefold() == name.casefold()
                        or (code and code.casefold() == (row.code or "").casefold())):
                    raise FieldError("duplicate", "A subject with this name or code already exists.")
        return self.add_subject(Subject(uuid4().hex, name, code, teacher), uid)

    def _manual_subject_id(self, data: dict, uid: str) -> str:
        subject_id = _text(data, "subject_id", 100)
        subject = self.storage.get_subject(subject_id, uid)
        if not subject or subject.source != "manual":
            raise FieldError("subject_id", "Choose one of your manual subjects.")
        return subject_id

    def manual_task(self, data: dict, uid: str) -> WorkItem:
        _allow_fields(data, "subject_id", "title", "kind", "deadline", "description", "status")
        subject_id = self._manual_subject_id(data, uid)
        if data.get("kind") not in ("assignment", "quiz"):
            raise FieldError("kind", "Choose assignment or quiz.")
        if data.get("status", "pending") not in ("pending", "submitted"):
            raise FieldError("status", "Choose pending or submitted.")
        return self.add_work_item(WorkItem(
            uuid4().hex, subject_id, _text(data, "title", 200), data["kind"],
            _instant(data, "deadline"), status=data.get("status", "pending"),
            description=_text(data, "description", 2000, False)), uid)

    def manual_attendance(self, data: dict, uid: str) -> AttendanceRecord:
        _allow_fields(data, "subject_id", "total_classes", "present_classes")
        subject_id = self._manual_subject_id(data, uid)
        for field in ("total_classes", "present_classes"):
            if type(data.get(field)) is not int or not 0 <= data[field] <= 9999:
                raise FieldError(field, "Enter a whole number between 0 and 9,999.")
        if data["present_classes"] > data["total_classes"]:
            raise FieldError("present_classes", "Present cannot exceed total classes.")
        return self.set_attendance(AttendanceRecord(
            subject_id, data["total_classes"], data["present_classes"]), uid)

    def add_subject(self, subject: Subject, user_id: str = LEGACY_USER_ID) -> Subject:
        result = self.storage.upsert_subject(subject, user_id)
        self.storage.touch_last_updated(self.now(), user_id=user_id)
        return result

    def add_work_item(self, item: WorkItem, user_id: str = LEGACY_USER_ID) -> WorkItem:
        now = self.now()
        if item.created_at is None:
            item.created_at = now
        item.updated_at = now
        result = self.storage.upsert_work_item(item, user_id)
        self.storage.touch_last_updated(now, user_id=user_id)
        return result

    def set_attendance(self, record: AttendanceRecord,
                       user_id: str = LEGACY_USER_ID) -> AttendanceRecord:
        record.updated_at = self.now()
        result = self.storage.upsert_attendance(record, user_id)
        self.storage.touch_last_updated(self.now(), user_id=user_id)
        return result

    def list_subjects(self, user_id: str = LEGACY_USER_ID) -> list[Subject]:
        return self._visible_subjects(user_id)

    def set_work_item_status(self, item_id: str, status: str,
                             user_id: str = LEGACY_USER_ID) -> dict:
        """Mark one work item submitted, or undo that back to pending.

        Only ``pending``/``submitted`` are accepted: ``missed`` is derived
        from the deadline by :func:`effective_status`, never set by hand.
        Undoing a submission after the deadline therefore reads back as
        Missed, exactly as the dashboard computes it.
        """
        try:
            new_status = WorkStatus(status)
        except ValueError as exc:
            raise ValidationError(f"unknown work item status: {status!r}") from exc
        if new_status is WorkStatus.MISSED:
            raise ValidationError(
                "status 'missed' is derived from the deadline and cannot be set")
        item = self.storage.get_work_item(item_id, user_id)
        if item is None:
            raise ValidationError(f"unknown work item id: {item_id}")
        item.status = new_status
        item.updated_at = self.now()
        saved = self.storage.upsert_work_item(item, user_id)
        self.storage.touch_last_updated(self.now(), user_id=user_id)
        subjects = {s.id: s for s in self.data.subjects(user_id)}
        return self._item_view(saved, subjects, self.now(), self.get_settings(user_id))

    # -- personal calendar ------------------------------------------------
    def events(self, uid: str) -> list[dict]:
        return self.storage.list_events(uid)

    def save_event(self, uid: str, data: dict, event_id: str | None = None) -> dict | None:
        _allow_fields(data, "title", "starts_at", "detail")
        return self.storage.save_event(
            uid, event_id or uuid4().hex, _text(data, "title", 70),
            _instant(data, "starts_at"), _text(data, "detail", 500, False),
            self.now() if event_id is None else None)

    def delete_event(self, uid: str, event_id: str) -> bool:
        return self.storage.delete_event(uid, event_id)

    # -- views ------------------------------------------------------------
    def _item_view(self, item: WorkItem, subjects: dict[str, Subject],
                   now: datetime, settings: UserSettings) -> dict:
        deadline: datetime = item.deadline  # type: ignore[assignment]
        subject = subjects.get(item.subject_id)
        remaining = (deadline - now).total_seconds()
        return {
            "id": item.id,
            "subject_id": subject.id if subject else item.subject_id,
            "subject_name": subject.name if subject else item.subject_id,
            "title": item.title,
            "kind": item.kind.value,  # type: ignore[union-attr]
            "status": effective_status(item, now).value,
            "stored_status": item.status.value,  # type: ignore[union-attr]
            "deadline_utc": deadline.isoformat(),
            "deadline_local": deadline.astimezone(settings.timezone).isoformat(),
            "seconds_remaining": int(remaining),
            "time_remaining": humanise_remaining(remaining),
            "description": item.description,
            "source": item.source,
            "external_id": item.external_id,
        }

    def assignments(self, now: Optional[datetime] = None,
                    include_submitted: bool = True,
                    user_id: str = LEGACY_USER_ID) -> list[dict]:
        """All work items, nearest deadline first (pending/missed/submitted)."""
        now_utc = require_aware(now, "now") if now else self.now()
        settings = self.get_settings(user_id)
        subjects = self._subject_alias_map(user_id)
        items = self._visible_items(user_id)
        if not include_submitted:
            items = [i for i in items if effective_status(i, now_utc) is not WorkStatus.SUBMITTED]
        return [self._item_view(i, subjects, now_utc, settings) for i in items]

    def attendance_report(self, user_id: str = LEGACY_USER_ID) -> list[dict]:
        settings = self.get_settings(user_id)
        subjects = self._subject_alias_map(user_id)
        report = []
        seen_canonical = set()
        records = sorted(self._visible_attendance(user_id),
                         key=lambda r: -r.total_classes)
        for record in records:
            subject = subjects.get(record.subject_id)
            canonical_id = subject.id if subject else record.subject_id
            if canonical_id in seen_canonical:
                continue
            seen_canonical.add(canonical_id)
            summary = summarise_attendance(record, settings)
            row = summary.to_dict()
            row["subject_id"] = canonical_id
            row["subject_name"] = subject.name if subject else record.subject_id
            row["source"] = record.source
            row["updated_at"] = record.updated_at.isoformat() if record.updated_at else None  # type: ignore[union-attr]
            report.append(row)
        # Subjects with no attendance yet still appear, as Unknown.
        known = {row["subject_id"] for row in report}
        for subject in {s.id: s for s in subjects.values()}.values():
            if subject.id not in known:
                empty = AttendanceRecord(subject_id=subject.id, total_classes=0, present_classes=0)
                row = summarise_attendance(empty, settings).to_dict()
                row.update(subject_name=subject.name, source=None, updated_at=None)
                report.append(row)
        return sorted(report, key=lambda r: r["subject_name"].lower())

    def dashboard(self, now: Optional[datetime] = None,
                  user_id: str = LEGACY_USER_ID) -> dict:
        """Home-screen aggregation.

        * ``overdue``: pending items whose deadline has passed (now Missed).
        * ``today``: pending items due on the user's local calendar today.
        * ``this_week``: pending items due after today up to Sunday 23:59
          local time (ISO week).
        * ``pending``: every pending item, nearest deadline first.
        """
        now_utc = require_aware(now, "now") if now else self.now()
        settings = self.get_settings(user_id)
        subjects = self._subject_alias_map(user_id)
        items = self._visible_items(user_id)

        local_now = now_utc.astimezone(settings.timezone)
        today = local_now.date()
        sunday = today + timedelta(days=6 - today.weekday())
        week_end_local = datetime.combine(sunday, time.max, tzinfo=settings.timezone)

        overdue, today_items, week_items, pending = [], [], [], []
        counts = {"pending": 0, "submitted": 0, "missed": 0}
        for item in items:  # already deadline-sorted
            status = effective_status(item, now_utc)
            counts[status.value] += 1
            view = self._item_view(item, subjects, now_utc, settings)
            if status is WorkStatus.MISSED:
                overdue.append(view)
            elif status is WorkStatus.PENDING:
                pending.append(view)
                local_deadline = item.deadline.astimezone(settings.timezone)  # type: ignore[union-attr]
                if local_deadline.date() == today:
                    today_items.append(view)
                elif local_deadline <= week_end_local:
                    week_items.append(view)

        last_updated = self.storage.last_updated(user_id=user_id)
        return {
            "generated_at_utc": now_utc.isoformat(),
            "timezone": settings.timezone_name,
            "last_updated_utc": last_updated.isoformat() if last_updated else None,
            "counts": counts,
            "overdue": overdue,
            "today": today_items,
            "this_week": week_items,
            "pending": pending,
            "attendance": self.attendance_report(user_id),
        }

    # -- notifications ----------------------------------------------------
    def due_notifications(self, now: Optional[datetime] = None,
                          mark_sent: bool = False,
                          new_items: Optional[list[WorkItem]] = None,
                          user_id: str = LEGACY_USER_ID) -> list[Notification]:
        now_utc = require_aware(now, "now") if now else self.now()
        settings = self.get_settings(user_id)
        subjects = self._subject_alias_map(user_id)
        sent = self.storage.sent_notification_keys(user_id)
        items = self._visible_items(user_id)
        notifications = due_deadline_notifications(items, subjects, settings, now_utc, sent)
        notifications += attendance_notifications(
            self._visible_attendance(user_id), subjects, settings, now_utc, sent)
        if new_items is None and settings.new_item_alerts_enabled:
            queued = self.storage.queued_item_ids(user_id)
            new_items = [i for i in items if i.id in queued
                         and effective_status(i, now_utc) == WorkStatus.PENDING]
        if new_items:
            notifications += new_item_notifications(new_items, subjects, settings, now_utc, sent)
        notifications.sort(key=lambda n: (n.due_at, n.dedupe_key))
        if mark_sent:
            self.mark_notifications_sent(notifications, now_utc, user_id)
        return notifications

    def mark_notifications_sent(self, notifications: list[Notification],
                                now: Optional[datetime] = None,
                                user_id: str = LEGACY_USER_ID) -> int:
        now_utc = require_aware(now, "now") if now else self.now()
        count = 0
        with self.storage.atomic():
            for n in notifications:
                count += self.storage.mark_notification_sent(
                    n.dedupe_key, n.kind, n.title, n.body, now_utc, user_id=user_id)
                if n.kind == "new_item" and n.work_item_id:
                    self.storage.dequeue_item(n.work_item_id, user_id)
        return count

    def inbox(self, uid: str, displayed: list[str] | None = None) -> dict:
        # When both windows elapsed while offline show only the more recent one.
        due = self.due_notifications(user_id=uid)
        latest = {n.work_item_id: n for n in due if n.kind == "deadline_reminder"}
        visible = [n for n in due if n.kind != "deadline_reminder"
                   or latest[n.work_item_id] == n]
        if displayed is None:
            return {"notifications": [n.to_dict() for n in visible[:100]],
                    "unread_count": len(visible)}
        if (not isinstance(displayed, list) or len(displayed) > 100
                or not all(isinstance(key, str) for key in displayed)):
            raise FieldError("keys", "Supply up to 100 notification keys.")
        keys = set(displayed)
        selected = [n for n in visible if n.dedupe_key in keys]
        reminders = {n.work_item_id for n in selected if n.kind == "deadline_reminder"}
        self.mark_notifications_sent(
            [n for n in due if n in selected or
             (n.kind == "deadline_reminder" and n.work_item_id in reminders)], user_id=uid)
        return {"marked": len(selected), "unread_count": len(visible)-len(selected)}

    # -- sync / import ----------------------------------------------------
    @staticmethod
    def _stable_id(source: str, external_id: str) -> str:
        digest = hashlib.sha1(f"{source}:{external_id}".encode()).hexdigest()[:16]
        return f"{source}-{digest}"

    def import_snapshot(self, snapshot: SourceSnapshot,
                        now: Optional[datetime] = None,
                        user_id: str = LEGACY_USER_ID) -> ImportResult:
        """Validate then import a snapshot atomically-ish with dedupe/diff.

        Re-importing the same snapshot creates nothing new.  Changed titles,
        deadlines or statuses count as updates; brand-new items are returned
        in ``new_items`` for new-assignment alerts.
        """
        now_utc = require_aware(now, "now") if now else self.now()
        snapshot.validate()
        # Stale replay guard: an old snapshot must not regress newer data.
        fetched_at = snapshot.fetched_at or now_utc
        previous = self.storage.last_updated(source=snapshot.source, user_id=user_id)
        if previous is not None and fetched_at < previous:
            raise ValidationError(
                f"stale snapshot for {snapshot.source}: fetched "
                f"{fetched_at.isoformat()} before last import "
                f"{previous.isoformat()}; refusing to regress data")
        with self.storage.atomic():
            return self._import_snapshot_inner(snapshot, now_utc, user_id)

    def _import_snapshot_inner(self, snapshot: SourceSnapshot,
                               now_utc: datetime,
                               user_id: str = LEGACY_USER_ID) -> ImportResult:
        result = ImportResult(source=snapshot.source)

        subject_id_by_external: dict[str, str] = {}
        for source_subject in snapshot.subjects:
            existing = self.storage.find_subject_by_external(
                snapshot.source, source_subject.external_id, user_id)
            subject = Subject(
                id=existing.id if existing else self._stable_id(
                    snapshot.source, "subject:" + source_subject.external_id),
                name=source_subject.name, code=source_subject.code,
                teacher=source_subject.teacher, source=snapshot.source,
                external_id=source_subject.external_id,
            )
            saved = self.storage.upsert_subject(subject, user_id)
            subject_id_by_external[source_subject.external_id] = saved.id
            if existing is None:
                result.subjects_created += 1
            elif (existing.name, existing.code, existing.teacher) != (
                    saved.name, saved.code, saved.teacher):
                result.subjects_updated += 1

        def resolve_subject(external_id: str) -> str:
            if external_id in subject_id_by_external:
                return subject_id_by_external[external_id]
            existing = self.storage.find_subject_by_external(snapshot.source, external_id, user_id)
            if existing is None:
                raise ValidationError(
                    f"snapshot references unknown subject external_id: {external_id}")
            subject_id_by_external[external_id] = existing.id
            return existing.id

        for source_item in snapshot.work_items:
            existing = self.storage.find_work_item_by_external(
                snapshot.source, source_item.external_id, user_id)
            item = WorkItem(
                id=existing.id if existing else self._stable_id(
                    snapshot.source, "item:" + source_item.external_id),
                subject_id=resolve_subject(source_item.subject_external_id),
                title=source_item.title, kind=source_item.kind,
                deadline=source_item.deadline, status=source_item.status,
                description=source_item.description, source=snapshot.source,
                external_id=source_item.external_id,
                created_at=existing.created_at if existing else now_utc,
                updated_at=now_utc,
            )
            saved = self.storage.upsert_work_item(item, user_id)
            if existing is None:
                result.items_created += 1
                result.new_items.append(saved)
            elif (
                existing.subject_id, existing.title, existing.kind,
                existing.deadline, existing.status, existing.description,
            ) != (
                saved.subject_id, saved.title, saved.kind,
                saved.deadline, saved.status, saved.description,
            ):
                result.items_updated += 1
            else:
                result.items_unchanged += 1

        for source_attendance in snapshot.attendance:
            record = AttendanceRecord(
                subject_id=resolve_subject(source_attendance.subject_external_id),
                total_classes=source_attendance.total_classes,
                present_classes=source_attendance.present_classes,
                absent_classes=source_attendance.absent_classes,
                source=snapshot.source,
                external_id=source_attendance.external_id,
                updated_at=now_utc,
            )
            self.storage.upsert_attendance(record, user_id)
            result.attendance_updated += 1

        fetched_at = snapshot.fetched_at or now_utc
        if result.new_items and self.get_settings(user_id).new_item_alerts_enabled:
            self.storage.queue_new_items([i for i in result.new_items
                                          if effective_status(i, now_utc) == WorkStatus.PENDING],
                                         user_id)
        self.storage.touch_last_updated(fetched_at, source=snapshot.source,
                                        user_id=user_id)
        self.storage.touch_last_updated(now_utc, user_id=user_id)
        return result

    def sync(self, adapter: SourceAdapter, now: Optional[datetime] = None,
             user_id: str = LEGACY_USER_ID) -> ImportResult:
        now_utc = require_aware(now, "now") if now else self.now()
        try:
            snapshot = adapter.fetch_snapshot()
            if snapshot.source != adapter.source:
                raise ValidationError("adapter returned a snapshot for a different source")
            result = self.import_snapshot(snapshot, now=now_utc, user_id=user_id)
        except Exception as exc:
            self.storage.record_sync_run(adapter.source, now_utc, self.now(),
                                         "failed", {"error": str(exc)})
            raise
        self.storage.record_sync_run(adapter.source, now_utc, self.now(),
                                     "ok", result.to_dict())
        return result
