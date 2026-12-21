"""Superior University ERP (Odoo) attendance adapter for UniTrack.

Built from a read-only inspection of Hamza's real ERP (2026-12-22):
Odoo login at /web/login (the student ID is case-sensitive -- the
uppercase form matters), attendance at /student/attendance showing
"ACTIVE CLASSES" cards grouped by term, and a detail page per course
with conducted/attended fields.

Rules carried over from that inspection and Hamza's correction:
- Future-term enrollment is NOT attendance.  Cards under a term that
  has not started yet (e.g. "Spring 2027" seen in December 2026) are
  next-year enrollment: they are excluded/hidden, their detail pages
  are not even fetched, and the review says so plainly.
- Only current/past-term courses where classes were actually
  recorded are imported.  Blank conducted/attended with zero detail
  rows means "no classes recorded yet" -- the ERP's default 100%
  percentage in that state is never treated as real attendance.
- The percentage printed by the ERP is ignored; UniTrack computes
  its own from conducted/attended.

The student's portal secret is handled by PortalScraperFlow._login
(entered exactly as typed, case preserved) and never reaches this
module.  Nothing is imported here: the result is a SourceSnapshot
that goes through the normal review-before-import flow.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from html.parser import HTMLParser

from .adapters import SourceAttendance, SourceSnapshot, SourceSubject

ADAPTER_VERSION = 1
ATTENDANCE_PATH = "/student/attendance"
_TERM_RE = re.compile(r"\b(Spring|Summer|Fall|Autumn|Winter)\s+(20\d\d)\b", re.I)
_TERM_START_MONTH = {"spring": 1, "summer": 6, "fall": 9, "autumn": 9,
                     "winter": 12}
_CODE_RE = re.compile(r"\b([A-Z]{2,4}\d{3,}[A-Z]?)\b")


@dataclass(slots=True)
class ErpCourse:
    external_id: str
    name: str
    code: str | None
    detail_path: str
    term_label: str = ""
    future: bool = False


@dataclass(slots=True)
class ErpResult:
    snapshot: SourceSnapshot
    warnings: list[str] = field(default_factory=list)
    pages_crawled: list[str] = field(default_factory=list)
    courses_seen: int = 0
    future_excluded: int = 0
    recorded: int = 0


def term_start(label: str) -> date | None:
    match = _TERM_RE.search(label or "")
    if not match:
        return None
    month = _TERM_START_MONTH[match.group(1).lower()]
    return date(int(match.group(2)), month, 1)


def is_future_term(label: str, now: datetime) -> bool:
    start = term_start(label)
    return bool(start and start > now.date())


# ---------------------------------------------------------------------------
# Attendance cards page
# ---------------------------------------------------------------------------

class _AnchorParser(HTMLParser):
    """Anchors with visible text and document position."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[int, str, str]] = []
        self._pos = 0
        self._href: str | None = None
        self._start = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        self._pos += 1
        if tag == "a":
            attr = {k.lower(): (v or "") for k, v in attrs}
            if attr.get("href"):
                self._href = attr["href"].strip()
                self._start = self._pos
                self._chunks = []

    def handle_data(self, data):
        self._pos += 1
        if self._href is not None:
            self._chunks.append(data)

    def handle_endtag(self, tag):
        self._pos += 1
        if tag == "a" and self._href is not None:
            text = " ".join("".join(self._chunks).split())
            self.anchors.append((self._start, self._href, text))
            self._href = None


def _visible_text(body: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", body or "")
    text = re.sub(r"(?s)<[^>]+>", "\n", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _clean_course_name(text: str, code: str | None) -> str:
    name = " ".join((text or "").split())
    name = _TERM_RE.sub("", name)
    name = re.sub(r"(?i)\b(active classes|conducted|attended|absent|"
                  r"percentage|attendance|view details?|details?)\b.*$",
                  "", name).strip(" -–—|·:")
    if code:
        name = re.sub(rf"\b{re.escape(code)}\b", "", name).strip(" -–—|·:")
    name = re.sub(r"\s{2,}", " ", name).strip(" -–—|·:")
    return name or (code or "Course")


def parse_attendance_cards(body: str, *, now: datetime) -> list[ErpCourse]:
    """Course cards from /student/attendance, each tagged with its term.

    A card is an anchor to an attendance detail page.  Its term is the
    last term heading (e.g. "Spring 2027") before it in the document.
    """
    text = _visible_text(body)
    # Term headings in visible-text order; anchors are matched to the
    # nearest preceding heading by scanning the raw HTML the same way.
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", body or "")
    term_marks = [(m.start(), f"{m.group(1).title()} {m.group(2)}")
                  for m in _TERM_RE.finditer(raw)]
    parser = _AnchorParser()
    parser.feed(raw)
    parser.close()

    courses: list[ErpCourse] = []
    seen: set[str] = set()
    # Anchor positions in the parser are token counts, not char offsets;
    # re-locate each href in the raw HTML to compare with term marks.
    search_from = 0
    for _pos, href, anchor_text in parser.anchors:
        path = urllib.parse.urlsplit(href).path
        if "attendance" not in path.lower():
            continue
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
        if (path.rstrip("/").endswith("/student/attendance")
                and not (query.get("id") or query.get("course_id"))):
            continue  # the list page itself, not a course detail
        found = raw.find(href, search_from)
        char_pos = found if found >= 0 else search_from
        if found >= 0:
            search_from = found + len(href)
        detail_id = path.rstrip("/").rsplit("/", 1)[-1]
        if not detail_id or detail_id in ("attendance",):
            detail_id = (query.get("id") or query.get("course_id") or [""])[0]
        external_id = f"erp-course-{detail_id}" if detail_id else \
            "erp-course-" + re.sub(r"[^a-z0-9]+", "-",
                                    anchor_text.lower()).strip("-")
        if external_id in seen:
            continue
        term_label = ""
        for mark_pos, label in term_marks:
            if mark_pos < char_pos:
                term_label = label
            else:
                break
        # A term written inside the card itself wins over the heading.
        own_term = _TERM_RE.search(anchor_text)
        if own_term:
            term_label = f"{own_term.group(1).title()} {own_term.group(2)}"
        code_match = _CODE_RE.search(anchor_text)
        code = code_match.group(1) if code_match else None
        name = _clean_course_name(anchor_text, code)
        seen.add(external_id)
        courses.append(ErpCourse(
            external_id=external_id, name=name, code=code,
            detail_path=path + (("?" + urllib.parse.urlsplit(href).query)
                                if urllib.parse.urlsplit(href).query else ""),
            term_label=term_label,
            future=is_future_term(term_label, now)))
    if not courses and "active classes" not in text.lower():
        raise ValueError(
            "logged in, but the ERP attendance page was not recognised "
            "(session may have expired or the layout changed); stopped, "
            "nothing was imported.")
    return courses


# ---------------------------------------------------------------------------
# Course detail page
# ---------------------------------------------------------------------------

def _labelled_number(text: str, labels: tuple[str, ...]) -> int | None:
    for label in labels:
        match = re.search(
            rf"(?i)\b{label}\b\s*[:\-]?\s*(?:(\d+)(?![\d./%-]))?", text)
        if match:
            return int(match.group(1)) if match.group(1) else None
    return None


def parse_attendance_detail(body: str) -> tuple[int | None, int | None, int]:
    """(conducted, attended, detail_rows); blank fields stay None.

    The printed percentage is deliberately ignored: with blank fields
    the ERP shows a default 100%, which is not real attendance.
    """
    text = _visible_text(body)
    conducted = _labelled_number(text, (
        "classes conducted", "conducted classes", "conducted",
        "classes held", "total classes", "held"))
    attended = _labelled_number(text, (
        "classes attended", "attended classes", "attended",
        "present classes", "present"))
    # Detail rows: table rows carrying a date or a present/absent mark.
    rows = 0
    present_rows = marked_rows = 0
    for row_html in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", body or ""):
        row_text = " ".join(re.sub(r"<[^>]+>", " ", row_html).split())
        if not row_text or re.search(r"(?i)\b(date|conducted|attended)\b",
                                     row_text) and not re.search(
                                         r"\d{1,2}[-/ ]\w{3,}", row_text):
            continue
        if re.search(r"\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}", row_text) \
                or re.search(r"(?i)\b(present|absent|leave)\b", row_text):
            rows += 1
            if re.search(r"(?i)\b(present|absent|leave)\b", row_text):
                marked_rows += 1
            if re.search(r"(?i)\bpresent\b", row_text):
                present_rows += 1
    if conducted is None and rows and marked_rows == rows:
        conducted = rows
    if attended is None and rows and marked_rows == rows == conducted:
        attended = present_rows
    return conducted, attended, rows


# ---------------------------------------------------------------------------
# Fetch through an authenticated PortalSession
# ---------------------------------------------------------------------------

def fetch_erp_snapshot(session, *, source: str,
                       now: datetime | None = None) -> ErpResult:
    """Read current/past-term recorded attendance only.

    Future-term enrollment cards are excluded without fetching their
    detail pages.  Raises ValueError with a plain message when the
    ERP layout is not recognised; imports nothing itself.
    """
    now = now or datetime.now(timezone.utc)
    base = f"{session.origin[0]}://{session.origin[1]}"
    if session.origin[2] not in (80, 443):
        base += f":{session.origin[2]}"
    warnings: list[str] = []
    pages: list[str] = []

    response = session.request("GET", f"{base}{ATTENDANCE_PATH}")
    pages.append(ATTENDANCE_PATH)
    if response.status in (401, 403) or 'type="password"' in response.body:
        raise ValueError(
            "the ERP session expired or login was refused while reading "
            "attendance; stopped, nothing was imported. Check your ID "
            "exactly as issued (uppercase letters matter) and try again.")
    if response.status >= 400:
        raise ValueError(
            f"the ERP attendance page returned HTTP {response.status}; "
            "nothing was imported.")
    courses = parse_attendance_cards(response.body, now=now)

    future = [c for c in courses if c.future]
    current = [c for c in courses if not c.future]
    if future:
        terms = sorted({c.term_label for c in future if c.term_label})
        warnings.append(
            f"{len(future)} future-term enrollment course(s)"
            f"{' (' + ', '.join(terms) + ')' if terms else ''} were "
            "excluded and hidden: next-term enrollment is not "
            "attendance. Only current/past-term courses with recorded "
            "classes are in this review.")

    subjects: list[SourceSubject] = []
    attendance: list[SourceAttendance] = []
    blank = 0
    if len(current) > 40:
        warnings.append(f"Only the first 40 of {len(current)} eligible courses were checked.")
    for course in current[:40]:  # bounded detail fetches
        detail = session.request("GET", f"{base}{course.detail_path}")
        pages.append(urllib.parse.urlsplit(course.detail_path).path)
        if detail.status in (401, 403) or 'type="password"' in detail.body:
            raise ValueError(
                "the ERP session expired while reading a course detail "
                "page; stopped, nothing was imported.")
        if detail.status >= 400:
            warnings.append(
                f"{course.name}: detail page returned HTTP "
                f"{detail.status}; skipped.")
            continue
        conducted, attended, _rows = parse_attendance_detail(detail.body)
        if not conducted:
            # Blank/zero conducted = no classes recorded yet.  The
            # ERP's default 100% here is not real attendance.
            blank += 1
            continue
        if attended is None:
            warnings.append(
                f"{course.name}: missing attended count. Skipped this course "
                "because its attendance could not be verified.")
            continue
        if attended > conducted:
            warnings.append(
                f"{course.name}: attended ({attended}) is more than "
                f"conducted ({conducted}) on the ERP; skipped so wrong "
                "numbers are not imported.")
            continue
        subjects.append(SourceSubject(
            external_id=course.external_id, name=course.name,
            code=course.code))
        attendance.append(SourceAttendance(
            subject_external_id=course.external_id,
            total_classes=conducted, present_classes=attended,
            absent_classes=conducted - attended))
    if blank:
        warnings.append(
            f"{blank} current/past-term course(s) have no classes "
            "recorded yet (blank conducted/attended on the ERP), so "
            "they were left out; a blank ERP percentage is not treated "
            "as 100% attendance.")
    warnings.insert(0,
        f"Review check: {len(subjects)} current/past-term course(s) "
        f"with recorded classes, {len(attendance)} attendance row(s); "
        f"{len(future)} future-term enrollment course(s) excluded/"
        "hidden. Compare these numbers with the ERP before confirming.")
    snapshot = SourceSnapshot(source=source, subjects=subjects,
                              work_items=[], attendance=attendance,
                              fetched_at=now)
    snapshot.validate()
    return ErpResult(snapshot=snapshot, warnings=warnings,
                     pages_crawled=pages, courses_seen=len(courses),
                     future_excluded=len(future), recorded=len(attendance))
