"""Superior University LMS (Moodle) adapter for UniTrack.

Built from a read-only inspection of Hamza's real LMS (2026-12-22):
custom login form (no CAPTCHA/OTP seen), dashboard at /my/, course
overview AJAX-loaded, and standard Moodle index pages
/mod/assign/index.php + /mod/quiz/index.php per course with
server-rendered tables.  Deadlines live on the index pages, not the
course pages.

Rules carried over from that inspection:
- Classify by module type (which index page / URL), never by title:
  items called "Quiz" can be assignment-type.
- Dedupe by course-module id; stale course-page links are ignored
  because only index-page links are read.
- Blank due dates cannot be imported (the domain model requires a
  deadline): they are skipped and reported as review warnings.
- Dates are human-readable with no timezone: parsed as Asia/Karachi.
- Courses are filtered to the current term allowlist pattern
  (default: fullname contains "-F26-" and "BSAI-4B"); every other
  enrolled course is counted in a warning, never silently imported.

The student's portal secret is handled by PortalScraperFlow._login and
never reaches this module.  This module only reads pages through the
already-authenticated session.  Nothing is imported here: the result
is a SourceSnapshot that goes through the normal review-before-import
flow.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from .adapters import SourceSnapshot, SourceSubject, SourceWorkItem

PKT = ZoneInfo("Asia/Karachi")
ADAPTER_VERSION = 1
DEFAULT_TERM_MARKERS = ("-F26-", "BSAI-4B")


@dataclass(slots=True)
class MoodleCourse:
    course_id: int
    fullname: str
    shortname: str = ""

    @property
    def code(self) -> str:
        head = self.fullname.split("-", 1)[0].strip()
        return head or self.shortname or str(self.course_id)

    @property
    def display_name(self) -> str:
        # CAI601420-F26-...-BSAI-4B-lecture-Machine Learning (Theory)
        match = re.search(r"-(?:lecture|lab)-(.+)$", self.fullname, re.I)
        if match:
            return match.group(1).strip()
        return self.fullname.rsplit("-", 1)[-1].strip() or self.fullname


@dataclass(slots=True)
class MoodleResult:
    snapshot: SourceSnapshot
    warnings: list[str] = field(default_factory=list)
    pages_crawled: list[str] = field(default_factory=list)
    courses_seen: int = 0
    courses_kept: int = 0


# ---------------------------------------------------------------------------
# Table extraction preserving per-cell links
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class _Cell:
    text: str = ""
    href: str = ""


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[_Cell]]] = []
        self._table: list[list[_Cell]] | None = None
        self._row: list[_Cell] | None = None
        self._cell: _Cell | None = None
        self._chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr = {k.lower(): (v or "") for k, v in attrs}
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = _Cell()
            self._chunks = []
        elif tag == "a" and self._cell is not None and attr.get("href"):
            href = attr["href"].strip()
            # Keep the activity link; later icon/grade links in the same
            # cell must not replace the course-module link.
            if not self._cell.href or "/mod/" in href:
                self._cell.href = href

    def handle_data(self, data):
        if self._cell is not None:
            self._chunks.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._cell.text = " ".join("".join(self._chunks).split())
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self.tables.append(self._table)
            self._table = None


def _tables(body: str) -> list[list[list[_Cell]]]:
    parser = _TableParser()
    parser.feed(body or "")
    parser.close()
    return parser.tables


_DATE_FORMATS = (
    "%A, %d %B %Y, %I:%M %p",
    "%A, %d %B %Y, %H:%M",
    "%A, %d %b %Y, %I:%M %p",
    "%d %B %Y, %I:%M %p",
    "%d %b %Y, %I:%M %p",
    "%A %d %B %Y %I:%M %p",
    "%d %B %Y %I:%M %p",
    "%d %B %Y, %H:%M",
)


def parse_moodle_date(text: str) -> datetime | None:
    cleaned = " ".join((text or "").split())
    if not cleaned or cleaned in ("-", "—"):
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=PKT)
        except ValueError:
            continue
    return None


def _cmid(href: str) -> int | None:
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
    values = query.get("id") or []
    if values and values[0].isdigit():
        return int(values[0])
    return None


# ---------------------------------------------------------------------------
# Course discovery: Moodle AJAX service, HTML fallback
# ---------------------------------------------------------------------------

def extract_sesskey(body: str) -> str | None:
    match = re.search(r'"sesskey"\s*:\s*"([A-Za-z0-9]+)"', body or "")
    if match:
        return match.group(1)
    match = re.search(r"sesskey=([A-Za-z0-9]+)", body or "")
    return match.group(1) if match else None


def parse_courses_ajax(body: str) -> list[MoodleCourse]:
    try:
        payload = json.loads(body)
    except (ValueError, TypeError):
        return []
    if isinstance(payload, list) and payload:
        payload = payload[0]
    if not isinstance(payload, dict) or payload.get("error"):
        return []
    courses = (payload.get("data") or {}).get("courses") or []
    out = []
    for entry in courses:
        try:
            out.append(MoodleCourse(
                course_id=int(entry["id"]),
                fullname=str(entry.get("fullname") or "").strip(),
                shortname=str(entry.get("shortname") or "").strip()))
        except (KeyError, TypeError, ValueError):
            continue
    return [c for c in out if c.fullname]


def parse_courses_html(body: str) -> list[MoodleCourse]:
    seen: dict[int, MoodleCourse] = {}
    for href, _cid, text in re.findall(
            r'href=["\']([^"\']*/course/view\.php\?id=(\d+)[^"\']*)["\'][^>]*>(.*?)</a>',
            body or "", re.S | re.I):
        course_id = int(re.search(r"id=(\d+)", href).group(1))
        name = " ".join(re.sub(r"<[^>]+>", " ", text).split())
        if name and course_id not in seen:
            seen[course_id] = MoodleCourse(course_id, name)
    return list(seen.values())


def filter_current_term(courses: list[MoodleCourse],
                        markers: tuple[str, ...] = DEFAULT_TERM_MARKERS
                        ) -> list[MoodleCourse]:
    return [c for c in courses
            if all(marker in c.fullname for marker in markers)]


# ---------------------------------------------------------------------------
# Index pages
# ---------------------------------------------------------------------------

def parse_index_page(body: str, *, kind: str, course: MoodleCourse,
                     now: datetime) -> tuple[list[SourceWorkItem], list[str]]:
    """Parse one /mod/<kind>/index.php page. kind: assignment|quiz."""
    items: list[SourceWorkItem] = []
    warnings: list[str] = []
    module = "assign" if kind == "assignment" else "quiz"
    recognised = False
    empty_text = ("there are no assignments in this course" if kind == "assignment"
                  else "there are no quizzes in this course")
    if empty_text in " ".join((body or "").lower().split()):
        recognised = True
    def _find(header, *needles):
        for i, cell in enumerate(header):
            if any(n in cell for n in needles):
                return i
        return None
    for table in _tables(body):
        if not table:
            continue
        header = [c.text.strip().lower() for c in table[0]]
        if kind == "assignment":
            title_idx = _find(header, "assignment")
            due_idx = _find(header, "due date", "due")
        else:
            title_idx = _find(header, "name", "quiz")
            due_idx = _find(header, "quiz closes", "closes", "close date")
        if title_idx is None or due_idx is None or title_idx == due_idx:
            continue
        recognised = True
        sub_idx = _find(header, "submission")
        grade_idx = _find(header, "grade")
        for row in table[1:]:
            if len(row) <= max(title_idx, due_idx):
                continue
            title_cell = row[title_idx]
            title = title_cell.text.strip()
            if not title:
                continue
            cmid = _cmid(title_cell.href)
            if cmid is None or f"/mod/{module}/" not in title_cell.href:
                warnings.append(
                    f"{course.display_name}: skipped '{title}' "
                    "(no valid course-module link).")
                continue
            deadline = parse_moodle_date(row[due_idx].text)
            if deadline is None:
                warnings.append(
                    f"{course.display_name}: '{title}' has no due date "
                    "on the LMS, so it was not imported.")
                continue
            submission = (row[sub_idx].text.strip().lower()
                          if sub_idx is not None and len(row) > sub_idx else "")
            grade = (row[grade_idx].text.strip()
                     if grade_idx is not None and len(row) > grade_idx else "")
            if "submitted" in submission or (kind == "quiz" and grade not in ("", "-", "—")):
                status = "submitted"
            elif deadline < now:
                status = "missed"
            else:
                status = "pending"
            items.append(SourceWorkItem(
                external_id=f"moodle-{kind}-{cmid}",
                subject_external_id=f"moodle-course-{course.course_id}",
                title=title, kind=kind, deadline=deadline, status=status))
    if not recognised:
        # A login page (session expired) or changed layout must never
        # look like "zero tasks" — that would silently shrink counts.
        raise ValueError(
            f"{course.display_name}: the LMS {kind} page was not "
            "recognised (session may have expired or the layout "
            "changed); stopped, nothing was imported.")
    return items, warnings


# ---------------------------------------------------------------------------
# Fetch through an authenticated PortalSession
# ---------------------------------------------------------------------------

def fetch_moodle_snapshot(session, *, landing_body: str, source: str,
                          now: datetime | None = None,
                          markers: tuple[str, ...] = DEFAULT_TERM_MARKERS
                          ) -> MoodleResult:
    """Read courses + index pages. Raises ValueError with a plain
    message when the LMS layout is not recognised; imports nothing."""
    now = now or datetime.now(timezone.utc)
    base = f"{session.origin[0]}://{session.origin[1]}"
    if session.origin[2] not in (80, 443):
        base += f":{session.origin[2]}"
    warnings: list[str] = []
    pages: list[str] = []

    courses: list[MoodleCourse] = []
    sesskey = extract_sesskey(landing_body)
    if sesskey:
        ajax_url = f"{base}/lib/ajax/service.php?sesskey={sesskey}"
        seen_course_ids: set[int] = set()
        for page_no in range(10):  # bounded pagination, 96/page
            payload = json.dumps([{
                "index": 0,
                "methodname": "core_course_get_enrolled_courses_by_timeline_classification",
                "args": {"offset": page_no * 96, "limit": 96,
                         "classification": "all", "sort": "fullname"},
            }])
            response = session.request("POST", ajax_url, data=payload,
                                       content_type="application/json")
            pages.append("/lib/ajax/service.php")
            if response.status != 200:
                break
            batch = parse_courses_ajax(response.body)
            fresh = [c for c in batch if c.course_id not in seen_course_ids]
            seen_course_ids.update(c.course_id for c in fresh)
            courses.extend(fresh)
            if len(batch) < 96 or not fresh:
                break
    if not courses:
        response = session.request("GET", f"{base}/my/courses.php")
        pages.append("/my/courses.php")
        if response.status >= 400:
            raise ValueError(
                f"the LMS courses page returned HTTP {response.status}; "
                "nothing was imported.")
        courses = parse_courses_html(response.body)
    if not courses:
        raise ValueError(
            "logged in, but no courses could be read from the LMS "
            "(course overview may have changed). Nothing was imported; "
            "your old data is unchanged.")

    kept = filter_current_term(courses, markers)
    if not kept:
        raise ValueError(
            f"logged in and saw {len(courses)} courses, but none matched "
            f"the current-term filter {' + '.join(markers)}. Nothing was "
            "imported; tell Muse the new term code so the filter updates.")
    if len(kept) < len(courses):
        warnings.append(
            f"{len(courses) - len(kept)} older/other-term courses were "
            f"left out; only the {len(kept)} current-term courses "
            f"({' + '.join(markers)}) are in this review.")

    subjects: list[SourceSubject] = []
    items: list[SourceWorkItem] = []
    seen_ids: set[str] = set()
    for course in kept:
        subjects.append(SourceSubject(
            external_id=f"moodle-course-{course.course_id}",
            name=course.display_name, code=course.code))
        for kind, module in (("assignment", "assign"), ("quiz", "quiz")):
            url = f"{base}/mod/{module}/index.php?id={course.course_id}"
            response = session.request("GET", url)
            pages.append(f"/mod/{module}/index.php")
            if response.status in (404, 410):
                warnings.append(
                    f"{course.display_name}: {kind} index page missing; skipped.")
                continue
            if response.status >= 400:
                raise ValueError(
                    f"the LMS returned HTTP {response.status} for "
                    f"{course.display_name} {kind}s; stopped, nothing "
                    "was imported.")
            found, page_warnings = parse_index_page(
                response.body, kind=kind, course=course, now=now)
            warnings.extend(page_warnings)
            for item in found:
                if item.external_id in seen_ids:
                    continue
                seen_ids.add(item.external_id)
                items.append(item)

    n_assign = sum(1 for i in items if i.kind == "assignment")
    n_quiz = sum(1 for i in items if i.kind == "quiz")
    warnings.insert(0,
        f"Review check: {len(subjects)} current-term courses, "
        f"{n_assign} assignments, {n_quiz} quizzes. Compare these "
        "numbers with the LMS before confirming.")
    snapshot = SourceSnapshot(source=source, subjects=subjects,
                              work_items=items, attendance=[],
                              fetched_at=now)
    snapshot.validate()
    return MoodleResult(snapshot=snapshot, warnings=warnings,
                        pages_crawled=pages, courses_seen=len(courses),
                        courses_kept=len(kept))
