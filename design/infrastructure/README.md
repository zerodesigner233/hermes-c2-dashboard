# design/infrastructure/README.md

## 依据

- `platform/hermes_platform/rbac.py` – 角色/权限模型（viewer / user / admin）。
- `docker-compose.yml` – 本地编排仅 postgres（5433）与 portal（8000）两个服务。
- `scripts/ci_local.py` – 8 道门禁：ruff / unit-tests / dbt-build / e2e-playwright / rust-workspace / repo-consistency / contracts / security-audit（`--fast` 跳过 dbt/e2e/rust 三道耗时门禁）。
- `ops/alerts.yml` – 告警规则集。
- `X-Hermes-Role` 请求头 – 当前认证入口。
- `requirements/enterprise-requirements.md` – 明确 OAuth2 / 多租户 / 计费 为「待建」。

## 目标

- 为 design/infrastructure/ 各子模块提供一份统一的目录与元数据概览。
- 明确列出现状缺口：OAuth2、多租户、计费尚未实现，标记为「待建（SDLC-06 设计）」。
- 为后续各文档（auth-oauth2、api-gateway、monitoring-baseline、cicd-pipeline、env-config）建立导航锚点。

## 迁移步骤

1. 本文是 `design/infrastructure/` 的导航与现状/缺口总表：按 `auth-oauth2.md` → `api-gateway.md` → `monitoring-baseline.md` → `cicd-pipeline.md` → `env-config.md` 顺序阅读。
2. 现状/缺口口径以本目录 5 份子文档的「依据」节为准，逐条引用仓库现有文件（`platform/hermes_platform/rbac.py`、`services/*/hermes_*/api/main.py` 的 `_guard`、`docker-compose.yml`、`scripts/ci_local.py`、`ops/alerts.yml`、`requirements/*.md`）。
3. 缺口清单（全部标「待建」）：OAuth2/JWT 统一认证、多租户 `tenant_id`、计费/billing、反向代理入口、Grafana/Prometheus 部署（仅设计不部署）。
4. 下游衔接：本轮只出设计，不改实现代码；W9 其余设计档（SDLC-07/08/09/10/11）与本目录共用同一套现状口径，Phase 3 实现任务从「缺口」节起排。

## 非目标

- 不编写任何服务实现代码、中间件或路由。
- 不部署 Kubernetes、Helm、Flyway、Grafana、SonarQube 等 v1.0 组件。
- 不修改 `platform/hermes_platform/` 共享内核、不改 `services/*` 业务代码。
- 不将 `.env` 文件提交入库，仅作本地开发参考。
