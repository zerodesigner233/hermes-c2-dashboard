"""session cookie 签名 + 开发账号（PT-01）。复用 hermes_platform.rbac 的角色/权限，不复制 RBAC 逻辑。

- 密码：PBKDF2-HMAC-SHA256（stdlib hashlib，不引第三方）；
- 会话：HMAC-SHA256 签名的无状态 token（payload: sub/role/iat/exp/jti），值放 HttpOnly cookie；
- 密钥：环境变量 HERMES_PORTAL_SECRET（默认 dev 值，生产必须覆盖）。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass

from hermes_platform.rbac import Role, parse_role

COOKIE_NAME = "hermes_session"
DEFAULT_TTL_S = 8 * 3600
PBKDF2_ROUNDS = 60_000  # dev 账号；真实用户表由 PT-05 接入

DEFAULT_USERS_RAW = "admin:admin123:admin,user:user123:user,viewer:viewer123:viewer"


@dataclass(frozen=True)
class User:
    username: str
    role: Role
    password_hash: str

    @staticmethod
    def hash_password(password: str, salt: str) -> str:
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ROUNDS)
        return f"{salt}${dk.hex()}"


def load_users(raw: str | None = None) -> dict[str, User]:
    """`name:password:role,...` → {name: User}。空串/未设置用开发默认账号。"""
    text = raw if raw is not None else os.environ.get("HERMES_PORTAL_USERS", DEFAULT_USERS_RAW)
    if not text.strip():
        text = DEFAULT_USERS_RAW
    users: dict[str, User] = {}
    for item in text.split(","):
        parts = item.strip().split(":")
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"HERMES_PORTAL_USERS 条目格式应为 name:password:role，收到 {item!r}")
        name, password, role = (p.strip() for p in parts)
        users[name] = User(username=name, role=parse_role(role), password_hash=User.hash_password(password, salt=name))
    if not users:
        raise ValueError("HERMES_PORTAL_USERS 为空")
    return users


def verify_credentials(users: dict[str, User], username: str, password: str) -> User | None:
    user = users.get(username)
    if user is None:
        # 不存在用户也做一次假哈希，避免时间差枚举
        User.hash_password(password, salt="timing-guard")
        return None
    candidate = User.hash_password(password, salt=user.username)
    return user if hmac.compare_digest(candidate, user.password_hash) else None


@dataclass(frozen=True)
class Session:
    sub: str
    role: str
    iat: int
    exp: int
    jti: str

    @property
    def expired(self) -> bool:
        return time.time() >= self.exp


class SessionSigner:
    def __init__(self, secret: str, ttl_s: int = DEFAULT_TTL_S):
        if not secret:
            raise ValueError("session secret 不能为空")
        self._key = secret.encode("utf-8")
        self.ttl_s = int(ttl_s)

    def _b64(self, data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    def _unb64(self, text: str) -> bytes:
        pad = "=" * (-len(text) % 4)
        return base64.urlsafe_b64decode(text + pad)

    def _sig(self, payload_b64: str) -> str:
        return hmac.new(self._key, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()

    def issue(self, username: str, role: str | Role, ttl_s: int | None = None) -> tuple[str, Session]:
        now = int(time.time())
        sess = Session(
            sub=username,
            role=parse_role(role).value,
            iat=now,
            exp=now + (self.ttl_s if ttl_s is None else int(ttl_s)),
            jti=secrets.token_hex(8),
        )
        payload = json.dumps(
            {"sub": sess.sub, "role": sess.role, "iat": sess.iat, "exp": sess.exp, "jti": sess.jti},
            separators=(",", ":"),
        ).encode("utf-8")
        b64 = self._b64(payload)
        return f"{b64}.{self._sig(b64)}", sess

    def verify(self, token: str | None) -> Session | None:
        if not token or "." not in token:
            return None
        b64, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(self._sig(b64), sig):
            return None
        try:
            data = json.loads(self._unb64(b64))
            sess = Session(sub=str(data["sub"]), role=str(data["role"]), iat=int(data["iat"]), exp=int(data["exp"]), jti=str(data["jti"]))
        except (ValueError, KeyError, TypeError):
            return None
        if sess.expired:
            return None
        return sess
