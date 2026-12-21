# ADR-0007：Copilot 工具契约与拒答矩阵（DES-03）

- 状态：已采纳（2026-12-20）　负责人：Antigravity　契约版本：**v1**
- 交付物：`services/copilot/contracts/{tools.contract.json, refusal_matrix.md, eval_metrics.md}` + 校验脚本 `validate_contract.py`
- 代码真源：`services/copilot/hermes_copilot/{tools,executor,composer}.py`（ToolSpec / ParamSpec / ReadOnlyExecutor / REFUSAL_REASONS）
- 下游：`CP-01`（按 contract 写 `tools_sql.py` / `tools_fts.py`）、`CP-02`（评测集）、`CP-03`（Router + `/ask`）、`CP-04`（eval runner）

## 1. 工具契约（13 个模板 = A1 的 T01–T12 + A2 的 T13）

字段名与 `docs/adr/0005-data-model.md` 的 `mart_jobs_active` 一致。每个 `tool_spec` 可直接展开为
`ToolSpec(**tool_spec)`（校验脚本已验证 13/13 可构造 + SQL 全过 `check_select_only`）。

| 模板 | name | 参数 | 数据源 | 口径要点 |
|---|---|---|---|---|
| T01 | active_jobs_by_region | region(可选, ≤20) | mart_jobs_active | 在报；无截止日期默认在报 |
| T02 | active_jobs_by_major | scope ∈ cs/unlimited/any（必填）+ region | mart_jobs_active | cs 含“计算机类不限”；unlimited 仅明确专业不限 |
| T03 | fresh_grad_jobs | region | mart_jobs_active | fresh_ok=1 |
| T04 | bachelor_ok_jobs | region | mart_jobs_active | degree_ok=1 |
| T05 | cs_jobs_unlimited_or_cs | region | mart_jobs_active | match=1，分列展示两个口径 |
| T06 | jobs_expiring_soon | days ∈ [1,60] 默认 7 | mart_jobs_active | deadline 非空且 days_to_deadline ∈ [0,days] |
| T07 | jobs_by_company_or_unit | keyword（必填 ≤40） | mart_jobs_active | 参数化 LIKE，禁止拼接 |
| T08 | daily_new_jobs | days ∈ [1,90] 默认 7 | mart_jobs_active | first_seen 窗口（与 mart_jobs_daily 对账） |
| T09 | source_quality_summary | 无 | mart_data_quality + mart_jobs_active | 最新 stat_date；样例 source_url 取该来源任一岗位 |
| T10 | job_detail_by_id | row_id（必填 ≤32，16 位 hex） | mart_jobs_active ⨝ positions | 原文列回链（education_raw/major_raw/target_raw） |
| T11 | explain_criteria | topic ∈ major_unlimited/major_cs/fresh/degree/deadline | criteria_glossary | 口径静态表，文本与 criteria.py 逐字一致；**不查业务表** |
| T12 | count_jobs_by_filters | region + degree_ok/fresh_ok(枚举 -1/0/1) + major_mode(any/cs/unlimited) | mart_jobs_active | 窗口函数 COUNT(*) OVER () 给 total_count |
| T13 | announcement_fulltext_search | q（必填 ≤80）+ region | announcement_chunks + announcement_fts(FTS5) | A2：chunk 检索 + 元数据过滤 + snippet |

**统一输出契约（每条 SELECT 必须含）**：`row_id`（稳定引用 id：T01–T10/T12=mart 的 `row_id`=dedupe_key；T09='quality:'||source；T11='criteria:'||topic；T13=chunk_id）、`source_url`（非空；T11 内部文档引用 `docs/adr/0005-data-model.md#3`）、`data_as_of`（快照日）。
缺任一列 → `compose_answer` 判 `NO_CITATION` 拒答（见 refusal_matrix）。

**执行器硬限制**（`ReadOnlyExecutor`）：只允许单条 SELECT/WITH；禁 `;`、`--`、`/* */`、DML/DDL 关键字；命名参数绑定；`max_rows = min(spec.max_rows, hard_max_rows=100)`；`timeout_s=2.0`（int 超时→ `QueryTimeoutError/TIMEOUT`）；未知参数/超长/越界/enum 外 → `InvalidParamError(INVALID_PARAM)`。

## 2. 路由规则表（CP-03 `router.py`）

规则优先（规则/关键词 → 模板），**不把 LLM 当路由器**。槽位：`region`（省/市名表）、`scope/major_mode`（专业关键词）、`fresh`（应届/选调…）、`degree`（本科/学历）、`days`（近 N 天 / N 天内）、`keyword`（按单位/公司/局/院/集团）、`topic`（口径词）、`q`（原文检索意图词）。

| 优先级 | 命中条件（关键词/槽位） | 选中模板 | 缺槽位时 |
|---|---|---|---|
| 1 | 含“口径/怎么算/什么意思/哪些算” 且含 专业不限/计算机类不限/应届/本科/截止 | T11（topic 由词映射） | topic 无法映射 → CLARIFY 列 5 个可选 topic |
| 2 | 含“公告原文/原文里/文件里说/通知里”（或问句带引号引文） | T13（q=去停用词后的核心词） | q 空 → CLARIFY 追问检索词 |
| 3 | 含“按单位/公司/单位名”或含“局/院/集团/公司 + 岗位” | T07（keyword） | 缺 keyword → CLARIFY |
| 4 | 含“还要多少天/最近截止/天内截止/快截止” | T06（days 解析，默认 7；超 60 截到 60 并在正文提示） | — |
| 5 | 含“新增/最近 N 天/新发布/近 N 天” | T08（days 默认 7） | — |
| 6 | 含“质量/解析失败/来源统计/死信” | T09 | — |
| 7 | 含 16 位 hex `row_id` 或“详情/明细 + 岗位” | T10（row_id） | row_id 不合法 → 422 INVALID_PARAM |
| 8 | 含 ≥2 个筛选槽位（地区+学历/应届/专业 组合） | T12（组合参数，未给的槽位 = -1 / any） | — |
| 9 | 仅“专业”+专业词（计算机/软件/专业不限） | T02（scope：专业不限→unlimited；计算机类/类内不限→cs；其他→any） | — |
| 10 | 仅“应届/毕业生” | T03 | — |
| 11 | 仅“本科/大专/学历” | T04 | — |
| 12 | 仅地区词 | T01（region） | — |
| 13 | 含“计算机 + 岗位/可报/能报”且无其它槽位 | T05 | — |
| 14 | 有求职意图但无任何槽位（“有哪些岗位？”） | CLARIFY（非拒答）：`needs_clarification=true, missing_slots=["region","scope"]` + 给 2 个示例问法 | — |
| 15 | 以上都不命中（预测薪资/写诗/自由 SQL/导出手机号/删除数据） | `refuse(OUT_OF_SCOPE)`，给 `SUPPORTED_EXAMPLES` 3 条 | — |

确定性要求：同一 `(question)` 路由结果恒定；`expected_filters` 与路由产出逐键比对（评测用）；无 LLM 依赖（默认本地模板模式）。

## 3. A2 原文检索（T13）设计

- **分段**：按段落/标题切；单 chunk 目标 300–500 中文字符、硬上限 600；相邻重叠 60 字符；<50 字符小段并回上一段；保留 `chunk_no` 顺序；`chunk_id = doc_id + '#' + zero_pad(chunk_no,3)`。
- **表**：`announcement_chunks(chunk_id PK, doc_id, title, url, region, publish_date, chunk_no, content)`；`announcement_fts USING fts5(content, chunk_id UNINDEXED, tokenize='unicode61')`。
- **中文**：索引与查询前在 CJK 字符间插空格（unicode61 下等效按字匹配）；`q` 先 NFKC + trim + 截 80 字。
- **查询**：`MATCH :q AND (:region='' OR region=:region) ORDER BY rank`，`max_rows=8`；`snippet()` 给高亮片段；命中必须回带 `url` 作为 `source_url`。
- **索引重建**：全量重建 < 5 min（50 篇规模）；重建写 `index_version` 与审计。
- **规模声明**：50 篇 = 小范围可行性验证，不假装大规模。

## 4. 拒答与评测

- 拒答矩阵（`refusal_matrix.md`）：`NO_EVIDENCE / NO_CITATION / OUT_OF_SCOPE / PERMISSION_DENIED` 4 个 reason 的触发条件、判定层、HTTP、固定文案、不变量、测试用例；另定义非拒答分支 `CLARIFY`（缺槽位）、口径提示、截断说明。
- 评测口径（`eval_metrics.md`）：引用正确率 / 拒答正确率（含 reason 匹配）/ 误拒率 / 模板命中率 / P95（离线分位 + Histogram 桶上界两口径）/ 索引重建耗时 的精确公式与门槛（golden_30：≥80% / 100% / ≥90% / <3s；golden_20：≥85% / 100% / <5min）及 14 格覆盖矩阵。

## 5. 验收对照

| 验收项 | 证据 |
|---|---|
| 每个模板能映射成 ToolSpec 构造参数 | `validate_contract.py`：13/13 `ToolSpec(**spec)` 成功、SQL 全部通过 `check_select_only`、必含 row_id/source_url/data_as_of |
| 拒答矩阵覆盖 REFUSAL_REASONS 全部取值 + 各 1 用例 | `refusal_matrix.md` 主表 4 行 + 用例列；`REFUSAL_REASONS` 由 `composer.py` 导入核对 |
| CP-01/CP-02/CP-03/CP-04 可直接引用 | 模板/参数/阈值/字段均写死为 key；CP-02 用 §4 覆盖矩阵与用例字段 schema |
| 不改实现代码 | 本任务只新增 `contracts/` 与 ADR，未改 `hermes_copilot/*.py` |
