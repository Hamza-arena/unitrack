"""Layout fingerprinting: detect when a portal's structure changes.

The fingerprint is structural only -- table header signatures, data-*
attribute names, form field names/types, and a coarse tag skeleton.
Visible text, numbers, dates and names are ignored, so a new assignment
or a changed attendance number never marks an adapter stale, while a
renamed/reordered column or a redesigned page does.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from html.parser import HTMLParser


class _Structure(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: Counter[str] = Counter()
        self.data_attrs: set[str] = set()
        self.form_fields: set[str] = set()
        self.tables: list[list[list[str]]] = []
        self._table_stack: list[list[list[str]]] = []
        self._row_stack: list[list[str] | None] = []
        self._cell: list[str] | None = None
        self._cell_span = 1

    def handle_starttag(self, tag, attrs):
        self.tags[tag] += 1
        attr = dict(attrs)
        for key in attr:
            if key.startswith("data-"):
                self.data_attrs.add(key)
        if tag in ("input", "select", "textarea"):
            name = (attr.get("name") or attr.get("id") or "").strip().lower()
            ftype = (attr.get("type") or tag).strip().lower()
            if name:
                self.form_fields.add(f"{name}:{ftype}")
        if tag == "table":
            self._table_stack.append([])
            self._row_stack.append(None)
        elif tag == "tr" and self._table_stack:
            self._row_stack[-1] = []
        elif tag in ("td", "th") and self._row_stack and self._row_stack[-1] is not None:
            self._cell = []
            try:
                self._cell_span = max(1, int(attr.get("colspan") or 1))
            except ValueError:
                self._cell_span = 1

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row_stack \
                and self._row_stack[-1] is not None:
            self._row_stack[-1].append(" ".join("".join(self._cell).split()))
            # colspan shifts columns: keep placeholders so fingerprint sees it
            self._row_stack[-1].extend([""] * (self._cell_span - 1))
            self._cell = None
            self._cell_span = 1
        elif tag == "tr" and self._table_stack and self._row_stack[-1] is not None:
            if self._row_stack[-1]:
                self._table_stack[-1].append(self._row_stack[-1])
            self._row_stack[-1] = None
        elif tag == "table" and self._table_stack:
            self.tables.append(self._table_stack.pop())
            self._row_stack.pop()

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def normalise_header(cell: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (cell or "").lower()).strip()


def extract_tables(html: str) -> list[list[list[str]]]:
    """All tables as rows of cell text (header row first)."""
    parser = _Structure()
    parser.feed(html or "")
    parser.close()
    return parser.tables


def structure_signature(html_pages: dict[str, str] | str) -> dict:
    """Structural signature of one page or a {page_name: html} bundle."""
    pages = {"page": html_pages} if isinstance(html_pages, str) else dict(html_pages)
    signature: dict[str, dict] = {}
    # Page-key names are fetcher labels, not layout: canonicalise by content.
    for name, html in enumerate(sorted(pages.values())):
        name = str(name)
        parser = _Structure()
        parser.feed(html or "")
        parser.close()
        headers = []
        for table in parser.tables:
            if table:
                headers.append([normalise_header(c) for c in table[0]])
        signature[name] = {
            "table_headers": sorted(headers),
            "data_attrs": sorted(parser.data_attrs),
            "form_fields": sorted(parser.form_fields),
            # Only form presence matters; a Search button is not layout.
            "tags": sorted(t for t in parser.tags if t in ("form",)),
        }
    return signature


def fingerprint(html_pages: dict[str, str] | str) -> str:
    payload = json.dumps(structure_signature(html_pages), sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def layout_changed(old_fingerprint: str | None,
                   html_pages: dict[str, str] | str) -> bool:
    if not old_fingerprint:
        return True
    return fingerprint(html_pages) != old_fingerprint
