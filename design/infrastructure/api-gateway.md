# design/infrastructure/api-gateway.md

## 依据

- `services/copilot/hermes_copilot/api/main.py` – 自带 FastAPI 中间件与审计/限流，`/metrics` 为 admin 专属。
- `services/ingest/hermes_ingest/api/main.py` – 同上，各服务独立中间件与 `/metrics` 端点。
- `services/portal/portal/app.py` – 门户层中间件与会话管理，`/metrics` 为 admin 专属。
- `docker-compose.yml` – 仅 postgres（5433）与 portal（8000）两个服务，无反向代理。
- `scripts/ci_local.py` – 门禁中包含 `contracts` 校验（DES-01…DES-04）。
- `ops/alerts.yml` – 现有 7 条告警全部基于 `hermes_*` 指标，网关设计不得改写或遮蔽各服务 `/metrics` 输出。

## 目标

- 设计统一的反向代理（如 Caddy/Nginx）作为入口，将 `/copilot/*`、`/ingest/*`、`/portal/*` 路由到对应服务，路由表如下：
  | 路径前缀 | 目标服务 | 端口 |
  |---|---|---|
  | `/portal` | portal | 8000（compose 已映射） |
  | `/copilot` | copilot | 8001（`docker-compose.yml` 注释里约定的 copilot 端口） |
  | `/ingest` | ingest | 8002（`docs/runbook.md` 本地启动端口） |
- 定义限流头：`X-RateLimit-Limit`、`X-RateLimit-Remaining`、`X-RateLimit-Reset`，以及 `X-Request-Id`、`X-Content-Type-Options` 等安全头。
- 规定网关层剥离不可信的 `X-Hermes-Role` 入站头：网关在 `HERMES_AUTH_MODE=oauth2` 时移除入站 `X-Hermes-Role`，仅在 `HERMES_AUTH_MODE=legacy` 时透传；生产环境仅允许可信身份或网关签发的 JWT。
- 429 契约：当限流触发时返回 HTTP 429，错误码 `RATE_LIMIT_EXCEEDED`，消息 `"请求频率过快，请稍后重试"`，附带 `Retry-After` 头。

## 迁移步骤

1. 编写 Caddyfile/Nginx 配置草案，映射现有服务端口，不修改服务代码。
2. 在网关中实现限流中间件（基于 IP / 角色 / JWT），输出限流头。
3. 更新 `docker-compose.yml`，将网关作为前置服务，其他服务仅暴露内网端口。
4. 更新 `scripts/ci_local.py`，新增网关配置语法检查（可选），但不改变现有 6 道门禁。
5. 设定回滚条件：若网关路由在 5 分钟内出现 5xx 错误率 > 2%，回切至直接服务端口并记录 audit_log 事件。

## 非目标

- 不在当前阶段部署 Kubernetes Ingress 或 Helm Chart。
- 不移除各服务自带的 FastAPI 中间件，仅作为网关前置。
- 不实现基于 OAuth2 的完整网关鉴权，仅设计与占位。
- 不将网关配置提交至生产环境。
