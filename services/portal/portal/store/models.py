"""C1 数据模型（PT-02）：users / products / orders / payment_events / download_tokens（sqlite dev）。

- 只用 stdlib sqlite3；幂等键表不在这里（复用 hermes_platform.idempotency.IdempotencyStore 的 idempotency_keys）；
- 审计不在这里（复用 hermes_platform.audit.AuditLog），业务层 payments.py 负责写；
- 本模块是低层仓储：方法不自带 commit，写操作由调用方放进 `with store.transaction()`。
"""
from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    role TEXT NOT NULL DEFAULT 'user',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    file_path TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    order_no TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    state TEXT NOT NULL,
    refund_from_state TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    paid_at TEXT,
    delivered_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE TABLE IF NOT EXISTS payment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    order_no TEXT NOT NULL,
    status TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS download_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    max_downloads INTEGER NOT NULL DEFAULT 5,
    downloads_count INTEGER NOT NULL DEFAULT 0,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tokens_order ON download_tokens(order_no);
"""

TABLES = ("users", "products", "orders", "payment_events", "download_tokens")
_ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"
SAMPLE_FILE = _ASSETS_DIR / "sample_product.txt"

DEFAULT_PRODUCTS: tuple[tuple[str, str, int], ...] = (
    ("demo-1", "hermes 选岗手册（PDF/文本样例）", 9900),
    ("demo-2", "hermes 混音链路模板包（样例）", 19900),
)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def iso_from_epoch(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds")


class PortalStore:
    def __init__(self, db_path: str = ":memory:"):
        self.db_path = db_path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[PortalStore]:
        with self._lock:
            try:
                yield self
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    def close(self) -> None:
        self.conn.close()

    def count(self, table: str) -> int:
        if table not in TABLES:
            raise ValueError(table)
        with self._lock:
            return int(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    # ---------------- users ----------------
    def ensure_user(self, username: str, role: str = "user") -> None:
        with self.transaction():
            self.conn.execute(
                "INSERT OR IGNORE INTO users (username, role, created_at) VALUES (?,?,?)",
                (username, role, utc_now_iso()),
            )

    def get_user(self, username: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row) if row else None

    # ---------------- products ----------------
    def add_product(self, product_id: str, name: str, price_cents: int, file_path: str, active: bool = True) -> dict:
        with self.transaction():
            self.conn.execute(
                "INSERT OR REPLACE INTO products (product_id, name, price_cents, file_path, active, created_at)"
                " VALUES (?,?,?,?,?,?)",
                (product_id, name, int(price_cents), str(file_path), int(active), utc_now_iso()),
            )
        return self.get_product(product_id)  # type: ignore[return-value]

    def seed_default_products(self, sample_file: str | Path | None = None) -> None:
        """若 products 为空则写入两个演示商品（文件指向 portal/assets/sample_product.txt）。"""
        if self.count("products") > 0:
            return
        path = str(sample_file or SAMPLE_FILE)
        for pid, name, price in DEFAULT_PRODUCTS:
            self.add_product(pid, name, price, path)

    def list_products(self, active_only: bool = True) -> list[dict]:
        sql = "SELECT * FROM products" + (" WHERE active=1" if active_only else "") + " ORDER BY product_id"
        return [dict(r) for r in self.conn.execute(sql).fetchall()]

    def get_product(self, product_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM products WHERE product_id=?", (product_id,)).fetchone()
        return dict(row) if row else None

    # ---------------- orders ----------------
    def next_order_no(self, day: str) -> str:
        """ORD-YYYYMMDD-NNNN：当日序号（按已有订单计数 +1，4 位零填充）。"""
        prefix = f"ORD-{day}-"
        row = self.conn.execute(
            "SELECT COUNT(*) FROM orders WHERE order_no LIKE ?", (prefix + "%",)
        ).fetchone()
        seq = int(row[0]) + 1
        return f"{prefix}{seq:04d}"

    def insert_order(
        self,
        order_no: str,
        user_id: str,
        product_id: str,
        amount_cents: int,
        *,
        state: str,
        now_iso: str,
    ) -> None:
        self.conn.execute(
            "INSERT INTO orders (order_no, user_id, product_id, amount_cents, state, refund_from_state, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (order_no, user_id, product_id, int(amount_cents), state, None, now_iso, now_iso),
        )

    def get_order(self, order_no: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM orders WHERE order_no=?", (order_no,)).fetchone()
        return dict(row) if row else None

    def list_orders(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM orders ORDER BY created_at DESC, order_no DESC").fetchall()]

    def update_order_state(
        self,
        order_no: str,
        new_state: str,
        *,
        refund_from_state: str | None,
        now_iso: str,
        paid_at: str | None = None,
        delivered_at: str | None = None,
    ) -> None:
        self.conn.execute(
            "UPDATE orders SET state=?, refund_from_state=?, updated_at=?,"
            " paid_at=COALESCE(?, paid_at), delivered_at=COALESCE(?, delivered_at) WHERE order_no=?",
            (new_state, refund_from_state, now_iso, paid_at, delivered_at, order_no),
        )

    # ---------------- payment_events ----------------
    def insert_payment_event(
        self, event_id: str, order_no: str, status: str, amount_cents: int, payload_json: str, now_iso: str
    ) -> bool:
        """INSERT OR IGNORE（event_id UNIQUE = 幂等第 1 层）。返回是否新插入。"""
        with self.transaction():
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO payment_events (event_id, order_no, status, amount_cents, payload_json, received_at)"
                " VALUES (?,?,?,?,?,?)",
                (event_id, order_no, status, int(amount_cents), payload_json, now_iso),
            )
            return cur.rowcount == 1

    def count_payment_events(self, event_id: str | None = None) -> int:
        if event_id is None:
            return int(self.conn.execute("SELECT COUNT(*) FROM payment_events").fetchone()[0])
        return int(self.conn.execute("SELECT COUNT(*) FROM payment_events WHERE event_id=?", (event_id,)).fetchone()[0])
