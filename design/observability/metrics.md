# 指标契约（metrics）

- 事实来源：`platform/hermes_platform/metrics.py`、`services/portal/portal/app.py`、`services/copilot/hermes_copilot/observability.py`、`services/copilot/hermes_copilot/api/main.py`、`services/ingest/hermes_ingest/api/main.py`、`ops/alerts.yml`。
- 暴露格式：Prometheus 文本格式（`text/plain; version=0.0.4; charset=utf-8`），由 `hermes_platform.metrics.Registry.render()` 生成。
- 采集边界：Grafana/Prometheus 仅设计未部署；当前采集端就是各服务 `GET /metrics`（admin 专属）+ 离线快照交给 `scripts/check_alerts.py` 校验。

## 1. 指标总表（源码中真实存在）

| 指标名 | 类型 | 标签（顺序即注册顺序） | 暴露端 / 注册位置 | 语义与采集点 | 告警/面板用途 |
|---|---|---|---|---|---|
| `hermes_requests_total` | Counter | `path`, `status` | portal `create_app`（`portal/app.py`）；copilot `copilot_metrics`（`observability.py`）；ingest `create_ingest_app`（`ingest/.../api/main.py`） | 每个 HTTP 请求结束计数一次，`status` 为字符串状态码（如 `"200"`、`"403"`、`"500"`） | 5xx 占比、QPS、拒答率分母 |
| `hermes_refusals_total` | Counter | `reason` | copilot `copilot_metrics`；ingest `create_ingest_app` | Copilot 拒答计数；`reason` 由调用点传入（如 `OUT_OF_SCOPE`，`composer` 拒答原因；缺省 `UNKNOWN`） | 拒答率告警；按拒答原因下钻 |
| `hermes_tool_errors_total` | Counter | `code` | copilot `copilot_metrics`；ingest `create_ingest_app` | 工具/执行器错误计数；copilot 由 `record_error(metrics, code)` 写入 `exc.code` 或 `UNKNOWN`；ingest 在 403/参数/校验异常处理中写入 `exc.code` 或 `INVALID_PARAM` | 工具错误告警；按错误码分类 |
| `hermes_sql_latency_ms` | Histogram | 无业务标签；输出 `_bucket{le="…"}`、`_sum`、`_count` | copilot `copilot_metrics`；ingest `create_ingest_app` | 只读 SQL / 只读查询耗时（毫秒）；桶边界 `(1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000)`；copilot 由 `sql_exec` span 的 `latency_histogram` 观测，ingest 由 `_run_query` 观测 | SQL P95 告警；慢查询定位 |
| `hermes_request_latency_ms` | Histogram | 无业务标签；输出 `_bucket{le="…"}`、`_sum`、`_count` | portal / copilot / ingest 三端均注册 | 端到端请求耗时（毫秒）；桶边界 `(10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000)` | 请求 P95 告警；性能基线 |
| `hermes_dead_letters_open` | Gauge | 无 | ingest `create_ingest_app`（`dead_letters_open`） | 未处理死信数；启动时由 `dlq.count_open()` 写入，`/metrics` 读取前与 `/ops/replay` 后刷新 | 死信积压告警 |
| `hermes_portal_logins_total` | Counter | `result` | portal `create_app`（`logins_total`） | 登录尝试次数；成功写 `result="success"`，凭证失败写 `result="failure"` | 登录成功/失败趋势、异常爆破排查 |
| `hermes_portal_active_sessions` | Gauge | 无 | portal `create_app`（`active_sessions`） | 进程内活跃会话近似值；当前实现仅在登录成功时 `+1`（进程重启归零；登出未扣减，属已知近似口径） | 会话规模参考，不作为计费/合规依据 |
| `hermes_up` | Gauge | 无 | portal `create_app`；ingest `create_ingest_app` | 服务存活标记，初始化时 `set(1)`（`1=up`）；注意 copilot 当前未注册 `hermes_up` | 存活面板；服务对比 |
| `hermes_ingest_announcements` | Gauge | 无 | ingest `create_ingest_app`（`announcements`） | 公告总数；启动时与 `/metrics` 读取前由 `SELECT COUNT(*) FROM announcements` 刷新 | 采集规模面板 |
| `hermes_ingest_positions` | Gauge | 无 | ingest `create_ingest_app`（`positions`） | 岗位总数；同上由 `positions` 表统计刷新 | 采集规模面板 |
| `hermes_ops_replays_total` | Counter | 无 | ingest `create_ingest_app`（`ops_replays_total`） | `POST /ops/replay` 执行总次数 | 运维操作面板/审计对账 |
| `hermes_ops_reindex_total` | Counter | 无 | ingest `create_ingest_app`（`ops_reindex_total`） | `POST /ops/reindex` 执行总次数 | 运维操作面板/审计对账 |
| `hermes_dbt_tests_failed` | Gauge（规则约定） | 无（按 `ops/alerts.yml`） | **仅配置**：`ops/alerts.yml` 的 `DBT_TESTS_FAILED` 引用；仓库暂无导出器（`docs/runbook-alerts.md` §5 已标待接入） | 约定为 dbt schema/singular 测试失败数；**待建**：由 dbt 构建任务/CI 写入快照 | dbt 告警输入（导出器未接入前该规则为 `NO_DATA`） |

> 说明：`platform/hermes_platform/metrics.py` 的 `default_metrics()` 定义 6 个标准指标（前 6 个的上游模板），各服务实际注册时按自身需要重新注册；`copilot_metrics()` 注册 5 个（无 `dead_letters_open`、无 `hermes_up`）。

## 2. 服务 × 指标矩阵（当前源码事实）

| 服务 | `/metrics` 鉴权 | 已注册的 `hermes_*` 指标 |
|---|---|---|
| portal（`services/portal/portal/app.py`） | 需 admin 会话（`Permission.ADMIN` + `Role.ADMIN`）；未登录 401，越权 403 | `hermes_requests_total`、`hermes_request_latency_ms`、`hermes_portal_logins_total`、`hermes_portal_active_sessions`、`hermes_up`（共 5） |
| copilot（`services/copilot/hermes_copilot/api/main.py`） | 需 `X-Hermes-Role: admin`；缺头 401，非 admin 403 | `hermes_requests_total`、`hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`（共 5） |
| ingest（`services/ingest/hermes_ingest/api/main.py`） | 需 `X-Hermes-Role: admin`；缺头 401，非 admin 403 | `hermes_requests_total`、`hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`、`hermes_dead_letters_open`、`hermes_up`、`hermes_ingest_announcements`、`hermes_ingest_positions`、`hermes_ops_replays_total`、`hermes_ops_reindex_total`（共 11） |
| warehouse / plugins_kb / audio_analyzer | 当前无 `hermes_*` `/metrics` 端点 | 无（待建；audio_analyzer 控制台仅有 `/healthz` 与 `/api/selftest`） |

**跨服务收集注意**：单看 portal 的 `/metrics` 只有 5 个指标（无拒答/工具错误/SQL/死信），对 portal 单独跑全量 `ops/alerts.yml` 会出现 5 条 `NO_DATA`，属预期（见 `docs/runbook-alerts.md` §4.4）；要评估全部 7 条规则需合并三端快照，或分别评估后汇总。

## 3. 标签与基数契约

| 标签 | 出现指标 | 允许值 / 归一规则 | 禁止 |
|---|---|---|---|
| `path` | `hermes_requests_total` | portal 中间件把 `/store/products/`、`/store/orders/`、`/store/mock-pay/`、`/store/download/`、`/admin/orders/`、`/cases/` 前缀后的 id 段归一为 `{id}`；其余取 `request.url.path`。copilot/ingest 当前直接取 `request.url.path` | 禁止把 query string、token、订单号（未归一）、用户输入放入 `path`；新增带参路由必须同步归一 |
| `status` | `hermes_requests_total` | 数字状态码字符串，如 `"200"`、`"302"`、`"400"`、`"401"`、`"403"`、`"404"`、`"422"`、`"500"` | 禁止写 `"error"` 等非状态码枚举 |
| `reason` | `hermes_refusals_total` | 拒答原因枚举（调用点写入；现有如 `OUT_OF_SCOPE`，缺省 `UNKNOWN`；手册口径含 `NO_EVIDENCE` / `OUT_OF_SCOPE` / `PERMISSION_DENIED`） | 禁止写问题原文、用户输入 |
| `code` | `hermes_tool_errors_total` | 平台错误码：`HermesError.code` 子类值（如 `INVALID_PARAM`）或异常 `code` 属性，缺省 `UNKNOWN`；手册示例含 `INVALID_PARAM` / `SQL_TIMEOUT` / `SQL_FORBIDDEN` | 禁止写异常堆栈、SQL 原文 |

直方图实现细节（下游断言/查询必须知道）：
- 每个无标签 Histogram 也会输出零值样本（`render()` 对空标签集合生成全零桶），因此 `# TYPE` 与样本行总是存在。
- `_bucket` 的 `le` 使用 `%g` 格式（如 `le="1"`、`le="2500"`），最后一桶 `le="+Inf"`。
- 带标签 Counter 在无事件时只输出 `# HELP` / `# TYPE`、不输出样本行；`check_alerts.py` 对 `# TYPE` 已声明但无样本的 Counter 按 `0` 计算（`counter_sum`）或按 `0` 分子计算（`ratio_metrics`），不判 `NO_DATA`。

## 4. 文本暴露示例（结构模板）

```text
# HELP hermes_requests_total HTTP 请求总数
# TYPE hermes_requests_total counter
hermes_requests_total{path="/ask",status="200"} 6.0
# HELP hermes_refusals_total 拒答次数
# TYPE hermes_refusals_total counter
hermes_refusals_total{reason="OUT_OF_SCOPE"} 1.0
# HELP hermes_tool_errors_total 工具/执行器错误数
# TYPE hermes_tool_errors_total counter
hermes_tool_errors_total{code="INVALID_PARAM"} 1.0
# HELP hermes_sql_latency_ms SQL 执行耗时(ms)
# TYPE hermes_sql_latency_ms histogram
hermes_sql_latency_ms_bucket{le="1"} 5
hermes_sql_latency_ms_bucket{le="+Inf"} 5
hermes_sql_latency_ms_sum 2.5
hermes_sql_latency_ms_count 5
# HELP hermes_dead_letters_open 未处理死信数
# TYPE hermes_dead_letters_open gauge
hermes_dead_letters_open 0
# HELP hermes_up 服务存活（1=up）
# TYPE hermes_up gauge
hermes_up 1
```

## 5. 变更与扩展约束（下游开发）

- 新增指标必须：① 在对应服务 `create_*` 内通过 `Registry` 注册；② 在本文总表补行（名称/类型/标签/语义）；③ 若配套告警，在 `ops/alerts.yml` 增加规则并在 `docs/runbook-alerts.md` 补处置步骤；④ 不得重命名已有指标或改变已有标签键顺序。
- 不得把 `request_id`、`order_no`、`token`、`question` 设为标签值；如需按请求关联，走 `request_id` 日志/审计，不走指标标签。
- 采集端（Prometheus 抓取、鉴权、TLS、多实例聚合）不在本仓库部署；各服务 `/metrics` 的 admin 鉴权与本地 CLI 评估（`scripts/check_alerts.py`）才是当前验收面。
