"""容错三件套：重试 / 死信队列(可重放) / 令牌桶限流。原 K0 清单的 retry/dead-letter/限流。"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TypeVar

T = TypeVar("T")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def retry(
    fn: Callable[[], T],
    attempts: int = 3,
    base_delay: float = 0.1,
    factor: float = 2.0,
    max_delay: float = 5.0,
    retry_on: Iterable[type[BaseException]] = (Exception,),
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """线性指数退避重试；最后一次失败原样抛出。测试可注入 sleep=lambda _: None。"""
    if attempts < 1:
        raise ValueError("attempts 必须 >= 1")
    retry_on = tuple(retry_on)
    delay = base_delay
    last_exc: BaseException | None = None
    for i in range(attempts):
        try:
            return fn()
        except retry_on as exc:  # type: ignore[misc]
            last_exc = exc
            if i == attempts - 1:
                break
            sleep(min(delay, max_delay))
            delay *= factor
    assert last_exc is not None
    raise last_exc


class RateLimiter:
    """进程内令牌桶，按 key（用户/IP/工具名）分桶；clock 可注入以便测试。"""

    def __init__(self, rate_per_sec: float, burst: int | None = None, clock: Callable[[], float] = time.monotonic):
        self.rate_per_sec = float(rate_per_sec)
        self.burst = float(burst if burst is not None else max(1, int(rate_per_sec)))
        self._clock = clock
        self._state: dict[str, tuple[float, float]] = {}  # key -> (tokens, last_ts)
        self._lock = threading.Lock()

    @classmethod
    def per_minute(cls, per_min: int, burst: int | None = None, **kw) -> RateLimiter:
        return cls(rate_per_sec=per_min / 60.0, burst=burst, **kw)

    def allow(self, key: str = "default", cost: float = 1.0) -> bool:
        now = self._clock()
        with self._lock:
            tokens, last = self._state.get(key, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate_per_sec)
            if tokens >= cost:
                self._state[key] = (tokens - cost, now)
                return True
            self._state[key] = (tokens, now)
            return False


@dataclass
class DeadLetter:
    id: int
    source: str
    task_type: str
    payload: dict
    error: str
    retry_count: int
    status: str  # open | replayed | resolved
    created_at: str
    last_failed_at: str


_SCHEMA = """
CREATE TABLE IF NOT EXISTS dead_letters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL DEFAULT '',
    task_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    retry_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    last_failed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dl_status ON dead_letters(status);
"""


class DeadLetterQueue:
    """失败任务进死信，可列出、可重放（重放成功 → resolved，失败 → retry_count+1 仍 open）。"""

    def __init__(self, db_path: str = ":memory:"):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def add(self, task_type: str, payload: dict, error: str = "", source: str = "") -> int:
        now = _now()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO dead_letters (source, task_type, payload_json, error, status, created_at, last_failed_at)"
                " VALUES (?,?,?,?, 'open', ?, ?)",
                (source, task_type, json.dumps(payload, ensure_ascii=False), error, now, now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list(self, status: str | None = "open") -> list[DeadLetter]:
        sql = "SELECT * FROM dead_letters"
        args: list = []
        if status:
            sql += " WHERE status = ?"
            args.append(status)
        sql += " ORDER BY id"
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [
            DeadLetter(
                id=r["id"],
                source=r["source"],
                task_type=r["task_type"],
                payload=json.loads(r["payload_json"]),
                error=r["error"],
                retry_count=r["retry_count"],
                status=r["status"],
                created_at=r["created_at"],
                last_failed_at=r["last_failed_at"],
            )
            for r in rows
        ]

    def count_open(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM dead_letters WHERE status='open'").fetchone()[0])

    def replay(self, dl_id: int, handler: Callable[[str, dict], object]) -> bool:
        """handler(task_type, payload)。成功返回 True 并置 resolved；失败返回 False 并累加 retry_count。"""
        with self._lock:
            row = self._conn.execute("SELECT * FROM dead_letters WHERE id=?", (dl_id,)).fetchone()
        if row is None:
            raise KeyError(f"死信 {dl_id} 不存在")
        payload = json.loads(row["payload_json"])
        now = _now()
        try:
            handler(row["task_type"], payload)
        except Exception as exc:  # noqa: BLE001 —— 重放失败要落状态，不能冒泡炸掉批次
            with self._lock:
                self._conn.execute(
                    "UPDATE dead_letters SET retry_count = retry_count + 1, error = ?, last_failed_at = ?,"
                    " status = 'open' WHERE id = ?",
                    (f"{type(exc).__name__}: {exc}", now, dl_id),
                )
                self._conn.commit()
            return False
        with self._lock:
            self._conn.execute(
                "UPDATE dead_letters SET retry_count = retry_count + 1, last_failed_at = ?, status = 'resolved'"
                " WHERE id = ?",
                (now, dl_id),
            )
            self._conn.commit()
        return True

    def replay_all(self, handler: Callable[[str, dict], object]) -> tuple[int, int]:
        """重放全部 open 死信，返回 (成功数, 失败数)。"""
        ok = fail = 0
        for dl in self.list("open"):
            if self.replay(dl.id, handler):
                ok += 1
            else:
                fail += 1
        return ok, fail

    def close(self) -> None:
        self._conn.close()
