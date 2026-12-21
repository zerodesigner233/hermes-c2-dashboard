# 链路追踪契约（tracing）

- 事实来源：`services/copilot/hermes_copilot/observability.py`、`services/copilot/hermes_copilot/api/main.py`、`platform/hermes_platform/logging.py`。
- 范围：Copilot `/ask` 请求内的四段 span 与 `ask.trace` 汇总日志。追踪落地为 **本地 JSON 日志 + 可选 exporter 钩子**，不部署 Jaeger/Tempo/OpenTelemetry Collector/Langfuse 服务；Grafana/Prometheus 仅设计未部署，告警以 `scripts/check_alerts.py` 本地校验。

## 1. Span 名称枚举（写死，不得改名）

| 常量 | 值 | 顺序（`SPAN_ORDER`） | 起点/终点（`api/main.py` `_ask_core`） | 关键字段（`Span.set()`） |
|---|---|---|---|---|
| `SPAN_ROUTE` | `route` | 1 | 规则路由 `route(question)`：识别模板/追问/超范围 | `template_id`（命中模板时） |
| `SPAN_TOOL_CALL` | `tool_call` | 2 | 参数校验 `validate_params_strict` + 持有 `sql_exec` 子段 | `template_id`, `param_keys`（排序后的参数名列表）, `row_count` |
| `SPAN_SQL_EXEC` | `sql_exec` | 3 | 只读 SQL 执行 `executor.execute(spec, params)` | `template_id`, `row_count`, `truncated`；并向 `hermes_sql_latency_ms` 直方图观测 `duration_ms` |
| `SPAN_COMPOSE` | `compose` | 4 | 答案拼装/引用校验/拒答 `compose_answer` 或 `refuse` | `template_id`, `refusal`, `refusal_reason`, `citation_count`, `truncated` |

实现常量位于 `hermes_copilot/observability.py`：
```python
SPAN_ROUTE = "route"
SPAN_TOOL_CALL = "tool_call"
SPAN_SQL_EXEC = "sql_exec"
SPAN_COMPOSE = "compose"
SPAN_ORDER = (SPAN_ROUTE, SPAN_TOOL_CALL, SPAN_SQL_EXEC, SPAN_COMPOSE)
```

## 2. 两类输出记录

### 2.1 `span.end`（每段 span 结束时一条 JSON 日志）

`span(name, *, trace=None, template_id=None, latency_histogram=None, **fields)` 上下文管理器在 `finally` 中计算耗时并调用 `_emit("span.end", payload)`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `event` | string | 固定 `"span.end"` |
| `request_id` | string | `trace.request_id`，为空回退 `get_request_id()`；无上下文时为 `"-"` |
| `span` | string | 四段枚举之一：`route` / `tool_call` / `sql_exec` / `compose` |
| `duration_ms` | number | `(perf_counter 差值)*1000`，保留 3 位小数 |
| `status` | string | `"ok"` 或 `"error"` |
| `template_id` | string \| null | `span.template_id or trace.template_id` |
| `error_code` | string | 仅错误时出现：异常 `code` 属性或异常类名 |
| 业务字段 | any | 通过 `span.set(...)` 写入并平铺到记录顶层（`param_keys`、`row_count`、`truncated`、`refusal`、`refusal_reason`、`citation_count`） |

异常语义：上下文内抛异常时 `sp.record_error(exc)` 置 `status="error"`、`error_code=exc.code or type(exc).__name__` 并写入 `trace.error_code`，随后重新抛出；`span.end` 仍在 `finally` 中输出。

### 2.2 `ask.trace`（一次 `/ask` 结束一条汇总）

`_ask_core` 在 `finally` 调用 `trace.emit()` 输出 `event="ask.trace"`，payload（`SpanTrace.payload()`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `event` | string | 固定 `"ask.trace"` |
| `request_id` | string | 请求关联 id |
| `template_id` | string \| null | 本次命中的模板 id |
| `spans` | object | `{span_name: duration_ms}`，**仅包含实际发生的 span**，按 `SPAN_ORDER` 排序 |
| `total_ms` | number | 所有已记录 span 耗时之和（保留 3 位小数） |
| `error_code` | string \| null | 第一个记录的错误码（由 `Span.record_error` 写入 `trace.error_code`） |
| `refusal_reason` | string \| null | 拒答原因（由 `compose` span 的 `refusal_reason` 写入） |

`_emit` 同时构造 `record = {"event": event, **body}` 分发给所有已注册 exporter；exporter 抛错只记录 `observability.exporter_error` 警告，不影响主流程。

## 3. 典型路径与 span 组合

| 场景 | route | tool_call | sql_exec | compose | 审计事件 |
|---|---|---|---|---|---|
| 结构化/原文正常回答 | ✓ | ✓ | ✓（内嵌于 tool_call 期间，观测 SQL 直方图） | ✓ | `ask.answered` |
| 命中模板但 compose 拒答（如无证据） | ✓ | ✓ | ✓ | ✓（`refusal=true`，带 `refusal_reason`） | `ask.refused` |
| 完全超范围（`decision.template_id is None`） | ✓ | — | — | ✓（`refusal_reason="OUT_OF_SCOPE"`，`refusal=true`） | `ask.refused` |
| 缺槽位追问（`needs_clarification`） | ✓ | — | — | — | `ask.clarified` |
| 参数/执行错误 | ✓（如已完成路由） | ✓（异常则 `status="error"`） | 视发生位置 | 视发生位置 | `ask.error` + `hermes_tool_errors_total{code}` |

## 4. Exporter 钩子契约（可选扩展）

| 符号 | 签名/行为 | 约束 |
|---|---|---|
| `register_exporter(exporter)` | 注册对象：有 `.export(record)` 方法，或本身为 callable；重复注册去重 | 模块本身不 import langfuse/OTel；由部署方自行适配 |
| `unregister_exporter(exporter)` | 移除已注册 exporter | — |
| `CallableExporter(sink)` | 将 `export(record)` 委托给 `sink(record)` | 适配本地/测试 sink |
| `record` 结构 | `{"event": "span.end" \| "ask.trace", ...payload}`，不含 `ts`/`level`/`logger` | exporter 不得假设 `ts` 存在；需要时间戳时自行打点 |

当前示例与测试可由下游直接引用：`hermes_copilot.observability` 的 `SpanTrace`、`span`、`register_exporter`、`SPAN_ORDER`。示例输出：

```json
{"event":"ask.trace","request_id":"a1b2c3d4e5f6","template_id":"T01","spans":{"route":0.21,"tool_call":2.45,"sql_exec":1.98,"compose":0.63},"total_ms":3.29,"error_code":null,"refusal_reason":null}
```

## 5. 下游约束与缺口

- **不得重命名** `route` / `tool_call` / `sql_exec` / `compose` 或改变 `SPAN_ORDER`；新增阶段只能追加，并同步更新本文与面板/日志断言。
- `span()` 对空名/非字符串名抛 `ValueError("span 名字不能为空")`（负向用例：`span("")` 必须拒绝）。
- 耗时单位统一为毫秒（number）；`sql_exec` 的 `latency_histogram` 直接观测毫秒值到 `hermes_sql_latency_ms`。
- 缺口（待建）：无跨进程/跨服务 W3C `traceparent` 传播；span 不持久化到链路后端；portal / ingest 未接四段 span（ingest 仅有 `http.request` 日志与 SQL 直方图）。Grafana/Prometheus 仅设计未部署，告警以 `scripts/check_alerts.py` 本地校验。
