# SDLC-03 · 合规需求矩阵（8 项目 × 合规项）

- 任务：`SDLC-03`　泳道：文档与证据（docs）　日期：2026-12-21　负责人：OpenCode CLI（只有免费模型、本机无可用 shell）
- 范围：8 个项目 `A1 / A2 / B1 / B2 / C1 / C2 / D1 / D2`，覆盖 **PIPL（个保法 / 个人信息保护法）**、**数据安全法**、**GDPR 参照**、**ISO 27001 控制项参照**、**支付与交易合规（沙箱边界）**、**开源许可（GPLv3 隔离）**、**审计留痕** 六个主题。
- 证据口径：本文件只做静态核对，所有「现行状态」均引用仓库内真实存在的文档 / 源码 / 契约路径；未执行过的命令、未落盘的证据一律写 **TODO / 无**，不编数字。
- 本轮限制（如实记录）：本机 OpenCode 的 bash / grep 工具不可用（报 `Unable to execute command` / `Unable to grep`），因此未能亲自执行验证命令；验证由 Hermes 复跑，命令与预期输出见文末「自测」。

## 口径与图例

- **现状三档**（不得混淆）：
  - `已实现`：仓库内有源码/契约/测试或已落盘记录支撑该合规要求；
  - `部分`：只覆盖该要求的一部分，或有已知缺陷/残余风险；
  - `无`：仓库内没有对应实现，必须给出动作并保持为缺口。
- **责任层**：`平台`（`platform/hermes_platform/` 唯一实现）｜`应用`（对应 `services/*`）｜`安全`｜`法务`｜`架构`。
- **硬缺口红线（必须显式标为未实现，不得写成已实现）**：OAuth2/OIDC 登录、多租户（tenant_id）、billing/计量计费、真实支付渠道接入、数据主体访问/删除请求流程、根 LICENSE 与依赖许可扫描。
- **合规项来源**：PIPL（个人信息保护法）、数据安全法、GDPR（参照）、ISO/IEC 27001 Annex A 控制项（参照）、开源许可（GPLv3）、支付沙箱边界、审计留痕。

## 合规需求矩阵

| 项目 | 合规项 | 要求要点 | 现行状态（仓库证据） | 差距/动作 | 责任层 |
|---|---|---|---|---|---|
| A1 | PIPL（个保法 / 个人信息保护法） | 最小化处理；不将个人信息/未公开数据外发给第三方模型 | 部分：默认 provider 为本地模板，OpenAI 兼容仅可选（`services/copilot/README.md`）；受控 13 个 `ToolSpec` 参数白名单（`services/copilot/hermes_copilot/tools.py`、`services/copilot/hermes_copilot/executor.py`） | 无字段级 PII 清单、无外部 provider 开关与告知同意；补 provider 白名单/脱敏开关并默认关闭外发 | 应用/法务 |
| A1 | 审计留痕 | 每次问答、拒答、澄清、错误可追溯（actor/role/request_id） | 已实现：中间件每请求写 `api.request`，`/ask` 另写 `ask.answered/ask.refused/ask.clarified/ask.error`（`services/copilot/README.md`、`services/copilot/hermes_copilot/api/main.py`） | H-01 可伪造 `X-Hermes-Role` 导致审计 actor/role 不可信、M-01 审计库默认 `:memory:` 重启即丢（`docs/qa/defects-01.md`、`docs/reviews/review-01.md`）；按 P0 修鉴权与持久化 | 平台/安全 |
| A1 | 开源许可 | 声明依赖许可、根 LICENSE、无一键复制许可不明代码 | 无：仓库无 Python 锁文件与依赖许可扫描记录，根 LICENSE 缺失（`docs/release-checklist.md` §5.2/§5.3；`docs/qa/security-baseline-01.md` 记 LICENSE WARN） | 执行 `pip-licenses`、`pip-audit` 并落 `docs/qa/deps-license-01.md`；由 Hermes/法务确定根许可 | 法务/平台 |
| A1 | ISO 27001 参照（安全开发 A.14 / 受控查询） | 输入校验、只读 SQL、禁多语句/注释/DDL、超时与行数上限 | 部分：`check_select_only` + 命名绑定 + 强制 LIMIT + sqlite 超时中断（`services/copilot/hermes_copilot/executor.py`；`docs/adr/0007-copilot-contract.md`） | 无 ISO 27001 控制项到代码的映射表；鉴权残余 H-01/H-02 未修（`docs/reviews/review-01.md`）；补控制项映射与残余风险关闭 | 平台/安全 |
| A2 | PIPL（公告原文语料） | 公告原文可公开、来源可标注；不整篇外泄到第三方 | 部分：FTS5 分块 + CJK 按字检索（`services/copilot/hermes_copilot/tools_fts.py`）；作答必须 `row_id` + `source_url` 否则 `NO_CITATION`（`services/copilot/hermes_copilot/composer.py`） | 原文语料无来源许可/保留期字段（仅 URL 引用）；补来源许可与保留期元数据，超期下架 | 应用 |
| A2 | GDPR 参照（删除/更正/最小化） | 数据主体或来源方可要求删除/更正语料与索引 | 无：无按 `source_url`/来源删除或更正索引的接口，仅有 `rebuild_index` 全量重建（`services/copilot/hermes_copilot/tools_fts.py`） | 增加按来源删除 + 幂等重建索引的运维路径并写审计；记录清理窗口 | 应用/平台 |
| B1 | PIPL（采集边界） | 只采公开招聘公告；不绕反爬；不采集个人简历/联系方式 | 部分：适配器域名级限速 + UA + retry，不做反爬绕过；空值不猜（`services/ingest/README.md`、`services/ingest/hermes_ingest/xls_parser.py`） | 无 robots/ToS 合规记录、无字段级 PII 过滤；补采集合规清单 + 原文快照保留期与 PII 字段拦截 | 应用/法务 |
| B1 | 数据安全法（分类分级与留存） | 数据分类分级、重要数据识别、留存与销毁策略 | 部分：口径唯一实现 `criteria.py` 并有 dbt 交叉断言（`services/warehouse/hermes_warehouse/criteria.py`、`services/warehouse/README.md`）；采集幂等 upsert + 死信（`services/ingest/README.md`） | 无数据分级标签、重要数据清单、留存/销毁周期；在 `docs/data_dictionary.md` 增补分级与保留期列并接清理任务 | 平台/应用 |
| B1 | 审计留痕（采集与重放） | 采集失败、死信重放、索引重建可追溯且需高权限 | 部分：ingest API 中间件写 `api.request`，重放写 `ops.replay`、重建索引写 `ops.reindex`（`services/ingest/hermes_ingest/api/main.py`）；`/ops/replay` 需 `ops:replay`（`docs/adr/0006-store-state-machine.md` §6） | 采集批处理本身无逐批次来源/耗时审计；补批次审计与来源留存记录 | 应用 |
| B2 | PIPL（插件知识库无个人字段） | 知识卡仅含厂商/产品等非个人信息，证据摘录不整篇复制 | 已实现（设计边界）：`Plugin` schema 无个人字段、`additionalProperties=false`、`evidence_note` 上限 200 字（`services/plugins_kb/contracts/plugin.schema.json`、`services/plugins_kb/README.md`） | 无自动 PII/禁用字段扫描；在质量门禁加字段黑名单检查并落测试 | 应用 |
| B2 | 开源许可（第三方元数据再分发） | 插件名称/厂商/官网摘录的再分发许可与数据来源条款 | 部分：manifest 记录输入/输出 sha256 与 `dataset_version`（`services/plugins_kb/data/manifest.json`）；但 `license_unknown` 592/633（`services/plugins_kb/README.md`） | 数据来源再分发条款未记录、许可字段大面积未知；在 AU-06 复核批次补 license 与来源条款，未确认前不对外分发 | 法务/应用 |
| B2 | 数据安全法（数据质量与可追溯） | 输入可溯源、坏数据隔离、重复构建结果一致 | 部分：Schema 校验门禁 + quarantine + 去重合并，两次构建 outputs hash 一致，`top200_completeness=0.99`（`services/plugins_kb/README.md`、`services/plugins_kb/data/manifest.json`） | 无数据分级与来源许可字段；随 B2 许可补齐一并落到 manifest | 应用 |
| C1 | 支付与交易合规（沙箱边界） | 回调验签先于解析、幂等防重放、沙箱不得用于生产收款 | 部分：回调 HMAC-SHA256 验签 ±300s、四层幂等、令牌明文不落库（`services/portal/portal/store/payments.py`、`services/portal/portal/store/downloads.py`；`docs/adr/0006-store-state-machine.md` §5） | 真实支付渠道未接入；`mock-pay` 自助确认在 prod 未关闭（M-05）、默认 `dev_pay_secret` 未 fail-fast（H-02，`docs/qa/defects-01.md`）；上线前必须关闭沙箱并强制配置密钥 | 应用/平台 |
| C1 | PIPL（订单与账号个人信息） | 账号凭证与订单信息最小化、加密存储、备份防泄露 | 部分：密码 PBKDF2-HMAC-SHA256、会话 HMAC 签名 + HttpOnly（`services/portal/portal/auth.py`）；下载令牌只存 sha256（`services/portal/portal/store/downloads.py`）；备份含订单/审计需防泄露（`docs/runbook.md` §0.1） | 无隐私告知/同意记录与删除权流程；回调 payload 整包落库（M-06/L-07，`docs/reviews/review-01.md`）；补字段白名单与主体请求流程 | 应用/法务 |
| C1 | 审计留痕（交易全链路） | 下单/支付/发货/退款/下载全动作可追溯 | 已实现：`audit_log` 只追加并记 before/after/request_id（`platform/hermes_platform/audit.py`）；动作名 `order.created / payment.received / payment.applied / fulfill.done / token.issued / token.revoked / download.served` 等（`docs/adr/0006-store-state-machine.md` §7） | 审计与业务写入非同一事务（M-07）、审计库默认 `:memory:`（M-01，`docs/qa/defects-01.md`）；改为同事务写或 outbox + 强制落盘 | 平台 |
| C1 | GDPR 参照（退款/撤销与最小可见） | 退款后停止交付并撤销凭证；订单仅本人或 admin 可见 | 部分：订单 `REFUNDED` 自动撤销全部下载令牌（`services/portal/portal/store/downloads.py`）；`get_order_for` 非本人且非 admin → 403（`services/portal/portal/store/payments.py`） | 无数据主体访问/删除/可携带导出流程，无订单数据保留期；补主体请求接口与保留期策略 | 应用/法务 |
| C2 | GDPR 参照（导出权限与访问控制） | 导出与看板访问按最小权限并留痕 | 已实现：`export` 权限仅 user/admin、viewer 403、匿名 401，导出写审计 `dashboard.export`（`services/portal/README.md`、`docs/adr/0006-store-state-machine.md` §6） | 无数据主体访问/删除请求入口（当前看板为聚合数据）；补入口或书面说明豁免范围 | 应用/安全 |
| C2 | 审计留痕（看板与登录） | 看板查询、登录、导出均有请求审计与指标 | 部分：请求中间件写审计与 hermes 指标，登录写 `auth.login`（`services/portal/README.md`、`docs/qa/pt03-dashboard-notes.md`） | 会话无服务端撤销（L-06）、指标 path 高基数（L-09，`docs/reviews/review-01.md`）；补 jti 撤销与路径归一化 | 应用/平台 |
| D1 | 开源许可（GPLv3 隔离） | 上游 GPLv3 代码不得混入主仓库；fork 保留 LICENSE | 部分：`contrib/deepgliss/README.md` 明确上游 GPLv3、本目录只放证据文档、代码在公开 fork 仓库并保留 GPLv3 与 LICENSE、不分发二进制补丁；`docs/00-整合总览.md` 第 7 刀隔离 | 无自动化门禁校验 `contrib/` 只允许文档（防止 GPLv3 源码误入）；在 `scripts/ci_local.py` 增加路径/扩展名检查 | 平台/法务 |
| D1 | 审计留痕（上游贡献过程证据） | 复现、修复时间线、基准与宿主矩阵可追溯 | 部分：目录现状仅 `README.md` 与 `research.md`，复现/基准/宿主矩阵取证文件仍是规划（`contrib/deepgliss/README.md`） | AU-05 待调研，`repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md` 未生成；按 README 清单补齐并链接证据 | 应用 |
| D1 | ISO 27001 参照（供应链 A.15 / 上游协作） | 外部上游协作流程、贡献者许可与产物边界可审计 | 无：仅 README 记录 fork/PR 模式与红线，无 DCO/CLA、上游 ToS/协作合规清单（`contrib/deepgliss/README.md`、`docs/00-整合总览.md`） | 补上游协作合规清单（许可确认、PR 规范、禁止二进制分发）并入发布检查单 | 法务/安全 |
| D2 | PIPL（音频本地处理） | 音频可能含个人声音；默认本地处理、不对外传输 | 部分：本地调用 ffmpeg/ffprobe，报告 `input.path` 只记文件名（`services/audio_analyzer/README.md`）；Web 控制台只读 `samples_dir`、无上传接口（`services/audio_analyzer/hermes_audio_analyzer/web/app.py`） | 控制台无鉴权、无访问日志，样本目录保留期未定义；部署时限定本机绑定并补清理策略 | 应用/平台 |
| D2 | ISO 27001 参照（资产与可复现 A.8/A.12） | 输入/产物可追溯、结果可复现、日志不泄路径 | 部分：`stable_hash` 排除 `analyzed_at`、同输入两次结果一致（`services/audio_analyzer/README.md`）；37 条单测与 10 样本回归记录（`docs/qa/d2-audio-regression.md`） | 无资产清单/访问日志/日志留存映射；补 ISO 控制项映射与运行日志保留 | 平台/安全 |
| 全仓/平台 | OAuth2 / 多租户 / billing（企业级缺口） | 企业身份联邦、租户隔离、计费计量 | 无：`platform/hermes_platform/` 仅 `config/errors/rbac/audit/logging/metrics/retry/idempotency` 8 个模块；无 OAuth2/OIDC、无 `tenant_id`/租户隔离、无 billing；dev 用 `X-Hermes-Role` 头模拟角色（`platform/hermes_platform/rbac.py`、`docs/00-整合总览.md`、`.env.example`） | **明确列为缺口，不得写成已实现**；按企业计划 M1/M3 新建 auth(oauth2/oidc)、tenant、billing 模块与契约并补负向测试 | 架构/平台 |
| 全仓/平台 | ISO 27001 参照（访问控制 A.9） | 最小权限、生产密钥/账号 fail-fast、不可伪造身份 | 部分：`rbac.py` 定义 viewer/user/admin 与 6 个权限（`platform/hermes_platform/rbac.py`）；TST-02 140 条负向含 124 格 RBAC 矩阵与重放（`docs/06-全生命周期覆盖与缺口.md`、`tests/acceptance/security/`） | H-01 伪造角色头、H-02 默认账号/密钥/非 Secure cookie 未修（`docs/qa/defects-01.md`）；补生产 fail-fast 与 ISO 控制项映射表 | 平台/安全 |
| 全仓/平台 | 数据安全法（审计留存与防篡改） | 审计日志持久化、不可篡改、留存期可审计 | 部分：`audit_log` 只追加 + 按 action/resource 索引、含 before/after/request_id/meta（`platform/hermes_platform/audit.py`） | 默认 `HERMES_AUDIT_DB_PATH` 为 `:memory:`（`platform/hermes_platform/config.py`），M-01 重启即丢；无留存期/归档/哈希链防篡改；强制落盘并补归档与完整性校验 | 平台/安全 |
| 全仓/平台 | GDPR 参照（第三方处理者与出境） | 委托处理协议（DPA）、子处理者清单、数据出境评估 | 无：无第三方处理者清单、DPA 或出境评估记录；copilot 默认本地模板不接外部 LLM（`services/copilot/README.md`） | 启用任何外部 LLM/云服务前必须完成 DPA、子处理者清单与出境评估并落文档 | 法务/平台 |
| 全仓/平台 | 开源许可（根 LICENSE 与依赖扫描） | 项目明确许可、依赖漏洞/许可兼容性有扫描结论 | 无：仓库根无 LICENSE；`pip-audit` / `cargo-audit` / `pip-licenses` / `cargo-license` 均未执行（`docs/release-checklist.md` §5.2/§5.3、`docs/qa/security-baseline-01.md`） | 由 Hermes/法务确定项目许可；补扫描并把结果落 `docs/qa/deps-license-01.md`；在完成前结论只能写 TODO | 法务/平台 |

## 缺口汇总（必须保持为“未实现”）

- **OAuth2 / OIDC**：无。当前仅 dev 请求头角色模拟（`platform/hermes_platform/rbac.py`、`.env.example`）；生产鉴权缺口记 H-01/H-02（`docs/qa/defects-01.md`）。
- **多租户**：无。数据模型无 `tenant_id`（`services/portal/portal/store/models.py` 仅 users/products/orders/payment_events/download_tokens）。
- **billing / 计量计费**：无。`services/portal/portal/store/payments.py` 只有订单与沙箱回调，无计费/发票/用量模型。
- **真实支付渠道**：无。`docs/adr/0006-store-state-machine.md` §5 定义为沙箱 mock 协议；`mock-pay` 确认路由在 prod 未关闭（M-05）。
- **数据主体访问/删除流程**：无。仅订单退款撤销下载令牌（`services/portal/portal/store/downloads.py`），无主体请求入口与保留期。
- **根 LICENSE / 依赖许可与漏洞扫描**：无。`docs/release-checklist.md` §5.2/§5.3 明确 TODO，不得写“已合规”。

## 未完成 / TODO

- 依赖许可与漏洞扫描（`pip-licenses` / `pip-audit` / `cargo-license` / `cargo-audit`）未执行 → `docs/qa/deps-license-01.md` 未创建。
- ISO 27001 Annex A 控制项到本仓库模块/测试的正式映射表未建立（本文件只做参照级对齐）。
- 数据分类分级标签与保留/销毁策略未落 `docs/data_dictionary.md`。
- 数据主体请求（访问/删除/导出）流程、DPA/子处理者清单与出境评估均未落盘。
- D1 证据文件（`repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md`）未生成（AU-05 待调研）。
- 本机无可用 shell，未能在 worktree 内亲自执行 `check_sdlc.py`；由 Hermes 复跑。

## 自测（正例 + 反例/非法输入）

> 说明：本机 OpenCode 的 bash 工具不可用（`Unable to execute command`），以下命令未能在本机实际执行，**不伪造输出**；已用只读工具逐项核对本文档存在、表头列名、28 条数据行、8 个项目代码与六个主题关键词。验证由 Hermes 在 worktree 内复跑。

- **正例（验证命令）**：

```bash
D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-03
```

  预期：全部 `PASS`，末行 `SUMMARY wave=W8 root=... tasks=1 checks=N pass=N fail=0`，退出码 0。逐项对应：
  - `requirements/compliance-checklist.md 存在`；
  - 含列/主题「合规项 / 现行状态 / 差距 / 责任」；
  - `数据行 ≥16（实际 28）`；
  - `8 个项目代码全部出现`（A1/A2/B1/B2/C1/C2/D1/D2 均在矩阵行）；
  - 覆盖主题：PIPL/个保法/个人信息保护法、GDPR、ISO、GPLv3/开源许可、支付/交易、审计；
  - `≥8 行带仓库证据/动作路径（实际 28）`。

- **反例 / 非法输入用例（供 Hermes 复跑，任选其一即可复现 FAIL / 退出码 1）**：
  1. **空数据（反例）**：仅保留表头行、删除全部数据行 → `check_sdlc.py` 报 `FAIL [SDLC-03] 数据行 ≥16（实际 0）`，退出码 1。
  2. **缺项目代码（反例）**：删除所有含 `D1` 的行 → 报 `FAIL [SDLC-03] 8 个项目代码全部出现`。
  3. **非法参数（反例）**：`D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-99` → 打印 `unknown task(s) for W8: ['SDLC-99']`，退出码 2。
  4. **口径非法（越权/合规口径）**：若把“OAuth2 / 多租户 / billing”写成“已实现”，则违反本文件「硬缺口红线」，评审直接驳回（不是代码断言，属人工复核项）。
