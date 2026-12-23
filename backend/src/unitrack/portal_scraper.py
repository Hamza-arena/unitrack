"""Portal scraper flow: the student gives their portal login once, done.

Voice-note flow, implemented as a backend pipeline on top of the pieces
that already existed (adapters.SourceSnapshot, generation, registry,
parser_config, service import):

1. The student opens the app and enters their university portal
   username/email + portal secret.  That secret exists only as a local
   variable for the length of one ``start_scrape`` call: it is never
   stored, never logged, never put in an error message, a review, an
   audit row or a parser config.  Cookies live in an in-memory jar that
   is discarded when the scrape ends.
2. Login: fetch the portal page, discover the login form (including
   hidden CSRF fields), submit it over the same origin only.  A
   CAPTCHA/OTP challenge at login stops everything with a clear error
   and records the university as ``manual_only`` -- it is never bypassed
   and the secret is not even submitted to a challenged form.
3. The logged-in landing URL is captured, then same-origin relevant
   pages (assignments / quizzes / attendance / courses ...) are crawled
   once each: bounded page count and depth, a polite injectable delay
   between requests, logout/delete/download links never followed,
   cross-origin links and redirects never followed, HTTP 429 stops the
   crawl immediately.
4. Subjects / tasks / attendance are collected into a canonical bundle
   (recognisable work/attendance tables merged across pages, identical
   rows de-duplicated).  The parser config is generated ONCE per
   university through the existing generation + registry pipeline and
   reused by every later student of that university.  A layout
   fingerprint change marks the adapter stale, regenerates it, and
   requires a fresh review/confirmation before anything imports.
5. Validation gate + review: nothing is imported until the student has
   seen the extracted subjects/tasks/attendance and explicitly
   confirmed them (``confirm_review``).  Layout mismatch, a failed
   validation gate, CAPTCHA/OTP, a failed login or a rate limit all
   import nothing and leave the old dashboard untouched.

Deadlines come out timezone-aware in the adapter's timezone
(Asia/Karachi by default) with stable external ids, exactly as
``parser_config.run_parser_config`` produces them.

Transport is injectable: production uses stdlib ``urllib`` with default
TLS verification; tests inject a fake portal.  The transport never
follows redirects and never stores cookies -- ``PortalSession`` does
both, in memory, same-origin only, so the rules are testable without a
network.  Plain-HTTP portals are refused (except localhost) so a portal
secret is never sent unencrypted.
"""
from __future__ import annotations

import html as _html
import ipaddress
import re
import secrets as _secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
from typing import Callable, Optional, Protocol, runtime_checkable

from .adapters import SourceSnapshot
from .fingerprint import extract_tables, fingerprint, normalise_header
from .generation import (
    AdapterGenerator,
    ValidationReport,
    assert_html_size,
    detect_captcha_otp,
    validate_config_against_sample,
)
from .models import ValidationError
from .manual_import import parse_upload
from .moodle_lms import ADAPTER_VERSION as MOODLE_ADAPTER_VERSION
from .moodle_lms import extract_sesskey, fetch_moodle_snapshot
from .erp_odoo import ADAPTER_VERSION as ERP_ADAPTER_VERSION
from .erp_odoo import fetch_erp_snapshot
from .parser_config import ParserConfig, run_parser_config, table_roles
from .portal_parsers import AdapterLayoutError
from .registry import (AdapterRegistry, PAIRED_PORTALS, institution_id,
                       institution_sources, normalise_uni_id, portal_key)
from .service import ImportResult, UniTrackService

Clock = Callable[[], datetime]
Sleeper = Callable[[float], None]

MAX_PAGE_BYTES = 2_000_000
_REDIRECT_STATUSES = (301, 302, 303, 307, 308)
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_RELEVANT_WORDS = (
    "assign", "quiz", "attend", "course", "subject", "task", "dashboard",
    "timetable", "schedule", "lecture", "deadline", "submission",
    "academic", "class", "my work",
)
_NEVER_FOLLOW = (
    "logout", "log-out", "signout", "sign-out", "delete", "remove",
    "withdraw", "drop-course", "unenroll", "unsubscribe",
)
_FILE_SUFFIXES = (
    ".pdf", ".zip", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".png", ".jpg", ".jpeg", ".gif", ".mp4", ".mp3", ".csv", ".txt",
)


# ---------------------------------------------------------------------------
# Errors: every failure imports nothing and says so plainly.
# ---------------------------------------------------------------------------

class PortalScraperError(ValidationError):
    """Base class.  ``code`` is stable for the UI; message is for humans."""

    code = "portal_scrape_failed"
    status = 422

    def __init__(self, message: object = "") -> None:
        # A portal request is review-only until confirmation.  Make that
        # invariant explicit for every scraper error, including early form and
        # URL validation failures that otherwise might sound ambiguous.
        text = str(message)
        if "nothing was imported" not in text.casefold():
            text = text.rstrip(" .") + ". Nothing was imported."
        super().__init__(text)


class PortalLoginError(PortalScraperError):
    code = "portal_login_failed"


class CaptchaOtpError(PortalScraperError):
    code = "captcha_or_otp"


class PortalRateLimitedError(PortalScraperError):
    code = "portal_rate_limited"
    status = 429


class PortalLayoutError(PortalScraperError):
    code = "portal_layout_changed"


class PortalValidationError(PortalScraperError):
    code = "portal_validation_failed"


class ReviewError(PortalScraperError):
    code = "review_not_usable"
    status = 409


# ---------------------------------------------------------------------------
# Transport: one raw request, no redirects, no cookies, no storage.
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class PortalResponse:
    status: int
    url: str                      # URL that was requested
    headers: dict[str, str]       # lower-cased names; set-cookie may repeat
    body: str
    set_cookies: list[str] = field(default_factory=list)


@runtime_checkable
class PortalTransport(Protocol):
    def request(self, method: str, url: str, *,
                data=None,
                headers: Optional[dict[str, str]] = None) -> PortalResponse:
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Return 3xx responses to PortalSession instead of following them."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


class UrllibTransport:
    """Stdlib transport.  TLS verification is the platform default."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout
        context = ssl.create_default_context()
        self._opener = urllib.request.build_opener(
            _NoRedirect(),
            urllib.request.HTTPSHandler(context=context),
        )

    def request(self, method: str, url: str, *,
                data=None,
                headers: Optional[dict[str, str]] = None) -> PortalResponse:
        body = None
        all_headers = {
            "User-Agent": "UniTrack/1.0 (student portal sync, own account)",
            "Accept": "text/html,application/xhtml+xml",
        }
        if headers:
            all_headers.update(headers)
        if data is not None:
            if isinstance(data, (str, bytes)):
                body = data.encode("utf-8") if isinstance(data, str) else data
                all_headers.setdefault("Content-Type", "application/json")
            else:
                body = urllib.parse.urlencode(data).encode("utf-8")
                all_headers["Content-Type"] = "application/x-www-form-urlencoded"
        request = urllib.request.Request(
            url, data=body, headers=all_headers, method=method)
        try:
            with self._opener.open(request, timeout=self.timeout) as resp:
                return self._read(resp.status, url, resp.headers, resp)
        except urllib.error.HTTPError as exc:
            # 3xx (redirect handler declined), 4xx and 5xx all land here;
            # they are answers the session logic must see, not exceptions.
            return self._read(exc.code, url, exc.headers, exc)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise PortalScraperError(
                "could not reach the university portal; check the portal "
                "address and your connection, then try again. "
                "Nothing was imported.") from exc

    @staticmethod
    def _read(status, url, headers, stream) -> PortalResponse:
        raw = stream.read(MAX_PAGE_BYTES + 1)
        if len(raw) > MAX_PAGE_BYTES:
            raise PortalScraperError(
                "a portal page was unexpectedly large; stopped, "
                "nothing was imported.")
        header_map: dict[str, str] = {}
        set_cookies: list[str] = []
        if headers is not None:
            for name, value in headers.items():
                if name.lower() == "set-cookie":
                    set_cookies.append(value)
                else:
                    header_map[name.lower()] = value
        charset = "utf-8"
        content_type = header_map.get("content-type", "")
        match = re.search(r"charset=([\w.-]+)", content_type)
        if match:
            charset = match.group(1)
        try:
            text = raw.decode(charset, errors="replace")
        except (LookupError, UnicodeDecodeError):
            text = raw.decode("utf-8", errors="replace")
        return PortalResponse(status=int(status), url=url,
                              headers=header_map, body=text,
                              set_cookies=set_cookies)


# ---------------------------------------------------------------------------
# URL / origin helpers
# ---------------------------------------------------------------------------

def _origin(url: str) -> tuple[str, str, int]:
    parts = urllib.parse.urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return (parts.scheme.lower(), (parts.hostname or "").lower(), port)


def _origin_key(url: str) -> str:
    scheme, host, port = _origin(url)
    return f"{scheme}://{host}:{port}"


def _validate_portal_url(portal_url: str) -> str:
    url = (portal_url or "").strip()
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PortalScraperError(
            "portal address must be a full http(s) URL, e.g. "
            "https://portal.your-university.edu.pk/login")
    if parts.username or parts.password:
        raise PortalScraperError(
            "portal address must not contain a username or secret; "
            "enter those in their own fields.")
    if parts.scheme == "http" and parts.hostname.lower() not in _LOCAL_HOSTS:
        raise PortalScraperError(
            "this portal address uses plain HTTP, so your portal secret "
            "would travel unencrypted. UniTrack refuses to send it; use "
            "the portal's HTTPS address or import manually. "
            "Nothing was imported.")
    try:
        address = ipaddress.ip_address(parts.hostname)
    except ValueError:
        address = None
    if address is not None and not address.is_loopback and (
            address.is_private or address.is_link_local
            or address.is_reserved or address.is_multicast):
        # Authenticated users supply the portal URL; never let the
        # server be aimed at internal addresses (SSRF).  Hostnames that
        # resolve privately still need egress filtering at deployment.
        raise PortalScraperError(
            "portal address points at a private/internal network "
            "address; refusing. Nothing was imported.")
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def _normalise_url(url: str) -> str:
    """Visited-set key: no fragment, query parameters sorted."""
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.urlencode(
        sorted(urllib.parse.parse_qsl(parts.query, keep_blank_values=True)))
    path = parts.path or "/"
    return urllib.parse.urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, query, ""))


def _display_path(url: str) -> str:
    """Path only for reviews/audit: query strings can carry secrets."""
    return urllib.parse.urlsplit(url).path or "/"


# ---------------------------------------------------------------------------
# HTML form + link discovery
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class _Field:
    name: str
    field_type: str
    value: str = ""


@dataclass(slots=True)
class _Form:
    action: str
    method: str
    fields: list[_Field] = field(default_factory=list)


class _PageParser(HTMLParser):
    """Collect forms (with fields) and links (href + visible text)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[_Form] = []
        self.links: list[tuple[str, str]] = []
        self._form: Optional[_Form] = None
        self._link_href: Optional[str] = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr = {k.lower(): (v or "") for k, v in attrs}
        if tag == "form":
            self._form = _Form(
                action=attr.get("action", ""),
                method=(attr.get("method") or "get").strip().lower())
            self.forms.append(self._form)
        elif tag == "input" and self._form is not None:
            name = attr.get("name", "").strip()
            if name:
                self._form.fields.append(_Field(
                    name=name,
                    field_type=(attr.get("type") or "text").strip().lower(),
                    value=attr.get("value", "")))
        elif tag == "a" and attr.get("href"):
            self._link_href = attr["href"].strip()
            self._link_text = []

    def handle_data(self, data):
        if self._link_href is not None:
            self._link_text.append(data)

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None
        elif tag == "a" and self._link_href is not None:
            text = " ".join("".join(self._link_text).split())
            self.links.append((self._link_href, text))
            self._link_href = None
            self._link_text = []


def _parse_page(body: str) -> _PageParser:
    parser = _PageParser()
    parser.feed(body or "")
    parser.close()
    return parser


def _login_form(body: str) -> Optional[_Form]:
    for form in _parse_page(body).forms:
        if any(f.field_type == "password" for f in form.fields):
            return form
    return None


_USERNAME_HINTS = ("user", "email", "login", "roll", "reg", "student", "id")


def _username_field(form: _Form) -> Optional[_Field]:
    candidates = [
        f for f in form.fields
        if f.field_type in ("text", "email", "tel", "number", "")
    ]
    if not candidates:
        return None

    def score(f: _Field) -> int:
        name = f.name.lower()
        points = 0
        if f.field_type == "email":
            points += 4
        for hint in _USERNAME_HINTS:
            if hint in name:
                points += 2
        if "search" in name or "captcha" in name:
            points -= 10
        return points

    return max(candidates, key=score)


# ---------------------------------------------------------------------------
# Session: in-memory cookies + same-origin redirects, discarded after use.
# ---------------------------------------------------------------------------

class PortalSession:
    def __init__(self, transport: PortalTransport, portal_url: str,
                 max_redirects: int = 5) -> None:
        self.transport = transport
        self.portal_url = portal_url
        self.origin = _origin(portal_url)
        self.max_redirects = max_redirects
        # (name, path) -> value.  Memory only; never persisted anywhere.
        self._cookies: dict[tuple[str, str], str] = {}

    def _store_cookies(self, response: PortalResponse, request_url: str) -> None:
        for header in response.set_cookies:
            pair, _, rest = header.partition(";")
            name, _, value = pair.partition("=")
            name, value = name.strip(), value.strip()
            if not name:
                continue
            attrs = {}
            for chunk in rest.split(";"):
                key, _, val = chunk.partition("=")
                attrs[key.strip().lower()] = val.strip()
            path = attrs.get("path") or _display_path(request_url).rsplit(
                "/", 1)[0] + "/"
            if not value or attrs.get("max-age") == "0":
                self._cookies.pop((name, path), None)
            else:
                self._cookies[(name, path)] = value

    def _cookie_header(self, url: str) -> Optional[str]:
        path = _display_path(url)
        pairs = [f"{name}={value}"
                 for (name, cookie_path), value in self._cookies.items()
                 if path.startswith(cookie_path)]
        return "; ".join(pairs) if pairs else None

    def request(self, method: str, url: str,
                data=None, content_type: Optional[str] = None) -> PortalResponse:
        """One logical request, following same-origin redirects only."""
        current_url, current_method, current_data = url, method, data
        for _hop in range(self.max_redirects + 1):
            if _origin(current_url) != self.origin:
                raise PortalScraperError(
                    "the portal tried to send UniTrack to a different "
                    "website; stopped for safety, nothing was imported.")
            headers = {}
            if content_type:
                headers["Content-Type"] = content_type
            cookie = self._cookie_header(current_url)
            if cookie:
                headers["Cookie"] = cookie
            response = self.transport.request(
                current_method, current_url, data=current_data,
                headers=headers)
            self._store_cookies(response, current_url)
            if response.status == 429:
                raise PortalRateLimitedError(
                    "the university portal asked us to slow down "
                    "(HTTP 429); stopped immediately, nothing was "
                    "imported. Try again later.")
            if response.status not in _REDIRECT_STATUSES:
                response.url = current_url
                return response
            location = response.headers.get("location", "").strip()
            if not location:
                response.url = current_url
                return response
            next_url = urllib.parse.urljoin(current_url, location)
            if _origin(next_url) != self.origin:
                raise PortalScraperError(
                    "the portal redirected to a different website "
                    "(possibly a separate sign-in service); UniTrack "
                    "only talks to your university portal itself, so it "
                    "stopped and imported nothing. Use manual import "
                    "for this portal.")
            if response.status == 303 or (
                    response.status in (301, 302)
                    and current_method.upper() == "POST"):
                current_method, current_data = "GET", None
            current_url = next_url
        raise PortalScraperError(
            "the portal redirected too many times; stopped, "
            "nothing was imported.")

    def close(self) -> None:
        self._cookies.clear()


# ---------------------------------------------------------------------------
# Crawl + canonical bundle
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class _CrawlResult:
    landing_url: str
    pages: dict[str, str]          # normalised URL -> HTML, landing first
    warnings: list[str] = field(default_factory=list)
    skipped_cross_origin: int = 0


def _relevant_link(url: str, text: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    haystack = f"{parts.path} {parts.query} {text}".lower()
    if any(word in haystack for word in _NEVER_FOLLOW):
        return False
    if parts.path.lower().endswith(_FILE_SUFFIXES):
        return False
    return any(word in haystack for word in _RELEVANT_WORDS)


def _bundle_categories(bundle: dict[str, str]) -> tuple[bool, bool]:
    """(has work data, has attendance data) recognisable in the bundle."""
    has_work = has_attendance = False
    for body in bundle.values():
        if "data-course" in body and "data-work" in body:
            has_work = True
        for table in extract_tables(body):
            if not table:
                continue
            roles = table_roles([normalise_header(c) for c in table[0]])
            if "deadline" in roles and "title" in roles:
                has_work = True
            if "total" in roles and ("present" in roles or "absent" in roles):
                has_attendance = True
    return has_work, has_attendance


_STUDENT_ID_PATTERN = re.compile(
    r"\b(?:student\s*(?:id|number|no\.?)|roll\s*(?:number|no\.?)|"
    r"registration\s*(?:number|no\.?)|reg\.?\s*no\.?)\s*[:#-]?\s*"
    r"([A-Z0-9][A-Z0-9./_-]{2,79})(?=\s|$|[),;])", re.I)


def _portal_identity(body: str) -> Optional[str]:
    """Read an explicitly labelled student ID, never a login username.

    Portal HTML is reduced to visible-ish text before matching so markup
    cannot join an unrelated label and value.  More than one labelled ID is
    treated as unsafe: importing an ambiguous account could mix records.
    """
    text = _html.unescape(re.sub(r"<[^>]+>", " ", body or ""))
    values = {match.group(1).strip() for match in _STUDENT_ID_PATTERN.finditer(text)
              if any(ch.isdigit() for ch in match.group(1))}
    if len(values) > 1:
        raise PortalValidationError(
            "Multiple student IDs were found on the portal. Select your own summary."
        )
    return next(iter(values), None)


def _canonical_bundle(pages: dict[str, str]) -> dict[str, str]:
    """Merge recognisable tables across pages into one synthetic page.

    Same-header tables (e.g. assignments split per subject) become one
    table with identical rows de-duplicated, so the parser config and
    the layout fingerprint are stable no matter which page a table was
    on or how the crawl was ordered.  Unrecognisable tables (profile,
    fees, menus) are dropped: they are not student work/attendance and
    must not churn the fingerprint.  Card-style pages are kept whole.
    """
    merged: dict[tuple[str, ...], list[list[str]]] = {}
    order: list[tuple[str, ...]] = []
    seen_rows: dict[tuple[str, ...], set[tuple[str, ...]]] = {}
    card_pages: dict[str, str] = {}
    for url, body in pages.items():
        if "data-course" in body and "data-work" in body:
            card_pages[f"cards:{_display_path(url)}"] = body
        for table in extract_tables(body):
            if len(table) < 1:
                continue
            header = [normalise_header(c) for c in table[0]]
            roles = table_roles(header)
            is_work = "deadline" in roles and "title" in roles
            is_attendance = "total" in roles and (
                "present" in roles or "absent" in roles)
            if not (is_work or is_attendance):
                continue
            signature = tuple(header)
            if signature not in merged:
                merged[signature] = [list(table[0])]
                seen_rows[signature] = set()
                order.append(signature)
            for row in table[1:]:
                key = tuple(row)
                if key in seen_rows[signature]:
                    continue
                seen_rows[signature].add(key)
                merged[signature].append(list(row))
    chunks = ["<html><body>"]
    for signature in order:
        chunks.append("<table>")
        for index, row in enumerate(merged[signature]):
            tag = "th" if index == 0 else "td"
            cells = "".join(
                f"<{tag}>{_html.escape(cell)}</{tag}>" for cell in row)
            chunks.append(f"<tr>{cells}</tr>")
        chunks.append("</table>")
    chunks.append("</body></html>")
    bundle = {"portal": "".join(chunks)}
    bundle.update(card_pages)
    return bundle


# ---------------------------------------------------------------------------
# Review: what the student sees before anything is imported.
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class ScrapeReview:
    review_id: str
    uni_id: str
    student_id: str
    adapter_version: int
    reused_existing: bool        # config generated earlier, reused as-is
    regenerated: bool            # layout had changed; new version generated
    landing_path: str
    pages_crawled: list[str]     # paths only, never query strings
    snapshot: SourceSnapshot
    validation: Optional[ValidationReport]
    warnings: list[str]
    created_at: datetime
    timezone_name: str = "Asia/Karachi"
    # Internal bookkeeping (not shown): who imports where, expiry, state.
    user_id: str = ""
    expires_at: Optional[datetime] = None
    portal_origin: str = ""
    manual: bool = False
    builtin_adapter: bool = False  # hand-written adapter (e.g. Moodle)
    # Explicitly linked generic second portal, if any.  This is internal
    # bookkeeping and is intentionally omitted from the review JSON.
    paired_institution: Optional[str] = None
    portal_identity: Optional[str] = None

    @property
    def counts(self) -> dict[str, int]:
        return {
            "subjects": len(self.snapshot.subjects),
            "work_items": len(self.snapshot.work_items),
            "attendance": len(self.snapshot.attendance),
        }

    def summary_dict(self) -> dict:
        """JSON-safe preview for the review screen.  No credentials, ever."""
        return {
            "review_id": self.review_id,
            "manual": self.manual,
            "portal_origin": self.portal_origin,
            "uni_id": self.uni_id,
            "adapter_version": self.adapter_version,
            "builtin_adapter": self.builtin_adapter,
            "reused_existing": self.reused_existing,
            "regenerated": self.regenerated,
            "landing_path": self.landing_path,
            "pages_crawled": list(self.pages_crawled),
            "counts": self.counts,
            "warnings": list(self.warnings),
            "validation": (self.validation.to_dict()
                           if self.validation else None),
            "subjects": [
                {"external_id": s.external_id, "name": s.name,
                 "code": s.code, "teacher": s.teacher}
                for s in self.snapshot.subjects
            ],
            "work_items": [
                {"external_id": i.external_id,
                 "subject_external_id": i.subject_external_id,
                 "title": i.title, "kind": i.kind, "status": i.status,
                 # Stored instant (UTC) plus the portal-local wall time
                 # the student recognises, e.g. 23:59 Asia/Karachi.
                 "deadline": i.deadline.isoformat(),  # type: ignore[union-attr]
                 "deadline_local": i.deadline.astimezone(  # type: ignore[union-attr]
                     ZoneInfo(self.timezone_name)).isoformat()}
                for i in self.snapshot.work_items
            ],
            "attendance": [
                {"subject_external_id": a.subject_external_id,
                 "total_classes": a.total_classes,
                 "present_classes": a.present_classes,
                 "absent_classes": a.absent_classes}
                for a in self.snapshot.attendance
            ],
        }


# ---------------------------------------------------------------------------
# The flow
# ---------------------------------------------------------------------------

class PortalScraperFlow:
    """Login -> crawl -> generate-once/reuse -> validate -> review -> import."""

    def __init__(self, service: UniTrackService, registry: AdapterRegistry,
                 *, transport: Optional[PortalTransport] = None,
                 transport_factory: Optional[Callable[[], PortalTransport]] = None,
                 generator: Optional[AdapterGenerator] = None,
                 clock: Optional[Clock] = None,
                 sleeper: Optional[Sleeper] = None,
                 max_pages: int = 25, max_depth: int = 2,
                 delay_seconds: float = 0.5, timeout: float = 15.0,
                 review_ttl: timedelta = timedelta(minutes=30),
                 min_interval_seconds: float = 0.0) -> None:
        self.service = service
        self.registry = registry
        self.transport = transport
        self.transport_factory = transport_factory
        self.generator = generator
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.sleeper = sleeper or time.sleep
        self.max_pages = max(1, min(100, max_pages))
        self.max_depth = max(0, min(5, max_depth))
        self.delay_seconds = max(0.0, delay_seconds)
        self.timeout = timeout
        self.review_ttl = review_ttl
        self.min_interval_seconds = max(0.0, min_interval_seconds)
        self._reviews: dict[str, ScrapeReview] = {}
        self._last_attempt: dict[str, datetime] = {}

    # -- public API ---------------------------------------------------------
    def start_from_form(self, student: str, data: dict) -> ScrapeReview:
        """Resolve the user-supplied URL before granting any adapter permissions."""
        labels = {"portal_url": "portal link", "username": "portal username / email",
                  "password": "portal password"}
        for field, label in labels.items():
            if not isinstance(data.get(field), str) or not data[field].strip():
                raise PortalScraperError(f"Enter your {label}.")
        # Older/newer frontends may send uni_name and/or uni_id. Validate the
        # human name when present so an empty ID can never reach the registry;
        # adapter identity still comes from the verified portal origin below.
        supplied_id = data.get("uni_id") or data.get("uni_name")
        if supplied_id is not None:
            if not isinstance(supplied_id, str) or not supplied_id.strip():
                raise PortalScraperError("Enter your university name.")
            try:
                normalise_uni_id(supplied_id)
            except Exception:
                raise PortalScraperError(
                    "Enter your university name using letters or numbers.") from None
        url = _validate_portal_url(data["portal_url"])
        origin = _origin_key(url)
        db = self.service.storage
        source = db.portal_alias(origin) or portal_key(origin)
        # A legacy enrollment without a verified host cannot be linked
        # by supplying its spelling. The ordinary reset rules still apply.
        pair = data.get("pair_with_existing") is True or \
            str(data.get("pair_with_existing", "")).casefold() == "true"
        confirm_pair = data.get("confirm_same_university") is True or \
            str(data.get("confirm_same_university", "")).casefold() == "true"
        return self.start_scrape(
            student, source, url, data["username"], data["password"],
            user_id=student,
            pair_with_existing=pair,
            confirm_same_university=confirm_pair)

    def start_scrape(self, student_id: str, uni_id: str, portal_url: str,
                     username: str, portal_secret: str, *,
                     user_id: Optional[str] = None,
                     timezone_name: str = "Asia/Karachi",
                     pair_with_existing: bool = False,
                     confirm_same_university: bool = False) -> ScrapeReview:
        """Log in, crawl, generate/reuse the adapter, return a review.

        Imports nothing.  ``portal_secret`` is used only inside this
        call (form submission) and is never stored or logged.
        """
        uni_id = normalise_uni_id(uni_id)
        if uni_id in {"manual", "sample", "seed", "demo"}:
            raise PortalScraperError("Choose a university name. That ID is reserved.")
        if not (username or "").strip() or not portal_secret:
            raise PortalLoginError(
                "enter your portal username/email and portal secret.")
        url = _validate_portal_url(portal_url)
        owner = user_id or student_id
        enrolled = self.registry.student_uni(student_id)
        db = self.service.storage
        paired_institution = None
        linked = db.portal_link(owner, uni_id)
        if enrolled and enrolled != institution_id(uni_id):
            # A generic second portal is accepted only when the user has
            # explicitly selected the optional pairing action.  The domain is
            # never guessed and no other account is affected.
            if linked and linked.get("institution") == enrolled:
                paired_institution = enrolled
            elif not pair_with_existing:
                raise PortalScraperError(
                    f"Your account is linked to {enrolled}. Choose 'Add second portal' "
                    "to link another address, or reset the university. Nothing was imported.")
            elif not confirm_same_university:
                raise PortalScraperError(
                    "Confirm that both displayed portal addresses belong to the same "
                    "university before linking the second portal. Nothing was imported.")
            else:
                paired_institution = enrolled
        elif enrolled:
            paired_institution = (linked or {}).get("institution")
        if enrolled and paired_institution:
            linked_sources = db.linked_sources(owner, paired_institution)
            if uni_id not in linked_sources and len(linked_sources) >= 2:
                raise PortalScraperError(
                    "UniTrack allows at most two portals for one university account. "
                    "Nothing was imported.")
        origin = _origin_key(url)
        if (self.service.storage.portal_origin(uni_id) not in (None, origin)
                or (uni_id in PAIRED_PORTALS and PAIRED_PORTALS[uni_id].origin != origin)):
            raise PortalScraperError("This address does not match the university's "
                                     "confirmed portal. Nothing was imported.")
        last = self._last_attempt.get(student_id)
        if (self.min_interval_seconds and last is not None
                and (self.clock() - last).total_seconds()
                < self.min_interval_seconds):
            raise PortalRateLimitedError(
                "a portal sync was just attempted; wait a few seconds "
                "before trying again so the portal does not lock your "
                "account. Nothing was imported.")
        self._last_attempt[student_id] = self.clock()
        if self.registry.is_manual_only(uni_id):
            raise CaptchaOtpError(
                "this university portal needs CAPTCHA/OTP at login, so "
                "auto-sync is off for it. Log in yourself and use "
                "manual import. Nothing was imported.")

        self.expire_reviews()
        self._discard_student_reviews(student_id)
        review_id = _secrets.token_hex(16)
        db.begin_review(student_id, uni_id, review_id, self.clock() + self.review_ttl)
        try:
            review = self._prepare_review(student_id, uni_id, url, username, portal_secret,
                                          owner, timezone_name, review_id,
                                          paired_institution=paired_institution)
            review.portal_origin = origin
            db.bind_review(student_id, review_id, review.adapter_version, review.expires_at)
            self._reviews[review_id] = review
            return review
        except Exception:
            db.discard_review(student_id, review_id)
            raise

    def _prepare_review(self, student_id: str, uni_id: str, url: str, username: str,
                        portal_secret: str, user_id: str, timezone_name: str,
                        review_id: str,
                        paired_institution: Optional[str] = None) -> ScrapeReview:
        transport = (self.transport_factory() if self.transport_factory
                     else self.transport or UrllibTransport(self.timeout))
        session = PortalSession(transport, url)
        try:
            landing = self._login(session, url, username.strip(),
                                  portal_secret, uni_id, student_id, review_id)
            identity = _portal_identity(landing.body)
            campus = PAIRED_PORTALS.get(uni_id)
            if (campus and campus.category == "work"
                    and "lms.superior.edu.pk" in url
                    and extract_sesskey(landing.body)):
                return self._moodle_review(
                    session, landing_body=landing.body, landing_url=landing.url,
                    student_id=student_id, uni_id=uni_id, user_id=user_id,
                    timezone_name=timezone_name, review_id=review_id,
                    paired_institution=paired_institution, portal_identity=identity)
            if (campus and campus.category == "attendance"
                    and "erp.superior.edu.pk" in url):
                try:
                    return self._erp_review(
                        session, landing_url=landing.url,
                        student_id=student_id, uni_id=uni_id,
                        user_id=user_id, timezone_name=timezone_name,
                        review_id=review_id, paired_institution=paired_institution,
                        portal_identity=identity)
                except PortalLayoutError as exc:
                    # Attendance page missing/unrecognised: fall back to
                    # the generic crawl (same validation + review gate)
                    # rather than importing nothing on a layout variant.
                    if "attendance page" not in str(exc):
                        raise
            crawl = self._crawl(session, landing)
        finally:
            session.close()
            # Drop our references promptly; the secret was never copied
            # into any stored structure.
            portal_secret = ""
            username = ""

        bundle = _canonical_bundle(crawl.pages)
        identity = _portal_identity("\n".join(crawl.pages.values())) or identity
        assert_html_size(bundle)
        has_work, has_attendance = _bundle_categories(bundle)
        if not (has_work or has_attendance):
            raise PortalLayoutError(
                "logged in, but no recognisable assignments/attendance "
                "tables were found on the crawled pages. The portal "
                "layout may have changed or needs a hand-written "
                "adapter. Nothing was imported; your old data is "
                "unchanged.")

        review = self._resolve_adapter(
            student_id=student_id, uni_id=uni_id, bundle=bundle,
            has_work=has_work, has_attendance=has_attendance,
            crawl=crawl, user_id=user_id or student_id,
            timezone_name=timezone_name, review_id=review_id,
            paired_institution=paired_institution, portal_identity=identity)
        self.service.storage.audit(
            self.clock(), student_id, "portal_scrape_review_ready",
            {"uni_id": uni_id, "adapter_version": review.adapter_version,
             "reused_existing": review.reused_existing,
             "regenerated": review.regenerated,
             "pages_crawled": len(review.pages_crawled),
             **review.counts})
        return review

    def _moodle_review(self, session, *, landing_body, landing_url,
                       student_id, uni_id, user_id, timezone_name,
                       review_id, paired_institution=None,
                       portal_identity=None) -> ScrapeReview:
        """Superior LMS: hand-written Moodle adapter, same review flow."""
        try:
            result = fetch_moodle_snapshot(
                session, landing_body=landing_body, source=uni_id,
                now=self.clock())
        except ValueError as exc:
            raise PortalLayoutError(str(exc)) from exc
        # An empty assignments/quizzes page is a valid Moodle state.  Keep the
        # current-term subjects and let the review show zero work items instead
        # of turning a genuine empty course into a connection/layout error.
        now = self.clock()
        warnings = list(result.warnings)
        if not portal_identity:
            warnings.append(
                "Student identity could not be verified on this portal. "
                "Check the account before confirming the import.")
        review = ScrapeReview(
            review_id=review_id, uni_id=uni_id, student_id=student_id,
            adapter_version=MOODLE_ADAPTER_VERSION, reused_existing=True,
            regenerated=False, landing_path=_display_path(landing_url),
            pages_crawled=result.pages_crawled, snapshot=result.snapshot,
            validation=None, warnings=warnings, created_at=now,
            timezone_name=timezone_name, user_id=user_id,
            expires_at=now + self.review_ttl, builtin_adapter=True,
            paired_institution=paired_institution, portal_identity=portal_identity)
        self.service.storage.audit(
            now, student_id, "portal_scrape_review_ready",
            {"uni_id": uni_id, "adapter_version": review.adapter_version,
             "builtin_adapter": True, "pages_crawled": len(review.pages_crawled),
             **review.counts})
        return review

    def _erp_review(self, session, *, landing_url,
                    student_id, uni_id, user_id, timezone_name,
                    review_id, paired_institution=None,
                    portal_identity=None) -> ScrapeReview:
        """Superior ERP: hand-written Odoo adapter, same review flow.

        Future-term enrollment (e.g. Spring 2027) is excluded inside
        the adapter; only current/past-term recorded attendance is
        reviewed.  Zero recorded rows is an honest review, not an
        error: the student sees future courses were hidden and that
        no current classes are recorded yet.
        """
        try:
            result = fetch_erp_snapshot(
                session, source=uni_id, now=self.clock())
        except ValueError as exc:
            raise PortalLayoutError(str(exc)) from exc
        now = self.clock()
        warnings = list(result.warnings)
        if not portal_identity:
            warnings.append(
                "Student identity could not be verified on this portal. "
                "Check the account before confirming the import.")
        review = ScrapeReview(
            review_id=review_id, uni_id=uni_id, student_id=student_id,
            adapter_version=ERP_ADAPTER_VERSION, reused_existing=True,
            regenerated=False, landing_path=_display_path(landing_url),
            pages_crawled=result.pages_crawled, snapshot=result.snapshot,
            validation=None, warnings=warnings, created_at=now,
            timezone_name=timezone_name, user_id=user_id,
            expires_at=now + self.review_ttl, builtin_adapter=True,
            paired_institution=paired_institution, portal_identity=portal_identity)
        self.service.storage.audit(
            now, student_id, "portal_scrape_review_ready",
            {"uni_id": uni_id, "adapter_version": review.adapter_version,
             "builtin_adapter": True, "pages_crawled": len(review.pages_crawled),
             "future_excluded": result.future_excluded,
             **review.counts})
        return review

    def start_manual_review(self, student: str, data: dict) -> ScrapeReview:
        snapshot = parse_upload(data)
        if not snapshot.subjects:
            raise ValidationError("Include subject rows for the tasks and attendance in your file.")
        now = self.clock()
        snapshot.fetched_at = now
        review = ScrapeReview(
            review_id=_secrets.token_hex(16), student_id=student, user_id=student,
            uni_id="", adapter_version=0, reused_existing=False, regenerated=False,
            landing_path="", pages_crawled=[], snapshot=snapshot, validation=None,
            warnings=[], created_at=now, expires_at=now+self.review_ttl, manual=True)
        self._discard_student_reviews(student)
        self._reviews[review.review_id] = review
        return review

    def confirm_review(self, review_id: str, *, student_id: str,
                       acknowledge_extracted: bool = False) -> ImportResult:
        """Student checked the numbers -> activate adapter (if new) + import."""
        review = self._usable_review(review_id, student_id)
        if not acknowledge_extracted:
            raise ReviewError(
                "check the extracted subjects, tasks and attendance "
                "against your portal first, then confirm. "
                "Nothing was imported yet.")
        db = self.service.storage
        try:
            with db.atomic():
                return self._commit_review(review)
        finally:
            self._discard(review)

    def _commit_review(self, review: ScrapeReview) -> ImportResult:
        student_id = review.student_id
        db = self.service.storage
        review.snapshot.validate()
        if review.manual:
            if review.snapshot.source != "manual":
                raise ReviewError("Invalid manual review.")
            result = self.service.import_snapshot(review.snapshot, now=self.clock(),
                                                  user_id=student_id)
            db.audit(self.clock(), student_id, "manual_import_confirmed", review.counts)
            return result
        school = review.paired_institution or institution_id(review.uni_id)
        if (review.snapshot.source != review.uni_id
                or self.registry.student_uni(student_id) not in (None, school)
                or not db.pending_review(student_id, review.uni_id, review.review_id,
                                         self.clock(), review.adapter_version)):
            raise ReviewError("Enrollment changed. Nothing was imported.")
        # Check the explicit ID before origins or imported rows are touched.
        # The surrounding atomic block preserves the first portal on a
        # mismatch from a second portal.
        if review.portal_identity:
            try:
                db.remember_portal_identity(review.user_id, school,
                                            review.portal_identity)
            except ValidationError as exc:
                raise ReviewError(str(exc)) from exc
        db.remember_origin(review.uni_id, review.portal_origin)
        if review.adapter_version and not review.builtin_adapter:
            record = self.registry.latest(review.uni_id)
            if record is None or record.version != review.adapter_version:
                raise ReviewError(
                    "a newer adapter version exists for this university; "
                    "run the sync again to review the latest numbers. "
                    "Nothing was imported.")
            if record.status == "pending_confirmation":
                self.registry.confirm(
                    review.uni_id, review.adapter_version,
                    actor=student_id, review_id=review.review_id, acknowledge_extracted=True,
                    expected_institution=review.paired_institution)
            elif record.status != "active":
                raise ReviewError(
                    f"adapter v{review.adapter_version} is "
                    f"{record.status}; it cannot import. Run the sync "
                    "again. Nothing was imported.")
        snapshot = review.snapshot
        if review.paired_institution or review.uni_id in PAIRED_PORTALS:
            # Only the institution's course identities are shared. Each
            # adapter and each successful review retains its own origin.
            snapshot = replace(snapshot, source=school)
        result = self.service.import_snapshot(
            snapshot, now=self.clock(), user_id=review.user_id)
        campus = PAIRED_PORTALS.get(review.uni_id)
        if review.builtin_adapter and (campus is None or campus.category == "work"):
            # App shows only current-term courses everywhere; older
            # subjects stay stored but hidden until setting turned off.
            # The ERP attendance import must not replace the LMS
            # current-course list with its recorded subset.
            db.set_current_courses(
                review.user_id, snapshot.source,
                [s.external_id for s in snapshot.subjects])
        if review.paired_institution or review.uni_id in PAIRED_PORTALS:
            db.touch_last_updated(self.clock(), source=review.uni_id, user_id=review.user_id)
        # Persist the explicit account-scoped link only after successful
        # validation/import. Failed login or second-review rejection leaves
        # the first portal and its link untouched.
        db.link_portal(review.user_id, school, review.uni_id, review.portal_origin)
        if not self.registry.student_uni(student_id):
            self.registry.enroll(student_id, school)
        self.service.storage.audit(
            self.clock(), student_id, "portal_scrape_imported",
            {"uni_id": review.uni_id,
             "adapter_version": review.adapter_version,
             "reused_existing": review.reused_existing,
             "regenerated": review.regenerated, **result.to_dict()})
        return result

    def reject_review(self, review_id: str, *, student_id: str) -> None:
        """Student says the numbers look wrong -> discard, import nothing."""
        review = self._usable_review(review_id, student_id)
        if review.manual:
            self._discard(review)
            return
        record = None if review.builtin_adapter else self.registry.latest(review.uni_id)
        if (record is not None
                and record.version == review.adapter_version
                and record.status == "pending_confirmation"):
            # A rejected generated config must not be confirmed later by
            # anyone; the next scrape regenerates from scratch.
            self.registry.reject(review.uni_id, review.adapter_version,
                                 actor=student_id, review_id=review_id,
                                 expected_institution=review.paired_institution)
        self._discard(review)
        self.service.storage.audit(
            self.clock(), student_id, "portal_scrape_rejected",
            {"uni_id": review.uni_id,
             "adapter_version": review.adapter_version})

    def _discard(self, review: ScrapeReview) -> None:
        self._reviews.pop(review.review_id, None)
        self.service.storage.discard_review(review.student_id, review.review_id)

    def _discard_student_reviews(self, student: str) -> None:
        for review in list(self._reviews.values()):
            if review.student_id == student:
                self._discard(review)

    def expire_reviews(self) -> None:
        now = self.clock()
        for review in list(self._reviews.values()):
            if review.expires_at and now >= review.expires_at:
                self._discard(review)

    def enrollment(self, student: str) -> dict:
        uni = self.registry.student_uni(student)
        sources = institution_sources(uni) if uni else set()
        db = self.service.storage
        if uni:
            sources |= db.linked_sources(student, uni)
        confirmed = [s for s in sources if db.has_portal_data(student, s)]
        imports = {}
        for source in confirmed:
            origin = db.portal_origin(source)
            if origin:
                imported = db.last_updated(source, student)
                imports[origin] = imported.isoformat() if imported else None
        updated = db.last_updated(user_id=student)
        return {"university": uni, "origins": sorted(imports),
                "imported_at": imports, "confirmed": bool(confirmed),
                "last_updated_utc": updated.isoformat() if updated else None}

    def reset_university(self, student: str, *, admin_id: str | None = None) -> None:
        db = self.service.storage
        with db.atomic():
            state = self.enrollment(student)
            uni = state["university"]
            if not uni:
                raise ReviewError("There is no university linked to this account.")
            if state["confirmed"] and admin_id is None:
                raise ReviewError("A confirmed import exists. Ask an admin to reset your university.")
            sources = institution_sources(uni) | db.linked_sources(student, uni)
            db.reset_enrollment(student, uni, sources, self.clock())
            db.audit(self.clock(), admin_id or student,
                     "admin.university_reset" if admin_id else "student.university_changed",
                     {"target": student, "uni_id": uni, "archived": state["confirmed"]})
        self._discard_student_reviews(student)

    # -- login ---------------------------------------------------------------
    def _login(self, session: PortalSession, url: str, username: str,
               portal_secret: str, uni_id: str,
               student_id: str, review_id: str) -> PortalResponse:
        first = session.request("GET", url)
        self._check_challenge(first.body, uni_id, student_id,
                              review_id=review_id)
        form = _login_form(first.body)
        if form is None:
            if first.status in (401, 403):
                raise PortalLoginError(
                    "the portal refused access before login "
                    f"(HTTP {first.status}). Nothing was imported.")
            # No login form: maybe the given URL is already the logged-in
            # landing page.  Only proceed if it really looks like one.
            if self._looks_logged_in(first.body):
                return first
            raise PortalLoginError(
                "could not find a login form at that portal address. "
                "Check the address (it should be the portal login page). "
                "Nothing was imported.")
        if first.status >= 400:
            raise PortalLoginError(
                f"the portal login page returned HTTP {first.status}. "
                "Nothing was imported.")

        user_field = _username_field(form)
        secret_field = next(
            f for f in form.fields if f.field_type == "password")
        if user_field is None:
            raise PortalLoginError(
                "the portal login form has no username/email field "
                "UniTrack can recognise. Nothing was imported.")
        data: dict[str, str] = {}
        submit_added = False
        for f in form.fields:
            if f.field_type == "hidden":
                data[f.name] = f.value          # CSRF + friends, as-is
            elif f.name == user_field.name:
                data[f.name] = username
            elif f.name == secret_field.name:
                data[f.name] = portal_secret
            elif f.field_type == "submit" and not submit_added and f.value:
                data[f.name] = f.value
                submit_added = True
            elif f.field_type in ("text", "email", "tel", "number", ""):
                data[f.name] = f.value
            # checkboxes/radios/buttons are left at portal defaults.
        action = urllib.parse.urljoin(first.url, form.action or first.url)
        if _origin(action) != session.origin:
            raise PortalScraperError(
                "the portal login form submits to a different website; "
                "refusing to send your portal secret there. "
                "Nothing was imported.")
        if form.method == "get":
            raise PortalLoginError(
                "this portal submits its login form with GET, which "
                "would put your secret in the URL. UniTrack refuses; "
                "use manual import. Nothing was imported.")
        response = session.request("POST", action, data=data)
        data.clear()
        self._check_challenge(response.body, uni_id, student_id,
                              review_id=review_id)
        if response.status in (401, 403) or _login_form(response.body):
            raise PortalLoginError(
                "portal login failed: the portal returned to the login "
                "page. Check your username/email and portal secret and "
                "try again. Nothing was imported.")
        if response.status >= 400:
            raise PortalLoginError(
                f"the portal returned HTTP {response.status} after "
                "login. Nothing was imported.")
        return response

    @staticmethod
    def _looks_logged_in(body: str) -> bool:
        lowered = (body or "").lower()
        has_data = "<table" in lowered or "data-course" in lowered
        has_logout = "logout" in lowered or "sign out" in lowered
        return has_data and has_logout

    def _check_challenge(self, body: str, uni_id: str, student_id: str,
                         *, review_id: str) -> None:
        access = detect_captcha_otp(body)
        if access.auto_sync_allowed:
            return
        kind = "CAPTCHA" if access.captcha else "OTP / two-factor"
        if not self.registry.is_manual_only(uni_id):
            # Record through the existing registry path so every later
            # student of this university gets the manual route too.
            self.registry.onboard_university(
                uni_id, {"login": body}, actor=student_id, review_id=review_id)
        raise CaptchaOtpError(
            f"this portal asks for {kind} at login. UniTrack never "
            "bypasses that, so auto-sync is off for this university: "
            "log in yourself and use manual import. "
            "Nothing was imported.")

    # -- crawl ---------------------------------------------------------------
    def _crawl(self, session: PortalSession,
               landing: PortalResponse) -> _CrawlResult:
        pages: dict[str, str] = {}
        warnings: list[str] = []
        skipped_cross_origin = 0
        queue: deque[tuple[str, int, Optional[str]]] = deque()
        landing_key = _normalise_url(landing.url)
        queue.append((landing_key, 0, landing.body))
        queued = {landing_key}
        truncated = False
        while queue:
            url, depth, prefetched = queue.popleft()
            if url in pages:
                continue
            if len(pages) >= self.max_pages:
                truncated = True
                break
            if prefetched is not None:
                body = prefetched
            else:
                if self.delay_seconds:
                    self.sleeper(self.delay_seconds)
                response = session.request("GET", url)
                if response.status in (401, 403) or _login_form(response.body):
                    raise PortalLoginError(
                        "the portal session expired or was refused "
                        "while reading your pages. Nothing was "
                        "imported; try again.")
                if response.status in (404, 410):
                    warnings.append(
                        f"a linked page was missing ({_display_path(url)}); "
                        "skipped it.")
                    continue
                if response.status >= 400:
                    raise PortalScraperError(
                        f"the portal returned HTTP {response.status} for "
                        f"{_display_path(url)}; stopped, nothing was "
                        "imported.")
                body = response.body
                # Redirects may have landed elsewhere same-origin.
                url = _normalise_url(response.url)
                if url in pages:
                    continue
            access = detect_captcha_otp(body)
            if not access.auto_sync_allowed:
                kind = "CAPTCHA" if access.captcha else "OTP / two-factor"
                raise CaptchaOtpError(
                    f"the portal asked for {kind} while reading your "
                    "pages. UniTrack stopped and imported nothing; "
                    "log in yourself and use manual import.")
            if len(body.encode("utf-8", errors="ignore")) > MAX_PAGE_BYTES:
                raise PortalScraperError(
                    "a portal page was unexpectedly large; stopped, "
                    "nothing was imported.")
            pages[url] = body
            if depth >= self.max_depth:
                continue
            for href, text in _parse_page(body).links:
                if href.startswith(("#", "mailto:", "tel:", "javascript:")):
                    continue
                absolute = urllib.parse.urljoin(url, href)
                if _origin(absolute) != session.origin:
                    skipped_cross_origin += 1
                    continue
                key = _normalise_url(absolute)
                if key in queued or key in pages:
                    continue
                if not _relevant_link(key, text):
                    continue
                queued.add(key)
                queue.append((key, depth + 1, None))
        if truncated:
            warnings.append(
                f"crawl stopped at the {self.max_pages}-page safety "
                "limit; some portal pages were not read.")
        return _CrawlResult(
            landing_url=landing.url, pages=pages, warnings=warnings,
            skipped_cross_origin=skipped_cross_origin)

    # -- adapter resolution: generate once, reuse, stale -> regenerate -------
    @staticmethod
    def _course_key(value: Optional[str]) -> str:
        value = " ".join((value or "").casefold().split())
        # Keep course matching stable across harmless punctuation and the
        # delivery suffixes Superior's ERP adds to a class name.
        value = re.sub(r"(?:\s*[-_/]\s*(?:lecture|lab))+$", "", value)
        return re.sub(r"[^a-z0-9]+", " ", value).strip()

    def _merge_paired_subjects(self, snapshot: SourceSnapshot, institution: str,
                               user_id: str, warnings: list[str]) -> None:
        """Map a second portal's course IDs to the first portal's canonicals.

        Exact external ID wins, followed by code and then normalised name.
        Ambiguous matches are rejected rather than creating duplicate courses.
        """
        existing = [s for s in self.service.storage.list_subjects(user_id)
                    if s.source == institution]
        if not existing:
            return
        by_external = {s.external_id: s for s in existing if s.external_id}
        by_code: dict[str, list] = {}
        by_name: dict[str, list] = {}
        for row in existing:
            if row.code:
                by_code.setdefault(self._course_key(row.code), []).append(row)
            by_name.setdefault(self._course_key(row.name), []).append(row)
        rename: dict[str, str] = {}
        used: dict[str, str] = {}
        for subject in snapshot.subjects:
            exact = by_external.get(subject.external_id)
            names = by_name.get(self._course_key(subject.name), [])
            codes = by_code.get(self._course_key(subject.code), []) if subject.code else []
            candidates = ([exact] if exact else [])
            if not candidates:
                if names and codes:
                    candidates = [row for row in names if row in codes]
                    if not candidates and len(names) == 1 and len(codes) == 1:
                        raise PortalValidationError(
                            "The same course has conflicting names and codes in the two portals. "
                            "Nothing was imported. Check your course list.")
                else:
                    candidates = names or codes
            if len(candidates) > 1:
                raise PortalValidationError(
                    "A course matches more than one existing course. "
                    "Nothing was imported. Check your course list.")
            if not candidates:
                continue
            match = candidates[0]
            if exact and subject.name != subject.external_id and \
                    self._course_key(subject.name) != self._course_key(match.name):
                raise PortalValidationError(
                    "The same course ID has different names in the two portals. "
                    "Nothing was imported. Check your course list.")
            canonical = match.external_id
            if not canonical:
                continue
            previous = used.get(canonical)
            if previous and previous != subject.external_id:
                raise PortalValidationError(
                    "The same course appears twice across the linked portals. "
                    "Nothing was imported. Check your course list.")
            used[canonical] = subject.external_id
            rename[subject.external_id] = canonical
            subject.external_id = canonical
            subject.name = match.name
            subject.code = match.code or subject.code
            subject.teacher = match.teacher or subject.teacher
            warnings.append(f"Matched {match.name} across the linked portals.")
        for item in snapshot.work_items:
            item.subject_external_id = rename.get(item.subject_external_id,
                                                  item.subject_external_id)
        for record in snapshot.attendance:
            record.subject_external_id = rename.get(record.subject_external_id,
                                                    record.subject_external_id)

    def _resolve_adapter(self, *, student_id: str, uni_id: str,
                         bundle: dict[str, str], has_work: bool,
                         has_attendance: bool, crawl: _CrawlResult,
                         user_id: str, timezone_name: str, review_id: str,
                         paired_institution: Optional[str] = None,
                         portal_identity: Optional[str] = None) -> ScrapeReview:
        warnings = list(crawl.warnings)
        if not portal_identity:
            warnings.append(
                "Student identity could not be verified on this portal. "
                "Check the account before confirming the import.")
        if crawl.skipped_cross_origin:
            warnings.append(
                f"{crawl.skipped_cross_origin} link(s) to other websites "
                "were not followed (same-origin only).")
        campus = PAIRED_PORTALS.get(uni_id)
        pair_institution = paired_institution or (campus.institution if campus else None)
        if not has_work and (not campus or campus.category == "work"):
            warnings.append(
                "no assignments/quizzes table was recognised; check "
                "whether this portal shows tasks somewhere else.")
        if not has_attendance and (not campus or campus.category == "attendance"):
            warnings.append(
                "no attendance table was recognised; check whether "
                "this portal shows attendance somewhere else.")

        active = self.registry.active_adapter(uni_id)
        latest = self.registry.latest(uni_id)
        regenerated = False
        reused = False
        validation: Optional[ValidationReport] = None
        snapshot: Optional[SourceSnapshot] = None
        version: int

        if active is not None and fingerprint(bundle) == active.fingerprint:
            # Same university, same layout: reuse the config generated
            # once, whoever the student is.  No regeneration.
            reused = True
            version = active.version
            validation = validate_config_against_sample(
                active.parser_config, bundle, expected_source=uni_id)
            snapshot = self._snapshot_from(validation, active.parser_config,
                                           bundle)
        elif (latest is not None
              and latest.status == "pending_confirmation"
              and fingerprint(bundle) == latest.fingerprint):
            # A previous student generated this version but has not
            # confirmed yet; reuse it instead of generating again.
            reused = True
            version = latest.version
            validation = validate_config_against_sample(
                latest.parser_config, bundle, expected_source=uni_id)
            snapshot = self._snapshot_from(validation, latest.parser_config,
                                           bundle)
        else:
            reference = active or (
                latest if latest is not None
                and latest.status == "stale" else None)
            if reference is not None:
                # Layout changed under a live (or already stale) adapter.
                # If a category the old config read has become
                # unrecognisable, that is a layout mismatch: mark stale,
                # error, import nothing, keep the old dashboard.
                old = reference.parser_config
                old_had_work = bool(old.work_table or old.card_mode)
                old_had_attendance = bool(
                    old.attendance_table or old.card_mode)
                if active is not None:
                    self.registry.check_layout(
                        uni_id, bundle, actor=student_id, review_id=review_id,
                        expected_institution=pair_institution)
                regenerated = True
                if (old_had_work and not has_work) or (
                        old_had_attendance and not has_attendance):
                    raise PortalLayoutError(
                        "the portal layout changed and part of your "
                        "data (assignments or attendance) can no longer "
                        "be recognised. The adapter is marked stale, "
                        "nothing was imported, and your old dashboard "
                        "is unchanged. This portal needs a fresh "
                        "adapter check before auto-sync can resume.")
            try:
                result = self.registry.onboard_university(
                    uni_id, bundle, actor=student_id, review_id=review_id,
                    generator=self.generator, timezone_name=timezone_name,
                    expected_institution=pair_institution)
            except AdapterLayoutError as exc:
                raise PortalLayoutError(
                    f"portal layout not recognised: {exc}. "
                    "Nothing was imported.") from exc
            if result.status == "manual_only":
                raise CaptchaOtpError(
                    "this portal needs CAPTCHA/OTP, so auto-sync is "
                    "off for this university. Nothing was imported.")
            if result.status != "pending_confirmation" or (
                    result.validation is not None
                    and not result.validation.ok):
                failures = (result.validation.failures
                            if result.validation else [])
                raise PortalValidationError(
                    "the generated parser did not pass the validation "
                    "gate, so nothing was imported. "
                    + ("; ".join(failures) if failures else
                       "Check the extracted numbers manually."))
            version = result.version
            validation = result.validation
            snapshot = validation.snapshot if validation else None
            if snapshot is None:
                record = self.registry.latest(uni_id)
                assert record is not None
                snapshot = self._parse(record.parser_config, bundle)
            warnings.extend(
                w for w in self.registry.latest(uni_id).parser_config.warnings
                if w not in warnings)

        assert snapshot is not None
        if campus:
            # Keep the other portal's category out of the preview and import.
            if campus.category == "attendance":
                snapshot.work_items = []
            else:
                snapshot.attendance = []
            subjects = {row.subject_external_id for row in
                        [*snapshot.work_items, *snapshot.attendance]}
            if not subjects:
                raise PortalLayoutError("The expected records could not be read. "
                                        "Nothing was imported. Use manual entry.")
            snapshot.subjects = [s for s in snapshot.subjects if s.external_id in subjects]
            warnings = [w for w in warnings if not w.endswith("table found in sample")]
        if pair_institution:
            self._merge_paired_subjects(snapshot, pair_institution, user_id, warnings)
        snapshot.source = uni_id
        snapshot.fetched_at = self.clock()
        snapshot.validate()
        if not snapshot.subjects:
            raise PortalLayoutError(
                "no subjects could be recognised on the portal pages; "
                "nothing was imported.")
        if not snapshot.work_items and not snapshot.attendance:
            raise PortalLayoutError(
                "no tasks or attendance could be recognised on the "
                "portal pages; nothing was imported.")
        now = self.clock()
        record = self.registry.latest(uni_id)
        config_tz = (record.parser_config.timezone_name
                     if record is not None
                     and "source" in (record.config or {})
                     else timezone_name)
        return ScrapeReview(
            review_id=review_id,
            uni_id=uni_id, student_id=student_id,
            adapter_version=version, reused_existing=reused,
            regenerated=regenerated,
            landing_path=_display_path(crawl.landing_url),
            pages_crawled=[_display_path(u) for u in crawl.pages],
            snapshot=snapshot, validation=validation, warnings=warnings,
            created_at=now, timezone_name=config_tz, user_id=user_id,
            expires_at=now + self.review_ttl,
            paired_institution=paired_institution, portal_identity=portal_identity)

    def _snapshot_from(self, validation: ValidationReport,
                       config: ParserConfig,
                       bundle: dict[str, str]) -> SourceSnapshot:
        if not validation.ok or validation.snapshot is None:
            raise PortalLayoutError(
                "the saved parser no longer matches the portal pages "
                f"({'; '.join(validation.failures) or 'parse failed'}); "
                "nothing was imported and your old dashboard is "
                "unchanged.")
        return validation.snapshot

    @staticmethod
    def _parse(config: ParserConfig,
               bundle: dict[str, str]) -> SourceSnapshot:
        try:
            return run_parser_config(config, bundle)
        except AdapterLayoutError as exc:
            raise PortalLayoutError(
                f"portal layout mismatch: {exc}. Nothing was imported."
            ) from exc

    def _usable_review(self, review_id: str,
                       student_id: str) -> ScrapeReview:
        review = self._reviews.get(review_id)
        if review is None or review.student_id != student_id:
            raise ReviewError(
                "this review is no longer available (already used, "
                "rejected, or from another student). Run the sync "
                "again; nothing was imported.")
        if review.expires_at is not None and self.clock() >= review.expires_at:
            self._discard(review)
            raise ReviewError(
                "this review expired before confirmation. Run the "
                "sync again; nothing was imported.")
        return review
