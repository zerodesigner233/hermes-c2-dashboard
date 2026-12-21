# hermes 可观测性设计（SDLC-11）

- 任务：`SDLC-11`（W9 / S2，架构设计泳道）
- 依赖：`SDLC-05`（`requirements/mvp-boundary.md`、`requirements/enterprise-requirements.md`，对应 NFR-16 / NFR-17）
- 范围：只出可观测性契约文档（指标 / 日志 / 链路 / 告警 / 面板字段草案），**不写实现代码、不改业务服务**。
- 状态口径：本文引用的指标、日志字段、span 名称、告警规则均来自仓库现有源码/配置；未实现能力显式标「待建」。

> **部署边界**：Grafana/Prometheus 仅设计未部署；告警以 `scripts/check_alerts.py` 本地校验（读取 Prometheus 文本 `/metrics`，按 `ops/alerts.yml` 规则评估，退出码 0/1/2）。OpenTelemetry/Langfuse 不作为硬依赖（仅保留可选 exporter 钩子）；ELK/Loki 日志采集不部署。

## 1. 文档索引

| 文档 | 主题 | 事实来源（源码/配置） | 下游用法 |
|---|---|---|---|
| [`metrics.md`](metrics.md) | 指标契约：指标名 / 类型 / 标签 / 采集端 / 错误码与基数约束 | `platform/hermes_platform/metrics.py`、`services/portal/portal/app.py`、`services/copilot/hermes_copilot/observability.py`、`services/ingest/hermes_ingest/api/main.py` | 新增 `/metrics`、面板查询、告警规则直接引用指标名与标签 |
| [`logging.md`](logging.md) | 结构化 JSON 日志字段、request_id 传播、各服务日志点与审计事件 | `platform/hermes_platform/logging.py`、`services/copilot/hermes_copilot/observability.py`、`services/ingest/hermes_ingest/api/main.py`、`services/portal/portal/app.py` | 服务打日志统一走 `hermes_platform.logging`，字段名写死 |
| [`tracing.md`](tracing.md) | Copilot 四段 span（`route` / `tool_call` / `sql_exec` / `compose`）与 `ask.trace` | `services/copilot/hermes_copilot/observability.py`、`services/copilot/hermes_copilot/api/main.py` | 采样、导出器、链路排障与回归断言直接引用 span 枚举 |
| [`alerts.md`](alerts.md) | 7 条告警规则原文、阈值、评估语义与 `scripts/check_alerts.py` 校验方式 | `ops/alerts.yml`、`scripts/check_alerts.py`、`docs/runbook-alerts.md` | 告警规则/阈值变更与值班手册对齐；离线验收使用同一脚本 |
| [`dashboards.md`](dashboards.md) | Grafana 面板字段草案（只给字段与查询表达式，不部署） | 上述指标 + `ops/alerts.yml` + `scripts/check_alerts.py` | 外部 Grafana 接入时的面板清单与 PromQL 起点 |

## 2. 现状（仓库已存在）

| 能力 | 现状 | 证据路径 |
|---|---|---|
| 共享指标库 | 最小 Prometheus 文本格式实现（`Counter` / `Gauge` / `Histogram` / `Registry`），无 `prometheus_client` 硬依赖；`# HELP` / `# TYPE` / `_bucket` / `_sum` / `_count` 均输出 | `platform/hermes_platform/metrics.py` |
| `/metrics` 端点 | portal / copilot / ingest 均暴露 `/metrics`，且均要求 admin 角色（`Permission.ADMIN` + `min_role=Role.ADMIN`），未授权 401、越权 403 | `services/portal/portal/app.py`、`services/copilot/hermes_copilot/api/main.py`、`services/ingest/hermes_ingest/api/main.py` |
| 结构化日志 | `JsonFormatter` + `request_id` contextvar + `BoundLogger`；stdout/stderr 为 JSON 行 | `platform/hermes_platform/logging.py` |
| 链路 span | Copilot `/ask` 四段 span + `ask.trace` 汇总 + 可选 exporter 钩子 | `services/copilot/hermes_copilot/observability.py` |
| 告警规则 | 7 条规则（延迟 / 5xx / 拒答率 / 死信 / dbt / SQL / 工具错误） | `ops/alerts.yml` |
| 告警评估 | 离线 CLI `scripts/check_alerts.py`，退出码 0=OK/NO_DATA、1=FIRING、2=非法输入或配置 | `scripts/check_alerts.py`、`tests/test_check_alerts.py` |
| 值班手册 | 7 条规则处置步骤、演练记录、反例表 | `docs/runbook-alerts.md` |
| 审计 | SQLite `audit_log`（与 stdout JSON 日志分离） | `platform/hermes_platform/audit.py` |

## 3. 设计原则（下游必须遵守）

1. **指标名只增不改，统一 `hermes_` 前缀**：所有服务通过 `hermes_platform.metrics.Registry` 注册，不手写 Prometheus 文本、不复制 `metrics.py`。
2. **标签低基数**：`path` 必须归一（把 id 段替换为 `{id}` 或仅保留固定路由），禁止把 `request_id`、订单号、token、自由文本作为标签值。
3. **请求关联三处统一**：响应头 `x-request-id`、JSON 日志 `request_id`、审计 `audit_log.request_id` 使用同一个值；缺省值为 `-`。
4. **日志不落敏感信息**：密码、会话 cookie、支付签名/密钥、下载 token 明文、完整问题原文不进入日志；问题摘要最长 80 字符（与现有审计一致）。
5. **告警规则与手册同源**：告警 id / name / 阈值只改 `ops/alerts.yml`，并在 `docs/runbook-alerts.md` 同步；离线校验以 `scripts/check_alerts.py` 为准。
6. **不虚标已实现**：`hermes_dbt_tests_failed` 目前只有规则约定、无源码导出器，标「待建 / 待接入」；audio_analyzer / warehouse / plugins_kb 当前未接入 `hermes_*` 指标与 `hermes_platform.logging`，不得在面板或告警中假设其存在。

## 4. 缺口与待建（不阻塞本设计）

| 缺口 | 现状 | 设计口径 / 后续 |
|---|---|---|
| Grafana + Prometheus 服务器 | **不部署**（`docker-compose.yml` 仅 postgres + portal，无 Prometheus/Grafana 服务） | 仅出 `dashboards.md` 字段草案；生产接入为待建 |
| `hermes_dbt_tests_failed` 导出器 | 规则已在 `ops/alerts.yml` 约定（Gauge），仓库无 dbt 指标导出器 | 待建：dbt 构建任务/CI 将失败测试数写入 `/metrics` 快照后再断言 |
| 跨服务链路传播 | 当前只有进程内 `request_id` + 四段 span，无 W3C `traceparent` | 待建：网关/调用方透传 trace 头 |
| portal 结构化日志 | portal 当前无 `get_logger` 日志点，依赖 `audit_log` 与 `/metrics` | 后续按 `logging.md` 接入，request_id 已由中间件写入响应头与审计 |
| audio_analyzer / warehouse / plugins_kb 可观测接入 | 无 `hermes_*` 指标注册；audio_analyzer Web 控制台仅有 `/healthz` 与 `/api/selftest` | 待建：接入时复用共享内核契约 |
| 日志收集/存储（ELK/Loki） | 不部署 | 日志输出为 JSON 行，便于后续采集器直接消费 |

## 5. 验收对照

- 交付文档：`design/observability/` 下 6 个 `.md`（README / metrics / logging / tracing / alerts / dashboards），覆盖指标、日志、链路、告警四主题。
- 真实指标引用 ≥ 9 个：`hermes_requests_total`、`hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`、`hermes_dead_letters_open`、`hermes_portal_logins_total`、`hermes_portal_active_sessions`、`hermes_up`（另含 ingest 的 4 个扩展指标；均可在源码中检索到）。
- 告警名原文引用 7/7：`ops/alerts.yml` 中全部告警（见 `alerts.md` 总表）。
- 校验命令（由 Hermes 复跑）：
  ```bash
  D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-11
  ```
- 反例/非法输入基线（`scripts/check_alerts.py`，详见 `alerts.md` 与 `docs/runbook-alerts.md` §4.5）：空 `/metrics`、仅注释、`NaN` 值、非法标签语法、注入文本（如 `DROP TABLE ...`）均返回退出码 2；越权访问 `/metrics` 由服务端 RBAC 返回 403。
