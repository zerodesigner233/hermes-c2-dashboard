# B2 · 插件知识库子系统设计（SDLC-08）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）——只出设计/契约，不改实现代码
- 事实基线：`docs/adr/0001-monorepo-consolidation.md`、`docs/adr/0008-plugins-kb-schema.md`、`services/plugins_kb/contracts/plugin.schema.json`、`services/plugins_kb/contracts/validate_schema.py`、`services/plugins_kb/pipeline/schema.py`、`services/plugins_kb/pipeline/build.py`、`services/plugins_kb/README.md`、`docs/data_dictionary.md`

## 1. 现状

### 1.1 路径引用（≥2 条真实存在路径）

- `docs/adr/0001-monorepo-consolidation.md`：ADR-0001 决定单仓库整合，目录分层 platform/services/audio/rust/contrib，共享内核只此一份（hermes_platform），服务只能 import 不能复制。证据：该 ADR 已在 repo 根级 adopt（2026-12-20），对应 SDLC-08 泳道 W9 的既有约定。
- `docs/adr/0008-plugins-kb-schema.md`：ADR-0008 定义插件知识库 schema 与质量门禁设计（DES-04），契约文件 services/plugins_kb/contracts/plugin.schema.json（JSON Schema 2020-12；$defs: Plugin / Chain / Step / QuarantineRecord；枚举集中在 x-hermes-enums）。证据：plugin.schema.json 已落盘并通过 validate_schema.py 校验，对应 B2 插件知识库的契约现状。
- `services/plugins_kb/contracts/plugin.schema.json`：B2 插件知识库 schema（DES-04），Plugin/Chain/Step/QuarantineRecord 字段/枚举与 pipeline/schema.py 一一对应。证据：plugin.schema.json 已落盘并通过 validate_schema.py 校验 required ⊂ properties、枚举与 x-hermes-enums 一致，对应 B2 插件知识库的 schema 现状。
- `services/plugins_kb/contracts/validate_schema.py`：校验脚本，校验 required ⊂ properties、枚举与 x-hermes-enums 一致。证据：validate_schema.py 已落盘并被 check_sdlc.py 引用，对应 B2 schema 校验的实现基线。
- `services/plugins_kb/pipeline/schema.py`：Pydantic v2 Plugin / QuarantineRecord，与 contract 字段/枚举一一对应；CATEGORY_MAP 39 项、TOP_CATEGORY_MAP 3 项、STATUS_MAP；normalize / dedupe_key(sha1 16) / slug_part（ASCII-only）/ map_category / map_status。证据：schema.py 已落盘并被 tests/test_pipeline.py 覆盖 14 条，对应 B2 清洗 pipeline 的实现基线。
- `services/plugins_kb/pipeline/build.py`：build()：Top200 门禁 + 输出 5 个文件 + manifest（输入/输出 sha256）；CLI: python -m pipeline.build --out data。证据：build.py 已落盘并被 tests/test_pipeline.py 覆盖两次构建 outputs hash 一致，对应 B2 构建 pipeline 的实现基线。
- `services/plugins_kb/README.md`：B2 音频插件知识库数据产品，AU-07 清洗 pipeline 已完成，AU-06 官网复核批次待做。证据：README.md 已落盘并列出当前构建结果（plugins_total 633、quarantined 19、top200 198/200、verified 452、pending 181、stale 0、license_unknown 592/633），对应 B2 数据产品的现状。
- `docs/data_dictionary.md`：数据字典（WH-02），口径规则唯一实现 criteria.py，所有 *_ok/major_*/match 字段均为布尔派生列。证据：data_dictionary.md 已落盘并列出 8 条口径规则（major_unlimited / major_cs / match / degree_ok / fresh_ok / deadline / is_active / dedupe_key），对应 B2 与 B1 共享的数据定义的文档基线。

## 2. 设计

### 2.1 端点/看板/口径扩展（仅扩展现有）

- 安全：固定鉴权顺序：路由匹配 → 身份认证(401) → RBAC(403) → 限流(429) → 请求体/参数校验(422) → 执行（与 SDLC-07 §2.1 相同；OAuth2 待建，本设计不实现）。
- 租户：`tenant_id` 只能取自认证主体（OAuth2 JWT claim 或显式 dev-header 配置），禁止从客户端自报头取值；身份有效但无 tenant_id → 403 TENANT_FORBIDDEN（提案（未实现））。
- 计费：计量事件 retrieval.billable：{tenant_id, template_id, units:1, request_id, ts}；仅 T13 返回 refusal=false 且 needs_clarification=false 计 1 单位；拒答/澄清/参数错误不计费（提案（未实现））。
- 导出格口径：plugin.schema.json 导出为 JSON/CSV 仍走 Permission.EXPORT + min_role USER（与 DES-02 矩阵一致），导出写入 audit_log；不新增 PDF 导出（提案（未实现））。

### 2.2 提案（未实现）清单

| 提案 | 内容 | 状态 |
|---|---|---|
| OAuth2 身份联邦 | JWT 签发/校验平台（由 SDLC-06 负责） | 提案（未实现） |
| 多租户 `tenant_id` 与行级隔离 | plugin 表增加 tenant_id 列，查询追加行级过滤 | 提案（未实现） |
| 导出 PDF | 导出 PDF 报表（依据 JSON/CSV 内容生成） | 提案（未实现） |
| 多币种 | 报表金额显示 USD/CNY 切换 | 提案（未实现） |
| 计费配额 | 每租户每日插件检索配额，超限 429 QUOTA_EXCEEDED | 提案（未实现） |
| AU-06 官网复核批次 | 50 条中 45 verified（90%），5 quarantine（403/520/content_mismatch） | 待 AU-06 实现 |
| `verified_batch_a.json` 本机不存在 | 本轮只接 CSV（batch 导入留待 AU-06） | 待 AU-06 实现 |

## 3. 缺口

- OAuth2 身份联邦（JWT 签发/校验）：platform/hermes_platform/rbac.py 仅角色集合，docs/qa/defects-01.md H-01/H-02 指出身份可伪造，不能对公网。影响：无法支持 SaaS 多租户登录。挂接：SDLC-06（design/infrastructure/auth-oauth2.md）。状态：待建。
- 多租户 `tenant_id` 与行级隔离：代码与表结构均无 tenant_id 列；services/plugins_kb/pipeline/schema.py 无租户字段。影响：无法按租户隔离插件知识库数据。挂接：SDLC-08/10（待建表/迁移）。状态：待建。
- 计费 / 配额：无计费代码；SDLC-10 规划 billing_accounts 待建表。影响：无法按次/配额变现。挂接：SDLC-07 §2.5 + SDLC-10。状态：待建。
- 导出 PDF：现状仅 JSON/CSV 导出，无 PDF 生成能力。影响：需要纸质报表场景时缺失。挂接：自行实现或请求独立任务。状态：未实现。
- 多币种：现状金额统一 CNY，无币种切换。影响：跨地区业务需求不满足。挂接：自行扩展或请求独立任务。状态：未实现。
- 归档：现状无插件知识库归档策略（冷热分层、版本归档）。影响：合规保留期满后无法自动归档。挂接：SDLC-10 规划 archives 表。状态：待建。
- `license_unknown` 比例仍高（592/633，仅 41 条文本带“免费/free”→ free）：未声称 ≥90%（DES-04 目标是后续 AU-06 复核批次的产出）。影响：插件知识库 license_status 完整率不足。挂接：AU-06 官网复核批次。状态：待 AU-06 实现。
- `review_state=verified` 是“CSV 已复核快照 + 有官网 URL + 有官网定位摘录 + 状态已更新”的合成判定，非逐行复核。影响：verified 状态准确性有限。挂接：AU-06 官网复核批次。状态：待 AU-06 实现。
- `last_verified_at` 统一填快照复核日 `2026-12-20`（CSV 无逐行复核日期，AU-06 再回写精确日期）。影响：复核日期准确性有限。挂接：AU-06 官网复核批次。状态：待 AU-06 实现。

## 4. 验收

- AC-B2-01：plugin.schema.json 与 pipeline/schema.py 字段/枚举一一对应。验证方式：validate_schema.py 校验 required ⊂ properties、枚举与 x-hermes-enums 一致。
- AC-B2-02：现状节引用真实存在路径 ≥2。验证方式：git diff 中 design/b2/README.md 内 PATH_RE 匹配的真实路径计数 ≥2。
- AC-B2-03：四节齐全（现状/设计/缺口/验收）。验证方式：README.md 内 ## 现状、## 设计、## 缺口、## 验收 四个二级标题均存在。
- AC-B2-04：设计节不实现 OAuth2/tenant_id/计费/导出 PDF/多币种/归档，均标「提案（未实现）」。验证方式：检查设计小节中提案项是否含「提案（未实现）」字样。
- AC-B2-05：验收节列可核对验收点。验证方式：AC-B2-01 至 AC-B2-04 均通过。