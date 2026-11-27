"""Sign-in for the supervisor and the category managers. Reading the dashboard needs no account.

Each account has its own password: a demo default in config/users.yaml, replaceable from the
environment. They are compared as scrypt hashes held in memory. Sessions are
random tokens held in memory, so a restart signs everyone out (and a changed password takes effect
at once). The audit log of who did what goes to the operator SQLite file.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from satim.config import ConfigError

ROLES = ("supervisor", "manager")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_audit (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    at       TEXT NOT NULL,
    username TEXT NOT NULL,
    role     TEXT NOT NULL,
    action   TEXT NOT NULL,
    detail   TEXT
);
"""


class LoginRefused(Exception):
    """Unknown name or wrong password (deliberately not distinguished)."""


class LockedOut(Exception):
    """Too many failed attempts for this name."""


@dataclass(frozen=True)
class User:
    username: str
    role: str  # one of ROLES
    category: str | None = None  # managers only


def utc_now() -> datetime:
    return datetime.now(UTC)


def _users(cfg: Mapping) -> dict[str, User]:
    users: dict[str, User] = {}
    for row in cfg["users"]:
        user = User(str(row["username"]), str(row["role"]), row.get("category"))
        if user.role not in ROLES:
            raise ConfigError(f"users: unknown role {user.role!r} for {user.username}")
        if (user.role == "manager") != bool(user.category):
            raise ConfigError(f"users: {user.username}: only a manager has a category, and must")
        if user.username in users:
            raise ConfigError(f"users: {user.username} is listed twice")
        users[user.username] = user
    return users


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _passwords(cfg: Mapping, replacements: Mapping[str, str]) -> dict[str, str]:
    """Each username's password: the replacement if given, else its demo default."""
    passwords = {str(r["username"]): str(r.get("demo_password") or "") for r in cfg["users"]}
    unknown = sorted(set(replacements) - set(passwords))
    if unknown:
        raise ConfigError(f"SATIM_PASSWORDS names unknown users: {', '.join(unknown)}")
    passwords.update(replacements)
    empty = sorted(name for name, value in passwords.items() if not value)
    if empty:
        raise ConfigError(f"users: no password for {', '.join(empty)}")
    return passwords


class Accounts:
    def __init__(
        self,
        cfg: Mapping,
        replacements: Mapping[str, str],
        db_path: Path,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._max_failed = int(cfg["max_failed_attempts"])
        self._session = timedelta(hours=float(cfg["session_hours"]))
        self._lockout = timedelta(seconds=float(cfg["lockout_seconds"]))
        if self._max_failed < 1 or self._session <= timedelta() or self._lockout <= timedelta():
            raise ConfigError("users: attempts, session and lockout must be positive")
        self._users = _users(cfg)
        self._salt = secrets.token_bytes(16)
        self._hashes = {
            name: _hash(password, self._salt)
            for name, password in _passwords(cfg, replacements).items()
        }
        self._no_match = secrets.token_bytes(64)  # compared for unknown names
        self._db_path = db_path
        self._now = now
        self._lock = threading.Lock()  # sign-ins are serialised, so guesses cannot race
        self._sessions: dict[str, tuple[User, datetime]] = {}  # token fingerprint -> session
        self._failed: dict[str, int] = {}
        self._locked_until: dict[str, datetime] = {}

    def login(self, username: str, password: str) -> tuple[str, datetime, User]:
        with self._lock:
            now = self._now()
            until = self._locked_until.get(username)
            if until is not None:
                if now < until:
                    raise LockedOut
                del self._locked_until[username]
            user = self._users.get(username)
            # hash even for an unknown name, so both refusals take the same time
            given = _hash(password, self._salt)
            expected = self._hashes.get(username, self._no_match)
            if not hmac.compare_digest(given, expected) or user is None:
                if user is not None:  # unknown names are not tracked (no memory to fill)
                    self._count_failure(username, now)
                raise LoginRefused
            self._failed.pop(username, None)
            self._sessions = {k: v for k, v in self._sessions.items() if v[1] > now}
            token = secrets.token_urlsafe(32)
            expires_at = now + self._session
            self._sessions[_fingerprint(token)] = (user, expires_at)
        self.record(user, "signed_in")
        return token, expires_at, user

    def _count_failure(self, username: str, now: datetime) -> None:
        self._failed[username] = self._failed.get(username, 0) + 1
        if self._failed[username] >= self._max_failed:
            self._locked_until[username] = now + self._lockout
            del self._failed[username]

    def user_for(self, token: str) -> User | None:
        with self._lock:
            session = self._sessions.get(_fingerprint(token))
            if session is None or session[1] <= self._now():
                return None
            return session[0]

    def logout(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(_fingerprint(token), None)

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self._db_path, timeout=5)
        con.executescript(_SCHEMA)
        return con

    def record(self, user: User, action: str, detail: str | None = None) -> None:
        with closing(self._connect()) as con, con:
            con.execute(
                "INSERT INTO admin_audit (at, username, role, action, detail) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    self._now().isoformat(timespec="seconds"),
                    user.username,
                    user.role,
                    action,
                    detail,
                ],
            )

    def audit(self) -> list[dict]:
        keys = ("at", "username", "role", "action", "detail")
        with closing(self._connect()) as con:
            rows = con.execute(f"SELECT {', '.join(keys)} FROM admin_audit ORDER BY id").fetchall()
        return [dict(zip(keys, r, strict=True)) for r in rows]
