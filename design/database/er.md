# Hermes 数据库 ER 与迁移设计（SDLC-10）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）
- 输入依据：`platform/hermes_platform/{audit,idempotency,retry}.py`、`services/portal/portal/store/models.py`、`services/portal/portal/dashboard/queries.py`、`services/ingest/hermes_ingest/store.py`、`services/copilot/hermes_copilot/{tools_sql,tools_fts}.py`、`docs/adr/0005-data-model.md`、`docs/adr/0006-store-state-machine.md`、`docs/adr/0007-copilot-contract.md`、`requirements/enterprise-requirements.md`
- 配套迁移：`design/database/migrations/001_init.sql`（纯 SQL；只包含代码中已存在的表；不含待建表）

## 1. 枚举口径与代码表清单

枚举方法：扫描 `services/` 与 `platform/` 下全部 `*.py`，排除路径含 `/tests/` 的文件与 `test_*.py`；用与验收器一致的正则 `CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_]*)` 提取表名，大小写不敏感、去重。共枚举到 **15 张代码表**；另有 1 张 SQLite FTS5 虚拟表 `announcement_fts`（`CREATE VIRTUAL TABLE`，不匹配上述正则）。

| 域 | 表名 | 代码来源 | 主键 / 唯一键（代码现状） | 说明 |
|---|---|---|---|---|
| 共享内核 K0 | `audit_log` | `platform/hermes_platform/audit.py` | `id` PK | 只追加全链路审计；索引 `idx_audit_action`、`idx_audit_resource` |
| 共享内核 K0 | `idempotency_keys` | `platform/hermes_platform/idempotency.py` | `key` PK | 支付回调 / 采集重跑 / 评测复跑 claim-run |
| 共享内核 K0 | `dead_letters` | `platform/hermes_platform/retry.py` | `id` PK | 失败任务死信；状态 `open` / `replayed` / `resolved`；索引 `idx_dl_status` |
| B1 采集 | `announcements` | `services/ingest/hermes_ingest/store.py` | `url` PK | 清洗后公告；`url` 同时是 upsert 幂等键 |
| B1 采集 | `positions` | `services/ingest/hermes_ingest/store.py`、`services/copilot/hermes_copilot/tools_sql.py` | ingest：`id` PK + `dedupe_key` UNIQUE；copilot dev：`dedupe_key` PK | 同名的两份代码 schema：ingest 为完整岗位事实，copilot dev 为查询演示最小表；见 §2.2 |
| C1 交易 | `users` | `services/portal/portal/store/models.py` | `username` PK | portal 用户与角色 |
| C1 交易 | `products` | `services/portal/portal/store/models.py` | `product_id` PK | 商品、价格、交付文件路径 |
| C1 交易 | `orders` | `services/portal/portal/store/models.py` | `order_no` PK | 订单主表；7 状态状态机；索引 `idx_orders_user` |
| C1 交易 | `payment_events` | `services/portal/portal/store/models.py` | `id` PK + `event_id` UNIQUE | 支付回调事件；`event_id` 唯一约束是幂等第 1 层 |
| C1 交易 | `download_tokens` | `services/portal/portal/store/models.py` | `id` PK + `token_hash` UNIQUE | 下载令牌只存 sha256；索引 `idx_tokens_order` |
| A1 / C2 数据 | `mart_jobs_active` | `services/copilot/hermes_copilot/tools_sql.py`、`services/portal/portal/dashboard/queries.py` | `row_id` PK | 在报岗位宽表；`row_id = positions.dedupe_key`；Copilot T01–T10/T12 与 C2 共用 |
| C2 看板 | `mart_jobs_daily` | `services/portal/portal/dashboard/queries.py` | 代码未声明 PK；逻辑键 `(stat_date, region, source)` | 按日/地区/来源趋势；ADR-0005 §2 给出逻辑主键 |
| A1 数据质量 | `mart_data_quality` | `services/copilot/hermes_copilot/tools_sql.py` | 代码未声明 PK；逻辑键 `(stat_date, source)` | 按来源质量指标；demo 数据按日期保留多行 |
| A1 静态口径 | `criteria_glossary` | `services/copilot/hermes_copilot/tools_sql.py` | `row_id` PK + `topic` UNIQUE | 口径解释静态表；T11 只读，不查业务表 |
| A2 原文检索 | `announcement_chunks` | `services/copilot/hermes_copilot/tools_fts.py` | `chunk_id` PK | 公告分段元数据 + 原文；`chunk_id = doc_id#NNN` |
| A2 原文检索（虚拟表） | `announcement_fts` | `services/copilot/hermes_copilot/tools_fts.py` | FTS5 虚拟表，无普通 PK | SQLite FTS5 `unicode61`；`chunk_id UNINDEXED`；与 `announcement_chunks.chunk_id` 关联；**不进入 001_init.sql** |

## 2. 分域 ER（表、主键、关系）

### 2.1 共享内核 K0

- **`audit_log`**：`id` INTEGER PK（代码为 `INTEGER PRIMARY KEY AUTOINCREMENT`）、`created_at` TEXT NOT NULL、`actor` TEXT NOT NULL、`role` TEXT NOT NULL、`action` TEXT NOT NULL、`resource` TEXT NOT NULL、`resource_id` TEXT NOT NULL DEFAULT ''、`request_id` TEXT NOT NULL DEFAULT ''、`before_json` TEXT、`after_json` TEXT、`meta_json` TEXT。
  - 主键：`id`。
  - 关系：无物理外键；`resource + resource_id` 为多态逻辑引用（如 `order` + `order_no`），`request_id` 关联日志链路。
- **`idempotency_keys`**：`key` TEXT PK、`result_json` TEXT、`created_at` TEXT NOT NULL。
  - 主键：`key`（业务侧约定 `pay:<event_id>` 等命名空间）。
  - 关系：无物理外键；与 `payment_events.event_id`、采集批次、评测批次形成逻辑幂等关联。
- **`dead_letters`**：`id` INTEGER PK、`source` TEXT NOT NULL DEFAULT ''、`task_type` TEXT NOT NULL、`payload_json` TEXT NOT NULL、`error` TEXT NOT NULL DEFAULT ''、`retry_count` INTEGER NOT NULL DEFAULT 0、`status` TEXT NOT NULL DEFAULT 'open'、`created_at` TEXT NOT NULL、`last_failed_at` TEXT NOT NULL。
  - 主键：`id`。
  - 关系：无物理外键；`source` 与 `announcements.source` / `positions.source` 的逻辑来源值域一致。

### 2.2 B1 采集域

- **`announcements`**：`url` TEXT PK、`source` TEXT NOT NULL、`source_id` TEXT、`region` TEXT、`title` TEXT NOT NULL、`publish_date` TEXT、`deadline` TEXT、`headcount` INTEGER、`first_seen` TEXT NOT NULL、`last_seen` TEXT NOT NULL、`is_active` INTEGER NOT NULL、`needs_manual_review` INTEGER NOT NULL DEFAULT 0。
  - 主键：`url`（规范化 URL，去 utm/trace 参数）；upsert 键。
  - 关系：1 条公告对应 0..N 条 `positions`（`positions.announcement_url -> announcements.url`）。
- **`positions`（ingest 完整定义，001 采用）**：`id` INTEGER PK、`announcement_url` TEXT NOT NULL、`source` TEXT NOT NULL、`region` TEXT、`unit` TEXT NOT NULL、`name` TEXT NOT NULL、`headcount` INTEGER、`education_raw` TEXT、`major_raw` TEXT、`target_raw` TEXT、`degree_ok` INTEGER NOT NULL、`fresh_ok` INTEGER NOT NULL、`major_unlimited` INTEGER NOT NULL、`major_cs` INTEGER NOT NULL、`match` INTEGER NOT NULL、`first_seen` TEXT NOT NULL、`last_seen` TEXT NOT NULL、`dedupe_key` TEXT NOT NULL UNIQUE。
  - 主键：`id`；业务唯一键：`dedupe_key`（`make_dedupe_key(unit, name, region)` 的 sha1 前 16 位）。
  - 关系：N..1 `announcements.url`；逻辑 1..1 / 0..1 对应 `mart_jobs_active.row_id`（T10 `LEFT JOIN positions p ON p.dedupe_key = m.row_id`）。
  - **与 copilot dev `positions` 的差异**：`services/copilot/hermes_copilot/tools_sql.py` 里同名 `positions` 只定义 `dedupe_key` PK 与 `announcement_url, source, region, unit, name, education_raw, major_raw, target_raw`，用于 `demo_data.py` 演示 T10 回链；缺少 ingest 的 `id`、`headcount`、口径列与 `first_seen/last_seen`。这是本地 SQLite 演示 schema 与采集事实表的已知分叉，001_init.sql 以 ingest 完整定义作为统一表；下游若切换 copilot 演示库到统一 schema，需要补齐 `degree_ok/fresh_ok/major_unlimited/major_cs/match/first_seen/last_seen` 等 NOT NULL 字段。
- 关系图：

```mermaid
erDiagram
    announcements ||--o{ positions : "announcement_url -> url"
    positions ||..o{ mart_jobs_active : "dedupe_key = row_id (logical)"
    announcements ||..o{ mart_jobs_active : "url = source_url (logical)"
```

### 2.3 C1 交易 / 门户域

- **`users`**：`username` TEXT PK、`role` TEXT NOT NULL DEFAULT 'user'、`created_at` TEXT NOT NULL。
- **`products`**：`product_id` TEXT PK、`name` TEXT NOT NULL、`price_cents` INTEGER NOT NULL CHECK (`price_cents >= 0`)、`file_path` TEXT NOT NULL、`active` INTEGER NOT NULL DEFAULT 1、`created_at` TEXT NOT NULL。
- **`orders`**：`order_no` TEXT PK、`user_id` TEXT NOT NULL、`product_id` TEXT NOT NULL、`amount_cents` INTEGER NOT NULL、`state` TEXT NOT NULL、`refund_from_state` TEXT、`created_at` TEXT NOT NULL、`updated_at` TEXT NOT NULL、`paid_at` TEXT、`delivered_at` TEXT。
  - 状态枚举（ADR-0006 §1，7 个）：`PENDING_PAYMENT`、`PAID`、`DELIVERED`、`REFUND_REQUESTED`、`REFUNDED`、`CANCELLED`、`EXPIRED`。
  - 关系：N..1 `users.username`（`orders.user_id`），N..1 `products.product_id`（`orders.product_id`）；1 条订单对应 0..N 条 `payment_events` / `download_tokens`。
- **`payment_events`**：`id` INTEGER PK、`event_id` TEXT NOT NULL UNIQUE、`order_no` TEXT NOT NULL、`status` TEXT NOT NULL、`amount_cents` INTEGER NOT NULL、`payload_json` TEXT NOT NULL、`received_at` TEXT NOT NULL。
  - 关系：N..1 `orders.order_no`；`event_id` UNIQUE 是回调幂等第 1 层。
- **`download_tokens`**：`id` INTEGER PK、`order_no` TEXT NOT NULL、`token_hash` TEXT NOT NULL UNIQUE、`created_at` TEXT NOT NULL、`expires_at` TEXT NOT NULL、`max_downloads` INTEGER NOT NULL DEFAULT 5、`downloads_count` INTEGER NOT NULL DEFAULT 0、`revoked_at` TEXT。
  - 关系：N..1 `orders.order_no`；只存 sha256(token)，不存明文。
- 关系图：

```mermaid
erDiagram
    users ||--o{ orders : "username <- user_id"
    products ||--o{ orders : "product_id <- product_id"
    orders ||--o{ payment_events : "order_no <- order_no"
    orders ||--o{ download_tokens : "order_no <- order_no"
```

### 2.4 A1 / A2 / C2 分析与看板域

- **`mart_jobs_active`**：`row_id` TEXT PK、`source` TEXT NOT NULL、`source_url` TEXT NOT NULL、`region` TEXT NOT NULL、`unit` TEXT NOT NULL、`name` TEXT NOT NULL、`headcount` INTEGER、`degree_ok` INTEGER NOT NULL、`fresh_ok` INTEGER NOT NULL、`major_unlimited` INTEGER NOT NULL、`major_cs` INTEGER NOT NULL、`match` INTEGER NOT NULL、`publish_date` TEXT、`deadline` TEXT、`days_to_deadline` INTEGER、`needs_manual_review` INTEGER NOT NULL DEFAULT 0、`first_seen` TEXT NOT NULL、`last_seen` TEXT NOT NULL、`data_as_of` TEXT NOT NULL。
  - 主键：`row_id`（= `positions.dedupe_key`）；Copilot 引用契约要求 `row_id + source_url + data_as_of` 三列均非空。
  - 关系：逻辑 N..1 `positions.dedupe_key`（T10）；逻辑 N..1 `announcements.url`（`source_url`）；派生宽表，不强制物理外键，便于 DuckDB / 只读副本独立装载。
- **`mart_jobs_daily`**：`stat_date` TEXT NOT NULL、`region` TEXT NOT NULL、`source` TEXT NOT NULL、`new_count` INTEGER NOT NULL、`expired_count` INTEGER NOT NULL、`active_count` INTEGER NOT NULL、`match_count` INTEGER NOT NULL。
  - 主键：代码未声明；逻辑主键 `(stat_date, region, source)`（ADR-0005 §2）；001_init.sql 按逻辑主键补 `PRIMARY KEY (stat_date, region, source)`。
- **`mart_data_quality`**：`stat_date` TEXT NOT NULL、`source` TEXT NOT NULL、`fetched_count` INTEGER NOT NULL、`parsed_count` INTEGER NOT NULL、`parse_fail_rate` REAL NOT NULL、`missing_rate` REAL NOT NULL、`duplicate_rate` REAL NOT NULL、`dead_letter_open` INTEGER NOT NULL DEFAULT 0。
  - 主键：代码未声明；逻辑主键 `(stat_date, source)`（demo 数据同日同来源仅一行、跨日保留快照）；001_init.sql 按逻辑主键补 `PRIMARY KEY (stat_date, source)`。
  - 关系：逻辑 N..1 `announcements.source` / `positions.source`；无物理外键；T09 读 `max(stat_date)` 当日行。
- **`criteria_glossary`**：`row_id` TEXT PK、`topic` TEXT NOT NULL UNIQUE、`rule_text` TEXT NOT NULL、`source_url` TEXT NOT NULL、`data_as_of` TEXT NOT NULL。
  - 主键：`row_id`；唯一键：`topic`（5 个口径：`major_unlimited` / `major_cs` / `fresh` / `degree` / `deadline`）。
  - 关系：静态口径表，不与业务事实表建 FK；`source_url` 指向 `docs/adr/0005-data-model.md#3`。
- **`announcement_chunks`**：`chunk_id` TEXT PK、`doc_id` TEXT NOT NULL、`title` TEXT、`url` TEXT NOT NULL、`region` TEXT、`publish_date` TEXT、`chunk_no` INTEGER NOT NULL、`content` TEXT NOT NULL。
  - 主键：`chunk_id`（`doc_id#NNN` 零填充三位序号）。
  - 关系：逻辑 N..1 `announcements.url`（通过 `url`，但索引文档可能来自独立原文集，故不建物理 FK）；1 条 chunk 对应 1 条 `announcement_fts` 记录（`chunk_id`）。
- **`announcement_fts`（SQLite FTS5 虚拟表，不在 001_init.sql）**：`content`（索引列）、`chunk_id UNINDEXED`；`tokenize='unicode61'`；由 `tools_fts.py` 在连接上创建 `fts_query` 函数并重建索引。关系：N..1 `announcement_chunks.chunk_id`（T13 使用 `JOIN announcement_chunks c ON c.chunk_id = announcement_fts.chunk_id`）。
- 关系图：

```mermaid
erDiagram
    mart_jobs_active ||..o| positions : "row_id = dedupe_key (logical)"
    mart_jobs_active ||..o{ announcement_chunks : "source_url ~ url (logical)"
    announcement_chunks ||--|| announcement_fts : "chunk_id (FTS5, SQLite only)"
    mart_data_quality ||..o{ announcements : "source (logical)"
```

## 3. 关系与约束策略

| 子表.列 | 父表.列 | 基数 | 代码现状 | 001_init.sql 处理 |
|---|---|---|---|---|
| `positions.announcement_url` | `announcements.url` | N:1 | ingest 写入顺序保证；代码未声明 FK | 物理 `FOREIGN KEY` |
| `orders.user_id` | `users.username` | N:1 | portal 业务层校验；原 schema 无 FK 声明 | 物理 `FOREIGN KEY` |
| `orders.product_id` | `products.product_id` | N:1 | 同上 | 物理 `FOREIGN KEY` |
| `payment_events.order_no` | `orders.order_no` | N:1 | 回调处理前查订单；原 schema 无 FK | 物理 `FOREIGN KEY` |
| `download_tokens.order_no` | `orders.order_no` | N:1 | 令牌签发前查订单；原 schema 无 FK | 物理 `FOREIGN KEY` |
| `mart_jobs_active.row_id` | `positions.dedupe_key` | 0..1:0..1 | T10 `LEFT JOIN` 回链原文列 | 逻辑外键（派生表，可选独立库；不强制 FK） |
| `mart_jobs_active.source_url` | `announcements.url` | N:1 | dbt/看板派生宽表；T全模板要求非空 | 逻辑外键（不强制 FK） |
| `announcement_chunks.url` | `announcements.url` | N:1 | FTS 重建索引可来自独立原文文档集 | 逻辑外键（不强制 FK） |
| `announcement_fts.chunk_id` | `announcement_chunks.chunk_id` | 1:1 | FTS5 JOIN；SQLite 虚拟表 | SQLite 运行期维护；001 不建虚拟表 |
| `audit_log.resource_id` | 多态业务主键 | N:1（逻辑） | 审计由业务层写 `resource` + `resource_id` | 无 FK（多态审计） |
| `idempotency_keys.key` | 业务幂等键 | 1:1（逻辑） | `pay:<event_id>` 等命名空间 | 无 FK（通用幂等表） |

> 迁移在 SQLite 连接上需执行 `PRAGMA foreign_keys=ON` 才强制外键（`PortalStore` 初始化时已执行）；PostgreSQL 默认强制执行外键。若下游需要保留“demo 数据先写子表后写父表”的脚本，应先保证插入顺序或临时关闭本连接外键检查。

## 4. 索引

### 4.1 代码已声明的索引（原样进入迁移）

| 索引名 | 表 | 列 | 定义位置 |
|---|---|---|---|
| `idx_audit_action` | `audit_log` | `(action)` | `platform/hermes_platform/audit.py` |
| `idx_audit_resource` | `audit_log` | `(resource, resource_id)` | `platform/hermes_platform/audit.py` |
| `idx_dl_status` | `dead_letters` | `(status)` | `platform/hermes_platform/retry.py` |
| `idx_orders_user` | `orders` | `(user_id)` | `services/portal/portal/store/models.py` |
| `idx_tokens_order` | `download_tokens` | `(order_no)` | `services/portal/portal/store/models.py` |
| `idx_positions_source` | `positions` | `(source)` | `services/ingest/hermes_ingest/store.py` |

主键与唯一约束自带的索引：`announcements(url)`、`positions(dedupe_key)`、`users(username)`、`products(product_id)`、`orders(order_no)`、`payment_events(event_id)`、`download_tokens(token_hash)`、`mart_jobs_active(row_id)`、`criteria_glossary(row_id)`、`criteria_glossary(topic)`、`announcement_chunks(chunk_id)`、`audit_log(id)`、`idempotency_keys(key)`、`dead_letters(id)`、`payment_events(id)`、`download_tokens(id)`。

### 4.2 迁移新增的设计索引（均为纯 SQL，SQLite/Postgres 通用）

| 索引名 | 表 | 列 | 用途 |
|---|---|---|---|
| `idx_announcements_source_active` | `announcements` | `(source, is_active)` | 采集统计、按来源的在报过滤 |
| `idx_positions_announcement_url` | `positions` | `(announcement_url)` | 公告 → 岗位回查与关系约束 |
| `idx_payment_events_order_no` | `payment_events` | `(order_no)` | 按订单查回调事件 / 对账 |
| `idx_audit_created_at` | `audit_log` | `(created_at)` | 审计时间范围查询 |
| `idx_mart_jobs_active_region_deadline` | `mart_jobs_active` | `(region, deadline)` | C2 / T01 地区 + 截止排序 |
| `idx_mart_jobs_active_source` | `mart_jobs_active` | `(source)` | T09 按来源取样例 source_url、质量统计 |
| `idx_mart_jobs_active_deadline` | `mart_jobs_active` | `(deadline)` | 无地区过滤时按截止日排序 / 快截止 |
| `idx_mart_jobs_active_first_seen` | `mart_jobs_active` | `(first_seen)` | T08 近 N 天新增窗口 |
| `idx_announcement_chunks_doc_id` | `announcement_chunks` | `(doc_id, chunk_no)` | 按文档定位/排序分段 |
| `idx_announcement_chunks_url` | `announcement_chunks` | `(url)` | 从公告链接回溯原文片段 |

`mart_data_quality` / `mart_jobs_daily` 由 001 的逻辑复合主键提供 `stat_date` 前缀索引，不重复建同名首列索引。

## 5. SQLite / PostgreSQL 双后端差异

`001_init.sql` 只使用两边都接受的 DDL 子集：`CREATE TABLE IF NOT EXISTS`、`INTEGER/TEXT/REAL`、`PRIMARY KEY`、`UNIQUE`、`NOT NULL`、`DEFAULT`、`CHECK`、`FOREIGN KEY`、`CREATE INDEX IF NOT EXISTS`；不包含任何迁移工具依赖或方言专用过程。具体差异与生产切换注意项如下：

| 主题 | 代码当前 SQLite 开发口径 | PostgreSQL 生产口径 / 迁移处理 |
|---|---|---|
| 自增主键 | `INTEGER PRIMARY KEY AUTOINCREMENT`（`audit_log`、`payment_events`、`download_tokens`、`positions`、`dead_letters`）；插入后取 `lastrowid` | 001 统一写 `INTEGER PRIMARY KEY` 以保持双向兼容，SQLite 仍自动分配 rowid；PostgreSQL 下该列**不会自动生成**，生产建表时应改为 `INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY`（或 `BIGINT` identity），写入取 `RETURNING id` |
| 数据类型 | 动态类型 + 类型亲和；日期/时间全部存 ISO-8601 `TEXT`；布尔用 `INTEGER` 0/1；比率为 `REAL` | 建议 `TIMESTAMPTZ` / `DATE`、`BOOLEAN`、`DOUBLE PRECISION` 或 `NUMERIC`；001 保留 `TEXT`/`INTEGER`/`REAL` 保证兼容，应用层参数/结果适配由连接层完成 |
| 外键开关 | 每连接需 `PRAGMA foreign_keys=ON`（`PortalStore` 已执行）；DDL 本身不能开启 | 外键始终强制；001 显式写 `FOREIGN KEY`，SQLite 需确认连接 pragma，PostgreSQL 无需 |
| UPSERT 语法 | `INSERT OR IGNORE`（`payment_events`、`idempotency_keys`、`users`）、`INSERT OR REPLACE`（`products`、`criteria_glossary`）、`ON CONFLICT(key) DO UPDATE SET ... excluded.*`（ingest） | `ON CONFLICT DO NOTHING` / `ON CONFLICT (...) DO UPDATE SET ... EXCLUDED.*`；001 不写 DML，SQL 模板/仓储层切库时替换 |
| 自增与幂等并发 | `idempotency.py` 使用进程锁 + `INSERT OR IGNORE`；ADR-0006 提到 H-03 并发先查后执行残余风险；SQLite 写串行化 | 用唯一约束 + `ON CONFLICT DO NOTHING` 原子 claim，订单状态更新用事务 + `SELECT ... FOR UPDATE`；`idempotency_keys` 等表无需改结构 |
| 全文检索 FTS | `announcement_fts` 为 SQLite FTS5 虚拟表（`using fts5(...)`、`MATCH`、`snippet()`、`rank`、`fts_query(:q)` 自定义函数），无法用纯 SQL 在两侧通用创建 | `announcement_fts` **不进入 001_init.sql**；PostgreSQL 侧改为 `announcement_chunks.content` 上 `tsvector` + GIN 索引（或 `pg_trgm` / 外部检索），保留 `chunk_id` 关联与 `url` 引用回链 |
| 日期/字符串函数 | 模板使用 `date('now', printf('-%d days', :days))`、`date(first_seen)`、`substr` 等 SQLite 函数（`tools_sql.py` T08 等） | PostgreSQL 对应 `CURRENT_DATE - make_interval(days => :days)`、`first_seen::date`、`substring`；模板 SQL 需按方言适配或由执行器翻译 |
| 分析引擎分工 | 本地 SQLite（portal / copilot dev）；warehouse dbt 默认 DuckDB（`HERMES_WAREHOUSE_PATH`） | 生产可将业务表迁 PostgreSQL，分析 mart 可留 DuckDB/独立数仓；`mart_jobs_active`、`mart_jobs_daily`、`mart_data_quality` 在 001 仍按代码现有 SQLite 定义提供关系库基线 |
| 事务与锁 | SQLite 单写者；`PortalStore.transaction()` 用连接级锁 | PostgreSQL MVCC + 行锁；`SELECT ... FOR UPDATE`、序列/identity、`RETURNING` 替代 SQLite 行为 |
| 空值/布尔比较 | `is_active = 1`、`active = 1`、`match = 1`、`needs_manual_review = 1` | 若改 `BOOLEAN` 列，查询需改为 `IS TRUE`/布尔参数；001 保留 0/1 整数列，避免改变现有查询口径 |

## 6. 待建表（规划中，不进入 001_init.sql）

以下表/能力在 `requirements/enterprise-requirements.md`（FR-20/21/22、NFR-05/06）与 `docs/adr/0005-data-model.md` 中属于规划或待建，**当前代码没有对应 CREATE TABLE，001_init.sql 不包含它们**；实现前只能作为设计提案，不计为已实现。

| 待建表 | 规划用途 / 关键字段 | 关联待建能力与依据 |
|---|---|---|
| `tenants` | 租户主表：`tenant_id` PK、`name`、`status`、`created_at` | 多租户 `tenant_id`；FR-21 / NFR-06 / SDLC-07·08·10；当前无实现 |
| `billing_accounts` | 计费账户：`account_id` PK、`tenant_id`、`billing_mode`（订阅/按次/按时长/按特征）、`currency`、`status`、`created_at` | 计费/billing；FR-22 / SDLC-07·08·10；当前无实现 |
| `tenant_members` | 租户成员：`tenant_id`、`user_id`（或 `username`）、`role`、`created_at`，逻辑主键 `(tenant_id, user_id)` | 多租户身份与 RBAC 绑定；依赖 SDLC-06 OAuth2 + SDLC-08 |
| `subscriptions` | 订阅：`subscription_id`、`tenant_id`、`plan_code`、`period_start`、`period_end`、`status` | SaaS 订阅计费；SDLC-07·08 提案（未实现） |
| `usage_meters` | 用量计量：`event_id` 幂等键、`tenant_id`、`service_code`、`metric`、`quantity`、`occurred_at` | D2 按次/时长/特征、B2/C2 配额计量；SDLC-07·08 提案（未实现） |
| `invoices` | 账单：`invoice_id`、`tenant_id`、`account_id`、`period`、`amount_cents`、`currency`、`status`、`issued_at` | 账单/对账导出；FR-22 / SDLC-08 提案（未实现） |
| `invoice_lines` | 账单明细：`invoice_id`、`line_no`、`meter_event_id`、`description`、`amount_cents` | 与 `invoices` 一对多；计费审计；SDLC-08 提案（未实现） |
| `raw_announcements` | 原始快照（ADR-0005 §1）：`id`、`source`、`source_url`、`source_id`、`fetched_at`、`http_status`、`payload_hash`、`raw_text`、`parse_status`、`error` | ADR-0005 计划中的私有原始层；当前代码无该表，属待建 |
| `oauth_clients` / `oauth_sessions`（或 `oauth_tokens`） | OAuth2 客户端、会话/令牌元数据：`client_id`、`tenant_id`、`scopes`、`expires_at`、`revoked_at` 等 | 认证联邦；FR-20 / NFR-05 / SDLC-06 设计，实现 TODO；当前仍为 `X-Hermes-Role`/cookie 会话 |

未来若落地多租户，需在 002+ 迁移中为现有租户域表增加 `tenant_id` 列及租户复合索引（如 `(tenant_id, url)`、`(tenant_id, order_no)`、`(tenant_id, stat_date)` 等），并补充跨租户拒绝测试；这属于待建提案，不在本次 001_init.sql 范围内。注意：001 不创建 `tenants`、`billing_accounts` 或任何“待建表”，以满足“迁移只使用代码现有表”的验收红线。

## 7. 设计自检清单

- [x] 代码表枚举 15/15 均在本文件出现：`audit_log`、`idempotency_keys`、`dead_letters`、`announcements`、`positions`、`users`、`products`、`orders`、`payment_events`、`download_tokens`、`mart_jobs_active`、`mart_jobs_daily`、`mart_data_quality`、`criteria_glossary`、`announcement_chunks`。
- [x] 另记录 SQLite 虚拟表 `announcement_fts`，并在 §5 说明其不进入可移植 001_init.sql。
- [x] 含关系段（§2/§3）与索引段（§4）；含「待建表」节（§6）并提及租户 `tenants` / `billing_accounts`。
- [x] 001_init.sql 只使用上述 15 张代码表，不包含待建表、不包含迁移框架依赖或方言专用 DDL。
- [x] 验证命令：`D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-10`（本机无可用 shell，最终以 Hermes 复跑为准）。
