"""LMS/ERP sync adapter interface.

No real university is contacted here and no credentials are handled.  A
future adapter (official API first, Moodle web service second, permitted
page parsing last) only has to return a :class:`SourceSnapshot`; validation,
dedupe and storage are shared.  CAPTCHA/OTP bypass is explicitly out of scope.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional, Protocol, runtime_checkable

from .models import ValidationError, clean_text, parse_datetime


@dataclass(slots=True)
class SourceSubject:
    external_id: str
    name: str
    code: Optional[str] = None
    teacher: Optional[str] = None

    def __post_init__(self) -> None:
        self.external_id = clean_text(self.external_id, "source_subject.external_id")  # type: ignore[assignment]
        self.name = clean_text(self.name, "source_subject.name")  # type: ignore[assignment]
        self.code = clean_text(self.code, "source_subject.code", required=False)
        self.teacher = clean_text(self.teacher, "source_subject.teacher", required=False)


@dataclass(slots=True)
class SourceWorkItem:
    external_id: str
    subject_external_id: str
    title: str
    kind: str  # assignment | quiz
    deadline: datetime | str
    status: str = "pending"  # pending | submitted | missed
    description: Optional[str] = None

    def __post_init__(self) -> None:
        self.external_id = clean_text(self.external_id, "source_item.external_id")  # type: ignore[assignment]
        self.subject_external_id = clean_text(
            self.subject_external_id, "source_item.subject_external_id")  # type: ignore[assignment]
        self.title = clean_text(self.title, "source_item.title")  # type: ignore[assignment]
        if self.kind not in ("assignment", "quiz"):
            raise ValidationError("source_item.kind must be 'assignment' or 'quiz'")
        if self.status not in ("pending", "submitted", "missed"):
            raise ValidationError("source_item.status is not recognised")
        self.deadline = parse_datetime(self.deadline, "source_item.deadline")
        self.description = clean_text(self.description, "source_item.description", required=False)


@dataclass(slots=True)
class SourceAttendance:
    subject_external_id: str
    total_classes: int
    present_classes: int
    absent_classes: Optional[int] = None
    external_id: Optional[str] = None

    def __post_init__(self) -> None:
        self.subject_external_id = clean_text(
            self.subject_external_id, "source_attendance.subject_external_id")  # type: ignore[assignment]
        # Range checks happen when converting to AttendanceRecord during import.


@dataclass(slots=True)
class SourceSnapshot:
    source: str
    subjects: list[SourceSubject] = field(default_factory=list)
    work_items: list[SourceWorkItem] = field(default_factory=list)
    attendance: list[SourceAttendance] = field(default_factory=list)
    fetched_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        self.source = clean_text(self.source, "snapshot.source")  # type: ignore[assignment]
        if self.fetched_at is not None:
            self.fetched_at = parse_datetime(self.fetched_at, "snapshot.fetched_at")

    def validate(self) -> None:
        """Cross-reference and duplicate checks before anything is stored."""
        subject_ids: set[str] = set()
        for subject in self.subjects:
            if subject.external_id in subject_ids:
                raise ValidationError(f"duplicate subject external_id: {subject.external_id}")
            subject_ids.add(subject.external_id)

        item_ids: set[str] = set()
        for item in self.work_items:
            if item.external_id in item_ids:
                raise ValidationError(f"duplicate work item external_id: {item.external_id}")
            item_ids.add(item.external_id)
            if subject_ids and item.subject_external_id not in subject_ids:
                raise ValidationError(
                    f"work item {item.external_id} references unknown subject "
                    f"{item.subject_external_id}")
        attendance_subjects: set[str] = set()
        for record in self.attendance:
            for name in ("total_classes", "present_classes", "absent_classes"):
                value = getattr(record, name)
                if value is None and name == "absent_classes":
                    continue
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise ValidationError(f"attendance.{name} must be a non-negative integer")
            if record.present_classes > record.total_classes:
                raise ValidationError("present_classes cannot exceed total_classes")
            if record.absent_classes is not None and \
                    record.present_classes + record.absent_classes > record.total_classes:
                raise ValidationError(
                    "present_classes + absent_classes cannot exceed total_classes")
            if record.subject_external_id in attendance_subjects:
                raise ValidationError(
                    f"duplicate attendance for subject {record.subject_external_id}")
            attendance_subjects.add(record.subject_external_id)
            if subject_ids and record.subject_external_id not in subject_ids:
                raise ValidationError(
                    f"attendance references unknown subject {record.subject_external_id}")


@runtime_checkable
class SourceAdapter(Protocol):
    """Anything that can fetch one snapshot from an LMS/ERP-like source."""

    source: str

    def fetch_snapshot(self) -> SourceSnapshot:
        ...


class SampleAdapter:
    """Deterministic fake adapter for development and tests.

    Deadlines are relative to an injectable base time so examples and tests
    never rot.  This is sample data only — no university system is touched.
    """

    source = "sample"

    def __init__(self, base_time: Optional[datetime] = None) -> None:
        self.base_time = base_time or datetime.now(timezone.utc)

    def fetch_snapshot(self) -> SourceSnapshot:
        now = self.base_time
        return SourceSnapshot(
            source=self.source,
            fetched_at=now,
            subjects=[
                SourceSubject("CS-201", "Data Structures", code="CS201", teacher="Sample Teacher"),
                SourceSubject("AI-301", "Artificial Intelligence", code="AI301"),
                SourceSubject("MATH-101", "Calculus", code="MTH101"),
            ],
            work_items=[
                SourceWorkItem("a1", "CS-201", "Linked List Lab", "assignment",
                               now + timedelta(hours=5)),
                SourceWorkItem("q1", "AI-301", "Search Algorithms Quiz", "quiz",
                               now + timedelta(days=2)),
                SourceWorkItem("a2", "MATH-101", "Limits Worksheet", "assignment",
                               now + timedelta(days=6), status="submitted"),
            ],
            attendance=[
                SourceAttendance("CS-201", total_classes=20, present_classes=18),
                SourceAttendance("AI-301", total_classes=16, present_classes=12),
                SourceAttendance("MATH-101", total_classes=20, present_classes=13),
            ],
        )
