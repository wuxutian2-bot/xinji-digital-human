"""SQLite-backed accounts and sessions using only the standard library.

The auth database is separate from the psychological-state database so the
latter's PRAGMA user_version and schema stay untouched.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from pathlib import Path
import re
import secrets
import sqlite3
import time
from uuid import uuid4

EMAIL_LOCAL_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9])?$")
EMAIL_DOMAIN_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
COMMON_EMAIL_DOMAINS = frozenset(
    {
        # 国内主流邮箱
        "qq.com",
        "foxmail.com",
        "vip.qq.com",
        "163.com",
        "126.com",
        "yeah.net",
        "188.com",
        "vip.163.com",
        "vip.126.com",
        "sina.com",
        "sina.cn",
        "vip.sina.com",
        "sohu.com",
        "139.com",
        "189.cn",
        "wo.cn",
        "aliyun.com",
        "tom.com",
        "21cn.com",
        "88.com",
        "163.net",
        # 国际主流邮箱（含 Google、微软、Apple 等）
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "outlook.cn",
        "hotmail.com",
        "hotmail.cn",
        "live.com",
        "live.cn",
        "msn.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "yahoo.com",
        "yahoo.com.cn",
        "yahoo.cn",
        "ymail.com",
        "proton.me",
        "protonmail.com",
        "pm.me",
        "yandex.com",
        "yandex.ru",
        "zoho.com",
        "zohomail.cn",
        "fastmail.com",
        "gmx.com",
        "aol.com",
    }
)
ALLOWED_EMAIL_SUFFIXES = (".edu.cn", ".edu", ".ac.cn")
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 16384, 8, 1
_ROLES = {"user", "admin"}
_REGISTRATION_MODES = {"open", "invite_only", "closed"}
# A disabled account awaiting cleanup cannot be re-enabled during deletion.
_DELETING = 2
_ACTIVE_INVITE = (
    "disabled=0 AND used_count<max_uses AND (expires_at IS NULL OR expires_at>?)"
)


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
    role: str = "user"

    def to_public_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "created_at": self.created_at,
            "role": self.role,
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


def _is_supported_email_domain(domain: str) -> bool:
    if domain in COMMON_EMAIL_DOMAINS:
        return True
    labels = domain.split(".")
    if len(labels) < 2 or not all(
        EMAIL_DOMAIN_LABEL_PATTERN.match(label) for label in labels
    ):
        return False
    return any(
        domain.endswith(suffix) and bool(domain[: -len(suffix)])
        for suffix in ALLOWED_EMAIL_SUFFIXES
    )


def validate_username(username: str) -> str:
    username = (username or "").strip()
    if "@" not in username:
        raise AuthError(
            "请使用常见邮箱地址注册（如 @qq.com、@163.com、@gmail.com、@outlook.com 等）。"
        )
    local, _, domain_raw = username.partition("@")
    if (
        len(username) > 128
        or "@" in domain_raw
        or not EMAIL_LOCAL_PATTERN.match(local)
        or ".." in local
    ):
        raise AuthError("邮箱格式不正确，请检查 @ 前后的字符（如 name@qq.com）。")
    if not _is_supported_email_domain(domain_raw.lower()):
        raise AuthError(
            "暂不支持该邮箱后缀，请使用常见邮箱（如 @qq.com、@163.com、@126.com、@gmail.com、@outlook.com、@hotmail.com、@icloud.com 或高校 .edu.cn 邮箱）。"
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
                CREATE TABLE IF NOT EXISTS site_settings (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS invite_codes (
                    code TEXT PRIMARY KEY,
                    note TEXT NOT NULL DEFAULT '',
                    max_uses INTEGER NOT NULL DEFAULT 1,
                    used_count INTEGER NOT NULL DEFAULT 0,
                    expires_at TEXT,
                    disabled INTEGER NOT NULL DEFAULT 0,
                    created_by TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            db.execute("BEGIN IMMEDIATE")
            columns = db.execute("PRAGMA table_info(users)").fetchall()
            if "role" not in {column["name"] for column in columns}:
                db.execute(
                    "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'"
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
            role=row["role"],
        )

    def register(
        self,
        username: str,
        password: str,
        display_name: str | None = None,
        invite_code: str | None = None,
    ) -> UserRecord:
        return self._create_user(
            username, password, display_name, "user", invite_code, public=True
        )

    def admin_create_user(
        self,
        username: str,
        password: str,
        display_name: str | None = None,
        role: str = "user",
    ) -> UserRecord:
        return self._create_user(username, password, display_name, role)

    def _create_user(
        self, username, password, display_name, role, invite_code=None, *, public=False
    ):
        if role not in _ROLES:
            raise AuthError("角色必须为 user 或 admin。")
        username = validate_username(username)
        validate_password(password)
        default_name = username.split("@", 1)[0][:32] if "@" in username else username
        display = validate_display_name(display_name or "", default_name)
        user_id = uuid4().hex
        password_hash = _hash_password(password)
        try:
            with self._connect() as db:
                db.execute("BEGIN IMMEDIATE")
                now = _now_iso()
                if public:
                    mode = self._registration_mode(db)
                    if mode == "closed":
                        raise AuthError("当前暂停公开注册，请联系管理员开户。", 403)
                    if mode == "invite_only":
                        code = (invite_code or "").strip()
                        if not code:
                            raise AuthError("请输入邀请码。", 403)
                        used = db.execute(
                            "UPDATE invite_codes SET used_count=used_count+1 "
                            f"WHERE code=? AND {_ACTIVE_INVITE}",
                            (code, now),
                        )
                        if not used.rowcount:
                            raise AuthError("邀请码无效、已停用、已过期或已用完。", 403)
                db.execute(
                    "INSERT INTO users(id, username, display_name, password_hash, created_at, updated_at, role) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (user_id, username, display, password_hash, now, now, role),
                )
        except sqlite3.IntegrityError:
            raise AuthError("这个邮箱已被注册，请直接登录或换一个邮箱。", 409) from None
        return UserRecord(user_id, username, display, now, now, role)

    def _authenticated_row(self, username: str, password: str) -> sqlite3.Row:
        username = (username or "").strip()
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM users WHERE username=?", (username,)
            ).fetchone()
        # Always run one verification so unknown names are not timing-distinguishable.
        stored = row["password_hash"] if row else _hash_password("placeholder-password")
        valid = _verify_password(password or "", stored)
        if not row or not valid or row["disabled"]:
            raise AuthError("邮箱或密码不正确。", 401)
        return row

    def authenticate(self, username: str, password: str) -> UserRecord:
        return self._user(self._authenticated_row(username, password))

    def authenticate_with_session(
        self, username: str, password: str
    ) -> tuple[UserRecord, str, int]:
        verified = self._authenticated_row(username, password)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM users WHERE id=? AND disabled=0 AND password_hash=?",
                (verified["id"], verified["password_hash"]),
            ).fetchone()
            if row is None:
                raise AuthError("邮箱或密码不正确。", 401)
            token, ttl = self._insert_session(db, row["id"])
            return self._user(row), token, ttl

    def create_session(self, user_id: str) -> tuple[str, int]:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM users WHERE id=? AND disabled=0", (user_id,)
            ).fetchone():
                raise AuthError("账号当前不可登录。", 401)
            return self._insert_session(db, user_id)

    def _insert_session(self, db, user_id: str) -> tuple[str, int]:
        token = secrets.token_urlsafe(32)
        now = time.time()
        db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
        db.execute(
            "INSERT INTO sessions(token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
            (_token_hash(token), user_id, now, now + self.session_ttl_seconds),
        )
        return token, self.session_ttl_seconds

    def _session_user(self, token: str | None) -> sqlite3.Row | None:
        if not token:
            return None
        with self._connect() as db:
            return db.execute(
                "SELECT u.id, u.username, u.display_name, u.created_at, u.updated_at, u.role, u.disabled "
                "FROM sessions s JOIN users u ON u.id=s.user_id "
                "WHERE s.token_hash=? AND s.expires_at>?",
                (_token_hash(token), time.time()),
            ).fetchone()

    def get_user_by_token(self, token: str | None) -> UserRecord | None:
        row = self._session_user(token)
        return self._user(row) if row is not None and row["disabled"] == 0 else None

    def require_admin_session(self, token: str | None) -> UserRecord:
        row = self._session_user(token)
        if row is None:
            raise AuthError("请先登录心迹账号。", 401)
        if row["role"] != "admin" or row["disabled"] != 0:
            raise AuthError("需要可用的管理员账号。", 403)
        return self._user(row)

    def revoke_session(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))

    def revoke_all_sessions(self, user_id: str, *, except_token: str | None = None):
        with self._connect() as db:
            self._revoke_all_sessions(db, user_id, except_token)

    @staticmethod
    def _revoke_all_sessions(db, user_id: str, except_token: str | None = None):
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
                "UPDATE users SET display_name=?, updated_at=? WHERE id=? AND disabled=0",
                (display, now, user_id),
            )
            row = db.execute(
                "SELECT * FROM users WHERE id=? AND disabled=0", (user_id,)
            ).fetchone()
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
        with self._connect() as db:
            row = db.execute(
                "SELECT password_hash FROM users WHERE id=? AND disabled=0", (user_id,)
            ).fetchone()
        if row is None or not _verify_password(current_password, row["password_hash"]):
            raise AuthError("当前密码不正确。", 401)
        password_hash = _hash_password(new_password)
        with self._connect() as db:
            updated = db.execute(
                "UPDATE users SET password_hash=?, updated_at=? "
                "WHERE id=? AND disabled=0 AND password_hash=?",
                (password_hash, _now_iso(), user_id, row["password_hash"]),
            )
            if not updated.rowcount:
                raise AuthError("账号或密码已变更，请重新登录。", 401)
            self._revoke_all_sessions(db, user_id, keep_token)

    @staticmethod
    def _require_user(db, user_id: str):
        row = db.execute(
            "SELECT id, username, display_name, created_at, updated_at, role, disabled "
            "FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        if row is None:
            raise AuthError("账号不存在。", 404)
        return row

    def find_user(self, username: str) -> UserRecord | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT id, username, display_name, created_at, updated_at, role "
                "FROM users WHERE username=?",
                (username.strip(),),
            ).fetchone()
        return self._user(row) if row else None

    def _user_metadata(self, row) -> dict:
        return {
            **self._user(row).to_public_dict(),
            "disabled": bool(row["disabled"]),
            "deletion_pending": row["disabled"] == _DELETING,
            "active_sessions": row["active_sessions"],
        }

    def list_users(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT id, username, display_name, created_at, updated_at, role, disabled, "
                "(SELECT COUNT(*) FROM sessions WHERE user_id=users.id AND users.disabled=0 AND expires_at>?) "
                "AS active_sessions FROM users ORDER BY created_at DESC, id",
                (time.time(),),
            ).fetchall()
        return [self._user_metadata(row) for row in rows]

    @staticmethod
    def _count_active_admins(db) -> int:
        return db.execute(
            "SELECT COUNT(*) FROM users WHERE role='admin' AND disabled=0"
        ).fetchone()[0]

    def count_active_admins(self) -> int:
        with self._connect() as db:
            return self._count_active_admins(db)

    def _protect_admin(self, db, row, *, actor_id, removes_admin_access):
        if not removes_admin_access:
            return
        if row["id"] == actor_id:
            raise AuthError("不能禁用、降权或删除自己的管理员账号。", 403)
        if (
            row["role"] == "admin"
            and row["disabled"] == 0
            and self._count_active_admins(db) <= 1
        ):
            raise AuthError("必须保留至少一个活跃管理员。", 409)

    def update_user(
        self,
        user_id: str,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        display_name: str | None = None,
        actor_id: str | None = None,
    ) -> dict:
        if role is not None and role not in _ROLES:
            raise AuthError("角色必须为 user 或 admin。")
        if display_name is not None:
            display_name = validate_display_name(display_name)
        if role is None and disabled is None and display_name is None:
            raise AuthError("请至少填写一个需要更新的字段。")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._require_user(db, user_id)
            if row["disabled"] == _DELETING:
                raise AuthError("账号正在等待删除清理。", 409)
            self._protect_admin(
                db,
                row,
                actor_id=actor_id,
                removes_admin_access=bool(disabled) or role == "user",
            )
            db.execute(
                "UPDATE users SET role=COALESCE(?, role), disabled=COALESCE(?, disabled), "
                "display_name=COALESCE(?, display_name), updated_at=? WHERE id=?",
                (role, disabled, display_name, _now_iso(), user_id),
            )
            if disabled:
                self._revoke_all_sessions(db, user_id)
            updated = db.execute(
                "SELECT id, username, display_name, created_at, updated_at, role, disabled, "
                "(SELECT COUNT(*) FROM sessions WHERE user_id=users.id AND users.disabled=0 AND expires_at>?) "
                "AS active_sessions FROM users WHERE id=?",
                (time.time(), user_id),
            ).fetchone()
            return self._user_metadata(updated)

    def set_user_role(self, user_id: str, role: str):
        return self.update_user(user_id, role=role)

    def set_user_disabled(self, user_id: str, disabled: bool):
        return self.update_user(user_id, disabled=disabled)

    def admin_reset_password(self, user_id: str, new_password: str) -> None:
        password_hash = _hash_password(validate_password(new_password))
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._require_user(db, user_id)["disabled"] == _DELETING:
                raise AuthError("账号正在等待删除清理。", 409)
            db.execute(
                "UPDATE users SET password_hash=?, updated_at=? WHERE id=?",
                (password_hash, _now_iso(), user_id),
            )
            self._revoke_all_sessions(db, user_id)

    def kick_user(self, user_id: str) -> None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_user(db, user_id)
            self._revoke_all_sessions(db, user_id)

    def begin_user_deletion(self, user_id: str, *, actor_id: str) -> None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._require_user(db, user_id)
            self._protect_admin(
                db,
                row,
                actor_id=actor_id,
                removes_admin_access=row["role"] == "admin" or user_id != actor_id,
            )
            db.execute("UPDATE users SET disabled=? WHERE id=?", (_DELETING, user_id))
            self._revoke_all_sessions(db, user_id)

    def delete_user(self, user_id: str) -> None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._require_user(db, user_id)
            self._protect_admin(db, row, actor_id=None, removes_admin_access=True)
            db.execute("DELETE FROM users WHERE id=?", (user_id,))

    def cancel_self_deletion(self, user_id: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE users SET disabled=0 WHERE id=? AND disabled=? AND role='user'",
                (user_id, _DELETING),
            )

    @staticmethod
    def _registration_mode(db) -> str:
        row = db.execute(
            "SELECT value FROM site_settings WHERE key='registration_mode'"
        ).fetchone()
        return row[0] if row else "open"

    def get_registration_mode(self) -> str:
        with self._connect() as db:
            return self._registration_mode(db)

    def set_registration_mode(self, mode: str) -> None:
        if mode not in _REGISTRATION_MODES:
            raise AuthError("无效的注册模式。")
        with self._connect() as db:
            db.execute(
                "INSERT INTO site_settings(key, value, updated_at) VALUES ('registration_mode', ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (mode, _now_iso()),
            )

    def list_invite_codes(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                f"SELECT *, ({_ACTIVE_INVITE}) AS active FROM invite_codes ORDER BY created_at DESC, code",
                (_now_iso(),),
            ).fetchall()
        return [self._invite_metadata(row) for row in rows]

    @staticmethod
    def _invite_metadata(row) -> dict:
        return {
            **dict(row),
            "disabled": bool(row["disabled"]),
            "active": bool(row["active"]),
        }

    def create_invite_code(
        self,
        note="",
        max_uses=1,
        expires_days=None,
        created_by=None,
        custom_code=None,
    ) -> dict:
        if type(max_uses) is not int or not 1 <= max_uses <= 2**63 - 1:
            raise AuthError("可用次数必须为正整数。")
        now = datetime.now(timezone.utc)
        expires_at = None
        if expires_days is not None:
            if type(expires_days) is not int or expires_days < 1:
                raise AuthError("有效天数必须为正整数。")
            try:
                expires_at = (now + timedelta(days=expires_days)).isoformat()
            except OverflowError:
                raise AuthError("有效天数过长。") from None
        code = secrets.token_urlsafe(18) if custom_code is None else custom_code.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", code):
            raise AuthError("邀请码须为 1–64 位字母、数字、下划线或短横线。")
        try:
            with self._connect() as db:
                db.execute(
                    "INSERT INTO invite_codes(code, note, max_uses, expires_at, created_by, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        code,
                        note.strip(),
                        max_uses,
                        expires_at,
                        created_by,
                        now.isoformat(),
                    ),
                )
                row = db.execute(
                    "SELECT *, 1 AS active FROM invite_codes WHERE code=?", (code,)
                ).fetchone()
        except sqlite3.IntegrityError:
            raise AuthError("这个邀请码已存在。", 409) from None
        return self._invite_metadata(row)

    def revoke_invite_code(self, code: str) -> None:
        with self._connect() as db:
            if not db.execute(
                "UPDATE invite_codes SET disabled=1 WHERE code=?", (code,)
            ).rowcount:
                raise AuthError("邀请码不存在。", 404)

    def admin_overview(self) -> dict:
        with self._connect() as db:
            db.execute("BEGIN")
            users = db.execute(
                "SELECT COUNT(*) AS total_users, COUNT(CASE WHEN disabled=0 THEN 1 END) AS active_users, "
                "COUNT(CASE WHEN disabled!=0 THEN 1 END) AS disabled_users, "
                "COUNT(CASE WHEN role='admin' AND disabled=0 THEN 1 END) AS admin_count FROM users"
            ).fetchone()
            return {
                **dict(users),
                "active_sessions": db.execute(
                    "SELECT COUNT(*) FROM sessions JOIN users ON users.id=sessions.user_id "
                    "WHERE users.disabled=0 AND sessions.expires_at>?",
                    (time.time(),),
                ).fetchone()[0],
                "registration_mode": self._registration_mode(db),
                "active_invite_codes": db.execute(
                    f"SELECT COUNT(*) FROM invite_codes WHERE {_ACTIVE_INVITE}",
                    (_now_iso(),),
                ).fetchone()[0],
            }
