"""审计日志：SQLite 落盘（:memory: 可做单测），只追加 + 可查询。"""
from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class AuditEvent:
    actor: str
    role: str
    action: str
    resource: str
    resource_id: str = ""
    request_id: str = ""
    before: dict | None = None
    after: dict | None = None
    meta: dict = field(default_factory=dict)
    created_at: str = field(default_factory=_now)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    resource TEXT NOT NULL,
    resource_id TEXT NOT NULL DEFAULT '',
    request_id TEXT NOT NULL DEFAULT '',
    before_json TEXT,
    after_json TEXT,
    meta_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_log(action);
CREATE INDEX IF NOT EXISTS idx_audit_resource ON audit_log(resource, resource_id);
"""


class AuditLog:
    def __init__(self, db_path: str = ":memory:"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def record(
        self,
        actor: str,
        role: str,
        action: str,
        resource: str,
        resource_id: str = "",
        request_id: str = "",
        before: dict | None = None,
        after: dict | None = None,
        **meta,
    ) -> int:
        event = AuditEvent(
            actor=actor,
            role=str(role),
            action=action,
            resource=resource,
            resource_id=resource_id,
            request_id=request_id,
            before=before,
            after=after,
            meta=meta,
        )
        return self.write(event)

    def write(self, event: AuditEvent) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO audit_log (created_at, actor, role, action, resource, resource_id,"
                " request_id, before_json, after_json, meta_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    event.created_at,
                    event.actor,
                    event.role,
                    event.action,
                    event.resource,
                    event.resource_id,
                    event.request_id,
                    json.dumps(event.before, ensure_ascii=False) if event.before is not None else None,
                    json.dumps(event.after, ensure_ascii=False) if event.after is not None else None,
                    json.dumps(event.meta, ensure_ascii=False) if event.meta else None,
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def query(
        self,
        action: str | None = None,
        actor: str | None = None,
        resource: str | None = None,
        resource_id: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        sql = "SELECT * FROM audit_log WHERE 1=1"
        args: list = []
        if action:
            sql += " AND action = ?"
            args.append(action)
        if actor:
            sql += " AND actor = ?"
            args.append(actor)
        if resource:
            sql += " AND resource = ?"
            args.append(resource)
        if resource_id:
            sql += " AND resource_id = ?"
            args.append(resource_id)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(int(limit))
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("before_json", "after_json", "meta_json"):
                d[k.removesuffix("_json")] = json.loads(d.pop(k)) if d[k] else None
            out.append(d)
        return out

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0])

    def close(self) -> None:
        self._conn.close()
