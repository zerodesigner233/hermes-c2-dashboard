"""K0 共享内核单测：python hermes/scripts/run_tests.py 或 make test。"""
from __future__ import annotations

import logging as std_logging
import os
import unittest

from hermes_platform.audit import AuditLog
from hermes_platform.config import Settings
from hermes_platform.errors import (
    HermesError,
    InvalidParamError,
    PermissionDeniedError,
    RateLimitedError,
)
from hermes_platform.idempotency import IdempotencyStore
from hermes_platform.logging import BoundLogger, JsonFormatter, request_context, set_request_id
from hermes_platform.metrics import Registry, default_metrics
from hermes_platform.rbac import Permission, Role, has_permission, parse_role, require
from hermes_platform.retry import DeadLetterQueue, RateLimiter, retry


class ConfigTest(unittest.TestCase):
    def test_defaults_and_env_override(self):
        os.environ["HERMES_ENV"] = "test"
        os.environ["HERMES_SQL_MAX_ROWS"] = "50"
        try:
            s = Settings.from_env()
            self.assertEqual(s.env, "test")
            self.assertEqual(s.sql_max_rows, 50)
            self.assertEqual(s.sql_timeout_s, 2.0)  # 未设置走默认
        finally:
            os.environ.pop("HERMES_ENV", None)
            os.environ.pop("HERMES_SQL_MAX_ROWS", None)

    def test_bad_int_fails_fast(self):
        os.environ["HERMES_RATE_LIMIT_PER_MIN"] = "abc"
        try:
            with self.assertRaises(ValueError):
                Settings.from_env()
        finally:
            os.environ.pop("HERMES_RATE_LIMIT_PER_MIN", None)


class ErrorTest(unittest.TestCase):
    def test_error_payload(self):
        err = InvalidParamError("days 超范围", field="days")
        d = err.to_dict()
        self.assertEqual(d["code"], "INVALID_PARAM")
        self.assertEqual(d["http_status"], 422)
        self.assertEqual(d["details"]["field"], "days")
        self.assertIsInstance(err, HermesError)
        self.assertEqual(RateLimitedError().to_dict()["http_status"], 429)


class RbacTest(unittest.TestCase):
    def test_role_matrix(self):
        self.assertTrue(has_permission(Role.VIEWER, Permission.QUERY))
        self.assertFalse(has_permission(Role.VIEWER, Permission.EXPORT))
        self.assertTrue(has_permission("user", Permission.EXPORT))
        self.assertFalse(has_permission("user", Permission.OPS_REPLAY))
        self.assertTrue(has_permission("admin", Permission.OPS_REPLAY))

    def test_require_blocks_viewer_replay(self):
        # B1 验收：viewer 调重放接口必须 403
        with self.assertRaises(PermissionDeniedError) as ctx:
            require("viewer", Permission.OPS_REPLAY)
        self.assertEqual(ctx.exception.http_status, 403)
        self.assertEqual(require("admin", Permission.OPS_REPLAY), Role.ADMIN)

    def test_unknown_role_denied_and_default_viewer(self):
        self.assertEqual(parse_role(None), Role.VIEWER)
        with self.assertRaises(PermissionDeniedError):
            parse_role("root")


class AuditTest(unittest.TestCase):
    def test_record_and_query(self):
        audit = AuditLog(":memory:")
        audit.record(
            actor="alice", role="admin", action="ops.replay", resource="dead_letter",
            resource_id="7", request_id="req-1", before={"status": "open"}, after={"status": "resolved"},
            note="manual replay",
        )
        audit.record(actor="bob", role="viewer", action="query.jobs", resource="jobs", resource_id="", request_id="req-2")
        self.assertEqual(audit.count(), 2)
        rows = audit.query(action="ops.replay")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["actor"], "alice")
        self.assertEqual(r["before"], {"status": "open"})
        self.assertEqual(r["after"], {"status": "resolved"})
        self.assertEqual(r["meta"], {"note": "manual replay"})
        self.assertEqual(len(audit.query(actor="bob")), 1)
        audit.close()


class LoggingTest(unittest.TestCase):
    def test_json_formatter_carries_request_id(self):
        fmt = JsonFormatter()
        rec = std_logging.LogRecord("hermes.test", std_logging.INFO, __file__, 1, "tool.call", (), None)
        rec.extra_fields = {"template": "T01", "rows": 3}
        with request_context("req-abc"):
            line = fmt.format(rec)
        self.assertIn('"request_id": "req-abc"', line)
        self.assertIn('"template": "T01"', line)
        self.assertIn("tool.call", line)

    def test_bound_logger_adds_fields(self):
        import io
        import json as _json

        logger = std_logging.getLogger("hermes.test.bound")
        logger.handlers.clear()
        logger.propagate = False
        stream = io.StringIO()
        h = std_logging.StreamHandler(stream)
        h.setFormatter(JsonFormatter())
        logger.addHandler(h)
        logger.setLevel(std_logging.INFO)
        set_request_id("-")
        BoundLogger(logger).bind(source="qgsydw").info("ingest.done", rows=10)
        payload = _json.loads(stream.getvalue().strip())
        self.assertEqual(payload["source"], "qgsydw")
        self.assertEqual(payload["rows"], 10)
        self.assertEqual(payload["event"], "ingest.done")


class MetricsTest(unittest.TestCase):
    def test_counter_gauge_histogram_render(self):
        reg = Registry()
        c = reg.counter("demo_requests_total", "demo", ("path", "status"))
        c.inc(path="/jobs", status="200")
        c.inc(2, path="/jobs", status="200")
        g = reg.gauge("demo_open", "demo gauge")
        g.set(4)
        h = reg.histogram("demo_latency_ms", "demo", buckets=(10, 50, 100))
        for v in (5, 20, 60, 80):
            h.observe(v)
        text = reg.render()
        self.assertIn('demo_requests_total{path="/jobs",status="200"} 3.0', text)
        self.assertIn("demo_open 4", text)
        self.assertIn('demo_latency_ms_bucket{le="50"} 2', text)
        self.assertIn('demo_latency_ms_bucket{le="+Inf"} 4', text)
        self.assertIn("demo_latency_ms_count 4", text)
        self.assertEqual(c.value(path="/jobs", status="200"), 3.0)
        self.assertEqual(h.p95(), 100)  # 4 个样本，95% 阈值落在 100 档

    def test_standard_metric_names_exist(self):
        m = default_metrics()
        for key in ("requests_total", "refusals_total", "tool_errors_total", "sql_latency_ms", "dead_letters_open"):
            self.assertIn(key, m)
        self.assertIn("hermes_requests_total", m["requests_total"].render())


class RetryTest(unittest.TestCase):
    def test_retry_until_success(self):
        calls = {"n": 0}
        slept: list[float] = []

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise ValueError("boom")
            return "ok"

        self.assertEqual(retry(flaky, attempts=3, base_delay=1, sleep=slept.append), "ok")
        self.assertEqual(calls["n"], 3)
        self.assertEqual(slept, [1, 2])

    def test_retry_exhausted_raises_last(self):
        def always():
            raise KeyError("x")

        with self.assertRaises(KeyError):
            retry(always, attempts=2, base_delay=0, sleep=lambda _: None)

    def test_rate_limiter_token_bucket(self):
        now = {"t": 0.0}
        rl = RateLimiter(rate_per_sec=1.0, burst=2, clock=lambda: now["t"])
        self.assertTrue(rl.allow("u1"))
        self.assertTrue(rl.allow("u1"))
        self.assertFalse(rl.allow("u1"))
        self.assertTrue(rl.allow("u2"))  # 分桶互不影响
        now["t"] = 1.5
        self.assertTrue(rl.allow("u1"))


class DeadLetterTest(unittest.TestCase):
    def test_add_replay_fail_then_resolve(self):
        dlq = DeadLetterQueue(":memory:")
        dl_id = dlq.add("parse_position", {"url": "http://x/1"}, error="HTML 伪装 xls", source="qgsydw")
        self.assertEqual(dlq.count_open(), 1)

        def failing(task_type, payload):
            raise RuntimeError("still broken")

        self.assertFalse(dlq.replay(dl_id, failing))
        self.assertEqual(dlq.count_open(), 1)
        self.assertEqual(dlq.list("open")[0].retry_count, 1)

        handled = []
        ok, bad = dlq.replay_all(lambda tt, pl: handled.append((tt, pl)))
        self.assertEqual((ok, bad), (1, 0))
        self.assertEqual(dlq.count_open(), 0)
        self.assertEqual(dlq.list("open"), [])
        self.assertEqual(dlq.list("resolved")[0].status, "resolved")
        self.assertEqual(handled[0][0], "parse_position")
        dlq.close()


class IdempotencyTest(unittest.TestCase):
    def test_run_once_collapses_duplicates(self):
        store = IdempotencyStore(":memory:")
        calls = {"n": 0}

        def do_ship():
            calls["n"] += 1
            return {"order": "o1", "token": "tok-1"}

        r1, exec1 = store.run_once("evt_123", do_ship)
        r2, exec2 = store.run_once("evt_123", do_ship)
        r3, exec3 = store.run_once("evt_123", do_ship)
        self.assertTrue(exec1)
        self.assertFalse(exec2 or exec3)
        self.assertEqual(calls["n"], 1)  # 回调重放 3 次只发货 1 次
        self.assertEqual(r1, r2)
        self.assertEqual(r3["token"], "tok-1")
        self.assertTrue(store.seen("evt_123"))
        store.close()

    def test_failed_fn_does_not_claim_key(self):
        store = IdempotencyStore(":memory:")

        def boom():
            raise RuntimeError("db down")

        with self.assertRaises(RuntimeError):
            store.run_once("evt_9", boom)
        self.assertFalse(store.seen("evt_9"))
        result, executed = store.run_once("evt_9", lambda: {"ok": True})
        self.assertTrue(executed)
        self.assertEqual(result, {"ok": True})


if __name__ == "__main__":
    unittest.main()
