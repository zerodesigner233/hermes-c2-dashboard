# ADR-0006：交易闭环与权限设计（DES-02）

- 状态：已采纳（2026-12-20）　负责人：Antigravity　权威矩阵文件：`services/portal/contracts/permission_matrix.json`
- 下游：`PT-01`（portal 骨架 / 会话 / 路由守卫）、`PT-02`（状态机 / 验签 / 幂等 / 令牌）、`TST-02`（越权矩阵测试）
- 权限枚举必须取 `platform/hermes_platform/rbac.py` 的 `Permission`：`query` / `export` / `eval:run` / `ops:replay` / `orders:manage` / `admin`；角色 `viewer` / `user` / `admin`。本任务不改实现代码。

## 1. 订单状态与事件

**状态（7）**：`PENDING_PAYMENT`（待支付）、`PAID`（已支付）、`DELIVERED`（已发货）、`REFUND_REQUESTED`（退款中）、`REFUNDED`（已退款）、`CANCELLED`（已取消）、`EXPIRED`（已过期）。

**事件（11）**：`ORDER_CREATE`、`PAYMENT_CONFIRMED`、`PAYMENT_FAILED`、`CANCEL`、`EXPIRE`、`FULFILL`、`REFUND_REQUEST`、`REFUND_APPROVED`、`REFUND_REJECTED`、`ADMIN_MARK_PAID`、`ADMIN_REFUND`。

### 状态 × 事件 跳转矩阵（单元格 = 目标状态；`×` = ILLEGAL，必须抛 `IllegalTransitionError` 并写审计）

| 当前状态 \ 事件 | ORDER_CREATE | PAYMENT_CONFIRMED | PAYMENT_FAILED | CANCEL | EXPIRE | FULFILL | REFUND_REQUEST | REFUND_APPROVED | REFUND_REJECTED | ADMIN_MARK_PAID | ADMIN_REFUND |
|---|---|---|---|---|---|---|---|---|---|---|---|
| （无订单） | PENDING_PAYMENT | × | × | × | × | × | × | × | × | × | × |
| PENDING_PAYMENT | × | PAID | CANCELLED | CANCELLED | EXPIRED | × | × | × | × | PAID | × |
| PAID | × | × | × | × | × | DELIVERED | REFUND_REQUESTED | × | × | × | REFUNDED |
| DELIVERED | × | × | × | × | × | × | REFUND_REQUESTED | × | × | × | REFUNDED |
| REFUND_REQUESTED | × | × | × | × | × | × | × | REFUNDED | *回到申请前状态* | × | REFUNDED |
| REFUNDED | × | × | × | × | × | × | × | × | × | × | × |
| CANCELLED | × | × | × | × | × | × | × | × | × | × | × |
| EXPIRED | × | × | × | × | × | × | × | × | × | × | × |

补充规则：
- `REFUND_REJECTED`：订单带 `refund_from_state`（申请退款前的 `PAID` 或 `DELIVERED`），目标 = 该字段值；没有该字段 → ILLEGAL。
- `PAYMENT_CONFIRMED` 对已是 `PAID`/`DELIVERED` 的订单：由幂等层先拦（§2 第 3 步），**不同 event_id** 才落到状态机；此时按“重复支付”处理：`HTTP 200 {status:"duplicate_payment_ignored"}` + 审计 `payment.duplicate`，不改状态（不视为 ILLEGAL，避免回调重试风暴）。
- 对 `CANCELLED` / `EXPIRED` 订单收到 `PAYMENT_CONFIRMED`（晚到支付）：`409 {code:"ILLEGAL_TRANSITION"}` + 审计 `payment.late_on_closed`，进入人工退款流程（`ADMIN_REFUND` 由待支付直接到 REFUNDED？不允许——由运维线下退款并仅写审计）。
- 终态：`REFUNDED` / `CANCELLED` / `EXPIRED` 之后任何事件 ILLEGAL。

## 2. 回调处理顺序（幂等四层，`PT-02` 照此实现）

```
POST /store/payments/webhook  (raw body + X-Pay-Timestamp + X-Pay-Signature)
 1. 读原始 body，entropy/长度检查 → 写 payment_events（insert or ignore，event_id UNIQUE）  ← 第 1 层（DB 唯一约束）
 2. 验签：HMAC_SHA256(secret, timestamp + "." + raw_body) == X-Pay-Signature，且 |now - timestamp| <= 300s
    失败 → 401 INVALID_SIGNATURE / 400 STALE_TIMESTAMP（不写业务状态）
 3. 幂等：IdempotencyStore.run_once(f"pay:{event_id}", handler)                            ← 第 2 层（幂等键）
    handler = 事务内：SELECT order FOR UPDATE → 状态机 check（第 3 层）→ 变更状态 →
              生成下载令牌（仅当该订单无有效令牌）→ 写 audit_log（before/after）
    重复 event_id → 直接返回上次结果，不执行 handler
 4. 状态机：只有矩阵允许的跳转才改状态，否则 ILLEGAL_TRANSITION（或 duplicate_payment_ignored）
 5. 返回：200 {ok, event_id, order_no, state, fulfilled: true|false}
```

**同一 webhook 重放 3 次的期望**（`PT-02` 验收）：
- `payment_events`：1 行（event_id 唯一）；`IdempotencyStore` 记录 `pay:<event_id>` 1 条；
- 订单状态：`PAID` →（首个事件内 `FULFILL`）`DELIVERED`；重放 2 次不改状态；
- `download_tokens`：**只 1 个**（handler 只执行 1 次；即使并发，令牌生成前检查该订单有效令牌存在性）；
- `audit_log`：`order.created` 1 条、`payment.applied` 1 条、`payment.duplicate` 2 条；`fulfill` 只有 1 条；
- 3 次响应均为 200，`fulfilled` 字段仅首次为 true。

## 3. 下载令牌规则

| 项 | 规则 |
|---|---|
| 生成 | `secrets.token_urlsafe(32)`（≥256 bit 熵）；明文只在创建响应/下载链接里出现一次 |
| 存储 | 只存 `token_hash = sha256(token)`（64 hex，UNIQUE）；`download_tokens(id, order_no, token_hash, created_at, expires_at, max_downloads, downloads_count, revoked_at)` |
| 有效期 | 默认 72h（`expires_at = created_at + 72h`），过期 → 410 `TOKEN_EXPIRED` |
| 次数 | `max_downloads = 5`；每次成功下载 `downloads_count + 1`；超限 → 429 `TOKEN_LIMIT` |
| 撤销 | admin 可撤销（`revoked_at`）；订单进入 `REFUNDED` 时**自动撤销该订单全部令牌** → 410 `TOKEN_REVOKED` |
| 下载 | 校验 hash 存在 + 未过期 + 未撤销 + 次数未超 → 流式返回文件；写审计 `download.served`（不记 token 明文，只记 token_hash 前 8 位） |

## 4. 错误码表

| code | HTTP | 触发 |
|---|---|---|
| INVALID_SIGNATURE | 401 | 回调签名不匹配 |
| STALE_TIMESTAMP | 400 | 回调时间戳超出 ±300s |
| UNAUTHORIZED | 401 | 未登录访问需要会话的路由 |
| FORBIDDEN | 403 | 角色无权限 / 非订单所有者访问订单 |
| INVALID_PARAMS | 422 | 下单/回调字段缺失或类型错 |
| ORDER_NOT_FOUND | 404 | 订单号不存在 |
| ILLEGAL_TRANSITION | 409 | 状态机拒绝（含对已关闭订单的晚到支付） |
| duplicate_payment_ignored | 200 | 已支付/已发货订单收到新的支付成功事件 |
| TOKEN_EXPIRED / TOKEN_REVOKED | 410 | 下载令牌过期 / 被撤销 |
| TOKEN_LIMIT | 429 | 下载次数超限 |

## 5. mock 支付协议（沙箱，PT-02 实现）

- 请求头：`X-Pay-Timestamp`（unix 秒整数）、`X-Pay-Signature` = `hex(HMAC_SHA256(secret, f"{timestamp}.{raw_body}"))`；secret 读 `HERMES_PAY_SECRET`（dev 默认 `dev_pay_secret`，禁止用于生产）。
- body（JSON，字段写死）：`{"event_id": "evt_xxx", "order_no": "ORD-YYYYMMDD-0001", "amount_cents": 9900, "status": "paid"|"failed", "paid_at": "ISO8601"}`
- 校验：签名先于任何解析；`amount_cents` 必须等于订单金额，否则 422（不改状态）。
- 时间窗口 ±300s；`event_id` 全局唯一（建议 `evt_<order_no>_<seq>`）。

## 6. 权限矩阵（完整 31 端点 × 4 角色见 `permission_matrix.json`）

**通用规则**
- 未登录（anonymous）：除公开页（`/`、`/store`、商品详情）、`/healthz`、支付回调（走 HMAC 而不是会话）、下载链接（token 即凭证）外，一律 **401**。
- 角色权限取自 `hermes_platform.rbac.ROLE_PERMISSIONS`：`viewer`={query}，`user`={query,export}，`admin`=全部。
- 权限不足 → **403**；端点标注的 `permission` 字段必须是 `rbac.Permission` 的 6 个值之一；没有合适枚举的操作（如下单、查看自己的订单）用 `min_role` + 对象级归属校验（`PT-02` 实现）：下单 `min_role=user`，订单详情只能看自己的（非 owner 的 user → 403）。
- 角色在 dev 用 `x-hermes-role` 头模拟（`Settings.role_header`），生产为登录会话 cookie。

**端点分组（服务前缀省略）**

| 服务 | 端点 | permission | min_role | 匿名 | viewer | user | admin |
|---|---|---|---|---|---|---|---|
| portal | GET / 、GET /store、GET /store/products/{id} | — | — | 200 | 200 | 200 | 200 |
| portal | GET /healthz | — | — | 200 | 200 | 200 | 200 |
| portal | GET /login、POST /login | — | — | 200/302 | 200/302 | 200/302 | 200/302 |
| portal | GET /metrics | admin | admin | 401 | 403 | 403 | 200 |
| portal | GET /dashboard、GET /dashboard/jobs、GET /dashboard/criteria | query | viewer | 401 | 200 | 200 | 200 |
| portal | GET /dashboard/export.csv | export | user | 401 | 403 | 200 | 200 |
| portal | POST /store/orders | query | user | 401 | 403 | 201 | 201 |
| portal | GET /store/orders/{order_no} | query | user | 401 | 403 | 200（仅本人，否则 403） | 200 |
| portal | POST /store/payments/webhook | —（HMAC） | — | 200（合法签名） | 同 | 同 | 同 |
| portal | GET /store/download/{token} | —（token） | — | 200（有效 token） | 同 | 同 | 同 |
| portal | GET /admin、GET /admin/orders | admin | admin | 401 | 403 | 403 | 200 |
| portal | POST /admin/orders/{order_no}/confirm、…/refund | orders:manage | admin | 401 | 403 | 403 | 200 |
| ingest | GET /healthz | — | — | 200 | 200 | 200 | 200 |
| ingest | GET /metrics | admin | admin | 401 | 403 | 403 | 200 |
| ingest | GET /jobs、GET /stats、GET /reports/latest | query | viewer | 401 | 200 | 200 | 200 |
| ingest | POST /ops/replay、POST /ops/reindex | ops:replay | admin | 401 | 403 | 403 | 200 |
| copilot | GET /healthz | — | — | 200 | 200 | 200 | 200 |
| copilot | GET /metrics | admin | admin | 401 | 403 | 403 | 200 |
| copilot | GET /tools、POST /ask | query | viewer | 401 | 200 | 200 | 200 |
| copilot | POST /eval/run | eval:run | admin | 401 | 403 | 403 | 200 |

> `permission_matrix.json` 的 `expected_status` 字段（4 角色逐格）就是 `TST-02` 的断言源：测试按 `endpoint × role` 逐格请求，状态码不符即失败（缺一格算漏）。

## 7. 审计动作名（portal）

`auth.login`、`order.created`、`payment.received`、`payment.applied`、`payment.duplicate`、`payment.late_on_closed`、`fulfill.done`、`token.issued`、`token.revoked`、`download.served`、`order.status_changed`、`admin.confirm`、`admin.refund`。
每条要带：`actor, role, action, resource="order", resource_id=order_no, request_id, before{state}, after{state}`。
