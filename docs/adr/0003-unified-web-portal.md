# ADR-0003：C1 + C2 合并为单一 Web 应用 portal（FastAPI 为主栈，PHP 降为备用）

- 状态：已采纳（2026-12-20）

## 背景

- C1 原计划复用 WSL 里已有的 nginx + php8.4-fpm + MariaDB + Redis 栈（`/root/web`、`/root/dbs`）。
- C2 计划是 FastAPI + Jinja2 + HTMX 的 3 页看板。
- 两者面对同一批用户，都需要登录、RBAC、审计、/healthz、/metrics、备份恢复；分两套栈等于两套运维与两套权限模型。

## 决策

- 合并为 `services/portal`：一个 FastAPI 应用，两个模块 `store/`（C1：商品/订单/支付回调/下载令牌/后台）
  与 `dashboard/`（C2：总览/岗位筛选/口径页），共用 `hermes_platform.rbac / audit / metrics / logging`。
- WSL 的 php8.4 + MariaDB 栈保留：可作为 MariaDB 数据库提供方（`HERMES_DATABASE_URL`）或纯静态托管备用，
  但**不在主链路上做业务逻辑**（不需要 PHP 业务代码）。
- C2 仍严格 3 页，不引入 React/图表库；C1 的支付走沙箱/mock 验签，不接真实通道。

## 后果

- 正面：权限/审计/部署/观测一份；C1 的幂等逻辑与 C2 的只读查询都直接用 `hermes_platform.idempotency` 与 warehouse 数据。
- 负面：若必须用 WooCommerce 现成插件，则需回到 PHP 方案 —— 视为回退路径，不是默认。
