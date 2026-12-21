# 企业级需求规格（SDLC-05）

- 文档版本：v1.0（W8 / S1，2026-12-21）
- 泳道：文档与证据（docs）
- 配套文档：`requirements/mvp-boundary.md`（五段式边界、非目标、本地等价物）
- 事实基线：`docs/00-整合总览.md`（架构与六要素落点）、`docs/01-功能综合对照表.md`（8 项目→hermes 落点）、`docs/02-路线图与验收.md`（量化指标）、`docs/03-任务板.md`、`docs/06-全生命周期覆盖与缺口.md`（45/45）、`docs/traceability.md`（任务→验收→证据）、`tasks/tasks.json`、`sdlc_enterprise_plan.md`（SDLC v1.0 源计划）
- 范围红线：所有需求只落在**现有 1 个共享内核 + 6 个服务 + 1 个 Rust workspace + 调研证据**上，不新造与现有 6 服务无关的模块；Kubernetes、Kafka、微服务拆分、Terraform、自研向量库、GraphQL、React 全家桶、LoRA 微调等为仓库非目标（见 `requirements/mvp-boundary.md` §4 与 `docs/00-整合总览.md`《明确不做》）。

## 1. 需求口径

### 1.1 状态标记（每条需求必须二选一）

| 标记 | 含义 | 判定规则 |
|---|---|---|
| **已实现（证据）** | 仓库有对应实现/测试/报告，且能追到 `tasks/tasks.json` 的 done 任务与证据路径 | 有代码路径 + 至少一个测试/验收/报告证据；不凭自述 |
| **待建（任务号）** | 尚未实现；只有设计任务（W9 SDLC-xx）或仅有 TODO | 不得写成已实现；设计档只能写「提案（未实现）/待建」；验收时按未通过处理 |

### 1.2 已交付基线与项目→模块映射

- `docs/06-全生命周期覆盖与缺口.md`：任务板 45 个，**45 已完成 / 0 待办**；`docs/traceability.md`：总体 **45/45** 完成（按泳道：dev 19、design 5、docs 6、test 15）。
- W8（SDLC-01…05）+ W9（SDLC-06…11）共 11 个任务在 `docs/03-任务板.md` 中为 todo，属于本轮文档/设计波次，不计入已交付 45。
- 6 服务映射：A1/A2→`services/copilot`；B1→`services/ingest` + `services/warehouse`；B2→`services/plugins_kb`；C1/C2→`services/portal`；D2→`services/audio_analyzer`；D1→`contrib/deepgliss` + `audio/rust`；共享内核→`platform/hermes_platform`（见 `docs/01-功能综合对照表.md`）。
- 当前认证现状：服务侧以 `hermes_platform.rbac`（viewer/user/admin）+ `X-Hermes-Role` 请求头（copilot/ingest）或 portal 会话实现，**不是 OAuth2**；`docs/qa/defects-01.md` 已记录 H-01「仅凭可伪造角色头鉴权」等残余风险。

## 2. 功能需求

| ID | 项目/领域 | 功能需求 | 状态 | 证据路径 / 任务号 |
|---|---|---|---|---|
| **FR-01** | 共享内核 K0 | 统一提供 config/errors/RBAC/audit/JSON 日志/Prometheus 指标/retry+限流+死信/幂等存储，所有服务只 import 不复制 | **已实现（证据）** | BASE-01；`platform/hermes_platform/{config,errors,rbac,audit,logging,metrics,retry,idempotency}.py`；`docs/00-整合总览.md` |
| **FR-02** | B1 采集 | 配置驱动采集适配器（qgsydw）、xls 伪装/两行表头解析、upsert 幂等、解析失败写入死信 | **已实现（证据）** | ING-01；`services/ingest/hermes_ingest/adapters/qgsydw.py`、`services/ingest/hermes_ingest/xls_parser.py`、`services/ingest/hermes_ingest/store.py` |
| **FR-03** | B1 口径 | 统一口径判定（专业不限 ≠ 计算机类不限、选聘/选调不算应届、学历/截止/去重键） | **已实现（证据）** | BASE-01 / WH-02；`services/warehouse/hermes_warehouse/criteria.py`、`docs/data_dictionary.md`、`docs/06-全生命周期覆盖与缺口.md` |
| **FR-04** | B1 数仓 | dbt 分层模型 stg_announcements/stg_positions → mart_jobs_active/mart_jobs_daily/mart_data_quality + schema tests（DuckDB） | **已实现（证据）** | WH-01；`services/warehouse/dbt_project.yml`、`services/warehouse/models/`、`services/warehouse/tests/`、`docs/adr/0005-data-model.md` |
| **FR-05** | B1 只读 API | 只读 `/jobs`、`/stats`、`/reports/latest` 与死信重放端点（RBAC + 审计） | **已实现（证据）** | ING-02；`services/ingest/hermes_ingest/api/main.py`、`tests/acceptance/data/test_ingest_api.py` |
| **FR-06** | A1 受控问答 | T01–T12 工具模板 + 统一 `/ask`、`/tools`、`/eval/run`；规则 Router + 缺槽位追问 | **已实现（证据）** | CP-01 / CP-03；`services/copilot/hermes_copilot/api/main.py`、`services/copilot/hermes_copilot/router.py`、`services/copilot/hermes_copilot/tools_sql.py`、`docs/adr/0007-copilot-contract.md` |
| **FR-07** | A2 公告原文检索 | 公告原文按段 chunk + SQLite FTS5 + 元数据过滤，与 A1 共用同一 ToolSpec 与拒答/引用 | **已实现（证据）** | CP-01 / CP-03；`services/copilot/hermes_copilot/tools_fts.py`、`docs/adr/0007-copilot-contract.md` |
| **FR-08** | A1/A2 质量 | 只读 SQL 执行器（禁多语句/注释/DDL）、引用 `row_id + source_url` 或拒答、审计与 eval runner（引用正确率/拒答正确率/模板命中率/P95） | **已实现（证据）** | CP-01 / CP-03 / CP-04；`services/copilot/hermes_copilot/executor.py`、`services/copilot/hermes_copilot/composer.py`、`services/copilot/hermes_copilot/eval/runner.py`、`docs/06-全生命周期覆盖与缺口.md` |
| **FR-09** | C1 交易核心 | 订单状态机、沙箱支付回调验签、`event_id` 幂等、下载令牌（hash/过期/限次/撤销）、全链路审计 | **已实现（证据）** | PT-01 / PT-02；`services/portal/portal/store/models.py`、`services/portal/portal/store/state_machine.py`、`services/portal/portal/store/payments.py`、`services/portal/portal/store/downloads.py`、`docs/adr/0006-store-state-machine.md` |
| **FR-10** | C1 前台 | 作品/商品/下单/下载页面，移动端可读（Jinja2 + HTMX） | **已实现（证据）** | PT-04；`services/portal/portal/templates/`、`docs/evidence/portal-e2e.md` |
| **FR-11** | C2 看板 | 总览 / 岗位筛选（HTMX 局部刷新）/ 口径说明 3 页，接 B1 mart，admin 导出 CSV | **已实现（证据）** | PT-03；`services/portal/portal/dashboard/routes.py`、`services/portal/portal/dashboard/queries.py`、`docs/qa/pt03-dashboard-notes.md` |
| **FR-12** | B2 插件知识库 | Pydantic schema + 去重 + quarantine 原因码 + manifest hash 的清洗 pipeline 与只读导出 | **已实现（证据）** | AU-07；`services/plugins_kb/pipeline/schema.py`、`services/plugins_kb/pipeline/clean.py`、`services/plugins_kb/pipeline/build.py`、`services/plugins_kb/contracts/plugin.schema.json`、`docs/adr/0008-plugins-kb-schema.md` |
| **FR-13** | B2 官网复核 | Top 50 效果器官网复核批次（实际抓取记录，失败标 fetch_failed） | **已实现（证据）** | AU-05 / AU-06；`services/plugins_kb/verified_batch_a.json`、`services/plugins_kb/verify_queue.json`、`docs/qa/au06-batch-a-verification.md` |
| **FR-14** | D2 音频分析 CLI | `analyze/compare/batch`：ffprobe 元信息 + 响度/峰值/静音/频段客观指标；Pydantic 报告 schema；阈值对比 BREACH 退出码 4、批处理失败隔离退出码 5 | **已实现（证据）** | AU-04 / DES-05；`services/audio_analyzer/hermes_audio_analyzer/{cli,analyzer,compare,probe,features,report,schema}.py`、`services/audio_analyzer/contracts/report.schema.json`、`docs/adr/0009-audio-metrics.md` |
| **FR-15** | D2 Web 控制台 | 内置单页控制台 + `/api/selftest` 内置自检（列表/analyze/schema_version/stable_hash/阈值告警路径） | **已实现（证据）** | E2E-01 / E2E-02；`services/audio_analyzer/hermes_audio_analyzer/web/app.py`、`services/audio_analyzer/e2e/test_audio_console_e2e.py`、`docs/evidence/e2e/` |
| **FR-16** | D1 上游调研 | DeepGliss open issues 分类（22 条）、候选与复现步骤草案；GPLv3 隔离（主仓只放证据） | **已实现（证据）** | AU-05；`contrib/deepgliss/research.md`、`contrib/deepgliss/README.md`、`docs/adr/0001-monorepo-consolidation.md` |
| **FR-17** | D1/D2 Rust | 单一 cargo workspace（sonar-slide + chordglide），抽公共 crate `hermes-midi`，sonar-slide 测试补齐 | **已实现（证据）** | AU-01 / AU-02 / AU-03；`audio/rust/Cargo.toml`、`audio/rust/crates/hermes-midi/`、`audio/rust/sonar-slide/`、`audio/rust/chordglide/` |
| **FR-18** | 运维-备份恢复 | portal 备份/恢复脚本 + 部署/回滚 runbook | **已实现（证据）** | PT-06；`services/portal/scripts/backup.sh`、`services/portal/scripts/restore.sh`、`docs/runbook.md` |
| **FR-19** | 运维-告警 | 告警阈值规则（延迟/可用性/拒答率/死信/dbt/SQL/工具错误）+ 离线评估脚本 + 值班手册 | **已实现（证据）** | OBS-01；`ops/alerts.yml`、`scripts/check_alerts.py`、`docs/runbook-alerts.md`、`tests/test_check_alerts.py` |
| **FR-20** | 身份认证 | **OAuth2**（Authorization Code / Client Credentials + JWT）替换 dev 级 `X-Hermes-Role` 请求头与会话直连；含迁移步骤与双栈期 | **待建（SDLC-06 设计；实现未排任务 TODO）** | 现状基线 `platform/hermes_platform/rbac.py`、`docs/qa/defects-01.md`（H-01/H-02）；设计任务 `tasks/briefs/SDLC-06.md`（`design/infrastructure/auth-oauth2.md`，W9 仅设计） |
| **FR-21** | 多租户 | **多租户**（`tenant_id`）数据模型与隔离：C2/B1/B2/C1 按租户过滤、A1/A2/D2 资源配额与租户绑定；`tenants` 表单列待建 | **待建（SDLC-08 / SDLC-07 设计、SDLC-10 待建表；实现 TODO）** | `tasks/briefs/SDLC-08.md`（C2 多租户/B1/B2/C1 缺口）、`tasks/briefs/SDLC-07.md`（A1/A2/D1/D2 租户口径）、`tasks/briefs/SDLC-10.md`（`tenants` 待建表，不进迁移脚本）；当前无 `tenant_id` 实现 |
| **FR-22** | 计费 | **计费 / billing**：订阅/按次/按时长/按特征/配额计量与账单；D2、B2、C2 等 SaaS 化计费模型 | **待建（SDLC-07 / SDLC-08 设计、SDLC-10 `billing_accounts` 待建表；实现 TODO）** | `tasks/briefs/SDLC-08.md`（B2 分成/C1 财务/C2 SaaS 缺口）、`tasks/briefs/SDLC-07.md`（D2 计费/配额）、`tasks/briefs/SDLC-10.md`（billing 待建表）；当前无计费代码 |
| **FR-23** | API 网关 | 统一反向代理路径重写、按 API key/用户/组织限流、指标采集与熔断配置 | **待建（SDLC-06 设计；实现 TODO）** | 现状 `platform/hermes_platform/retry.py`、`docs/qa/defects-01.md`（L-01 限流未接）；设计任务 `tasks/briefs/SDLC-06.md`（`design/infrastructure/api-gateway.md`） |

## 3. 非功能需求

| ID | 类别 | 非功能需求 / 指标 | 目标 / 口径 | 状态 | 证据路径 / 任务号 |
|---|---|---|---|---|---|
| **NFR-01** | 安全-权限 | 端点 × 角色权限矩阵逐格可达/可拒；RBAC 统一 `hermes_platform.rbac` | 31 端点 × 4 角色 = 124 格逐格断言；viewer 越权 403、user /admin 403、admin 200 | **已实现（证据）** | DES-02 / PT-01 / TST-02；`services/portal/contracts/permission_matrix.json`、`platform/hermes_platform/rbac.py`、`docs/06-全生命周期覆盖与缺口.md`（TST-02 140 tests OK） |
| **NFR-02** | 安全-审计 | 订单创建/状态变更/回调/重放/登录/API 请求写 `audit_log`（before/after/meta） | 全链路审计可查；残余 M-07（审计与业务事务非原子）记录待修 | **已实现（证据，含残余风险）** | BASE-01 / PT-01 / PT-02 / CP-05；`platform/hermes_platform/audit.py`、`docs/00-整合总览.md`、`docs/qa/defects-01.md` |
| **NFR-03** | 安全-受控查询 | SQL 注入/多语句/注释/DDL 被拒；无证据/无引用/越权必拒答 | 拒答矩阵覆盖 `REFUSAL_REASONS`；安全负向套件 140 tests OK（含注入 6、拒答 6、重放 4、RBAC 124） | **已实现（证据）** | DES-03 / CP-01 / CP-03 / TST-02；`services/copilot/contracts/refusal_matrix.md`、`services/copilot/hermes_copilot/executor.py`、`tests/acceptance/security/`、`docs/06-全生命周期覆盖与缺口.md` |
| **NFR-04** | 安全-仓库基线 | 密钥模式/.env 入库/大文件/LICENSE 检查 | 0 高危 / 0 中危 / 1 低危（LICENSE 缺失如实记 LOW）；密钥模式命中 0 | **已实现（证据）** | SEC-01；`scripts/audit_repo.py`、`docs/qa/security-baseline-01.md` |
| **NFR-05** | 安全-身份 | 生产身份不可伪造；`X-Hermes-Role` 仅 dev 模拟，生产校验会话/网关可信身份 | OAuth2/JWT 签发与校验、401/403 负向用例；当前 H-01/H-02 未修 | **待建（SDLC-06；残余缺陷见证据）** | `tasks/briefs/SDLC-06.md`、`docs/qa/defects-01.md`（H-01/H-02）、`docs/reviews/review-01.md` |
| **NFR-06** | 安全-租户隔离 | 多租户 `tenant_id` 行级/资源级隔离；跨租户访问被拒 | 租户表/外键/查询过滤 + 跨租户负向测试；当前未实现，不得标通过 | **待建（SDLC-08 / SDLC-07 / SDLC-10）** | `tasks/briefs/SDLC-08.md`、`tasks/briefs/SDLC-07.md`、`tasks/briefs/SDLC-10.md`、`docs/qa/defects-01.md` |
| **NFR-07** | 性能-Copilot | Copilot `/ask` P95 延迟（本地只读库） | 目标 < 3000 ms；Hermes 复跑 15 样本（viewer，`status_ok=true`）实测 **64.57 ms** | **已实现（证据）** | TST-03；`docs/qa/perf-baseline-01.md`（Hermes 复跑节）、`tests/perf/bench.py` |
| **NFR-08** | 性能-看板 | portal `/dashboard/jobs` 筛选 P95（认证请求） | 目标 < 2000 ms；复跑 10 样本（`auth_status=200`）实测 **17.89 ms**；未认证 401 耗时 3.89 ms 仅参考 | **已实现（证据）** | TST-03；`docs/qa/perf-baseline-01.md`、`tests/perf/bench.py` |
| **NFR-09** | 性能-音频 | audio_analyzer 单文件耗时 | 目标 < 10 s；复跑实测 **584.1 ms**；10 样本回归最大 **1.339 s** | **已实现（证据）** | TST-03 / TST-04；`docs/qa/perf-baseline-01.md`、`docs/qa/d2-audio-regression.md`、`services/audio_analyzer/regression/run_regression.py` |
| **NFR-10** | 质量-Copilot | golden_30（结构化）+ golden_20（原文）评测：引用正确率、拒答正确率、模板命中率、P95 | 目标 引用 ≥80%、拒答 100%、模板命中 ≥90%；`docs/reports/00-index.md` 记 golden_30/20 项均 100%、P95 1.25 / 0.92 ms | **已实现（证据）** | CP-02 / CP-04；`services/copilot/hermes_copilot/eval/cases/`、`services/copilot/hermes_copilot/eval/runner.py`、`services/copilot/hermes_copilot/eval/reports/`、`docs/reports/00-index.md` |
| **NFR-11** | 质量-数据 | 口径回归与 dbt 质量门禁（唯一/非空/枚举/口径交叉断言） | WH-02 口径回归 45 条 + `docs/data_dictionary.md`；dbt 58 PASS（`docs/reports/00-index.md`）；同批重跑行数/hash 不变 | **已实现（证据）** | WH-01 / WH-02；`services/warehouse/hermes_warehouse/tests/test_criteria.py`、`services/warehouse/dbt_project.yml`、`docs/data_dictionary.md`、`docs/06-全生命周期覆盖与缺口.md` |
| **NFR-12** | 质量-D2 回归 | 10 样本回归 + schema 往返 + 失败隔离 + 100 文件批处理压测 | 10/10 PASS、schema 100%、stress 100 ok=100 failed=0 总耗时 97.72 s；坏文件隔离退出码 5、严格阈值退出码 4 | **已实现（证据）** | TST-04 / AU-04；`docs/qa/d2-audio-regression.md`、`services/audio_analyzer/tests/`、`services/audio_analyzer/e2e/` |
| **NFR-13** | 质量-Rust | Rust workspace 测试不回退 | 目标 ≥ 36 tests 不回退；`cargo test --offline` 实测 **59 tests，exit 0** | **已实现（证据）** | AU-01 / AU-02 / AU-03 / TST-03；`audio/rust/Cargo.toml`、`docs/qa/perf-baseline-01.md` |
| **NFR-14** | 可靠性-幂等 | 支付回调重放幂等；同一事件多次重放只执行一次；恢复后状态一致 | 重放 3 次仅发货 1 次、`tokens=1`；现有 H-03（并发 idempotency 先查后执行）未修 | **已实现（证据，含残余风险）** | PT-02 / TST-02；`platform/hermes_platform/idempotency.py`、`services/portal/portal/store/payments.py`、`docs/reports/00-index.md`、`docs/qa/defects-01.md`（H-03） |
| **NFR-15** | 可靠性-备份回滚 | 备份/恢复可自检；部署回滚可切回且健康检查通过 | 备份 exit 0 / restore `SELF-CHECK PASS`（orders=3 audit=8 tokens=1）；部署 `/healthz` 200、`/metrics` 200（19 行）、回滚 **1955 ms** 后 `/healthz` 200 | **已实现（证据）** | PT-06 / DEP-01；`services/portal/scripts/backup.sh`、`services/portal/scripts/restore.sh`、`docs/evidence/deploy-drill-01.md`、`docs/06-全生命周期覆盖与缺口.md` |
| **NFR-16** | 可观测-指标告警 | `/metrics` 暴露 `hermes_*` 指标；告警规则可离线评估并区分正常/FIRING/非法输入 | 指标族含 `hermes_requests_total`、`hermes_refusals_total`、`hermes_tool_errors_total`、`hermes_sql_latency_ms`、`hermes_request_latency_ms`、`hermes_dead_letters_open`、`hermes_portal_logins_total`、`hermes_portal_active_sessions`、`hermes_up`；`ops/alerts.yml` 7 条；`check_alerts.py` 退出码 0/1/2；Prometheus/Grafana 服务器不部署 | **已实现（证据；Grafana 仅设计）** | CP-05 / OBS-01；`platform/hermes_platform/metrics.py`、`ops/alerts.yml`、`scripts/check_alerts.py`、`docs/runbook-alerts.md`、`docs/evidence/deploy-drill-01.md`、`tests/test_check_alerts.py` |
| **NFR-17** | 可观测-日志链路 | 结构化 JSON 日志含 `request_id`；Copilot 四段 span + `ask.trace` | `route/tool_call/sql_exec/compose` 四段耗时可见；request_id 贯穿响应头/日志/审计 | **已实现（证据）** | BASE-01 / CP-05；`platform/hermes_platform/logging.py`、`services/copilot/hermes_copilot/observability.py`、`docs/06-全生命周期覆盖与缺口.md` |
| **NFR-18** | 工程-CI | 本地一键 CI 门禁覆盖 lint/单测/dbt/E2E/Rust/一致性/契约/安全 | `scripts/ci_local.py` 8 道门禁；`docs/reports/00-index.md` 记本地 CI **8/8 PASS** | **已实现（证据）** | CI-01；`scripts/ci_local.py`、`.github/workflows/ci.yml`、`docs/reports/00-index.md`、`docs/06-全生命周期覆盖与缺口.md` |
| **NFR-19** | 工程-测试完备 | 单元 + 契约/接口 + E2E + 性能 + 独立复测 | 全仓单测 390+ tests OK（`docs/reports/00-index.md`）；`scripts/selftest.py` 22 项（含 dbt 23）PASS；Playwright E2E 6 tests OK；ST-02 独立复测 205 条（158 任务验收条目 + 25 负向实跑 + 22 自测） | **已实现（证据）** | ST-01 / ST-02 / E2E-02 / TST-01 / TST-02；`scripts/selftest.py`、`scripts/run_tests.py`、`docs/qa/acceptance-run-01.md`、`docs/06-全生命周期覆盖与缺口.md` |
| **NFR-20** | 工程-发布 | 版本号、变更日志、发布检查单、tag 规范、依赖/许可清单 | `VERSION` 0.1.0；`CHANGELOG.md`；`docs/release-checklist.md` 26 检查项；tag 尚未打（发布时执行，`docs/06` 已注明） | **已实现（证据，tag TODO）** | REL-01；`VERSION`、`CHANGELOG.md`、`docs/release-checklist.md`、`docs/06-全生命周期覆盖与缺口.md` |
| **NFR-21** | 合规/隐私 | GPLv3 上游隔离；密钥/真实凭据不入库；演示只用公开/合成数据；合规需求逐项有矩阵 | 仓库安全基线 0 高危；D1 上游代码不进主仓；`docs/qa/security-baseline-01.md`；合规矩阵 SDLC-03 产出（W8 同波） | **已实现（证据，合规矩阵 SDLC-03 待建同波）** | AU-05 / SEC-01 / SDLC-03；`contrib/deepgliss/README.md`、`docs/qa/security-baseline-01.md`、`docs/00-整合总览.md`、`tasks/briefs/SDLC-03.md` |
| **NFR-22** | 可移植/运维 | 本地可一键跑；环境参数化；已知部署缺口如实登记 | `docker compose` + WSL2 演练通过；缺口：无 Caddyfile（HTTPS/反代 TODO）、portal 业务库仍 SQLite（postgres 仅基础设施起停）、MariaDB 恢复模式未演练 | **已实现（证据，含 TODO）** | DEP-01 / PT-05 / PT-06；`docs/evidence/deploy-drill-01.md`、`docs/06-全生命周期覆盖与缺口.md`、`docs/qa/defects-01.md` §5、`docker-compose.yml` |
| **NFR-23** | 可用性-限流配额 | 按 API key/用户/组织维度限流、配额与熔断 | 生产级统一限流/熔断/配额未接入（review 记 L-01 限流未接）；仅本地 `RateLimiter` 组件 | **待建（SDLC-06 设计；实现 TODO）** | 现状 `platform/hermes_platform/retry.py`、`docs/qa/defects-01.md`（L-01）；`tasks/briefs/SDLC-06.md`（`design/infrastructure/api-gateway.md`） |

## 4. 验收

### 4.1 验收总口径

- **分层验收**：单元/契约测试（随代码 + 独立套件）→ 接口/黑盒验收 → E2E（Playwright/浏览器）→ 性能基准 → 安全负向 → 部署/回滚/备份/告警演练 → 文档门禁（`scripts/check_sdlc.py`）。
- **通过条件**：每条「已实现（证据）」需求必须能追到仓库内证据路径，且 Hermes 复跑对应命令得到同一结论；「待建（任务号）」需求不参与本轮通过判定，其验收标准见 §4.3，未实现前不得标通过。
- **证据来源声明**：本文引用的通过数与耗时均摘自仓库既有报告（`docs/reports/00-index.md`、`docs/qa/`、`docs/evidence/`、`docs/06-全生命周期覆盖与缺口.md`）；本任务（SDLC-05）泳道为文档，不重跑业务测试，验证命令由 Hermes 复跑（见 §4.2 AC-15）。

### 4.2 已交付能力验收矩阵

| AC-ID | 验收对象 | 验收标准（可核对） | 验证方式 / 命令 | 当前状态与证据 |
|---|---|---|---|---|
| **AC-01** | 需求→任务→验收→证据追溯 | 45 个任务全部可追溯，无孤立任务 | `D:/python/python.exe scripts/traceability.py`；对照 `docs/traceability.md` | **通过（证据）**：`docs/06-全生命周期覆盖与缺口.md` 记 45/45；`docs/traceability.md` 总体 45/45 |
| **AC-02** | 全仓单元测试 | 全仓 unittest 通过 | `D:/python/python.exe scripts/run_tests.py` | **通过（证据）**：`docs/reports/00-index.md` 记全仓 390+ tests OK；`docs/06-全生命周期覆盖与缺口.md` |
| **AC-03** | 自测总入口 | 每服务冒烟 + dbt 全部 PASS | `D:/python/python.exe scripts/selftest.py` | **通过（证据）**：`docs/06-全生命周期覆盖与缺口.md` 记 22 项（含 dbt 23）PASS；`docs/reports/00-index.md` |
| **AC-04** | 本地 CI 门禁 | ruff / 单测 / dbt / E2E / Rust / 一致性 / 契约 / 安全全绿 | `D:/python/python.exe scripts/ci_local.py` | **通过（证据）**：`docs/reports/00-index.md` 记本地 CI 8/8 PASS；`scripts/ci_local.py`、`docs/06-全生命周期覆盖与缺口.md`（CI-01） |
| **AC-05** | 数据线黑盒验收 | ingest API + warehouse 幂等/口径断言全绿 | `D:/python/python.exe -m unittest discover -s tests/acceptance/data -v` | **通过（证据）**：`docs/06-全生命周期覆盖与缺口.md` 记 TST-01 26 tests OK；`tests/acceptance/data/` |
| **AC-06** | 安全负向验收 | 越权矩阵 × SQL 注入/多语句 × 回调重放幂等 × 无证据拒答 | `D:/python/python.exe -m unittest discover -s tests/acceptance/security -v` | **通过（证据）**：`docs/06-全生命周期覆盖与缺口.md` 记 TST-02 140 tests OK（124 RBAC 格 + 注入 6 + 重放 4 + 拒答 6）；`tests/acceptance/security/` |
| **AC-07** | 性能与回归基准 | `/ask` P95 < 3 s、看板筛选 P95 < 2 s、音频单文件 < 10 s、Rust 不回退 | `D:/python/python.exe tests/perf/bench.py --json` | **通过（证据）**：`docs/qa/perf-baseline-01.md` 复跑 `/ask` 64.57 ms、看板 17.89 ms、音频 584.1 ms、cargo 59 tests exit 0 |
| **AC-08** | D2 音频独立验收 | 10 样本回归 + schema 100% + 100 文件压测 + 失败隔离/阈值告警 | `cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regression/out --stress 100` | **通过（证据）**：`docs/qa/d2-audio-regression.md` 记 10/10 PASS、stress 100 ok=100、总耗时 97.72 s；退出码 4/5 由单测覆盖 |
| **AC-09** | 浏览器 E2E | 控制台 6 条场景 + 截图证据 | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "test_*.py" -v` | **通过（证据）**：`docs/06-全生命周期覆盖与缺口.md` 记 6 tests OK（9.4 s）；`services/audio_analyzer/e2e/test_audio_console_e2e.py`、`docs/evidence/e2e/` |
| **AC-10** | Rust workspace | 库测试全过且不回退（≥ 36） | `cd audio/rust && cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests` | **通过（证据）**：`docs/qa/perf-baseline-01.md` 记 59 tests exit 0；`audio/rust/Cargo.toml` |
| **AC-11** | 部署与回滚演练 | compose up 成功、`/healthz` 200、`/metrics` 可读、切 tag 回滚后健康 | 按 `docs/evidence/deploy-drill-01.md` 步骤复跑（WSL2 Docker Compose） | **通过（证据）**：DEP-01；`docs/evidence/deploy-drill-01.md` 记 postgres healthy、`/metrics` 19 行、`rollback_ms=1955`、`/healthz` 200 |
| **AC-12** | 备份恢复与告警演练 | backup/restore 自检 PASS；`check_alerts.py` 正常 0 / FIRING 1 / 非法输入 2 | `bash services/portal/scripts/backup.sh`、`bash services/portal/scripts/restore.sh`、`D:/python/python.exe scripts/check_alerts.py --metrics <file>` | **通过（证据）**：`docs/06-全生命周期覆盖与缺口.md` 记 restore `SELF-CHECK PASS`（orders=3 audit=8 tokens=1）、告警 rc=0/1/2；`tests/test_check_alerts.py` |
| **AC-13** | 仓库安全基线 | 密钥模式命中 0、`.env` 不入库、跟踪大文件 0；高危 0 | `D:/python/python.exe scripts/audit_repo.py` | **通过（证据，含 1 低危）**：`docs/qa/security-baseline-01.md` 记 0 高危 / 0 中危 / 1 低危（LICENSE 缺失）；SEC-01 |
| **AC-14** | 契约校验 | DES-01…DES-04 契约校验脚本全过 + 权限矩阵与 rbac 枚举一致 | `D:/python/python.exe services/warehouse/contracts/validate_contract.py`、`services/portal/contracts/gen_permission_matrix.py`、`services/copilot/contracts/validate_contract.py`、`services/plugins_kb/contracts/validate_schema.py` | **通过（证据）**：`scripts/ci_local.py` 契约门禁（`docs/06` 记 DES 契约工程化）；`docs/adr/0005-data-model.md`、`0006-store-state-machine.md`、`0007-copilot-contract.md`、`0008-plugins-kb-schema.md`、`0009-audio-metrics.md` |
| **AC-15** | SDLC-05 文档门禁 | 两份文档存在、结构可核对、8 项目/非目标/三节/待建标记齐全 | `D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-05` | **待 Hermes 复跑**：本任务（OpenCode 本机无可用 shell）提交后由 Hermes 执行；结果以复跑输出为准 |
| **AC-16** | 待建能力不误标 | 文档中 OAuth2、多租户 `tenant_id`、计费/billing 均标「待建」且挂 SDLC 任务 | 检索本文 §2 FR-20/21/22、§3 NFR-05/06/23 与 `requirements/mvp-boundary.md` §2 对应行 | **通过（口径）**：三能力均标「待建」，分别挂 SDLC-06 / SDLC-08·07·10 / SDLC-07·08·10 |

### 4.3 待建能力的验收标准（未实现，不得计为通过）

| 待建能力 | 挂接任务（W9 设计 / 后续实现） | 验收标准（实现后适用） | 当前状态 | 现状依据 |
|---|---|---|---|---|
| **OAuth2** | 设计：SDLC-06（`design/infrastructure/auth-oauth2.md`）；实现：TODO（任务板未立实现任务） | ① Authorization Code / Client Credentials 两种流程可签发 JWT；② 资源服务校验签名/过期/受众，401/403 语义正确；③ 生产环境不再信任可伪造的 `X-Hermes-Role`；④ 迁移步骤与双栈期写明并有回滚方案；⑤ 负向用例（过期/篡改/越权）全绿 | **待建（SDLC-06 仅设计）** | 现状 `platform/hermes_platform/rbac.py` + 请求头；`docs/qa/defects-01.md` H-01/H-02 |
| **多租户（`tenant_id`）** | 设计：SDLC-08（B1/B2/C1/C2）、SDLC-07（A1/A2/D1/D2）、SDLC-10（`tenants` 待建表）；实现：TODO | ① 租户标识贯穿数据/查询/审计；② 所有租户域表具备 `tenant_id` 且跨租户读写被拒（403/404）；③ 迁移脚本单列待建表、不混入当前 001_init.sql；④ 至少一组跨租户负向测试全绿 | **待建（SDLC-08/07/10 仅设计）** | `tasks/briefs/SDLC-08.md`、`tasks/briefs/SDLC-07.md`、`tasks/briefs/SDLC-10.md`；当前代码无 `tenant_id` 实现 |
| **计费 / billing** | 设计：SDLC-07（D2 按次/时长/特征计费）、SDLC-08（B2 分成/C1 财务/C2 SaaS）、SDLC-10（`billing_accounts` 待建表）；实现：TODO | ① 租户维度用量计量可追溯；② 配额/限流可执行；③ 账本/账单幂等（同一事件不重复计费）；④ 账单/对账数据可导出；⑤ 不把计费写成已实现 | **待建（SDLC-07/08/10 仅设计）** | `tasks/briefs/SDLC-07.md`、`tasks/briefs/SDLC-08.md`、`tasks/briefs/SDLC-10.md`；当前无计费代码 |
| **统一 API 网关/限流** | 设计：SDLC-06（`design/infrastructure/api-gateway.md`）；实现：TODO | ① 反向代理路径重写与限流头生效；② 按 key/用户/组织限流与现有 `RateLimiter` 行为一致；③ 指标可被 `/metrics` 采集；④ 超限返回约定错误码并有测试 | **待建（SDLC-06 仅设计）** | `tasks/briefs/SDLC-06.md`、`platform/hermes_platform/retry.py`、`docs/qa/defects-01.md` L-01 |

### 4.4 残余缺陷与上线门禁（不通过项，不隐藏）

- `docs/qa/defects-01.md` 记录 CP-06 独立审查 21 条；其中运行时确认未修 **5 条**：H-01（可伪造角色头，建议 P0）、H-03（幂等并发先查后执行，建议 P0）、M-03（`/ask` 先校验后鉴权）、L-02（LIKE 通配未转义）、L-03（路由守卫顺序）；另有 H-02/H-04 等静态确认项。
- 上线门禁：M3 安全合规完成前须关闭 P0（H-01/H-02/H-03/H-04）；其中身份相关 H-01/H-02 纳入 SDLC-06 设计缺口，并发/幂等 H-03 目前**无独立实现任务号（TODO，需 Hermes 决策是否补派）**；证据见 `docs/qa/defects-01.md`、`docs/reviews/review-01.md`。
- 已登记 TODO：无 Caddyfile（HTTPS/反代）、portal 业务库仍 SQLite、MariaDB 备份恢复模式未演练、发布 tag 未打、依赖漏洞扫描（pip-audit/cargo-audit）与第三方许可清单待补（`docs/qa/defects-01.md` §5、`docs/qa/security-baseline-01.md`、`docs/06-全生命周期覆盖与缺口.md`）。

### 4.5 文档门禁与复跑说明

- 本任务验证命令：`D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-05`。
- 本机 OpenCode（免费模型）无可用 shell，**未能自行执行**上述命令；本文所有「通过（证据）」均引用仓库既有报告，不代替 Hermes 复跑；最终以 Hermes 复跑输出为准。
- 反例/非法输入已被既有独立套件覆盖（越权 403、SQL 注入/多语句被拒、回调重放 3 次只发 1 次、无证据拒答、`check_alerts.py` 空/垃圾输入 rc=2、`audio_analyzer` 坏文件失败隔离退出码 5）；证据路径见 §4.2 AC-06/AC-08/AC-12 与 `tests/acceptance/security/`、`docs/qa/acceptance-run-01.md`。
