# 数据字典（WH-02）

源系统：招聘公告/岗位（qgsydw / 北森 / 国聘 / 校招宝 / 离线导入）。
口径规则唯一实现：`services/warehouse/hermes_warehouse/criteria.py`；表结构契约：`docs/adr/0005-data-model.md`。
所有 `*_ok`、`major_*`、`match` 字段都是**布尔（0/1）派生列**，不是原始文本；原始文本一律保留在 `*_raw`。

## 口径规则（写死，与 criteria.py 一一对应）

| 规则 | 判定（按顺序） | 备注 / 易错点 |
|---|---|---|
| major_unlimited（专业不限） | 先排除 `计算机类不限 / 类内不限 / 工学类不限 / 电子信息类不限` → 再看 `专业不限 / 不限专业 / 专业要求[:：]不限` 或整串为 `不限/无` | **「计算机类不限」不算专业不限**（最常见的误判） |
| major_cs（计算机可报） | 命中 `计算机类不限/类内不限/...` → true；否则文本含 `计算机、软件工程、软件技术、网络工程、信息安全、网络空间安全、电子信息、数据科学、人工智能、物联网、数字媒体技术` 任一 → true | 「专业不限」的岗位 major_cs=0，用 `match` 表达“计算机能报” |
| match | `major_unlimited OR major_cs` | 查询“计算机类可报岗位”用 match=1 |
| degree_ok（本科可报） | `学历不限/不限学历` → true；`本科/大学本科 + (及以上|以上|或以上)` → true；`大专/专科 + 及以上` → true；`仅限硕士/仅限博士/硕士及以上/硕士研究生及以上/博士研究生` → false；含 `本科` 字样 → true；`高层次/人才引进/博士` 且无“本科” → false；含 研究生/硕士/博士 → false；空 → false | 「高层次人才引进（博士）」不算本科可报 |
| fresh_ok（应届可报） | 先看排除词：`选聘 / 选调 / 遴选 / 调动 / 在职在编 / 在编人员 / 在编在职` → **false**；再看 `应届 / 高校毕业生 / 毕业生 / dddd届 / dddd-dddd届` → true；空或未提 → false | 「选聘」「选调」即使出现“高校毕业生”也不算应届可报 |
| deadline（报名截止） | 抽日期：`YYYY年M月D日` / `YYYY-M-D` / `YYYY.M.D` / `YYYY/M/D`；**两个日期且有区间符（至/到/—/–/~/～/--）或出现“报名时间/起止” → 取后一个**（range_end）；单日期且含“截止” → 取该日期（deadline）；单日期其它 → single；无法解析 → NULL + needs_manual_review | 非法日期（13月40日）按无法解析处理 |
| is_active（在报） | deadline NULL → `true` + `unknown_treated_active`（待人工确认）；`deadline >= today` → true（deadline_future）；否则 false（expired） | 「无截止日期」默认在报，不等于“快截止” |
| dedupe_key（去重键） | `sha1(normalize(unit) + "|" + normalize(name) + "|" + normalize(region))` 前 16 位 hex；normalize = NFKC + 小写 + 去掉所有非 `[0-9a-z\u4e00-\u9fff]` 字符 | 全角括号/空格/大小写差异算同一岗位；region 不同算不同岗位 |

## announcements（公告，清洗后）

| 字段 | 类型 | 空值语义 | 来源 / 说明 |
|---|---|---|---|
| url | text | NOT NULL，UNIQUE | 公告原文 URL（去 utm/trace 参数）；跨表引用键 |
| source | text | NOT NULL | qgsydw / beisen / guopin / xscb / offline |
| source_id | text | 可空 | 源站公告 id |
| region | text | 可空 | 省 或 `省-市`（如 湖南 / 湖南-株洲）；解析不到为 NULL，不猜 |
| title | text | NOT NULL | 公告标题（≤200 字） |
| publish_date | date | 可空 | 发布日期，解析失败 NULL |
| deadline | date | 可空 | `parse_deadline().deadline`；NULL = 无法识别，进人工复核 |
| headcount | int | 可空 | 公告级总人数，未知 NULL（**NULL 不等于 0**） |
| first_seen | timestamp | NOT NULL | 首次入库时间；**幂等：重跑不变** |
| last_seen | timestamp | NOT NULL | 最近抓取时间；**每次 upsert 更新** |
| is_active | boolean | NOT NULL | 由 `is_active(deadline, today)` 派生 |

## positions（岗位事实表）

| 字段 | 类型 | 空值语义 | 来源 / 说明 |
|---|---|---|---|
| announcement_url | text | NOT NULL | FK → announcements.url（孤儿行不允许，dbt relationships 测试挡住） |
| source | text | NOT NULL | 同上 |
| region | text | 可空 | 继承公告，可被岗位表覆盖 |
| unit | text | NOT NULL | 单位/公司名（去重键第 1 段） |
| name | text | NOT NULL | 岗位名（去重键第 2 段） |
| headcount | int | 可空 | 岗位人数 |
| education_raw | text | 可空 | 原文学历列（如 “本科及以上”） |
| major_raw | text | 可空 | 原文专业列（如 “计算机类不限”） |
| target_raw | text | 可空 | 原文招聘对象/其他条件列（选调/应届等词从这里判） |
| degree_ok | boolean | NOT NULL | `parse_degree(education_raw).degree_ok` |
| fresh_ok | boolean | NOT NULL | `parse_fresh(target_raw 或公告正文).fresh_grad` |
| major_unlimited | boolean | NOT NULL | `parse_major(major_raw).major_unlimited` |
| major_cs | boolean | NOT NULL | `parse_major(major_raw).major_cs` |
| match | boolean | NOT NULL | `major_unlimited OR major_cs` |
| first_seen / last_seen | timestamp | NOT NULL | 同公告级语义 |
| dedupe_key | text(16 hex) | NOT NULL，UNIQUE | `make_dedupe_key(unit, name, region)`；**upsert 冲突键** |

## mart_jobs_active（在报岗位宽表）

| 字段 | 类型 | 说明 |
|---|---|---|
| row_id | text | = `positions.dedupe_key`（稳定引用 id；Copilot `id_field=row_id`） |
| source_url | text | 公告链接（非空；Copilot `source_url_field`，为空会被 NO_CITATION 拒答） |
| region / unit / name / headcount | — | 同 positions |
| degree_ok / fresh_ok / major_unlimited / major_cs / match | boolean | 同 positions（口径列不在此重算） |
| publish_date / deadline | date | 可空 |
| days_to_deadline | int | `deadline - current_date`；deadline 空则 NULL |
| needs_manual_review | boolean | deadline 无法解析（is_active=unknown_treated_active）时为 true |
| first_seen / last_seen | timestamp | 同 positions |
| data_as_of | date | 快照日 = `max(last_seen)::date`（Copilot `data_as_of_field`） |

**包含语义**：只含 `active = true` 的岗位（deadline NULL 默认在报）；跨来源同 dedupe_key 只保留一条（按 first_seen 最早）。

## mart_jobs_daily（趋势）

| 字段 | 说明 |
|---|---|
| stat_date | 统计日（date） |
| region / source | 维度（region 可空） |
| new_count | 当日 `first_seen::date = stat_date` 的新增岗位数 |
| expired_count | 当日到期（`deadline = stat_date - 1`）的岗位数 |
| active_count | 当日仍在报（deadline NULL 或 `deadline >= stat_date`）的岗位数 |
| match_count | 上述在报中 `match = 1` 的数量 |

## mart_data_quality（数据质量）

| 字段 | 说明 |
|---|---|
| stat_date | 快照日 |
| source | 来源 |
| fetched_count | 原始行数 |
| parsed_count | 关键字段（unit/name/education_raw/major_raw/announcement_url）齐全的行数 |
| parse_fail_rate | `1 - parsed_count/fetched_count`（0 行记 0） |
| missing_rate | 关键字段缺失率（`1 - parsed_count/fetched_count`，与上同源，按字段可扩展） |
| duplicate_rate | `1 - distinct(dedupe_key)/fetched_count` |
| dead_letter_open | 该来源未处理死信数（真实管道从 `DeadLetterQueue` 导出快照；dbt 用 seed `dead_letters_snapshot.csv` 注入） |

## 空值约定（统一）

- 文本 NULL 与空串等价视为“未知”，但 `*_raw` 保留原样（便于人工核对）；解析派生列**永不 NULL**（false 表示“未命中/不可报”，不是“未知”）。
- 数字 NULL = 未披露，**不填 0**；聚合时 `coalesce(sum, 0)` 仅在展示层用。
- 时间列一律 timestamptz（UTC）；date 列来自文本解析，失败即 NULL + 标记待人工复核。
- 幂等：同一批数据重跑，`first_seen` 不变、`last_seen` 更新、行数与口径列 hash 不变。

## 来源与合规

- 只抓公开信息；遵守 robots/ToS；域名级限速 + UA 标识（`hermes-ingest/0.1`）。
- 报表/接口只输出摘要字段 + 原文链接，不全文转载（`raw_text` 仅私有库）。
- 原文快照 `raw_announcements.payload_hash` 用于源站变更告警。
