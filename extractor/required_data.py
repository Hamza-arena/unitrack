"""Extract required academic fields using table, regex, and LLM fallbacks."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Callable

from bs4 import BeautifulSoup
from bs4.element import Tag

LOGGER = logging.getLogger(__name__)
_FIELDS = ("attendance", "subjects", "deadlines", "grades", "fees")
_MONTHS = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?)"
)
_DATE_PATTERNS = (
    re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b", re.IGNORECASE),
    re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", re.IGNORECASE),
    re.compile(rf"\b\d{{1,2}}\s+{_MONTHS}\s+\d{{4}}\b", re.IGNORECASE),
)
_GENERIC_SUBJECTS = {
    "attendance", "average", "class", "classes", "course", "courses",
    "grade", "grades", "module", "modules", "overall", "percentage",
    "percent", "score", "scores", "subject", "subjects", "total",
}


def _text(value: Any) -> str:
    """Return a compact whitespace-normalised string."""
    return " ".join(str(value or "").split())


def _subject(value: Any) -> str:
    """Clean a candidate subject and reject generic column labels."""
    result = re.sub(r"^[\s•*·\-–—]+", "", _text(value))
    result = re.sub(
        r"\s+(?:attendance|percentage|percent|score|grade)$",
        "",
        result,
        flags=re.IGNORECASE,
    ).strip(" :;|,.-–—")
    if not result or not re.search(r"[A-Za-z]", result):
        return ""
    return "" if result.casefold() in _GENERIC_SUBJECTS else result


def _date_valid(value: str) -> bool:
    """Check whether a date uses one of the supported formats."""
    formats = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y")
    return any(_try_date(value, date_format) is not None for date_format in formats)


def _try_date(value: str, date_format: str) -> datetime | None:
    """Parse one date format, returning None for invalid dates."""
    try:
        return datetime.strptime(value, date_format)
    except ValueError:
        return None


def _dates(value: str) -> list[str]:
    """Extract valid supported date strings while preserving their format."""
    result: list[str] = []
    seen: set[str] = set()
    for pattern in _DATE_PATTERNS:
        for match in pattern.finditer(value):
            date_value = _text(match.group(0))
            key = date_value.casefold()
            if key not in seen and _date_valid(date_value):
                seen.add(key)
                result.append(date_value)
    return result


def _amount(value: str) -> float | None:
    """Parse a monetary amount with optional common currency prefixes."""
    match = re.search(
        r"(?:PKR|Rs\.?|₨|USD|\$)?\s*(\d[\d,]*(?:\.\d+)?)",
        _text(value),
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    """Parse the first numeric value from arbitrary input."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", _text(value).replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _percent(value: str) -> float | None:
    """Parse a percentage or present/total ratio into a percentage."""
    cleaned = _text(value).replace(",", "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*%", cleaned, re.IGNORECASE)
    if match:
        result = float(match.group(1))
        return result if 0 <= result <= 100 else None

    ratio = re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", cleaned)
    if ratio:
        total = float(ratio.group(2))
        if total:
            result = float(ratio.group(1)) * 100 / total
            return round(result, 2) if 0 <= result <= 100 else None

    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        result = float(cleaned)
        return result if 0 <= result <= 100 else None
    return None


def _score(value: str, maximum_value: str = "") -> tuple[float, float] | None:
    """Parse ratio, percentage, or raw numeric grade values."""
    cleaned = _text(value).replace(",", "")
    ratio = re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", cleaned)
    if ratio:
        return float(ratio.group(1)), float(ratio.group(2))

    match = re.search(r"\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    score_value = float(match.group(0))
    maximum = _number(maximum_value) or 100.0
    if "%" in cleaned:
        maximum = 100.0
    if maximum <= 0 or score_value < 0 or score_value > maximum:
        return None
    return score_value, maximum


def _expand_table(table: Tag) -> list[list[str]]:
    """Expand table rowspan/colspan cells into a rectangular matrix."""
    rows = table.find_all("tr")
    grid: list[list[str]] = []
    occupied: set[tuple[int, int]] = set()

    for row_index, row_tag in enumerate(rows):
        while len(grid) <= row_index:
            grid.append([])
        cells = row_tag.find_all(["th", "td"], recursive=False)
        if not cells:
            cells = row_tag.find_all(["th", "td"])
        column = 0
        for cell in cells:
            while (row_index, column) in occupied:
                column += 1
            value = _text(cell.get_text(" ", strip=True))
            try:
                colspan = max(1, int(cell.get("colspan", 1)))
            except (TypeError, ValueError):
                colspan = 1
            try:
                rowspan = max(1, int(cell.get("rowspan", 1)))
            except (TypeError, ValueError):
                rowspan = 1
            for row_offset in range(rowspan):
                target_row = row_index + row_offset
                while len(grid) <= target_row:
                    grid.append([])
                for column_offset in range(colspan):
                    target_column = column + column_offset
                    occupied.add((target_row, target_column))
                    while len(grid[target_row]) <= target_column:
                        grid[target_row].append("")
                    grid[target_row][target_column] = value
            column += colspan

    width = max((len(row) for row in grid), default=0)
    return [row + [""] * (width - len(row)) for row in grid if any(row)]


def _tables(raw: dict) -> list[list[list[str]]]:
    """Parse all raw table HTML using BeautifulSoup's html.parser backend."""
    values = raw.get("tables_html", [])
    if not isinstance(values, list):
        return []
    result: list[list[list[str]]] = []
    for value in values:
        if not isinstance(value, str):
            continue
        soup = BeautifulSoup(value, "html.parser")
        for table in soup.find_all("table"):
            matrix = _expand_table(table)
            if matrix:
                result.append(matrix)
    return result


def _headers(matrix: list[list[str]]) -> list[tuple[int, list[str]]]:
    """Return plausible header rows from the beginning of a table."""
    return [
        (index, row)
        for index, row in enumerate(matrix[:6])
        if any(re.search(r"[A-Za-z]", value) for value in row)
    ]


def _column(
    headers: list[str],
    preferred: tuple[str, ...],
    fallback: tuple[str, ...] = (),
) -> int | None:
    """Find a header column using preferred then fallback keywords."""
    normalised = [_text(value).casefold() for value in headers]
    for keyword in (*preferred, *fallback):
        for index, header in enumerate(normalised):
            if keyword.casefold() in header:
                return index
    return None


def _cell(row: list[str], index: int | None) -> str:
    """Safely read one matrix cell."""
    return _text(row[index]) if index is not None and index < len(row) else ""


def _first_subject(row: list[str]) -> str:
    """Find the first non-numeric, non-date subject-like cell."""
    for value in row:
        candidate = _subject(value)
        if candidate and not _dates(value) and _amount(value) is None:
            return candidate
    return ""


def _table_attendance(tables: list[list[list[str]]]) -> list[dict]:
    """Extract attendance records from generic table columns."""
    result: list[dict] = []
    seen: set[tuple[str, float]] = set()
    for matrix in tables:
        for header_index, header in _headers(matrix):
            subject_index = _column(
                header,
                ("subject name", "course name", "module name", "subject", "course"),
                ("module", "class"),
            )
            percent_index = _column(header, ("attendance", "percentage", "percent"))
            present_index = _column(header, ("present", "attended"))
            total_index = _column(
                header,
                ("total classes", "classes held", "total"),
                ("classes",),
            )
            if percent_index is None and (present_index is None or total_index is None):
                continue
            for row in matrix[header_index + 1 :]:
                subject = _subject(_cell(row, subject_index)) or _first_subject(row)
                percent = _percent(_cell(row, percent_index))
                if percent is None and present_index is not None and total_index is not None:
                    present = _number(_cell(row, present_index))
                    total = _number(_cell(row, total_index))
                    if present is not None and total:
                        percent = round(present * 100 / total, 2)
                if subject and percent is not None:
                    key = (subject.casefold(), percent)
                    if key not in seen:
                        seen.add(key)
                        result.append({"subject": subject, "percent": percent})
    return result


def _table_subjects(tables: list[list[list[str]]]) -> list[str]:
    """Extract subject names from subject/course columns."""
    result: list[str] = []
    seen: set[str] = set()
    for matrix in tables:
        for header_index, header in _headers(matrix):
            subject_index = _column(
                header,
                ("subject name", "course name", "module name", "subject", "course"),
                ("module", "class"),
            )
            if subject_index is None:
                continue
            for row in matrix[header_index + 1 :]:
                subject = _subject(_cell(row, subject_index))
                if subject and subject.casefold() not in seen:
                    seen.add(subject.casefold())
                    result.append(subject)
    return result


def _table_deadlines(tables: list[list[list[str]]]) -> list[str]:
    """Extract dates from deadline, due-date, and date columns."""
    result: list[str] = []
    seen: set[str] = set()
    for matrix in tables:
        for header_index, header in _headers(matrix):
            date_index = _column(
                header,
                ("deadline", "due date", "submission date", "exam date"),
                ("due", "date"),
            )
            if date_index is None:
                continue
            for row in matrix[header_index + 1 :]:
                for date_value in _dates(_cell(row, date_index)):
                    if date_value.casefold() not in seen:
                        seen.add(date_value.casefold())
                        result.append(date_value)
    return result


def _table_grades(tables: list[list[list[str]]]) -> list[dict]:
    """Extract grade records from score, marks, grade, or result columns."""
    result: list[dict] = []
    seen: set[tuple[str, float, float]] = set()
    for matrix in tables:
        for header_index, header in _headers(matrix):
            subject_index = _column(
                header,
                ("subject name", "course name", "module name", "subject", "course"),
                ("module", "class"),
            )
            score_index = _column(
                header,
                ("score", "marks", "grade", "result"),
                ("percentage", "percent"),
            )
            maximum_index = _column(
                header,
                ("max score", "maximum", "out of", "total marks"),
                ("total",),
            )
            if score_index is None:
                continue
            for row in matrix[header_index + 1 :]:
                subject = _subject(_cell(row, subject_index)) or _first_subject(row)
                parsed = _score(_cell(row, score_index), _cell(row, maximum_index))
                if subject and parsed is not None:
                    score_value, maximum = parsed
                    key = (subject.casefold(), score_value, maximum)
                    if key not in seen:
                        seen.add(key)
                        result.append({
                            "subject": subject,
                            "score": score_value,
                            "max_score": maximum,
                        })
    return result


def _table_fees(tables: list[list[list[str]]]) -> list[dict]:
    """Extract amount, due date, and status from fee tables."""
    result: list[dict] = []
    seen: set[tuple[float, str, str]] = set()
    for matrix in tables:
        for header_index, header in _headers(matrix):
            amount_index = _column(
                header,
                ("amount", "payable amount", "fee amount", "balance"),
                ("fee", "total", "payable"),
            )
            due_index = _column(header, ("due date", "payment date"), ("due", "date"))
            status_index = _column(header, ("status", "payment status", "state"), ("paid",))
            if amount_index is None:
                continue
            for row in matrix[header_index + 1 :]:
                amount_value = _amount(_cell(row, amount_index))
                if amount_value is None:
                    continue
                dates = _dates(_cell(row, due_index))
                due_date = dates[0] if dates else ""
                status = _text(_cell(row, status_index))
                key = (amount_value, due_date.casefold(), status.casefold())
                if key not in seen:
                    seen.add(key)
                    result.append({
                        "amount": amount_value,
                        "due_date": due_date,
                        "status": status,
                    })
    return result


def _regex_attendance(text: str) -> list[dict]:
    """Extract attendance from several common labelled text formats."""
    patterns = (
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)"
            r"\s*[:\-–—]\s*(?P<percent>\d{1,3}(?:\.\d+)?)\s*%",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)"
            r"\s+(?:attendance|percentage|percent)\s*[:\-–—]?\s*"
            r"(?P<percent>\d{1,3}(?:\.\d+)?)\s*%",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)\s+"
            r"(?P<percent>\d{1,3}(?:\.\d+)?)\s*%",
            re.IGNORECASE,
        ),
    )
    result: list[dict] = []
    seen: set[tuple[str, float]] = set()
    for pattern in patterns:
        for match in pattern.finditer(text):
            subject = _subject(match.group("subject"))
            percent = float(match.group("percent"))
            key = (subject.casefold(), percent)
            if subject and 0 <= percent <= 100 and key not in seen:
                seen.add(key)
                result.append({"subject": subject, "percent": percent})
    return result


def _regex_subjects(text: str) -> list[str]:
    """Extract subject names from labelled lines and comma-separated lists."""
    patterns = (
        re.compile(
            r"\b(?:subject|course|module|class)\s*(?:name)?\s*"
            r"[:\-–—]\s*(?P<value>[^\n;|]+)",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:subjects|courses|modules)\s*(?:are|include)?\s*"
            r"[:\-–—]?\s*(?P<value>[^\n]+)",
            re.IGNORECASE,
        ),
    )
    result: list[str] = []
    seen: set[str] = set()
    for pattern in patterns:
        for match in pattern.finditer(text):
            values = re.split(
                r"\s*(?:,|;|\||\band\b)\s*",
                _text(match.group("value")),
                flags=re.IGNORECASE,
            )
            for value in values:
                subject = _subject(value)
                if subject and subject.casefold() not in seen:
                    seen.add(subject.casefold())
                    result.append(subject)
    return result


def _regex_deadlines(text: str) -> list[str]:
    """Extract every supported date format from visible text."""
    return _dates(text)


def _regex_grades(text: str) -> list[dict]:
    """Extract grades represented as ratios, percentages, or raw scores."""
    patterns = (
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)\s*"
            r"[:\-–—]?\s*(?P<score>\d+(?:\.\d+)?)\s*/\s*"
            r"(?P<maximum>\d+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)\s*"
            r"[:\-–—]\s*(?P<score>\d+(?:\.\d+)?)\s*%",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)\s+"
            r"(?P<score>\d+(?:\.\d+)?)\s*%",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)\s*"
            r"[:\-–—]\s*(?P<score>\d+(?:\.\d+)?)\s*$",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?P<subject>[A-Za-z][A-Za-z0-9 &'()./_-]{1,80}?)\s+"
            r"(?P<score>\d+(?:\.\d+)?)\s*$",
            re.IGNORECASE,
        ),
    )
    result: list[dict] = []
    seen: set[tuple[str, float, float]] = set()
    for line in text.splitlines():
        line = _text(line)
        for pattern in patterns:
            match = pattern.search(line)
            if not match:
                continue
            parsed = _score(
                match.group("score"),
                match.groupdict().get("maximum", ""),
            )
            subject = _subject(match.group("subject"))
            if parsed is None or not subject:
                continue
            score_value, maximum = parsed
            key = (subject.casefold(), score_value, maximum)
            if key not in seen:
                seen.add(key)
                result.append({
                    "subject": subject,
                    "score": score_value,
                    "max_score": maximum,
                })
    return result


def _regex_fees(text: str) -> list[dict]:
    """Extract fee records from nearby amount, date, and status text."""
    labelled_amount = re.compile(
        r"\b(?:fee|fees|tuition|amount|payable|balance|invoice|challan|payment|charges?)\b"
        r"[^\d]{0,24}(?:(?:PKR|Rs\.?|₨|USD|\$)\s*)?\d[\d,]*(?:\.\d+)?",
        re.IGNORECASE,
    )
    currency_amount = re.compile(
        r"(?:PKR|Rs\.?|₨|USD|\$)\s*\d[\d,]*(?:\.\d+)?",
        re.IGNORECASE,
    )
    status_pattern = re.compile(
        r"\b(?:partially\s+paid|unpaid|overdue|pending|paid|cleared)\b",
        re.IGNORECASE,
    )
    due_status_pattern = re.compile(r"\bdue\b(?!\s+date)", re.IGNORECASE)
    result: list[dict] = []
    seen: set[tuple[float, str, str]] = set()
    lines = text.splitlines() or [text]
    for line_index, line in enumerate(lines):
        if not re.search(
            r"\b(?:fee|fees|tuition|amount|payable|balance|invoice|challan|payment|charges?)\b",
            line,
            re.IGNORECASE,
        ):
            continue

        window = " ".join(lines[line_index : line_index + 3])
        matches = list(labelled_amount.finditer(line))
        if not matches:
            matches = list(currency_amount.finditer(window))
        if not matches:
            continue

        match = matches[0]
        amount_value = _amount(match.group(0))
        if amount_value is None:
            continue
        dates = _dates(window)
        status_match = status_pattern.search(window) or due_status_pattern.search(window)
        due_date = dates[0] if dates else ""
        status = _text(status_match.group(0)) if status_match else ""
        key = (amount_value, due_date.casefold(), status.casefold())
        if key not in seen:
            seen.add(key)
            result.append({
                "amount": amount_value,
                "due_date": due_date,
                "status": status,
            })
    return result


def _llm_extract(text: str, field_name: str) -> list[Any]:
    """Placeholder LLM fallback that can be wired in later."""
    return []


def _cascade(
    field_name: str,
    table_strategy: Callable[[list[list[list[str]]]], list[Any]],
    regex_strategy: Callable[[str], list[Any]],
    tables: list[list[list[str]]],
    text: str,
) -> list[Any]:
    """Run table parsing, regex parsing, then the LLM fallback in order."""
    try:
        table_result = table_strategy(tables)
        if table_result:
            return table_result
    except Exception:
        LOGGER.warning("Table extraction failed for %s", field_name, exc_info=True)

    try:
        regex_result = regex_strategy(text)
        if regex_result:
            return regex_result
    except Exception:
        LOGGER.warning("Regex extraction failed for %s", field_name, exc_info=True)

    LOGGER.warning("LLM fallback used for field %s", field_name)
    try:
        result = _llm_extract(text, field_name)
        return result if result else []
    except Exception:
        LOGGER.warning("LLM extraction failed for %s", field_name, exc_info=True)
        return []


def _confidence(data: dict) -> float:
    """Return the fraction of the five required fields that are non-empty."""
    return sum(1 for field in _FIELDS if data.get(field)) / len(_FIELDS)


def extract_required(raw: dict) -> dict:
    """Extract attendance, subjects, deadlines, grades, and fees via cascade."""
    try:
        tables = _tables(raw)
    except Exception:
        LOGGER.warning("Raw table parsing failed", exc_info=True)
        tables = []

    try:
        full_text = raw.get("full_text", "")
        text = full_text if isinstance(full_text, str) else str(full_text or "")
    except Exception:
        LOGGER.warning("Raw full_text parsing failed", exc_info=True)
        text = ""

    strategies: dict[str, tuple[Any, Any]] = {
        "attendance": (_table_attendance, _regex_attendance),
        "subjects": (_table_subjects, _regex_subjects),
        "deadlines": (_table_deadlines, _regex_deadlines),
        "grades": (_table_grades, _regex_grades),
        "fees": (_table_fees, _regex_fees),
    }
    result: dict[str, Any] = {}
    for field_name in _FIELDS:
        try:
            table_strategy, regex_strategy = strategies[field_name]
            result[field_name] = _cascade(
                field_name,
                table_strategy,
                regex_strategy,
                tables,
                text,
            )
        except Exception:
            LOGGER.warning("Required extraction failed for %s", field_name, exc_info=True)
            result[field_name] = []
    return result


__all__ = ["extract_required", "_confidence"]
