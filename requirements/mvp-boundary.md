# MVP 边界确认（SDLC-05）

- 文档版本：v1.0（W8 / S1，2026-12-21）
- 泳道：文档与证据（docs）
- 输入依据：`docs/00-整合总览.md`、`docs/01-功能综合对照表.md`、`docs/02-路线图与验收.md`、`docs/03-任务板.md`、`docs/06-全生命周期覆盖与缺口.md`、`docs/traceability.md`、`tasks/tasks.json`、`sdlc_enterprise_plan.md`
- 配套文档：`requirements/enterprise-requirements.md`（功能需求 / 非功能需求 / 验收口径）
- 事实基线：仓库 W0–W7 已交付 **45 个任务（45/45 done）**（`docs/06-全生命周期覆盖与缺口.md`、`docs/traceability.md`、`tasks/tasks.json`）；W8 需求分析 5 项 + W9 系统设计 6 项为 **本轮文档/设计波次**（`docs/03-任务板.md` 的 W8/W9 波次，不计入已交付 45；逐项状态以任务板为准）。

> 口径说明：本文的「在」= 属于该阶段边界内（已交付或有明确任务/证据）；「不在」= 明确排除、非目标或推迟到后续里程碑。任何数字均引用仓库已有报告/任务板，不新造模块，不把设计中的能力写成已实现。

## 1. 五段式边界总览

切分顺序：**已交付（45 任务）→ 本波 W8/W9 → M2 核心链路 → M3 安全合规 → M4 SaaS 化**。

| 阶段 | 定位 | 在边界内（In） | 不在边界内（Out） | 依据 / 证据 |
|---|---|---|---|---|
| **已交付（45 任务）** | W0–W7 的单仓库本地 MVP：1 个共享内核 + 6 个 Python 服务 + 1 个 Rust workspace + 调研证据 | `platform/hermes_platform` 共享内核；`services/{ingest,warehouse,copilot,portal,plugins_kb,audio_analyzer}`；`audio/rust`；`contrib/deepgliss`；离线可跑的测试、E2E、CI、部署/回滚、告警、备份恢复、发布文档 | OAuth2 身份联邦、`tenant_id` 多租户、计费/billing、真实支付网关、多币种、GraphQL、向量库、K8s/Helm 等（见 §4 非目标与 §5 本地等价物） | `docs/06-全生命周期覆盖与缺口.md`（45/45）；`docs/traceability.md`（45 个任务逐条证据）；`docs/03-任务板.md`（W0–W7）；`docs/reports/00-index.md`（8 项目实测摘要） |
| **本波 W8/W9** | SDLC v1.0 阶段一需求分析 + 阶段二系统设计，**只产文档/设计/契约** | W8：SDLC-01 价值评估与优先级、SDLC-02 用户画像、SDLC-03 合规矩阵、SDLC-04 风险登记册、SDLC-05 本文件 + 企业级需求规格（落 `requirements/`）；W9：SDLC-06 基础设施设计、SDLC-07 A1/A2/D1/D2 设计、SDLC-08 B1/B2/C1/C2 设计、SDLC-09 OpenAPI 汇总（仅现有端点）、SDLC-10 ER + 纯 SQL 迁移、SDLC-11 可观测性设计（落 `design/`） | 不改任何业务实现代码；不新增与现有 6 服务无关的模块；不把设计档里标「提案（未实现）」「待建」的能力计为已交付；不新建独立基础设施项目 | `docs/03-任务板.md`（W8/W9 共 11 个任务、状态 todo）；`tasks/briefs/SDLC-06.md`、`tasks/briefs/SDLC-07.md`、`tasks/briefs/SDLC-08.md`、`tasks/briefs/SDLC-09.md`、`tasks/briefs/SDLC-10.md`、`tasks/briefs/SDLC-11.md`；`docs/02-路线图与验收.md` |
| **M2 核心链路** | SDLC v1.0 的 M2「B1 数据治理 + C1 交易闭环」在**既有已交付实现上补企业级缺口**，不是重写 | 在：B1 采集→口径→dbt mart→只读 API 的数据链、C1 下单→沙箱支付→幂等发货→下载令牌的交易链继续作为主链；补齐 W9 设计落盘的接口/数据库/可观测口径（SDLC-09/10/11）与部署一键化；修复 `docs/qa/defects-01.md` 中阻塞链路的 P0/P1 缺陷 | 不在：A2 向量检索/RAG 平台化、B2 插件商店与开发者门户、D1 服务化平台、D2 SaaS 包装；OAuth2、多租户 `tenant_id`、计费/billing 不在 M2 交付；不引入 K8s/Helm/Kafka/微服务拆分 | `sdlc_enterprise_plan.md`（M2 目标）；`docs/01-功能综合对照表.md`（B1/C1 落点）；`docs/06-全生命周期覆盖与缺口.md`（B1/C1 已闭环条目）；`docs/qa/defects-01.md`（残余缺陷） |
| **M3 安全合规** | SDLC v1.0 的 M3「安全合规」：把 dev 级身份/权限/审计/合规提升到可取信的企业级 | 在（范围确认，能力待建）：OAuth2 Authorization Code / Client Credentials + JWT（设计 SDLC-06，**待建**）；既有 RBAC/审计/安全负向基线的生产化；`tenant_id` 多租户隔离模型定型与落地（设计 SDLC-07/08/10，**待建**）；合规矩阵（SDLC-03）落为可核对检查项；修复 CP-06 审查残余风险（`docs/qa/defects-01.md`） | 不在：计费/billing 与配额计费（留 M4）；真实支付网关/多币种财务对账（依赖外部商务条件，未排任务）；公开实时价格；面向公网的高风险管理面；第三方 IdP 与自研向量库 | `tasks/briefs/SDLC-06.md`（OAuth2 现状→目标）；`tasks/briefs/SDLC-08.md`（OAuth2/tenant_id/计费/导出缺口）；`tasks/briefs/SDLC-03.md`（合规矩阵，本波同波产出）；`docs/qa/defects-01.md`（H-01/H-02/H-03/H-04 等残余风险） |
| **M4 SaaS 化** | SDLC v1.0 的 M4「SaaS 化」：在 M2/M3 之上做商业化包装 | 在（远期规划，能力待建）：多租户 `tenant_id` 运营化、计费/billing（订阅/按次/配额/账单，**待建**）、D2 按次/按时长/按特征计费（**待建**）、B2 插件商店/开发者门户/分成（提案）、D1 服务化 API/文档库（提案）、C2 归档与导出扩展（PDF/Excel/CSV，提案）；所有能力必须挂在现有 6 服务或共享内核上 | 不在：与现有 6 服务无关的新模块；Kubernetes/Helm/Grafana 部署栈、Kafka、Terraform、自研向量库、GraphQL、React 全家桶、LoRA 微调（见 §4）；VST3 大移植仍为 stretch；公开实时价格、对公网的高风险管理面 | `sdlc_enterprise_plan.md`（第三波与商业化目标）；`tasks/briefs/SDLC-07.md`、`tasks/briefs/SDLC-08.md`、`tasks/briefs/SDLC-10.md`；`docs/02-路线图与验收.md`（约束与量化指标）；`tasks/tasks.json`（W9 仅设计、未立 SaaS 实现任务 → 标待建） |

**边界结论（总）**：本仓库的 MVP 是「本地可运行、可测试、可演示的 6 服务 + 共享内核 + Rust workspace」，已由 45 个任务交付；W8/W9 是文档与设计补齐；M2/M3/M4 是 **SDLC v1.0 的企业化/商业化增量**，其能力在既有任务板中没有实现任务，只能标「待建」，不得回写成已交付。

## 2. 8 个项目逐项边界结论（每项一行）

| 项目 | 已交付（45 任务）在 / 证据 | 本波 W8/W9 | M2 核心链路 | M3 安全合规 | M4 SaaS 化 | 边界结论（一句话） |
|---|---|---|---|---|---|---|
| **A1** Copilot 受控问答 | **在**：T01–T12 模板、`/ask`、只读执行器、引用/拒答、评测（CP-01/CP-03/CP-04）；`services/copilot/hermes_copilot/`、`docs/adr/0007-copilot-contract.md` | SDLC-07/09/11 只做设计，不改实现 | **在**：作为 B1/门户的核心消费入口 | **部分在**：沿用 RBAC/审计基线；OAuth2（SDLC-06）待建；H-01 可伪造角色头需修（`docs/qa/defects-01.md`） | **不在**：多租户与计费/配额待建（SDLC-07 设计、SDLC-10 待建表） | **在**：本地受控问答与引用/拒答已交付；**不在**：OAuth2 身份、多租户、计费属 M3/M4 待建（SDLC-06/SDLC-07）。 |
| **A2** 公告原文 RAG-lite | **在**：SQLite FTS5 分段检索（T13），合并进 copilot（CP-01/CP-03）；`services/copilot/hermes_copilot/tools_fts.py` | SDLC-07 只做设计；SDLC-09 汇总现有端点 | **在**：公告原文问答随 A1 主链一起保留 | **部分在**：与 A1 共用 RBAC/审计；OAuth2/租户隔离待建（SDLC-06/07） | **不在**：向量库、Embedding 重排、Redis 缓存、独立部署与计费（非目标/待建，SDLC-07 仅提案） | **在**：FTS5 公告检索（合并进 copilot）已交付；**不在**：独立服务、自研向量库/向量重排、多租户与计费（SDLC-07 待建设计）。 |
| **B1** 招聘情报数据产品 | **在**：采集适配器/xls 解析/死信（ING-01）、criteria 口径（BASE-01/WH-02）、dbt stg/mart（WH-01）、只读 API 与死信重放（ING-02）；`services/ingest/`、`services/warehouse/`、`docs/adr/0005-data-model.md` | SDLC-08/09/10 只做设计（ER/纯 SQL 迁移仅设计） | **在**：M2 核心数据链（与 C1 并列） | **部分在**：现有 RBAC/审计保留；OAuth2 待建（SDLC-06）；行级 `tenant_id`/租户隔离待建（SDLC-08/10） | **不在**：计费/billing、SaaS 订阅与配额待建（SDLC-08/10） | **在**：采集→口径→dbt mart→只读 API 本地链路已交付；**不在**：Postgres 正式迁移本轮不做、Great Expectations/行级租户/计费待建（SDLC-08/10）。 |
| **B2** 插件知识库 | **在**：Pydantic schema + 去重 + quarantine + manifest 清洗 pipeline（AU-07）、官网复核批次（AU-05/AU-06）、只读导出物；`services/plugins_kb/`、`docs/adr/0008-plugins-kb-schema.md` | SDLC-08 只做设计（导出格式/租户/计费口径提案） | **不在**：M2 不新增 B2 独立面，仅消费既有导出物 | **不在**：无独立 B2 鉴权面；租户隔离/OAuth2 沿用平台但 B2 侧待建（SDLC-08） | **不在**（提案，待建）：插件商店、开发者门户、分成计费（SDLC-08） | **在**：清洗/去重/quarantine/manifest 导出物已交付；**不在**：独立 FastAPI、插件商店、开发者门户与分成计费（SDLC-08 仅提案）。 |
| **C1** 作品站 + 交易闭环 | **在**：订单状态机、mock 支付回调验签幂等、下载令牌（PT-02）、前台页面（PT-04）、备份恢复（PT-06）；`services/portal/portal/store/`、`services/portal/portal/templates/`、`docs/adr/0006-store-state-machine.md` | SDLC-08/09/10 只做设计（C1 缺口/提案） | **在**：M2 核心交易链（与 B1 并列）；先修 `docs/qa/defects-01.md` 的幂等/审计 P0/P1 残余 | **部分在**：现有 RBAC/审计/负向套件；OAuth2 待建（SDLC-06）；残余 H-01/H-03/H-04 未修 | **不在**：真实支付宝/微信/Stripe 网关、多币种/财务对账、计费/billing 待建（SDLC-08） | **在**：下单→沙箱支付→幂等发货→下载令牌本地闭环已交付；**不在**：真实支付网关、多币种/财务对账、多租户与计费（SDLC-08 待建）。 |
| **C2** 招聘情报雷达看板 | **在**：总览/岗位筛选（HTMX）/口径说明 3 页 + CSV 导出（PT-03）；`services/portal/portal/dashboard/routes.py`、`docs/qa/pt03-dashboard-notes.md` | SDLC-08/10 只做设计（多租户/归档/导出格式提案） | **在**：消费 B1 mart 的看板属于核心数据链前端 | **不在**（待建）：`tenant_id` 注入与数据隔离、定时刷新/归档待建（SDLC-08/10） | **不在**（提案，待建）：SaaS 演示化多租户、PDF/Excel 导出模板、计费（SDLC-08） | **在**：3 页看板 + CSV 导出已交付；**不在**：React/图表库、`tenant_id` 多租户隔离、定时任务/归档/PDF 导出（SDLC-08/10 待建）。 |
| **D1** DeepGliss 维护交付包 | **在**：上游 issue 调研（22 条分类证据）、GPLv3 隔离治理（AU-05）；`contrib/deepgliss/research.md`、`docs/adr/0001-monorepo-consolidation.md`；Rust workspace 已合并（AU-01/02/03） | SDLC-07 只做设计（D1 文档库/证据/API 均为提案） | **不在**：不属于 B1/C1 核心业务链路 | **不在**：主仓不含 GPLv3 代码；无客户数据面/SaaS 鉴权面（隔离红线保持） | **不在**（提案，待建）：服务化 API、文档库、证据管理与商业化（SDLC-07 仅设计） | **在**：上游调研证据与 GPLv3 隔离治理已交付；**不在**：GPLv3 代码不入主仓、VST3 大移植仍为 stretch、D1 SaaS 化/文档库/API 仅设计待建（SDLC-07）。 |
| **D2** 音频特征分析 | **在**：`analyze/compare/batch` CLI、Pydantic 报告 schema、10 样本回归、内置 Web 控制台 + 自检、Playwright E2E（AU-04/E2E-01/E2E-02，契约 DES-05）；`services/audio_analyzer/hermes_audio_analyzer/`、`docs/adr/0009-audio-metrics.md` | SDLC-07/09/11 只做设计（D2 租户/配额/计费提案；现有端点入 OpenAPI） | **不在**：非 B1/C1 核心业务链路；作为 D1 渲染回归工具维持既有能力 | **部分在**：CLI/本地工具无独立身份面；Web 控制台若对外需接 OAuth2（SDLC-06 待建） | **不在**（提案，待建）：多租户隔离、资源配额、按次/按时长/按特征计费（SDLC-07/10） | **在**：音频客观指标 CLI 与控制台已交付；**不在**：numpy/songsee 依赖、多租户/配额/计费 SaaS 包装（SDLC-07 仅设计待建）。 |

> 8 个项目对应的仓库落点见 `docs/01-功能综合对照表.md` 与 `docs/00-整合总览.md`：A1/A2→`services/copilot`，B1→`services/ingest` + `services/warehouse`，B2→`services/plugins_kb`，C1/C2→`services/portal`，D1→`contrib/deepgliss` + `audio/rust`，D2→`services/audio_analyzer`；不新增与现有 6 服务无关的模块。

## 3. 已交付 vs 未交付：判定原则

1. **已交付 = 45/45 任务**：只有 `tasks/tasks.json` 中 `status=done` 且在 `docs/traceability.md` 能追到验证命令/证据的任务才算「在」。W8/W9 的 11 个任务是文档/设计波次（状态以 `docs/03-任务板.md` 为准），产出仅为文档/设计，不构成新实现。
2. **W8/W9 = 文档与设计边界**：只写 `requirements/` 与 `design/`；不修改业务代码、不新增模块；设计档中「提案（未实现）」「待建」的能力不得写成已实现（见 `tasks/briefs/SDLC-06.md`、`tasks/briefs/SDLC-07.md`、`tasks/briefs/SDLC-08.md`）。
3. **M2/M3/M4 = 企业化增量**：以 `sdlc_enterprise_plan.md` 的里程碑名称为参照，以本仓库 45 任务事实为基线。「已交付本地能力」不代表「已满足企业级」：例如本地有 RBAC/审计，但 OAuth2、多租户 `tenant_id`、计费/billing 均无实现任务，统一标「待建」并挂 W9 设计任务（SDLC-06/07/08/10）。
4. **未完成写 TODO 不编造**：本文引用的测试数、耗时、通过率均来自 `docs/reports/`、`docs/qa/`、`docs/06-全生命周期覆盖与缺口.md` 等既有报告；未在仓库留下输出的数字不写入边界结论。

## 4. 非目标（复述并引用 `docs/00-整合总览.md`《明确不做》）

`docs/00-整合总览.md` 的《明确不做（沿用原规划）》原文列出：**Kubernetes、Kafka、微服务拆分、Terraform、自研向量库、GraphQL、React 全家桶、LoRA 微调；VST3 大移植（D1 stretch）；公开实时价格（B2）；对公网的高风险管理面。** 本节在 MVP 边界中完整沿用，不因 SDLC v1.0 提到而纳入：

| 仓库非目标（来自 `docs/00-整合总览.md`） | 本仓库边界判定 | 本仓库做法 / 替代 | 证据 |
|---|---|---|---|
| **Kubernetes** | **不在**（非目标） | 不引入 K8s；本地/演练用 Docker Compose + WSL2（portal + postgres + healthz + 回滚） | `docker-compose.yml`、`docs/evidence/deploy-drill-01.md`、`docs/06-全生命周期覆盖与缺口.md`（DEP-01） |
| **Kafka** | **不在**（非目标） | 不引入消息队列集群；采集/解析失败用 `DeadLetterQueue` 与同步/批处理 | `platform/hermes_platform/retry.py`、`services/ingest/hermes_ingest/store.py`、`docs/adr/0005-data-model.md` |
| **微服务拆分** | **不在**（非目标） | 6 个服务同处单仓库、共享唯一内核 `platform/hermes_platform`，按服务边界模块化而非拆分独立部署单元 | `docs/00-整合总览.md`（综合的七刀）、`docs/adr/0001-monorepo-consolidation.md`、`platform/hermes_platform/` |
| **Terraform** | **不在**（非目标） | 不写 IaC；环境参数化用 `.env.example` / `docker-compose.yml`，设计口径入 SDLC-06 `env-config.md` | `.env.example`、`docker-compose.yml`、`tasks/briefs/SDLC-06.md` |
| **自研向量库** | **不在**（非目标） | A2 使用 SQLite FTS5（T13），不做向量化/ANN/自研索引 | `services/copilot/hermes_copilot/tools_fts.py`、`docs/00-整合总览.md` |
| **GraphQL** | **不在**（非目标） | 全部对外接口保持 FastAPI REST；W9 SDLC-09 仅汇总现有端点成 OpenAPI 3.0 | `services/*/api/main.py`、`services/portal/portal/app.py`、`tasks/briefs/SDLC-09.md` |
| **React 全家桶** | **不在**（非目标） | portal 页面使用 FastAPI + Jinja2 + HTMX；C2 严格 3 页 | `services/portal/portal/templates/`、`docs/01-功能综合对照表.md`（C2） |
| **LoRA 微调** | **不在**（非目标） | 不训练/微调模型；Copilot 走受控工具调用 + 模板 + 引用/拒答 | `services/copilot/hermes_copilot/`、`docs/adr/0007-copilot-contract.md` |
| **VST3 大移植（D1 stretch）** | **不在**（stretch） | 只做上游 issue 调研/证据；代码方向维持独立 fork，不把 GPLv3 上游代码混入主仓 | `contrib/deepgliss/research.md`、`contrib/deepgliss/README.md`、`docs/01-功能综合对照表.md`（D1） |
| **公开实时价格（B2）** | **不在** | B2 只做插件知识卡清洗/复核/导出，不做实时价格 | `services/plugins_kb/README.md`、`docs/00-整合总览.md` |
| **对公网的高风险管理面** | **不在** | 管理端点保持 RBAC/审计与本地/内网定位；不将高风险后台直接暴露公网 | `services/portal/contracts/permission_matrix.json`、`docs/reviews/review-01.md`、`docs/qa/security-baseline-01.md` |

## 5. SDLC v1.0 组件 → 本仓库本地等价物

SDLC v1.0（`sdlc_enterprise_plan.md`）中的 Kubernetes/Helm/Grafana/Flyway/SonarQube 等企业工具链**不直接落地**，在本仓库用以下已验证的本地等价物替代：

| SDLC v1.0 组件 | 处置 | 本仓库本地等价物 | 证据 / 路径 |
|---|---|---|---|
| **Kubernetes**（集群/资源） | 非目标 | **Docker Compose + WSL 演练**：`docker compose up -d` 起 postgres（healthy）+ portal（`/healthz` 200、`/metrics` 19 行 `hermes_*`），切镜像 tag 回滚 1955 ms | `docker-compose.yml`、`docs/evidence/deploy-drill-01.md`（DEP-01）、`docs/06-全生命周期覆盖与缺口.md` |
| **Helm**（发布/回滚 chart） | 非目标 | 无 Helm chart；回滚 = 切 `HERMES_PORTAL_IMAGE_TAG` 后 `docker compose up -d`，发布用 `VERSION` + `CHANGELOG.md` + `docs/release-checklist.md` | `docs/evidence/deploy-drill-01.md`、`services/portal/Dockerfile`、`VERSION`、`CHANGELOG.md`、`docs/release-checklist.md` |
| **Grafana**（仪表盘） | 不部署（仅 W9 设计可选） | 不部署 Grafana/Prometheus 服务器；用 **Prometheus 文本指标** `/metrics`（`platform/hermes_platform/metrics.py`，暴露 `hermes_*` 指标）+ **`ops/alerts.yml`**（7 条告警规则）+ **`scripts/check_alerts.py`**（退出码 0/1/2 实测）+ 值班手册；Grafana 面板字段仅作为 SDLC-06/11 的设计草案 | `platform/hermes_platform/metrics.py`、`ops/alerts.yml`、`scripts/check_alerts.py`、`docs/runbook-alerts.md`、`docs/06-全生命周期覆盖与缺口.md`（OBS-01）、`tasks/briefs/SDLC-11.md` |
| **Prometheus**（服务器/抓取） | 不部署 | 同上是文本 exposition + 离线评估；`docs/runbook-alerts.md` 提供 `curl /metrics \| check_alerts.py --metrics -` 的本地抓取方式 | `docs/runbook-alerts.md`、`ops/alerts.yml`、`scripts/check_alerts.py` |
| **Flyway / Liquibase**（数据库迁移工具） | 非目标 | **纯 SQL 迁移**：`design/database/migrations/001_init.sql`（SDLC-10 W9 设计，仅覆盖代码已有表，不引 Flyway/Liquibase 依赖）；规划中未建表（tenants、billing_accounts 等）单列「待建表」 | `tasks/briefs/SDLC-10.md`、`docs/adr/0005-data-model.md`、`services/portal/portal/store/models.py` |
| **SonarQube**（质量平台） | 非目标 | **ruff**（`scripts/ci_local.py` 门禁 1，全仓 0 error）+ 全仓单测 + 契约校验脚本（`services/*/contracts/validate_*.py`、`gen_permission_matrix.py`）+ 安全基线扫描 `scripts/audit_repo.py` | `scripts/ci_local.py`、`pyproject.toml`、`scripts/audit_repo.py`、`docs/qa/security-baseline-01.md`、`docs/06-全生命周期覆盖与缺口.md`（CI-01/SEC-01） |
| **GitHub Actions + CI/CD 流水线** | 部分保留（仓库有 `.github/workflows/ci.yml`） | 本地一键门禁 **`scripts/ci_local.py`**：ruff / 全仓单测 / dbt build / Playwright E2E / Rust workspace / 仓库一致性 / 契约校验 / 安全审计（`docs/reports/00-index.md` 记本地 CI 8/8 PASS） | `scripts/ci_local.py`、`.github/workflows/ci.yml`、`docs/reports/00-index.md`、`docs/06-全生命周期覆盖与缺口.md`（CI-01） |
| **ELK / Loki（日志收集）** | 不部署 | 结构化 JSON 日志 + `request_id`（`platform/hermes_platform/logging.py`）+ SQLite `audit_log`（`platform/hermes_platform/audit.py`） | `platform/hermes_platform/logging.py`、`platform/hermes_platform/audit.py`、`docs/00-整合总览.md` |
| **OpenTelemetry / Langfuse** | 非硬依赖（Langfuse 可选适配） | 本地 JSON span：`route/tool_call/sql_exec/compose` 四段 + `ask.trace`；不强制 Langfuse | `services/copilot/hermes_copilot/observability.py`、`docs/01-功能综合对照表.md`（A1）、`docs/06-全生命周期覆盖与缺口.md`（CP-05） |
| **OWASP ZAP** | 不引入 | 安全负向验收套件 `tests/acceptance/security/`（`docs/06-全生命周期覆盖与缺口.md` 记 140 tests OK）+ `scripts/audit_repo.py` 安全基线（0 高危 / 0 中危 / 1 低危 LICENSE 缺失） | `tests/acceptance/security/`、`scripts/audit_repo.py`、`docs/qa/security-baseline-01.md` |
| **Great Expectations** | 不引入 | dbt schema/singular tests（`services/warehouse/tests/`、`services/warehouse/models/schema.yml`）+ `criteria` 口径回归 + quarantine 门禁 | `services/warehouse/dbt_project.yml`、`services/warehouse/tests/`、`services/plugins_kb/pipeline/clean.py`、`docs/06-全生命周期覆盖与缺口.md` |
| **Redis / LRU 缓存** | 非目标（未引入） | 当前无 Redis 依赖；本地 SQLite/DuckDB + 进程内限流/幂等存储 | `platform/hermes_platform/idempotency.py`、`platform/hermes_platform/retry.py`、`services/copilot/hermes_copilot/eval/runner.py` |

## 6. 边界之外的变更控制

- **新增模块禁令**：任何新需求必须映射到 `platform/hermes_platform`、6 个服务（`services/{ingest,warehouse,copilot,portal,plugins_kb,audio_analyzer}`）、`audio/rust` 或 `contrib/deepgliss`；映射不到的（独立向量库、K8s 平台、Kafka 集群、独立 BFF 等）一律按 §4 非目标处理。
- **待建能力不外溢**：OAuth2 → SDLC-06（W9 设计，实现 TODO）；多租户 `tenant_id` → SDLC-08 / SDLC-07 设计 + SDLC-10 待建表；计费/billing → SDLC-07 / SDLC-08 设计 + SDLC-10 待建表。设计完成不等于实现完成，验收时仍按「待建」核对（见 `requirements/enterprise-requirements.md` §4）。
- **数字与证据**：所有量化结论须能追到 `docs/reports/`、`docs/qa/`、`docs/evidence/` 或测试输出；本波 W8/W9 只写文档，不重跑/不改业务实现，验证命令由 Hermes 复跑（`D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-05`）。
- **与后续 W9 的接口**：W9 的 SDLC-06（基础设施）、SDLC-07（A1/A2/D1/D2）、SDLC-08（B1/B2/C1/C2）、SDLC-09（OpenAPI 仅现有端点）、SDLC-10（ER + 纯 SQL 迁移）、SDLC-11（可观测性）均以本文 §1/§2/§5 的边界为输入；其文档中所有未实现能力必须标「待建/提案（未实现）」。
