# recruitment-insights-dashboard

[![ci](https://github.com/zerodesigner233/recruitment-insights-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/zerodesigner233/recruitment-insights-dashboard/actions/workflows/ci.yml)

**C2 · 招聘情报雷达看板（portal.dashboard）**

看板 3 页：总览（指标卡 + 内联 SVG 30 天趋势 + 地区 Top8）、岗位筛选（HTMX 局部刷新、绑定参数白名单、分页）、口径说明；CSV 导出按 DES-02 矩阵（user/admin 可导、写 dashboard.export 审计）。

---

- 来源：由 `hermes` 单仓库按项目拆分导出（commit `924da74`，2026-12-21）；共享内核 `platform/hermes_platform`、`requirements/`（SDLC W8 需求）、`design/`（SDLC W9 设计）、`docs/adr/` 已随仓库打包。
- 许可：MIT（根 `LICENSE`）。

## 快速开始

```bash
# 本仓库单测（scripts/run_tests.py，缺省目录自动跳过；Windows 用 D:/python/python.exe，Linux/mac 用 python3）
python scripts/run_tests.py

# 本地起 portal（/dashboard 需登录：viewer/viewer123）
cd services/portal && PYTHONPATH=../../platform:. python -m uvicorn portal.app:app --port 8000
```

## 本仓库要点

C2 与 C1 共驻 `services/portal`（本仓库含完整应用）；C2 重点：`portal/dashboard/{queries,routes}.py`、`templates/dashboard/*`、`docs/adr/0005-data-model.md` / `0006`、`docs/data_dictionary.md`。

## 目录

| 路径 | 说明 |
|---|---|
| `platform/hermes_platform/` | 共享内核（config / errors / rbac / audit / logging / metrics / retry / idempotency） |
| `services/` 或 `audio/` `contrib/` | 本项目代码（见上） |
| `requirements/` | SDLC W8 需求分析：价值评估/优先级/画像/合规矩阵/风险登记册/MVP 边界/需求规格 |
| `design/` | SDLC W9 系统设计：基础设施/各项目子系统/OpenAPI/ER+迁移/可观测性 |
| `docs/adr/` | 架构决策 0001–0009 |
| `docs/00-整合总览.md` `docs/01-功能综合对照表.md` `docs/06-全生命周期覆盖与缺口.md` | 架构、原项目落点映射、生命周期核对 |
| `docs/qa/` `docs/case-studies/` | 质量报告、案例 |

## 与其他项目仓库的关系

hermes 为单仓库（1 共享内核 + 6 服务 + 1 Rust workspace）。为单独展示/部署拆成 8 个仓库：`recruitment-data-copilot`、`recruitment-announcement-qa`、`recruitment-data-platform`、`audio-plugin-knowledge-base`、`digital-goods-storefront`、`recruitment-insights-dashboard`、`deepgliss-audio-toolkit`、`audio-feature-analyzer`。A1/A2 共用 `services/copilot`，C1/C2 共用 `services/portal`，因此对应仓库含同一服务的完整副本；`platform/hermes_platform` 在各仓库是同一份副本，改动以主仓库为准再重新导出（`scripts/split_repos.py`）。
