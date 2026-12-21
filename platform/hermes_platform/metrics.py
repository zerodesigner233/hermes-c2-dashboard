"""最小 Prometheus 文本格式指标（不依赖 prometheus_client，离线可跑）。

所有服务通过同一个 Registry 暴露 /metrics；指标命名对齐原 B1/A1/A2 计划。
"""
from __future__ import annotations

import math
import threading
from collections import defaultdict


def _fmt_labels(names: tuple[str, ...], values: tuple) -> str:
    if not names:
        return ""
    inner = ",".join(f'{n}="{str(v)}"' for n, v in zip(names, values, strict=False))
    return "{" + inner + "}"


def _escape_help(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\n", " ")


class Counter:
    def __init__(self, name: str, help: str, label_names: tuple[str, ...] = ()):
        self.name, self.help, self.label_names = name, help, tuple(label_names)
        self._values: dict[tuple, float] = defaultdict(float)
        self._lock = threading.Lock()

    def inc(self, amount: float = 1.0, **labels) -> None:
        key = tuple(labels.get(n, "") for n in self.label_names)
        with self._lock:
            self._values[key] += amount

    def value(self, **labels) -> float:
        key = tuple(labels.get(n, "") for n in self.label_names)
        return self._values.get(key, 0.0)

    def render(self) -> str:
        lines = [f"# HELP {self.name} {_escape_help(self.help)}", f"# TYPE {self.name} counter"]
        if not self.label_names:
            lines.append(f"{self.name} {self._values.get((), 0.0)}")
        else:
            for key, v in sorted(self._values.items()):
                lines.append(f"{self.name}{_fmt_labels(self.label_names, key)} {v}")
        return "\n".join(lines)


class Gauge:
    def __init__(self, name: str, help: str, label_names: tuple[str, ...] = ()):
        self.name, self.help, self.label_names = name, help, tuple(label_names)
        self._values: dict[tuple, float] = {}
        self._lock = threading.Lock()

    def set(self, value: float, **labels) -> None:
        key = tuple(labels.get(n, "") for n in self.label_names)
        with self._lock:
            self._values[key] = value

    def value(self, **labels) -> float:
        key = tuple(labels.get(n, "") for n in self.label_names)
        return self._values.get(key, 0.0)

    def render(self) -> str:
        lines = [f"# HELP {self.name} {_escape_help(self.help)}", f"# TYPE {self.name} gauge"]
        if not self.label_names:
            lines.append(f"{self.name} {self._values.get((), 0.0)}")
        else:
            for key, v in sorted(self._values.items()):
                lines.append(f"{self.name}{_fmt_labels(self.label_names, key)} {v}")
        return "\n".join(lines)


class Histogram:
    """Prometheus 兼容的累积桶 + _count/_sum。"""

    DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

    def __init__(
        self,
        name: str,
        help: str,
        label_names: tuple[str, ...] = (),
        buckets: tuple[float, ...] = DEFAULT_BUCKETS,
    ):
        self.name, self.help, self.label_names = name, help, tuple(label_names)
        self.buckets = tuple(sorted(buckets))
        self._counts: dict[tuple, list[int]] = {}
        self._sums: dict[tuple, float] = defaultdict(float)
        self._totals: dict[tuple, int] = defaultdict(int)
        self._lock = threading.Lock()

    def observe(self, value: float, **labels) -> None:
        key = tuple(labels.get(n, "") for n in self.label_names)
        with self._lock:
            counts = self._counts.setdefault(key, [0] * len(self.buckets))
            for i, b in enumerate(self.buckets):
                if value <= b:
                    counts[i] += 1
            self._sums[key] += value
            self._totals[key] += 1

    def render(self) -> str:
        # 无标签时也要输出零值样本，否则 /metrics 上根本看不到这个指标
        keys = sorted(self._counts) or (() if not self.label_names else ())
        if not keys and not self.label_names:
            keys = [()]
        lines = [f"# HELP {self.name} {_escape_help(self.help)}", f"# TYPE {self.name} histogram"]
        for key in keys:
            counts = self._counts.get(key, [0] * len(self.buckets))
            for b, c in zip(self.buckets, counts, strict=False):
                lbl = self.label_names + ("le",)
                vals = tuple(key) + ("+Inf" if math.isinf(b) else f"{b:g}",)
                lines.append(f"{self.name}_bucket{_fmt_labels(lbl, vals)} {c}")
            lbl = self.label_names + ("le",)
            lines.append(f"{self.name}_bucket{_fmt_labels(lbl, tuple(key) + ('+Inf',))} {self._totals.get(key, 0)}")
            lines.append(f"{self.name}_sum{_fmt_labels(self.label_names, key)} {self._sums.get(key, 0.0)}")
            lines.append(f"{self.name}_count{_fmt_labels(self.label_names, key)} {self._totals.get(key, 0)}")
        return "\n".join(lines)

    def p95(self, **labels) -> float:
        """近似 P95：取首个累积计数 >= 95% 的桶上界（桶精度内可复现，够验收用）。"""
        key = tuple(labels.get(n, "") for n in self.label_names)
        counts = self._counts.get(key)
        total = self._totals.get(key, 0)
        if not counts or total == 0:
            return 0.0
        threshold = 0.95 * total
        for b, c in zip(self.buckets, counts, strict=False):
            if c >= threshold:
                return b
        return math.inf


class Registry:
    def __init__(self) -> None:
        self._collectors: list = []

    def counter(self, name: str, help: str, labels: tuple[str, ...] = ()) -> Counter:
        c = Counter(name, help, labels)
        self._collectors.append(c)
        return c

    def gauge(self, name: str, help: str, labels: tuple[str, ...] = ()) -> Gauge:
        g = Gauge(name, help, labels)
        self._collectors.append(g)
        return g

    def histogram(
        self,
        name: str,
        help: str,
        labels: tuple[str, ...] = (),
        buckets: tuple[float, ...] = Histogram.DEFAULT_BUCKETS,
    ) -> Histogram:
        h = Histogram(name, help, labels, buckets)
        self._collectors.append(h)
        return h

    def render(self) -> str:
        blocks = [c.render() for c in self._collectors]
        return "\n".join(blocks) + ("\n" if blocks else "")


DEFAULT_REGISTRY = Registry()


def default_metrics() -> dict[str, object]:
    """全服务共用的标准指标名（与 A1/A2/B1 计划里的 /metrics 验收项对齐）。"""
    r = DEFAULT_REGISTRY
    return {
        "requests_total": r.counter("hermes_requests_total", "HTTP 请求总数", ("path", "status")),
        "refusals_total": r.counter("hermes_refusals_total", "拒答次数", ("reason",)),
        "tool_errors_total": r.counter("hermes_tool_errors_total", "工具/执行器错误数", ("code",)),
        "sql_latency_ms": r.histogram(
            "hermes_sql_latency_ms", "SQL 执行耗时(ms)",
            buckets=(1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000),
        ),
        "request_latency_ms": r.histogram(
            "hermes_request_latency_ms", "端到端请求耗时(ms)",
            buckets=(10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000),
        ),
        "dead_letters_open": r.gauge("hermes_dead_letters_open", "未处理死信数"),
    }
