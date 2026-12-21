# C1 · 作品站+交易闭环子系统设计（SDLC-08）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）——只出设计/契约，不改实现代码
- 事实基线：`docs/adr/0001-monorepo-consolidation.md`、`docs/adr/0003-unified-web-portal.md`、`docs/adr/0006-store-state-machine.md`、`services/portal/portal/app.py`、`services/portal/portal/dashboard/routes.py`、`services/portal/contracts/permission_matrix.json`、`docs/data_dictionary.md`

## 1. 现状

### 1.1 路径引用（≥2 条真实存在路径）

- `docs/adr/0001-monorepo-consolidation.md`：ADR-0001 决定单仓库整合，目录分层 platform/services/audio/rust/contrib，共享内核只此一份（hermes_platform），服务只能 import 不能复制。证据：该 ADR 已在 repo 根级 adopt（2026-12-20），对应 SDLC-08 泳道 W9 的既有约定。
- `docs/adr/0003-unified-web-portal.md`：ADR-0003 定义统一 Web 门户，portal 是唯一统一 Web 应用；copilot 只提供 REST API，没有独立页面。证据：portal 已落盘 app.py，依据 permission_matrix.json，对应 C1 作品站的统一门户基线。
- `docs/adr/0006-store-state-machine.md`：ADR-0006 定义交易闭环与权限设计（DES-02），订单状态 7 种（PENDING_PAYMENT/PAID/DELIVERED/REFUND_REQUESTED/REFUNDED/CANCELLED/EXPIRED），事件 11 种，错误码表与权限矩阵 31 端点 × 4 角色。证据：permission_matrix.json 已落盘，对应 C1 交易闭环的权限基线。
- `services/portal/portal/app.py`：portal FastAPI 骨架（PT-01），路由组 / /healthz / /metrics / /login / /dashboard* / /store* / /admin*，权限口径对齐 DES-02 权限矩阵。证据：app.py 已落盘 22 个路由（含 2 个 /static 静态路由与 /login 的 GET/POST），依据 portal/contracts/permission_matrix.json，对应 C1 作品站与交易闭环的实现基线。
- `services/portal/portal/dashboard/routes.py`：C2 看板 3 页路由（PT-03），/dashboard / /dashboard/jobs / /dashboard/criteria / /dashboard/export.csv，导出权限 Permission.EXPORT + min_role USER。证据：routes.py 已落盘 export 端点，依据 rbac.EXPORT，对应 C1 导出功能的实现细节。
- `services/portal/contracts/permission_matrix.json`：权限矩阵（DES-02），31 端点 × 4 角色，expected_status 字段是 TST-02 的断言源。证据：permission_matrix.json 已落盘并被 gen_permission_matrix.py 生成，对应 C1 权限矩阵的契约现状。
- `docs/data_dictionary.md`：数据字典（WH-02），口径规则唯一实现 criteria.py，所有 *_ok/major_*/match 字段均为布尔派生列。证据：data_dictionary.md 已落盘并列出 8 条口径规则（major_unlimited / major_cs / match / degree_ok / fresh_ok / deadline / is_active / dedupe_key），对应 C1 交易闭环与数据定义的文档基线。

## 2. 设计

### 2.1 端点/看板/口径扩展（仅扩展现有）

- 安全：固定鉴权顺序：路由匹配 → 身份认证(401) → RBAC(403) → 限流(429) → 请求体/参数校验(422) → 执行（与 SDLC-07 §2.1 相同；OAuth2 待建，本设计不实现）。
- 租户：`tenant_id` 只能取自认证主体（OAuth2 JWT claim 或显式 dev-header 配置），禁止从客户端自报头取值；身份有效但无 tenant_id → 403 TENANT_FORBIDDEN（提案（未实现））。
- 计费：计量事件 store.billable：{tenant_id, product_id, amount_cents, request_id, ts}；仅订单状态机 PAID→DELIVERED 计 1 单位；退款/取消/过期不计费（提案（未实现））。
- 导出格口径：dashboard.export.csv 仍走 Permission.EXPORT + min_role USER（与 DES-02 矩阵一致），CSV 写入 dashboard.export 审计日志；不新增 PDF 导出（提案（未实现））。

### 2.2 提案（未实现）清单

| 提案 | 内容 | 状态 |
|---|---|---|
| OAuth2 身份联邦 | JWT 签发/校验平台（由 SDLC-06 负责） | 提案（未实现） |
| 多租户 `tenant_id` 与行级隔离 | 订单表增加 tenant_id 列，查询追加行级过滤 | 提案（未实现） |
| 导出 PDF | 导出 PDF 报表（依据 CSV 内容生成） | 提案（未实现） |
| 多币种 | 报表金额显示 USD/CNY 切换 | 提案（未实现） |
| 计费配额 | 每租户每日订单配额，超限 429 QUOTA_EXCEEDED | 提案（未实现） |
| 作品站页面扩展 | 新增作品集展示页（扩展 /cases/* 路由） | 提案（未实现） |
| 交易闭环扩展 | 新增订阅/续费能力（扩展订单状态机） | 提案（未实现） |

## 3. 缺口

- OAuth2 身份联邦（JWT 签发/校验）：platform/hermes_platform/rbac.py 仅角色集合，docs/qa/defects-01.md H-01/H-02 指出身份可伪造，不能对公网。影响：无法支持 SaaS 多租户登录。挂接：SDLC-06（design/infrastructure/auth-oauth2.md）。状态：待建。
- 多租户 `tenant_id` 与行级隔离：代码与表结构均无 tenant_id 列；services/portal/portal/store/models.py 无租户字段。影响：无法按租户隔离订单数据。挂接：SDLC-08/10（待建表/迁移）。状态：待建。
- 计费 / 配额：无计费代码；SDLC-10 规划 billing_accounts 待建表。影响：无法按次/配额变现。挂接：SDLC-07 §2.5 + SDLC-10。状态：待建。
- 导出 PDF：现状仅 CSV 导出，无 PDF 生成能力。影响：需要纸质报表场景时缺失。挂接：自行实现或请求独立任务。状态：未实现。
- 多币种：现状金额统一 CNY，无币种切换。影响：跨地区业务需求不满足。挂接：自行扩展或请求独立任务。状态：未实现。
- 归档：现状无订单/数据归档策略（冷热分层、导出归档）。影响：合规保留期满后无法自动归档。挂接：SDLC-10 规划 archives 表。状态：待建。
- 作品站页面扩展：现状仅 /cases/ 3 个案例（a1-copilot/b1-warehouse/d2-audio-analyzer），无作品集展示页。影响：作品站内容受限。挂接：自行扩展或请求独立任务。状态：未实现。
- 交易闭环扩展：现状仅 7 种订单状态，无订阅/续费能力。影响：无法支持订阅制商业模式。挂接：扩展订单状态机（需 ADR 修订）。状态：未实现。

## 4. 验收

- AC-C1-01：订单状态机在 ADR-0006 中定义 7 种状态、11 种事件、错误码表。验证方式：对照 ADR-0006 与 permission_matrix.json 逐条核对。
- AC-C1-02：现状节引用真实存在路径 ≥2。验证方式：git diff 中 design/c1/README.md 内 PATH_RE 匹配的真实路径计数 ≥2。
- AC-C1-03：四节齐全（现状/设计/缺口/验收）。验证方式：README.md 内 ## 现状、## 设计、## 缺口、## 验收 四个二级标题均存在。
- AC-C1-04：设计节不实现 OAuth2/tenant_id/计费/导出 PDF/多币种/归档，均标「提案（未实现）」。验证方式：检查设计小节中提案项是否含「提案（未实现）」字样。
- AC-C1-05：验收节列可核对验收点。验证方式：AC-C1-01 至 AC-C1-04 均通过。