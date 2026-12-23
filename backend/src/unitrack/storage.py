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

SCHEMA_VERSION = 4
LEGACY_USER_ID = 'local'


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

    def read_one(self, sql: str, params: tuple = ()):
        """Locked single-row read (safe under concurrent HTTP threads)."""
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def read_all(self, sql: str, params: tuple = ()) -> list:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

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
                if self._atomic_depth == 0:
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
        """Schema v4 adds personal events and the new-item queue to v3.

        Student data tables carry ``user_id`` and composite keys, so the
        same subject/task ids can exist for different users and every query
        is scoped to one owner.  Accounts/sessions live in their own tables
        (only password *hashes* and token *hashes* are stored, never the
        secrets themselves).  Existing v2 rows migrate to the legacy
        ``local`` owner so old databases keep working.
        """
        with self._lock:
            conn = self._conn
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                cols = {r[1] for r in conn.execute("PRAGMA table_info(subjects)")}
                if cols and "user_id" not in cols:
                    conn.executescript("""
                        ALTER TABLE subjects RENAME TO subjects_v2;
                        ALTER TABLE work_items RENAME TO work_items_v2;
                        ALTER TABLE attendance RENAME TO attendance_v2;
                        ALTER TABLE settings RENAME TO settings_v2;
                        ALTER TABLE notification_log RENAME TO notification_log_v2;
                    """)
                conn.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    email_norm TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user'
                        CHECK(role IN ('user','admin')),
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN ('active','disabled')),
                    must_change_password INTEGER NOT NULL DEFAULT 0,
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL,
                    last_login_at_utc TEXT
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at_utc TEXT NOT NULL,
                    expires_at_utc TEXT NOT NULL,
                    revoked_at_utc TEXT,
                    last_seen_at_utc TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
                CREATE TABLE IF NOT EXISTS personal_events (
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    id TEXT NOT NULL, title TEXT NOT NULL,
                    starts_at TEXT NOT NULL, detail TEXT NOT NULL,
                    created_at TEXT NOT NULL, PRIMARY KEY(user_id, id));
                CREATE INDEX IF NOT EXISTS idx_personal_events
                    ON personal_events(user_id, starts_at);
                CREATE TABLE IF NOT EXISTS login_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email_norm TEXT NOT NULL,
                    ip_hash TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    at_utc TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_login_attempts
                    ON login_attempts(email_norm, ip_hash, at_utc);
                CREATE TABLE IF NOT EXISTS subjects (
                    user_id TEXT NOT NULL DEFAULT 'local',
                    id TEXT NOT NULL, name TEXT NOT NULL, code TEXT, teacher TEXT,
                    source TEXT NOT NULL DEFAULT 'manual', external_id TEXT,
                    PRIMARY KEY(user_id, id),
                    UNIQUE(user_id, source, external_id));
                CREATE TABLE IF NOT EXISTS work_items (
                    user_id TEXT NOT NULL DEFAULT 'local',
                    id TEXT NOT NULL, subject_id TEXT NOT NULL, title TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('assignment','quiz')),
                    deadline_utc TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','submitted','missed')),
                    description TEXT, source TEXT NOT NULL DEFAULT 'manual',
                    external_id TEXT, created_at_utc TEXT, updated_at_utc TEXT,
                    PRIMARY KEY(user_id, id),
                    UNIQUE(user_id, source, external_id),
                    FOREIGN KEY(user_id, subject_id)
                        REFERENCES subjects(user_id, id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS attendance (
                    user_id TEXT NOT NULL DEFAULT 'local',
                    subject_id TEXT NOT NULL,
                    total_classes INTEGER NOT NULL CHECK(total_classes >= 0),
                    present_classes INTEGER NOT NULL CHECK(present_classes >= 0),
                    absent_classes INTEGER NOT NULL CHECK(absent_classes >= 0),
                    source TEXT NOT NULL DEFAULT 'manual', external_id TEXT,
                    updated_at_utc TEXT,
                    CHECK(present_classes <= total_classes),
                    CHECK(present_classes + absent_classes <= total_classes),
                    PRIMARY KEY(user_id, subject_id),
                    FOREIGN KEY(user_id, subject_id)
                        REFERENCES subjects(user_id, id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS settings (
                    user_id TEXT PRIMARY KEY, payload_json TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS notification_log (
                    user_id TEXT NOT NULL DEFAULT 'local',
                    dedupe_key TEXT NOT NULL, kind TEXT NOT NULL,
                    title TEXT NOT NULL, body TEXT NOT NULL,
                    fired_at_utc TEXT NOT NULL,
                    PRIMARY KEY(user_id, dedupe_key));
                CREATE TABLE IF NOT EXISTS pending_new_items (
                    user_id TEXT NOT NULL, item_id TEXT NOT NULL,
                    PRIMARY KEY(user_id, item_id),
                    FOREIGN KEY(user_id, item_id)
                        REFERENCES work_items(user_id, id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS sync_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,
                    started_at_utc TEXT NOT NULL, finished_at_utc TEXT,
                    status TEXT NOT NULL, detail_json TEXT NOT NULL DEFAULT '{}');
                CREATE INDEX IF NOT EXISTS idx_work_items_deadline
                    ON work_items(user_id, deadline_utc);
                CREATE TABLE IF NOT EXISTS adapter_registry (
                    uni_id TEXT NOT NULL, version INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN
                        ('draft','pending_confirmation','active','stale',
                         'manual_only','disabled')),
                    fingerprint TEXT, config_json TEXT NOT NULL DEFAULT '{}',
                    origin TEXT NOT NULL DEFAULT 'inferred',
                    created_at_utc TEXT NOT NULL, updated_at_utc TEXT NOT NULL,
                    PRIMARY KEY (uni_id, version));
                CREATE TABLE IF NOT EXISTS student_enrollments (
                    student_id TEXT PRIMARY KEY, uni_id TEXT NOT NULL,
                    enrolled_at_utc TEXT NOT NULL);
                CREATE TEMP TABLE IF NOT EXISTS pending_enrollments (
                    student_id TEXT PRIMARY KEY, uni_id TEXT NOT NULL,
                    review_id TEXT UNIQUE NOT NULL, version INTEGER,
                    expires_at_utc TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS portal_origins (
                    uni_id TEXT PRIMARY KEY, origin TEXT NOT NULL);
                /* Explicit, account-scoped links for an optional second
                   portal.  A hostname is never inferred as a pair: the
                   row is written only when the user confirms the review. */
                CREATE TABLE IF NOT EXISTS portal_links (
                    user_id TEXT NOT NULL, institution TEXT NOT NULL,
                    source TEXT NOT NULL, origin TEXT NOT NULL,
                    PRIMARY KEY (user_id, source),
                    UNIQUE (user_id, origin));
                CREATE TABLE IF NOT EXISTS current_courses (
                    user_id TEXT NOT NULL, source TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    PRIMARY KEY (user_id, source, external_id));
                CREATE TABLE IF NOT EXISTS portal_archives (
                    id INTEGER PRIMARY KEY, user_id TEXT NOT NULL,
                    uni_id TEXT NOT NULL, archived_at_utc TEXT NOT NULL,
                    data_json TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, at_utc TEXT NOT NULL,
                    actor TEXT NOT NULL, event TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}');
                """)
                tables = {r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                if "subjects_v2" in tables:
                    conn.executescript("""
                        INSERT OR IGNORE INTO subjects
                            SELECT 'local', id, name, code, teacher, source,
                                   external_id FROM subjects_v2;
                        INSERT OR IGNORE INTO work_items
                            SELECT 'local', id, subject_id, title, kind,
                                   deadline_utc, status, description, source,
                                   external_id, created_at_utc, updated_at_utc
                            FROM work_items_v2;
                        INSERT OR IGNORE INTO attendance
                            SELECT 'local', subject_id, total_classes,
                                   present_classes, absent_classes, source,
                                   external_id, updated_at_utc FROM attendance_v2;
                        INSERT OR IGNORE INTO settings
                            SELECT 'local', payload_json FROM settings_v2;
                        INSERT OR IGNORE INTO notification_log
                            SELECT 'local', dedupe_key, kind, title, body,
                                   fired_at_utc FROM notification_log_v2;
                        DROP TABLE work_items_v2;
                        DROP TABLE attendance_v2;
                        DROP TABLE subjects_v2;
                        DROP TABLE settings_v2;
                        DROP TABLE notification_log_v2;
                    """)
                conn.execute(
                    "INSERT INTO metadata(key, value) VALUES('schema_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(SCHEMA_VERSION),))
                conn.commit()
            finally:
                conn.execute("PRAGMA foreign_keys = ON")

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

    def touch_last_updated(self, when: datetime, source: Optional[str] = None,
                           user_id: str = LEGACY_USER_ID) -> None:
        self.set_metadata(f"last_updated_utc:{user_id}", _iso(when) or "")
        if user_id == LEGACY_USER_ID:
            self.set_metadata("last_updated_utc", _iso(when) or "")
        if source:
            self.set_metadata(f"last_updated_utc:{user_id}:{source}", _iso(when) or "")

    def last_updated(self, source: Optional[str] = None,
                     user_id: str = LEGACY_USER_ID) -> Optional[datetime]:
        key = (f"last_updated_utc:{user_id}:{source}" if source
               else f"last_updated_utc:{user_id}")
        raw = self.get_metadata(key)
        if raw is None and user_id == LEGACY_USER_ID and not source:
            raw = self.get_metadata("last_updated_utc")
        return parse_datetime(raw, "last_updated") if raw else None

    # -- subjects ---------------------------------------------------------
    def upsert_subject(self, subject: Subject, user_id: str = LEGACY_USER_ID) -> Subject:
        existing = None
        if subject.external_id:
            existing = self.find_subject_by_external(subject.source, subject.external_id, user_id)
        subject_id = existing.id if existing else subject.id
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO subjects(user_id, id, name, code, teacher, source, external_id)
                VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(user_id, id) DO UPDATE SET
                    name=excluded.name, code=excluded.code, teacher=excluded.teacher,
                    source=excluded.source, external_id=excluded.external_id
                """,
                (user_id, subject_id, subject.name, subject.code, subject.teacher,
                 subject.source, subject.external_id),
            )
        result = self.get_subject(subject_id, user_id)
        assert result is not None
        return result

    def get_subject(self, subject_id: str, user_id: str = LEGACY_USER_ID) -> Optional[Subject]:
        row = self._conn.execute(
            "SELECT * FROM subjects WHERE user_id=? AND id=?",
            (user_id, subject_id)).fetchone()
        return self._subject_from_row(row) if row else None

    def find_subject_by_external(self, source: str, external_id: str,
                                 user_id: str = LEGACY_USER_ID) -> Optional[Subject]:
        row = self._conn.execute(
            "SELECT * FROM subjects WHERE user_id=? AND source=? AND external_id=?",
            (user_id, source, external_id)).fetchone()
        return self._subject_from_row(row) if row else None

    def list_subjects(self, user_id: str = LEGACY_USER_ID) -> list[Subject]:
        rows = self._conn.execute(
            "SELECT * FROM subjects WHERE user_id=? ORDER BY name, id",
            (user_id,)).fetchall()
        return [self._subject_from_row(r) for r in rows]

    def delete_subject(self, subject_id: str, user_id: str = LEGACY_USER_ID) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM subjects WHERE user_id=? AND id=?",
                               (user_id, subject_id))
        return cur.rowcount > 0

    @staticmethod
    def _subject_from_row(row: sqlite3.Row) -> Subject:
        return Subject(id=row["id"], name=row["name"], code=row["code"],
                       teacher=row["teacher"], source=row["source"],
                       external_id=row["external_id"])

    # -- work items -------------------------------------------------------
    def upsert_work_item(self, item: WorkItem, user_id: str = LEGACY_USER_ID) -> WorkItem:
        if self.get_subject(item.subject_id, user_id) is None:
            raise ValidationError(f"unknown subject_id: {item.subject_id}")
        existing = None
        if item.external_id:
            existing = self.find_work_item_by_external(item.source, item.external_id, user_id)
        item_id = existing.id if existing else item.id
        created = item.created_at or (existing.created_at if existing else None)
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO work_items(user_id, id, subject_id, title, kind, deadline_utc, status,
                    description, source, external_id, created_at_utc, updated_at_utc)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(user_id, id) DO UPDATE SET
                    subject_id=excluded.subject_id, title=excluded.title, kind=excluded.kind,
                    deadline_utc=excluded.deadline_utc, status=excluded.status,
                    description=excluded.description, source=excluded.source,
                    external_id=excluded.external_id,
                    created_at_utc=COALESCE(work_items.created_at_utc, excluded.created_at_utc),
                    updated_at_utc=excluded.updated_at_utc
                """,
                (user_id, item_id, item.subject_id, item.title, item.kind.value,  # type: ignore[union-attr]
                 _iso(item.deadline), item.status.value, item.description,  # type: ignore[union-attr,arg-type]
                 item.source, item.external_id, _iso(created), _iso(item.updated_at)),  # type: ignore[arg-type]
            )
        result = self.get_work_item(item_id, user_id)
        assert result is not None
        return result

    def get_work_item(self, item_id: str, user_id: str = LEGACY_USER_ID) -> Optional[WorkItem]:
        row = self._conn.execute(
            "SELECT * FROM work_items WHERE user_id=? AND id=?",
            (user_id, item_id)).fetchone()
        return self._item_from_row(row) if row else None

    def find_work_item_by_external(self, source: str, external_id: str,
                                   user_id: str = LEGACY_USER_ID) -> Optional[WorkItem]:
        row = self._conn.execute(
            "SELECT * FROM work_items WHERE user_id=? AND source=? AND external_id=?",
            (user_id, source, external_id)).fetchone()
        return self._item_from_row(row) if row else None

    def list_work_items(self, subject_id: Optional[str] = None,
                        user_id: str = LEGACY_USER_ID) -> list[WorkItem]:
        if subject_id:
            rows = self._conn.execute(
                "SELECT * FROM work_items WHERE user_id=? AND subject_id=? "
                "ORDER BY deadline_utc, title, id", (user_id, subject_id)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM work_items WHERE user_id=? "
                "ORDER BY deadline_utc, title, id", (user_id,)).fetchall()
        return [self._item_from_row(r) for r in rows]

    def delete_work_item(self, item_id: str, user_id: str = LEGACY_USER_ID) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM work_items WHERE user_id=? AND id=?",
                               (user_id, item_id))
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
    def upsert_attendance(self, record: AttendanceRecord, user_id: str = LEGACY_USER_ID) -> AttendanceRecord:
        if self.get_subject(record.subject_id, user_id) is None:
            raise ValidationError(f"unknown subject_id: {record.subject_id}")
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO attendance(user_id, subject_id, total_classes, present_classes,
                    absent_classes, source, external_id, updated_at_utc)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(user_id, subject_id) DO UPDATE SET
                    total_classes=excluded.total_classes,
                    present_classes=excluded.present_classes,
                    absent_classes=excluded.absent_classes,
                    source=excluded.source, external_id=excluded.external_id,
                    updated_at_utc=excluded.updated_at_utc
                """,
                (user_id, record.subject_id, record.total_classes, record.present_classes,
                 record.absent_classes, record.source, record.external_id,
                 _iso(record.updated_at)),  # type: ignore[arg-type]
            )
        result = self.get_attendance(record.subject_id, user_id)
        assert result is not None
        return result

    def get_attendance(self, subject_id: str, user_id: str = LEGACY_USER_ID) -> Optional[AttendanceRecord]:
        row = self._conn.execute(
            "SELECT * FROM attendance WHERE user_id=? AND subject_id=?",
            (user_id, subject_id)).fetchone()
        return self._attendance_from_row(row) if row else None

    def list_attendance(self, user_id: str = LEGACY_USER_ID) -> list[AttendanceRecord]:
        rows = self._conn.execute(
            "SELECT a.* FROM attendance a JOIN subjects s "
            "ON s.user_id=a.user_id AND s.id=a.subject_id "
            "WHERE a.user_id=? ORDER BY s.name", (user_id,)).fetchall()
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
    def save_settings(self, settings: UserSettings, user_id: str = LEGACY_USER_ID) -> UserSettings:
        payload = {
            "attendance_threshold": settings.attendance_threshold,
            "reminder_offsets_seconds": list(settings.reminder_offsets_seconds),
            "warning_margin_points": settings.warning_margin_points,
            "timezone_name": settings.timezone_name,
            "attendance_warnings_enabled": settings.attendance_warnings_enabled,
            "new_item_alerts_enabled": settings.new_item_alerts_enabled,
            "current_courses_only": settings.current_courses_only,
        }
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO settings(user_id, payload_json) VALUES(?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET payload_json=excluded.payload_json",
                (user_id, json.dumps(payload)),
            )
        return self.load_settings(user_id)

    def load_settings(self, user_id: str = LEGACY_USER_ID) -> UserSettings:
        row = self._conn.execute(
            "SELECT payload_json FROM settings WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            return UserSettings()
        data = json.loads(row["payload_json"])
        data["reminder_offsets_seconds"] = tuple(data.get("reminder_offsets_seconds", ()))
        return UserSettings(**data)

    def set_current_courses(self, user_id, source, external_ids):
        with self.transaction() as conn:
            conn.execute("DELETE FROM current_courses WHERE user_id=? AND source=?", (user_id, source))
            conn.executemany(
                "INSERT OR IGNORE INTO current_courses VALUES(?,?,?)",
                [(user_id, source, e) for e in external_ids])

    def current_course_keys(self, user_id):
        return {(r[0], r[1]) for r in self.read_all(
            "SELECT source, external_id FROM current_courses WHERE user_id=?",
            (user_id,))}

    # -- personal calendar ------------------------------------------------
    def list_events(self, uid: str) -> list[dict]:
        return [dict(row) for row in self.read_all(
            "SELECT id,title,starts_at,detail,created_at FROM personal_events "
            "WHERE user_id=? ORDER BY starts_at,id", (uid,))]

    def save_event(self, uid: str, event_id: str, title: str, starts_at: datetime,
                   detail: str, created_at: datetime | None) -> dict | None:
        with self.transaction() as conn:
            if created_at is None:
                changed = conn.execute(
                    "UPDATE personal_events SET title=?,starts_at=?,detail=? WHERE user_id=? AND id=?",
                    (title, _iso(starts_at), detail, uid, event_id))
                if not changed.rowcount:
                    return None
            else:
                conn.execute("INSERT INTO personal_events(user_id,id,title,starts_at,detail,created_at) "
                             "VALUES(?,?,?,?,?,?)",
                             (uid, event_id, title, _iso(starts_at), detail, _iso(created_at)))
            return dict(conn.execute(
                "SELECT id,title,starts_at,detail,created_at FROM personal_events "
                "WHERE user_id=? AND id=?", (uid, event_id)).fetchone())

    def delete_event(self, uid: str, event_id: str) -> bool:
        with self.transaction() as conn:
            return bool(conn.execute("DELETE FROM personal_events WHERE user_id=? AND id=?",
                                     (uid, event_id)).rowcount)

    # -- notification log -------------------------------------------------
    def queue_new_items(self, items: list[WorkItem], user_id: str) -> None:
        with self.transaction() as conn:
            conn.executemany("INSERT OR IGNORE INTO pending_new_items VALUES(?,?)",
                             [(user_id, item.id) for item in items])

    def queued_item_ids(self, user_id: str) -> set[str]:
        return {row["item_id"] for row in self.read_all(
            "SELECT item_id FROM pending_new_items WHERE user_id=?", (user_id,))}

    def dequeue_item(self, item_id: str, user_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM pending_new_items WHERE user_id=? AND item_id=?",
                         (user_id, item_id))

    def notification_already_sent(self, dedupe_key: str,
                                  user_id: str = LEGACY_USER_ID) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM notification_log WHERE user_id=? AND dedupe_key=?",
            (user_id, dedupe_key)).fetchone()
        return row is not None

    def sent_notification_keys(self, user_id: str = LEGACY_USER_ID) -> set[str]:
        rows = self._conn.execute(
            "SELECT dedupe_key FROM notification_log WHERE user_id=?",
            (user_id,)).fetchall()
        return {str(r["dedupe_key"]) for r in rows}

    def mark_notification_sent(self, dedupe_key: str, kind: str, title: str,
                               body: str, fired_at: datetime,
                               user_id: str = LEGACY_USER_ID) -> bool:
        """Insert a fired notification; False if it was already recorded."""
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO notification_log"
                "(user_id, dedupe_key, kind, title, body, fired_at_utc) "
                "VALUES(?,?,?,?,?,?)",
                (user_id, dedupe_key, kind, title, body, _iso(fired_at)),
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
    def begin_review(self, student: str, uni: str, review: str, expires: datetime) -> None:
        # Pending permissions have the same lifetime as the in-memory reviews.
        with self.transaction() as conn:
            conn.execute("INSERT OR REPLACE INTO pending_enrollments "
                         "(student_id,uni_id,review_id,expires_at_utc) VALUES(?,?,?,?)",
                         (student, uni, review, _iso(expires)))

    def bind_review(self, student: str, review: str, version: int, expires: datetime) -> None:
        with self.transaction() as conn:
            if not conn.execute("UPDATE pending_enrollments SET version=?,expires_at_utc=? "
                                "WHERE student_id=? AND review_id=?",
                                (version, _iso(expires), student, review)).rowcount:
                raise ValidationError("Review superseded. Nothing was imported.")

    def pending_review(self, student: str, uni: str, review: str,
                       now: datetime, version: int | None = None) -> bool:
        row = self.read_one("SELECT version FROM pending_enrollments "
                            "WHERE student_id=? AND uni_id=? AND review_id=? AND expires_at_utc>?",
                            (student, uni, review, _iso(now)))
        return row is not None and (version is None or row["version"] == version)

    def discard_review(self, student: str, review: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM pending_enrollments WHERE student_id=? AND review_id=?",
                         (student, review))

    def portal_origin(self, uni: str) -> str | None:
        row = self.read_one("SELECT origin FROM portal_origins WHERE uni_id=?", (uni,))
        return row["origin"] if row else None

    def portal_alias(self, origin: str) -> str | None:
        # v3 IDs may already be referenced by adapter configs, subject
        # IDs, notification keys and import timestamps. Preserve them.
        rows = self.read_all("SELECT uni_id FROM portal_origins WHERE origin=?", (origin,))
        if len(rows) > 1:
            raise ValidationError("Multiple legacy links for this portal need admin review.")
        return rows[0]["uni_id"] if rows else None

    def remember_origin(self, uni: str, origin: str) -> None:
        with self.transaction() as conn:
            conn.execute("INSERT OR IGNORE INTO portal_origins VALUES(?,?)", (uni, origin))
            if self.portal_origin(uni) != origin:
                raise ValidationError("Different portal origin. Nothing was imported.")

    def link_portal(self, user_id: str, institution: str, source: str,
                    origin: str) -> None:
        """Persist an explicitly confirmed portal link for one account.

        This mapping is deliberately user-scoped.  A portal linked by one
        UniTrack account can never alter another account's enrollment.
        """
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT institution, origin FROM portal_links "
                "WHERE user_id=? AND source=?", (user_id, source)).fetchone()
            if existing and (existing["institution"] != institution or
                             existing["origin"] != origin):
                raise ValidationError("This portal link belongs to a different confirmed account.")
            conflict = conn.execute(
                "SELECT institution, source FROM portal_links "
                "WHERE user_id=? AND origin=?", (user_id, origin)).fetchone()
            if conflict and (conflict["institution"] != institution or
                             conflict["source"] != source):
                raise ValidationError("This portal address is already linked to another portal.")
            if not existing:
                count = conn.execute(
                    "SELECT COUNT(*) AS count FROM portal_links "
                    "WHERE user_id=? AND institution=?", (user_id, institution)).fetchone()["count"]
                if count >= 2:
                    raise ValidationError(
                        "UniTrack allows at most two portals for one university account.")
            conn.execute(
                "INSERT OR IGNORE INTO portal_links(user_id,institution,source,origin) "
                "VALUES(?,?,?,?)", (user_id, institution, source, origin))

    def portal_link(self, user_id: str, source: str) -> Optional[dict]:
        row = self.read_one(
            "SELECT user_id,institution,source,origin FROM portal_links "
            "WHERE user_id=? AND source=?", (user_id, source))
        return dict(row) if row else None

    def linked_sources(self, user_id: str, institution: str) -> set[str]:
        rows = self.read_all(
            "SELECT source FROM portal_links WHERE user_id=? AND institution=?",
            (user_id, institution))
        return {str(row["source"]) for row in rows}

    def portal_links(self, user_id: str, institution: str) -> list[dict]:
        """Return the account-scoped portal links in stable display order."""
        rows = self.read_all(
            "SELECT user_id,institution,source,origin FROM portal_links "
            "WHERE user_id=? AND institution=? ORDER BY rowid",
            (user_id, institution))
        return [dict(row) for row in rows]

    @staticmethod
    def _portal_identity_key(user_id: str, institution: str) -> str:
        # Keep arbitrary account/institution text out of metadata keys while
        # retaining one stable identity record per account and institution.
        import hashlib
        digest = hashlib.sha256(f"{user_id}\x00{institution}".encode()).hexdigest()
        return f"portal_identity:{digest}"

    def portal_identity(self, user_id: str, institution: str) -> Optional[str]:
        return self.get_metadata(self._portal_identity_key(user_id, institution))

    def remember_portal_identity(self, user_id: str, institution: str,
                                identity: str) -> None:
        identity = str(identity).strip()
        if not identity:
            return
        key = self._portal_identity_key(user_id, institution)
        existing = self.get_metadata(key)
        if existing and existing.casefold() != identity.casefold():
            raise ValidationError(
                "The LMS and ERP student IDs do not match. Nothing was imported. "
                "Check the second portal.")
        if not existing:
            self.set_metadata(key, identity)

    def has_portal_data(self, student: str, uni: str) -> bool:
        # Includes successful imports predating two-phase enrollment.
        return self.last_updated(uni, student) is not None or bool(self.read_one(
            "SELECT 1 FROM subjects WHERE user_id=? AND source=? LIMIT 1", (student, uni)))

    def reset_enrollment(self, student: str, uni: str, sources: set[str], now: datetime) -> None:
        """Archive this portal's rows before unlinking. Preserve other sources."""
        with self.atomic(), self.transaction() as conn:
            for source in sources:
                conn.execute("DELETE FROM current_courses WHERE user_id=? AND source=?",
                             (student, source))
                if not self.has_portal_data(student, source):
                    continue
                rows = {}
                for table in ("subjects", "work_items", "attendance"):
                    rows[table] = [dict(r) for r in conn.execute(
                        f"SELECT * FROM {table} WHERE user_id=? AND source=?", (student, source))]
                conn.execute("INSERT INTO portal_archives(user_id,uni_id,archived_at_utc,data_json) "
                             "VALUES(?,?,?,?)", (student, source, _iso(now), json.dumps(rows)))
                conn.execute("DELETE FROM subjects WHERE user_id=? AND source=?", (student, source))
                conn.execute("DELETE FROM metadata WHERE key=?",
                             (f"last_updated_utc:{student}:{source}",))
                self.touch_last_updated(now, user_id=student)
            conn.execute("DELETE FROM student_enrollments WHERE student_id=? AND uni_id=?",
                         (student, uni))
            conn.execute("DELETE FROM portal_links WHERE user_id=? AND institution=?",
                         (student, uni))
            conn.execute("DELETE FROM metadata WHERE key=?",
                         (self._portal_identity_key(student, uni),))
            conn.execute("DELETE FROM pending_enrollments WHERE student_id=?", (student,))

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

    def list_audit(self, event: Optional[str] = None, limit: int = 200) -> list[dict]:
        if event:
            rows = self._conn.execute(
                "SELECT * FROM audit_log WHERE event=? ORDER BY id DESC LIMIT ?",
                (event, int(limit))).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
                (int(limit),)).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["detail"] = json.loads(item.pop("detail_json") or "{}")
            out.append(item)
        return out

    def user_data_counts(self, user_id: str) -> dict:
        q = lambda sql: int(self._conn.execute(sql, (user_id,)).fetchone()[0])
        return {
            "subjects": q("SELECT COUNT(*) FROM subjects WHERE user_id=?"),
            "work_items": q("SELECT COUNT(*) FROM work_items WHERE user_id=?"),
            "attendance": q("SELECT COUNT(*) FROM attendance WHERE user_id=?"),
        }

    def table_columns(self) -> dict[str, list[str]]:
        """Schema introspection (used by security tests: no credential columns)."""
        tables = [str(r[0]) for r in self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        return {
            table: [str(r[1]) for r in self._conn.execute(
                f"PRAGMA table_info({table})").fetchall()]
            for table in tables
        }
