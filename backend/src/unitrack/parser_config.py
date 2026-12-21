"""Declarative parser configs: the safe form of an "AI-generated adapter".

Instead of executing arbitrary generated code, an adapter is a JSON config
describing *where things are* in a portal's tables/cards:

- which table is the work table / attendance table (by header signature)
- which column plays which role (subject, title, deadline, present, ...)
- the deadline date format, status-word and kind-word maps

The interpreter below is the sandbox: it can only read the HTML it is
given and produce a SourceSnapshot.  It has no file, network, OS or import
access because a config cannot express any of that.  (generation.py also
supports validating AI-written *code* behind an AST allowlist, but config
is the default and preferred path.)

``infer_parser_config`` is deterministic structure inference: given sample
portal HTML it works out the config from header synonyms and cell shapes,
with warnings for anything ambiguous.  An AI generator may propose a
config instead; either way the same validation gate applies before use.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from .adapters import SourceAttendance, SourceSnapshot, SourceSubject, SourceWorkItem
from .fingerprint import extract_tables, normalise_header
from .models import ValidationError
from .portal_parsers import AdapterLayoutError, _Collector


def _int(text: str, what: str) -> int:
    """Strict count parsing: '90%', '18.9', '-2' are errors, not numbers."""
    cleaned = (text or "").strip()
    if not re.fullmatch(r"\d+", cleaned):
        raise AdapterLayoutError(f"expected a whole count for {what}, got {text!r}")
    return int(cleaned)

CONFIG_VERSION = 1

# Header synonyms -> role.  Order matters: more specific first.
_HEADER_ROLES: list[tuple[str, tuple[str, ...]]] = [
    ("external_id", ("id", "ref", "reference", "sr", "s no", "serial")),
    ("subject_name", ("course name", "subject name", "course title", "subject title")),
    ("subject", ("course code", "subject code", "course", "subject", "code", "module")),
    ("title", ("assignment title", "task title", "task", "title", "work",
               "activity", "assignment", "quiz", "quiz title")),
    ("kind", ("type", "kind", "category")),
    ("deadline", ("deadline", "due date", "due", "submission date", "submit by",
                  "date due", "last date", "due on")),
    ("status", ("status", "state", "submitted", "submission status")),
    ("total", ("total classes", "classes held", "held", "conducted", "total",
               "lectures held", "total lectures")),
    ("present", ("present classes", "present", "attended", "classes attended")),
    ("absent", ("absent classes", "absent", "classes missed", "missed classes")),
    ("percentage", ("percentage", "percent", "attendance %", "%")),
]

STATUS_SYNONYMS = {
    "pending": "pending", "not submitted": "pending", "open": "pending",
    "in progress": "pending", "due": "pending", "not done": "pending",
    "submitted": "submitted", "done": "submitted", "complete": "submitted",
    "completed": "submitted", "turned in": "submitted", "graded": "submitted",
    "missed": "missed", "overdue": "missed", "late": "missed",
    "not attempted": "missed",
}
KIND_SYNONYMS = {
    "assignment": "assignment", "homework": "assignment", "lab": "assignment",
    "project": "assignment", "quiz": "quiz", "test": "quiz", "exam": "quiz",
}

DATE_FORMATS = (
    "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
    "%d %b %Y, %I:%M %p", "%d %b %Y %I:%M %p", "%d %b %Y",
    "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%d/%m/%Y",
    "%m/%d/%Y %H:%M", "%m/%d/%Y",
    "%d/%m/%Y %I:%M %p", "%m/%d/%Y %I:%M %p",
    "%b %d, %Y %I:%M %p", "%B %d, %Y",
    "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S",
)

_CODE_LIKE = re.compile(r"^[A-Za-z]{2,4}[- ]?\d{2,4}[A-Za-z]?$")


@dataclass(slots=True)
class TableSpec:
    header_signature: list[str]
    columns: dict[str, int]          # role -> column index
    date_format: str | None = None
    status_map: dict[str, str] = field(default_factory=dict)
    kind_map: dict[str, str] = field(default_factory=dict)
    match_by_title: bool = False

    def to_dict(self) -> dict:
        return {"header_signature": self.header_signature,
                "columns": self.columns, "date_format": self.date_format,
                "status_map": self.status_map, "kind_map": self.kind_map,
                "match_by_title": self.match_by_title}

    @classmethod
    def from_dict(cls, data: dict) -> "TableSpec":
        columns = {k: int(v) for k, v in data["columns"].items()}
        if any(v < 0 or v > 100 for v in columns.values()):
            raise ValidationError("parser config column index out of range")
        if not data.get("header_signature"):
            raise ValidationError("parser config needs a header signature")
        return cls(header_signature=list(data["header_signature"]),
                   columns=columns,
                   date_format=data.get("date_format"),
                   match_by_title=data.get("match_by_title") is True,
                   status_map=dict(data.get("status_map") or {}),
                   kind_map=dict(data.get("kind_map") or {}))


@dataclass(slots=True)
class ParserConfig:
    source: str
    timezone_name: str = "Asia/Karachi"
    work_table: TableSpec | None = None
    attendance_table: TableSpec | None = None
    # Portals that split work/attendance over several differently-shaped
    # tables (e.g. separate assignment and quiz tables) get one spec per
    # distinct header signature; work_table/attendance_table stay first
    # for backward compatibility with configs saved before this existed.
    extra_work_tables: list[TableSpec] = field(default_factory=list)
    extra_attendance_tables: list[TableSpec] = field(default_factory=list)
    # Card mode (data-* attributes), as in examples/portal_a.html.
    card_mode: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "config_version": CONFIG_VERSION,
            "source": self.source,
            "timezone_name": self.timezone_name,
            "work_table": self.work_table.to_dict() if self.work_table else None,
            "attendance_table": (self.attendance_table.to_dict()
                                 if self.attendance_table else None),
            "extra_work_tables": [t.to_dict() for t in self.extra_work_tables],
            "extra_attendance_tables": [
                t.to_dict() for t in self.extra_attendance_tables],
            "card_mode": self.card_mode,
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ParserConfig":
        if not isinstance(data, dict):
            raise ValidationError("parser config must be an object")
        if data.get("config_version", CONFIG_VERSION) != CONFIG_VERSION:
            raise ValidationError("unsupported parser config version")
        spec_dicts = [data.get("work_table"), data.get("attendance_table")]
        spec_dicts += list(data.get("extra_work_tables") or [])
        spec_dicts += list(data.get("extra_attendance_tables") or [])
        if len(spec_dicts) > 22:
            raise ValidationError("parser config has too many tables")
        for spec in spec_dicts:
            if not spec:
                continue
            header_len = len(spec.get("header_signature") or [])
            for role, index in (spec.get("columns") or {}).items():
                if not isinstance(index, int) or isinstance(index, bool) \
                        or index < 0 or index >= max(header_len, 1):
                    raise ValidationError(
                        f"parser config column {role}={index!r} out of bounds")
            for word, mapped in (spec.get("status_map") or {}).items():
                if mapped not in ("pending", "submitted", "missed"):
                    raise ValidationError(f"status_map value not allowed: {mapped!r}")
            for word, mapped in (spec.get("kind_map") or {}).items():
                if mapped not in ("assignment", "quiz"):
                    raise ValidationError(f"kind_map value not allowed: {mapped!r}")
        warnings = data.get("warnings") or []
        if len(warnings) > 50 or any(len(str(w)) > 300 for w in warnings):
            raise ValidationError("parser config warnings too large")
        return cls(
            source=str(data["source"]),
            timezone_name=str(data.get("timezone_name") or "Asia/Karachi"),
            work_table=(TableSpec.from_dict(data["work_table"])
                        if data.get("work_table") else None),
            attendance_table=(TableSpec.from_dict(data["attendance_table"])
                              if data.get("attendance_table") else None),
            extra_work_tables=[TableSpec.from_dict(t) for t in
                               (data.get("extra_work_tables") or [])],
            extra_attendance_tables=[TableSpec.from_dict(t) for t in
                                     (data.get("extra_attendance_tables")
                                      or [])],
            card_mode=bool(data.get("card_mode")),
            warnings=list(data.get("warnings") or []),
        )


# ---------------------------------------------------------------------------
# Deterministic structure inference
# ---------------------------------------------------------------------------

def _roles_for_header(header: list[str]) -> dict[str, int]:
    """Assign roles by synonym specificity (longest synonym wins).

    Prevents "Total" (marks) stealing the role from "Total Classes", and
    a bare "Name" column never becomes the work title.
    """
    candidates: list[tuple[int, str, int]] = []  # (specificity, role, col)
    for role, synonyms in _HEADER_ROLES:
        for synonym in synonyms:
            for index, cell in enumerate(header):
                if cell == synonym:
                    candidates.append((len(synonym), role, index))
    roles: dict[str, int] = {}
    used: set[int] = set()
    for _spec, role, index in sorted(candidates, reverse=True):
        if role in roles or index in used:
            continue
        roles[role] = index
        used.add(index)
    # Serial-number columns are not stable identity.
    for index, cell in enumerate(header):
        if roles.get("external_id") == index and cell in ("sr", "s no", "serial"):
            del roles["external_id"]
    return roles


def table_roles(header: list[str]) -> dict[str, int]:
    """Public wrapper: column roles for a normalised table header."""
    return _roles_for_header(header)


def _infer_date_format(cells: list[str], order: str) -> str | None:
    for fmt in DATE_FORMATS:
        if ((order == "mdy" and fmt.startswith(("%d/", "%d-")))
                or (order == "dmy" and fmt.startswith("%m/"))):
            continue
        ok = 0
        for cell in cells:
            try:
                datetime.strptime(cell.strip(), fmt)
                ok += 1
            except (ValueError, AttributeError):
                pass
        if cells and ok == len(cells):
            return fmt
    return None


def infer_parser_config(html_pages: dict[str, str] | str, *, source: str,
                        timezone_name: str = "Asia/Karachi",
                        date_order: str = "auto") -> ParserConfig:
    """Work out a parser config from sample portal HTML.

    Raises AdapterLayoutError if neither a work table, an attendance table,
    nor card markers can be recognised -- an unrecognisable portal must go
    to manual import, never to a guessed parser.
    """
    pages = {"page": html_pages} if isinstance(html_pages, str) else dict(html_pages)
    config = ParserConfig(source=source, timezone_name=timezone_name)

    for html in pages.values():
        for table in extract_tables(html):
            if len(table) < 2:
                continue
            header = [normalise_header(c) for c in table[0]]
            roles = _roles_for_header(header)
            rows = table[1:]

            is_attendance = "total" in roles and ("present" in roles or "absent" in roles)
            is_work = "deadline" in roles and "title" in roles
            known_attendance = [config.attendance_table,
                                *config.extra_attendance_tables]
            if is_attendance and not any(
                    t is not None and t.header_signature == header
                    for t in known_attendance):
                if "subject" not in roles and "subject_name" not in roles:
                    config.warnings.append("attendance table has no subject column")
                elif config.attendance_table is None:
                    config.attendance_table = TableSpec(
                        header_signature=header, columns=roles)
                else:
                    # Differently-shaped second attendance table: keep it
                    # as an extra spec instead of silently dropping rows.
                    config.extra_attendance_tables.append(TableSpec(
                        header_signature=header, columns=roles))
            known_work = [config.work_table, *config.extra_work_tables]
            if is_work and not any(
                    t is not None and t.header_signature == header
                    for t in known_work):
                deadline_cells = [r[roles["deadline"]] for r in rows
                                  if len(r) > roles["deadline"]]
                if date_order not in ("auto", "dmy", "mdy"):
                    raise ValidationError("Unknown date order")
                fmt = _infer_date_format(deadline_cells, date_order)
                if date_order == "auto" and fmt and fmt.startswith(("%d/", "%d-")):
                    days = []
                    for cell in deadline_cells:
                        m = re.match(r"(\d{1,2})[/-]", cell.strip())
                        if m:
                            days.append(int(m.group(1)))
                    if days and all(d <= 12 for d in days):
                        config.warnings.append(
                            "AMBIGUOUS_DATE_FORMAT: dd/mm vs mm/dd cannot be "
                            "told apart from samples; confirm one deadline")
                if fmt is None:
                    config.warnings.append(
                        f"deadline format not recognised: {deadline_cells[:2]!r}")
                status_map: dict[str, str] = {}
                if "status" in roles:
                    for row in rows:
                        if len(row) > roles["status"]:
                            word = row[roles["status"]].strip().lower()
                            if word in STATUS_SYNONYMS:
                                status_map[word] = STATUS_SYNONYMS[word]
                            elif word:
                                config.warnings.append(f"unknown status word: {word!r}")
                kind_map: dict[str, str] = {}
                if "kind" in roles:
                    for row in rows:
                        if len(row) > roles["kind"]:
                            word = row[roles["kind"]].strip().lower()
                            if word in KIND_SYNONYMS:
                                kind_map[word] = KIND_SYNONYMS[word]
                            elif word:
                                config.warnings.append(f"unknown kind word: {word!r}")
                if "subject" not in roles and "subject_name" not in roles:
                    config.warnings.append("work table has no subject column")
                spec = TableSpec(
                    header_signature=header, columns=roles, date_format=fmt,
                    match_by_title="external_id" not in roles,
                    status_map=status_map, kind_map=kind_map)
                if config.work_table is None:
                    config.work_table = spec
                else:
                    config.extra_work_tables.append(spec)

    # Card mode detection (data-course / data-work attributes).
    for html in pages.values():
        collector = _Collector()
        collector.feed(html or "")
        collector.close()
        attrs = [attr for _tag, attr, _text in collector.tagged]
        if any("data-course" in a for a in attrs) and any("data-work" in a for a in attrs):
            config.card_mode = True

    if not (config.work_table or config.attendance_table or config.card_mode):
        raise AdapterLayoutError(
            "no recognisable work/attendance table or course cards in sample HTML; "
            "this portal needs manual import or a hand-written adapter")
    if config.work_table and not config.attendance_table and not config.card_mode:
        config.warnings.append("no attendance table found in sample")
    if config.attendance_table and not config.work_table and not config.card_mode:
        config.warnings.append("no work (assignments/quizzes) table found in sample")
    return config


# ---------------------------------------------------------------------------
# Sandboxed config interpreter
# ---------------------------------------------------------------------------

def _find_tables(tables: list[list[list[str]]],
                 spec: TableSpec) -> list[list[list[str]]]:
    """Every table matching the spec (work may be split across pages)."""
    found = [t for t in tables
             if t and [normalise_header(c) for c in t[0]] == spec.header_signature]
    if not found:
        raise AdapterLayoutError(
            f"table with headers {spec.header_signature!r} not found; "
            "layout changed?")
    return found


def _cell(row: list[str], columns: dict[str, int], role: str) -> str:
    index = columns.get(role)
    if index is None or index >= len(row):
        raise AdapterLayoutError(f"missing column for role {role!r} in row {row!r}")
    return row[index].strip()


def _subject_code_name(row: list[str], columns: dict[str, int]) -> tuple[str, str]:
    """Return (external_id, display name) from subject columns."""
    code = _cell(row, columns, "subject") if "subject" in columns else ""
    name = _cell(row, columns, "subject_name") if "subject_name" in columns else ""
    if code and not name:
        # Cell like "CS201 Data Structures" or just "CS201".
        parts = code.split(None, 1)
        if len(parts) == 2 and _CODE_LIKE.match(parts[0]):
            return parts[0], parts[1]
        return code, code
    if name and not code:
        return name, name
    if code and name:
        return code, name
    raise AdapterLayoutError(f"row has no subject: {row!r}")


def run_parser_config(config: ParserConfig,
                      html_pages: dict[str, str] | str) -> SourceSnapshot:
    """Execute a parser config against HTML.  This is the sandbox.

    Only the given HTML is read; the config cannot express file, network
    or OS access.  Any mismatch raises AdapterLayoutError before import.
    """
    pages = {"page": html_pages} if isinstance(html_pages, str) else dict(html_pages)
    tz = ZoneInfo(config.timezone_name)
    tables: list[list[list[str]]] = []
    for html in pages.values():
        tables.extend(extract_tables(html))

    subjects: dict[str, SourceSubject] = {}
    items: list[SourceWorkItem] = []
    item_by_id: dict[str, SourceWorkItem] = {}
    attendance: list[SourceAttendance] = []
    attendance_by_subject: dict[str, SourceAttendance] = {}

    def add_item(item: SourceWorkItem) -> None:
        existing = item_by_id.get(item.external_id)
        if existing is not None:
            same = (existing.subject_external_id, existing.title,
                    existing.kind, existing.deadline, existing.status) == (
                        item.subject_external_id, item.title, item.kind,
                        item.deadline, item.status)
            if not same:
                raise AdapterLayoutError(
                    f"conflicting rows for work item {item.external_id!r}; "
                    "refusing to guess which is right")
            return
        item_by_id[item.external_id] = item
        items.append(item)

    def add_attendance(record: SourceAttendance) -> None:
        existing = attendance_by_subject.get(record.subject_external_id)
        if existing is not None:
            if (existing.total_classes, existing.present_classes) != (
                    record.total_classes, record.present_classes):
                raise AdapterLayoutError(
                    "conflicting attendance numbers for "
                    f"{record.subject_external_id!r}; refusing to guess")
            return
        attendance_by_subject[record.subject_external_id] = record
        attendance.append(record)

    if config.card_mode:
        from .portal_parsers import parse_portal_a
        for html in pages.values():
            try:
                snap = parse_portal_a(html, source=config.source)
            except AdapterLayoutError:
                continue
            for s in snap.subjects:
                subjects.setdefault(s.external_id, s)
            for item in snap.work_items:
                add_item(item)
            for record in snap.attendance:
                add_attendance(record)

    attendance_specs = ([config.attendance_table]
                        if config.attendance_table else [])
    attendance_specs += config.extra_attendance_tables
    for spec in attendance_specs:
        for table in _find_tables(tables, spec):
            seen_codes = set()
            for row in table[1:]:
                if not any(c.strip() for c in row):
                    continue
                code, name = _subject_code_name(row, spec.columns)
                if code in seen_codes:
                    raise AdapterLayoutError("duplicate attendance row in one table")
                seen_codes.add(code)
                subjects.setdefault(code, SourceSubject(code, name, code=code))
                total = _int(_cell(row, spec.columns, "total"), "total")
                if "present" in spec.columns:
                    present = _int(_cell(row, spec.columns, "present"), "present")
                    absent = (_int(_cell(row, spec.columns, "absent"), "absent")
                              if "absent" in spec.columns else total - present)
                else:
                    absent = _int(_cell(row, spec.columns, "absent"), "absent")
                    present = total - absent
                if present < 0 or absent < 0 or present > total:
                    raise AdapterLayoutError(
                        f"attendance numbers impossible for {code}: "
                        f"total={total} present={present} absent={absent}")
                add_attendance(SourceAttendance(
                    code, total_classes=total, present_classes=present,
                    absent_classes=absent))

    work_specs = [config.work_table] if config.work_table else []
    work_specs += config.extra_work_tables
    for spec in work_specs:
        for table in _find_tables(tables, spec):
            for row in table[1:]:
                if not any(c.strip() for c in row):
                    continue
                code, name = _subject_code_name(row, spec.columns)
                subjects.setdefault(code, SourceSubject(code, name, code=code))
                title = _cell(row, spec.columns, "title")
                if "external_id" in spec.columns:
                    external_id = _cell(row, spec.columns, "external_id")
                elif spec.match_by_title:
                    external_id = f"{code}:{title}"
                else:  # Keep IDs stable for previously saved adapters.
                    external_id = f"{code}:{title}:{_cell(row, spec.columns, 'deadline')}"
                default_kind = ("quiz" if spec.header_signature[spec.columns["title"]]
                                in ("quiz", "quiz title") else "assignment")
                kind_word = (_cell(row, spec.columns, "kind").lower()
                             if "kind" in spec.columns else default_kind)
                kind = spec.kind_map.get(kind_word) or KIND_SYNONYMS.get(kind_word)
                if kind is None:
                    raise AdapterLayoutError(f"unknown kind word {kind_word!r}")
                status_word = (_cell(row, spec.columns, "status").lower()
                               if "status" in spec.columns else "pending")
                status = spec.status_map.get(status_word) or STATUS_SYNONYMS.get(status_word)
                if status is None:
                    raise AdapterLayoutError(f"unknown status word {status_word!r}")
                raw_deadline = _cell(row, spec.columns, "deadline")
                fmt = spec.date_format
                if fmt is None:
                    raise AdapterLayoutError(
                        f"no single deadline format inferred; refusing {raw_deadline!r}")
                try:
                    deadline = datetime.strptime(raw_deadline, fmt).replace(tzinfo=tz)
                except ValueError as exc:
                    raise AdapterLayoutError(f"unreadable deadline {raw_deadline!r}") from exc
                add_item(SourceWorkItem(
                    external_id, code, title, kind, deadline, status=status))

    if not subjects:
        raise AdapterLayoutError("parser config extracted no subjects; layout changed?")
    snapshot = SourceSnapshot(source=config.source,
                              subjects=list(subjects.values()),
                              work_items=items, attendance=attendance)
    snapshot.validate()
    return snapshot
