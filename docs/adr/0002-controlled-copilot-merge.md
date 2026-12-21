# ADR-0002：A1 + A2 合并为单一受控问答服务（copilot）

- 状态：已采纳（2026-12-20）

## 背景

原 A1（结构化招聘数据问答）与 A2（公告原文 RAG-lite）是两份计划、两个服务。
对比后两者的差异只在**检索后端**（SQL 模板 vs FTS 原文片段）；路由、工具契约、参数校验、拒答策略、
引用格式、审计、评测、trace 完全相同。

## 决策

- 一个服务 `services/copilot`，一个入口 `/ask`；A1 的查询与 A2 的检索都实现为同一个 `ToolSpec`
  （预置只读 SQL，命名参数绑定，结果必须带 `row_id` + `source_url`）。
- 共享：`ToolRegistry`、`ReadOnlyExecutor`（禁多语句/注释/DDL/DML，强制 LIMIT，超时中断）、
  `compose_answer`（无证据 → NO_EVIDENCE；有结果无来源 → NO_CITATION）。
- 评测集保留两份文件名（`golden_30.jsonl` / `golden_20.jsonl`），交由同一个 eval runner 执行。

## 后果

- 正面：一份安全边界、一套拒答口径、一套审计字段；A2 的存在感是“FTS 模板 + golden_20”，不是第二个部署。
- 负面：若将来 A2 需要独立扩缩容/独立权限，需要在 api 层加路由分流（当前不需要）。
