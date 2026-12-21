"""Database pipeline layer (repository separation).

The pipeline is deliberately boring and layered so frontend or backend
changes never need to touch it:

    frontend  ->  HTTP API (http_api.py)
              ->  services   (service.py student data, auth.py accounts)
              ->  repositories (this file: the only SQL for accounts,
                  sessions and per-user scoping)
              ->  Storage    (storage.py: connection, migrations, and the
                  scoped student-data tables)

Rules that keep the pipeline safe when pieces above it change:
- Every student-data query is scoped by ``user_id`` here / in Storage;
  there is no unscoped "list everything" path for user data.
- Only hashes are stored: ``password_hash`` (PBKDF2) and ``token_hash``
  (SHA-256 of the session token).  Raw passwords/tokens never reach SQL.
- Admin visibility goes through ``AccountRepository`` summaries, never by
  handing the admin another user's session.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from .storage import Storage, _iso


@dataclass(slots=True)
class User:
    id: str
    email: str
    display_name: str
    password_hash: str
    role: str = "user"            # 'user' | 'admin'
    status: str = "active"        # 'active' | 'disabled'
    must_change_password: bool = False
    created_at: Optional[str] = None
    last_login_at: Optional[str] = None

    def public(self) -> dict:
        """What the API may show.  Never includes the password hash."""
        return {
            "id": self.id, "email": self.email,
            "display_name": self.display_name, "role": self.role,
            "status": self.status,
            "must_change_password": self.must_change_password,
            "created_at_utc": self.created_at,
            "last_login_at_utc": self.last_login_at,
        }


@dataclass(slots=True)
class Session:
    token_hash: str
    user_id: str
    created_at: str
    expires_at: str
    revoked_at: Optional[str] = None


def _user(row) -> User:
    return User(
        id=row["id"], email=row["email"], display_name=row["display_name"],
        password_hash=row["password_hash"], role=row["role"],
        status=row["status"],
        must_change_password=bool(row["must_change_password"]),
        created_at=row["created_at_utc"],
        last_login_at=row["last_login_at_utc"])


class AccountRepository:
    """Users + login attempts.  All account SQL lives here."""

    def __init__(self, storage: Storage) -> None:
        self.storage = storage

    def create(self, user: User, email_norm: str, now: datetime) -> User:
        with self.storage.transaction() as conn:
            conn.execute(
                "INSERT INTO users(id, email, email_norm, display_name, "
                "password_hash, role, status, must_change_password, "
                "created_at_utc, updated_at_utc) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (user.id, user.email, email_norm, user.display_name,
                 user.password_hash, user.role, user.status,
                 int(user.must_change_password), _iso(now), _iso(now)))
        created = self.by_id(user.id)
        assert created is not None
        return created

    def by_id(self, user_id: str) -> Optional[User]:
        row = self.storage.read_one(
            "SELECT * FROM users WHERE id=?", (user_id,))
        return _user(row) if row else None

    def by_email_norm(self, email_norm: str) -> Optional[User]:
        row = self.storage.read_one(
            "SELECT * FROM users WHERE email_norm=?", (email_norm,))
        return _user(row) if row else None

    def list_users(self) -> list[User]:
        rows = self.storage.read_all(
            "SELECT * FROM users ORDER BY created_at_utc, email_norm")
        return [_user(r) for r in rows]

    # Sort keys are a fixed whitelist; user input never reaches ORDER BY.
    _SEARCH_SORTS = {
        "newest": "u.created_at_utc DESC, u.email_norm",
        "email": "u.email_norm",
        "name": "LOWER(u.display_name), u.email_norm",
        "data": "data_total DESC, u.email_norm",
    }

    def search_users(self, *, query: str = "", role: str = "",
                     status: str = "", sort: str = "newest",
                     limit: int = 20, offset: int = 0) -> tuple[list[dict], int]:
        """Admin account search: email/name substring, role/status filters.

        Returns (page of public dicts with data counts, total matches).
        The search text is bound as a parameter with LIKE wildcards
        escaped, so ``%``/``_`` in the query match literally.
        """
        where, params = [], []
        if query:
            escaped = (query.lower().replace("\\", "\\\\")
                       .replace("%", "\\%").replace("_", "\\_"))
            where.append("(u.email_norm LIKE ? ESCAPE '\\' "
                         "OR LOWER(u.display_name) LIKE ? ESCAPE '\\')")
            params += [f"%{escaped}%", f"%{escaped}%"]
        if role:
            where.append("u.role=?")
            params.append(role)
        if status:
            where.append("u.status=?")
            params.append(status)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        total = int(self.storage.read_one(
            f"SELECT COUNT(*) FROM users u{clause}", tuple(params))[0])
        order = self._SEARCH_SORTS.get(sort, self._SEARCH_SORTS["newest"])
        rows = self.storage.read_all(
            "SELECT u.*, "
            "(SELECT COUNT(*) FROM subjects s WHERE s.user_id=u.id) "
            "  AS n_subjects, "
            "(SELECT COUNT(*) FROM work_items w WHERE w.user_id=u.id) "
            "  AS n_work_items, "
            "(SELECT COUNT(*) FROM attendance a WHERE a.user_id=u.id) "
            "  AS n_attendance, "
            "((SELECT COUNT(*) FROM subjects s WHERE s.user_id=u.id) + "
            " (SELECT COUNT(*) FROM work_items w WHERE w.user_id=u.id) + "
            " (SELECT COUNT(*) FROM attendance a WHERE a.user_id=u.id)) "
            "  AS data_total "
            f"FROM users u{clause} ORDER BY {order} LIMIT ? OFFSET ?",
            tuple(params) + (limit, offset))
        page = []
        for row in rows:
            entry = _user(row).public()
            entry["data"] = {"subjects": int(row["n_subjects"]),
                             "work_items": int(row["n_work_items"]),
                             "attendance": int(row["n_attendance"])}
            page.append(entry)
        return page, total

    def count_admins(self, *, active_only: bool = True) -> int:
        sql = "SELECT COUNT(*) FROM users WHERE role='admin'"
        if active_only:
            sql += " AND status='active'"
        return int(self.storage.read_one(sql)[0])

    def set_status(self, user_id: str, status: str, now: datetime) -> bool:
        with self.storage.transaction() as conn:
            cur = conn.execute(
                "UPDATE users SET status=?, updated_at_utc=? WHERE id=?",
                (status, _iso(now), user_id))
        return cur.rowcount > 0

    def set_password_hash(self, user_id: str, password_hash: str,
                          now: datetime, *, must_change: bool = False) -> None:
        with self.storage.transaction() as conn:
            conn.execute(
                "UPDATE users SET password_hash=?, must_change_password=?, "
                "updated_at_utc=? WHERE id=?",
                (password_hash, int(must_change), _iso(now), user_id))

    def mark_login(self, user_id: str, now: datetime) -> None:
        with self.storage.transaction() as conn:
            conn.execute(
                "UPDATE users SET last_login_at_utc=? WHERE id=?",
                (_iso(now), user_id))

    # -- brute-force bookkeeping -------------------------------------------
    def record_attempt(self, email_norm: str, ip_hash: str,
                       success: bool, now: datetime) -> None:
        with self.storage.transaction() as conn:
            conn.execute(
                "INSERT INTO login_attempts(email_norm, ip_hash, success, at_utc) "
                "VALUES(?,?,?,?)",
                (email_norm, ip_hash, int(success), _iso(now)))

    def recent_failures(self, email_norm: str, ip_hash: str,
                        since: datetime) -> int:
        row = self.storage.read_one(
            "SELECT COUNT(*) FROM login_attempts WHERE email_norm=? "
            "AND ip_hash=? AND success=0 AND at_utc>=?",
            (email_norm, ip_hash, _iso(since)))
        return int(row[0])

    def clear_failures(self, email_norm: str, ip_hash: str) -> None:
        with self.storage.transaction() as conn:
            conn.execute(
                "DELETE FROM login_attempts WHERE email_norm=? AND ip_hash=? "
                "AND success=0", (email_norm, ip_hash))


class SessionRepository:
    """Opaque session tokens, stored only as SHA-256 hashes."""

    def __init__(self, storage: Storage) -> None:
        self.storage = storage

    def create(self, session: Session) -> None:
        with self.storage.transaction() as conn:
            conn.execute(
                "INSERT INTO sessions(token_hash, user_id, created_at_utc, "
                "expires_at_utc, revoked_at_utc, last_seen_at_utc) "
                "VALUES(?,?,?,?,NULL,?)",
                (session.token_hash, session.user_id, session.created_at,
                 session.expires_at, session.created_at))

    def by_token_hash(self, token_hash: str) -> Optional[Session]:
        row = self.storage.read_one(
            "SELECT * FROM sessions WHERE token_hash=?", (token_hash,))
        if row is None:
            return None
        return Session(token_hash=row["token_hash"], user_id=row["user_id"],
                       created_at=row["created_at_utc"],
                       expires_at=row["expires_at_utc"],
                       revoked_at=row["revoked_at_utc"])

    def touch(self, token_hash: str, now: datetime) -> None:
        with self.storage.transaction() as conn:
            conn.execute(
                "UPDATE sessions SET last_seen_at_utc=? WHERE token_hash=?",
                (_iso(now), token_hash))

    def revoke(self, token_hash: str, now: datetime) -> bool:
        with self.storage.transaction() as conn:
            cur = conn.execute(
                "UPDATE sessions SET revoked_at_utc=? WHERE token_hash=? "
                "AND revoked_at_utc IS NULL", (_iso(now), token_hash))
        return cur.rowcount > 0

    def revoke_all_for_user(self, user_id: str, now: datetime,
                            *, except_token_hash: Optional[str] = None) -> int:
        with self.storage.transaction() as conn:
            if except_token_hash:
                cur = conn.execute(
                    "UPDATE sessions SET revoked_at_utc=? WHERE user_id=? "
                    "AND revoked_at_utc IS NULL AND token_hash<>?",
                    (_iso(now), user_id, except_token_hash))
            else:
                cur = conn.execute(
                    "UPDATE sessions SET revoked_at_utc=? WHERE user_id=? "
                    "AND revoked_at_utc IS NULL", (_iso(now), user_id))
        return cur.rowcount


class StudentDataRepository:
    """Per-user scoped student data (subjects/tasks/attendance/settings).

    Thin, explicit wrapper over Storage so the service layer states the
    owner on every call and a future backend swap only replaces this file.
    """

    def __init__(self, storage: Storage) -> None:
        self.storage = storage

    def subjects(self, user_id: str):
        return self.storage.list_subjects(user_id)

    def work_items(self, user_id: str):
        return self.storage.list_work_items(user_id=user_id)

    def attendance(self, user_id: str):
        return self.storage.list_attendance(user_id)

    def counts(self, user_id: str) -> dict:
        return self.storage.user_data_counts(user_id)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
