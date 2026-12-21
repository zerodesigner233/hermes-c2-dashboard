# ADR-0001：hermes 单仓库整合（Monorepo）

- 状态：已采纳（2026-12-20）
- 背景：`D:/xiangmu` 下有 8 份项目计划 + 2 个 Rust 代码库；每个项目计划里都写“嵌入 K0”，照做就是 6 份 config/rbac/audit/metrics 分叉；A1/A2、C1/C2 的差别其实只在检索后端与页面。

## 决策

1. 建单仓库 `D:/xiangmu/hermes`，目录分层：`platform/`（共享内核）、`services/`（6 个服务）、`audio/rust/`（Rust workspace）、`contrib/`（上游贡献证据与文档）。
2. 共享内核只此一份：`hermes_platform`，服务只能 import，不能复制。
3. 对外叙事仍是 4 条线 8 个项目（对应 8 份 case study / 简历条目），只是实现上不再重复。
4. 原 `D:/xiangmu` 目录与旧文件保留不动（原件不删除）。

## 备选方案与否决理由

| 方案 | 否决理由 |
|---|---|
| 8 个独立仓库、各自嵌 K0 | 6 份重复内核必然分叉；跨项目一致性（口径/引用/审计字段）无法保证 |
| 一个 Python 包硬塞所有服务 | 边界不清、依赖打架；Rust workspace 仍需独立 |
| 只做规划不落代码 | 用户要求“开发到 hermes 下”，需要能跑的底座与测试 |

## 后果

- 正面：共享能力有唯一实现与单测（61 条）；新服务启动成本低；任务可分派到 3 个 CLI 在各自 worktree 并行。
- 负面：单仓库初期需要约定“谁改 platform”（只有 Hermes 维护）；CI 需按包路径分片。
