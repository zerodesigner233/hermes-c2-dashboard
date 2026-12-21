# 仪表盘字段草案（dashboards）

- 状态：**仅字段草案，不部署**。仓库不启动 Grafana/Prometheus 服务（`docker-compose.yml` 只有 postgres 与 portal）；**Grafana/Prometheus 仅设计未部署；告警以 `scripts/check_alerts.py` 本地校验**。
- 输入：`design/observability/metrics.md` 中真实存在的 `hermes_*` 指标、`ops/alerts.yml` 的 7 条规则、`scripts/check_alerts.py` 的本地输出。
- 用途：外部 Grafana/Prometheus 落地时，按本清单建面板；字段名与 PromQL 可直接被下游 provisioning/JSON 转换器引用。注意所有 `hermes_*` 指标来自各服务 admin 专属 `/metrics`，抓取凭据/角色头由外部抓取器配置（`X-Hermes-Role: admin` 或 portal admin 会话），不在本仓库实现。

## 1. 面板字段 Schema（草案，固定字段名）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `panel_id` | string | 是 | 面板唯一 id（稳定，不随排序变化），如 `http.request.p95` |
| `title` | string | 是 | 面板标题（中文可读） |
| `type` | string | 是 | Grafana 面板类型：`stat` / `timeseries` / `bargauge` / `table` |
| `datasource_uid` | string | 是 | 数据源占位符，统一 `prometheus-design-only`（未部署） |
| `targets` | array | 是 | 查询列表，元素：`ref_id`（`A`/`B`…）、`expr`（PromQL）、`legend_format`（图例） |
| `unit` | string | 是 | `ms` / `reqps` / `percent` / `short` / `none` |
| `thresholds` | array | 否 | 元素：`value`（number）、`color`（`green`/`yellow`/`red`）；与 `ops/alerts.yml` 阈值对齐时在 `description` 注明告警 id |
| `alert_ids` | array | 否 | 关联的 `ops/alerts.yml` 告警 id 列表（仅文档映射，不是 Grafana 告警配置） |
| `description` | string | 是 | 口径说明、指标来源服务、已知限制 |
| `grid_pos` | object | 否 | `{h, w, x, y}` 布局草案（Grafana 24 列栅格） |

> 不生成 Grafana provisioning YAML、不改 `docker-compose.yml`、不新增部署文件；若未来部署，datasource 与告警路由另行设计（待建）。

## 2. 面板清单

### 2.1 服务健康概览（row：`hermes / overview`）

| panel_id | title | type | targets（expr / legend） | unit | thresholds | alert_ids | description |
|---|---|---|---|---|---|---|---|
| `svc.up` | 服务存活 | stat | `A: hermes_up / {{instance}}` | none | `0=red, 1=green` | — | 仅 portal 与 ingest 暴露 `hermes_up`；copilot 未注册该指标，需以 `/healthz` 或外部 `up` 目标补充（待建） |
| `svc.metrics.present` | 关键指标是否存在 | table | `A: count({__name__=~"hermes_.*"}) by (__name__)` | short | — | — | 用于检查抓取端是否采到各服务指标；不用于业务判断 |
| `svc.portal.sessions` | Portal 活跃会话（近似） | stat | `A: hermes_portal_active_sessions` | short | — | — | 进程内近似计数，仅登录成功 `+1`，登出未扣减，重启归零 |
| `svc.portal.logins` | Portal 登录尝试 | timeseries | `A: sum(rate(hermes_portal_logins_total{result="success"}[5m])) / 成功`；`B: sum(rate(hermes_portal_logins_total{result="failure"}[5m])) / 失败` | reqps | — | — | `result` 取值 `success`/`failure`（源码 `portal/app.py`） |

### 2.2 HTTP 流量与延迟（row：`hermes / http`）

| panel_id | title | type | targets（expr / legend） | unit | thresholds | alert_ids | description |
|---|---|---|---|---|---|---|---|
| `http.rps` | 请求速率 | timeseries | `A: sum(rate(hermes_requests_total[5m])) by (path) / {{path}}` | reqps | — | — | 三端均暴露；`path` 已按各服务规则归一（copilot/ingest 传原始路径，基数受路由数量约束） |
| `http.5xx.ratio` | HTTP 5xx 占比 | stat | `A: sum(rate(hermes_requests_total{status=~"5.."}[5m])) / sum(rate(hermes_requests_total[5m]))` | percent | `0.02=yellow, 0.05=red` | `HIGH_5XX_ERROR_RATE` | 规则阈值 2%（`ratio_by_label`，离线脚本 `min_total=1`，生产建议提高至 ≥20） |
| `http.status.codes` | 状态码分布 | timeseries | `A: sum(rate(hermes_requests_total[5m])) by (status) / {{status}}` | reqps | — | — | 定位 401/403/422/5xx 波动 |
| `http.request.p95` | 端到端请求 P95 | stat / timeseries | `A: histogram_quantile(0.95, sum(rate(hermes_request_latency_ms_bucket[5m])) by (le))` | ms | `2500=yellow, 3000=red` | `HIGH_REQUEST_P95_LATENCY` | 直方图桶无 3000 边界（到 2500 后为 5000），P95 显示为桶上界近似；规则阈值 `> 3000ms` |
| `http.request.p95.by_path` | 按路径请求 P95 | timeseries | `A: histogram_quantile(0.95, sum(rate(hermes_request_latency_ms_bucket[5m])) by (le, path)) / {{path}}` | ms | — | `HIGH_REQUEST_P95_LATENCY` | 仅当抓取端保留直方图标签时可用；当前 Histogram 无业务标签，标签维度按抓取目标区分（示例按 `instance`） |

> 口径提示：`hermes_request_latency_ms` 当前 Histogram 无业务标签（无 `path`），上表 `by (le, path)` 仅在抓取/relabel 层补充目标标签时成立；默认用 `by (le)`（全局聚合）或 `by (le, instance)`（按服务/实例）。

### 2.3 Copilot 质量与 SQL（row：`hermes / copilot`）

| panel_id | title | type | targets（expr / legend） | unit | thresholds | alert_ids | description |
|---|---|---|---|---|---|---|---|
| `copilot.refusal.rate` | Copilot 拒答率（/ask） | stat | `A: sum(rate(hermes_refusals_total[15m])) / sum(rate(hermes_requests_total{path="/ask"}[15m]))` | percent | `0.30=red` | `HIGH_REFUSAL_RATE` | 规则窗口 15m，阈值 30%；分子来自 `hermes_refusals_total`，分母仅统计 `path="/ask"` |
| `copilot.refusal.by_reason` | 拒答原因分布 | timeseries | `A: sum(rate(hermes_refusals_total[5m])) by (reason) / {{reason}}` | reqps | — | `HIGH_REFUSAL_RATE` | `reason` 低基数枚举（如 `OUT_OF_SCOPE`、缺省 `UNKNOWN`；手册口径含 `NO_EVIDENCE`/`PERMISSION_DENIED`） |
| `copilot.sql.p95` | SQL 执行 P95 | stat | `A: histogram_quantile(0.95, sum(rate(hermes_sql_latency_ms_bucket[5m])) by (le))` | ms | `1000=red` | `HIGH_SQL_P95_LATENCY` | 桶边界 `(1..5000)`，规则阈值 `> 1000ms`，端到端 3s SLA 的早期预警 |
| `copilot.tool.errors` | 工具/执行器错误 | timeseries | `A: sum(increase(hermes_tool_errors_total[5m])) by (code) / {{code}}` | short | `0=green, 1=red` | `HIGH_TOOL_ERROR_COUNT` | 按错误码 `code` 分类（`INVALID_PARAM`/`SQL_TIMEOUT`/`SQL_FORBIDDEN`/`UNKNOWN` 等） |
| `copilot.requests.5xx` | Copilot 5xx | timeseries | `A: sum(rate(hermes_requests_total{status=~"5.."}[5m])) / 5xx` | reqps | — | `HIGH_5XX_ERROR_RATE` | 结合日志/审计按 `request_id` 定位 |

### 2.4 数据线与运维（row：`hermes / ingest & data`）

| panel_id | title | type | targets（expr / legend） | unit | thresholds | alert_ids | description |
|---|---|---|---|---|---|---|---|
| `ingest.dlq.open` | 未处理死信数 | stat | `A: hermes_dead_letters_open` | short | `0=green, 1=red` | `DEAD_LETTERS_OPEN` | 规则阈值 `> 0`；`/metrics` 与 `/ops/replay` 后刷新，修复后确认归零 |
| `ingest.counts` | 公告/岗位总数 | timeseries | `A: hermes_ingest_announcements / 公告`；`B: hermes_ingest_positions / 岗位` | short | — | — | 仅 ingest 暴露的 Gauge |
| `ingest.ops` | 运维操作次数 | timeseries | `A: increase(hermes_ops_replays_total[1h]) / 死信重放`；`B: increase(hermes_ops_reindex_total[1h]) / 重建索引` | short | — | — | 对应 `POST /ops/replay`、`POST /ops/reindex`，均写审计 |
| `data.dbt.tests.failed` | dbt 测试失败数 | stat | `A: hermes_dbt_tests_failed` | short | `0=green, 1=red` | `DBT_TESTS_FAILED` | **待接入**：指标仅规则约定，源码暂无导出器；无样本时面板显示 No data、离线脚本判 `NO_DATA`，不得误判为 0 通过 |
| `ingest.http.5xx` | Ingest 5xx 占比 | stat | `A: sum(rate(hermes_requests_total{status=~"5.."}[5m])) / sum(rate(hermes_requests_total[5m]))` | percent | `0.02=yellow, 0.05=red` | `HIGH_5XX_ERROR_RATE` | 与 Copilot/Portal 同规则 |

## 3. 面板落地约束（给后续实现）

1. 面板只查询 `metrics.md` 中已列出的指标；新增面板引用新指标前必须先更新指标契约与注册源码。
2. `alert_ids` 只是文档映射；实际告警判定仍以 `ops/alerts.yml` + `scripts/check_alerts.py` 为准，不在 Grafana 侧另设一套阈值。
3. 当前不部署 Grafana/Prometheus，不提交 dashboard JSON 到运行目录；若未来落地 Grafana，建议以本清单的 `panel_id` 作为 provisioning 文件的一对一键，并补 `schemaVersion`/`uid`/`refresh`（待建设计）。
4. 已知缺口面板显式标注：`hermes_up` 缺 copilot；`hermes_dbt_tests_failed` 无导出器；`hermes_portal_active_sessions` 为近似值；日志/链路后端（Loki/Tempo）未接入，面板不提供 span/日志跳转链接。
