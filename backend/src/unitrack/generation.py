"""AI adapter generation pipeline (with deterministic fallback).

Flow for a new university:
1. Student logs in themselves (own account, secure entry for password --
   never chat, never backend DB) and the client captures sample portal
   HTML (assignments page, attendance page).
2. CAPTCHA/OTP check: if the portal demands either, auto-sync is skipped
   for that university and the manual-import route is used instead.
   No bypass exists or will be added.
3. A generator proposes a parser config: deterministic structure
   inference by default, or a pluggable AI generator (interface only --
   no API key is invented or stored here; wiring a real provider needs
   Hamza's approval, see APPROVALS-PENDING.md).
4. Validation gate: the config runs in the sandbox against the sample;
   extracted subjects/items/attendance must match expected visible values
   (supplied from the page / confirmed by the student).
5. The adapter sits in ``pending_confirmation`` until the student confirms
   the extracted numbers look right; only then does it become ``active``
   and reusable by every student of that university.
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field
from typing import Optional, Protocol, runtime_checkable

from .adapters import SourceSnapshot
from .models import ValidationError
from .parser_config import ParserConfig, infer_parser_config, run_parser_config
from .security import assert_no_credentials

# Specific challenge markers only: an assignment titled "Captcha in ML"
# or a footer badge must not block a whole university.
_CAPTCHA_MARKERS = (
    "g-recaptcha", "h-captcha", "hcaptcha", "cf-turnstile", "turnstile",
    "enter the captcha", "enter captcha", "captcha code", "type the captcha",
    "i'm not a robot", "i am not a robot", "verify you are human",
    "are you human", "name=\"captcha", "id=\"captcha", "name='captcha",
)
_OTP_MARKERS = (
    "one-time password", "one time password", "one-time code",
    "one time code", "enter otp", "enter the otp", "otp code",
    "verification code sent", "enter the code sent", "two-factor",
    "two factor", "2fa", "2-step verification", "authenticator code",
)


@dataclass(slots=True)
class PortalAccessCheck:
    captcha: bool = False
    otp: bool = False

    @property
    def auto_sync_allowed(self) -> bool:
        return not (self.captcha or self.otp)

    @property
    def route(self) -> str:
        return "auto" if self.auto_sync_allowed else "manual"


MAX_HTML_BYTES = 2_000_000


def assert_html_size(html_pages: dict[str, str] | str) -> None:
    pages = {"page": html_pages} if isinstance(html_pages, str) else dict(html_pages)
    total = sum(len((h or "").encode()) for h in pages.values())
    if total > MAX_HTML_BYTES:
        raise ValidationError(
            f"portal HTML too large ({total} bytes > {MAX_HTML_BYTES}); refusing")


def detect_captcha_otp(html_pages: dict[str, str] | str) -> PortalAccessCheck:
    pages = {"page": html_pages} if isinstance(html_pages, str) else dict(html_pages)
    raw = "\n".join(str(p) for p in pages.values())
    # Decode entities and strip tags so cap&#116;cha / cap<span>tcha</span>
    # cannot hide a challenge; keep raw too for attribute markers.
    text = (_html.unescape(raw) + "\n" +
            re.sub(r"<[^>]+>", "", _html.unescape(raw))).lower()
    return PortalAccessCheck(
        captcha=any(marker in text for marker in _CAPTCHA_MARKERS),
        otp=any(marker in text for marker in _OTP_MARKERS),
    )


@runtime_checkable
class AdapterGenerator(Protocol):
    """Anything that can propose a parser config from sample HTML.

    A real AI provider implementation would call a model API; that needs
    an API key supplied through secure entry and Hamza's approval.
    """

    name: str

    def propose_config(self, html_pages: dict[str, str], *, source: str,
                       timezone_name: str = "Asia/Karachi") -> ParserConfig: ...


class DeterministicGenerator:
    """Structure inference -- no AI, no key, works offline.  Default."""

    name = "deterministic-inference"

    def propose_config(self, html_pages: dict[str, str], *, source: str,
                       timezone_name: str = "Asia/Karachi") -> ParserConfig:
        return infer_parser_config(html_pages, source=source,
                                   timezone_name=timezone_name)


class MockAIGenerator:
    """Stand-in AI generator for tests: wraps inference, labelled as mock.

    Proves the pipeline shape without inventing an API key or pretending a
    real model ran.
    """

    name = "mock-ai"

    def propose_config(self, html_pages: dict[str, str], *, source: str,
                       timezone_name: str = "Asia/Karachi") -> ParserConfig:
        config = infer_parser_config(html_pages, source=source,
                                     timezone_name=timezone_name)
        config.warnings.append("config proposed by mock AI generator (test only)")
        return config


@dataclass(slots=True)
class ValidationReport:
    ok: bool
    truth_checked: bool = False
    checks: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    snapshot: Optional[SourceSnapshot] = None

    def to_dict(self) -> dict:
        return {"ok": self.ok, "truth_checked": self.truth_checked,
                "checks": self.checks, "failures": self.failures,
                "subjects": len(self.snapshot.subjects) if self.snapshot else 0,
                "work_items": len(self.snapshot.work_items) if self.snapshot else 0,
                "attendance": len(self.snapshot.attendance) if self.snapshot else 0}


def validate_config_against_sample(
    config: ParserConfig,
    html_pages: dict[str, str],
    *,
    expected_attendance: Optional[dict[str, tuple[int, int]]] = None,
    expected_titles: Optional[list[str]] = None,
    expected_subjects: Optional[list[str]] = None,
    expected_deadlines: Optional[dict[str, str]] = None,
    expected_source: Optional[str] = None,
) -> ValidationReport:
    """Validation gate: sandbox-run the config and compare with truth.

    ``expected_attendance`` maps subject external_id -> (total, present)
    as visibly shown on the portal / confirmed by the student.
    """
    report = ValidationReport(ok=True)
    report.truth_checked = any(v is not None for v in (
        expected_attendance, expected_titles, expected_subjects,
        expected_deadlines))
    if expected_source is not None and config.source != expected_source:
        report.ok = False
        report.failures.append(
            f"config source {config.source!r} != university {expected_source!r}")
        return report
    if any("AMBIGUOUS_DATE_FORMAT" in w for w in config.warnings) \
            and expected_deadlines is None:
        report.ok = False
        report.failures.append(
            "ambiguous dd/mm vs mm/dd deadline format; confirm one concrete "
            "deadline (expected_deadlines) before activation")
        return report
    try:
        assert_no_credentials(config.to_dict())
        report.checks.append("config contains no credentials")
    except ValidationError as exc:
        report.ok = False
        report.failures.append(str(exc))
        return report
    try:
        snapshot = run_parser_config(config, html_pages)
    except Exception as exc:  # layout/parse failure must fail the gate
        report.ok = False
        report.failures.append(f"sandbox parse failed: {exc}")
        return report
    report.snapshot = snapshot
    report.checks.append(
        f"sandbox parse ok: {len(snapshot.subjects)} subjects, "
        f"{len(snapshot.work_items)} items, {len(snapshot.attendance)} attendance")

    if expected_subjects is not None:
        got = sorted(s.external_id for s in snapshot.subjects)
        if got == sorted(expected_subjects):
            report.checks.append("subjects match expected")
        else:
            report.ok = False
            report.failures.append(f"subjects {got} != expected {sorted(expected_subjects)}")
    if expected_titles is not None:
        got_titles = sorted(i.title for i in snapshot.work_items)
        if got_titles == sorted(expected_titles):
            report.checks.append("work item titles match expected")
        else:
            report.ok = False
            report.failures.append(f"titles {got_titles} != expected {sorted(expected_titles)}")
    if expected_attendance is not None:
        got_att = {a.subject_external_id: (a.total_classes, a.present_classes)
                   for a in snapshot.attendance}
        if got_att == dict(expected_attendance):
            report.checks.append("attendance numbers match expected")
        else:
            report.ok = False
            report.failures.append(
                f"attendance {got_att} != expected {dict(expected_attendance)}")
    if expected_deadlines is not None:
        got_dl = {i.title: i.deadline.date().isoformat()  # type: ignore[union-attr]
                  for i in snapshot.work_items}
        if got_dl == dict(expected_deadlines):
            report.checks.append("deadlines match expected")
        else:
            report.ok = False
            report.failures.append(
                f"deadlines {got_dl} != expected {dict(expected_deadlines)}")
    # Sanity: attendance percentages must be physically possible.
    for record in snapshot.attendance:
        if record.present_classes > record.total_classes:
            report.ok = False
            report.failures.append(
                f"impossible attendance for {record.subject_external_id}")
    return report
