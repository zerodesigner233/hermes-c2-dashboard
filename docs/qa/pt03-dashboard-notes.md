# PT-03 看板 3 页实现说明（与 brief 的一处口径冲突已按契约裁定）

- 交付：`portal/dashboard/queries.py`、`portal/dashboard/routes.py`、`templates/dashboard/{overview,jobs,_jobs_table,criteria}.html`、`portal/static/htmx.min.js`（vendored 1.9.12，离线可用）、`portal/tests/test_dashboard.py`（21 条）
- 数据源：`queries.build_demo_mart_db()`（sqlite 内存库：32 条在报岗位 r01–r08 + d09–d32、30 天 `mart_jobs_daily`）——**查询 SQL 只用 `?` 绑定参数，可原样跑在 DuckDB 连接上**（生产把 `create_app(dashboard_conn=<duckdb conn>)` 传入即可；无 DuckDB 专有语法）。

## 页面

| 路径 | 内容 | 要点 |
|---|---|---|
| `/dashboard` | 6 张指标卡（在报/计算机可报/近7天新增/7天内截止/应届/本科）+ 近 30 天趋势**内联 SVG**（两条 polyline，无图表库）+ 地区 Top8 表 + data_as_of | 指标全部由 SQL 现算 |
| `/dashboard/jobs` | 筛选表单（地区/应届/学历/专业/每页）+ 表格 + 分页；`hx-get="/dashboard/jobs" hx-target="#jobs-table" hx-push-url="true"` 局部刷新 | 带 `HX-Request: true` 时只返回 `_jobs_table.html` 片段；非法参数 422 `INVALID_PARAM`；注入串按字面量（0 行） |
| `/dashboard/criteria` | 5 张口径卡（专业不限 / 计算机类不限 / 应届 / 本科 / 截止） | 文案与 `criteria.py`、data_dictionary 一致 |
| `/dashboard/export.csv` | 按当前筛选导出 CSV（`export_jobs_csv`，上限 5000 行）+ 审计 `dashboard.export`（actor/角色/filters/row_count） | 见下 |

## 导出权限：brief 与权限矩阵冲突的裁定

- PT-03 brief：「user 点导出 403（导出仅 admin）」；
- **DES-02 权威契约**（`services/portal/contracts/permission_matrix.json` + `hermes_platform/rbac.py`）：`export` 权限 ∈ {`user`, `admin`}，`viewer` 没有；矩阵逐格为 anonymous 401 / viewer 403 / user 200 / admin 200，且 TST-02 按矩阵逐格断言；
- 裁定：**按矩阵执行**（user 可导出、viewer 403、导出写审计 `dashboard.export`），沿用 PT-01 已通过的单测；brief 该句视为过时描述，不改 RBAC（修改会破坏 TST-02 与 `permission_matrix.json` 校验）。
- 页面按钮也只对 `role in ('user','admin')` 渲染。

## 验收对照

| 验收项 | 证据 |
|---|---|
| 3 页可用 demo 数据渲染 | `test_dashboard.py::DashboardPagesTest`（overview 含 `>32<`/svg/polyline/地区；jobs 含表格/共 32 条/分页；criteria 含 5 组关键词） |
| 导出 RBAC + 审计 | `test_export_rbac_and_audit`：401/403（viewer 且不写审计）/user 200（CSV 只含江西行，审计 1 条 actor=user、row_count、filters.region=江西）/admin 200；`test_export_invalid_filter_422_and_no_audit` |
| 筛选参数绑定；P95<2s | `test_injection_is_literal`（`湖南' OR 1=1 --` → 0 行、表仍 32 行）；`test_p95_under_2s`（20 次请求 p95 < 2000ms，实测 ~几 ms） |
| 不引 React/图表库 | 无前端依赖；趋势用内联 `<svg><polyline>`；HTMX 用本地 `portal/static/htmx.min.js`（48KB，已 vendored） |
| HTMX 局部刷新 | `test_htmx_partial_refresh`：带 `hx-request: true` 返回含 `<table` 不含 `<header>` 的片段 |
