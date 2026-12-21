"""下载令牌（PT-02，ADR-0006 §3）：只存 sha256(token)、72h 过期、最多 5 次、可撤销、超限 429。
"""
from __future__ import annotations

import hashlib
import secrets
import time

from hermes_platform.errors import HermesError

from .models import PortalStore, iso_from_epoch

DEFAULT_TTL_H = 72
DEFAULT_MAX_DOWNLOADS = 5


class DownloadTokenError(HermesError):
    pass


class TokenNotFoundError(DownloadTokenError):
    code = "TOKEN_NOT_FOUND"
    http_status = 404


class TokenRevokedError(DownloadTokenError):
    code = "TOKEN_REVOKED"
    http_status = 410


class TokenExpiredError(DownloadTokenError):
    code = "TOKEN_EXPIRED"
    http_status = 410


class TokenLimitError(DownloadTokenError):
    code = "TOKEN_LIMIT"
    http_status = 429


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token_if_absent(
    store: PortalStore,
    order_no: str,
    *,
    now_epoch: float | None = None,
    ttl_h: int = DEFAULT_TTL_H,
    max_downloads: int = DEFAULT_MAX_DOWNLOADS,
) -> str | None:
    """该订单没有“有效令牌”（未撤销 + 未过期 + 未耗尽）时生成新令牌，返回明文（只此一次）；否则返回 None。"""
    now = time.time() if now_epoch is None else now_epoch
    now_iso = iso_from_epoch(now)
    expires_iso = iso_from_epoch(now + ttl_h * 3600)
    with store.transaction():
        valid = store.conn.execute(
            "SELECT 1 FROM download_tokens WHERE order_no=? AND revoked_at IS NULL AND expires_at > ?"
            " AND downloads_count < max_downloads LIMIT 1",
            (order_no, now_iso),
        ).fetchone()
        if valid is not None:
            return None
        plain = secrets.token_urlsafe(32)
        store.conn.execute(
            "INSERT INTO download_tokens (order_no, token_hash, created_at, expires_at, max_downloads, downloads_count)"
            " VALUES (?,?,?,?,?,0)",
            (order_no, hash_token(plain), now_iso, expires_iso, int(max_downloads)),
        )
    return plain


def validate_token(store: PortalStore, token: str, *, now_epoch: float | None = None) -> dict:
    """校验顺序（ADR-0006 §3 / 时序图）：不存在 404 → 撤销 410 → 过期 410 → 超次 429。"""
    if not token or len(token) > 256:
        raise TokenNotFoundError("令牌不存在")
    now_iso = iso_from_epoch(time.time() if now_epoch is None else now_epoch)
    row = store.conn.execute("SELECT * FROM download_tokens WHERE token_hash=?", (hash_token(token),)).fetchone()
    if row is None:
        raise TokenNotFoundError("令牌不存在")
    rec = dict(row)
    if rec["revoked_at"] is not None:
        raise TokenRevokedError("令牌已被撤销")
    if rec["expires_at"] <= now_iso:
        raise TokenExpiredError("令牌已过期")
    if int(rec["downloads_count"]) >= int(rec["max_downloads"]):
        raise TokenLimitError("下载次数超限")
    return rec


def consume_download(store: PortalStore, token: str, *, now_epoch: float | None = None) -> dict:
    """校验并原子 +1 次下载计数；成功返回令牌记录。"""
    rec = validate_token(store, token, now_epoch=now_epoch)
    with store.transaction():
        cur = store.conn.execute(
            "UPDATE download_tokens SET downloads_count = downloads_count + 1"
            " WHERE token_hash=? AND downloads_count < max_downloads AND revoked_at IS NULL",
            (rec["token_hash"],),
        )
        if cur.rowcount != 1:
            raise TokenLimitError("下载次数超限")
    updated = store.conn.execute("SELECT * FROM download_tokens WHERE token_hash=?", (rec["token_hash"],)).fetchone()
    return dict(updated)


def revoke_tokens_for_order(store: PortalStore, order_no: str, *, now_epoch: float | None = None) -> int:
    """撤销该订单全部未撤销令牌（订单进入 REFUNDED 时自动调用）。返回受影响行数。"""
    now_iso = iso_from_epoch(time.time() if now_epoch is None else now_epoch)
    with store.transaction():
        cur = store.conn.execute(
            "UPDATE download_tokens SET revoked_at=? WHERE order_no=? AND revoked_at IS NULL",
            (now_iso, order_no),
        )
        return int(cur.rowcount)
