# 用户画像（SDLC-02 · 8 项目 × 3 组）

> 任务：SDLC-02（W8 / S1，docs 泳道）。交付物仅本文件。
> 事实来源：`docs/00-整合总览.md`、`docs/01-功能综合对照表.md`、`docs/02-路线图与验收.md`、`docs/06-全生命周期覆盖与缺口.md`、`docs/traceability.md`、各 `services/*/README.md`、`contrib/deepgliss/`、`docs/qa/`，以及对应路由 / CLI 源码（`services/copilot/hermes_copilot/api/main.py`、`services/ingest/hermes_ingest/api/main.py`、`services/portal/portal/app.py`、`services/portal/portal/dashboard/routes.py`、`services/audio_analyzer/hermes_audio_analyzer/web/app.py`）。文中数字均为仓库文档 / 报告记录值，未自编。
> 标记约定：`待建` = 仓库未实现或 README / docs/06 明示留待后续任务；未标记者均在当前仓库有对应页面 / 接口 / 命令 / 脚本。

## 项目—角色总览

| 代码 | 项目 | hermes 落点 | 画像 1 | 画像 2 | 画像 3 | 主要入口 |
|---|---|---|---|---|---|---|
| A1 | 招聘情报 Copilot（结构化问答） | `services/copilot` | 计算机类应届考生（viewer） | 招聘数据运营/管理员（admin） | 接入方开发者 | `POST /ask`、`GET /tools`、`POST /eval/run` |
| A2 | 公告口径问答 Agent（RAG-lite） | `services/copilot`（`tools_fts.py` T13） | 核对公告原文的考生（viewer） | 公告内容运营/口径编辑（admin） | 前台/内部工具集成方 | 同一 `POST /ask`（`template_id=T13`） |
| B1 | 招聘情报数据产品 v2 | `services/ingest` + `services/warehouse` | 采集维护工程师（admin） | 周报数据分析运营（viewer） | 口径与数据质量负责人 | ingest API、`dbt build`、`criteria.py` |
| B2 | 音频插件知识卡数据产品 | `services/plugins_kb` | 音频制作人/编曲者 | 数据清洗运营 | 官网复核/调研员 | `python -m pipeline.build --out data` |
| C1 | 作品站 + 数字商品交付闭环 | `services/portal`（store） | 买家/访客（user） | 站点管理员/售后（admin） | 作品集浏览者/招聘方（匿名） | `/store`、`/store/payments/webhook`、`/store/download/{token}`、`/admin/orders` |
| C2 | 招聘情报轻看板 | `services/portal`（dashboard） | 求职者/考生（viewer） | 就业指导老师/教研（user） | 数据产品负责人（admin） | `/dashboard`、`/dashboard/jobs`、`/dashboard/criteria`、`/dashboard/export.csv` |
| D1 | DeepGliss 开源维护交付包 | `contrib/deepgliss/` + 独立 fork | 上游维护者 | DAW 用户 / issue 报告者 | 交付方·音频线开发/回归工程师 | `contrib/deepgliss/research.md`、D2 CLI、`cargo test` |
| D2 | 音频特征分析 CLI | `services/audio_analyzer` | 渲染/插件回归工程师 | 独立音乐人/混音师 | QA / 浏览器 E2E 测试工程师 | `python -m hermes_audio_analyzer analyze\|compare\|batch`、Web 控制台 `/` |

> 角色层级（viewer < user < admin）与权限口径统一来自 `platform/hermes_platform/rbac.py` 与 `services/portal/contracts/permission_matrix.json`，各服务只 import 不复制。

## A1 招聘情报 Copilot（结构化问答）

落点 `services/copilot`（结构化 SQL 部分，模板 T01–T12）。鉴权用请求头 `X-Hermes-Role: viewer|user|admin`：缺省或空 → 401 `UNAUTHENTICATED`，权限不足 → 403 `PERMISSION_DENIED`。问答统一走 `POST /ask`；默认 provider 为本地模板 `local_templates`，不依赖外网 LLM。

### 画像 A1-1 · 计算机类应届考生（viewer）

- **角色**：正在找事业单位 / 国企岗位的计算机类应届生，只有浏览器或简单 HTTP 客户端、不写 SQL；以 `viewer` 角色调用 `POST /ask`（请求头 `X-Hermes-Role: viewer`）。
- **典型场景**：备考期问“长沙有哪些在报的应届本科可报计算机岗位？”——路由命中 T12 组合筛选；打开回答里的 `citations`，凭 `row_id` 与 `source_url` 回公告原文核对；问“专业不限是什么意思”时走 T11 口径解释；问“有哪些岗位？”缺槽位时收到 `needs_clarification=true` 与 `missing_slots`，补地区 / 范围后再问。
- **核心痛点**：各单位公告口径不一，“计算机类不限”看起来像“专业不限”其实只算 `major_cs`；无来源的 AI 答案不敢信；在无数据地区（如西藏、黑龙江）最怕模型硬编结果；自由 SQL / 越权请求混进来时不能被放行。
- **成功标准**：每条可答答复都带非空 `citations`（`row_id`、`source_url`、`data_as_of`）；无命中返回 `NO_EVIDENCE` 拒答而不是猜测；“执行 DELETE FROM jobs”“导出所有手机号”类请求返回 `OUT_OF_SCOPE`（对应 `golden_30.jsonl` Q027/Q028）；本地只读库 P95 < 3s（`services/copilot/contracts/eval_metrics.md` 门槛）。多轮追问上下文与登录会话 待建（当前 `/ask` 单轮无状态，缺槽位靠 `needs_clarification` 补问）。

### 画像 A1-2 · 招聘数据运营 / 管理员（admin）

- **角色**：对数据集质量与对外口径负责的运营管理员，持有 `admin` 角色，日常看 `/metrics`、跑离线评测、查审计。
- **典型场景**：改 `hermes_copilot/demo_data.py` 或 `router.py` 后，在 `services/copilot` 下运行 `python -m hermes_copilot.eval.runner`，读 `hermes_copilot/eval/reports/latest.md` 的引用正确率 / 拒答正确率 / 模板命中率 / P95；在 API 上用 `POST /eval/run` 跑 5 示例 smoke 评测；用 `GET /metrics` 看 `hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`；在审计里按 `ask.refused` 查拒答原因分布。
- **核心痛点**：路由或模板一改就可能误拒 / 漏拒，人工抽问覆盖不了 30 条结构化 + 20 条原文用例；`/eval/run` 只有 5 示例 smoke，不能替代正式 golden 评测；每次 `/ask` 的 `ask.answered / ask.refused / ask.clarified / ask.error` 需要通过 `x-request-id` 串起来才好看分布。
- **成功标准**：golden_30 引用正确率 ≥80%、拒答正确率 100%、模板命中率 ≥90%（`eval_metrics.md` §3 门槛）；任意一次 `/ask` 都能在审计找到 `api.request` 与对应 `ask.*` 记录及 `x-request-id`；`viewer` 调 `/eval/run`、`/metrics` 得 403，缺角色头得 401；`/eval/run` 响应里的 `citation_rate`、`p95_ms` 可复算。

### 画像 A1-3 · 接入方开发者（内部工具 / 门户前端集成）

- **角色**：把 Copilot 接进内部问答页或作品站前台的前后端工程师，需要不读实现就知道有哪些受控工具与参数。
- **典型场景**：`GET /tools`（`viewer` 起）拉取 13 个工具契约，对照 `docs/copilot-tools.json` 与 `services/copilot/contracts/tools.contract.json`；按 `{"question": "..."}` 调 `POST /ask`，解析 `template_id`、`template_key`、`citations`、`refusal`、`refusal_reason`、`truncated`、`total_count`、`data_as_of`。
- **核心痛点**：让模型自由写 SQL 既不可控也不可审计；工具参数白名单（`additionalProperties: false`）与枚举 / 范围限制要在前端先提示；`/ask` 可能返回 422 `INVALID_PARAM`（如 T10 查详情缺 `row_id`，见 `golden_30.jsonl` Q019），前端必须提示补参而不是展示空答案。
- **成功标准**：只依赖 `/tools` 输出即可渲染参数表单与错误提示；对 `refusal=true` 按 `refusal_reason` 给不同文案；`truncated=true` 时展示“共 M 条，仅展示前 N 条”；`X-Hermes-Role` 缺失 / 越权时的 401 / 403 JSON 错误体可直接映射到页面提示。OpenAI 兼容外部 LLM provider 的对比接入 待建（`README`：默认本地模板，外网 LLM 仅可选）。

## A2 公告口径问答 Agent（RAG-lite）

已合并进 `services/copilot`（`hermes_copilot/tools_fts.py` 注册为工具 T13），不单独立项、不单独部署：与 A1 共用同一个 `POST /ask`、同一套引用 / 拒答 / 评测 / 审计。检索底座为 SQLite FTS5（`announcement_chunks` + `announcement_fts`，CJK 按字拆、`fts_query` 做 NFKC / 截 80 字 / 引号转义）。

### 画像 A2-1 · 核对公告原文的考生（viewer）

- **角色**：已经拿到结构化筛选结果、但想确认公告原文原话的考生；以 `viewer` 角色调用同一个 `POST /ask`，不需要第二套账号或接口。
- **典型场景**：直接问“公告里‘三十五周岁’怎么写的”“江西省科学院 报名时间”“结构化面试”，路由把公告原文类问题分给 T13，命中 `announcement_chunks` 片段后答复附 `row_id` 与 `source_url`；带着地区条件问时（如“江西专业不限”）在检索里叠加 `region` 过滤。
- **核心痛点**：汇总表看不到原文限定语（“仅限应届”“需结构化面试”）；普通 LIKE 搜中文容易漏，按字拆词才匹配得上；问公告里根本没写的（五险一金、户籍限制、笔试加分、体检标准）时，最怕一本正经地编。
- **成功标准**：可答原文问题返回带出处片段且 `template_id=T13`；公告未提及的问题返回 `NO_EVIDENCE` 拒答且 `citations` 为空（`golden_20.jsonl` A013–A020 共 8 条应拒答）；带 `region` 的查询不串省（A019 用例：词只在湖南公告、按江西过滤后为空 → 拒答）。

### 画像 A2-2 · 公告内容运营 / 口径编辑（admin）

- **角色**：负责把公告内容喂进索引、维护原文问答边界的运营，持有 `admin` 角色（用 `POST /eval/run` 与 `GET /metrics` 做回归与观测）。
- **典型场景**：在 `services/copilot` 运行 `python -m hermes_copilot.eval.runner` 看 `golden_20` 的引用命中率 / 拒答正确率；翻 `hermes_copilot/eval/reports/latest.md` 的失败分类（引用缺失 / 误拒 / 漏拒 / 拒答原因错）；按 `hermes_copilot/eval/cases/README.md` 维护约定“只追加用例、重跑并更新 `latest.json`”；看 `GET /metrics` 里 `hermes_refusals_total{reason="NO_EVIDENCE"}` 是否异常升高。
- **核心痛点**：分段规则（目标 300–500 中文字符、硬上限 600、重叠 60、<50 并回上一段）直接影响召回，切坏了拒答率会突然漂移；`register_fts_functions(conn)` 后 FTS5 才可用，`rebuild_index` 只是库函数，没有在线重建入口；dev 快照仅 8 条在报 + 2 篇公告，真实公告规模下表现未知。
- **成功标准**：每次新增 / 修订用例后 runner 给出 `all_passed=True`，`golden_20` 引用命中率 ≥85%、无证据拒答率 100%（`eval_metrics.md` §3）；索引重建 < 5 min（契约目标）；拒答原因能从审计 `ask.refused` 与 metrics 对上。公告全量入库、增量重建索引的命令 / 管理端点、50 篇公告规模的重建耗时实测 待建（当前只有 dev 快照与库函数 `rebuild_index`）。

### 画像 A2-3 · 前台 / 内部工具集成方

- **角色**：在 A1 同一套 `/ask` 上增加“原文问答”展示样式的集成开发。
- **典型场景**：`GET /tools` 里看到 T13 契约；对 `template_id=T13` 的答复把 `citations` 的 `source_url` 渲染成“查看公告原文”链接；对 `refusal_reason=NO_EVIDENCE` 显示“公告中未找到相关表述”；对 `needs_clarification`（如“这个口径怎么算？”缺 `topic`）渲染 5 个可选项。
- **核心痛点**：A1 与 A2 共用一个 `/ask`，必须靠 `template_id`（T11 口径 / T13 原文）区分展示样式；拒答与澄清的 JSON 结构相同但含义不同，要看 `refusal_reason` 与 `missing_slots` 分别处理；`data_as_of` 与 `total_count` 容易被前端忽略，导致用户误以为结果实时。
- **成功标准**：同一个客户端无需第二套鉴权与路由即可区分结构化答复与原文答复；`refusal_reason`、`missing_slots`、`truncated`、`total_count`、`data_as_of` 都在 UI 明示；`viewer` 可调用、缺角色头返回 401。独立的公告管理后台与在线导入页面 待建（当前无页面，公告入库依赖代码 / 快照）。

## B1 招聘情报数据产品 v2

拆为两件：`services/ingest`（采集框架 + qgsydw 适配器 + xls 解析 + 幂等落库 + 死信 + 只读 API）与 `services/warehouse`（`hermes_warehouse/criteria.py` 唯一口径 + dbt `stg_*` / `mart_*` 模型）。ING-01 / ING-02 / WH-01 / WH-02 均已在 `docs/traceability.md` 标记 done。

### 画像 B1-1 · 采集维护工程师（admin）

- **角色**：负责接入新公告源、跑采集与处理死信的数据工程师，持有 ingest API 的 `admin` 角色。
- **典型场景**：按 `services/ingest/README.md`“新增一个源 ≤ 5 步”新建 `adapters/<source>.py` 并登记到 `SOURCE_ADAPTERS`；用 `xls_parser.sniff_format` 解析伪装成 `.xls` 的 HTML 表格与两行表头；坏数据进 `DeadLetterQueue` 后调 `POST /ops/replay` 重放、`POST /ops/reindex` 刷新索引；查 `GET /stats` 的 `dead_letters_open` 与 `GET /metrics` 的 `hermes_dead_letters_open`。
- **核心痛点**：源站是 GB18030 编码、`.xls` 实为 HTML 表格、两行表头要 `colspan` 展开再逐列合并；空人数是 `None` 不是 0、空专业是 `''`；同一公告重抓不能产生重复行或改变 `first_seen`；北森 / 国聘没有在线适配器，只能离线导入或 Playwright。
- **成功标准**：同一公告重抓两次行数与关键字段 hash 不变（`first_seen` 保持、`last_seen` 更新）；`viewer` 调 `/ops/replay`、`/ops/reindex` 得 403，`admin` 重放后 `remaining_open` 下降且审计写 `ops.replay`、`ops.reindex`；`GET /jobs?limit=1` 能确认 `hermes_requests_total` 与 `hermes_sql_latency_ms` 有值。北森、国聘在线适配器 待建（当前 `adapters/` 只有 `qgsydw.py`，README 明示其余走离线导入或 Playwright）。

### 画像 B1-2 · 周报数据分析运营（viewer）

- **角色**：每周出“在报岗位 / 计算机类可报岗位”周报的数据运营，只读不写，使用 `viewer` 角色（`X-Hermes-Role: viewer`）。
- **典型场景**：`GET /jobs?region=湖南&match=true&fresh_ok=true&degree_ok=true&active=true&limit=100` 拉岗位；`GET /stats` 看 `match_positions`、`fresh_ok_positions`、`by_source`、`by_region`、`needs_manual_review_announcements`；`GET /reports/latest` 取 `data_as_of`、`quality.missing_deadline_rate` 写入周报；需要离线透视时到 `services/warehouse` 查 `mart_jobs_active` / `mart_jobs_daily`。
- **核心痛点**：不同来源对“专业不限 / 计算机类不限 / 选聘 / 选调”写法各异，自己写 SQL 会口径漂移；`deadline` 为空的公告要人工确认；分页 `limit` 上限 500（1..500）、`offset` 翻页，大结果集要自己拼页；`/jobs` 默认只返回在报（`active` 默认 true），看历史必须显式 `include_expired=true`。
- **成功标准**：`/jobs` 每条记录带 `row_id`、`source_url`、`data_as_of` 与 `degree_ok / fresh_ok / major_unlimited / major_cs / match` 五个布尔口径字段；`/reports/latest` 的 `data_as_of` 与看板 / 周报一致；`criteria` 与 `definitions` 字段能逐条解释每个布尔值。周报自动导出与订阅推送 待建（当前只有 `/reports/latest` JSON 与 dbt mart，无推送任务）。

### 画像 B1-3 · 口径与数据质量负责人（质检 / admin）

- **角色**：对“口径唯一实现”负责的数据质量负责人，维护 `services/warehouse/hermes_warehouse/criteria.py` 与 dbt 断言。
- **典型场景**：在 `services/warehouse` 运行 `D:/python/Scripts/dbt.exe build --profiles-dir .`，确认 58 项检查 0 ERROR；跑 singular 测试 `assert_major_unlimited_vs_class_unlimited.sql`、`assert_selection_excluded_from_fresh.sql`、`assert_criteria_matches_expected.sql`；用 `python scripts/snapshot.py` 对比两次构建的（行数, hash）；按 `docs/data_dictionary.md` 审字段与空值语义；用 `/reports/latest` 的 `quality.needs_manual_review_announcements` 追人工复核。
- **核心痛点**：同一条规则在 Python（`criteria.py`）与 dbt SQL（`stg_positions.sql`）两处实现，不靠 `assert_criteria_matches_expected.sql` 交叉断言就会让看板与 Copilot 给出不同答案；`as_of_date` 是 dbt var、默认固定值，生产必须 `--vars '{"as_of_date":"YYYY-MM-DD"}'` 覆盖；改口径要同时跑 45 条 criteria 单测与 dbt singular 测试。
- **成功标准**：`dbt build` 全绿且两次构建 `snapshot.py` 输出完全一致；三条核心口径断言（计算机类不限 ≠ 专业不限、选聘 / 选调 / 遴选 / 调动 / 在职在编不算应届、报名区间取后一个日期）都有 SQL 测试兜底；`criteria.py` 单测（`scripts/run_tests.py` 内含 `tests/test_criteria.py` 45 条）全通过；`needs_manual_review` 公告能被 `/stats` 与 `/reports/latest` 统计出来。

## B2 音频插件知识卡数据产品

落点 `services/plugins_kb`；契约 `contracts/plugin.schema.json`（DES-04，`contracts/validate_schema.py` 可校验）；清洗 CLI `python -m pipeline.build --out data`；产物在 `services/plugins_kb/data/`：`plugins_all.json/csv`、`plugins_top200.json/csv`、`quarantine.jsonl`、`manifest.json`（dataset_version `2026.12.1`）。独立只读 API 已降级为导出文件 + 复用 copilot 查询入口（需要时再起）。

### 画像 B2-1 · 音频制作人 / 编曲者（知识卡使用方）

- **角色**：选效果器时想按类别、格式、官网与证据核对“这个插件是什么、官网在哪”的音频制作人；不跑代码，只消费导出产物。
- **典型场景**：打开 `services/plugins_kb/data/plugins_top200.json` / `plugins_top200.csv`，在 Top200 效果器里按 `category`、`top_category`、`formats` 过滤；对 `review_state=verified` 的条目点 `official_url` 并读 `evidence_note` 复核官网；对 `pending` 条目标记“未复核”，不当作事实引用。
- **核心痛点**：网上插件信息抄来抄去、官网链接失效或指向错误产品；需要知道哪些是已核验、哪些仍是 pending（当前 452 verified / 181 pending）；`license_unknown` 占 592/633，免费 / 付费判断仍不可靠。
- **成功标准**：Top200 完整率 `top200_completeness=0.99`（门槛 ≥0.95），无官网 URL 的 2 条已进 quarantine；每条卡片带 `official_url`、`evidence_note`、`last_verified_at`、`review_state`；许可证字段补齐后能从 `license_unknown` 变为明确枚举并能在卡片上筛选。B2 独立只读 API / 在线查询页 待建（docs/01：降级为导出文件 + 复用 copilot 查询入口，需要时再起；当前 `/tools` 只有招聘类 T01–T13，无插件查询入口）。

### 画像 B2-2 · 数据清洗运营（数据管家）

- **角色**：维护插件知识库清洗管线的数据运营 / 开发，负责构建产物可复算与坏数据归因。
- **典型场景**：在 `services/plugins_kb` 执行 `python -m pipeline.build --out data`（输入 CSV 可用 `HERMES_PLUGINS_CSV` 覆盖）；读 `data/manifest.json` 的 `counts`、`input_hashes`、`outputs` sha256、`dataset_version`；打开 `data/quarantine.jsonl` 按 `reason`、`source_row`、`detail` 处理 `ambiguous_vendor`、`evidence_too_long`、`no_usable_url_top200`；改 schema 后跑 `contracts/validate_schema.py` 与 `tests/test_pipeline.py`（14 条）。
- **核心痛点**：同名同厂商的重复条目（如 Waves StudioVerse×3、TrueVerb×3）必须合并而不能重复计数；`plugin_id` 只保留 ASCII、重名 slug 要追加 `-2`；`quarantine.detected_at` 与 `generated_at` 不确定会让两次构建输出 hash 不一致；官网复核批次 `verified_batch_a.json` 还没接进 `pipeline.build`。
- **成功标准**：同输入两次构建 `manifest.outputs` 的 sha256 完全一致；`rows_in=664 → plugins_total=633`（17 条清洗隔离 + 2 条 Top200 无官网隔离 = 19 条 quarantine，另 14 条合并重复）可逐条复算；`top200=198/200` 且跌破门禁时构建失败；`quarantine.jsonl` 每行有原因码。把 `verified_batch_a.json` 批量导入清洗管线、把 `license_unknown` 从 592/633 补齐到目标 ≥90% 已知 待建（README 已知限制：本轮只接 CSV）。

### 画像 B2-3 · 官网复核 / 调研员（docs 泳道）

- **角色**：按批次对 Top200 效果器逐条核对官网证据的复核人员，产出可审计的抓取记录。
- **典型场景**：以 `services/plugins_kb/verify_queue.json`（198 条）为队列，运行 `D:/python/python.exe services/plugins_kb/scripts/fetch_verify_batch.py --limit 50`（httpx + 线程池 8，UA `hermes-verify/0.1`，瞬时失败重试 1 次），产出 `verified_batch_a.json`（50 条）与 `quarantine_a.json`（5 条），并把结果写入 `docs/qa/au06-batch-a-verification.md`；对 `blocked_403`、`http_520`、`content_mismatch` 按原因隔离。
- **核心痛点**：站点 403 / 520 / Cloudflare 拦截与 JS 渲染站导致抓不到；官网首页不含产品名（产品在二级页）时不能冒充 verified；`evidence_note` 只能 ≤30 字摘录且不写价格；批次 A 只覆盖 198 条队列中的前 50 条；`last_verified_at` 在清洗管线里统一填快照复核日，没有逐行精确日期。
- **成功标准**：批次内 verified 45/50（90%，门槛 ≥40 / 80%）；每条 verified 都有 `final_url` 与 `evidence_note`，独立复抓抽查 10/10 一致；失败 5 条全部带明确 `reason` 进 `quarantine_a.json`。剩余 148 条队列的后续批次与逐行 `last_verified_at` 精确回写 待建（`docs/qa/au06-batch-a-verification.md` 局限：未做 `verify_queue.json` 之外的复查）。

## C1 作品站与数字商品交付闭环

落点 `services/portal`（`portal/store` + PT-04 前台页面 + PT-06 备份恢复脚本）。会话用 `hermes_session` cookie（`/login`、`/logout`，演示账号 `admin:admin123`、`user:user123`、`viewer:viewer123`）。支付回调 `POST /store/payments/webhook` 用 `X-Pay-Timestamp` / `X-Pay-Signature`（HMAC-SHA256，±300s，验签先于解析）。

### 画像 C1-1 · 买家 / 访客（user）

- **角色**：想购买作品站数字商品（演示商品 `demo-1` / `demo-2`）的访客，用 `user` 账号登录后以 `user` 角色下单。
- **典型场景**：从 `/store` 浏览商品、进 `/store/products/{product_id}` 看详情（可从 `/cases/a1-copilot`、`/cases/b1-warehouse`、`/cases/d2-audio-analyzer` 的 `entry_href` 跳入）；`/login` 登录后提交下单 `POST /store/orders`，支付回调完成后拿到 `/store/download/{token}` 下载交付文件，并在 `/store/orders/{order_no}` 查订单状态与金额。
- **核心痛点**：付了钱不到账，或重复点击 / 回调重试导致重复发货；下载链接会 72 小时过期、每令牌最多 5 次（过期 410 `TOKEN_EXPIRED`、撤销 410 `TOKEN_REVOKED`、超次 429 `TOKEN_LIMIT`、未知 404）；退款后链接必须立刻失效；看不到别人订单也不能越权看（非本人 403 `FORBIDDEN`）。
- **成功标准**：从 `/store` 浏览到 `/store/download/{token}` 拿到文件 < 3 分钟（docs/02 目标）；未登录访问订单 / 下单时 JSON 客户端 401、浏览器 302 → `/login?next=…`；下单成功后订单状态可在 `/store/orders/{order_no}` 核对；`viewer` 下不了单（`POST /store/orders` 需 `user` 起）。真实支付渠道（当前 `pay_url` 为沙箱占位，回调由沙箱签名模拟）待建。

### 画像 C1-2 · 站点管理员 / 售后（admin）

- **角色**：处理订单确认、退款、对账与备份恢复的站点管理员，持有 `admin` 角色（演示账号 `admin:admin123`）。
- **典型场景**：打开 `/admin`、`/admin/orders` 查看订单；对线下已收款订单调 `POST /admin/orders/{order_no}/confirm`，对退款调 `POST /admin/orders/{order_no}/refund`（自动撤销全部下载令牌）；在 `audit_log` 核对 `payment.received / payment.applied / payment.duplicate / fulfill.done / payment.late_on_closed / download.served`；按 `docs/runbook.md` 用 `bash services/portal/scripts/backup.sh` 与 `restore.sh` 做备份恢复；看 `GET /metrics` 的 `hermes_portal_logins_total`、`hermes_portal_active_sessions`、`hermes_up`。
- **核心痛点**：同一 `event_id` 重放必须只发货一次（四层幂等：`payment_events.event_id` 唯一 → `IdempotencyStore.run_once("pay:<event_id>")` → 状态机 → 令牌“无有效令牌才签发”）；`CANCELLED` / `EXPIRED` 订单晚到 `paid` 要返回 409 `ILLEGAL_TRANSITION` 并写 `payment.late_on_closed`，不能悄悄发货；签名错 401 `INVALID_SIGNATURE`、时间窗外 400 `STALE_TIMESTAMP` 要能分辨；已支付订单收到新 `event_id` 的 `paid` 返回 200 `duplicate_payment_ignored` 并写 `payment.duplicate`。
- **成功标准**：同回调重放 3 次后 `payment_events=1`、`download_tokens=1`，审计 `payment.received×3 / payment.applied×1 / fulfill.done×1 / payment.duplicate×2`；`user` / `viewer` 访问 `/admin*` 得 403，匿名访问 `/admin*` 在 JSON 客户端 401、浏览器 302 → `/login`；订单 `REFUNDED` 后所有令牌立即 `TOKEN_REVOKED`；备份后恢复 `SELF-CHECK PASS`（docs/06 PT-06 实测：orders=3 audit=8 tokens=1）；`/metrics` 仅 `admin` 可读。`portal/admin/` 下的死信重放入口、评测入口、真实商品 / 文件 / 对象存储管理 待建（README“已知限制”）。

### 画像 C1-3 · 作品集浏览者 / 招聘方（匿名公开）

- **角色**：不需要账号、从公网打开作品站看案例的招聘方或同行；公开路由匿名可访问。
- **典型场景**：打开 `/` 首页 → `/cases` 列表 → `/cases/a1-copilot`、`/cases/b1-warehouse`、`/cases/d2-audio-analyzer` 详情，按 `entry_href` 分别跳到 `/dashboard/criteria`、`/dashboard`、`/store/products/demo-2`；用手机 390×844 视口浏览（PT-05 浏览器验收 10 步 PASS + 7 张截图）。
- **核心痛点**：大多数作品集只有截图，点不进可运行的 demo；匿名访问 `/dashboard`、`/store/orders/{order_no}` 会 302 到 `/login`，需要清楚哪些是公开入口；`/cases/{slug}` 输错 slug 会 404；`/cases/{slug}` 详情靠 `PORTFOLIO_CASES` 固定 3 条，新增作品要改代码。
- **成功标准**：`/`、`/cases`、`/cases/{slug}`、`/store`、`/store/products/{product_id}`、`/healthz` 匿名 200 且移动端可读；三个案例入口链接均指向真实路由；`/cases/未知slug` 返回 404 页面；响应带安全头（`x-content-type-options: nosniff`、`x-frame-options: DENY`、`referrer-policy: same-origin`）。公网 HTTPS 反向代理（Caddyfile）与对外可访问 URL 待建（docs/06 记为缺口：无 Caddyfile，HTTPS/反代 TODO）。

## C2 招聘情报轻看板

落点 `services/portal` 的 `portal/dashboard/routes.py`（PT-03），固定 3 页 + 1 个导出：`/dashboard` 总览（6 指标卡 + 内联 SVG 30 天趋势 + 地区 Top8）、`/dashboard/jobs` 岗位筛选（HTMX，`HX-Request: true` 只回 `_jobs_table.html` 片段）、`/dashboard/criteria` 口径说明、`/dashboard/export.csv`。角色门槛：三页 `viewer` 起，导出 `user` 起；默认数据源为 `build_demo_mart_db()`（32 条在报 + 30 天 mart_jobs_daily），生产可用 `create_app(dashboard_conn=<duckdb conn>)` 注入。

### 画像 C2-1 · 求职者 / 考生（viewer）

- **角色**：想快速查看本省在报岗位并搞清报考口径的考生，用 `viewer` 账号（`viewer:viewer123`）登录看板。
- **典型场景**：登录后进 `/dashboard` 看 6 个指标卡、30 天趋势与地区 Top8；进 `/dashboard/jobs` 用 `region=湖南&fresh=1&degree=1&major_mode=cs` 筛选（HTMX 局部刷新）；不确定“计算机类不限”算不算“专业不限”时打开 `/dashboard/criteria` 口径页对照。
- **核心痛点**：把“计算机类不限”误当“专业不限”；筛选后翻页要保留条件（`page_size` 1..50、默认 10）；`region` 超过 20 字或 `page` 非整数返回 422 `INVALID_PARAM`；`viewer` 不能导出 CSV（403），只能页面上看。
- **成功标准**：三页均需登录（匿名浏览器 302 → `/login?next=…`，JSON 客户端 401），筛选查询 P95 < 2s（docs/02 目标；docs/06 记录 dashboard 筛选 P95 17.89ms）；筛选条件、分页与口径页文案与 `hermes_warehouse.criteria` 一致；非法参数得到 422 而不是 500；`/dashboard/criteria` 能解释专业 / 学历 / 应届 / 截止四条口径。

### 画像 C2-2 · 就业指导老师 / 教研人员（user）

- **角色**：院系就业指导老师或教研人员，需要把在报岗位清单导出做线下台账与宣讲材料，使用 `user` 账号（`user:user123`）。
- **典型场景**：在 `/dashboard/jobs` 筛好条件后点导出，请求 `GET /dashboard/export.csv`（沿用 `region / fresh / degree / major_mode` 筛选），下载 `hermes-jobs.csv`；事后在审计里确认本次导出写了 `dashboard.export`（含 `actor`、`role`、`filters`、`row_count`、`request_id`）。
- **核心痛点**：不同老师各自用 Excel 手抄导致口径不一；导出权限若按“仅 admin”实现会把老师挡在外面（权威契约 `permission_matrix.json` 裁定 `export ∈ {user, admin}`，`viewer` 无导出权限）；需要确认导出数据和页面同源、不是另一套 SQL；导出参数必须走白名单，不能任意排序 / 选字段。
- **成功标准**：`user` / `admin` 导出 200，`viewer` 403，匿名 401（与 `permission_matrix.json` 四格一致）；导出列与 `/dashboard/jobs` 表格同源同筛选；每次导出都留审计且 `row_count` 与返回行数一致；`region` 超长等非法参数导出同样 422。

### 画像 C2-3 · 数据产品负责人 / 数据运营（admin）

- **角色**：对看板数据源、口径变更与对外展示负责的数据产品负责人，持有 `admin` 角色。
- **典型场景**：用 `GET /metrics` 看 `hermes_requests_total`（按 `path`/`status`）、`hermes_request_latency_ms`（`/metrics` 仅 `admin`，匿名 401 / `viewer` 403）；对照 `/dashboard/criteria` 与 `docs/data_dictionary.md` 审口径文案；排查筛选慢查询与 422 报错；评审 `create_app(dashboard_conn=<duckdb conn>)` 接生产库与 `docker compose up -d portal` 的部署方案。
- **核心痛点**：当前默认数据源是 `build_demo_mart_db()` 的内存演示 mart（32 条在报 + 30 天趋势），生产 DuckDB 连接尚未接入；portal 业务库仍是 SQLite（postgres 仅基础设施，docs/06 缺口）；HTMX 请求若服务端返回整页而不是 `_jobs_table.html` 片段，前端局部刷新会异常；看板数据没有定时刷新。
- **成功标准**：`/dashboard`、`/dashboard/jobs`（含 `HX-Request: true` 片段）、`/dashboard/criteria`、`/dashboard/export.csv` 在同一数据源下口径一致；`/metrics` 能按 `path`/`status` 看到请求量与延迟；权限矩阵四格（匿名 / viewer / user / admin → 401 / 403 / 200 / 200）与 `services/portal/contracts/permission_matrix.json` 全部吻合；`dashboard.export` 审计可追。生产 DuckDB 接入、看板定时刷新与周报订阅 待建（README 已知限制：看板接 DuckDB 生产连接留待后续；`build_demo_mart_db()` 为默认演示源）。

## D1 DeepGliss 开源维护交付包

落点 `contrib/deepgliss/`：只放证据文档与协作文档；代码在独立 fork 仓库（第三方 GPLv3 项目 DeepGliss，Rust VST2/MPE，alpha 0.1.x），不混进 hermes 主仓库。已交付 `contrib/deepgliss/research.md`（AU-05：22 条 open issues 分类，P0=10、P1=1、P2=1、排除=10，并给 3 个候选修复 #20 / #5 / #4）；规划交付物 `repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md` 与上游 PR 均未落地。

### 画像 D1-1 · 上游维护者（DeepGliss 作者 / PR 审核人）

- **角色**：第三方 GPLv3 仓库 DeepGliss 的维护者，是 D1 交付物（fork + PR + 基准）的审核与合并对象。
- **典型场景**：收到针对 issue #20 的最小 PR——`src/lib.rs` 的 `can_do()` 默认分支由 `_ => Yes` 改为只对白名单返回 Yes（依据 `research.md` §3 与本地 shim 对 `effCanDo(51)` 的拦截证据）；在 CI 里跑构建与测试；对照 `PERF_BASELINE.md` 看修复前后空载 CPU / 加载耗时 / PDC 上报 / 缓冲区 64-128-256 的表现；对照 `host-matrix.md` 看 Cakewalk / Reaper / Ableton 宿主结果。
- **核心痛点**：alpha 阶段 22 条 open issue 里 10 条 P0，但 #19/#23/#21/#27/#15/#18 多未实机复现，根因多为作者 comment 推断；#16 因 nightly feature 无法用 stable 构建（`error[E0554]`，涉及 `div_duration`、`derive_default_enum`、`map_first_last`）；贡献者若只发二进制补丁或改动许可证会被直接拒绝。
- **成功标准**：PR 只改必要源码并带复现步骤与回归用例（如 #6 需覆盖 4→3、8→3 和弦映射），CI 绿；fork 保留 GPLv3 与 LICENSE、不分发二进制补丁、不自称原创；`research.md` 的 issue 分类计数（22 = 10 + 1 + 1 + 10）可逐条回溯到 issue 链接。`contrib/deepgliss/repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md` 与实际 PR 提交 待建（README 列出的交付物目录目前只有 `README.md` 与 `research.md`）。

### 画像 D1-2 · DAW 用户 / issue 报告者（Cakewalk、Reaper、Ableton 用户）

- **角色**：在宿主里加载 DeepGliss 失败或演奏异常、并在上游提 issue 的插件用户（#20 Cakewalk 扫描不注册、#5 现场演奏新和弦爆音、#4 Step 路径最后一步弯音丢失、#6 `ChordMap::Flipped` 方向错误、#19/#23 UI 裁切、#27 Reaper 崩溃、#18 Apple Silicon 不加载等）。
- **典型场景**：Cakewalk 扫描 `DeepGliss.dll` 时在 `VstScanSandbox.log` 看到 “NOT a VST plugin”（#20，因 `canDo("noRealTime")` 被一律答 Yes）；在 DAW 里实时切换两个不同和弦时听到低频爆音（#5，`BendPath::bend()` / `get_linear_bend()` 在 t≈0 时异常弯音，录 automation 回放却正常）；设置 Step 路径 `periods=2` 录 automation 回放发现最后一步弯音没送到 DAW（#4）；本地用 `deepgliss_shim.c` 编译的 `DeepGlissShim.dll` 验证 canDo 根因。
- **核心痛点**：宿主扫描失败后没有提示，只能翻扫描日志；不同宿主 / 平台问题差异大（Apple Silicon、macOS Ableton、Reaper+Windows、Reason via Patchwork）；修没修好没有统一的宿主矩阵可查；每次提 issue 缺少可复现步骤，维护者只能猜。
- **成功标准**：修复后 Cakewalk 扫描日志不再出现 “NOT a VST plugin” 并可注册加载；#5 实时切换和弦无爆音、#4 最后一步弯音送达 DAW、#6 4/8 音和弦到 3 音时通道正确弯到中音；每个结论都能写进 `contrib/deepgliss/host-matrix.md` 的“DAW × 版本 × 扫描 / 加载 / MPE”一行并附复现步骤。宿主矩阵与实机复现记录 待建（README 规划 `host-matrix.md`、`repro/`；`research.md` §8 列明 #19/#23/#21/#27/#15/#18 尚未实机复现）。

### 画像 D1-3 · 交付方 · 音频线开发 / 回归工程师（hermes 贡献者）

- **角色**：负责把 D1 做成合规开源贡献包的 hermes 音频线工程师，同时是 `audio/rust` 与 `services/audio_analyzer` 的使用者。
- **典型场景**：按 `docs/adr/0004-audio-workspace.md` 把上游代码留在独立 fork，本仓库只在 `contrib/deepgliss/` 写证据；用 D2 做渲染回归：先 `python -m hermes_audio_analyzer analyze <render.wav> --out out`，再 `python -m hermes_audio_analyzer compare --baseline out/base.report.json --current out/fix.report.json --thresholds th.json`（有超阈值退出码 4）；用 `cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests -p hermes-midi` 保证 `audio/rust` 不回退。
- **核心痛点**：GPLv3 隔离红线——上游代码不能混进 hermes 主仓库，也不能自称原创；本地线索 `D:/Hermes/work/deepgliss_shim/deepgliss_shim.c` 只是过程证据，不是可提 PR 的代码 diff；基准（空载 CPU、加载耗时、PDC 上报、缓冲 64-128-256）要自建采集脚本并记录环境，否则 PR 里的“提升”无法被复核；D2 对 `true_peak_dbfs` 只给 loudnorm 近似值。
- **成功标准**：fork 保留 LICENSE 且 PR 可公开审阅；`PERF_BASELINE.md` 给出可复现命令与修复前后同口径数字；D2 `compare` 无 `BREACH`（退出码 0）或每个 `BREACH` 都能逐项解释；本仓库 `contrib/deepgliss/` 仅含文档与证据，`scripts/ci_local.py` 一致性与 Rust 门禁保持绿。D1 的上游 PR、`repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md` 待建。

## D2 音频特征分析 CLI

落点 `services/audio_analyzer`（AU-04 已实现，契约 `contracts/report.schema.json` 与 `docs/adr/0009-audio-metrics.md`）。CLI 子命令：`analyze <file> --out <dir>`、`compare --baseline <a.report.json> --current <b.report.json> [--thresholds th.json] [--delta-tolerance x]`、`batch <dir> --out <dir>`（均以 `python -m hermes_audio_analyzer` 调用，另有 `--version`）；退出码 `0` 成功、`2` 参数/文件错误、`3` 分析失败、`4` compare 有超阈值项（BREACH）、`5` batch 部分失败。内置 Web 控制台：`python -m hermes_audio_analyzer.web --samples <dir> --port 8765`，路由 `/`、`/healthz`、`/api/samples`、`/api/analyze`、`/api/compare`、`/api/selftest`。只出客观指标，不给自动调音建议。

### 画像 D2-1 · 渲染 / 插件回归工程师（D1 修复验证者）

- **角色**：上游修复（如 D1 的弯音 / 爆音问题）后需要确认“修完没有引入渲染回退”的音频线工程师。
- **典型场景**：对修复前后两版渲染各跑 `python -m hermes_audio_analyzer analyze song.wav --out out` 生成 `<stem>.report.json` / `.md`；再跑 `compare --baseline out/a.report.json --current out/b.report.json --thresholds th.json --delta-tolerance 0.1`；目录级回归用 `batch <dir> --out out`，并跑 `python regression/run_regression.py --out regression/out`（10 样本；加 `--stress 100` 做 100 文件批处理压测）。
- **核心痛点**：听感判断不可复现，需要同输入两次运行 `stable_hash` 一致（排除 `analyzed_at`，`input.path` 只记文件名）；`integrated_lufs` 对静音 / 过短文件是 `null`（不是 0）；`true_peak_dbfs` 是 loudnorm `input_tp` 近似值（`true_peak_is_approx=true`），不是真峰值；`band.low/mid/high_rms_dbfs` 只能相对比较；Windows 上调用 `Program Files\WindowsApps` 下的 ffmpeg 会 `WinError 5`，依赖 `find_tool()` 先找 `D:/Hermes/tools/ffmpeg/bin/` 或 `HERMES_FFMPEG_DIR`。
- **成功标准**：`compare` 有超阈值项返回退出码 4 并标 `BREACH`、无则 0；`batch` 部分失败返回 5 但好文件照常出报告（失败隔离，单测 `CliTest::test_batch_failure_isolated`）；10 样本回归 10/10 PASS、schema 往返 100%（`docs/qa/d2-audio-regression.md`）；单文件耗时满足 < 10s（同报告最大 1.339s，`--stress 100` 为 ok=100、总耗时 97.72s）；`regression/out` 产物不进 git。

### 画像 D2-2 · 独立音乐人 / 混音师（自检用户）

- **角色**：没有专业分析仪、想在发布前客观检查自己混音 / 母带响度与峰值的音乐制作人；用 CLI 或浏览器打开 Web 控制台。
- **典型场景**：启动 `python -m hermes_audio_analyzer.web --samples <目录> --port 8765` 后在浏览器打开 `/`；从 `/api/samples` 列出的样本里选一首，点“分析”调 `POST /api/analyze` 看 `integrated_lufs`、`true_peak_dbfs`、`sample_peak_dbfs`、`rms_dbfs`、`clipped`、`silence_ratio`、`band.low/mid/high_rms_dbfs`，`clipped` 为“是”时整行标红；选 baseline / current 并编辑 thresholds JSON 后调 `POST /api/compare`，看 `OK / BREACH / NO_VALUE` 着色与“有超阈值项 N 个”状态条。
- **核心痛点**：平台只给一个响度数字，不知道哪里削波、静音占比多少；需要工具只给客观指标，不要“EQ 拉几 dB”的拍脑袋建议（项目明确不输出自动调音建议）；短音频 / 纯静音出现 `N/A`（`integrated_lufs=null`）不能当 0；`band.*` 只是相对量；默认阈值与自定义阈值混用容易误判。
- **成功标准**：报告字段与 `services/audio_analyzer/contracts/report.schema.json`（DES-05）逐字段校验通过；同一文件两次分析 `stable_hash` 一致；`clipped=true` 一眼可见；`compare` 的判定与 `--thresholds` 文件 / `DEFAULT_THRESHOLDS` 一致，超阈值项数与表格行对应；报告同时给出 `.report.json` 与 `.report.md`。真峰值（True Peak）独立测量 待建（README 已知限制：当前为 loudnorm `input_tp` 近似）。

### 画像 D2-3 · QA / 浏览器 E2E 测试工程师

- **角色**：对 CLI 与 Web 控制台做验收的测试工程师（TST-04、E2E-02），不读实现，只看契约与页面。
- **典型场景**：在 `services/audio_analyzer` 跑 `python -m unittest discover -s tests -t . -p "test_*.py"`（37 条）；起控制台后 `POST /api/selftest` 看 6 项检查（样本列表、analyze、schema_version、stable_hash、strict 必 BREACH、loose 必 OK）是否全 PASS；用 Playwright 跑 `python -m unittest discover -s e2e -t . -p "test_*.py" -v`（6 条场景，截图落 `docs/evidence/e2e/console-analyze.png`、`console-compare-breach.png`）；用 `bad.wav` 验证坏文件只让状态条变红、报告表清空、服务不崩。
- **核心痛点**：坏文件若拖垮整个批处理或 500 崩服务，E2E 就无法继续；`--samples` 目录排在最前的可能就是坏文件，自检要能跳过不可分析样本继续选第一个可用样本；本机自带 chromium 启动失败需回退 Edge `channel="msedge"`；带 `../` 或非音频后缀的样本名要被 `/api/analyze` 拒绝（`resolve()` 只允许单层文件名 + `AUDIO_EXTENSIONS`）。
- **成功标准**：单测 37 条、Playwright E2E 6 条全 PASS；`/api/selftest` 返回 `{"ok": true}` 且无 FAIL 项；非音频 / 不存在样本或非法阈值格式时 `POST /api/analyze`、`POST /api/compare` 返回 400 与可读错误而不是 500；`scripts/run_tests.py` 与 `scripts/ci_local.py` 的 audio 门禁不回退。控制台登录鉴权、公网部署与并发访问限制 待建（当前 `hermes_audio_analyzer.web --host` 默认 `127.0.0.1`、无鉴权，属本机测试台）。
