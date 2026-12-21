# Hermes API 契约（OpenAPI 3.0.x，仅现有端点）

本目录契约由架构设计泳道（SDLC-09）从源码 FastAPI decorator 逐条枚举生成，**不发明源码中不存在的端点**。

- 契约文件：`design/api/openapi.json`（OpenAPI 3.0.3）
- 本文档：`design/api/README.md`（枚举口径、认证现状、错误码表、未实现能力清单）

## 1. 枚举口径

### 1.1 唯一枚举源（源码 decorator）

按以下 5 个源码文件中的路由装饰器逐条枚举（正则口径与 `scripts/check_sdlc.py` 一致：`@(app|router).(get|post|put|delete|patch)("<path>")`）：

| 服务（tag） | 源码文件 | 路由数 |
|---|---|---:|
| `copilot` | `services/copilot/hermes_copilot/api/main.py` | 5 |
| `ingest` | `services/ingest/hermes_ingest/api/main.py` | 7 |
| `portal` | `services/portal/portal/app.py` | 22 |
| `dashboard` | `services/portal/portal/dashboard/routes.py` | 4 |
| `audio_analyzer` | `services/audio_analyzer/hermes_audio_analyzer/web/app.py` | 6 |
| **合计 decorator** | | **44** |

### 1.2 归一规则

- **路径保持源码原样**：不加 `/copilot`、`/ingest` 等服务前缀；路径参数保留源码变量名（如 `/cases/{slug}`、`/store/products/{product_id}`、`/store/orders/{order_no}`、`/store/download/{token}`），不改成 `{id}`。
- **按 tag 区分服务**：顶层 tags 为 `copilot` / `ingest` / `portal` / `dashboard` / `audio_analyzer`；`dashboard` 与 `portal` 共用同一服务进程与会话。
- **同名路径去重**：3 个路径在不同服务源码中重复出现，OpenAPI 的 `paths` 不能有重复 key，也不能在同一路径同一方法下放两个 operation，因此合并为一个 operation，`tags` 列出全部涉及服务，用 `x-service-variants` 和 `description` 写明各服务的行为差异（不改路径、不造端点）：
  - `GET /`：`portal` 首页 + `audio_analyzer` Web 控制台
  - `GET /healthz`：`copilot` / `ingest` / `portal` / `audio_analyzer` 四服务健康检查
  - `GET /metrics`：`copilot` / `ingest` / `portal` 三服务指标（前两者用 `X-Hermes-Role`，portal 用会话 cookie）
- 统计结果：**44 条 decorator → 37 个唯一 path → 38 个 operation**（`/login` 同时有 GET 与 POST；上述 3 个同名路径各合并 1 个 GET）。

### 1.3 operation 必填项

每个 operation 均包含：

- `summary`：该端点摘要
- `tags`：所属服务（同名路径为多 tag）
- `security`：认证要求（`HermesRoleHeader` / `PortalSessionCookie` / `PayWebhookSignature`+`PayWebhookTimestamp`，匿名为空数组 `[]`，并附 `x-auth` 与 `description` 说明）
- `responses`：至少 `200`（或源码实际成功码 `201`/`302`/`303`），并按源码实际行为补充 `400`/`401`/`403`/`404`/`409`/`410`/`422`/`429`
- `requestBody` / `parameters`：请求体字段名、枚举、长度与查询参数约束以源码 `schemas.py` / Pydantic 模型为准

## 2. 认证现状

**现状 = 请求头角色，不是 OAuth2。**

| 范围 | 机制 | 说明 |
|---|---|---|
| `copilot`、`ingest`（API 服务） | **请求头 `X-Hermes-Role`**（大小写不敏感，配置项 `HERMES_ROLE_HEADER`，默认 `x-hermes-role`） | 角色枚举 `viewer` \| `user` \| `admin`；请求头缺失或为空 → `401 UNAUTHENTICATED`；角色权限或 `min_role` 门槛不足、未知角色值 → `403 PERMISSION_DENIED`。权限矩阵唯一实现在 `platform/hermes_platform/rbac.py`。 |
| `portal`（含 `dashboard`） | 登录会话 cookie `hermes_session`（`POST /login` 签发，HMAC-SHA256 无状态 token，HttpOnly / SameSite=Lax，默认 TTL 8 小时） | 未登录 JSON 客户端 → `401 UNAUTHENTICATED`；浏览器 `Accept: text/html` 访问受保护页面 → `302 /login?next=...`；已登录但权限不足 → `403 PERMISSION_DENIED`（HTML 请求渲染 403 错误页，JSON 请求返回错误体）。 |
| portal 支付回调 | HMAC 验签（`X-Pay-Timestamp` + `X-Pay-Signature`，±300s 窗口） | 不走会话/角色；缺签名或签名不匹配 → `401 INVALID_SIGNATURE`；时间戳非法/超窗 → `400 STALE_TIMESTAMP`。 |
| portal 下载 | 路径令牌 `GET /store/download/{token}` | 不走会话/角色；令牌仅存 sha256、72h 过期、最多 5 次、退款可撤销。 |
| `audio_analyzer` Web | **匿名** | 本机分析控制台，无鉴权。 |

**OAuth2 / OIDC / JWT 统一认证尚未实现，标记为「待建」**（已作为未实现能力列在 `requirements/enterprise-requirements.md` 与 `design/` 相关契约中）；当前 portal 的会话 cookie 与 copilot/ingest 的角色请求头均是开发阶段方案，不能当作 OAuth2 使用。

## 3. 错误码表

错误响应统一形状（见 `components.schemas.ErrorResponse`）：`{"code": "<CODE>", "message": "...", "details": {...}}`。来源：`platform/hermes_platform/errors.py`、`platform/hermes_platform/rbac.py`、`services/portal/portal/store/{payments,downloads,state_machine}.py`、`services/copilot/hermes_copilot/api/main.py`、`services/ingest/hermes_ingest/api/main.py`、`services/portal/portal/app.py`。

| HTTP | code | 触发场景 / 来源 |
|---:|---|---|
| 401 | `UNAUTHENTICATED` | copilot/ingest 缺少或空 `X-Hermes-Role`；portal 无有效会话（JSON 请求） |
| 403 | `PERMISSION_DENIED` | 角色权限或 `min_role` 门槛不足；未知角色（`parse_role`） |
| 403 | `FORBIDDEN` | portal 订单访问非本人且非 admin（`ForbiddenOrderAccessError`） |
| 404 | `ORDER_NOT_FOUND` | portal 订单不存在 |
| 404 | `PRODUCT_NOT_FOUND` | portal 商品不存在或已下架 |
| 404 | `TOKEN_NOT_FOUND` | 下载令牌不存在 / 对应商品或文件缺失 |
| 404 | `NOT_FOUND` | ingest 未知路由（StarletteHTTPException 映射） |
| 405 | `METHOD_NOT_ALLOWED` | ingest 方法不允许 |
| 409 | `ILLEGAL_TRANSITION` | portal 订单状态机非法跳转（含已关闭订单晚到支付） |
| 410 | `TOKEN_EXPIRED` | 下载令牌超过 72h |
| 410 | `TOKEN_REVOKED` | 下载令牌已撤销（如订单退款） |
| 422 | `INVALID_PARAM` | 查询/筛选/分页参数校验失败（InvalidParamError；ingest 的 RequestValidationError 统一映射） |
| 422 | `INVALID_PARAMS` | portal 下单/回调/模拟支付参数非法（`InvalidPaymentParamsError` 及 mock-pay 表单校验） |
| 422 | `PARSE_FAILED` | 采集/解析失败（平台错误基类定义） |
| 429 | `TOKEN_LIMIT` | 下载令牌超过最多次数（默认 5 次） |
| 429 | `RATE_LIMITED` | 平台错误基类已定义（当前路由未接入限流中间件，待建） |
| 401 | `INVALID_SIGNATURE` | portal 支付回调缺签名或 HMAC 不匹配 |
| 400 | `STALE_TIMESTAMP` | portal 支付回调 `X-Pay-Timestamp` 非 unix 秒或超出 ±300s |
| 404 | `TEMPLATE_NOT_FOUND` | 平台错误基类定义 |
| 503 | `DB_UNAVAILABLE` | 平台错误基类定义 |
| 504 | `TIMEOUT` | 平台错误基类定义（只读 SQL 超时等） |
| 500 | `INTERNAL` | 未分类异常兜底（HermesError 默认码） |
| 任意 | `HTTP_<status>` | ingest 其他 Starlette HTTP 异常的通用码 |

补充说明：

- copilot `POST /ask` 的请求体校验错误由 FastAPI 默认返回 422；业务侧 `InvalidParamError` 由 `HermesError` 处理器返回 422 `INVALID_PARAM`。
- audio_analyzer `/api/analyze`、`/api/compare` 的样本/分析/阈值错误返回 HTTP 400 `{"ok": false, "error": "..."}`（不是统一 `ErrorResponse`）；请求体校验失败为 FastAPI 默认 422。
- 响应头：请求带 `x-request-id` 或中间件生成后回写 `x-request-id`，并设置 `x-content-type-options: nosniff`（portal 另含 `x-frame-options: DENY`、`referrer-policy: same-origin`）。

## 4. 未实现能力清单（契约中刻意不包含的端点/机制）

以下能力在源码中没有对应 FastAPI decorator 或尚未接线，因此 **不写入 `openapi.json`**，均标记为待建：

1. **OAuth2 / OIDC / JWT 登录、刷新令牌、令牌吊销**：当前只有 `X-Hermes-Role` 请求头（copilot/ingest）与 portal 自研签名会话 cookie。
2. **统一限流/配额执行**：`RateLimitedError` (429) 已定义，但未接入路由中间件。
3. **多租户与计费接口**（租户/套餐/账单）：待建。
4. **用户注册、改密、找回密码、会话列表/强制下线**：portal 仅有 `POST /login`、`POST /logout`。
5. **订单退款申请/审批/取消/过期等独立端点**：`PaymentService` 内部有 `request_refund` / `resolve_refund` / `cancel_order` 方法，但没有对应路由 decorator；对外只有 `/admin/orders/{order_no}/confirm`、`/admin/orders/{order_no}/refund`。
6. **OpenAPI 在线文档 UI**：各服务 `FastAPI(...)` 均设置 `docs_url=None, redoc_url=None, openapi_url=None`；本契约是设计交付物，不是运行时暴露的 `/docs` 端点。
7. **采集/仓库/Copilot 以外的新增写接口**（如采集触发、商品后台 CRUD、真实支付渠道回调之外的渠道适配）：源码无端点。
8. **健康检查深检（依赖探测）与就绪/存活分离**：仅提供 `GET /healthz` 浅检查。

## 5. 验证与自测口径

- 验收命令：`D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-09`
- 该检查会从上述 5 个源码文件重新枚举 decorator 路径并归一化 `{param}` 后与 `openapi.json` 的 `paths` 做集合比对（不多不少），并校验 `openapi` 以 `3.` 开头、`info.title`/`info.version`、每个 operation 含 `summary`/`tags`/`responses`，以及本 README 含 `X-Hermes-Role`、`OAuth2`、`待建`、`401`、`403`。
- 反例自测思路（非法输入/越权）：
  - 越权：`GET /metrics` 携带 `X-Hermes-Role: viewer` 应为 403 `PERMISSION_DENIED`；不带请求头应为 401 `UNAUTHENTICATED`。
  - 非法参数：`GET /jobs?limit=0` 或 `GET /jobs?degree_ok=maybe` 应为 422 `INVALID_PARAM`；`GET /store/download/not-a-real-token` 应为 404 `TOKEN_NOT_FOUND`。
  - 非法契约反例：若从 `paths` 删除任一源码路径或添加源码外路径，`check_sdlc.py` 的「源码路由全部落入 spec」/「spec 不发明源码外端点」会 FAIL。
