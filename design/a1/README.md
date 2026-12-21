# A1 · Copilot 受控问答子系统设计（SDLC-07）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）——只出设计/契约，不改实现代码
- 事实基线：`docs/adr/0002-controlled-copilot-merge.md`、`docs/adr/0007-copilot-contract.md`、`docs/adr/0003-unified-web-portal.md`、`docs/adr/0005-data-model.md`、`services/copilot/contracts/refusal_matrix.md`、`services/copilot/contracts/eval_metrics.md`、`services/copilot/README.md`
- 状态标记：**已实现（证据）** = 仓库现有实现/契约/报告可核；**提案（未实现）** = 本轮设计提出、尚无代码；**非目标** = 仓库明确不做。设计中的未实现能力不得在验收时计为已通过。

## 1. 现状

### 1.1 合并口径与契约

- ADR-0002 已决定：A1（结构化招聘数据问答）与 A2（公告原文 RAG-lite）合并为单一服务 `services/copilot`、单一入口 `POST /ask`；路由、工具契约、只读执行器、拒答、引用、审计、评测、trace 全部共用（`docs/adr/0002-controlled-copilot-merge.md`）。
- ADR-0007 定义 Copilot 工具契约 v1：13 个模板（A1 = T01–T12，A2 = T13），每个模板可展开为 `ToolSpec(**tool_spec)` 并全过 `check_select_only`（`docs/adr/0007-copilot-contract.md`）。
- 统一输出契约（`docs/adr/0007-copilot-contract.md`）：每条 SELECT 必须含 `row_id`、`source_url`、`data_as_of`；缺列由 `compose_answer` 判 `NO_CITATION`。
- 数据字段对齐 `docs/adr/0005-data-model.md` 的 `mart_jobs_active`。
- ADR-0003 的边界：portal 是唯一统一 Web 应用；copilot 只提供 REST API，没有独立页面（`docs/adr/0003-unified-web-portal.md`）。

代码真源与契约文件（均已落盘）：

| 角色 | 路径 | 现状 |
|---|---|---|
| API 入口 | `services/copilot/hermes_copilot/api/main.py` | 5 个端点（见 §1.2），中间件审计，鉴权 `_guard` |
| 请求/响应模型 | `services/copilot/hermes_copilot/api/schemas.py` | `AskRequest`（`extra="forbid"`，`question` 1–200 字）、`AskResponse` 文档形状 |
| 工具定义与注册 | `services/copilot/hermes_copilot/tools.py`、`services/copilot/hermes_copilot/tools_sql.py` | `ToolSpec` / `ParamSpec` / `ToolRegistry`；T01–T12 |
| 只读执行器 | `services/copilot/hermes_copilot/executor.py` | `ReadOnlyExecutor`：单条 SELECT/WITH、禁 `;` / `--` / `/* */` / DML / DDL、命名参数绑定、强制 LIMIT、超时中断 |
| 路由 | `services/copilot/hermes_copilot/router.py` | 15 条优先级规则，规则优先、不做 LLM 路由（ADR-0007 §2） |
| 组装/拒答 | `services/copilot/hermes_copilot/composer.py` | `compose_answer` / `refuse`；`REFUSAL_REASONS = (NO_EVIDENCE, NO_CITATION, OUT_OF_SCOPE, PERMISSION_DENIED)` |
| 可观测 | `services/copilot/hermes_copilot/observability.py` | 4 段 span（route / tool_call / sql_exec / compose）+ `ask.trace` + 五类指标 |
| 契约 | `services/copilot/contracts/tools.contract.json`、`services/copilot/contracts/refusal_matrix.md`、`services/copilot/contracts/eval_metrics.md`、`services/copilot/contracts/validate_contract.py` | 契约 v1 及校验脚本 |
| 评测 | `services/copilot/hermes_copilot/eval/cases/golden_30.jsonl`、`services/copilot/hermes_copilot/eval/cases/golden_20.jsonl`、`services/copilot/hermes_copilot/eval/runner.py` | golden_30 / golden_20、离线 runner 与报告 |

### 1.2 端点与鉴权现状（`services/copilot/hermes_copilot/api/main.py`）

| 方法 | 路径 | 现状权限门槛 | 成功响应 | 现状错误语义 |
|---|---|---|---|---|
| GET | `/healthz` | 无鉴权 | 200 `{status:"ok", service:"copilot", version, provider:"local_templates"}` | — |
| GET | `/metrics` | `Permission.ADMIN` + `Role.ADMIN` | 200 Prometheus 文本（`hermes_requests_total` 等五类） | 401 `UNAUTHENTICATED` / 403 `PERMISSION_DENIED` |
| GET | `/tools` | `Permission.QUERY` + `Role.VIEWER` | 200 `{count:13, tools:[...]}` | 401 / 403 |
| POST | `/ask` | `Permission.QUERY` + `Role.VIEWER` | 200 `AskResponse` 形状（含 `citations` / `refusal` / `needs_clarification`） | 401 / 403 / 422 / 429（未接）/ 503 `DB_UNAVAILABLE` / 504 `TIMEOUT` |
| POST | `/eval/run` | `Permission.EVAL_RUN` + `Role.ADMIN` | 200 smoke 评测 `{suite:"smoke", total:5, citation_rate, p95_ms, cases}` | 401 / 403 |

鉴权实现（`services/copilot/hermes_copilot/api/main.py` + `platform/hermes_platform/rbac.py`）：

- 请求头 `X-Hermes-Role: viewer|user|admin`（`Settings.role_header`，`platform/hermes_platform/config.py`）。
- 缺省或空值 → 401 `{code:"UNAUTHENTICATED", message}`；权限不足或角色等级不足 → 403 `{code:"PERMISSION_DENIED", message, details}`；未知角色值经 `parse_role()` 抛 `PermissionDeniedError` → 403。
- 角色等级：`ROLE_LEVEL = {viewer:0, user:1, admin:2}`（`main.py`）；权限集合定义在 `platform/hermes_platform/rbac.py`。
- **不是 OAuth2**：未验证令牌、无过期时间、无签名；与 `docs/qa/defects-01.md` H-01 一致（可伪造）。

### 1.3 执行、拒绝与路由现状

- `ReadOnlyExecutor` 硬限制：`max_rows = min(spec.max_rows, hard_max_rows)`，`timeout_s=2.0`；超时 → `QueryTimeoutError`（`TIMEOUT`，504）；参数非法 → `InvalidParamError`（`INVALID_PARAM`，422）。
- `AskRequest` 约束：`question` 1–200 字，`extra="forbid"`；FastAPI 默认请求体校验失败返回 422 标准 `detail` 数组（非 `INVALID_PARAM` 信封）。
- Router：同一 `question` 路由结果恒定；规则 14 为 `CLARIFY`（`needs_clarification=true, missing_slots=[...]`，非拒答）；规则 15 起落 `OUT_OF_SCOPE` 拒答（200，`refusal:true`）。
- 拒答矩阵（`services/copilot/contracts/refusal_matrix.md`）：`NO_EVIDENCE` / `NO_CITATION` / `OUT_OF_SCOPE` 为 200 响应内 `refusal:true`；`PERMISSION_DENIED` 为 403（不经 composer）。
- 审计：中间件对每个请求写 `api.request`（actor=`role:<role>`、resource、resource_id=path、request_id、status_code、elapsed_ms）；每次 `/ask` 另写 `ask.answered` / `ask.refused` / `ask.clarified` / `ask.error`（question 截断 80 字、template_id、params、row_count、sql_ms、refusal_reason）；`/eval/run` 写 `eval.run`。
- 指标：`hermes_requests_total`、`hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`。
- Span：`route` → `tool_call` → `sql_exec` → `compose`，结束写 `span.end`，每次 `/ask` 末尾写 `ask.trace`（`request_id`、`template_id`、`spans`、`total_ms`、`error_code`、`refusal_reason`）。

### 1.4 已登记的残余缺陷（`docs/qa/defects-01.md`，未修）

| ID | 距 A1 的影响 |
|---|---|
| H-01 | 仅凭可伪造 `X-Hermes-Role` 头鉴权（任意调用方自封 admin） |
| M-03 | `/ask` 请求体校验先于鉴权，匿名非法 body 返回 422 而非 401，且无 `ask.error` 审计 |
| L-02 | T07 `LIKE` 通配符未转义（参数已绑定，非 SQLi；`%` 返回 8 行） |
| L-03 | Router 危险/自由 SQL 守卫在规则 1/2 之后且清单不全 |
| M-04 | T09 混合空 `source_url` 仍作答、row_ids/source_urls 可能错位 |
| L-05 | `/eval/run` 固定 `request_id="eval-run"`，污染指标/审计 |
| L-09 | 指标 `path` 使用原始路径，高基数 |

## 2. 设计

设计原则：只扩展现有 5 个端点的安全 / 限流 / 租户口径；不新增服务、不改 `platform/hermes_platform`；未实现能力一律标「提案（未实现）」。字段名、枚举、错误码写死如下。

### 2.1 身份与错误信封（扩展现有 `_guard` 与异常处理）

固定规则：

1. 生产身份走 OAuth2（设计归属 SDLC-06，`design/infrastructure/auth-oauth2.md`）→ **待建**；本仓库当前仅 dev 请求头模式。
2. `X-Hermes-Role` 仅在显式 dev 模式（建议 `HERMES_AUTH_MODE=dev-header`，提案（未实现））被接受；其它模式下出现该头也不得作为身份依据。
3. 鉴权顺序固定为：**路由匹配 → 身份认证(401) → RBAC(403) → 限流(429) → 请求体/参数校验(422) → 执行**。该顺序用于修 M-03（提案（未实现））。
4. 错误响应统一 `{code, message, details}`（与现有 `HermesError` 处理器一致）；422 的 FastAPI 请求体校验错误也映射为该信封（`code="INVALID_PARAM"`，`details.errors=[...]`，提案（未实现））。

错误码表（写死）：

| code | HTTP | 触发条件 | 状态 |
|---|---|---|---|
| `UNAUTHENTICATED` | 401 | 缺少/空身份头（dev 模式）或 JWT 缺失/过期/签名无效 | 401 分支已实现；JWT 校验待建 |
| `PERMISSION_DENIED` | 403 | 角色缺失所需 `Permission` 或角色等级不足、角色值非法 | 已实现 |
| `INVALID_PARAM` | 422 | 请求体/模板参数不合法（超长、枚举外、缺少必填） | 模板参数已实现；请求体信封映射为提案（未实现） |
| `TIMEOUT` | 504 | SQL 执行超过 `timeout_s` | 已实现 |
| `DB_UNAVAILABLE` | 503 | 数据库连接不可用 | 已实现 |
| `RATE_LIMITED` | 429 | 超出端点限流额度（复用 `hermes_platform.errors.RateLimitedError`） | 提案（未实现） |
| `QUOTA_EXCEEDED` | 429 | 超出租户周期配额/计费额度 | 提案（未实现） |
| `TENANT_FORBIDDEN` | 403 | 身份缺少 `tenant_id` 或访问非本租户资源 | 提案（未实现） |

### 2.2 现有端点扩展矩阵

| 端点 | 现有权限门槛（保留） | 限流键与额度（提案（未实现）） | 租户绑定（提案（未实现）） | 审计新增字段（提案（未实现）） |
|---|---|---|---|---|
| GET `/healthz` | 无鉴权 | 不限流 | 不适用 | 保持现状（中间件仍记 `api.request`） |
| GET `/metrics` | `Permission.ADMIN` + admin | 不对外，仅内网/运维抓取 | 不按租户加 label（避免高基数） | 修复 L-09：`path` 记录路由模板（如 `/ask`），不记原始路径 |
| GET `/tools` | `Permission.QUERY` + viewer | `{tenant_id}:{role}:GET:/tools` 60 次/分，burst 10 | 响应只含公共工具契约，不按租户裁剪（首版） | `tenant_id` |
| POST `/ask` | `Permission.QUERY` + viewer | `{tenant_id}:{role}:POST:/ask` 30 次/分，burst 10 | 查询与引用范围限本租户数据（依赖 mart `tenant_id`，待建） | `tenant_id`、`question_sha256`、`rate_limited:bool` |
| POST `/eval/run` | `Permission.EVAL_RUN` + admin | `{tenant_id}:{role}:POST:/eval/run` 2 次/分，burst 2 | 触发与结果只归属调用方租户 | `tenant_id`、`eval_job_id`；修 L-05：每个 case 独立 `request_id` |

说明：`/healthz`、`/metrics`、`/tools`、`/ask`、`/eval/run` 的路径与方法是现状事实，不新增、不删除。

### 2.3 限流口径（提案（未实现））

- 复用共享内核组件：`platform/hermes_platform/retry.py` 的 `RateLimiter.per_minute(per_min, burst)`（进程内令牌桶）；不复制实现到 copilot。
- 键：`tenant_id + role + method + path_template`；未认证请求先 401，不计入限流桶。
- 429 响应固定：`{"code":"RATE_LIMITED","message":"请求过于频繁","details":{"retry_after_s":<int>,"limit":<int>,"window_s":60}}`，并带响应头 `Retry-After`、`X-RateLimit-Limit`、`X-RateLimit-Remaining`、`X-RateLimit-Reset`。
- 计数口径：只统计通过认证与 RBAC 的请求；被限流拒绝的请求不消耗配额已用量。
- 审计：新增 action `ask.rate_limited`（`resource="copilot.ask"`，字段 `limit`、`window_s`、`retry_after_s`）。
- 单实例进程内桶只覆盖本地部署；多实例聚合限流由 SDLC-06 的 API 网关设计承担，**提案（未实现）**。

### 2.4 租户口径（提案（未实现））

- `tenant_id` 只能取自认证主体（OAuth2 JWT claim 或 dev 模式的显式配置），**禁止**从 `X-Hermes-Tenant` 等客户端自报头取值。
- 身份有效但无 `tenant_id` → 403 `TENANT_FORBIDDEN`（异常码提案）。
- 审计记录新增 `tenant_id`（`api.request`、`ask.answered`、`ask.refused`、`ask.clarified`、`ask.error` 均写）；`/ask` 响应体字段保持不变（兼容 `AskResponse`），可选响应头 `X-Hermes-Tenant` 回显。
- 数据隔离依赖 `mart_jobs_active` 等表的 `tenant_id` 列与行级过滤（由 SDLC-08 / SDLC-10 设计，**待建**）；当前表结构无 `tenant_id`，所以本项只能停留在设计层。

### 2.5 计费与配额口径（提案（未实现））

- 计量事件 `ask.billable`：`{tenant_id, template_id, units:1, request_id, ts}`；仅 `POST /ask` 且 `refusal=false` 或 `needs_clarification=false` 的成功受理计 1 单位；拒答/澄清/参数错误不计费。
- 账本与账单表挂 SDLC-10 的待建表 `billing_accounts`（不在 `design/database/migrations` 现有迁移中）。
- 配额用尽返回 429 `QUOTA_EXCEEDED`；不改变 `/ask` 成功响应结构。

### 2.6 提案（未实现）清单

| 提案 | 内容 | 状态 |
|---|---|---|
| `GET /healthz` 无改动 | 保持最小信息，不暴露内部结构 | 已实现（证据） |
| dev 模式开关 | `HERMES_AUTH_MODE=dev-header` 才信任 `X-Hermes-Role` | 提案（未实现） |
| 请求体校验错误统一信封 | 422 输出 `code=INVALID_PARAM` | 提案（未实现） |
| 限流 / 配额 / 租户 | 见 §2.3–§2.5 | 提案（未实现） |
| `POST /ask/feedback` | 反馈回写（`{request_id, row_id, label: enum[correct, wrong_citation, wrong_refusal, other]}`，需新增 `Permission` 枚举 `feedback:write`） | 提案（未实现），本轮不建议实现 |
| 正式 LLM provider | 默认本地模板；OpenAI 兼容 provider 只作为可选，不改变引用/拒答边界 | 提案（未实现） |

## 3. 缺口

| 缺口 | 现状证据 | 影响 | 挂接 / 负责 | 状态 |
|---|---|---|---|---|
| OAuth2 身份联邦（JWT 签发/校验） | `platform/hermes_platform/rbac.py` 仅角色集合；`docs/qa/defects-01.md` H-01/H-02 | 身份可伪造，不能对公网 | SDLC-06（`design/infrastructure/auth-oauth2.md`） | 待建 |
| 多租户 `tenant_id` 与行级隔离 | 代码与表结构均无 `tenant_id` 列；`services/copilot/hermes_copilot/tools_sql.py` 查询无租户过滤 | 无法 SaaS 化、无法按租户隔离 | SDLC-08 / SDLC-10（待建表） | 待建 |
| 限流未接入 | `platform/hermes_platform/retry.py` 有 `RateLimiter`，copilot 未调用；`docs/qa/defects-01.md` L-01 | 无过载保护 | 本设计 §2.3 + SDLC-06 网关 | 待建 |
| 计费 / 配额 | 无计费代码；SDLC-10 规划 `billing_accounts` 待建表 | 无法按次/配额变现 | SDLC-07 §2.5 + SDLC-10 | 待建 |
| H-01 / M-03 / L-02 / L-03 / M-04 / L-05 / L-09 修复 | `docs/qa/defects-01.md` | 越权面、审计口径、拒答正确性 | 任务板当前无独立实现任务 | 需 Hermes 决策是否补派 |
| `/eval/run` 仅 5 示例 smoke | `services/copilot/README.md` 已知限制 | 不能替代正式 golden 评测 | 正式评测走 `services/copilot/hermes_copilot/eval/runner.py` | 现状保留 |
| 默认演示库为内存 SQLite（`services/copilot/hermes_copilot/demo_data.py`） | `services/copilot/README.md`、`docs/qa/defects-01.md` M-01 | 重启丢数据，生产持久化未接 | 数据线由 B1/SDLC-08/10 负责 | 待建 |
| 独立部署/扩缩容 | ADR-0002 注明当前不需要 | 无独立权限面 | — | 非目标 |

## 4. 验收

### 4.1 文档门禁（Hermes 复跑）

```bash
D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-07
```

期望：本目录对应 3 条检查全 PASS（`design/a1/ 有 ≥1 个 .md`、四节齐全、引用真实存在路径 ≥2），整任务 12 条检查全 PASS。

### 4.2 现状行为可核对项（正例 + 反例）

| AC-ID | 验收对象 | 可核对验收点 | 验证方式 | 当前状态 |
|---|---|---|---|---|
| AC-A1-01 | 端点集合 | 源码 `@app.get/post` 恰为 `/healthz`、`/metrics`、`/tools`、`/ask`、`/eval/run` 5 条 | 对照 `services/copilot/hermes_copilot/api/main.py` | 已实现（证据） |
| AC-A1-02 | 模板契约 | 13 个模板可构造 `ToolSpec` 且 SQL 全过 `check_select_only` | `services/copilot/contracts/validate_contract.py` | 已实现（证据） |
| AC-A1-03 | 正例 `/ask` | 带 `x-hermes-role: viewer` 调 `/ask` 合法问题 → 200，响应含 `citations` 或 `refusal`/`needs_clarification` | golden_30 评测（`docs/reports/00-index.md` 记 100%） | 已实现（证据） |
| AC-A1-04 | 反例：无身份头 | 无角色头 `POST /ask` 合法 body → 401 `UNAUTHENTICATED` | 单测/接口调用 | 已实现（证据） |
| AC-A1-05 | 反例：越权 | `viewer` 调 `POST /eval/run` → 403 `PERMISSION_DENIED`；角色头 `root` → 403 | 对照 `services/copilot/contracts/refusal_matrix.md`、`platform/hermes_platform/rbac.py` | 已实现（证据） |
| AC-A1-06 | 反例：非法参数 | `question` 超 200 字或带额外字段（`extra="forbid"`）→ 422 | `services/copilot/hermes_copilot/api/schemas.py` | 已实现（FastAPI 默认 detail；统一信封为提案） |
| AC-A1-07 | 反例：匿名非法 body（M-03） | 匿名 `POST /ask {"question": ""}` 现状返回 422 而非 401 | `docs/qa/defects-01.md` M-03 | 缺陷未修；修后应为 401 |
| AC-A1-08 | 反例：T07 通配符（L-02） | `keyword="%"` 现状返回 8 行；修后应为 0 行（字面量匹配） | `docs/qa/defects-01.md` L-02 | 缺陷未修 |
| AC-A1-09 | 拒答矩阵 | `NO_EVIDENCE` / `NO_CITATION` / `OUT_OF_SCOPE` 均为 200 且 `refusal:true`；`citations==[]` | `services/copilot/contracts/refusal_matrix.md`、`eval/runner.py` | 已实现（证据） |
| AC-A1-10 | 限流（提案） | 某租户 `/ask` 第 31 次/分 → 429 `RATE_LIMITED` + `Retry-After` | 实现后接口测试 | 提案（未实现） |
| AC-A1-11 | 租户（提案） | 身份无 `tenant_id` → 403 `TENANT_FORBIDDEN`；跨租户查询 0 行 | 实现后接口测试 | 提案（未实现） |
| AC-A1-12 | 配额（提案） | 超配额 → 429 `QUOTA_EXCEEDED`，不写 `ask.answered` | 实现后接口测试 | 提案（未实现） |
| AC-A1-13 | 红线 | 本任务只改 `design/a1/`（及其它 3 个 design 目录），不改 `platform/hermes_platform` 与任何服务实现 | `git status --short` | 由 Hermes 核对 |
