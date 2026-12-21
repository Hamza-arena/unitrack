"""Accounts, tokens and admin rules for UniTrack.

Security choices (all stdlib):
- Passwords: PBKDF2-HMAC-SHA256, per-user random salt, 600k iterations.
  Only the hash string is stored.  Verification is constant-time, and an
  unknown email still runs a dummy verify so timing does not reveal
  whether an account exists.  Login errors are generic for the same reason.
- Sessions: opaque random token (``secrets.token_urlsafe``); only its
  SHA-256 hash is stored, so a database leak does not leak usable tokens.
  Tokens expire (30 days), logout revokes, disabling an account or
  changing its password revokes its sessions.  A fresh token is minted on
  every login (no session fixation: a client-supplied token is never
  adopted).
- Brute force: failed logins are counted per email+IP; after the limit
  the pair is refused for a cooling-off window.
- Roles: signup can never create an admin (any role field is ignored).
  Admin actions require an active admin token; an admin cannot disable
  themselves or the last active admin.
- University portal passwords are a different thing entirely and are
  never handled here (see security.py).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from .models import ValidationError
from .repositories import AccountRepository, Session, SessionRepository, User
from .storage import Storage, _iso

PBKDF2_ITERATIONS = 600_000
TOKEN_TTL = timedelta(days=30)
MAX_FAILED_LOGINS = 5
LOCKOUT_WINDOW = timedelta(minutes=15)
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Demo accounts are explicit opt-in only (--demo / tests); a normal run
# never creates them.  The admin must change its password on first login.
DEMO_ADMIN_EMAIL = "admin@unitrack.local"
DEMO_ADMIN_PASSWORD = "ChangeMe123!"
DEMO_STUDENT_EMAIL = "student@unitrack.local"
DEMO_STUDENT_PASSWORD = "Student123!"


class AuthError(ValidationError):
    """Authentication/authorisation failure with an HTTP status hint."""

    def __init__(self, message: str, status: int = 401) -> None:
        super().__init__(message)
        self.status = status


def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex),
            int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate.hex(), digest_hex)


_DUMMY_HASH = hash_password(secrets.token_urlsafe(24), iterations=1_000)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalise_email(email: object) -> str:
    if not isinstance(email, str):
        raise ValidationError("email is required")
    email = email.strip().lower()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise ValidationError("enter a valid email address")
    return email


def validate_password(password: object) -> str:
    if not isinstance(password, str) or not password:
        raise ValidationError("password is required")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationError("password is too long")
    return password


class AuthService:
    def __init__(self, storage: Storage,
                 clock: Callable[[], datetime] | None = None,
                 *, iterations: int | None = None) -> None:
        self.storage = storage
        self.accounts = AccountRepository(storage)
        self.sessions = SessionRepository(storage)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        # Tests may lower the work factor; production default stays 600k.
        self.iterations = iterations or int(
            os.environ.get("UNITRACK_PBKDF2_ITERATIONS", PBKDF2_ITERATIONS))

    def now(self) -> datetime:
        return self.clock().astimezone(timezone.utc)

    def _audit(self, actor: str, event: str, detail: dict | None = None) -> None:
        self.storage.audit(self.now(), actor, event, detail or {})

    # -- accounts -----------------------------------------------------------
    def signup(self, email: object, password: object,
               display_name: object = None) -> User:
        email_norm = normalise_email(email)
        password = validate_password(password)
        name = (display_name.strip()[:80]
                if isinstance(display_name, str) and display_name.strip()
                else email_norm.split("@")[0])
        if self.accounts.by_email_norm(email_norm) is not None:
            raise AuthError("an account with this email already exists", 409)
        user = self.accounts.create(User(
            id=uuid.uuid4().hex, email=email_norm, display_name=name,
            password_hash=hash_password(password, iterations=self.iterations),
            role="user",  # signup can never mint an admin, whatever was sent
        ), email_norm, self.now())
        self._audit(user.id, "auth.signup", {"email": email_norm})
        return user

    def ensure_admin_from_env(self) -> bool:
        """Create the first admin only when the operator supplies both
        UNITRACK_ADMIN_EMAIL and UNITRACK_ADMIN_PASSWORD.  No default
        account or password exists in a normal run."""
        email = os.environ.get("UNITRACK_ADMIN_EMAIL", "").strip()
        password = os.environ.get("UNITRACK_ADMIN_PASSWORD", "")
        if not email and not password:
            return False
        if not email or not password:
            raise ValidationError(
                "set both UNITRACK_ADMIN_EMAIL and "
                "UNITRACK_ADMIN_PASSWORD, or neither")
        email_norm = normalise_email(email)
        validate_password(password)
        if self.accounts.by_email_norm(email_norm) is not None:
            return False
        user = self.accounts.create(User(
            id=uuid.uuid4().hex, email=email_norm,
            display_name="UniTrack Admin",
            password_hash=hash_password(password, iterations=self.iterations),
            role="admin", must_change_password=True,
        ), email_norm, self.now())
        self._audit("system", "auth.admin_bootstrapped",
                    {"email": email_norm})
        return True

    def ensure_demo_accounts(self) -> dict:
        """Explicit demo mode only: seed demo admin + student once."""
        created = {}
        for email, password, name, role, must_change in (
            (DEMO_ADMIN_EMAIL, DEMO_ADMIN_PASSWORD, "UniTrack Admin",
             "admin", True),
            (DEMO_STUDENT_EMAIL, DEMO_STUDENT_PASSWORD, "Hamza", "user", False),
        ):
            existing = self.accounts.by_email_norm(email)
            if existing is None:
                existing = self.accounts.create(User(
                    id=uuid.uuid4().hex, email=email, display_name=name,
                    password_hash=hash_password(
                        password, iterations=self.iterations),
                    role=role, must_change_password=must_change,
                ), email, self.now())
                created[role] = existing.id
                self._audit("system", "auth.demo_account_seeded",
                            {"email": email, "role": role})
            created.setdefault(role + "_id", existing.id)
        return created

    # -- login / sessions -----------------------------------------------------
    def login(self, email: object, password: object,
              ip: str = "local") -> tuple[User, str, datetime]:
        email_norm = normalise_email(email)
        if not isinstance(password, str) or not password:
            raise AuthError("email or password is incorrect")
        ip_hash = hashlib.sha256(ip.encode()).hexdigest()
        now = self.now()
        failures = self.accounts.recent_failures(
            email_norm, ip_hash, now - LOCKOUT_WINDOW)
        if failures >= MAX_FAILED_LOGINS:
            self._audit("anonymous", "auth.login_locked",
                        {"email": email_norm})
            raise AuthError(
                "too many failed attempts; try again in 15 minutes", 429)
        user = self.accounts.by_email_norm(email_norm)
        stored = user.password_hash if user else _DUMMY_HASH
        ok = verify_password(password, stored)
        if user is None or not ok:
            self.accounts.record_attempt(email_norm, ip_hash, False, now)
            self._audit("anonymous", "auth.login_failed",
                        {"email": email_norm})
            raise AuthError("email or password is incorrect")
        if user.status != "active":
            self.accounts.record_attempt(email_norm, ip_hash, False, now)
            self._audit(user.id, "auth.login_disabled", {"email": email_norm})
            raise AuthError("this account has been disabled", 403)
        self.accounts.clear_failures(email_norm, ip_hash)
        self.accounts.record_attempt(email_norm, ip_hash, True, now)
        self.accounts.mark_login(user.id, now)
        token = secrets.token_urlsafe(32)
        expires = now + TOKEN_TTL
        self.sessions.create(Session(
            token_hash=token_hash(token), user_id=user.id,
            created_at=_iso(now) or "", expires_at=_iso(expires) or ""))
        self._audit(user.id, "auth.login", {"email": email_norm})
        return user, token, expires

    def authenticate(self, token: object) -> User:
        if not isinstance(token, str) or not token.strip():
            raise AuthError("login required")
        session = self.sessions.by_token_hash(token_hash(token.strip()))
        now = self.now()
        if session is None or session.revoked_at:
            raise AuthError("session is not valid; log in again")
        if session.expires_at <= (_iso(now) or ""):
            raise AuthError("session expired; log in again")
        user = self.accounts.by_id(session.user_id)
        if user is None or user.status != "active":
            raise AuthError("this account has been disabled", 403)
        self.sessions.touch(session.token_hash, now)
        return user

    def logout(self, token: str) -> None:
        if isinstance(token, str) and token.strip():
            self.sessions.revoke(token_hash(token.strip()), self.now())

    def change_password(self, user: User, current: object,
                        new: object, *, keep_token: str | None = None) -> None:
        new_password = validate_password(new)
        if not isinstance(current, str) or not verify_password(
                current, user.password_hash):
            raise AuthError("current password is incorrect", 403)
        if verify_password(new_password, user.password_hash):
            raise ValidationError("new password must be different")
        self.accounts.set_password_hash(
            user.id, hash_password(new_password, iterations=self.iterations),
            self.now(), must_change=False)
        # Every other session dies with the old password.
        self.sessions.revoke_all_for_user(
            user.id, self.now(),
            except_token_hash=token_hash(keep_token) if keep_token else None)
        self._audit(user.id, "auth.password_changed", {})

    # -- admin ----------------------------------------------------------------
    def require_admin(self, user: User) -> User:
        if user.role != "admin" or user.status != "active":
            raise AuthError("admin access required", 403)
        return user

    def admin_list_users(self, admin: User) -> list[dict]:
        self.require_admin(admin)
        out = []
        for user in self.accounts.list_users():
            row = user.public()
            row["data"] = self.storage.user_data_counts(user.id)
            out.append(row)
        return out

    def admin_search_users(self, admin: User, *, query: str = "",
                           role: str = "", status: str = "",
                           sort: str = "newest", limit: int = 20,
                           offset: int = 0) -> dict:
        """Search/filter/sort accounts for the admin portal (paginated)."""
        self.require_admin(admin)
        query = (query or "").strip()[:100]
        if role not in ("", "user", "admin"):
            raise ValidationError("role must be user or admin")
        if status not in ("", "active", "disabled"):
            raise ValidationError("status must be active or disabled")
        if sort not in ("newest", "email", "name", "data"):
            raise ValidationError("sort must be newest, email, name or data")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        users, total = self.accounts.search_users(
            query=query, role=role, status=status, sort=sort,
            limit=limit, offset=offset)
        return {"users": users, "total": total,
                "limit": limit, "offset": offset}

    def admin_set_status(self, admin: User, target_id: str,
                         status: str) -> User:
        self.require_admin(admin)
        if status not in ("active", "disabled"):
            raise ValidationError("status must be active or disabled")
        target = self.accounts.by_id(target_id)
        if target is None:
            raise AuthError("user not found", 404)
        if status == "disabled":
            if target.id == admin.id:
                raise AuthError("you cannot disable your own account", 403)
            if target.role == "admin" and self.accounts.count_admins() <= 1:
                raise AuthError("cannot disable the last active admin", 403)
        self.accounts.set_status(target.id, status, self.now())
        if status == "disabled":
            self.sessions.revoke_all_for_user(target.id, self.now())
        self._audit(admin.id, f"admin.user_{status}",
                    {"target": target.id, "email": target.email})
        updated = self.accounts.by_id(target.id)
        assert updated is not None
        return updated

    def admin_user_data(self, admin: User, target_id: str) -> dict:
        """Admin visibility: summaries + the user's own lists, read-only."""
        self.require_admin(admin)
        target = self.accounts.by_id(target_id)
        if target is None:
            raise AuthError("user not found", 404)
        subjects = self.storage.list_subjects(target.id)
        items = self.storage.list_work_items(user_id=target.id)
        attendance = self.storage.list_attendance(target.id)
        self._audit(admin.id, "admin.user_data_viewed",
                    {"target": target.id, "email": target.email})
        return {
            "user": target.public(),
            "counts": self.storage.user_data_counts(target.id),
            "subjects": [{"id": s.id, "name": s.name, "code": s.code}
                         for s in subjects],
            "work_items": [{"id": i.id, "title": i.title,
                            "subject_id": i.subject_id,
                            "kind": i.kind.value,  # type: ignore[union-attr]
                            "status": i.status.value,  # type: ignore[union-attr]
                            "deadline_utc": i.deadline.isoformat()}  # type: ignore[union-attr]
                           for i in items],
            "attendance": [{"subject_id": a.subject_id,
                            "total_classes": a.total_classes,
                            "present_classes": a.present_classes}
                           for a in attendance],
        }

    def admin_audit(self, admin: User, limit: int = 100) -> list[dict]:
        self.require_admin(admin)
        return self.storage.list_audit(limit=max(1, min(limit, 500)))
