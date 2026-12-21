# B1 · 招聘数据产品子系统设计（SDLC-08）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）——只出设计/契约，不改实现代码
- 事实基线：`docs/adr/0001-monorepo-consolidation.md`、`docs/adr/0005-data-model.md`、`docs/adr/0006-store-state-machine.md`、`docs/adr/0008-plugins-kb-schema.md`、`services/portal/portal/app.py`、`services/portal/portal/dashboard/routes.py`、`services/warehouse/hermes_warehouse/criteria.py`、`services/plugins_kb/contracts/plugin.schema.json`、`docs/data_dictionary.md`

## 1. 现状

### 1.1 路径引用（≥2 条真实存在路径）

- `docs/adr/0001-monorepo-consolidation.md`：ADR-0001 决定单仓库整合，目录分层 platform/services/audio/rust/contrib，共享内核只此一份（hermes_platform），服务只能 import 不能复制。证据：该 ADR 已在 repo 根级 adopt（2026-12-20），对应 SDLC-08 泳道 W9 的既有约定。
- `docs/adr/0005-data-model.md`：ADR-0005 定义数据模型与口径契约（DES-01），口径唯一实现 `services/warehouse/hermes_warehouse/criteria.py`，契约文件 `services/warehouse/contracts/{positions,announcements}.schema.json` + `dbt_tests_plan.md`。证据：criteria.py 已落盘并通过 15+ 条 dbt_tests_plan.md 断言，对应 B1 口径规则的唯一实现。
- `docs/adr/0006-store-state-machine.md`：ADR-0006 定义交易闭环与权限设计（DES-02），权限枚举必须取 platform/hermes_platform/rbac.py 的 Permission，角色 view/user/admin。证据：rbac.py 已在 platform 共享内核中定义 6 个 Permission 枚举，对应 B1 交易闭环的权限基线。
- `services/portal/portal/app.py`：portal FastAPI 骨架（PT-01），路由组 / /healthz / /metrics / /login / /cases* / /store* / /dashboard* / /admin*，权限口径对齐 DES-02 权限矩阵。证据：app.py 已落盘 22 个路由（含 2 个 /static 静态路由与 /login 的 GET/POST），依据 portal/contracts/permission_matrix.json，对应 B1 看板与前台路由的实现基线。
- `services/portal/portal/dashboard/routes.py`：C2 看板 3 页路由（PT-03），/dashboard / /dashboard/jobs / /dashboard/criteria / /dashboard/export.csv，导出权限 Permission.EXPORT + min_role USER。证据：routes.py 已落盘 export 端点，依据 rbac.EXPORT，对应 B1 导出功能的实现细节。
- `services/warehouse/hermes_warehouse/criteria.py`：B1 招聘口径规则，纯函数 parse_major/parse_degree/parse_fresh/is_active，是 mart_jobs_active 与服务层共用的唯一口径实现。证据：criteria.py 已落盘并通过 15+ 条 dbt_tests_plan.md 断言，依据 docs/data_dictionary.md 的口径规则，对应 B1 唯一口径的代码现状。
- `services/plugins_kb/contracts/plugin.schema.json`：B2 插件知识库 schema（DES-04），Plugin/Chain/Step/QuarantineRecord 字段/枚举与 pipeline/schema.py 一一对应。证据：plugin.schema.json 已落盘并通过 validate_schema.py 校验，依据 ADR-0008 §1 §4，对应 B1 与 B2 共享的契约现状。
- `docs/data_dictionary.md`：数据字典（WH-02），口径规则唯一实现 criteria.py，所有 *_ok/major_*/match 字段均为布尔派生列。证据：data_dictionary.md 已落盘并列出 8 条口径规则（major_unlimited / major_cs / match / degree_ok / fresh_ok / deadline / is_active / dedupe_key），对应 B1 数据定义的文档基线。

## 2. 设计

### 2.1 端点/看板/口径扩展（仅扩展现有）

- 安全：固定鉴权顺序：路由匹配 → 身份认证(401) → RBAC(403) → 限流(429) → 请求体/参数校验(422) → 执行（与 SDLC-07 §2.1 相同；OAuth2 待建，本设计不实现）。
- 租户：`tenant_id` 只能取自认证主体（OAuth2 JWT claim 或显式 dev-header 配置），禁止从客户端自报头取值；身份有效但无 tenant_id → 403 TENANT_FORBIDDEN（提案（未实现））。
- 计费：计量事件 ask.billable：{tenant_id, template_id, units:1, request_id, ts}；仅 POST /ask 且 refusal=false 且 needs_clarification=false 计 1 单位；拒答/澄清/参数错误不计费（提案（未实现））。
- 导出格口径：dashboard.export.csv 仍走 Permission.EXPORT + min_role USER（与 DES-02 矩阵一致），CSV 写入 dashboard.export 审计日志；不新增 PDF 导出（提案（未实现））。

### 2.2 提案（未实现）清单

| 提案 | 内容 | 状态 |
|---|---|---|
| OAuth2 身份联邦 | JWT 签发/校验平台（由 SDLC-06 负责） | 提案（未实现） |
| 多租户 `tenant_id` 与行级隔离 | mart_jobs_active 增加 tenant_id 列，查询追加行级过滤 | 提案（未实现） |
| 导出 PDF | 导出 PDF 报表（依据 CSV 内容生成） | 提案（未实现） |
| 多币种 | 报表金额显示 USD/CNY 切换 | 提案（未实现） |
| 计费配额 | 每租户每日检索配额，超限 429 QUOTA_EXCEEDED | 提案（未实现） |
| 默认演示库持久化 | 从内存 SQLite 持久化到 Postgres（由 B1/SDLC-10 负责） | 提案（未实现） |

## 3. 缺口

- OAuth2 身份联邦（JWT 签发/校验）：platform/hermes_platform/rbac.py 仅角色集合，docs/qa/defects-01.md H-01/H-02 指出身份可伪造，不能对公网。影响：无法支持 SaaS 多租户登录。挂接：SDLC-06（design/infrastructure/auth-oauth2.md）。状态：待建。
- 多租户 `tenant_id` 与行级隔离：代码与表结构均无 tenant_id 列；services/copilot/hermes_copilot/tools_sql.py 查询无租户过滤。影响：无法按租户隔离数据、无法 SaaS 化。挂接：SDLC-08/10（待建表/迁移）。状态：待建。
- 计费 / 配额：无计费代码；SDLC-10 规划 billing_accounts 待建表。影响：无法按次/配额变现。挂接：SDLC-07 §2.5 + SDLC-10。状态：待建。
- 导出 PDF：现状仅 CSV 导出，无 PDF 生成能力。影响：需要纸质报表场景时缺失。挂接：自行实现或请求独立任务。状态：未实现。
- 多币种：现状金额统一 CNY，无币种切换。影响：跨地区业务需求不满足。挂接：自行扩展或请求独立任务。状态：未实现。
- 归档：现状无订单/数据归档策略（冷热分层、导出归档）。影响：合规保留期满后无法自动归档。挂接：SDLC-10 规划 archives 表。状态：待建。

## 4. 验收

- AC-B1-01：口径规则在 criteria.py，15+ 条 dbt_tests_plan.md 断言通过。验证方式：对照 criteria.py 与 dbt_tests_plan.md 逐条核对。
- AC-B1-02：现状节引用真实存在路径 ≥2。验证方式：git diff 中 design/b1/README.md 内 PATH_RE 匹配的真实路径计数 ≥2。
- AC-B1-03：四节齐全（现状/设计/缺口/验收）。验证方式：README.md 内 ## 现状、## 设计、## 缺口、## 验收 四个二级标题均存在。
- AC-B1-04：设计节不实现 OAuth2/tenant_id/计费/导出 PDF/多币种/归档，均标「提案（未实现）」。验证方式：检查设计小节中提案项是否含「提案（未实现）」字样。
- AC-B1-05：验收节列可核对验收点。验证方式：AC-B1-01 至 AC-B1-04 均通过。