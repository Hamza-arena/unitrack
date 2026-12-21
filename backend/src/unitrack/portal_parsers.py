"""Proof that one backend core serves many portal layouts.

Hamza's question (2026-12-21): if the reader is built for one university
portal, will it get stuck on another university whose layout is different?
Yes -- a parser is layout-specific by design.  What does *not* change is
everything after parsing: validation, dedupe, storage, the chutti
calculator, dashboard and reminders all consume the same
:class:`~unitrack.adapters.SourceSnapshot`.

This module proves that with two deliberately different fake layouts
carrying the *same* underlying truth:

- Layout A (``examples/portal_a.html``) -- card-style LMS page: course
  cards, ``Due: 23 Dec 2026, 11:59 PM`` text, attendance table with
  columns Subject | Total | Present.
- Layout B (``examples/portal_b.html``) -- table-style ERP page: one
  assignments table, ``2026-12-23 23:59`` timestamps, status words
  "Not submitted"/"Done", attendance columns in a different order
  (Absent | Held | Course Code | Course) with present derived as
  held - absent.

Both parsers return a ``SourceSnapshot``; the tests import each into a
fresh backend and assert the dashboards agree number for number.

A layout the parser does not recognise raises :class:`AdapterLayoutError`
*before* anything is imported, so previously stored data stays untouched
and the dashboard keeps showing it with its old ``last_updated`` -- wrong
data is never silently shown as fresh data.

These are offline parsers over saved HTML.  No university is contacted, no
credentials are handled, and no CAPTCHA/OTP bypass exists.  A real adapter
would fetch pages only with the student's own account, the university's
permission, and an official API first where one exists.
"""
from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from .adapters import SourceAttendance, SourceSnapshot, SourceSubject, SourceWorkItem
from .models import ValidationError

PKT = ZoneInfo("Asia/Karachi")


class AdapterLayoutError(ValidationError):
    """The page does not match the layout this parser was built for.

    Raised before import, so stored data is left exactly as it was.
    """


# ---------------------------------------------------------------------------
# Tiny DOM-less extraction helpers (stdlib only)
# ---------------------------------------------------------------------------

class _Collector(HTMLParser):
    """Collect table rows and elements carrying data-* attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []          # table -> rows -> cells
        self.tagged: list[tuple[str, dict[str, str], str]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._stack: list[tuple[str, dict[str, str], list[str]]] = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        if any(k.startswith("data-") for k in attr):
            self._stack.append((tag, attr, []))

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self.tables.append(self._table)
            self._table = None
        # Close the innermost tagged element of this tag name.
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                t, attr, chunks = self._stack.pop(i)
                self.tagged.append((t, attr, " ".join("".join(chunks).split())))
                break

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        for _, _, chunks in self._stack:
            chunks.append(data)


def _parse(html: str) -> _Collector:
    collector = _Collector()
    collector.feed(html)
    collector.close()
    return collector


def _int(text: str, what: str) -> int:
    match = re.search(r"-?\d+", text or "")
    if not match:
        raise AdapterLayoutError(f"expected a number for {what}, got {text!r}")
    return int(match.group())


# ---------------------------------------------------------------------------
# Layout A -- card-style LMS page
# ---------------------------------------------------------------------------

def parse_portal_a(html: str, *, source: str = "portal-a") -> SourceSnapshot:
    """Parse the card layout: data-course cards + Subject|Total|Present."""
    page = _parse(html)

    subjects: dict[str, SourceSubject] = {}
    items: list[SourceWorkItem] = []
    for _tag, attr, text in page.tagged:
        if "data-course" in attr:
            code = attr["data-course"].strip()
            name = attr.get("data-name", "").strip()
            if not code or not name:
                raise AdapterLayoutError("course card missing data-course/data-name")
            subjects[code] = SourceSubject(code, name, code=code)
        elif "data-work" in attr:
            code = attr.get("data-course-ref", "").strip()
            title = attr.get("data-title", "").strip()
            kind = attr.get("data-kind", "").strip().lower()
            status = attr.get("data-status", "pending").strip().lower()
            due = re.search(r"Due:\s*(.+)", text)
            if not (code and title and kind and due):
                raise AdapterLayoutError(f"work card incomplete: {attr!r} {text!r}")
            try:
                deadline = datetime.strptime(
                    due.group(1).strip(), "%d %b %Y, %I:%M %p").replace(tzinfo=PKT)
            except ValueError as exc:
                raise AdapterLayoutError(f"unreadable deadline {due.group(1)!r}") from exc
            items.append(SourceWorkItem(
                attr["data-work"].strip(), code, title, kind, deadline, status=status))

    attendance: list[SourceAttendance] = []
    for table in page.tables:
        if not table:
            continue
        header = [c.strip().lower() for c in table[0]]
        if header[:3] != ["subject", "total", "present"]:
            continue
        for row in table[1:]:
            if len(row) < 3:
                raise AdapterLayoutError(f"attendance row too short: {row!r}")
            code = row[0].split()[0]
            attendance.append(SourceAttendance(
                code, total_classes=_int(row[1], "total"),
                present_classes=_int(row[2], "present")))

    if not subjects or not attendance:
        raise AdapterLayoutError(
            "layout A markers not found (course cards / Subject|Total|Present table); "
            "this page is not the layout this parser was built for")
    snapshot = SourceSnapshot(source=source, subjects=list(subjects.values()),
                              work_items=items, attendance=attendance)
    snapshot.validate()
    return snapshot


# ---------------------------------------------------------------------------
# Layout B -- table-style ERP page (different columns, dates, status words)
# ---------------------------------------------------------------------------

_STATUS_B = {"not submitted": "pending", "done": "submitted", "missed": "missed"}


def parse_portal_b(html: str, *, source: str = "portal-b") -> SourceSnapshot:
    """Parse the ERP layout: work table + Absent|Held|Course Code|Course."""
    page = _parse(html)
    subjects: dict[str, SourceSubject] = {}
    items: list[SourceWorkItem] = []
    attendance: list[SourceAttendance] = []

    for table in page.tables:
        if not table:
            continue
        header = [c.strip().lower() for c in table[0]]
        if header[:5] == ["id", "course", "task", "type", "deadline"]:
            for row in table[1:]:
                if len(row) < 6:
                    raise AdapterLayoutError(f"work row too short: {row!r}")
                item_id, code, title, kind, when, status_word = [c.strip() for c in row[:6]]
                status = _STATUS_B.get(status_word.lower())
                if status is None:
                    raise AdapterLayoutError(f"unknown status word {status_word!r}")
                try:
                    deadline = datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=PKT)
                except ValueError as exc:
                    raise AdapterLayoutError(f"unreadable deadline {when!r}") from exc
                items.append(SourceWorkItem(
                    item_id, code, title, kind.lower(), deadline, status=status))
        elif header[:4] == ["absent", "held", "course code", "course"]:
            for row in table[1:]:
                if len(row) < 4:
                    raise AdapterLayoutError(f"attendance row too short: {row!r}")
                absent = _int(row[0], "absent")
                held = _int(row[1], "held")
                code, name = row[2].strip(), row[3].strip()
                if not code or not name:
                    raise AdapterLayoutError(f"attendance row missing course: {row!r}")
                subjects[code] = SourceSubject(code, name, code=code)
                # This layout never prints "present"; it is derived, and a
                # negative result means the layout/numbers changed -- fail
                # loudly instead of importing nonsense.
                if absent > held:
                    raise AdapterLayoutError(
                        f"absent ({absent}) exceeds held ({held}) for {code}")
                attendance.append(SourceAttendance(
                    code, total_classes=held, present_classes=held - absent,
                    absent_classes=absent))

    if not subjects or not attendance or not items:
        raise AdapterLayoutError(
            "layout B markers not found (ERP work/attendance tables); "
            "this page is not the layout this parser was built for")
    snapshot = SourceSnapshot(source=source, subjects=list(subjects.values()),
                              work_items=items, attendance=attendance)
    snapshot.validate()
    return snapshot
