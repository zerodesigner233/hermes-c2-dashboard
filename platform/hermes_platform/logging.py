"""结构化 JSON 日志 + request_id 上下文（stdlib 实现，structlog 装了可无缝替换）。

用法：
    log = get_logger(__name__)
    with request_context("req-123"):
        log.info("tool.call", template="T01", rows=12)
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import sys
from datetime import UTC, datetime

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("hermes_request_id", default="-")


def set_request_id(rid: str) -> None:
    request_id_var.set(rid)


def get_request_id() -> str:
    return request_id_var.get()


@contextlib.contextmanager
def request_context(rid: str):
    token = request_id_var.set(rid)
    try:
        yield rid
    finally:
        request_id_var.reset(token)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        extra = getattr(record, "extra_fields", None)
        if extra:
            payload.update(extra)
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str = "hermes", level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    if not any(getattr(h, "_hermes_json", False) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(JsonFormatter())
        handler._hermes_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
        logger.setLevel(level)
        logger.propagate = False
    return logger


class BoundLogger:
    """给日志加结构化字段：log.info("event", k=v) —— 与原 structlog 调用习惯一致。"""

    def __init__(self, logger: logging.Logger, **bound):
        self._logger = logger
        self._bound = bound

    def bind(self, **kw) -> BoundLogger:
        merged = dict(self._bound)
        merged.update(kw)
        return BoundLogger(self._logger, **merged)

    def _emit(self, level: int, event: str, **kw) -> None:
        fields = dict(self._bound)
        fields.update(kw)
        self._logger.log(level, event, extra={"extra_fields": fields})

    def debug(self, event: str, **kw) -> None:
        self._emit(logging.DEBUG, event, **kw)

    def info(self, event: str, **kw) -> None:
        self._emit(logging.INFO, event, **kw)

    def warning(self, event: str, **kw) -> None:
        self._emit(logging.WARNING, event, **kw)

    def error(self, event: str, **kw) -> None:
        self._emit(logging.ERROR, event, **kw)
