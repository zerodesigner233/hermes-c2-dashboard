# 告警规则与校验契约（alerts）

- 事实来源：`ops/alerts.yml`（规则原文）、`scripts/check_alerts.py`（评估实现）、`docs/runbook-alerts.md`（值班手册）。
- 部署边界：**Grafana/Prometheus 仅设计未部署；告警以 `scripts/check_alerts.py` 本地校验**。规则文件中的 `expr` 是 PromQL 形态的参考表达式，当前仓库不启动 Prometheus 规则评估器；生效路径是把各服务 `/metrics` 文本送给 `scripts/check_alerts.py`。

## 1. 规则总表（`ops/alerts.yml` 原文：7 条，id / name 原样引用）

`version: "1.0"`，`service: "hermes"`。

| # | id | name（原文） | severity | metric | kind | op / threshold | window | 标签（category / scope） | runbook |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `HIGH_REQUEST_P95_LATENCY` | 端到端请求 P95 延迟超 3s | warning | `hermes_request_latency_ms` | `histogram_p95` | `> 3000` ms | 5m | latency / portal_and_copilot | `docs/runbook-alerts.md#high-request-p95-latency` |
| 2 | `HIGH_5XX_ERROR_RATE` | HTTP 5xx 错误率超 2% | critical | `hermes_requests_total` | `ratio_by_label`（`numerator_match.status: "^5\\d\\d$"`，`min_total: 1`） | `> 0.02` ratio | 5m | availability / portal_and_copilot | `docs/runbook-alerts.md#high-5xx-error-rate` |
| 3 | `HIGH_REFUSAL_RATE` | Copilot 拒答率异常升高 | warning | `hermes_refusals_total`（分母 `hermes_requests_total`，`denominator_match.path: "^/ask$"`，`min_total: 1`） | `ratio_metrics` | `> 0.30` ratio | 15m | quality / copilot | `docs/runbook-alerts.md#high-refusal-rate` |
| 4 | `DEAD_LETTERS_OPEN` | 死信队列存在未处理积压 | warning | `hermes_dead_letters_open` | `gauge` | `> 0` count | 5m | data_pipeline / ingest | `docs/runbook-alerts.md#dead-letters-open` |
| 5 | `DBT_TESTS_FAILED` | dbt tests 失败 | critical | `hermes_dbt_tests_failed` | `gauge` | `> 0` count | 1m | data_quality / warehouse | `docs/runbook-alerts.md#dbt-tests-failed` |
| 6 | `HIGH_SQL_P95_LATENCY` | Copilot 只读 SQL P95 延迟超 1s | warning | `hermes_sql_latency_ms` | `histogram_p95` | `> 1000` ms | 5m | latency / copilot | `docs/runbook-alerts.md#high-sql-p95-latency` |
| 7 | `HIGH_TOOL_ERROR_COUNT` | Copilot 工具/执行器错误 | warning | `hermes_tool_errors_total` | `counter_sum` | `> 0` count | 5m | reliability / copilot | `docs/runbook-alerts.md#high-tool-error-count` |

### 1.1 规则原文 `expr`（与 `ops/alerts.yml` 一致，仅作参考查询）

```promql
# HIGH_REQUEST_P95_LATENCY
histogram_quantile(0.95, sum(rate(hermes_request_latency_ms_bucket[5m])) by (le)) > 3000

# HIGH_5XX_ERROR_RATE
sum(rate(hermes_requests_total{status=~"5.."}[5m])) / sum(rate(hermes_requests_total[5m])) > 0.02

# HIGH_REFUSAL_RATE
sum(rate(hermes_refusals_total[15m])) / sum(rate(hermes_requests_total{path="/ask"}[15m])) > 0.30

# DEAD_LETTERS_OPEN
hermes_dead_letters_open > 0

# DBT_TESTS_FAILED
hermes_dbt_tests_failed > 0

# HIGH_SQL_P95_LATENCY
histogram_quantile(0.95, sum(rate(hermes_sql_latency_ms_bucket[5m])) by (le)) > 1000

# HIGH_TOOL_ERROR_COUNT
sum(increase(hermes_tool_errors_total[5m])) > 0
```

### 1.2 指标可得性

| 规则 | 指标实际来源 | 当前可得性 |
|---|---|---|
| `HIGH_REQUEST_P95_LATENCY` | portal / copilot / ingest 的 `hermes_request_latency_ms` | 已暴露（Histogram 桶 `(10,25,50,100,250,500,1000,2500,5000,10000)`，**无 3000 桶**：P95 落在 `le="2500"` 判 OK，超过 5% 样本高于 2500ms 时桶上界跳到 `5000ms` 触发） |
| `HIGH_5XX_ERROR_RATE` | 三端 `hermes_requests_total{path,status}` | 已暴露；生产建议在抓取/规则覆盖层把 `min_total: 1` 提高（如 ≥20）防冷启动误报，仓库离线演练保留 1 |
| `HIGH_REFUSAL_RATE` | copilot `hermes_refusals_total{reason}` / `hermes_requests_total{path="/ask"}` | 已暴露（portal / ingest 单独评估时缺分子指标，判 `NO_DATA` 不误报） |
| `DEAD_LETTERS_OPEN` | ingest `hermes_dead_letters_open` | 已暴露（启动/`/metrics` 刷新/`/ops/replay` 后更新） |
| `DBT_TESTS_FAILED` | `hermes_dbt_tests_failed` | **待接入导出器**：仅 `ops/alerts.yml` 与手册约定，仓库源码无写入点；快照未提供时为 `NO_DATA` |
| `HIGH_SQL_P95_LATENCY` | copilot / ingest `hermes_sql_latency_ms` | 已暴露（桶 `(1,5,10,25,50,100,250,500,1000,2500,5000)`；无 1000 桶精确边界问题同直方图口径） |
| `HIGH_TOOL_ERROR_COUNT` | copilot / ingest `hermes_tool_errors_total{code}` | 已暴露；若指标已 `# TYPE` 声明但无样本，按 0 计（OK） |

## 2. `scripts/check_alerts.py` 校验契约

### 2.1 调用方式

```bash
D:/python/python.exe scripts/check_alerts.py --metrics <file>
D:/python/python.exe scripts/check_alerts.py --metrics <file> --rules ops/alerts.yml --format json
D:/python/python.exe scripts/check_alerts.py --metrics -            # 从 stdin 读取
D:/python/python.exe scripts/check_alerts.py --metrics <file> --webhook http://127.0.0.1:9000/hook
```

| 参数 | 默认 | 约束 |
|---|---|---|
| `--metrics` | 必填 | 文件路径或 `-`（stdin）；文件大小上限 `MAX_METRICS_BYTES = 20 MiB`；必须 UTF-8 文本 |
| `--rules` | `ops/alerts.yml` | YAML 必须含非空 `alerts` 列表；必填键 `id, severity, metric, kind, op, threshold, window, summary, remediation`；`id` 不可重复；`kind ∈ {gauge, counter_sum, ratio_by_label, ratio_metrics, histogram_p95}`；`op ∈ {>,>=,<,<=,==,!=}`；`threshold` 必须有限数值；`remediation` 非空列表；`ratio_metrics` 必须有 `denominator_metric` |
| `--format` | `text` | `text` 或 `json` |
| `--webhook` | 无 | 仅允许 `http`/`https` 且有 host；仅在存在 `FIRING` 时 POST JSON |
| `--webhook-timeout` | `5.0` | 必须 `> 0` |

### 2.2 退出码与状态语义

| 退出码 | 含义 | 行为 |
|---|---|---|
| `0` | 所有已评估规则均未触发（`OK` 或 `NO_DATA`） | 不发送 webhook |
| `1` | 至少一条规则 `FIRING` | 输出判定；配置了 webhook 则 POST 触发列表（发送失败只打印 `WARN`，退出码仍为 1） |
| `2` | 输入/规则/参数非法 | 打印 `ERROR: ...` 到 stderr：文件缺失、文件过大、空文件、仅注释、非法 Prometheus 行、`NaN`、标签语法错误（重复键/缺引号/多余逗号）、坏 YAML、坏规则、非法 webhook URL 等 |

判定状态：`OK` / `FIRING` / `NO_DATA`。`NO_DATA` 的情形包括：gauge 指标缺失；`ratio_metrics` 分母缺失或分母样本数 `< min_total` 且分子未声明；`histogram_p95` 无 `_bucket` 或总样本数为 0。已 `# TYPE` 声明但无样本的 Counter 按 0 参与计算（不算 `NO_DATA`）。

### 2.3 五种 kind 的判定算法（下游实现/测试必须一致）

| kind | 判定 |
|---|---|
| `gauge` | 取同名样本最大值 `observed = max(value)`，按 `op/threshold` 比较；details 含 `series_count`、`values` |
| `counter_sum` | 同名样本求和 `total = sum(value)`；若指标未出现但已在 `# TYPE` 声明则 `total=0`（OK）；details 含 `series_count`、`nonzero` |
| `ratio_by_label` | 先按 `numerator_match`/`denominator_match` 正则链过滤标签（`re.search` 全匹配键）；分母为不满足 `denominator_match`（缺省全部）的样本值和，`total < min_total` → `NO_DATA`；`ratio = num/total`；details 含 `numerator`、`denominator`、`rate_pct`、`top_matching_series` |
| `ratio_metrics` | 分母取 `denominator_metric` 经 `denominator_match` 过滤后的和，`total < min_total` → `NO_DATA`；分子取 `metric` 全部样本和（未出现但已声明则 0）；`ratio = num/total`；details 含 `numerator`、`denominator`、`rate_pct`、`reasons` |
| `histogram_p95` | 读取 `<metric>_bucket`，按 `le` 聚合累积桶，取首个累积计数 ≥ `0.95 * total` 的桶上界作为 P95（`+Inf` 溢出则 `inf`）；`total <= 0` 或无桶 → `NO_DATA`；details 含 `total_count`、`p95_bucket_le`、`overflow_count`、`overflow_pct`、以及可得的 `sum_ms`/`avg_ms` |

### 2.4 JSON 输出顶层结构

```json
{
  "checked_at": "2026-12-21T08:00:00+00:00",
  "source": "metrics.prom",
  "rules_path": "ops/alerts.yml",
  "sample_count": 31,
  "total_rules": 7,
  "firing_count": 0,
  "ok_count": 7,
  "no_data_count": 0,
  "status": "OK",
  "alerts": [
    {
      "id": "DEAD_LETTERS_OPEN",
      "name": "死信队列存在未处理积压",
      "severity": "warning",
      "status": "OK",
      "metric": "hermes_dead_letters_open",
      "kind": "gauge",
      "window": "5m",
      "op": ">",
      "threshold": 0.0,
      "unit": "count",
      "observed": 0.0,
      "summary": "采集/异步任务死信队列 open 状态记录数 > 0",
      "runbook": "docs/runbook-alerts.md#dead-letters-open",
      "details": {"series_count": 1, "values": {"{}": 0.0}},
      "remediation": ["列出 open 死信（source / task_type / error / retry_count / last_failed_at）并定位根因"]
    }
  ]
}
```

（`checked_at`/`source`/`sample_count`/`observed`/`details` 为按实现生成的示意值。）

## 3. 正例与反例自测口径（由 Hermes 复跑；本机无可用 shell）

- 正例：健康快照（全部阈值内）→ 退出码 `0`、`firing=0`；全超标快照 → 退出码 `1`、对应规则 `FIRING`（手册演练一/二/三给出 7 条分别触发与 `DEAD_LETTERS_OPEN` 不误报的基线）。
- 反例（必须退出码 `2`，来自 `docs/runbook-alerts.md` §4.5 与 `scripts/check_alerts.py` 严格解析）：
  - 空文件 → `ERROR: metrics 输入为空`
  - 仅注释/空行 → `ERROR: metrics 输入不包含任何有效样本（仅注释或空行）`
  - 注入文本（如 `DROP TABLE dead_letters; --`）→ 第 1 行非法样本
  - `hermes_dead_letters_open NaN` → 值为 NaN 拒绝
  - 非法标签末尾逗号 `hermes_requests_total{path="/ask", } 1` → 标签语法错误
  - 不存在的 metrics 文件 → 文件不存在
  - `--webhook file:///etc/passwd` → 非 http/https URL 拒绝
  - 规则 YAML 缺字段 / 重复 id → 规则加载失败
- 单元测试入口：`tests/test_check_alerts.py`（随 OBS-01 交付）。
- 告警响应处置统一按 `docs/runbook-alerts.md` 各章节（含恢复判定：连续 2 个评估周期回到阈值内，或 dbt 全绿/死信清零）。

## 4. 变更约束

- 新增/修改告警：同步更新 `ops/alerts.yml`、`docs/runbook-alerts.md`（含 `<a id="...">` 锚点）、本文件 §1 总表；阈值/窗口/severity/name 必须与 `ops/alerts.yml` 逐字一致。
- 不允许在规则未落盘时直接改 `scripts/check_alerts.py` 的 kind/op 语义；`check_alerts.py` 的退出码 0/1/2 与 `NO_DATA` 语义是下游验收契约。
- Grafana/Prometheus 仅设计未部署；若未来接入 Prometheus，规则 `expr` 需与 `check_alerts.py` 的 `kind` 算法保持同口径（尤其直方图 P95 桶近似与 `min_total`）。
