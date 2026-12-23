"""Local browser onboarding. Only the explicit confirmation commits a preview."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .fingerprint import layout_changed
from .generation import assert_html_size, detect_captcha_otp, validate_config_against_sample
from .models import ValidationError
from .parser_config import ParserConfig, infer_parser_config
from .registry import AdapterRegistry, institution_id, institution_sources
from .service import UniTrackService
from .sync_engine import SyncEngine


@dataclass
class CapturedPages:
    """One immutable-in-use browser capture, scoped to its enrolled source."""
    source: str
    pages: dict[str, str]

    def fetch_pages(self, uni_id, session_handle):
        if uni_id != self.source:
            raise ValidationError("This capture belongs to a different university.")
        return self.pages


@dataclass
class ReviewedRules:
    config: ParserConfig
    name = "browser-inference"

    def propose_config(self, html_pages, *, source, timezone_name):
        return self.config


def _check_pages(pages):
    assert_html_size(pages)
    if not detect_captcha_otp(pages).auto_sync_allowed:
        raise ValidationError("Verification required. Complete it yourself on the portal.")


def _checked_snapshot(config, pages, source):
    report = validate_config_against_sample(config, pages, expected_source=source)
    if not report.ok:
        if any("AMBIGUOUS_DATE_FORMAT" in w for w in config.warnings):
            raise ValidationError("Ambiguous date. Select day first or month first and scan again.")
        raise ValidationError(" ".join(report.failures))
    snap = report.snapshot
    if ((config.attendance_table and not snap.attendance)
            or (config.work_table and not snap.work_items)):
        raise ValidationError("A selected table has no rows. Wait for the page to finish loading.")
    for row in snap.attendance:
        if row.present_classes + row.absent_classes != row.total_classes:
            raise ValidationError("Present and absent counts do not add up to the total.")
    return snap


def _record_ids(snap):
    return ({("task", i.external_id) for i in snap.work_items} |
            {("attendance", a.subject_external_id) for a in snap.attendance})


class PortalSync:
    def __init__(self, service: UniTrackService, student: str):
        self.service = service
        self.registry = AdapterRegistry(service.storage, clock=service.now)
        self.student = student
        self.pending = None
        self.reviewed_ids = None
        self.source = self.registry.student_uni(student)
        self.active_source = self.source
        self._pairing_sources: set[str] = set()
        if service.bound_student not in (None, student):
            raise ValidationError("Use a separate local profile for this student.")

    def preview(self, source, pages, timezone_name="Asia/Karachi", date_order="auto"):
        self.pending = None
        linked = self.source and (
            source in institution_sources(self.source)
            or bool(self.service.storage.portal_link(self.student, source))
            or source in self._pairing_sources)
        if self.source and self.source != source and not linked:
            raise ValidationError("This profile belongs to another portal. Start with a new profile.")
        if self.registry.is_manual_only(source):
            raise ValidationError("This portal requires manual import.")
        _check_pages(pages)
        if date_order not in ("auto", "dmy", "mdy"):
            raise ValidationError("Unknown date order.")
        try:
            tz = ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValidationError("Enter a valid time zone such as Asia/Karachi.") from None

        active = self.registry.active_adapter(source)
        reuse = active and not layout_changed(active.fingerprint, pages)
        if reuse:
            config = active.parser_config
            if config.timezone_name != timezone_name:
                raise ValidationError(f"This adapter uses {config.timezone_name}. Check the time zone.")
            if date_order != "auto" and config.work_table:
                requested = infer_parser_config(pages, source=source, date_order=date_order)
                if requested.work_table.date_format != config.work_table.date_format:
                    raise ValidationError("Date order differs from the saved rules. Check your profile.")
        else:
            config = infer_parser_config(pages, source=source, timezone_name=timezone_name,
                                         date_order=date_order)
        if any(w.startswith("multiple ") for w in config.warnings):
            raise ValidationError("Open one task table and one attendance summary at a time.")
        snap = _checked_snapshot(config, pages, source)
        notes = list(config.warnings)
        if config.work_table:
            for field, note in (
                    ("external_id", "Tasks are matched by course and title. Renamed tasks may appear separately."),
                    ("status", "No status column. Tasks will be imported as pending."),
                    ("kind", "Task type is based on the title header. Check each type.")):
                if field not in config.work_table.columns:
                    notes.append(note)
            if "%H" not in config.work_table.date_format and "%I" not in config.work_table.date_format:
                notes.append("These dates have no time. Deadlines are interpreted as midnight.")
        missing = self._missing(snap)
        if missing:
            notes.append(f"{missing} earlier records are absent from this view and will stay unchanged.")
        self.pending = (CapturedPages(source, dict(pages)), config, _record_ids(snap))
        return {
            "reused": bool(reuse), "missing": missing, "notes": notes, "timezone": timezone_name,
            "subjects": [[s.external_id, s.name] for s in snap.subjects],
            "tasks": [[i.subject_external_id, i.title, i.kind, i.status,
                       i.deadline.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S")]
                      for i in snap.work_items],
            "attendance": [[a.subject_external_id, a.present_classes, a.total_classes]
                           for a in snap.attendance],
        }

    def _missing(self, snap):
        items = {i.external_id for i in snap.work_items}
        attendance = {a.subject_external_id for a in snap.attendance}
        db = self.service.storage
        return (sum(i.external_id not in items for i in db.list_work_items()
                    if i.source == snap.source)
                + sum(s.external_id not in attendance for s in db.list_subjects()
                      if s.source == snap.source and db.get_attendance(s.id)))

    def confirm(self, options=None):
        if not self.pending:
            raise ValidationError("Scan the portal and review its data first.")
        capture, config, reviewed_ids = self.pending
        self.pending = None
        source = capture.source
        with self.service.storage.atomic():
            self.service.bind_student(self.student)
            school = institution_id(source)
            if self.source and self.source != source:
                school = self.source
                if source not in self._pairing_sources and not self.service.storage.portal_link(
                        self.student, source) and source not in institution_sources(self.source):
                    raise ValidationError("Select Add second portal before confirming this link.")
            if not self.source:
                self.registry.enroll(self.student, school)
            result = self.registry.onboard_university(
                source, capture.pages, actor=self.student, generator=ReviewedRules(config),
                timezone_name=config.timezone_name, expected_institution=school)
            if result.status == "pending_confirmation":
                self.registry.confirm(source, result.version, actor=self.student,
                                      acknowledge_extracted=True,
                                      expected_institution=school)
            active = self.registry.active_adapter(source)
            if not active or active.config != config.to_dict():
                raise ValidationError("Portal rules changed. Review another preview.")
            if options is not None:
                # Keep legacy top-level keys while retaining one safe option
                # record per portal origin. A second connector must not replace
                # the first connector's marker or entry after a restart.
                raw = self.service.storage.get_metadata("portal_options") or "{}"
                try:
                    saved = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    saved = {}
                if not isinstance(saved, dict):
                    saved = {}
                forbidden = {"password", "passwords", "token", "tokens", "cookie", "cookies",
                             "session", "secret", "credential", "credentials"}
                saved = {key: value for key, value in saved.items()
                         if str(key).casefold() not in forbidden}
                safe = {key: value for key, value in options.items()
                        if key in {"entry", "marker", "aliases", "portal_origin"}}
                aliases = saved.get("aliases") if isinstance(saved.get("aliases"), dict) else {}
                if isinstance(safe.get("aliases"), dict):
                    aliases = {**aliases, **safe["aliases"]}
                if aliases:
                    safe["aliases"] = aliases
                merged = {**saved, **safe}
                merged["aliases"] = aliases
                origin = safe.get("portal_origin")
                existing_portals = saved.get("portals") if isinstance(saved.get("portals"), dict) else {}
                portals = {
                    str(key): {field: value for field, value in record.items()
                               if field in {"entry", "marker", "aliases", "portal_origin"}}
                    for key, record in existing_portals.items() if isinstance(record, dict)
                }
                if origin:
                    portals[str(origin)] = dict(safe)
                merged["portals"] = portals
                self.service.storage.set_metadata("portal_options", json.dumps(merged))
            settings = self.service.get_settings()
            if settings.timezone_name != config.timezone_name:
                self.service.update_settings(replace(settings, timezone_name=config.timezone_name))
            imported = self._import(capture, school)
            portal_origin = (options or {}).get("portal_origin") if options else None
            if portal_origin:
                self.service.storage.link_portal(
                    self.student, school, source, portal_origin)
        self.source = school
        self.active_source = source
        self.reviewed_ids = reviewed_ids
        return imported

    def refresh(self, source, pages):
        if source != self.active_source or not self.source or self.reviewed_ids is None:
            raise ValidationError("Scan and confirm this portal before refreshing.")
        _check_pages(pages)
        if not self.registry.check_layout(source, pages, actor=self.student,
                                          expected_institution=self.source):
            raise ValidationError("Portal layout changed. Scan and check a new preview.")
        config = self.registry.active_adapter(source).parser_config
        snap = _checked_snapshot(config, pages, source)
        current_ids = _record_ids(snap)
        if self.reviewed_ids - current_ids:
            raise ValidationError("Some earlier records are missing. Check the filters and scan again.")
        result = self._import(CapturedPages(source, pages),
                              self.source if source != self.source else source)
        self.reviewed_ids = current_ids
        return result

    def allow_pairing(self, source: str, *, confirm_same_university: bool = False) -> None:
        """Record the user's explicit choice to add a second address."""
        if not confirm_same_university:
            raise ValidationError(
                "Confirm that both portal addresses belong to the same university first.")
        self._pairing_sources.add(source)

    def _import(self, capture, school=None):
        if school and school != capture.source:
            config = self.registry.active_adapter(capture.source).parser_config
            snap = _checked_snapshot(config, capture.pages, capture.source)
            snap = replace(snap, source=school)
            result = self.service.import_snapshot(snap, now=self.service.now(),
                                                  user_id=self.student)
            self.service.storage.touch_last_updated(
                self.service.now(), source=capture.source, user_id=self.student)
            return result.to_dict()
        engine = SyncEngine(self.service, self.registry, capture, clock=self.service.now)
        outcome = engine.sync_student(self.student, capture.source)
        if outcome.status != "ok":
            raise ValidationError(outcome.detail)
        return outcome.import_result.to_dict()
