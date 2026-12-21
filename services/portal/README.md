# services/portal —— C1 作品站+数字商品交付闭环 与 C2 招聘情报看板（合并为一个 Web 应用）

**状态：PT-01 骨架 + PT-02 交易核心 + PT-03 看板 3 页（总览/岗位筛选 HTMX/口径说明 + CSV 导出）已完成；后台操作与真实商品待 PT-04/PT-05**

合并依据：原 C1（PHP/Nginx）与 C2（FastAPI+Jinja2+HTMX）只是两套栈做同一件事的不同页面，
统一到 FastAPI + Jinja2 + HTMX 后，RBAC / 审计 / 会话 / metrics / 部署只有一份，K0 直接复用。

## 截图

- `docs/evidence/e2e/`：Playwright 浏览器 E2E 截图证据（D2 为 audio_analyzer）
- 对应 case study：`docs/case-studies/c1.md`

## 已知限制

- `/store/payments/webhook` 的 `pay_url` 是沙箱占位（`/store/mock-pay/{order_no}` 未实现页面）；真实支付渠道接入留 PT-05。
- `portal/admin/` 死信重放、评测入口、真实商品/文件/对象存储留 PT-04/PT-05。
- PT-04 前台页面（作品/商品/下单/下载 + 移动端可读）未做。
- PT-06 备份恢复脚本 + 部署 runbook 未做。

## 结构（PT-01 已交付）

```
services/portal/
  portal/app.py          # create_app() 工厂：/ /healthz /metrics /login(POST/GET) /logout /dashboard{,/jobs,/criteria,/export.csv}
                         #   /store /store/products/{product_id} /store/orders(POST/GET) /store/payments/webhook /store/download/{token}
                         #   /admin /admin/orders /admin/orders/{order_no}/confirm|refund
                         # 观测中间件：hermes_requests_total / hermes_request_latency_ms / x-request-id / 安全响应头
                         # 指标：hermes_portal_logins_total / hermes_portal_active_sessions / hermes_up（共 5 个）
  portal/auth.py         # PBKDF2 密码 + HMAC-SHA256 无状态会话 cookie（hermes_session，HttpOnly/SameSite=Lax）
  portal/templates/      # base.html（移动端可读）+ home / login / dashboard / store / admin / error（3 个空页=看板/商店/管理台）
  portal/tests/test_app.py   # 21 条：公开路由/登录登录失败/开放重定向/cookie 篡改/过期/RBAC 矩阵/metrics/占位端点/安全头
  portal/store/          # PT-02：state_machine.py（7 状态×11 事件矩阵 + IllegalTransitionError 409）
                         #   models.py（users/products/orders/payment_events/download_tokens；sqlite 仓储，transaction() 上下文）
                         #   payments.py（PaymentService：create_order / handle_webhook 四层幂等 / admin_confirm / admin_refund /
                         #                request_refund / resolve_refund / cancel_order；HMAC 验签 ±300s）
                         #   downloads.py（sha256 存储、72h、最多 5 次、撤销；404/410/410/429）
  portal/tests/test_store.py  # 38 条：状态机 77 格全矩阵、重放 3 次只发货 1 次、验签 401/400、422、409 晚到支付、
                         #   admin 退款撤销令牌、HTTP 全流程（下单→回调→下载→限次→退款→410）
  portal/assets/sample_product.txt  # 演示商品交付文件
  Dockerfile             # 构建上下文=仓库根：docker build -f services/portal/Dockerfile .
```

## 权限口径（对齐 DES-02 权限矩阵）

- 未登录访问 session 路由：JSON 客户端 **401** `{"code":"UNAUTHENTICATED"}`；浏览器（`Accept: text/html`）**302 → /login?next=…**（防开放重定向只允许站内单 `/` 开头路径）；
- `guard()` 同时校验 `Permission` 与 `min_role` 门槛（viewer<user<admin）：/dashboard viewer 起、/dashboard/export.csv user 起、/admin 与 /metrics admin、/admin/orders* 需 orders:manage；
- 权限不足 → 403（HTML 不接受时 JSON `PERMISSION_DENIED`），审计与 metrics 由中间件/路由写入；
- 演示账号（`HERMES_PORTAL_USERS` 覆盖）：`admin:admin123` / `user:user123` / `viewer:viewer123`；
- 会话密钥：`HERMES_PORTAL_SECRET`（默认 dev 值，生产必须覆盖）；cookie Secure 由 `HERMES_COOKIE_SECURE=1` 开启。

## 运行

```bash
# 本地 dev：uvicorn（PYTHONPATH 需含 platform 与 services/portal）
cd D:/xiangmu/hermes/services/portal
PYTHONPATH=../platform:. D:/python/python.exe -m uvicorn portal.app:app --port 8000
# 或 Docker（构建上下文必须是仓库根，Dockerfile 要拷 platform/）
docker compose up -d portal     # port 8000；健康检查 /healthz
# 单测
cd D:/xiangmu/hermes && D:/python/python.exe scripts/run_tests.py
```

## 交易闭环口径（PT-02，对齐 ADR-0006）

- 回调：`POST /store/payments/webhook`，头 `X-Pay-Timestamp` / `X-Pay-Signature = hex(HMAC_SHA256(HERMES_PAY_SECRET, f"{ts}.{raw_body}"))`，时间窗 ±300s；**验签先于解析**；
- 四层幂等：payment_events.event_id UNIQUE → `IdempotencyStore.run_once("pay:<event_id>")` → 状态机 → 令牌“无有效令牌才签发”；
- 重放 3 次：`payment_events=1`、`download_tokens=1`、审计 `payment.received×3 / payment.applied×1 / fulfill.done×1 / payment.duplicate×2`，响应 `fulfilled` 仅首次 true；
- 晚到支付（CANCELLED/EXPIRED 收到 paid）→ 409 `ILLEGAL_TRANSITION` + 审计 `payment.late_on_closed`；已支付订单收到新 event_id 的 paid → 200 `duplicate_payment_ignored` + 审计 `payment.duplicate`；
- 下载令牌：明文只在创建响应出现一次，库里只有 `sha256(token)`；过期 410 `TOKEN_EXPIRED`、撤销 410 `TOKEN_REVOKED`、超 5 次 429 `TOKEN_LIMIT`、未知 404；订单 REFUNDED 时自动撤销全部令牌；下载写审计 `download.served`（只记 hash 前 8 位）；
- 订单详情 `GET /store/orders/{order_no}`：本人或 admin，否则 403 `FORBIDDEN`；管理操作 `/admin/orders/{order_no}/confirm|refund` 走 `orders:manage`。

## 看板（PT-03）

```
portal/dashboard/queries.py   # 只读查询：dashboard_metrics / search_jobs（分页 1..50，参数白名单）/ export_jobs_csv / criteria_cards / build_demo_mart_db
portal/dashboard/routes.py    # /dashboard 总览（6 指标卡 + 内联 SVG 30 天趋势 + 地区 Top8）、/dashboard/jobs（HTMX 局部刷新：HX-Request → 只回 _jobs_table 片段）、
                              # /dashboard/criteria 口径页、/dashboard/export.csv（审计 dashboard.export）
portal/templates/dashboard/{overview,jobs,_jobs_table,criteria}.html
portal/static/htmx.min.js     # vendored htmx 1.9.12（离线可用，不依赖 CDN）
portal/tests/test_dashboard.py  # 21 条：3 页渲染、筛选/分页/注入字面量、非法参数 422、HTMX 片段、导出 RBAC+审计、P95<2s
```

- demo 数据：`build_demo_mart_db()`（sqlite 内存 32 条在报 + 30 天 mart_jobs_daily）；SQL 全部 `?` 绑定，可原样跑 DuckDB（生产 `create_app(dashboard_conn=<duckdb conn>)`）。
- **导出权限按 DES-02 权限矩阵执行**（不按 PT-03 brief 的“仅 admin”）：`export ∈ {user, admin}` → anonymous 401 / viewer 403 / user 200 / admin 200；说明见 `docs/qa/pt03-dashboard-notes.md`。

## 待建

```
portal/admin/       死信重放、评测入口、真实商品/文件/对象存储       # PT-04 / PT-05
```
`/store/payments/webhook` 的 `pay_url` 是沙箱占位（`/store/mock-pay/{order_no}` 未实现页面）；真实支付渠道接入留待 PT-05。
