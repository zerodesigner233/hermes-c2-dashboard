# hermes 追溯矩阵（自动生成，源：tasks/tasks.json）

生成命令：`D:/python/python.exe scripts/traceability.py`（改了任务板或状态后重跑）

## 一、全生命周期覆盖（阶段 → 任务 → 完成度）

| 生命周期阶段 | 任务（完成/总数） | 已完成的 | 状态 |
|---|---|---|---|
| 1 需求与追溯 | 1/1（REQ-01） | REQ-01 | ✅ 已闭环 |
| 2 架构与契约设计 | 7/7（BASE-01, AU-01, DES-01, DES-02, DES-03, DES-04, DES-05） | BASE-01, AU-01, DES-01, DES-02, DES-03, DES-04, DES-05 | ✅ 已闭环 |
| 3 开发实现 | 15/15（ING-01, WH-01, AU-04, ING-02, PT-01, CP-01, AU-07, PT-02, PT-03, CP-03, AU-02, PT-04, CP-05, PT-06, OBS-01） | ING-01, WH-01, AU-04, ING-02, PT-01, CP-01, AU-07, PT-02, PT-03, CP-03, AU-02, PT-04, CP-05, PT-06, OBS-01 | ✅ 已闭环 |
| 4 单元测试（随代码交付） | 3/3（WH-02, AU-03, ST-01） | WH-02, AU-03, ST-01 | ✅ 已闭环 |
| 5 接口 / 契约测试 | 4/4（TST-01, TST-02, CP-02, CP-04） | TST-01, TST-02, CP-02, CP-04 | ✅ 已闭环 |
| 6 E2E / 界面测试 | 2/2（E2E-02, PT-05） | E2E-02, PT-05 | ✅ 已闭环 |
| 7 性能与基准 | 2/2（TST-03, TST-04） | TST-03, TST-04 | ✅ 已闭环 |
| 8 安全与合规 | 2/2（SEC-01, TST-02） | SEC-01, TST-02 | ✅ 已闭环 |
| 9 CI 构建门禁 | 1/1（CI-01） | CI-01 | ✅ 已闭环 |
| 10 发布与版本 | 1/1（REL-01） | REL-01 | ✅ 已闭环 |
| 11 部署与回滚 | 2/2（DEP-01, PT-05） | DEP-01, PT-05 | ✅ 已闭环 |
| 12 运维 / 备份恢复 | 1/1（PT-06） | PT-06 | ✅ 已闭环 |
| 13 可观测与告警 | 2/2（CP-05, OBS-01） | CP-05, OBS-01 | ✅ 已闭环 |
| 14 文档与证据 | 4/4（AU-05, AU-06, EV-01, EV-02） | AU-05, AU-06, EV-01, EV-02 | ✅ 已闭环 |
| 15 独立审查与复测 | 2/2（CP-06, ST-02） | CP-06, ST-02 | ✅ 已闭环 |

总体：**56/56** 完成（100%）。按负责人：{'hermes': 2, 'antigravity': 15, 'opencode': 21, 'freebuff': 18}；按泳道：{'dev': 19, 'design': 11, 'docs': 11, 'test': 15}。

## 二、任务追溯表（任务 → 负责人 → 验证命令 → 证据）

| ID | 阶段/泳道 | 负责人 | 波次 | 状态 | 任务 | 验证命令 | 已完成证据 |
|---|---|---|---|---|---|---|---|
| BASE-01 | dev | hermes | W0 | done | P0 共享底座：hermes_platform + 口径规则 + 受控问答内核 | `D:/python/python.exe scripts/run_tests.py` | scripts/run_tests.py → 61 tests OK；platform/README.md |
| AU-01 | dev | hermes | W0 | done | Rust 单 workspace 合并（sonar-slide + chordglide） | `cd audio/rust && cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests` | audio/rust cargo test → 36 passed |
| DES-01 | design | antigravity | W1 | done | 数据模型与口径契约（stg/mart 表结构 + 字段字典 + 幂等键 + dbt tests 清单） | `D:/python/python.exe services/warehouse/contracts/validate_contract.py` | — |
| DES-02 | design | antigravity | W1 | done | 交易闭环与权限设计（订单状态机×事件表、回调幂等时序、下载令牌规则、端点权限矩阵） | `D:/python/python.exe services/portal/contracts/gen_permission_matrix.py` | — |
| DES-03 | design | antigravity | W1 | done | Copilot 工具契约与拒答矩阵（T01–T12 参数/返回列、A2 FTS 分段与索引、路由规则表、拒答矩阵、评测口径） | `D:/python/python.exe services/copilot/contracts/validate_contract.py` | — |
| DES-04 | design | opencode | W1 | done | 插件知识库 schema 与质量门禁设计（字段/枚举/quarantine 原因码/完整率定义/manifest） | `D:/python/python.exe services/plugins_kb/contracts/validate_schema.py` | — |
| DES-05 | design | antigravity | W1 | done | 音频分析指标口径与报告 schema 设计（LUFS/峰值近似/静音/阈值/CLI 退出码） | `人工复核 docs/adr/0009-audio-metrics.md（契约 schema 由 AudioReport.model_json_schema() 生成）` | docs/adr/0009-audio-metrics.md；services/audio_analyzer/contracts/report.schema.json |
| AU-05 | docs | freebuff | W1 | done | DeepGliss 上游 issue 调研 + B2 官网证据源清单 | `人工抽查 5 条 URL 可打开且与插件对应` | — |
| REQ-01 | docs | opencode | W1 | done | 全生命周期覆盖核对 + 追溯矩阵（需求→任务→验收→证据） | `D:/python/python.exe scripts/traceability.py` | docs/traceability.md（本文件）；docs/06-全生命周期覆盖与缺口.md |
| ING-01 | dev | antigravity | W1 | done | 采集框架 + qgsydw 适配器迁移（fixtures 离线可测） | `D:/python/python.exe scripts/run_tests.py` | — |
| WH-01 | dev | antigravity | W1 | done | dbt 分层模型（stg / mart）+ schema tests（DuckDB） | `cd services/warehouse && D:/python/Scripts/dbt.exe build --profiles-dir .` | — |
| WH-02 | test | opencode | W1 | done | 口径回归用例补到 30 条 + 数据字典 | `D:/python/python.exe scripts/run_tests.py` | — |
| AU-04 | dev | opencode | W1 | done | audio_analyzer CLI：probe + 响度/峰值 + JSON/Markdown 报告 | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s tests -p "test_*.py" -t .` | services/audio_analyzer 37 tests；regression 10/10 PASS |
| ING-02 | dev | opencode | W2 | done | 只读 API（/jobs /stats /reports/latest）+ 死信重放端点（RBAC+审计） | `D:/python/python.exe scripts/run_tests.py` | — |
| PT-01 | dev | antigravity | W2 | done | portal 骨架：FastAPI+Jinja2+HTMX + 会话/RBAC/审计/healthz/metrics | `D:/python/python.exe scripts/run_tests.py` | — |
| CP-01 | dev | antigravity | W2 | done | Copilot 工具模板 T01–T12 + A2 FTS 检索模板（走同一 ToolSpec） | `D:/python/python.exe scripts/run_tests.py` | — |
| AU-06 | docs | freebuff | W2 | done | B2 插件官网复核批次（Top 50 效果器，browser-use） | `D:/python/python.exe services/plugins_kb/scripts/fetch_verify_batch.py --limit 50  # 复核 45/50；抽查见 docs/qa/au06-batch-a-verification.md` | — |
| AU-07 | dev | opencode | W2 | done | B2 清洗 pipeline：Pydantic schema + 去重 + quarantine + manifest hash | `cd services/plugins_kb && D:/python/python.exe -m pipeline.build --out data && cd ../.. && D:/python/python.exe scripts/run_tests.py` | — |
| ST-01 | test | antigravity | W2 | done | 自测总入口 scripts/selftest.py + 每服务冒烟矩阵 | `D:/python/python.exe scripts/selftest.py` | — |
| PT-02 | dev | antigravity | W3 | done | C1 交易核心：订单状态机 + 支付回调验签幂等 + 下载令牌 | `D:/python/python.exe scripts/run_tests.py` | — |
| PT-03 | dev | antigravity | W3 | done | C2 看板 3 页（总览 / 岗位筛选 HTMX / 口径说明）接 B1 mart | `D:/python/python.exe scripts/run_tests.py` | — |
| CP-03 | dev | antigravity | W3 | done | 统一问答 API（/ask /tools /eval/run）+ 规则 Router + 缺槽位追问 | `D:/python/python.exe scripts/run_tests.py` | — |
| CP-02 | test | freebuff | W3 | done | golden_30（结构化）+ golden_20（原文）评测集起草 | `D:/python/python.exe scripts/run_tests.py` | — |
| AU-02 | dev | antigravity | W3 | done | 抽公共 crate hermes-midi（sonar-slide 与 chordglide 共享） | `cd audio/rust && cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests -p hermes-midi` | — |
| AU-03 | test | opencode | W3 | done | sonar-slide 测试补齐 + 使用文档 + 导出风险用例 | `cd audio/rust && cargo test --offline -p slide-core -p slide-midi -p slide-integration-tests` | — |
| PT-04 | dev | antigravity | W4 | done | portal 前台页面：作品/商品/下单/下载 + 移动端可读 | `人工 + PT-05 浏览器验收` | — |
| CP-04 | test | opencode | W4 | done | eval runner + 报告（引用正确率/拒答正确率/模板命中率/P95） | `cd services/copilot && PYTHONPATH="../../platform;." D:/python/python.exe -m hermes_copilot.eval.runner` | — |
| CP-05 | dev | opencode | W4 | done | 可观测接入：/metrics 标准指标 + trace span + 审计字段规范 | `D:/python/python.exe scripts/run_tests.py` | — |
| CP-06 | test | opencode | W4 | done | 独立代码审查（/review）：受控 Agent 安全边界与幂等逻辑 | `人工复核清单` | — |
| PT-06 | dev | opencode | W4 | done | 备份恢复脚本 + 部署 runbook | `bash services/portal/scripts/backup.sh && bash services/portal/scripts/restore.sh（演练记录贴回执）` | — |
| TST-01 | test | freebuff | W6 | done | 数据线黑盒验收套件（ingest API + warehouse 幂等/口径，独立于实现） | `D:/python/python.exe -m unittest discover -s tests/acceptance/data -v` | — |
| TST-02 | test | freebuff | W6 | done | 安全负向验收套件（越权矩阵 × SQL 注入/多语句 × 回调重放幂等 × 无证据拒答） | `D:/python/python.exe -m unittest discover -s tests/acceptance/security -v` | — |
| TST-03 | test | freebuff | W6 | done | 性能与回归基准（copilot/看板 P95 + 音频 10 样本 + Rust 36 tests 不回退） | `D:/python/python.exe tests/perf/bench.py --json` | — |
| PT-05 | test | freebuff | W5 | done | 部署 + 浏览器验收（browser-use 走下单→支付→下载） | `docs/evidence/portal-e2e.md 人工复核` | — |
| ST-02 | test | freebuff | W5 | done | 独立复测：按 brief 验收标准逐条跑（不看实现）+ 负向用例 | `人工复核 docs/qa/acceptance-run-01.md` | — |
| TST-04 | test | freebuff | W6 | done | D2 audio_analyzer 独立验收：10 样本回归 + 失败隔离/阈值告警 + 100 文件批处理压测 | `cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regression/out` | docs/qa/d2-audio-regression.md（10/10 + stress 100：97.72s, ok=100） |
| E2E-01 | dev | opencode | W6 | done | audio_analyzer 内置 Web 控制台 + 内置自检（软件内直接测试入口） | `cd services/audio_analyzer && D:/python/python.exe -m hermes_audio_analyzer.web --samples regression/out/samples --port 8765（再由 E2E-02 自动验证）` | services/audio_analyzer/hermes_audio_analyzer/web/（控制台 + /api/selftest 内置自检） |
| E2E-02 | test | freebuff | W6 | done | Playwright 浏览器 E2E：控制台 6 条场景 + 截图证据 | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "test_*.py" -v` | services/audio_analyzer/e2e/test_audio_console_e2e.py（6 tests Pass）；docs/evidence/e2e/*.png |
| CI-01 | dev | opencode | W6 | done | 本地 CI 门禁 scripts/ci_local.py（ruff/单测/E2E/Rust/一致性/安全 6 道） | `D:/python/python.exe scripts/ci_local.py` | scripts/ci_local.py（ruff / 单测 / E2E / Rust / 一致性 / 安全 6 道门禁） |
| SEC-01 | test | freebuff | W6 | done | 仓库安全基线扫描（密钥模式 / .env 入库 / 大文件 / LICENSE 缺失） | `D:/python/python.exe scripts/audit_repo.py` | docs/qa/security-baseline-01.md（0 高危；LICENSE 缺失为 LOW） |
| EV-01 | docs | freebuff | W5 | done | 对外证据包统一模板：每模块 README + 一页 case study 骨架 | `人工复核（Hermes 逐篇检查数字来源）` | — |
| EV-02 | docs | freebuff | W5 | done | 技术博客草稿 3 篇（B1 三道坎 / A1 受控 Agent / D1 canDo） | `人工复核` | — |
| REL-01 | docs | opencode | W7 | done | 发布与版本管理（VERSION + CHANGELOG + 发布检查单 + tag 规范 + 依赖/许可清单） | `人工复核 docs/release-checklist.md` | — |
| DEP-01 | test | freebuff | W7 | done | 部署演练：WSL docker compose up（portal+postgres）+ /healthz + 回滚演练 | `人工复核 docs/evidence/deploy-drill-01.md` | — |
| OBS-01 | dev | antigravity | W7 | done | 告警阈值与值班手册（/metrics 阈值 + 死信积压告警 + 告警演练） | `D:/python/python.exe scripts/check_alerts.py --metrics <file>` | — |
| SDLC-01 | docs | freebuff | W8 | done | 商业价值评估 + 优先级矩阵 | `D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-01` | — |
| SDLC-02 | docs | opencode | W8 | done | 用户画像（8 项目 × 3 组） | `D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-02` | — |
| SDLC-03 | docs | opencode | W8 | done | 合规需求矩阵 | `D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-03` | — |
| SDLC-04 | docs | freebuff | W8 | done | 风险登记册 | `D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-04` | — |
| SDLC-05 | docs | opencode | W8 | done | MVP 边界确认 + 企业级需求规格 | `D:/python/python.exe scripts/check_sdlc.py --wave W8 --task SDLC-05` | — |
| SDLC-06 | design | freebuff | W9 | done | 统一基础设施设计（对齐现状的四段式） | `D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-06` | — |
| SDLC-07 | design | opencode | W9 | done | A1/A2/D1/D2 子系统设计（对齐既有契约） | `D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-07` | — |
| SDLC-08 | design | freebuff | W9 | done | B1/B2/C1/C2 子系统设计（对齐既有契约） | `D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-08` | — |
| SDLC-09 | design | opencode | W9 | done | OpenAPI 3.0 汇总（仅现有端点） | `D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-09` | — |
| SDLC-10 | design | opencode | W9 | done | 数据库 ER 与纯 SQL 迁移脚本设计 | `D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-10` | — |
| SDLC-11 | design | opencode | W9 | done | 可观测性设计（指标/日志/链路/告警口径） | `D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-11` | — |

## 三、覆盖说明

- 需求阶段：`REQ-01` 产出本追溯矩阵 + `docs/06-全生命周期覆盖与缺口.md`；原始需求来自 `D:/xiangmu` 的 8 份计划（已整合进 `docs/01-功能综合对照表.md`）。
- 设计阶段：`DES-01…05` 是 5 份契约（数据模型 / 交易状态机与权限 / Copilot 契约 / 知识库 schema / 音频指标）；`BASE-01`/`AU-01` 是已完成的底座设计落地。
- 测试阶段分四层：单元（随代码）、接口/契约（TST-01/02）、E2E（E2E-02 Playwright + PT-05 浏览器 e2e）、性能（TST-03/04）+ 独立复测（ST-02）。
- 运维阶段：CI 本地门禁 `script/ci_local.py`（已实现）、备份恢复 `PT-06`、部署演练 `DEP-01`、告警 `OBS-01`、发布版本 `REL-01`（后四项待做）。
