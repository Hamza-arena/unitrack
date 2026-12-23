"""User-directed, post-login browser capture. Persist only a safe portal entry point."""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .models import ValidationError
from .fingerprint import normalise_header
from .parser_config import _HEADER_ROLES, _roles_for_header
from .portal_sync import PortalSync

CAPTURE = Path(__file__).with_name("portal_capture.js").read_text(encoding="utf-8")
ROLES = {word: role for role, names in _HEADER_ROLES for word in names}
HEADERS = ("course code", "course name", "id", "title", "quiz title", "type",
           "deadline", "status", "total classes", "present", "absent", "percentage")


def header_aliases(fields):
    """Only user-supplied labels mapping to known academic columns are saved."""
    aliases = {}
    for canonical, value in fields.items():
        label = " ".join(value.lower().split())
        if not label:
            continue
        if (canonical not in HEADERS or len(label) > 60 or not any(c.isalpha() for c in label)
                or re.search(r"password|secret|token|cookie|captcha|session|otp|credential|authorization",
                             label)):
            raise ValidationError("Use academic column headings only.")
        if label in aliases.values():
            raise ValidationError("Assign each custom heading to only one field.")
        aliases[canonical] = label
    return aliases


def portal_origin(url: str) -> str:
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.hostname and not parsed.username
                and not parsed.password and "@" not in parsed.netloc
                and not re.search(r"[\s\\%]", parsed.netloc) and parsed.port in (443, None)):
            return f"https://{parsed.hostname}"
    except ValueError:
        pass
    raise ValidationError("Select your university's HTTPS portal without embedded credentials.")


def university_id(origin):
    return "portal-" + hashlib.sha256(origin.encode()).hexdigest()[:32]


def entry_address(url):
    """Retain only a public home/login route, never a callback or signed URL."""
    origin = portal_origin(url)
    path = urlsplit(url).path
    if re.fullmatch(r"(?:/(?:student|students|portal|lms|erp|login|signin|home|index|auth|sso)){1,5}"
                    r"(?:\.(?:php|html?|aspx?))?/?", path, re.I):
        return origin + path
    return origin + "/"


def academic_path(kind, path):
    """Only follow direct, read-only academic links on the chosen origin."""
    topic = {"work": r"(?:tasks?|assignments?|quizzes|coursework|deadlines)",
             "attendance": "attendance"}.get(kind)
    if not topic or not isinstance(path, str):
        return False
    return bool(re.fullmatch(
        r"(?:/(?:student|students|portal|lms|erp|academic|academics|my|dashboard|reports)){0,5}"
        r"/(?:(?:my|view|student)[_-]?)?" + topic +
        r"(?:[_-]?(?:list|summary|report|records))?(?:\.(?:php|html?|aspx?))?/?", path, re.I))


def discovery_paths(probe):
    # One table per category. An ambiguous menu needs manual selection.
    paths = []
    for kind in ("work", "attendance"):
        if kind in probe["kinds"]:
            continue
        choices = {link["path"] for link in probe["links"]
                   if link["kind"] == kind and academic_path(kind, link["path"])}
        if len(choices) > 1:
            raise ValidationError("Multiple academic pages found. Use manual selection for the right summary.")
        if choices:
            paths.append(choices.pop())
    return paths


def academic_html(tables):
    """Rebuild plain cells without links, scripts, inputs, or arbitrary attributes."""
    output = []
    for table in tables:
        columns = _roles_for_header([normalise_header(cell) for cell in table[0]])
        if "percentage" in columns and "total" in columns:
            for row in table[1:]:
                raw = row[columns["percentage"]].rstrip("%").strip()
                if raw in ("", "-", "N/A"):
                    continue
                total = row[columns["total"]]
                count = row[columns["present" if "present" in columns else "absent"]]
                if not (re.fullmatch(r"\d{1,3}(?:\.\d+)?", raw) and
                        total.isdecimal() and count.isdecimal()):
                    raise ValidationError("Cannot verify the attendance percentage.")
                present = int(count) if "present" in columns else int(total) - int(count)
                expected = 100 * present / int(total) if int(total) else 0
                precision = len(raw.partition(".")[2])
                if float(raw) > 100 or abs(float(raw) - expected) > 0.5 * 10 ** -precision + 1e-8:
                    raise ValidationError("The portal percentage disagrees with its attendance counts.")
        rows = ("<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>"
                for row in table)
        output.append("<table>" + "".join(rows) + "</table>")
    return "".join(output)


class PortalBrowser:
    def __init__(self, context, service, profile, demo=False):
        self.context = context
        self.sync = PortalSync(service, profile)
        self.demo = demo
        self.listed = {}
        self.selected = []
        self.marker = ""
        try:
            self.saved = json.loads(service.storage.get_metadata("portal_options") or "{}")
        except (TypeError, json.JSONDecodeError):
            self.saved = {}
        if not isinstance(self.saved, dict):
            self.saved = {}
        self.portal_origin = self.saved.get("portal_origin", "")
        self.saved_for_origin = self._options_for_origin(self.portal_origin)
        self.aliases = dict(self.saved_for_origin.get("aliases") or self.saved.get("aliases") or {})
        self.approved = False
        self.lock = asyncio.Lock()
        self.login_task = None
        self.entry = self.saved.get("entry", "")
        self.account_page = None

    def _options_for_origin(self, origin):
        """Return safe saved options for one origin, with legacy fallback.

        Older databases contain one top-level record. New records retain those
        keys and add ``portals`` keyed by origin. A top-level marker is only a
        match for its recorded origin; it must never reject a different portal
        account merely because another connector was saved last.
        """
        portals = self.saved.get("portals")
        if isinstance(portals, dict) and origin:
            record = portals.get(origin)
            if isinstance(record, dict):
                return record
        saved_origin = self.saved.get("portal_origin")
        if not saved_origin and self.saved.get("entry"):
            try:
                saved_origin = portal_origin(self.saved["entry"])
            except ValidationError:
                saved_origin = ""
        if not saved_origin or not origin or saved_origin == origin:
            return self.saved
        return {}

    def status(self):
        last = self.sync.service.storage.last_updated()
        adapter = self.sync.registry.active_adapter(self.sync.source) if self.sync.source else None
        links = (self.sync.service.storage.portal_links(self.sync.student, self.sync.source)
                 if self.sync.source else [])
        return {"profile": self.sync.student, "demo": self.demo, "connected": self.approved,
                "headers": HEADERS, "aliases": self.aliases,
                "url": self.entry, "account": self._account_label(),
                "origins": [link["origin"] for link in links],
                "requiresMarker": bool(self.saved_for_origin.get("marker")),
                "canSchedule": self.approved and bool(self.marker),
                "timezone": adapter.parser_config.timezone_name if adapter else "Asia/Karachi",
                "last": last.isoformat() if last else None}

    def _account_label(self):
        return "•••" + self.marker[-3:] if len(self.marker) > 3 else ""

    def _capture_args(self, url):
        return {"roles": ROLES, "expected": url, "marker": self.marker, "aliases": self.aliases}

    async def _probe(self, page, url):
        return await page.evaluate(CAPTURE, {**self._capture_args(url), "probe": True, "marker": ""})

    async def _wait_for_login(self, page, origin):
        # The student handles all authentication. Inspect neither the identity
        # provider nor other tabs, and wait through redirects and SPA updates.
        previous = None
        for _ in range(600):
            if page.is_closed():
                raise ValidationError("The university sign-in window was closed.")
            url = page.url
            if url.startswith(origin + "/"):
                try:
                    info = await self._probe(page, url)
                except Exception:
                    # Navigation can replace the document during evaluation.
                    info = {}
                if info.get("error") and url == page.url:
                    raise ValidationError(info["error"])
                if info.get("kinds") or (info.get("links") and
                                          (info.get("student") or info.get("signedIn"))):
                    if previous == (url, info) and url == page.url:
                        return url, info
                    previous = (url, info)
                else:
                    previous = None
            await asyncio.sleep(0.5)
        raise ValidationError("No academic summary detected. Use manual selection to scan an open page.")

    async def _login(self, args):
        url = "https://campus.example/" if self.demo else (args.get("url") or self.entry).strip()
        origin = portal_origin(url)
        self.portal_origin = origin
        self.saved_for_origin = self._options_for_origin(origin)
        source = university_id(origin)
        if self.sync.source and source != self.sync.source:
            if args.get("add_second") is True:
                self.sync.allow_pairing(
                    source,
                    confirm_same_university=(
                        args.get("confirm_same_university") is True or
                        str(args.get("confirm_same_university", "")).casefold() == "true"))
            elif not self.sync.service.storage.portal_link(self.sync.student, source):
                raise ValidationError(
                    "Choose Add second portal before signing in to another address.")
        if urlsplit(url).query or urlsplit(url).fragment:
            raise ValidationError("Enter the public university URL without a query or fragment.")
        self.approved = False
        self.sync.pending = None
        self.account_page = None
        self.marker = ""
        supplied_aliases = header_aliases(args.get("aliases", {}))
        saved_aliases = self.saved_for_origin.get("aliases")
        self.aliases = supplied_aliases or (dict(saved_aliases) if isinstance(saved_aliases, dict) else {})
        page = await self.context.new_page()
        await page.goto(url, wait_until="commit", timeout=20000)
        landing, info = await self._wait_for_login(page, origin)
        self.entry = entry_address(url)
        self.marker = info["student"] or args.get("marker", "").strip()
        self._check_marker()
        if info["student"]:
            self.account_page = (page, landing)
        self.selected = [(page, landing)] if info["kinds"] else []
        for path in discovery_paths(info):
            address = origin + path
            detail = await self.context.new_page()
            response = await detail.goto(address, wait_until="domcontentloaded", timeout=20000)
            if not response or not response.ok or detail.url != address or response.request.redirected_from:
                raise ValidationError("A portal link redirected. Check the login or select pages manually.")
            self.selected.append((detail, address))
        if not self.selected:
            raise ValidationError("Open a task or attendance page and use manual selection.")
        preview = await self._preview(args)
        if not info.get("student"):
            preview.setdefault("notes", []).append(
                "Student identity could not be verified on this portal. "
                "Check the account before confirming the import.")
        # A matching ID, reviewed structure and complete snapshot are all
        # required for unattended imports on a new session.
        if (info["student"] and self.saved_for_origin.get("marker") and preview["reused"]
                and not preview["missing"]):
            return await self._confirm()
        return {"preview": preview, "account": self._account_label(), "url": self.entry}

    def _check_marker(self):
        if self.marker and not re.fullmatch(r"[\w./-]{3,80}", self.marker):
            raise ValidationError("Use a single visible student ID without spaces.")
        expected = self.saved_for_origin.get("marker")
        if expected and expected != self._marker_digest():
            raise ValidationError("Use the same student ID as this profile or start a new profile.")

    async def _verify_account(self):
        if self.account_page:
            page, url = self.account_page
            if (page.is_closed() or page.url != url or
                    (await self._probe(page, url)).get("student") != self.marker):
                raise ValidationError("Account changed or session expired. Sign in again.")

    def list_tabs(self):
        self.listed = {}
        tabs = []
        for i, page in enumerate(self.context.pages, 1):
            try:
                origin = portal_origin(page.url)
            except ValidationError:
                continue
            key = str(i)
            self.listed[key] = (page, page.url)
            tabs.append({"key": key, "origin": origin})
        return tabs

    async def _read(self, page, url, refresh):
        if page.is_closed() or page.url != url:
            raise ValidationError("A tab closed or moved. List tabs and scan again.")
        if refresh:
            # Issue a GET for the approved page, never replay a form submission.
            response = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            if not response or not response.ok or response.request.redirected_from or page.url != url:
                raise ValidationError("Page changed or login expired. Reopen it and scan again.")
        previous = None
        for _ in range(20):
            if page.url != url:
                raise ValidationError("The portal redirected. Check your login and selected page.")
            data = await page.evaluate(CAPTURE, {**self._capture_args(url),
                                                 "checkedLanding": bool(self.account_page)})
            if data.get("error"):
                raise ValidationError(data["error"])
            if data.get("tables") and data == previous:
                return data
            previous = data
            await asyncio.sleep(0.4)
        found = ", ".join(previous.get("features", []))
        raise ValidationError((f"Detected {found}. " if found else "") +
                              "No stable academic table found. Open the detailed data page.")

    async def _capture(self, refresh=False):
        origins = {portal_origin(url) for _, url in self.selected}
        if len(origins) != 1:
            raise ValidationError("Select pages from one university portal at a time.")
        origin = origins.pop()
        source = university_id(origin)
        if self.sync.source and source != self.sync.source and \
                source not in self.sync._pairing_sources and \
                not self.sync.service.storage.portal_link(self.sync.student, source):
            raise ValidationError("This profile belongs to another portal. Use a different profile.")
        pages, features = {}, set()
        await self._verify_account()
        for i, (page, url) in enumerate(self.selected):
            data = await self._read(page, url, refresh)
            pages[str(i)] = academic_html(data["tables"])
            features.update(data["features"])
        await self._verify_account()
        return source, pages, sorted(features)

    async def _preview(self, args):
        source, pages, features = await self._capture()
        result = self.sync.preview(source, pages, args["timezone"].strip(), args["dateOrder"])
        return {**result, "features": features}

    async def _confirm(self):
        if not self.sync.pending:
            raise ValidationError("Review the data first.")
        _, pages, _ = await self._capture()
        if pages != self.sync.pending[0].pages:
            self.sync.pending = None
            raise ValidationError("Data changed after the preview. Scan again.")
        origin = portal_origin(self.selected[0][1])
        self.portal_origin = origin
        if not self.entry or portal_origin(self.entry) != origin:
            self.entry = origin + "/"
        options = {"aliases": self.aliases, "marker": self._marker_digest(), "entry": self.entry,
                   "portal_origin": origin}
        result = self.sync.confirm(options)
        try:
            self.saved = json.loads(self.sync.service.storage.get_metadata("portal_options") or "{}")
        except (TypeError, json.JSONDecodeError):
            self.saved = options
        if not isinstance(self.saved, dict):
            self.saved = options
        self.saved_for_origin = options
        self.approved = True
        return {**self.status(), "import": result}

    async def action(self, command, args):
        if command == "cancel":
            if self.login_task:
                self.login_task.cancel()
            return {}
        if self.lock.locked():
            raise ValidationError("Another portal operation is running.")
        async with self.lock:
            if command == "status":
                return self.status()
            if command == "login":
                self.login_task = asyncio.create_task(self._login(args))
                try:
                    return await self.login_task
                except asyncio.CancelledError:
                    self.sync.pending = None
                    raise ValidationError("Automatic scan stopped. Select open pages manually.") from None
                finally:
                    self.login_task = None
            if command == "open":
                url = "https://campus.example/" if self.demo else args["url"].strip()
                portal_origin(url)
                if urlsplit(url).query or urlsplit(url).fragment:
                    raise ValidationError("Use the portal home address without a query or fragment.")
                page = await self.context.new_page()
                await page.goto(url, wait_until="commit", timeout=20000)
                return self.status()
            if command == "tabs":
                return {"tabs": self.list_tabs()}
            if command == "preview":
                self.approved = False
                self.sync.pending = None
                keys = args["tabs"]
                if not 1 <= len(keys) <= 4 or len(set(keys)) != len(keys):
                    raise ValidationError("Select one to four portal tabs.")
                self.selected = [self.listed[k] for k in keys]
                self.account_page = None
                origin = portal_origin(self.selected[0][1])
                self.portal_origin = origin
                self.saved_for_origin = self._options_for_origin(origin)
                supplied_aliases = header_aliases(args.get("aliases", {}))
                saved_aliases = self.saved_for_origin.get("aliases")
                self.aliases = supplied_aliases or (dict(saved_aliases)
                                                    if isinstance(saved_aliases, dict) else {})
                self.marker = args.get("marker", "").strip()
                self._check_marker()
                return await self._preview(args)
            if command == "confirm":
                return await self._confirm()
            if command == "sync" and self.approved:
                try:
                    source, pages, _ = await self._capture(refresh=True)
                    result = self.sync.refresh(source, pages)
                    return {**self.status(), "import": result}
                except Exception:
                    self.approved = False
                    raise
            raise ValidationError("Select your portal pages and confirm a preview first.")

    def _marker_digest(self):
        return hashlib.sha256(self.marker.encode()).hexdigest() if self.marker else None
