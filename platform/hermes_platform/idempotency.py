"""幂等键存储：支付回调 / 采集重跑 / 评测复跑共用一套 claim-run 语义。

C1 的“回调重放 3 次只发货 1 次”和 B1 的“同批重跑行数不变”都落在这一个模块上。
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


_SCHEMA = """
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    result_json TEXT,
    created_at TEXT NOT NULL
);
"""


class IdempotencyStore:
    def __init__(self, db_path: str = ":memory:"):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def seen(self, key: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM idempotency_keys WHERE key=?", (key,)).fetchone()
        return row is not None

    def get(self, key: str):
        with self._lock:
            row = self._conn.execute("SELECT result_json FROM idempotency_keys WHERE key=?", (key,)).fetchone()
        if row is None:
            return None
        return json.loads(row[0]) if row[0] is not None else None

    def run_once(self, key: str, fn: Callable[[], object]) -> tuple[object, bool]:
        """key 首次出现才执行 fn 并记下结果；重复 key 直接返回上次结果。

        返回 (result, executed)。fn 抛异常时不写入 key（允许下次重试）。
        """
        with self._lock:
            row = self._conn.execute("SELECT result_json FROM idempotency_keys WHERE key=?", (key,)).fetchone()
            if row is not None:
                return (json.loads(row[0]) if row[0] is not None else None), False
        result = fn()
        serialized = json.dumps(result, ensure_ascii=False, default=str)
        with self._lock:
            # INSERT OR IGNORE：并发下后到者不会覆盖先到者，也不会重复执行外部副作用
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO idempotency_keys (key, result_json, created_at) VALUES (?,?,?)",
                (key, serialized, _now()),
            )
            self._conn.commit()
            executed = cur.rowcount == 1
        return (result if executed else json.loads(self.get(key) or "null")), executed

    def close(self) -> None:
        self._conn.close()
