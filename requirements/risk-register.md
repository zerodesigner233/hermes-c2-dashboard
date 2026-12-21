# 风险登记册（risk-register）

- 生成日期：2026-12-21
- 适用范围：hermes 仓库 W8 需求分析阶段（SDLC-04）
- 口径：风险来自仓库实况（docs/qa/defects-01.md、docs/06-全生命周期覆盖与缺口.md、docs/qa/coding-cli-dispatch-runs.md、docs/reviews/review-01.md、docs/runbook.md 等），未实现能力标「待建」，不编造数字。

## 1. 风险分级与字段说明

- **概率**：高 / 中 / 低（基于仓库实况与派活记录）。
- **影响**：高 / 中 / 低（对交付、安全、合规、商业的影响）。
- **等级**：高（P0，上线前必须关）/ 中（P1）/ 低（P2）。
- **缓解**：落到具体任务 / 流程 / 复核人。
- **触发信号**：可观测的触发条件或证据。
- **处理层**：Hermes / opencode / freebuff / 设计决策。

## 2. 风险清单

| ID | 类别 | 描述 | 涉及项目 | 概率 | 影响 | 等级 | 缓解措施 | 触发信号 | 处理层 | 当前状态 | 证据 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R-01 | 技术 | opencode 在 Windows 下无可用 shell，verify 不能由 worker 自跑，需 Hermes 复跑 | A1, A2, B1 | 高 | 中 | 中 | opencode 只接纯写文件任务；verify 由 Hermes 复跑并贴真实输出 | 日志中 `echo hi failed` / ST-01 0 产出 | Hermes | 已知，流程已固化 | docs/qa/coding-cli-dispatch-runs.md |
| R-02 | 进度 | freebuff 单会话串行，无法并行两任务，排队等待 | A1, A2, B1, B2, C1, C2, D1, D2 | 高 | 中 | 中 | 任务串行排队；用 watcher 通知回执落盘 | 第二会话提示 "paid session in use elsewhere" | Hermes | 已知，流程已固化 | docs/qa/coding-cli-dispatch-runs.md |
| R-03 | 进度 | agy 免费配额耗尽（429，约 128h 重置），阻塞 D 线与 C 线任务 | D1, D2, C1 | 中 | 中 | 中 | 改派 freebuff / opencode / Hermes；错峰派活 | `RESOURCE_EXHAUSTED (code 429)` | Hermes | 已知，已改派 | docs/qa/coding-cli-dispatch-runs.md |
| R-04 | 安全 | Copilot 仅凭可伪造 `X-Hermes-Role` 头鉴权，任意调用方可自封 admin | A1, A2, C1, C2 | 高 | 高 | 高 | 生产校验会话/网关可信身份；头仅 dev 可模拟；上线前 P0 修复 | 无头 POST /eval/run → 401；带 admin 头 → 200 | 设计决策, Hermes | 未修（P0） | docs/qa/defects-01.md |
| R-05 | 安全 | `IdempotencyStore.run_once` 先查后执行、锁提前释放，并发双执行 + TypeError | C1, B1 | 中 | 高 | 高 | DB 原子 claim；fn 执行计数断言 | 两线程 barrier → fn 执行 2 次 | Hermes | 未修（P0） | docs/qa/defects-01.md |
| R-06 | 安全 | 生产默认账号/密钥/非 Secure cookie 未 fail-fast（H-02） | C1 | 中 | 高 | 高 | 启动时校验密钥与 cookie Secure 标志 | 静态审查 + 部署演练 | Hermes | 未修（P0） | docs/qa/defects-01.md |
| R-07 | 安全 | 回调事务外读订单 + UPDATE 无状态条件，并发可覆盖终态（H-04） | C1 | 中 | 高 | 高 | 回调内事务内读写 + 状态条件 UPDATE | CP-06 审查 | Hermes | 未修（P0） | docs/reviews/review-01.md |
| R-08 | 安全 | 无 HTTPS 反代，仓库无 Caddyfile | C1, C2 | 中 | 高 | 中 | DEP-01 后补 Caddyfile；WSL compose 演练 | docs/qa/defects-01.md §5 | Hermes | 待建（TODO） | docs/qa/defects-01.md |
| R-09 | 技术 | portal 业务库仍 SQLite，postgres 仅基础设施 | C1, C2 | 中 | 中 | 中 | M4 迁移脚本；先 SQLite 本地可跑 | DEP-01 演练记录 | 设计决策 | 待建（TODO） | docs/06-全生命周期覆盖与缺口.md |
| R-10 | 合规 | OAuth2 / 多租户 (tenant_id) / 计费 未实现 | A1, A2, B1, B2, C1, C2, D1, D2 | 高 | 高 | 高 | 标「待建」并挂 SDLC-05/06 任务；M4 SaaS 化 | docs/00/01/06 一致口径 | 设计决策 | 待建（TODO） | docs/06-全生命周期覆盖与缺口.md |
| R-11 | 合规 | SDLC v1.0 宏观范围与 ADR 非目标冲突（K8s/Kafka/Terraform 等） | A1, A2, B1, B2, C1, C2, D1, D2 | 中 | 中 | 中 | mvp-boundary.md 非目标节；本地等价物（compose/ci_local/ruff） | SDLC-05 验收 | Hermes | 已澄清 | docs/00-整合总览.md |
| R-12 | 技术 | 残余缺陷 21 条未修（CP-06 审查 + ST-02 复现） | A1, A2, C1, C2 | 高 | 高 | 高 | 按 P0→P2 修复顺序；上线前 gate | docs/qa/defects-01.md 清单 | Hermes, opencode | 未修（待排期） | docs/qa/defects-01.md |
| R-13 | 合规 | PIPL/GDPR 数据最小化与审计留痕缺口 | A1, A2, B1, C1 | 中 | 高 | 高 | compliance-checklist.md；审计表 + 事务原子性 | SEC-01 基线 0 高危 | Hermes | 部分已覆盖 | docs/qa/security-baseline-01.md |
| R-14 | 技术 | 口径单点 `criteria.py` 变更风险（专业不限/应届/学历） | A1, A2, B1 | 低 | 高 | 中 | WH-02 45 条口径回归；criteria 语义不改 | criteria 修改 PR | Hermes | 已有回归 | services/warehouse/hermes_warehouse/criteria.py |
| R-15 | 商业 | B2 插件知识库官网链接失效 / 版权与 GPLv3 隔离 | B2, D1 | 中 | 中 | 中 | AU-05 verify_queue；contrib/deepgliss 隔离 | fetch_failed 3 条（403/404） | Hermes | 部分已覆盖 | docs/qa/coding-cli-dispatch-runs.md |
| R-16 | 技术 | 音频回归基线漂移（10 样本 schema/stable_hash） | D2 | 低 | 中 | 低 | regression/run_regression.py；stable_hash 校验 | hash 不一致 | Hermes | 已有自检 | docs/06-全生命周期覆盖与缺口.md |
| R-17 | 进度 | ST-02 执行人为 Hermes 非第三方，独立性缺口 | A1, A2, B1, B2, C1, C2, D1, D2 | 低 | 中 | 低 | 文档 §5 如实标注；后续第三方复核 | docs/06 §5 | Hermes | 已标注 | docs/06-全生命周期覆盖与缺口.md |

## 3. 类别覆盖核对

- 技术：R-01, R-09, R-12, R-14, R-16
- 进度：R-02, R-03, R-17
- 合规：R-10, R-11, R-13
- 安全：R-04, R-05, R-06, R-07, R-08
- 商业：R-15

## 4. 未完成项 / 待决策

- OAuth2/多租户/计费落地时间与 M4 排期需 Hermes 决策（R-10）。
- 第三方独立复核资源（R-17）需后续安排，当前由 Hermes 自评。
- MariaDB 备份模式未演练（docs/qa/defects-01.md §5），PT-06 待补。
