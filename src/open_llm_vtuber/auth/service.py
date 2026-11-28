"""SQLite-backed accounts and sessions using only the standard library.

The auth database is separate from the psychological-state database so the
latter's PRAGMA user_version and schema stay untouched.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
from pathlib import Path
import re
import secrets
import sqlite3
import time
from uuid import uuid4

USERNAME_PATTERN = re.compile(r"^[\w\u4e00-\u9fff.-]{2,32}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,128}\.[^@\s]{2,24}$")
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 16384, 8, 1


class AuthError(Exception):
    """Raised with a user-facing message and an HTTP-like status code."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass(frozen=True)
class UserRecord:
    id: str
    username: str
    display_name: str
    created_at: str
    updated_at: str

    def to_public_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "created_at": self.created_at,
        }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(digest_hex)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validate_username(username: str) -> str:
    username = (username or "").strip()
    is_email = len(username) <= 128 and bool(EMAIL_PATTERN.match(username))
    if not (is_email or USERNAME_PATTERN.match(username)):
        raise AuthError(
            "请输入邮箱或 2–32 位用户名（支持中文、字母、数字、下划线、点或短横线）。"
        )
    return username


def validate_password(password: str) -> str:
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise AuthError("密码长度需为 8–128 个字符。")
    return password


def validate_display_name(display_name: str, fallback: str = "") -> str:
    name = (display_name or fallback or "").strip()
    if not 1 <= len(name) <= 32:
        raise AuthError("昵称需为 1–32 个字符。")
    return name


class AuthService:
    def __init__(self, db_path: str, session_ttl_seconds: int = 7 * 24 * 3600):
        self.db_path = Path(db_path)
        self.session_ttl_seconds = session_ttl_seconds
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    disabled INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
                CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);
                """
            )

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _user(row) -> UserRecord:
        return UserRecord(
            id=row["id"],
            username=row["username"],
            display_name=row["display_name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def register(
        self, username: str, password: str, display_name: str | None = None
    ) -> UserRecord:
        username = validate_username(username)
        validate_password(password)
        default_name = username.split("@", 1)[0][:32] if "@" in username else username
        display = validate_display_name(display_name or "", default_name)
        user_id = uuid4().hex
        now = _now_iso()
        password_hash = _hash_password(password)
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO users(id, username, display_name, password_hash, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (user_id, username, display, password_hash, now, now),
                )
        except sqlite3.IntegrityError:
            raise AuthError("这个用户名已被使用，请换一个。", 409) from None
        return UserRecord(user_id, username, display, now, now)

    def authenticate(self, username: str, password: str) -> UserRecord:
        username = (username or "").strip()
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM users WHERE username=?", (username,)
            ).fetchone()
        # Always run one verification so unknown names are not timing-distinguishable.
        stored = row["password_hash"] if row else _hash_password("placeholder-password")
        valid = _verify_password(password or "", stored)
        if not row or not valid or row["disabled"]:
            raise AuthError("用户名或密码不正确。", 401)
        return self._user(row)

    def create_session(self, user_id: str) -> tuple[str, int]:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._connect() as db:
            db.execute("DELETE FROM sessions WHERE expires_at<?", (now,))
            db.execute(
                "INSERT INTO sessions(token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                (_token_hash(token), user_id, now, now + self.session_ttl_seconds),
            )
        return token, self.session_ttl_seconds

    def get_user_by_token(self, token: str | None) -> UserRecord | None:
        if not token:
            return None
        with self._connect() as db:
            row = db.execute(
                "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
                "WHERE s.token_hash=? AND s.expires_at>? AND u.disabled=0",
                (_token_hash(token), time.time()),
            ).fetchone()
        return self._user(row) if row else None

    def revoke_session(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))

    def revoke_all_sessions(self, user_id: str, *, except_token: str | None = None):
        with self._connect() as db:
            if except_token:
                db.execute(
                    "DELETE FROM sessions WHERE user_id=? AND token_hash!=?",
                    (user_id, _token_hash(except_token)),
                )
            else:
                db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))

    def update_display_name(self, user_id: str, display_name: str) -> UserRecord:
        display = validate_display_name(display_name)
        now = _now_iso()
        with self._connect() as db:
            db.execute(
                "UPDATE users SET display_name=?, updated_at=? WHERE id=?",
                (display, now, user_id),
            )
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not row:
            raise AuthError("账号不存在。", 404)
        return self._user(row)

    def verify_user_password(self, user_id: str, password: str) -> bool:
        with self._connect() as db:
            row = db.execute(
                "SELECT password_hash FROM users WHERE id=?", (user_id,)
            ).fetchone()
        return bool(row) and _verify_password(password or "", row["password_hash"])

    def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
        *,
        keep_token: str | None = None,
    ) -> None:
        validate_password(new_password)
        if not self.verify_user_password(user_id, current_password):
            raise AuthError("当前密码不正确。", 401)
        with self._connect() as db:
            db.execute(
                "UPDATE users SET password_hash=?, updated_at=? WHERE id=?",
                (_hash_password(new_password), _now_iso(), user_id),
            )
        self.revoke_all_sessions(user_id, except_token=keep_token)

    def delete_user(self, user_id: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM users WHERE id=?", (user_id,))
