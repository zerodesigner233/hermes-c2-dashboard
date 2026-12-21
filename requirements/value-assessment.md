# requirements/value-assessment.md

| 项目 | ⭐ 评级 | 已交付 | 缺口 | 变现依赖 | 证据路径 |
|---|---|---|---|---|---|
| A1 | ⭐⭐⭐⭐⭐ | ✅ 已交付 | ⚠️ Langfuse 非硬依赖 | 💰 结构化查询授权 | docs/01-功能综合对照表.md |
| A2 | ⭐⭐⭐⭐ | ✅ 已交付 | ⚠️ 50 篇上限 | 💰 RAG-lite 授权 | docs/01-功能综合对照表.md |
| B1 | ⭐⭐⭐⭐⭐ | ✅ 已交付 | ⚠️ OAuth2/多租户/计费 | 💰 采集+口径服务 | docs/01-功能综合对照表.md, services/warehouse/hermes_warehouse/criteria.py |
| B2 | ⭐⭐⭐⭐ | ✅ 已交付 | ⚠️ 完整率≥95% 需 AU-07 | 💰 插件导出文件 | services/plugins_kb/README.md, docs/01-功能综合对照表.md |
| C1 | ⭐⭐⭐⭐ | ✅ 已交付 | ⚠️ SQLite 仅本地 | 💰 交易闭环服务 | services/portal/README.md, docs/01-功能综合对照表.md |
| C2 | ⭐⭐⭐ | ✅ 已交付 | ⚠️ 严格 3 页限制 | 💰 看板服务 | services/portal/README.md, docs/01-功能综合对照表.md |
| D1 | ⭐⭐⭐ | ⚠️ 代码隔离 GPLv3 | ⚠️ 上游代码不进主仓 | 💰 维护许可证 | contrib/deepgliss/, docs/06-全生命周期覆盖与缺口.md |
| D2 | ⭐⭐⭐⭐ | ✅ 已交付 | ⚠️ OAuth2/多租户/计费 | 💰 CLI 回归工具 | services/audio_analyzer/README.md, docs/01-功能综合对照表.md |

## 评级口径 / 依据

- **⭐ 5颗**：核心基础设施全实现，单测全绿，合约契约完整，无缺失关键能力
- **⭐ 4颗**：大部分能力已实现，存在非核心缺口（OAuth2/多租户/计费/Langfuse），或上限/产品限制
- **⭐ 3颗**：能力部分实现，主要是工具化/CLI 形态，存在许可/部署/配置缺口
- **评级依据**：
  - docs/00-整合总览.md：8 项目合并/拆分/隔离概览
  - docs/01-功能综合对照表.md：原项目 → hermes 落点映射表
  - docs/06-全生命周期覆盖与缺口.md：各阶段完成状态与缺口列表
  - services/*/README.md：每服务当前实现状态与跑法
  - tests/ 单测结果：criteria 23 条、audio_analyzer 37 条、portal 21+38 条等
- **不计入评分**：Kubernetes/Kafka/Terraform 等明确非目标（mvp-boundary.md）