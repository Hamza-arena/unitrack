"""SQLite storage layer (stdlib only).

Schema is created/upgraded by a tiny migrations-lite step: a
``schema_version`` row in ``metadata`` plus idempotent ``CREATE TABLE IF NOT
EXISTS`` statements.  Datetimes are stored as UTC ISO-8601 text.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from .models import (
    AttendanceRecord,
    Subject,
    UserSettings,
    ValidationError,
    WorkItem,
    parse_datetime,
)

SCHEMA_VERSION = 2


_SECRET_VALUE = re.compile(
    r"(?i)(password|passwd|token|secret|cookie|authorization|otp)"
    r"\s*[:=]\s*\S+|bearer\s+\S+")


def _redact_text(text: str) -> str:
    return _SECRET_VALUE.sub("[redacted]", text)[:500]


def _redact(value):
    if isinstance(value, dict):
        return {
            k: ("[redacted]" if any(w in str(k).lower() for w in
                 ("password", "token", "secret", "cookie", "handle", "otp"))
                else _redact(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(v) for v in value]
    if isinstance(value, str):
        return _redact_text(value)
    return value


def _iso(value: Optional[datetime]) -> Optional[str]:
    return None if value is None else value.astimezone(timezone.utc).isoformat()


class Storage:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._atomic_depth = 0
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def atomic(self) -> Iterator[None]:
        """All-or-nothing block via SAVEPOINT (inner commits become no-ops
        for rollback purposes until release)."""
        with self._lock:
            self._conn.execute("SAVEPOINT unitrack_atomic")
            self._atomic_depth += 1
            try:
                yield
            except Exception:
                self._atomic_depth -= 1
                self._conn.execute("ROLLBACK TO unitrack_atomic")
                self._conn.execute("RELEASE unitrack_atomic")
                raise
            else:
                self._atomic_depth -= 1
                self._conn.execute("RELEASE unitrack_atomic")
                self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                if self._atomic_depth == 0:
                    self._conn.commit()
            except Exception:
                if self._atomic_depth == 0:
                    self._conn.rollback()
                raise

    # -- schema -----------------------------------------------------------
    def _migrate(self) -> None:
        with self.transaction() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS subjects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    code TEXT,
                    teacher TEXT,
                    source TEXT NOT NULL DEFAULT 'manual',
                    external_id TEXT,
                    UNIQUE(source, external_id)
                );
                CREATE TABLE IF NOT EXISTS work_items (
                    id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('assignment','quiz')),
                    deadline_utc TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','submitted','missed')),
                    description TEXT,
                    source TEXT NOT NULL DEFAULT 'manual',
                    external_id TEXT,
                    created_at_utc TEXT,
                    updated_at_utc TEXT,
                    UNIQUE(source, external_id)
                );
                CREATE TABLE IF NOT EXISTS attendance (
                    subject_id TEXT PRIMARY KEY REFERENCES subjects(id) ON DELETE CASCADE,
                    total_classes INTEGER NOT NULL CHECK(total_classes >= 0),
                    present_classes INTEGER NOT NULL CHECK(present_classes >= 0),
                    absent_classes INTEGER NOT NULL CHECK(absent_classes >= 0),
                    source TEXT NOT NULL DEFAULT 'manual',
                    external_id TEXT,
                    updated_at_utc TEXT,
                    CHECK(present_classes <= total_classes),
                    CHECK(present_classes + absent_classes <= total_classes)
                );
                CREATE TABLE IF NOT EXISTS settings (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notification_log (
                    dedupe_key TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    fired_at_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sync_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    started_at_utc TEXT NOT NULL,
                    finished_at_utc TEXT,
                    status TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS idx_work_items_deadline
                    ON work_items(deadline_utc);
                CREATE INDEX IF NOT EXISTS idx_work_items_subject
                    ON work_items(subject_id);
                -- Adapter registry (schema v2).  One versioned adapter per
                -- university; students of the same university reuse it.
                -- NOTE: no credential columns anywhere in this schema, by
                -- design.  Passwords/tokens live in platform secure
                -- storage only (see security.py).
                CREATE TABLE IF NOT EXISTS adapter_registry (
                    uni_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN
                        ('draft','pending_confirmation','active','stale',
                         'manual_only','disabled')),
                    fingerprint TEXT,
                    config_json TEXT NOT NULL DEFAULT '{}',
                    origin TEXT NOT NULL DEFAULT 'inferred',
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL,
                    PRIMARY KEY (uni_id, version)
                );
                CREATE TABLE IF NOT EXISTS student_enrollments (
                    student_id TEXT PRIMARY KEY,
                    uni_id TEXT NOT NULL,
                    enrolled_at_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    at_utc TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    event TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}'
                );
                """
            )
            conn.execute(
                "INSERT INTO metadata(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(SCHEMA_VERSION),),
            )

    # -- metadata / last updated -----------------------------------------
    def set_metadata(self, key: str, value: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO metadata(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_metadata(self, key: str) -> Optional[str]:
        row = self._conn.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def touch_last_updated(self, when: datetime, source: Optional[str] = None) -> None:
        self.set_metadata("last_updated_utc", _iso(when) or "")
        if source:
            self.set_metadata(f"last_updated_utc:{source}", _iso(when) or "")

    def last_updated(self, source: Optional[str] = None) -> Optional[datetime]:
        raw = self.get_metadata(f"last_updated_utc:{source}" if source else "last_updated_utc")
        return parse_datetime(raw, "last_updated") if raw else None

    # -- subjects ---------------------------------------------------------
    def upsert_subject(self, subject: Subject) -> Subject:
        existing = None
        if subject.external_id:
            existing = self.find_subject_by_external(subject.source, subject.external_id)
        subject_id = existing.id if existing else subject.id
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO subjects(id, name, code, teacher, source, external_id)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name, code=excluded.code, teacher=excluded.teacher,
                    source=excluded.source, external_id=excluded.external_id
                """,
                (subject_id, subject.name, subject.code, subject.teacher,
                 subject.source, subject.external_id),
            )
        result = self.get_subject(subject_id)
        assert result is not None
        return result

    def get_subject(self, subject_id: str) -> Optional[Subject]:
        row = self._conn.execute("SELECT * FROM subjects WHERE id=?", (subject_id,)).fetchone()
        return self._subject_from_row(row) if row else None

    def find_subject_by_external(self, source: str, external_id: str) -> Optional[Subject]:
        row = self._conn.execute(
            "SELECT * FROM subjects WHERE source=? AND external_id=?", (source, external_id)
        ).fetchone()
        return self._subject_from_row(row) if row else None

    def list_subjects(self) -> list[Subject]:
        rows = self._conn.execute("SELECT * FROM subjects ORDER BY name, id").fetchall()
        return [self._subject_from_row(r) for r in rows]

    def delete_subject(self, subject_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM subjects WHERE id=?", (subject_id,))
        return cur.rowcount > 0

    @staticmethod
    def _subject_from_row(row: sqlite3.Row) -> Subject:
        return Subject(id=row["id"], name=row["name"], code=row["code"],
                       teacher=row["teacher"], source=row["source"],
                       external_id=row["external_id"])

    # -- work items -------------------------------------------------------
    def upsert_work_item(self, item: WorkItem) -> WorkItem:
        if self.get_subject(item.subject_id) is None:
            raise ValidationError(f"unknown subject_id: {item.subject_id}")
        existing = None
        if item.external_id:
            existing = self.find_work_item_by_external(item.source, item.external_id)
        item_id = existing.id if existing else item.id
        created = item.created_at or (existing.created_at if existing else None)
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO work_items(id, subject_id, title, kind, deadline_utc, status,
                    description, source, external_id, created_at_utc, updated_at_utc)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    subject_id=excluded.subject_id, title=excluded.title, kind=excluded.kind,
                    deadline_utc=excluded.deadline_utc, status=excluded.status,
                    description=excluded.description, source=excluded.source,
                    external_id=excluded.external_id,
                    created_at_utc=COALESCE(work_items.created_at_utc, excluded.created_at_utc),
                    updated_at_utc=excluded.updated_at_utc
                """,
                (item_id, item.subject_id, item.title, item.kind.value,  # type: ignore[union-attr]
                 _iso(item.deadline), item.status.value, item.description,  # type: ignore[union-attr,arg-type]
                 item.source, item.external_id, _iso(created), _iso(item.updated_at)),  # type: ignore[arg-type]
            )
        result = self.get_work_item(item_id)
        assert result is not None
        return result

    def get_work_item(self, item_id: str) -> Optional[WorkItem]:
        row = self._conn.execute("SELECT * FROM work_items WHERE id=?", (item_id,)).fetchone()
        return self._item_from_row(row) if row else None

    def find_work_item_by_external(self, source: str, external_id: str) -> Optional[WorkItem]:
        row = self._conn.execute(
            "SELECT * FROM work_items WHERE source=? AND external_id=?", (source, external_id)
        ).fetchone()
        return self._item_from_row(row) if row else None

    def list_work_items(self, subject_id: Optional[str] = None) -> list[WorkItem]:
        if subject_id:
            rows = self._conn.execute(
                "SELECT * FROM work_items WHERE subject_id=? ORDER BY deadline_utc, title, id",
                (subject_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM work_items ORDER BY deadline_utc, title, id"
            ).fetchall()
        return [self._item_from_row(r) for r in rows]

    def delete_work_item(self, item_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM work_items WHERE id=?", (item_id,))
        return cur.rowcount > 0

    @staticmethod
    def _item_from_row(row: sqlite3.Row) -> WorkItem:
        return WorkItem(
            id=row["id"], subject_id=row["subject_id"], title=row["title"],
            kind=row["kind"], deadline=row["deadline_utc"], status=row["status"],
            description=row["description"], source=row["source"],
            external_id=row["external_id"], created_at=row["created_at_utc"],
            updated_at=row["updated_at_utc"],
        )

    # -- attendance -------------------------------------------------------
    def upsert_attendance(self, record: AttendanceRecord) -> AttendanceRecord:
        if self.get_subject(record.subject_id) is None:
            raise ValidationError(f"unknown subject_id: {record.subject_id}")
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO attendance(subject_id, total_classes, present_classes,
                    absent_classes, source, external_id, updated_at_utc)
                VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(subject_id) DO UPDATE SET
                    total_classes=excluded.total_classes,
                    present_classes=excluded.present_classes,
                    absent_classes=excluded.absent_classes,
                    source=excluded.source, external_id=excluded.external_id,
                    updated_at_utc=excluded.updated_at_utc
                """,
                (record.subject_id, record.total_classes, record.present_classes,
                 record.absent_classes, record.source, record.external_id,
                 _iso(record.updated_at)),  # type: ignore[arg-type]
            )
        result = self.get_attendance(record.subject_id)
        assert result is not None
        return result

    def get_attendance(self, subject_id: str) -> Optional[AttendanceRecord]:
        row = self._conn.execute(
            "SELECT * FROM attendance WHERE subject_id=?", (subject_id,)
        ).fetchone()
        return self._attendance_from_row(row) if row else None

    def list_attendance(self) -> list[AttendanceRecord]:
        rows = self._conn.execute(
            "SELECT a.* FROM attendance a JOIN subjects s ON s.id=a.subject_id ORDER BY s.name"
        ).fetchall()
        return [self._attendance_from_row(r) for r in rows]

    @staticmethod
    def _attendance_from_row(row: sqlite3.Row) -> AttendanceRecord:
        return AttendanceRecord(
            subject_id=row["subject_id"], total_classes=row["total_classes"],
            present_classes=row["present_classes"], absent_classes=row["absent_classes"],
            source=row["source"], external_id=row["external_id"],
            updated_at=row["updated_at_utc"],
        )

    # -- settings ---------------------------------------------------------
    def save_settings(self, settings: UserSettings) -> UserSettings:
        payload = {
            "attendance_threshold": settings.attendance_threshold,
            "reminder_offsets_seconds": list(settings.reminder_offsets_seconds),
            "warning_margin_points": settings.warning_margin_points,
            "timezone_name": settings.timezone_name,
            "attendance_warnings_enabled": settings.attendance_warnings_enabled,
            "new_item_alerts_enabled": settings.new_item_alerts_enabled,
        }
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO settings(id, payload_json) VALUES(1, ?) "
                "ON CONFLICT(id) DO UPDATE SET payload_json=excluded.payload_json",
                (json.dumps(payload),),
            )
        return self.load_settings()

    def load_settings(self) -> UserSettings:
        row = self._conn.execute("SELECT payload_json FROM settings WHERE id=1").fetchone()
        if row is None:
            return UserSettings()
        data = json.loads(row["payload_json"])
        data["reminder_offsets_seconds"] = tuple(data.get("reminder_offsets_seconds", ()))
        return UserSettings(**data)

    # -- notification log -------------------------------------------------
    def notification_already_sent(self, dedupe_key: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM notification_log WHERE dedupe_key=?", (dedupe_key,)
        ).fetchone()
        return row is not None

    def sent_notification_keys(self) -> set[str]:
        rows = self._conn.execute("SELECT dedupe_key FROM notification_log").fetchall()
        return {str(r["dedupe_key"]) for r in rows}

    def mark_notification_sent(self, dedupe_key: str, kind: str, title: str,
                               body: str, fired_at: datetime) -> bool:
        """Insert a fired notification; False if it was already recorded."""
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO notification_log"
                "(dedupe_key, kind, title, body, fired_at_utc) VALUES(?,?,?,?,?)",
                (dedupe_key, kind, title, body, _iso(fired_at)),
            )
        return cur.rowcount > 0

    # -- sync runs --------------------------------------------------------
    def record_sync_run(self, source: str, started_at: datetime,
                        finished_at: Optional[datetime], status: str,
                        detail: Optional[dict] = None) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO sync_runs(source, started_at_utc, finished_at_utc, status, detail_json)"
                " VALUES(?,?,?,?,?)",
                (source, _iso(started_at), _iso(finished_at), status,
                 json.dumps(detail or {})),
            )
            return int(cur.lastrowid)

    def list_sync_runs(self, source: Optional[str] = None) -> list[dict]:
        if source:
            rows = self._conn.execute(
                "SELECT * FROM sync_runs WHERE source=? ORDER BY id", (source,)).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM sync_runs ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    # -- adapter registry ---------------------------------------------------
    def save_adapter(self, uni_id: str, version: int, status: str,
                     fingerprint: Optional[str], config: dict, origin: str,
                     now: datetime) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO adapter_registry
                    (uni_id, version, status, fingerprint, config_json, origin,
                     created_at_utc, updated_at_utc)
                VALUES (?,?,?,?,?,?,?,?)
                """,
                (uni_id, version, status, fingerprint, json.dumps(config),
                 origin, _iso(now), _iso(now)),
            )

    def get_adapter_row(self, uni_id: str, version: int) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT * FROM adapter_registry WHERE uni_id=? AND version=?",
            (uni_id, version)).fetchone()
        return dict(row) if row else None

    def list_adapter_rows(self, uni_id: Optional[str] = None) -> list[dict]:
        if uni_id:
            rows = self._conn.execute(
                "SELECT * FROM adapter_registry WHERE uni_id=? ORDER BY version",
                (uni_id,)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM adapter_registry ORDER BY uni_id, version").fetchall()
        return [dict(r) for r in rows]

    def set_adapter_status(self, uni_id: str, version: int, status: str,
                           now: datetime,
                           expected_status: Optional[str] = None) -> bool:
        """Status transition; with expected_status it is compare-and-swap."""
        with self.transaction() as conn:
            if expected_status is None:
                cur = conn.execute(
                    "UPDATE adapter_registry SET status=?, updated_at_utc=? "
                    "WHERE uni_id=? AND version=?",
                    (status, _iso(now), uni_id, version))
            else:
                cur = conn.execute(
                    "UPDATE adapter_registry SET status=?, updated_at_utc=? "
                    "WHERE uni_id=? AND version=? AND status=?",
                    (status, _iso(now), uni_id, version, expected_status))
            return cur.rowcount > 0

    # -- enrollments ---------------------------------------------------------
    def enroll_student(self, student_id: str, uni_id: str, now: datetime) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO student_enrollments(student_id, uni_id, enrolled_at_utc) "
                "VALUES(?,?,?) ON CONFLICT(student_id) DO UPDATE SET "
                "uni_id=excluded.uni_id, enrolled_at_utc=excluded.enrolled_at_utc",
                (student_id, uni_id, _iso(now)))

    def student_uni(self, student_id: str) -> Optional[str]:
        row = self._conn.execute(
            "SELECT uni_id FROM student_enrollments WHERE student_id=?",
            (student_id,)).fetchone()
        return str(row["uni_id"]) if row else None

    # -- audit log -------------------------------------------------------------
    def audit(self, at: datetime, actor: str, event: str,
              detail: Optional[dict] = None) -> int:
        detail = _redact(detail or {})
        actor = _redact_text(str(actor))[:100]
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO audit_log(at_utc, actor, event, detail_json) VALUES(?,?,?,?)",
                (_iso(at), actor, event, json.dumps(detail or {})))
            return int(cur.lastrowid)

    def list_audit(self, event: Optional[str] = None) -> list[dict]:
        if event:
            rows = self._conn.execute(
                "SELECT * FROM audit_log WHERE event=? ORDER BY id", (event,)).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["detail"] = json.loads(item.pop("detail_json") or "{}")
            out.append(item)
        return out

    def table_columns(self) -> dict[str, list[str]]:
        """Schema introspection (used by security tests: no credential columns)."""
        tables = [str(r[0]) for r in self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        return {
            table: [str(r[1]) for r in self._conn.execute(
                f"PRAGMA table_info({table})").fetchall()]
            for table in tables
        }
