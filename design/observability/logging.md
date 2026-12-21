# 结构化日志契约（logging）

- 事实来源：`platform/hermes_platform/logging.py`、`services/copilot/hermes_copilot/observability.py`、`services/copilot/hermes_copilot/api/main.py`、`services/ingest/hermes_ingest/api/main.py`、`services/portal/portal/app.py`、`platform/hermes_platform/audit.py`。
- 日志部署边界：不部署 ELK/Loki；日志以 **JSON 行**写到 stderr（`logging.StreamHandler(sys.stderr)`），由运行环境自行采集。Grafana/Prometheus 仅设计未部署；告警以 `scripts/check_alerts.py` 本地校验。

## 1. 共享内核 JSON 字段（`platform/hermes_platform/logging.py`）

`JsonFormatter.format()` 固定输出以下字段（每行一个 JSON 对象，`ensure_ascii=False`）：

| 字段 | 类型 | 来源 | 说明 |
|---|---|---|---|
| `ts` | string | `datetime.now(UTC).isoformat(timespec="milliseconds")` | UTC ISO-8601 毫秒时间戳 |
| `level` | string | `record.levelname` | 标准级别：`DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL` |
| `logger` | string | `record.name` | 调用方通过 `get_logger(name)` 传入的 logger 名，约定 `hermes_<服务>.<模块>` |
| `event` | string | `record.getMessage()` | 事件名；**实现中消息字段名是 `event`，不是 `msg`**（brief 里的「msg」对应本字段，下游解析必须读 `event`） |
| `request_id` | string | `request_id_var.get()`（contextvar） | 请求关联 id；未设置上下文时为 `"-"` |
| `extra_fields.*` | any | `record.extra_fields` | 扁平合并到顶层（可能覆盖同名键）；业务字段按 snake_case 平铺，不嵌套 |

标准输出示例（`span.end`）：

```json
{"ts":"2026-12-21T08:00:00.123+00:00","level":"INFO","logger":"hermes_copilot.observability","event":"span.end","request_id":"a1b2c3d4e5f6","span":"sql_exec","duration_ms":1.234,"status":"ok","template_id":"T01","row_count":12,"truncated":false}
```

注意：`JsonFormatter` 先写固定字段，再 `payload.update(extra)`；因此业务 `extra_fields` 若包含 `level`/`event`/`request_id` 等键会覆盖固定字段。下游新增日志点禁止覆盖固定键。

## 2. 编程接口与 request_id 传播

| 接口 | 行为 | 约束 |
|---|---|---|
| `get_logger(name="hermes", level=logging.INFO)` | 幂等挂载带 `JsonFormatter` 的 stderr handler（`handler._hermes_json = True`），`propagate=False` | 服务必须 import 共享内核，不得自行配置 handler 或复制 `logging.py` |
| `BoundLogger(logger, **bound)` | `bind(**kw)` 返回新绑定；`debug/info/warning/error(event, **kw)` 把 bound + kw 放入 `extra_fields` | 推荐各服务模块级 `_log = BoundLogger(get_logger("hermes_<svc>.<module>"))` |
| `request_context(rid)` | 上下文管理器：设置 contextvar `hermes_request_id`，退出恢复 token | 中间件内用 `with request_context(rid):` 包住 `call_next` |
| `set_request_id(rid)` / `get_request_id()` | 直接设置/读取 contextvar，默认 `"-"` | 异步/线程切换后需重新显式设置 |

request_id 生成/传播现状：
- **copilot**（`api/main.py` `_ObsMiddleware`）：`rid = uuid.uuid4().hex[:12]`，写 `request.state.request_id`，`with request_context(rid):`，响应头 `x-request-id`，审计 `api.request`。
- **ingest**（`api/main.py` `_ObsMiddleware`）：优先取请求头 `x-request-id`（`Settings.request_id_header`）前 64 字符，缺失则 `uuid.uuid4().hex[:12]`；`with request_context(rid):`；响应头 `x-request-id`；审计 `api.request`。
- **portal**（`portal/app.py` `_ObservabilityMiddleware`）：`rid = uuid.uuid4().hex[:12]`，写 `request.state.request_id` 与响应头 `x-request-id`，并在审计记录中使用；**未调用 `request_context(rid)`**，因此 portal 若后续直接用 `get_logger` 打日志，`request_id` 会是 `"-"`——属于已识别缺口，接入日志时必须补 `request_context`。

## 3. 各服务日志点（当前源码）

| 服务 / 模块 | logger 名 | event | 级别 | 业务字段（extra_fields） | 源码位置 |
|---|---|---|---|---|---|
| copilot / observability | `hermes_copilot.observability` | `span.end` | INFO | `request_id`, `span`, `duration_ms`, `status`, `template_id`, `error_code`（仅错误时）, 以及 span 上 `set()` 的业务字段（如 `row_count` / `truncated` / `refusal` / `refusal_reason` / `citation_count` / `param_keys`） | `services/copilot/hermes_copilot/observability.py` `span()` finally 分支 |
| copilot / observability | `hermes_copilot.observability` | `ask.trace` | INFO | `request_id`, `template_id`, `spans`（按 `route/tool_call/sql_exec/compose` 顺序的耗时 map）, `total_ms`, `error_code`, `refusal_reason` | `SpanTrace.emit()` |
| copilot / observability | `hermes_copilot.observability` | `observability.exporter_error` | WARNING | `error`（`repr(exc)[:160]`） | `_export()` 异常兜底 |
| ingest / api | `hermes_ingest.api` | `http.request` | INFO | `method`, `path`, `status`, `elapsed_ms` | `_ObsMiddleware.dispatch()` |
| ingest / api | `hermes_ingest.api` | `ops.replay` | INFO | `actor`, `replayed_ok`, `replayed_failed`, `before_open`, `after_open` | `POST /ops/replay` |
| ingest / api | `hermes_ingest.api` | `ops.reindex` | INFO | `actor`, `announcements`, `positions` | `POST /ops/reindex` |
| portal | — | — | — | 当前无 `get_logger` 调用（仅审计与指标） | `services/portal/portal/app.py` |
| warehouse / plugins_kb / audio_analyzer | — | — | — | 当前未接入 `hermes_platform.logging`（audio_analyzer Web 控制台/CLI 无 JSON 日志点） | 相应服务目录 |

### 3.1 事件命名约定（下游新增日志点必须遵守）

- 事件名格式：`<域>.<动作>`，小写入坑，如 `span.end`、`ask.trace`、`http.request`、`ops.replay`、`ops.reindex`、`auth.login_failed`（审计事件同风格）。
- `logger` 命名：`hermes_copilot.<module>` / `hermes_ingest.<module>` / `hermes_portal.<module>` / `hermes_audio_analyzer.<module>`。
- 每个日志事件都应在请求上下文内产生，使 `request_id` 可关联同一请求的响应头、审计与 span。
- 错误日志统一字段：`error_code`（错误码字符串）、`error`（短消息，≤160 字符）；不输出完整堆栈到业务字段（堆栈走 `exc_info` 或仅本地调试）。

## 4. 审计日志与 JSON 日志的边界

`audit_log`（SQLite，`platform/hermes_platform/audit.py`）不是 stdout 日志，不与 JSON 日志字段混用；两者通过 `request_id` 关联。

| 服务 | 审计 action（已确认源码） |
|---|---|
| portal | `auth.login_failed`、`auth.login`、`auth.logout`、`download.served`，以及 `payments.py` 内的订单/回调/退款/确认类审计 |
| copilot | `api.request`（全量中间件）、`ask.answered`、`ask.refused`、`ask.clarified`、`ask.error`、`eval.run` |
| ingest | `api.request`（全量中间件）、`ops.replay`、`ops.reindex` |

联查排障口径：给定响应头 `x-request-id`，在服务 stderr JSON 日志中过滤 `request_id == rid`，在 `audit_log` 中过滤 `request_id = rid`，在 Copilot 中再用 `event="ask.trace"` 聚合四段 span 耗时。

## 5. 敏感信息与字段限制（写死）

- 禁止出现在日志中的内容：明文密码、cookie/session token、支付签名密钥、下载 token 明文、真实订单支付凭据、完整问题原文超过 80 字符。
- 允许的问题摘要：与审计一致 `question[:80]`（仅在审计中）；JSON 日志中默认不记录 `question`，只记录 `template_id`、`refusal_reason`、`row_count` 等结构化字段。
- 业务字段值建议短标量（字符串/数字/布尔/短列表）；禁止把整个请求体或整个结果集放进日志。
- 负向自测口径（供测试/验收引用）：构造含密码/签名头的请求，检查 stderr JSON 行不包含敏感值；空 `request_id` 场景应输出 `"-"` 而非省略字段。

## 6. 缺口（待建）

- portal 未接入 `get_logger`，且未用 `request_context` 包裹中间件；后续接入时必须同时补齐，保证 portal 日志 `request_id` 非 `"-"`。
- audio_analyzer / warehouse / plugins_kb 未接入共享日志格式；接入时按本文 §1/§3.1 执行。
- 无集中式日志采集/检索/脱敏管道（ELK/Loki 不部署）；当前只能本地 stderr JSON 与 SQLite 审计查询。
