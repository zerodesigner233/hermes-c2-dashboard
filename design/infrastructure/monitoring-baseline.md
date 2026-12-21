# design/infrastructure/monitoring-baseline.md

## 依据

- `platform/hermes_platform/metrics.py` – `DEFAULT_REGISTRY` 与 `default_metrics()` 定义 6 个标准指标：`hermes_requests_total`、`hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`、`hermes_dead_letters_open`。
- `ops/alerts.yml` – 7 条告警规则（HIGH_REQUEST_P95_LATENCY、HIGH_5XX_ERROR_RATE、HIGH_REFUSAL_RATE、DEAD_LETTERS_OPEN、DBT_TESTS_FAILED、HIGH_SQL_P95_LATENCY、HIGH_TOOL_ERROR_COUNT）。
- `scripts/check_alerts.py` – 告警规则校验与指标匹配。
- `docker-compose.yml` – 本地服务暴露 `/metrics` 端点。
- `X-Hermes-Role` – `/metrics` 端点的访问控制（admin 专属）。
- `scripts/ci_local.py` – CI 门禁中包含契约与安全审计。

## 目标

- 列出现有 `hermes_*` 指标（`hermes_requests_total`、`hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`、`hermes_dead_letters_open`）与 `/metrics` 暴露方式。
- `hermes_request_latency_ms` 与 `hermes_sql_latency_ms` 均为 histogram 类型，bucket 配置见 `platform/hermes_platform/metrics.py`。
- 设计 Grafana 面板字段草案（仅设计，不部署）：请求 P95、5xx 错误率、拒答率、死信队列、SQL P95、工具错误计数。
- 明确 Prometheus/Grafana/SonarQube 等 v1.0 组件为「非目标/本地等价物」，生产部署待后续任务。
- 在 `design/infrastructure/monitoring-baseline.md` 中明确注明：OAuth2 / 多租户 / 计费 为「待建」。

## 迁移步骤

1. 在各服务 `/metrics` 端点输出 Prometheus 文本格式，当前由 `default_metrics()` 保证；确认 `copilot` `/metrics` 与 `ingest` `/metrics` 均为 admin 专属，访问未授权返回 403。
2. 编写 Grafana 仪表板 JSON 草案，字段与 `ops/alerts.yml` 告警名对齐：HIGH_REQUEST_P95_LATENCY（请求 P95 超 3s），HIGH_5XX_ERROR_RATE（5xx 错误率超 2%），HIGH_REFUSAL_RATE（拒答率超 30%），DEAD_LETTERS_OPEN（死信 open > 0），DBT_TESTS_FAILED（dbt tests 失败），HIGH_SQL_P95_LATENCY（SQL P95 超 1s），HIGH_TOOL_ERROR_COUNT（工具错误计数 > 0）。
3. 将 `scripts/check_alerts.py` 纳入 CI 门禁，校验指标与告警规则匹配。
4. 设计告警校验脚本调用：`python scripts/check_alerts.py --metrics <file>`，退出码 0 表示所有告警规则匹配，1 表示规则缺失或指标不匹配。

## 非目标

- 不部署 Prometheus、Grafana、Alertmanager 等监控堆栈。
- 不修改 `platform/hermes_platform/metrics.py` 的指标实现。
- 不将监控配置文件提交至生产环境。
- 不使用 Kubernetes Helm Chart 部署监控组件。
