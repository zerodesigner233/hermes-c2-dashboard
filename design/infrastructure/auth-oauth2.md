# design/infrastructure/auth-oauth2.md

## 依据

- `platform/hermes_platform/rbac.py` – Role/Permission 枚举与 `has_permission` 逻辑（viewer/user/admin），不解析请求头。
- `services/copilot/hermes_copilot/api/main.py` – `_guard` 中通过 `request.headers.get(role_header)` 解析 `X-Hermes-Role`，缺失返回 401。
- `services/ingest/hermes_ingest/api/main.py` – `_guard` 同样通过 `request.headers.get(role_header)` 解析 `X-Hermes-Role`，结构与 copilot 一致。
- `requirements/enterprise-requirements.md` – 明确 OAuth2 / 多租户 / 计费 为「待建（SDLC-06 设计）」。

## 目标

- 设计 OAuth2 Authorization Code 流程与 Client Credentials 流程，产出 JWT，声明 `sub`、`role`、`exp`、`jti`，用于取代/dev 环境对 `X-Hermes-Role` 的依赖。
- 双栈决策顺序：先验 JWT 签名与 `role` claim；若 JWT 合法且 `role` 满足最小权限则通过；若 JWT 无效或 claim 不足，再回退至 `X-Hermes-Role` 头；若两者均缺失或均 insufficient → 401； JWT 存在但 `role` 门槛不足 → 403。
- 在 `design/infrastructure/auth-oauth2.md` 中明确注明：OAuth2 / 多租户 / 计费 为「待建（SDLC-06 设计，未实现）」。

## 迁移步骤

1. 为每个服务（copilot, ingest, portal）新增 JWT 验证中间件，位于 `_ guard` 之前，从环境变量 `HERMES_JWT_SECRET` 或 `HERMES_JWT_PUBLIC_KEY` 加载密钥。
2. 配置 `docker-compose.yml` 注入 `HERMES_JWT_SECRET` 与 `HERMES_AUTH_MODE`（取值：`oauth2` 或 `legacy`），`HERMES_AUTH_MODE=oauth2` 时启用 JWT 验证，`legacy` 时回退至 `X-Hermes-Role`。
3. 编写迁移脚本：将现有 `X-Hermes-Role: admin` 会话一次性转换为 `sub=admin, role=admin, exp=...` 的 JWT，保留旧头以便回滚。
4. 逐步更新内部客户端：新客户端优先携带有效 JWT，缺失时服务端回退至 `X-Hermes-Role`；旧客户端不做强制改动。
5. 设定回滚条件：若在 `HERMES_AUTH_MODE=oauth2` 模式下 5 分钟内 401/403 错误率超过 10%，自动回切环境变量 `HERMES_AUTH_MODE=legacy` 并记录 audit_log 事件。

## 非目标

- 不部署外部 IdP（OIDC、Google、GitHub 登录）。
- 不移除 `X-Hermes-Role` 请求头，保持双栈兼容。
- 不修改 `platform/hermes_platform/rbac.py` 与 `Permission` 枚举。
- 不使用 Kubernetes、Helm、Flyway、Grafana、SonarQube 等组件进行 OAuth2 部署。
- 不将 OAuth2 密钥提交至版本控制。
