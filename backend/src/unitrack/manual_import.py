"""Manual import route for CAPTCHA/OTP universities (auto-sync skipped).

Formats:
- JSON: {"subjects": [...], "work_items": [...], "attendance": [...]}
  using the same field names as the source models.
- CSV: one row per record with a ``record_type`` column
  (subject | work | attendance); see ``CSV_TEMPLATE``.
- Photo/OCR: interface only.  No OCR engine is bundled and no photo is
  sent anywhere; a future on-device OCR implementation plugs in behind
  ``OcrEngine`` and its text output is parsed by ``parse_ocr_attendance_text``
  then shown to the student for confirmation before import.

Everything lands as a SourceSnapshot, so validation/dedupe/dashboard are
identical to the auto route.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Optional, Protocol, runtime_checkable

from .adapters import SourceAttendance, SourceSnapshot, SourceSubject, SourceWorkItem
from .models import ValidationError

CSV_TEMPLATE = """record_type,external_id,subject_external_id,name,title,kind,deadline,status,total_classes,present_classes
subject,CS201,,Data Structures,,,,,,
work,a1,CS201,,Linked List Lab,assignment,2026-12-23T23:59:00+05:00,pending,,
attendance,,CS201,,,,,,20,18
"""


MAX_IMPORT_BYTES = 1_000_000
MAX_IMPORT_ROWS = 5_000


def _strict_int(value, where: str) -> int:
    if isinstance(value, bool):
        raise ValidationError(f"{where} must be a whole number")
    if isinstance(value, int):
        result = value
    elif isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
        result = int(value.strip())
    else:
        raise ValidationError(f"{where} must be a whole number, got {value!r}")
    if result < 0 or result > 100_000:
        raise ValidationError(f"{where} out of range: {result}")
    return result


def _safe_text(value) -> str:
    if not isinstance(value, str):
        raise ValidationError("Expected text in manual import")
    text = value.strip()
    # Spreadsheet formula injection guard for any future export.
    if text[:1] in ("=", "+", "-", "@"):
        text = "'" + text
    return text


def _require(data: dict, key: str, where: str):
    if key not in data or data[key] in (None, ""):
        raise ValidationError(f"{where}: missing {key}")
    return data[key]


def snapshot_from_dict(data: dict, *, source: str) -> SourceSnapshot:
    if not isinstance(data, dict):
        raise ValidationError("manual import JSON must be an object")
    groups = ("subjects", "work_items", "attendance")
    if set(data) - set(groups):
        raise ValidationError("Unknown section in manual import")
    for key in groups:
        rows = data.get(key, [])
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValidationError(f"{key} must be a list of records")
        for row in rows:
            for field in ("external_id", "subject_external_id"):
                if field in row and (isinstance(row[field], bool)
                                     or not isinstance(row[field], (int, str))):
                    raise ValidationError(f"{field} must be text or a number")
            for field in ("code", "teacher", "description"):
                if row.get(field) is not None:
                    row[field] = _safe_text(row[field])
    count = sum(len(data.get(k, [])) for k in groups)
    if not 0 < count <= MAX_IMPORT_ROWS:
        raise ValidationError(f"Import must contain 1 to {MAX_IMPORT_ROWS} rows")
    subjects = [
        SourceSubject(
            external_id=str(_require(s, "external_id", "subject")),
            name=_safe_text(_require(s, "name", "subject")),
            code=s.get("code"), teacher=s.get("teacher"))
        for s in data.get("subjects") or []
    ]
    items = [
        SourceWorkItem(
            external_id=str(_require(i, "external_id", "work_item")),
            subject_external_id=str(_require(i, "subject_external_id", "work_item")),
            title=_safe_text(_require(i, "title", "work_item")),
            kind=str(i.get("kind") or "assignment"),
            deadline=_require(i, "deadline", "work_item"),
            status=str(i.get("status") or "pending"),
            description=i.get("description"))
        for i in data.get("work_items") or []
    ]
    attendance = [
        SourceAttendance(
            subject_external_id=str(_require(a, "subject_external_id", "attendance")),
            total_classes=_strict_int(_require(a, "total_classes", "attendance"),
                                      "attendance.total_classes"),
            present_classes=_strict_int(_require(a, "present_classes", "attendance"),
                                        "attendance.present_classes"),
            absent_classes=(_strict_int(a["absent_classes"], "attendance.absent_classes")
                            if a.get("absent_classes") not in (None, "") else None))
        for a in data.get("attendance") or []
    ]
    def unique(rows, field):
        found = {}
        for row in rows:
            key = getattr(row, field)
            if key in found and found[key] != row:
                raise ValidationError(f"Conflicting rows for {field} {key!r}")
            found[key] = row
        return list(found.values())

    for row in attendance:
        if row.absent_classes is None:
            row.absent_classes = row.total_classes - row.present_classes
        if row.absent_classes + row.present_classes != row.total_classes:
            raise ValidationError("Present and absent must add up to the total.")
    snapshot = SourceSnapshot(source=source, subjects=unique(subjects, "external_id"),
                              work_items=unique(items, "external_id"),
                              attendance=unique(attendance, "subject_external_id"))
    snapshot.validate()
    return snapshot


def import_json(text: str, *, source: str) -> SourceSnapshot:
    if len((text or "").encode()) > MAX_IMPORT_BYTES:
        raise ValidationError("manual import too large")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"manual import is not valid JSON: {exc}") from exc
    return snapshot_from_dict(data, source=source)


def import_csv(text: str, *, source: str) -> SourceSnapshot:
    if len((text or "").encode()) > MAX_IMPORT_BYTES:
        raise ValidationError("manual import too large")
    reader = csv.DictReader(io.StringIO((text or "").lstrip("\ufeff")), strict=True)
    if reader.fieldnames is None or "record_type" not in reader.fieldnames:
        raise ValidationError("manual CSV needs a record_type column (see CSV_TEMPLATE)")
    data: dict[str, list[dict]] = {"subjects": [], "work_items": [], "attendance": []}
    for line, row in enumerate(reader, start=2):
        if line - 1 > MAX_IMPORT_ROWS:
            raise ValidationError(f"manual import exceeds {MAX_IMPORT_ROWS} rows")
        kind = (row.get("record_type") or "").strip().lower()
        if None in row or not kind:
            raise ValidationError(f"CSV line {line} has missing or extra fields")
        clean = {k: (v.strip() if isinstance(v, str) else v)
                 for k, v in row.items() if k and v not in (None, "")}
        clean.pop("record_type", None)
        if kind == "subject":
            data["subjects"].append(clean)
        elif kind in ("work", "work_item", "assignment", "quiz"):
            if kind in ("assignment", "quiz"):
                clean.setdefault("kind", kind)
            data["work_items"].append(clean)
        elif kind == "attendance":
            data["attendance"].append(clean)
        elif kind:
            raise ValidationError(f"CSV line {line}: unknown record_type {kind!r}")
    return snapshot_from_dict(data, source=source)


def parse_upload(data: dict) -> SourceSnapshot:
    if set(data) != {"content", "format"} or not isinstance(data["content"], str):
        raise ValidationError("Supply a file as text with a CSV or JSON format.")
    text = data["content"]
    if len(text.encode()) > MAX_IMPORT_BYTES:
        raise ValidationError("Manual import too large")
    try:
        if data["format"] == "csv":
            return import_csv(text, source="manual")
        if data["format"] == "json":
            return import_json(text.lstrip("\ufeff"), source="manual")
    except (csv.Error, OverflowError, RecursionError, UnicodeError) as exc:
        raise ValidationError("Malformed import file") from exc
    raise ValidationError("Choose a CSV or JSON file.")


# ---------------------------------------------------------------------------
# Photo / OCR interface (stub -- no engine bundled, nothing leaves device)
# ---------------------------------------------------------------------------

@runtime_checkable
class OcrEngine(Protocol):
    def extract_text(self, image_bytes: bytes) -> str: ...


class OcrNotConfigured:
    """Default OCR: honestly unavailable until an on-device engine is wired."""

    def extract_text(self, image_bytes: bytes) -> str:
        raise ValidationError(
            "OCR is not configured; type the numbers manually or use CSV/JSON import")


_ATTENDANCE_LINE = re.compile(
    r"^([A-Za-z]{2,4}[- ]?\d{2,4})\D+(\d+)\D+(\d+)\s*$")


def parse_ocr_attendance_text(text: str) -> list[SourceAttendance]:
    """Parse OCR text lines like ``CS201 20 18`` (code total present).

    Result must be shown to the student for confirmation before import;
    OCR misreads are expected, not exceptional.
    """
    records: list[SourceAttendance] = []
    seen: set[str] = set()
    for raw in (text or "").splitlines():
        line = raw.strip()
        match = _ATTENDANCE_LINE.match(line)
        if not match:
            # A line that looks like a course code + numbers but does not
            # parse (OCR misread like CS2O1) must be loud, not skipped.
            if re.match(r"^[A-Za-z0-9]{4,}[- ]?\S*\s+\d+\s+\d+", line):
                raise ValidationError(
                    f"OCR line not recognised, confirm manually: {raw!r}")
            continue
        code = match.group(1).replace(" ", "").upper()
        if code in seen:
            raise ValidationError(f"duplicate OCR attendance for {code}")
        seen.add(code)
        total, present = int(match.group(2)), int(match.group(3))
        if present > total:
            raise ValidationError(
                f"OCR line impossible (present>total), confirm manually: {raw!r}")
        records.append(SourceAttendance(code, total_classes=total,
                                        present_classes=present))
    if not records:
        raise ValidationError("no attendance lines recognised in OCR text")
    return records
