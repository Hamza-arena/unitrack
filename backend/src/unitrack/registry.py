"""Adapter registry: one versioned adapter per university, reused by all
its students.

Lifecycle: draft -> pending_confirmation -> active -> (layout change) stale
-> regenerate -> pending_confirmation -> active (new version).
CAPTCHA/OTP universities are ``manual_only``.  A stale adapter never
imports; the dashboard keeps showing old data with its old last_updated.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from .fingerprint import fingerprint, layout_changed
from .generation import (
    AdapterGenerator,
    DeterministicGenerator,
    PortalAccessCheck,
    ValidationReport,
    assert_html_size,
    detect_captcha_otp,
    validate_config_against_sample,
)
from .models import ValidationError
from .parser_config import ParserConfig
from .security import assert_no_credentials
from .storage import Storage

Clock = Callable[[], datetime]
_UNI_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")

STATUSES = ("draft", "pending_confirmation", "active", "stale",
            "manual_only", "disabled")


def normalise_uni_id(value: str) -> str:
    uni_id = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
    if not _UNI_ID.match(uni_id):
        raise ValidationError(f"invalid uni_id: {value!r}")
    return uni_id


def portal_key(origin: str) -> str:
    """Stable adapter key. Include scheme and port, never login paths or queries."""
    host = origin.split("://", 1)[1].rsplit(":", 1)[0]
    slug = re.sub(r"[^a-z0-9]+", "-", host).strip("-")[:40]
    return f"portal-{slug}-{hashlib.sha256(origin.encode()).hexdigest()[:16]}"


# Only explicitly paired origins share enrollment. The adapters, login
# sessions, pending reviews and imported source IDs remain independent.
@dataclass(frozen=True, slots=True)
class CampusPortal:
    institution: str
    origin: str
    category: str


PAIRED_PORTALS = {
    portal_key(p.origin): p for p in (
        CampusPortal("superior-university-pk", "https://lms.superior.edu.pk:443", "work"),
        CampusPortal("superior-university-pk", "https://erp.superior.edu.pk:443", "attendance"),
    )
}


def institution_id(source: str) -> str:
    return PAIRED_PORTALS[source].institution if source in PAIRED_PORTALS else source


def institution_sources(uni: str) -> set[str]:
    return {uni} | {key for key, p in PAIRED_PORTALS.items() if p.institution == uni}


@dataclass(slots=True)
class AdapterRecord:
    uni_id: str
    version: int
    status: str
    fingerprint: Optional[str]
    config: dict
    origin: str

    @property
    def parser_config(self) -> ParserConfig:
        return ParserConfig.from_dict(self.config)


@dataclass(slots=True)
class OnboardingResult:
    uni_id: str
    version: int
    status: str            # pending_confirmation | manual_only
    access: PortalAccessCheck
    validation: Optional[ValidationReport]
    reused_existing: bool = False

    def to_dict(self) -> dict:
        return {"uni_id": self.uni_id, "version": self.version,
                "status": self.status, "route": self.access.route,
                "captcha": self.access.captcha, "otp": self.access.otp,
                "reused_existing": self.reused_existing,
                "validation": self.validation.to_dict() if self.validation else None}


class AdapterRegistry:
    def __init__(self, storage: Storage, clock: Clock | None = None) -> None:
        self.storage = storage
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self) -> datetime:
        return self.clock()

    # -- lookup ------------------------------------------------------------
    def _record(self, row: dict) -> AdapterRecord:
        return AdapterRecord(
            uni_id=row["uni_id"], version=int(row["version"]),
            status=row["status"], fingerprint=row["fingerprint"],
            config=json.loads(row["config_json"] or "{}"), origin=row["origin"])

    def list_versions(self, uni_id: str) -> list[AdapterRecord]:
        return [self._record(r) for r in self.storage.list_adapter_rows(
            normalise_uni_id(uni_id))]

    def latest(self, uni_id: str) -> Optional[AdapterRecord]:
        versions = self.list_versions(uni_id)
        return versions[-1] if versions else None

    def active_adapter(self, uni_id: str) -> Optional[AdapterRecord]:
        """The adapter every student of this university reuses, if any."""
        for record in reversed(self.list_versions(uni_id)):
            if record.status == "active":
                return record
        return None

    def is_manual_only(self, uni_id: str) -> bool:
        """Sticky: once CAPTCHA/OTP is seen, auto-sync stays off until a
        student explicitly clears it (clear_manual_only) -- rejecting or
        onboarding around the manual_only version cannot bypass it."""
        latest = self.latest(uni_id)
        return bool(latest and latest.status == "manual_only")

    def _require_enrolled(self, actor: str, uni_id: str, review_id: str | None = None,
                          version: int | None = None,
                          expected_institution: str | None = None) -> None:
        if review_id is not None:
            institution = expected_institution or institution_id(uni_id)
            if (self.student_uni(actor) not in (None, institution)
                    or not self.storage.pending_review(actor, uni_id, review_id,
                                                       self._now(), version)):
                raise ValidationError("Review expired or belongs to a different enrollment.")
            return
        target = expected_institution or uni_id
        if self.storage.student_uni(actor) != target:
            raise ValidationError(
                f"actor {actor!r} is not an enrolled student of {target}; "
                "adapter changes need an enrolled student")

    def clear_manual_only(self, uni_id: str, *, actor: str,
                          reason: str) -> None:
        """Explicitly lift the CAPTCHA/OTP block (e.g. portal changed).

        Requires an enrolled student and a stated reason; audited.  The
        next onboarding still has to pass generation+validation+confirm,
        and sync re-checks CAPTCHA on every fetch.
        """
        uni_id = normalise_uni_id(uni_id)
        self._require_enrolled(actor, uni_id)
        latest = self.latest(uni_id)
        if not latest or latest.status != "manual_only":
            raise ValidationError(f"{uni_id} is not manual_only")
        if not (reason or "").strip():
            raise ValidationError("clearing manual_only needs a reason")
        self.storage.set_adapter_status(
            uni_id, latest.version, "disabled", self._now(),
            expected_status="manual_only")
        self.storage.audit(self._now(), actor, "manual_only_cleared",
                           {"uni_id": uni_id, "version": latest.version,
                            "reason": reason.strip()[:200]})

    # -- enrollment ----------------------------------------------------------
    def enroll(self, student_id: str, uni_id: str, *,
               allow_change: bool = False) -> str:
        uni_id = normalise_uni_id(uni_id)
        existing = self.storage.student_uni(student_id)
        if existing and existing != uni_id and not allow_change:
            raise ValidationError(
                f"student {student_id} already enrolled at {existing}; "
                "changing university needs explicit allow_change")
        self.storage.enroll_student(student_id, uni_id, self._now())
        self.storage.audit(self._now(), student_id, "student_enrolled",
                           {"uni_id": uni_id})
        return uni_id

    def student_uni(self, student_id: str) -> Optional[str]:
        return self.storage.student_uni(student_id)

    # -- onboarding ------------------------------------------------------------
    def onboard_university(
        self,
        uni_id: str,
        html_pages: dict[str, str],
        *,
        actor: str = "system",
        review_id: str | None = None,
        generator: AdapterGenerator | None = None,
        timezone_name: str = "Asia/Karachi",
        expected_attendance: Optional[dict[str, tuple[int, int]]] = None,
        expected_titles: Optional[list[str]] = None,
        expected_subjects: Optional[list[str]] = None,
        expected_institution: str | None = None,
    ) -> OnboardingResult:
        """Generate + validate an adapter for a (possibly new) university.

        Same-university reuse: if an active adapter already exists and the
        sample layout still matches its fingerprint, it is reused as-is --
        no regeneration, no new version.  CAPTCHA/OTP -> manual_only.
        Otherwise a new version is created in pending_confirmation; it
        becomes active only via confirm() after the student checks numbers.
        """
        uni_id = normalise_uni_id(uni_id)
        assert_html_size(html_pages)
        self._require_enrolled(actor, uni_id, review_id,
                               expected_institution=expected_institution)
        generator = generator or DeterministicGenerator()
        access = detect_captcha_otp(html_pages)
        now = self._now()

        if self.is_manual_only(uni_id):
            latest = self.latest(uni_id)
            return OnboardingResult(uni_id, latest.version, "manual_only",
                                    access, None, reused_existing=True)
        if not access.auto_sync_allowed:
            version = (self.latest(uni_id).version + 1) if self.latest(uni_id) else 1
            self.storage.save_adapter(
                uni_id, version, "manual_only", fingerprint(html_pages),
                {"route": "manual", "captcha": access.captcha, "otp": access.otp},
                origin="captcha-otp-skip", now=now)
            self.storage.audit(now, actor, "adapter_manual_only",
                               {"uni_id": uni_id, "version": version,
                                "captcha": access.captcha, "otp": access.otp})
            return OnboardingResult(uni_id, version, "manual_only", access, None)

        existing = self.active_adapter(uni_id)
        if existing is not None and not layout_changed(existing.fingerprint, html_pages):
            self.storage.audit(now, actor, "adapter_reused",
                               {"uni_id": uni_id, "version": existing.version})
            return OnboardingResult(uni_id, existing.version, "active", access,
                                    None, reused_existing=True)

        config = generator.propose_config(
            html_pages, source=uni_id, timezone_name=timezone_name)
        if config.source != uni_id:
            raise ValidationError(
                f"generator returned config for {config.source!r}, "
                f"expected {uni_id!r}; refusing cross-university adapter")
        assert_no_credentials(config.to_dict())
        validation = validate_config_against_sample(
            config, html_pages,
            expected_attendance=expected_attendance,
            expected_titles=expected_titles,
            expected_subjects=expected_subjects, expected_source=uni_id)
        version = (self.latest(uni_id).version + 1) if self.latest(uni_id) else 1
        status = "pending_confirmation" if validation.ok else "draft"
        self.storage.save_adapter(
            uni_id, version, status, fingerprint(html_pages),
            config.to_dict(), origin=generator.name, now=now)
        self.storage.audit(now, actor, "adapter_generated",
                           {"uni_id": uni_id, "version": version, "status": status,
                            "origin": generator.name,
                            "validation_ok": validation.ok,
                            "truth_checked": validation.truth_checked,
                            "failures": validation.failures})
        return OnboardingResult(uni_id, version, status, access, validation)

    def confirm(self, uni_id: str, version: int, *, actor: str,
                review_id: str | None = None,
                acknowledge_extracted: bool = False,
                expected_institution: str | None = None) -> AdapterRecord:
        """Student confirms extracted numbers look right -> activate.

        Any previously active version is disabled (kept for history).
        """
        uni_id = normalise_uni_id(uni_id)
        self._require_enrolled(actor, uni_id, review_id, version,
                               expected_institution=expected_institution)
        row = self.storage.get_adapter_row(uni_id, version)
        if row is None:
            raise ValidationError(f"no adapter {uni_id} v{version}")
        latest = self.latest(uni_id)
        if latest is None or latest.version != version:
            raise ValidationError(
                "only the latest adapter version can be confirmed "
                "(no rollback to an older pending config)")
        if row["status"] != "pending_confirmation":
            raise ValidationError(
                f"adapter {uni_id} v{version} is {row['status']}, "
                "only pending_confirmation can be confirmed")
        # If generation had no expected truth to check against, the
        # confirming student must explicitly acknowledge they inspected
        # the extracted numbers.
        generated = [r for r in self.storage.list_audit("adapter_generated")
                     if r["detail"].get("uni_id") == uni_id
                     and r["detail"].get("version") == version]
        truth_checked = bool(generated and generated[-1]["detail"].get("truth_checked"))
        if not truth_checked and not acknowledge_extracted:
            raise ValidationError(
                "extracted numbers were not checked against expected values; "
                "confirm with acknowledge_extracted=True after inspecting them")
        now = self._now()
        for record in self.list_versions(uni_id):
            if record.status == "active" and record.version != version:
                self.storage.set_adapter_status(uni_id, record.version, "disabled", now)
        if not self.storage.set_adapter_status(
                uni_id, version, "active", now,
                expected_status="pending_confirmation"):
            raise ValidationError("adapter state changed concurrently; retry")
        self.storage.audit(now, actor, "adapter_confirmed",
                           {"uni_id": uni_id, "version": version})
        record = self.active_adapter(uni_id)
        assert record is not None
        return record

    def reject(self, uni_id: str, version: int, *, actor: str,
               review_id: str | None = None,
               expected_institution: str | None = None) -> None:
        uni_id = normalise_uni_id(uni_id)
        self._require_enrolled(actor, uni_id, review_id, version,
                               expected_institution=expected_institution)
        row = self.storage.get_adapter_row(uni_id, version)
        if row is None:
            raise ValidationError(f"no adapter {uni_id} v{version}")
        if row["status"] not in ("draft", "pending_confirmation"):
            raise ValidationError(
                f"cannot reject a {row['status']} adapter; active adapters "
                "serve all students and manual_only needs clear_manual_only")
        self.storage.set_adapter_status(
            uni_id, version, "disabled", self._now(),
            expected_status=row["status"])
        self.storage.audit(self._now(), actor, "adapter_rejected",
                           {"uni_id": uni_id, "version": version})

    # -- layout change ---------------------------------------------------------
    def check_layout(self, uni_id: str, html_pages: dict[str, str],
                     *, actor: str = "sync", review_id: str | None = None,
                     expected_institution: str | None = None) -> bool:
        """True if layout still matches the active adapter.

        On mismatch the active adapter is marked stale (regeneration
        triggered by re-running onboarding); stored student data is not
        touched, so dashboards keep showing it with old last_updated.
        """
        uni_id = normalise_uni_id(uni_id)
        if review_id is not None or actor != "sync":
            self._require_enrolled(actor, uni_id, review_id,
                                   expected_institution=expected_institution)
        active = self.active_adapter(uni_id)
        if active is None:
            return False
        if not layout_changed(active.fingerprint, html_pages):
            return True
        now = self._now()
        self.storage.set_adapter_status(uni_id, active.version, "stale", now)
        self.storage.audit(now, actor, "adapter_stale_layout_changed",
                           {"uni_id": uni_id, "version": active.version,
                            "regeneration_needed": True})
        return False

    def regeneration_needed(self, uni_id: str) -> bool:
        latest = self.latest(uni_id)
        return bool(latest and latest.status == "stale")
