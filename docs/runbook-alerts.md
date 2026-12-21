# hermes 告警阈值与值班手册（OBS-01）

- 告警规则：`ops/alerts.yml`（7 条规则，覆盖延迟 / 可用性 / 问答质量 / 死信积压 / 数据质量 / SQL 耗时 / 工具错误）
- 评估脚本：`scripts/check_alerts.py`（读取 Prometheus `/metrics` 文本或 stdin，支持 stdout text/json 与 HTTP webhook 通知）
- 指标来源：`platform/hermes_platform/metrics.py`、`services/copilot/hermes_copilot/api/main.py`、`services/portal/portal/app.py`、`services/ingest/hermes_ingest/store.py`

## 1. 快速使用

```bash
# 评估本地 /metrics 快照（默认规则 ops/alerts.yml，人类可读 text 输出）
D:/python/python.exe scripts/check_alerts.py --metrics <file>

# JSON 输出（便于 CI / 定时任务 / 告警平台接入）
D:/python/python.exe scripts/check_alerts.py --metrics <file> --format json

# 触发告警时 POST 到 webhook（仅允许 http/https，默认超时 5s）
D:/python/python.exe scripts/check_alerts.py --metrics <file> --webhook http://127.0.0.1:9000/alerts

# 从 stdin 读取（可与 curl 组合）
curl -sf -H "X-Hermes-Role: admin" http://127.0.0.1:8000/metrics | D:/python/python.exe scripts/check_alerts.py --metrics -
```

### 退出码约定

| 退出码 | 含义 | 处理方式 |
|---|---|---|
| `0` | 所有已评估规则均未触发（`OK` 或 `NO_DATA`） | 正常，不通知 |
| `1` | 至少一条规则触发（`FIRING`） | 发送告警（stdout / webhook），按对应章节处置 |
| `2` | 输入/规则/参数非法（文件缺失、空文件、仅注释、非法样本行、`NaN`、标签语法错误、坏规则 YAML、非法 webhook URL 等） | 视为采集/配置故障，立即检查抓取任务与输入文件 |

> **说明**：当 `/metrics` 中某指标未声明（例如对 `portal` 的 `/metrics` 执行全量规则时没有 `hermes_refusals_total`），脚本将其标为 `NO_DATA` 而不误报；当带标签 Counter（如 `hermes_refusals_total`、`hermes_tool_errors_total`）已在 `# TYPE` 声明但当前无事件行时（`hermes_platform.metrics.Counter.render()` 默认行为），脚本将其计为 `0` 并判定为 `OK`。

## 2. 告警规则总表

| ID | 级别 | 指标 | 阈值 | 窗口 | 类型 | 说明 |
|---|---|---|---|---|---|---|
| `HIGH_REQUEST_P95_LATENCY` | warning | `hermes_request_latency_ms` | `> 3000ms` | `5m` | `histogram_p95` | 端到端请求 P95 延迟超 3s |
| `HIGH_5XX_ERROR_RATE` | critical | `hermes_requests_total` | `> 2.00%` | `5m` | `ratio_by_label` | HTTP 5xx 错误率超 2% |
| `HIGH_REFUSAL_RATE` | warning | `hermes_refusals_total` / `hermes_requests_total{path="/ask"}` | `> 30.00%` | `15m` | `ratio_metrics` | Copilot `/ask` 拒答率异常升高 |
| `DEAD_LETTERS_OPEN` | warning | `hermes_dead_letters_open` | `> 0` | `5m` | `gauge` | 死信队列存在未处理积压 |
| `DBT_TESTS_FAILED` | critical | `hermes_dbt_tests_failed` | `> 0` | `1m` | `gauge` | dbt schema / singular 口径测试失败 |
| `HIGH_SQL_P95_LATENCY` | warning | `hermes_sql_latency_ms` | `> 1000ms` | `5m` | `histogram_p95` | Copilot 只读 SQL P95 延迟超 1s |
| `HIGH_TOOL_ERROR_COUNT` | warning | `hermes_tool_errors_total` | `> 0` | `5m` | `counter_sum` | Copilot 工具/执行器错误数 > 0 |

## 3. 分项处置步骤

### <a id="high-request-p95-latency"></a>3.1 `HIGH_REQUEST_P95_LATENCY`（端到端请求 P95 延迟超 3s）

- **阈值 / 窗口**：`P95 > 3000ms` / `5m`（severity: `warning`）
- **定位信息**：`total_count`、`p95_bucket_le`、`overflow_count`、`overflow_pct`、`sum_ms`、`avg_ms`
- **口径注意**：`hermes_request_latency_ms` 默认桶边界为 `(10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000)` ms，不含 `3000` 桶。≥95% 请求落在 `le="2500"` 内时判定 `2500ms <= 3000ms`（不误报）；超过 5% 请求高于 `2500ms` 时桶上界跳到 `5000ms > 3000ms`（触发告警）。
- **处置步骤**：
  1. 确认触发服务（`portal` / `copilot`），结合响应头 `x-request-id` 与 `audit_log` 中 `elapsed_ms` 定位慢请求路径。
  2. 检查 `HIGH_SQL_P95_LATENCY` 是否同步触发；若 SQL 耗时高，转至 3.6 排查查询与索引。
  3. 检查主机 CPU / 内存 / 磁盘 I/O 与数据库锁等待，必要时临时限流或回滚最近发布。
- **恢复判定**：连续 2 个评估周期 P95 回到 `<= 2500ms`。

### <a id="high-5xx-error-rate"></a>3.2 `HIGH_5XX_ERROR_RATE`（HTTP 5xx 错误率超 2%）

- **阈值 / 窗口**：`5xx / total > 2.00%` / `5m`（severity: `critical`）
- **定位信息**：`numerator`、`denominator`、`rate_pct`、`top_matching_series`（按 `{path, status}` 列出前 10 高频报错路由）
- **生产建议**：规则默认 `min_total: 1` 以便离线小样本演练可触发；生产环境建议在抓取/规则覆盖层提高至 `min_total: 20` 以上以防冷启动抖动误报。
- **处置步骤**：
  1. 从 `top_matching_series` 定位具体报错路径与状态码（如 `/ask` 500、`/dashboard` 502）。
  2. 根据 `request_id` 查询对应服务日志及 `audit_log`（`action="api.request"` / `ask.error`）获取异常堆栈与错误码。
  3. 确认数据库连接/文件权限/磁盘空间；若与近期发布相关，按部署 runbook 执行回滚。
- **恢复判定**：连续 2 个评估周期 5xx 率 `<= 2.00%`。

### <a id="high-refusal-rate"></a>3.3 `HIGH_REFUSAL_RATE`（Copilot 拒答率异常升高）

- **阈值 / 窗口**：`hermes_refusals_total / hermes_requests_total{path="/ask"} > 30.00%` / `15m`（severity: `warning`）
- **定位信息**：`numerator`、`denominator`、`rate_pct`、`reasons`（按 `reason` 分布展示）
- **处置步骤**：
  1. 区分拒答原因：
     - `NO_EVIDENCE` 激增：检查 warehouse `mart_jobs_active` 行数、`data_as_of` 与 A2 FTS 索引是否空/过期。
     - `OUT_OF_SCOPE` 激增：抽检近期 `/ask` 审计日志，排查是否为异常探测流量或 `router.py` 规则回退。
     - `PERMISSION_DENIED` 激增：排查调用方角色头 `X-Hermes-Role` 或权限配置变更。
  2. 复跑评测套件确认质量基线：
     `services/copilot/hermes_copilot/eval`（golden_30 引用率 ≥80%、拒答正确率 100%、模板命中率 ≥90%）。
- **恢复判定**：拒答率回落至 `<= 30%` 且评测套件指标达标。

### <a id="dead-letters-open"></a>3.4 `DEAD_LETTERS_OPEN`（死信队列存在未处理积压）

- **阈值 / 窗口**：`hermes_dead_letters_open > 0` / `5m`（severity: `warning`）
- **定位信息**：`series_count`、`values`（未处理 `open` 死信总数）
- **处置步骤**：
  1. 列出当前 `open` 死信明细（`source` / `task_type` / `error` / `retry_count` / `last_failed_at`）：
     - 当前（`ING-02` 交付前）：通过 `IngestStore.dlq.list("open")` 或只读查询 SQLite `dead_letters WHERE status='open'`。
     - `ING-02` 交付后：使用 admin 身份调用只读排查接口并执行 `POST /ops/replay`。
  2. 根据 `error` 定位根因：上游 HTML/XLS 模板变更、网络超时、缺失必填字段等。
  3. 修复解析或确认上游恢复后，执行重放：
     `store.dlq.replay_all(handler)`（或 `ING-02` 的 `POST /ops/replay`）。
  4. 核对重放后 `status='resolved'`、`hermes_dead_letters_open == 0` 且 `audit_log` 已落记录。
- **恢复判定**：`hermes_dead_letters_open == 0`。

### <a id="dbt-tests-failed"></a>3.5 `DBT_TESTS_FAILED`（dbt tests 失败）

- **阈值 / 窗口**：`hermes_dbt_tests_failed > 0` / `1m`（severity: `critical`）
- **定位信息**：`series_count`、`values`（失败测试数）
- **处置步骤**：
  1. **立即止血**：暂停将本次构建的新 mart 快照同步给 `copilot` / `portal`，保持上一份已验证快照对外服务。
  2. 本地复现并定位失败测试：
     ```bash
     cd services/warehouse
     D:/python/Scripts/dbt.exe build --profiles-dir .
     ```
  3. 重点核查 singular 口径断言：
     - `assert_major_unlimited_vs_class_unlimited.sql`（计算机类不限 ≠ 专业不限）
     - `assert_selection_excluded_from_fresh.sql`（选聘/选调/遴选/调动不算应届）
     - `assert_criteria_matches_expected.sql`（SQL 与 `criteria.py` 一致性）
  4. 修复源数据或 SQL 后重跑 `dbt build` 直至全绿，并更新 `hermes_dbt_tests_failed` 为 `0`。
- **恢复判定**：`dbt build` 全绿且 `hermes_dbt_tests_failed == 0`。

### <a id="high-sql-p95-latency"></a>3.6 `HIGH_SQL_P95_LATENCY`（Copilot 只读 SQL P95 延迟超 1s）

- **阈值 / 窗口**：`P95 > 1000ms` / `5m`（severity: `warning`）
- **定位信息**：`total_count`、`p95_bucket_le`、`overflow_count`、`overflow_pct`、`sum_ms`、`avg_ms`
- **处置步骤**：
  1. 在 `audit_log` 中按 `sql_ms` 倒序筛选 `ask.answered` 记录，提取慢 `template_id` 与参数。
  2. 对对应 SQL 模板执行 `EXPLAIN QUERY PLAN`，排查全表扫描、缺少索引或大范围 `LIKE`。
  3. 确认 `ReadOnlyExecutor` 的 `hard_max_rows` 与 `timeout_s` 配置未被放宽。
- **恢复判定**：SQL P95 回到 `<= 1000ms`。

### <a id="high-tool-error-count"></a>3.7 `HIGH_TOOL_ERROR_COUNT`（Copilot 工具/执行器错误）

- **阈值 / 窗口**：`sum(hermes_tool_errors_total) > 0` / `5m`（severity: `warning`）
- **定位信息**：`series_count`、`nonzero`（按 `{code="..."}` 列出错误分布）
- **处置步骤**：
  1. 查看 `nonzero` 中的错误码（如 `INVALID_PARAM`、`SQL_TIMEOUT`、`SQL_FORBIDDEN`）。
  2. 在 `audit_log` 中过滤 `action="ask.error"`，结合 `request_id` 与 `template_id` 判定是恶意请求还是路由/模板缺陷。
  3. 若属代码缺陷，补充回归测试后修复。
- **恢复判定**：新增错误数为 `0`（或经确认清零窗口计数器）。

## 4. 告警演练记录（2026-12-21 实测）

演练环境：Windows PowerShell、`D:/python/python.exe`、本地 HTTP webhook mock（`http://127.0.0.1:59876/alerts`），真实调用 `hermes_copilot.api.main.create_copilot_app`、`hermes_ingest.store.IngestStore`、`portal.app.create_app` 生成 `/metrics` 文本。

### 4.1 演练一：健康基线（阈值内不误报）

原始 `/metrics` 片段（`metrics_healthy.prom`）：

```text
# HELP hermes_requests_total HTTP 请求总数
# TYPE hermes_requests_total counter
hermes_requests_total{path="/ask",status="200"} 6.0
# HELP hermes_refusals_total 拒答次数
# TYPE hermes_refusals_total counter
hermes_refusals_total{reason="OUT_OF_SCOPE"} 1.0
# HELP hermes_tool_errors_total 工具/执行器错误数
# TYPE hermes_tool_errors_total counter
...
hermes_sql_latency_ms_bucket{le="1"} 5
hermes_sql_latency_ms_count 5
hermes_request_latency_ms_bucket{le="10"} 6
hermes_request_latency_ms_count 6
# HELP hermes_dead_letters_open 未处理死信数
# TYPE hermes_dead_letters_open gauge
hermes_dead_letters_open 0
# HELP hermes_dbt_tests_failed dbt tests 失败数
# TYPE hermes_dbt_tests_failed gauge
hermes_dbt_tests_failed 0
```

判定输出（`EXIT=0`，webhook 未触发）：

```text
Alert check: source=...\metrics_healthy.prom samples=31 rules=7 firing=0 ok=7 no_data=0
------------------------------------------------------------------------
[OK     ] HIGH_REQUEST_P95_LATENCY (warning, window=5m): 10ms (rule: > 3000ms)
[OK     ] HIGH_5XX_ERROR_RATE (critical, window=5m): 0.00% (rule: > 2.00%)
[OK     ] HIGH_REFUSAL_RATE (warning, window=15m): 16.67% (rule: > 30.00%)
[OK     ] DEAD_LETTERS_OPEN (warning, window=5m): 0 (rule: > 0)
[OK     ] DBT_TESTS_FAILED (critical, window=1m): 0 (rule: > 0)
[OK     ] HIGH_SQL_P95_LATENCY (warning, window=5m): 1ms (rule: > 1000ms)
[OK     ] HIGH_TOOL_ERROR_COUNT (warning, window=5m): 0 (rule: > 0)
------------------------------------------------------------------------
STATUS: OK
```

### 4.2 演练二：人为制造死信积压（`IngestStore.record_failure` → `open=2`）

造数：`IngestStore(":memory:")` 写入 2 条 `parse_announcement` 死信：

```json
[
  {"id": 1, "source": "qgsydw", "task_type": "parse_announcement", "error": "ParseError: 附件表格表头列数异常", "status": "open"},
  {"id": 2, "source": "qgsydw", "task_type": "parse_announcement", "error": "ParseError: 未找到报名截止日期", "status": "open"}
]
```

原始 `/metrics` 片段（`metrics_dlq.prom`）：

```text
# HELP hermes_requests_total HTTP 请求总数
# TYPE hermes_requests_total counter
hermes_requests_total{path="/ask",status="200"} 1.0
# HELP hermes_refusals_total 拒答次数
# TYPE hermes_refusals_total counter
# HELP hermes_tool_errors_total 工具/执行器错误数
# TYPE hermes_tool_errors_total counter
...
# HELP hermes_dead_letters_open 未处理死信数
# TYPE hermes_dead_letters_open gauge
hermes_dead_letters_open 2
# HELP hermes_dbt_tests_failed dbt tests 失败数
# TYPE hermes_dbt_tests_failed gauge
hermes_dbt_tests_failed 0
```

判定输出（`EXIT=1`，webhook mock 收到 1 次 POST 返回 HTTP 200）：

```text
Alert check: source=...\metrics_dlq.prom samples=30 rules=7 firing=1 ok=6 no_data=0
------------------------------------------------------------------------
[OK     ] HIGH_REQUEST_P95_LATENCY (warning, window=5m): 10ms (rule: > 3000ms)
[OK     ] HIGH_5XX_ERROR_RATE (critical, window=5m): 0.00% (rule: > 2.00%)
[OK     ] HIGH_REFUSAL_RATE (warning, window=15m): 0.00% (rule: > 30.00%)
[FIRING ] DEAD_LETTERS_OPEN (warning, window=5m): 2 (rule: > 0)
          summary: 采集/异步任务死信队列 open 状态记录数 > 0
          details: {"series_count": 1, "values": {"{}": 2.0}}
          runbook: docs/runbook-alerts.md#dead-letters-open
          action1: 列出 open 死信（source / task_type / error / retry_count / last_failed_at）并定位根因
[OK     ] DBT_TESTS_FAILED (critical, window=1m): 0 (rule: > 0)
[OK     ] HIGH_SQL_P95_LATENCY (warning, window=5m): 1ms (rule: > 1000ms)
[OK     ] HIGH_TOOL_ERROR_COUNT (warning, window=5m): 0 (rule: > 0)
------------------------------------------------------------------------
STATUS: FIRING (1)
WEBHOOK: POST http://127.0.0.1:59876/alerts -> HTTP 200
```

### 4.3 演练三：综合故障（慢查询 / 高延迟 P95 / 5xx / 拒答率升高 / SQL 超时 / dbt 失败）

造数：在真实 `copilot` Registry 上触发 7 次正常 `/ask` + 8 次超范围拒答，并注入 2 次 `/ask` 500、1 次 `/dashboard` 502、3 次 `3500ms` 请求耗时、3 次 `1500ms` SQL 耗时、1 次 `SQL_TIMEOUT` 工具错误及 `hermes_dbt_tests_failed=2`。

原始 `/metrics` 片段（`metrics_multi_fault.prom`）：

```text
hermes_requests_total{path="/ask",status="200"} 15.0
hermes_requests_total{path="/ask",status="500"} 2.0
hermes_requests_total{path="/dashboard",status="502"} 1.0
hermes_refusals_total{reason="OUT_OF_SCOPE"} 8.0
hermes_tool_errors_total{code="SQL_TIMEOUT"} 1.0
hermes_sql_latency_ms_bucket{le="1000"} 7
hermes_sql_latency_ms_bucket{le="2500"} 10
hermes_sql_latency_ms_sum 4502.1642001811415
hermes_sql_latency_ms_count 10
hermes_request_latency_ms_bucket{le="2500"} 15
hermes_request_latency_ms_bucket{le="5000"} 18
hermes_request_latency_ms_sum 10522.122700233012
hermes_request_latency_ms_count 18
hermes_dead_letters_open 0
hermes_dbt_tests_failed 2
```

判定输出（`EXIT=1`，6 条精确触发、1 条 `DEAD_LETTERS_OPEN` 正常未误报，webhook mock 收到 POST HTTP 200）：

```text
Alert check: source=...\metrics_multi_fault.prom samples=34 rules=7 firing=6 ok=1 no_data=0
------------------------------------------------------------------------
[FIRING ] HIGH_REQUEST_P95_LATENCY (warning, window=5m): 5000ms (rule: > 3000ms)
          summary: 端到端请求 P95 延迟超过 3000ms（Histogram 桶上界近似：2500ms 桶之后为 5000ms）
          details: {"total_count": 18.0, "p95_bucket_le": 5000.0, "overflow_count": 3.0, "overflow_pct": 16.67, "sum_ms": 10522.12, "avg_ms": 584.56}
          runbook: docs/runbook-alerts.md#high-request-p95-latency
          action1: 确认触发服务（portal / copilot）并查看近期慢请求日志（按 request_id 与 elapsed_ms 排序）
[FIRING ] HIGH_5XX_ERROR_RATE (critical, window=5m): 16.67% (rule: > 2.00%)
          summary: HTTP 5xx 响应占比超过 2%
          details: {"numerator": 3.0, "denominator": 18.0, "rate_pct": 16.67, "top_matching_series": {"{path=\"/ask\",status=\"500\"}": 2.0, "{path=\"/dashboard\",status=\"502\"}": 1.0}}
          runbook: docs/runbook-alerts.md#high-5xx-error-rate
          action1: 从告警明细 top_paths 定位高报错路由（如 /ask、/store/orders、/dashboard）
[FIRING ] HIGH_REFUSAL_RATE (warning, window=15m): 47.06% (rule: > 30.00%)
          summary: Copilot /ask 拒答率超过 30%，可能存在路由误判、索引过期或异常批量探测
          details: {"numerator": 8.0, "denominator": 17.0, "rate_pct": 47.06, "reasons": {"{reason=\"OUT_OF_SCOPE\"}": 8.0}}
          runbook: docs/runbook-alerts.md#high-refusal-rate
          action1: 查看告警明细中的 reason 分布（NO_EVIDENCE / OUT_OF_SCOPE / PERMISSION_DENIED）
[OK     ] DEAD_LETTERS_OPEN (warning, window=5m): 0 (rule: > 0)
[FIRING ] DBT_TESTS_FAILED (critical, window=1m): 2 (rule: > 0)
          summary: dbt schema 或 singular 口径测试出现失败项（> 0），禁止向下游发布脏数据
          details: {"series_count": 1, "values": {"{}": 2.0}}
          runbook: docs/runbook-alerts.md#dbt-tests-failed
          action1: 立即阻断向 copilot/portal 同步新 mart 快照（保留上一份已验证快照）
[FIRING ] HIGH_SQL_P95_LATENCY (warning, window=5m): 2500ms (rule: > 1000ms)
          summary: Copilot 只读 SQL 执行 P95 延迟超过 1000ms（端到端 3s SLA 的早期预警）
          details: {"total_count": 10.0, "p95_bucket_le": 2500.0, "overflow_count": 3.0, "overflow_pct": 30.0, "sum_ms": 4502.16, "avg_ms": 450.22}
          runbook: docs/runbook-alerts.md#high-sql-p95-latency
          action1: 查看 audit_log 中 sql_ms 较高的 ask.answered 记录，提取 template_id 与参数
[FIRING ] HIGH_TOOL_ERROR_COUNT (warning, window=5m): 1 (rule: > 0)
          summary: Copilot 工具或执行器错误数 > 0（按 code 分类）
          details: {"series_count": 1, "nonzero": {"{code=\"SQL_TIMEOUT\"}": 1.0}}
          runbook: docs/runbook-alerts.md#high-tool-error-count
          action1: 检查告警明细 codes 分布（INVALID_PARAM / SQL_TIMEOUT / SQL_FORBIDDEN 等）
------------------------------------------------------------------------
STATUS: FIRING (6)
WEBHOOK: POST http://127.0.0.1:59876/alerts -> HTTP 200
```

### 4.4 演练四：真实 `portal` `/metrics` 局部指标（缺失指标不误报）

判定输出（`EXIT=0`，`ok=2`、`no_data=5`、`firing=0`）：

```text
Alert check: source=...\metrics_portal.prom samples=20 rules=7 firing=0 ok=2 no_data=5
[OK     ] HIGH_REQUEST_P95_LATENCY (warning, window=5m): 100ms (rule: > 3000ms)
[OK     ] HIGH_5XX_ERROR_RATE (critical, window=5m): 0.00% (rule: > 2.00%)
[NO_DATA] HIGH_REFUSAL_RATE (warning, window=15m): N/A (rule: > 30.00%)
[NO_DATA] DEAD_LETTERS_OPEN (warning, window=5m): N/A (rule: > 0)
[NO_DATA] DBT_TESTS_FAILED (critical, window=1m): N/A (rule: > 0)
[NO_DATA] HIGH_SQL_P95_LATENCY (warning, window=5m): N/A (rule: > 1000ms)
[NO_DATA] HIGH_TOOL_ERROR_COUNT (warning, window=5m): N/A (rule: > 0)
STATUS: OK
```

### 4.5 反例 / 非法输入校验

全部反例均返回 `EXIT=2` 并给出可定位行号的错误原因：

| 用例 | 输入 | 退出码 | stderr |
|---|---|---|---|
| 空文件 | `""` | `2` | `ERROR: metrics 输入为空` |
| 仅注释 | `# HELP ... / # TYPE ...` | `2` | `ERROR: metrics 输入不包含任何有效样本（仅注释或空行）` |
| 非法文本/注入串 | `DROP TABLE dead_letters; --` | `2` | `ERROR: 第 1 行不是合法 Prometheus 样本: 'DROP TABLE dead_letters; --'` |
| `NaN` 指标值 | `hermes_dead_letters_open NaN` | `2` | `ERROR: 第 1 行指标 hermes_dead_letters_open 值为 NaN` |
| 非法标签语法 | `hermes_requests_total{path="/ask", } 1` | `2` | `ERROR: 第 1 行标签末尾有多余逗号: {path="/ask", }` |
| 文件不存在 | `does_not_exist.prom` | `2` | `ERROR: metrics 文件不存在: ...` |
| 非法 webhook scheme | `--webhook file:///etc/passwd` | `2` | `ERROR: webhook URL 必须是合法的 http/https 地址: 'file:///etc/passwd'` |
| 规则 YAML 缺字段 | `alerts: [{id: BROKEN_RULE}]` | `2` | `ERROR: 第 1 条规则缺少必填字段: [...]` |

## 5. 依赖与待接入项

- `CP-05`（`services/copilot/hermes_copilot/observability.py`）：当前为 `todo`；但 `CP-03` 已在 `/metrics` 暴露 `requests/refusals/tool_errors/sql_latency/request_latency` 全部 5 类指标，可直接被本脚本消费。
- `ING-02`（`services/ingest/hermes_ingest/api`）：当前为 `todo`；待交付后把 `IngestStore.dlq.count_open()` 接入 `/metrics` 的 `hermes_dead_letters_open` Gauge。
- `hermes_dbt_tests_failed`：当前仓库暂无 dbt 指标导出器，需在后续 CI / 定时 dbt 任务中将失败测试数写入快照并传给 `check_alerts.py`。
