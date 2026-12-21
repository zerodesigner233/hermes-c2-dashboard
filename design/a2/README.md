# A2 · 公告原文 RAG-lite 子系统设计（SDLC-07）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）——只出设计/契约，不改实现代码
- 事实基线：`docs/adr/0002-controlled-copilot-merge.md`、`docs/adr/0007-copilot-contract.md`、`services/copilot/hermes_copilot/tools_fts.py`、`services/copilot/hermes_copilot/api/main.py`、`services/copilot/contracts/tools.contract.json`、`services/copilot/contracts/eval_metrics.md`、`services/copilot/README.md`
- 状态标记：**已实现（证据）** / **提案（未实现）** / **待建** / **非目标**。

## 1. 现状

### 1.1 合并定位（对齐 ADR-0002）

- A2 不是第二个服务、不是第二个部署：它与 A1 共用 `services/copilot`、共用 `POST /ask`、共用 `ToolRegistry` / `ReadOnlyExecutor` / `compose_answer` / 拒答矩阵 / 审计 / trace / 评测 runner（`docs/adr/0002-controlled-copilot-merge.md`）。
- A2 的差异只在检索后端：SQLite FTS5 公告原文片段（模板 `T13`，名字 `announcement_fulltext_search`），契约见 `docs/adr/0007-copilot-contract.md` §3。
- 规模声明（已写死，不得夸大）：50 篇公告是小范围可行性验证，不是大规模检索（`docs/adr/0007-copilot-contract.md` §3）。

### 1.2 检索实现现状（`services/copilot/hermes_copilot/tools_fts.py`）

| 项 | 代码事实 |
|---|---|
| 分段常量 | `TARGET_CHARS = 500`、`HARD_MAX_CHARS = 600`、`OVERLAP_CHARS = 60`、`MIN_CHARS = 50`、`MAX_QUERY_CHARS = 80` |
| 分段函数 | `chunk_text()`：按段落打包 300–500 字（硬上限 600）、相邻重叠 60 字、尾段 <50 字并回上一段 |
| 表结构 | `announcement_chunks(chunk_id PK, doc_id, title, url, region, publish_date, chunk_no, content)`；`announcement_fts USING fts5(content, chunk_id UNINDEXED, tokenize='unicode61')` |
| chunk_id | `f"{doc_id}#{i:03d}"`（`rebuild_index` 生成） |
| 中文处理 | `space_cjk()` 在 CJK 字符两侧插空格（unicode61 下等效按字匹配）；`fts_query()` 先 NFKC + 去空白 + 截 80 字 + 转义双引号 + 包成 phrase；空串返回 `'""'`（不命中任何行） |
| SQL 函数注册 | 连接必须先 `register_fts_functions(conn)` 注册 `fts_query`，否则 `MATCH` 报 no such function |
| 重建 | `rebuild_index(conn, docs, init_schema=True)`：全量 `DELETE` 后重灌，返回 `{"docs": n, "chunks": m}`；无 HTTP 入口 |
| T13 参数 | `q`（必填 `str`，`max_length=80`）、`region`（可选 `str`，默认 `""`，`max_length=20`） |
| T13 SQL | `MATCH fts_query(:q) AND (:region='' OR c.region=:region) ORDER BY rank`；`snippet(..., '[', ']', '…', 24)`；`max_rows=8` |
| T13 输出列 | `row_id = c.chunk_id`、`source_url = c.url`、`title`、`region`、`publish_date`、`chunk_no`、`snippet`、`data_as_of = max(publish_date)` |
| 降级/拒答 | 有行但缺 `row_id`/`source_url` → `NO_CITATION`；0 行 → `NO_EVIDENCE`（200 `refusal:true`） |

### 1.3 对外端点现状

- A2 没有独立端点；只能经 `services/copilot/hermes_copilot/api/main.py` 的 `POST /ask` 触达（规则 2“公告原文/原文里/文件里说/通知里”或引号引文 → T13；`q` 空 → `CLARIFY` 追问），鉴权与限流门槛与 A1 完全一致（请求头 `X-Hermes-Role`，`/ask` 需 `Permission.QUERY` + `viewer`）。
- `GET /tools`（`Permission.QUERY` + viewer）导出 13 个模板契约，含 T13；`GET /metrics`、`GET /healthz`、`POST /eval/run` 同 A1。
- 契约文件：`services/copilot/contracts/tools.contract.json`（T13 条目）、`services/copilot/contracts/refusal_matrix.md`（`NO_EVIDENCE` 的 A2 用例：`q=不存在的词`）、`services/copilot/contracts/eval_metrics.md`（golden_20 门槛：引用 ≥85%、拒答 100%、索引重建 <5 min）。
- 评测：`services/copilot/hermes_copilot/eval/cases/golden_20.jsonl`（20 条，全部 T13：可答 12、应拒答 8）；`services/copilot/hermes_copilot/eval/runner.py`；报告见 `docs/reports/00-index.md`。
- 演示数据：`services/copilot/hermes_copilot/demo_data.py` 内置 2 篇公告（dev 快照，`services/copilot/README.md`）。

### 1.4 已知边界与缺口

- 无向量库、无 embedding、无重排、无 Redis 缓存、无独立部署（`docs/00-整合总览.md` 明确非目标；`requirements/mvp-boundary.md` 同）。
- 无 `index_version` 持久化、无检索审计扩展字段、无租户隔离、无限流/计费（现状 `rebuild_index` 只返回计数）。

## 2. 设计

设计原则：A2 继续寄生在 `services/copilot` 与 `POST /ask` 上；只扩展现有端点的安全 / 限流 / 租户口径；任何新端点、索引元数据、计费能力标「提案（未实现）」。字段名、枚举、错误码写死。

### 2.1 现有端点上的 A2 扩展（不改 `AskRequest` / `AskResponse`）

| 端点 | A2 相关行为 | 设计补充 | 状态 |
|---|---|---|---|
| POST `/ask` | T13 检索；`q` ≤ 80、`region` ≤ 20；最多 8 行 | 审计 `ask.answered` / `ask.refused` 在 `template_id="T13"` 时追加 `index_version`、`q_len`；不落 `q` 原文与片段（防公告原文进入审计日志） | 扩展字段为提案（未实现）；现有审计已实现（证据） |
| GET `/tools` | 导出 T13 契约 | 保持 13 个模板，不增删 | 已实现（证据） |
| GET `/metrics` | 共用 `hermes_refusals_total`（reason 维度）等 | A2 不新增独立指标名；复用五类指标 | 已实现（证据） |
| GET `/healthz` | 仅服务存活 | 不暴露语料规模/路径（避免信息泄露） | 已实现（证据） |
| POST `/eval/run` | 仅 5 示例 smoke | 不把 golden_20 混入 smoke；正式评测走离线 `eval/runner.py` | 已实现（证据） |

检索限额固定（已实现，不得放大）：`MAX_QUERY_CHARS=80`、`max_rows=8`、`region max_length=20`、`q` 必填；参数越界 → 422 `INVALID_PARAM`（`validate_params_strict`）。

### 2.2 索引版本与重建端点（提案（未实现））

```
index_version 定义（写死）：sha256( concat( sorted(doc_id) 的 f"{doc_id}:{sha256(space_cjk(text))}" ) )[:16]
```

- 提案端点：`POST /admin/announcements/reindex` —— **提案（未实现）**。
  - 权限：`Permission.OPS_REPLAY` 且 `Role.ADMIN`（复用 `platform/hermes_platform/rbac.py`，不新增权限枚举）。
  - 请求体：`{"index_version": "<16hex 可选，乐观并发>", "docs": [{"doc_id","title","url","region","publish_date","text"}]}`；`docs` 条数上限 50（对齐 §3 规模声明），单篇 `text` ≤ 20000 字。
  - 响应：`{"ok": true, "index_version": "<16hex>", "docs": <int>, "chunks": <int>}`；幂等：相同 `docs` 内容（与顺序无关）→ 相同 `index_version`，重复提交不产生重复 chunk。
  - 审计：`action="announcement.reindex"`，字段 `index_version`、`docs`、`chunks`、`request_id`；耗时写 `sql_ms` 风格字段 `rebuild_ms`。
  - 限流：`{tenant_id}:{role}:POST:/admin/announcements/reindex` 1 次/分，burst 1；超限 429 `RATE_LIMITED`（复用 `hermes_platform.errors.RateLimitedError`）。
  - 错误码：`UNAUTHENTICATED`(401) / `PERMISSION_DENIED`(403) / `INVALID_PARAM`(422，docs 超 50、字段缺失、`index_version` 非 16hex) / `INDEX_VERSION_CONFLICT`(409，提案新码) / `RATE_LIMITED`(429)。
- 索引元数据表（提案（未实现），交 SDLC-10 作为待建表单列）：`announcement_index_meta(index_version TEXT PK, doc_count INTEGER, chunk_count INTEGER, built_at TEXT, tenant_id TEXT)`；不进现有迁移脚本。
- 现状 `rebuild_index()` 只写 `announcement_chunks` / `announcement_fts`，不写 `index_version` 与审计 → 标注为缺口。

### 2.3 检索限流、配额与租户（提案（未实现））

- 限流：与 A1 共用 `/ask` 桶口径（`{tenant_id}:{role}:POST:/ask` 30 次/分，burst 10）；A2 不单独开桶，避免绕过 A1 限额。
- 配额（提案值，写死）：每租户每日 `T13` 检索 1000 次；超限 → 429 `QUOTA_EXCEEDED` `{tenant_id, limit:1000, window:"1d"}`。
- 租户隔离（提案（未实现），依赖 SDLC-08/10）：`announcement_chunks` 增加 `tenant_id TEXT NOT NULL`，T13 SQL 追加 `AND c.tenant_id = :tenant_id`；`:tenant_id` 取自认证主体（非客户端头）。当前表无该列 → **待建**。
- 跨租户查询固定返回 0 行 → `NO_EVIDENCE` 拒答（不泄露他租户公告存在性）；对显式跨租户 `doc_id` 的访问 → 403 `TENANT_FORBIDDEN`。

### 2.4 计费口径（提案（未实现））

- 计量事件 `retrieval.billable`：`{tenant_id, template_id:"T13", units:1, q_len, request_id, ts}`；仅 T13 返回 `refusal=false` 且 `needs_clarification=false` 计 1 单位；`NO_EVIDENCE` / `NO_CITATION` / `CLARIFY` / 422 不计费。
- 不按字符、不按 embedding token 计费（无向量化）；账本落 SDLC-10 待建表 `billing_accounts`，本轮不写实现。

### 2.5 提案（未实现）与非目标

| 项 | 内容 | 状态 |
|---|---|---|
| 向量检索 / embedding / rerank | 不做；如未来启动须另立 ADR 并新立任务 | 非目标（`docs/00-整合总览.md`） |
| 独立 A2 服务 / 独立扩缩容 | ADR-0002 明确当前不需要；如需要须加路由分流 | 非目标 |
| 增量索引 / 定时重建 | 现有只有全量 `rebuild_index` | 提案（未实现） |
| 重建 HTTP 端点 / 索引元数据表 / index_version | 见 §2.2 | 提案（未实现） |
| 多租户列与过滤 | 见 §2.3 | 待建（依赖 SDLC-08/10） |
| 限流 / 配额 / 计费 | 见 §2.3–§2.4 | 提案（未实现） |
| 片段级缓存（LRU） | 进程内缓存，当前无 | 提案（未实现） |

## 3. 缺口

| 缺口 | 现状证据 | 影响 | 挂接 | 状态 |
|---|---|---|---|---|
| 无独立端点/独立服务 | `docs/adr/0002-controlled-copilot-merge.md`、`services/copilot/hermes_copilot/api/main.py` | 设计如此，非缺陷；不能独立扩缩容/独立权限 | — | 非目标 |
| 向量库 / embedding / 重排 / Redis | `docs/00-整合总览.md`、`requirements/mvp-boundary.md` §4 | 仅词面匹配，语义召回弱 | — | 非目标 |
| `announcement_chunks` 无 `tenant_id` | `services/copilot/hermes_copilot/tools_fts.py` 表定义 | 无法按租户隔离公告语料 | SDLC-08 / SDLC-10（待建表/迁移） | 待建 |
| 无 `index_version` 持久化与重建审计 | `rebuild_index()` 只返回 `{docs, chunks}` | 无法核对索引版本/回滚/审计 | 本设计 §2.2 + SDLC-10 | 提案（未实现） |
| 重建无 HTTP 入口 | 仅 Python 函数 `rebuild_index` | 运维只能改代码重建 | 本设计 §2.2 | 提案（未实现） |
| 限流 / 配额 / 计费未接 | `platform/hermes_platform/retry.py` 有 `RateLimiter` 未被调用；`docs/qa/defects-01.md` L-01 | 无过载保护、无变现口径 | SDLC-06 网关 + 本设计 §2.3–§2.4 + SDLC-10 | 待建 |
| OAuth2 身份 | `platform/hermes_platform/rbac.py` 仅角色集合；`docs/qa/defects-01.md` H-01/H-02 | 请求头可伪造，A2 随之受影响 | SDLC-06 | 待建 |
| 索引规模仅 50 篇级验证 | `docs/adr/0007-copilot-contract.md` §3 | 大规模/并发重建未验证 | — | 现状声明 |
| 生产语料接入未定义 | 仅有 `services/copilot/hermes_copilot/demo_data.py` 的 2 篇 dev 公告 | 无法离线复现生产检索质量 | 数据线 SDLC-08 | 待建 |
| 提交前无 HTTP 重建验收基线 | 当前无重建端点 | 指标“索引重建 <5 min”只能在实现后按本设计测 | 提案实现任务待立 | TODO |
| 提案新码 `INDEX_VERSION_CONFLICT` / `QUOTA_EXCEEDED` / `TENANT_FORBIDDEN` | `platform/hermes_platform/errors.py` 中尚无对应异常类（现仅有 `RateLimitedError` 等） | 实现时须在共享内核新增或映射，不得服务内私造 | 后续实现任务 | 待建 |

## 4. 验收

### 4.1 文档门禁（Hermes 复跑）

```bash
D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-07
```

期望：`design/a2/` 对应 3 条检查 PASS，整任务 12 条 PASS。

### 4.2 已实现行为验收（正例）

| AC-ID | 验收点 | 验证方式 / 证据 |
|---|---|---|
| AC-A2-01 | T13 契约在 `tools.contract.json`，`ToolSpec(**spec)` 可构造、SQL 过 `check_select_only` | `services/copilot/contracts/validate_contract.py`；13/13 |
| AC-A2-02 | 分段：目标 300–500 字、硬上限 600、相邻重叠 60、尾段 <50 并回上一段 | `services/copilot/hermes_copilot/tools_fts.py` 常量与 `chunk_text` |
| AC-A2-03 | 中文按字匹配：`space_cjk` 拆字 + `fts_query` phrase；`q` NFKC/去空白/截 80/引号转义 | 同上 `fts_query` |
| AC-A2-04 | 检索结果必带 `row_id`(=chunk_id) 与 `source_url`(=url)，并 `ORDER BY rank`、`max_rows=8` | `T13_SQL`、`t13_spec()` |
| AC-A2-05 | golden_20（20 条）引用 ≥85%、拒答 100%、索引重建 <5 min | `services/copilot/hermes_copilot/eval/runner.py`；`docs/reports/00-index.md` 记 100% |
| AC-A2-06 | `GET /tools` 返回 13 个模板（含 T13） | `services/copilot/hermes_copilot/api/main.py`、`services/copilot/contracts/tools.contract.json` |

### 4.3 反例 / 非法输入验收

| AC-ID | 输入 | 期望 | 现状证据 |
|---|---|---|---|
| AC-A2-10 | `q` 超 80 字（T13 参数） | 422 `INVALID_PARAM`（`validate_params_strict` 拒绝） | `ParamSpec(name="q", required=True, max_length=80)` |
| AC-A2-11 | `q` 含双引号 / FTS 操作符（如 `a" OR "b`、`AND`、`*`） | 作为 phrase 字面量转义后查询，不抛 FTS 语法错误；无命中 → `NO_EVIDENCE` 200 `refusal:true` | `fts_query` 的 `q.replace('"', '""')` + phrase 包裹 |
| AC-A2-12 | 空 `q` 或纯空白（路由进入 T13 但 `q` 为空） | `CLARIFY`（200，`needs_clarification:true`，非拒答）；直接调执行器传 `q=""` 则 `fts_query` 返回 `'""'` → 0 行 → `NO_EVIDENCE` | `services/copilot/hermes_copilot/router.py`、`tools_fts.py` |
| AC-A2-13 | `region` 无匹配（如填不存在省份） | 0 行 → 200 `refusal:true, refusal_reason:"NO_EVIDENCE"`，`citations==[]`，不编造 | `services/copilot/contracts/refusal_matrix.md` |
| AC-A2-14 | 未调用 `register_fts_functions(conn)` 的连接执行 T13 | SQLite 报 no such function（明确失败，不是静默返回空） | `services/copilot/hermes_copilot/tools_fts.py` 模块文档注明 |
| AC-A2-15 | 单篇 `text` 超长（如 10000 字）送 `chunk_text` | 不超硬上限 600/段；`<50` 字尾段不单独成 chunk | `chunk_text` 参数 `hard_max=600`、`min_len=50` |
| AC-A2-16 | 伪造租户头 `X-Hermes-Tenant: other` 检索 | 实现后：忽略该头，按主体租户过滤；无租户 → 403 `TENANT_FORBIDDEN` | 提案（未实现），不得按已实现验收 |

### 4.4 提案能力验收（实现后适用，本轮不计通过）

- `POST /admin/announcements/reindex`：admin + `ops:replay` 才 200；viewer/user → 403；缺头 → 401；`docs` 51 条 → 422 `INVALID_PARAM`；重复同 payload → 同 `index_version` 且 chunk 数不翻倍；旧 `index_version` 并发 → 409 `INDEX_VERSION_CONFLICT`；1 次/分超限 → 429 `RATE_LIMITED`；审计出现 `announcement.reindex`。
- 租户隔离：租户 A 检索租户 B 的公告 → 0 行 / `NO_EVIDENCE`；跨租户 `doc_id` → 403 `TENANT_FORBIDDEN`。
- 计费：`retrieval.billable` 仅计成功受理的 T13；拒答/澄清/422 不产生计量事件；超日配额 → 429 `QUOTA_EXCEEDED`。
