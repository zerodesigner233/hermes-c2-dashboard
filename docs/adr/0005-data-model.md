# ADR-0005：数据模型与口径契约（DES-01）

- 状态：已采纳（2026-12-20）　负责人：Antigravity　schema_version：**v1**
- 落点：`services/warehouse/contracts/{announcements,positions,mart_jobs_active}.schema.json` + `dbt_tests_plan.md`
- 口径唯一实现：`services/warehouse/hermes_warehouse/criteria.py`（本契约只写“字段怎么落”，规则以该文件为准）
- 本任务只出契约，不改 `.py/.sql`。下游：`ING-01`（写入）、`WH-01`（dbt 建模）、`CP-01`（查询模板列名）。

## 1. 原始/业务表（Postgres；本地开发可 SQLite）

### raw_announcements（原始快照，只追加）
| 列 | 类型 | 空 | 说明 |
|---|---|---|---|
| id | bigint PK | 否 | 自增 |
| source | text | 否 | 源标识：`qgsydw` / `beisen` / `guopin` / `xscb` / `offline` |
| source_url | text | 否 | 抓取 URL（与 announcements.url 同值域） |
| source_id | text | 是 | 源站 ID（公告 id / 职位 GUID） |
| fetched_at | timestamptz | 否 | 抓取时间（UTC） |
| http_status | int | 是 | HTTP 状态码，离线导入为 NULL |
| payload_hash | text | 否 | 原始响应 sha256（变更告警用） |
| raw_text | text | 是 | 原文（仅私有库；合规：报表只输出摘要 + 链接） |
| parse_status | text | 否 | `ok` / `failed` / `skipped` |
| error | text | 是 | 失败原因（进 dead_letters 时同值） |

### announcements（清洗后公告）
| 列 | 类型 | 空 | 约束 / 口径 |
|---|---|---|---|
| id | bigint PK | 否 | 自增 |
| source | text | 否 | 同 raw |
| url | text | 否 | **UNIQUE**；规范化去掉 utm/trace 参数 |
| source_id | text | 是 | 源站 ID |
| region | text | 是 | 省或省+市，统一成 `湖南` / `湖南-株洲` 形式 |
| title | text | 否 | 公告标题（截断 200 字） |
| publish_date | date | 是 | 解析失败为 NULL |
| deadline | date | 是 | 取 `parse_deadline(text).deadline`；NULL = 无法识别（待人工确认） |
| headcount | int | 是 | 公告级人数合计，未知 NULL |
| first_seen | timestamptz | 否 | 首次入库时间（**幂等：重跑不变**） |
| last_seen | timestamptz | 否 | 最近一次抓取时间（**重跑必更新**） |
| is_active | boolean | 否 | 由 `is_active(deadline, today)` 派生，见 §3 |

### positions（岗位事实）
| 列 | 类型 | 空 | 约束 / 口径 |
|---|---|---|---|
| id | bigint PK | 否 | 自增 |
| announcement_url | text | 否 | FK → announcements.url |
| source | text | 否 | 同公告 |
| region | text | 是 | 继承公告，可被岗位表覆盖 |
| unit | text | 否 | 单位/公司名（`make_dedupe_key` 第一段） |
| name | text | 否 | 岗位名（第二段） |
| headcount | int | 是 | 岗位人数 |
| education_raw | text | 是 | 原文“学历”列 |
| major_raw | text | 是 | 原文“专业”列 |
| target_raw | text | 是 | 原文“招聘对象/其他条件”列 |
| degree_ok | boolean | 否 | 由 `parse_degree(education_raw).degree_ok` 派生 |
| fresh_ok | boolean | 否 | 由 `parse_fresh(target_raw or 公告正文).fresh_grad` 派生 |
| major_unlimited | boolean | 否 | 由 `parse_major(major_raw).major_unlimited` 派生 |
| major_cs | boolean | 否 | 由 `parse_major(major_raw).major_cs` 派生 |
| match | boolean | 否 | 计算机类考生匹配：`major_unlimited OR major_cs`（且其它筛选条件由查询层再叠加） |
| first_seen | timestamptz | 否 | 幂等不变 |
| last_seen | timestamptz | 否 | 每次 upsert 更新 |
| dedupe_key | text | 否 | **UNIQUE**；`make_dedupe_key(unit, name, region)`（sha1 前 16 位） |

> 幂等契约：upsert 键 = `positions.dedupe_key` / `announcements.url`。冲突时只更新 `last_seen` 与可解析字段，**不动 `first_seen`**；同一批 fixture 重跑两次：行数不变、除 last_seen 外关键字段 hash 不变。

### dead_letters / audit_log（复用共享内核，不另建表）
- `dead_letters`：`hermes_platform.retry.DeadLetterQueue` 的原生表（`id, source, task_type, payload_json, error, retry_count, status, created_at, last_failed_at`）；状态值 `open` / `replayed` / `resolved`。
- `audit_log`：`hermes_platform.audit.AuditLog` 的原生表（`actor, role, action, resource, resource_id, request_id, before/after/meta, created_at`）。数据线审计动作名：`ingest.run`、`parse.failed`、`ops.replay`、`warehouse.build`。

## 2. dbt marts（默认 DuckDB；路径 `HERMES_WAREHOUSE_PATH`）

### dbt 分层（stg → mart）

- `stg_announcements`：清洗后的公告（列同 §1 `announcements`；`url` unique、类型规范化、日期解析、空值语义）。
- `stg_positions`：清洗后的岗位（列同 §1 `positions`；`dedupe_key` unique、FK `announcement_url` → stg_announcements.url）。
- 三个 mart：`mart_jobs_active` / `mart_jobs_daily` / `mart_data_quality`（列定义见下；结构测试与口径断言见 `dbt_tests_plan.md`）。

### mart_jobs_active（在报岗位宽表，给 API / A1 / C2 看板）
| 列 | 类型 | 说明 |
|---|---|---|
| row_id | text | **= positions.dedupe_key**（稳定引用 id；Composer 取 `id_field="row_id"`） |
| source | text | 来源 |
| source_url | text | 公告链接（**必须有值**，否则 composer 判 NO_CITATION 拒答） |
| region | text | 省/省市 |
| unit | text | 单位 |
| name | text | 岗位名 |
| headcount | int | 人数 |
| degree_ok | boolean | 本科可报 |
| fresh_ok | boolean | 应届可报 |
| major_unlimited | boolean | 专业不限（only 明确“专业不限/不限专业”） |
| major_cs | boolean | 计算机相关或“计算机类不限” |
| match | boolean | `major_unlimited OR major_cs` |
| publish_date | date | 公告发布日 |
| deadline | date | 截止日（可 NULL） |
| days_to_deadline | int | `deadline - current_date`（NULL 保留 NULL） |
| first_seen | timestamptz | 首次入库 |
| last_seen | timestamptz | 最近抓取 |
| data_as_of | date | 数据快照日 = `max(last_seen)::date`（Composer 读 `data_as_of_field="data_as_of"`） |

**包含语义**：`active = is_active(deadline, today) 为真`（无截止日期的默认在报并带 `needs_manual_review` 标记，见 §3·17）。

### mart_jobs_daily（趋势，给周报 / C2 总览 / T08）
`stat_date date, region text, source text, new_count int, expired_count int, active_count int, match_count int`；主键 `(stat_date, region, source)`。

### mart_data_quality（质量，给 /metrics、T09、case study）
`stat_date date, source text, fetched_count int, parsed_count int, parse_fail_rate numeric, missing_rate numeric, duplicate_rate numeric, dead_letter_open int`。

## 3. 口径规则 → 字段映射（与 `criteria.py` 一一对应，15+ 条断言见 `dbt_tests_plan.md`）

| # | 输入文本 | 函数 | 输出字段与期望 |
|---|---|---|---|
| 1 | `专业不限` | `parse_major` | `major_unlimited=1, major_cs=0, reason=unlimited` |
| 2 | `计算机类不限` | `parse_major` | `major_unlimited=0, major_cs=1, reason=class_unlimited` |
| 3 | `类内不限` | `parse_major` | `major_unlimited=0, major_cs=1` |
| 4 | `计算机类（含计算机科学与技术、软件工程）` | `parse_major` | `major_cs=1, reason=cs_related` |
| 5 | `会计学、财务管理` | `parse_major` | `major_unlimited=0, major_cs=0, reason=other` |
| 6 | 空 / NULL | `parse_major` | `0/0, reason=empty` |
| 7 | `本科及以上` / `大学本科及以上学历` | `parse_degree` | `degree_ok=1` |
| 8 | `大专及以上` | `parse_degree` | `degree_ok=1`（含本科） |
| 9 | `硕士研究生及以上` | `parse_degree` | `degree_ok=0, reason=graduate_only` |
| 10 | `高层次人才引进（博士）` | `parse_degree` | `degree_ok=0, reason=elite_only` |
| 11 | `学历不限` | `parse_degree` | `degree_ok=1` |
| 12 | 含 `选聘/选调/遴选/调动/在职在编` | `parse_fresh` | `fresh_ok=0, reason=excluded:<kw>` |
| 13 | `应届毕业生` / `2025-2027届` | `parse_fresh` | `fresh_ok=1` |
| 14 | `报名时间：2026年11月1日至2026年11月7日` | `parse_deadline` | `deadline=2026-11-07, status=range_end` |
| 15 | `报名截止时间：2026-11-07` | `parse_deadline` | `deadline=2026-11-07, status=deadline` |
| 16 | `详见公告` / 非法日期 | `parse_deadline` | `deadline=NULL, status=unparsed, needs_manual_review=1` |
| 17 | deadline 为空 | `is_active` | `active=1, reason=unknown_treated_active`（+ 待人工确认标记） |
| 18 | deadline ≥ today / < today | `is_active` | `active=1 deadline_future` / `active=0 expired` |
| 19 | `（茶陵县财政局 , 综合管理岗 , 湖南）` 全角/空格差异 | `make_dedupe_key` | 归一后同一 16 位 key |

## 4. 变更规则（schema_version）

- 契约标注 `"x-hermes-schema-version": "v1"`；字段变化按：**加列 = minor**（v1.1）、**改名/删列/改语义 = major**（v2）并同步 `criteria.py` 与 `dbt_tests_plan.md`。
- 改 `criteria.py` 任一规则 → 必须同时改本 ADR §3 表 + `dbt_tests_plan.md` 对应用例 + `tests/test_criteria.py`。
- 字段名是本契约的公共 API：`ING-01` 写库列名、`WH-01` dbt 模型列名、`CP-01` `ToolSpec.sql` 的 SELECT 列（至少含 `row_id, source_url, data_as_of`）都以此为准。
