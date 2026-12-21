# design/infrastructure/env-config.md

## 依据

- `docker-compose.yml` – 仅 postgres（5433）与 portal（8000）两个服务，无其他服务编排。
- `.env.example` – 现有 14 个变量（HERMES_ENV、HERMES_SERVICE_NAME、HERMES_DATABASE_URL、HERMES_WAREHOUSE_PATH、HERMES_AUDIT_DB_PATH、HERMES_DEAD_LETTER_DB_PATH、HERMES_RATE_LIMIT_PER_MIN、HERMES_SQL_TIMEOUT_S、HERMES_SQL_MAX_ROWS、HERMES_ROLE_HEADER、HERMES_REQUEST_ID_HEADER、HERMES_LLM_BASE_URL、HERMES_LLM_MODEL、HERMES_LLM_API_KEY）。
- `platform/hermes_platform/config.py` – 共享配置加载。
- `scripts/ci_local.py` – `repo-consistency` 门禁（任务板/brief 一致性）。
- `ops/alerts.yml` – 7 条告警的阈值全部写死在规则文件里，不读环境变量；环境差异只经 `.env` / secret 注入。

## 目标

- 设计 dev / staging / prod 三环境的参数化方案：通过 `.env` 文件或 CI secret 注入，不将 `.env` 入库。
- 定义机密管理策略：密钥（`HERMES_PORTAL_SECRET`、`HERMES_JWT_SECRET`、数据库密码）仅通过环境变量或 secret store 提供。
- 明确 `.env` 文件不入库，仅保留 `.env.example` 作为模板。
- 标注 OAuth2 / 多租户 / 计费 为「待建（SDLC-06 设计）」。

## 迁移步骤

1. 更新 `.env.example`，新增变量：
   - `HERMES_AUTH_MODE`（取值：`oauth2` 或 `legacy`，默认 `legacy`）
   - `HERMES_JWT_SECRET`（JWT 签名密钥，仅 secret store 注入）
   - `HERMES_JWT_PUBLIC_KEY`（JWT 验证公钥，可选）
   - `HERMES_RATE_LIMIT_DEFAULT`（默认限流值，继承 `HERMES_RATE_LIMIT_PER_MIN`）
2. 更新 `docker-compose.yml`，使用 `${VAR:-default}` 形式引用环境变量，避免硬编码；新增 gateway 服务时注入 `HERMES_AUTH_MODE`。
3. 在 CI 中通过 secret 注入 `HERMES_JWT_SECRET`，本地开发使用 `.env`（已 `.gitignore`）。
4. 更新 `platform/hermes_platform/config.py` 以读取 `HERMES_AUTH_MODE`（设计说明，实际修改由后续任务执行）。

## 非目标

- 不将 `.env` 文件提交至版本控制。
- 不部署 Kubernetes Secret、Helm Values、Flyway 等组件。
- 不修改 `platform/hermes_platform/config.py` 的加载逻辑（仅设计说明）。
- 不在仓库中存储任何真实密钥或生产凭据。
