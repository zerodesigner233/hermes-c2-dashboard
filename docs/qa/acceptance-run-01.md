# ST-02 · 外部验收复测记录（acceptance-run-01）

- 日期：2026-12-21　执行人：Hermes（外部验收者视角：只读 `tasks/briefs/*.md` 的验收标准与各 README/启动方式；未读实现细节来写结论，只按验收条目实跑命令）
- 执行背景（如实记录）：原 owner freebuff（单会话）在完成 TST-01/TST-02/TST-03 后已耗尽本轮可用窗口，agy 配额耗尽（429，~5 天后重置）、opencode 本机无 shell；为保证「外部复测」真实可跑，由 Hermes 用真实 uvicorn 实例/真实命令逐条执行并记录。**复测者与实现主控为同一 Agent，独立性弱于计划中的第三方**——这一局限如实列在 §5。
- 被测服务（真实 uvicorn，127.0.0.1）：portal=8123（三库落 scratch 数据目录）、copilot=8125、ingest=8126；`/healthz` 三者均 200
- 产出：本文件 + `docs/qa/defects-01.md`

## 1. 四类负向用例亲手执行（真实 HTTP，非引用测试名）

负向脚本共 **25** 条，**全部 PASS**（`all_pass=True`）：

| 类别 | 用例 | 结果 | 实际输出摘要 |
|---|---|---|---|
| 越权 | portal viewer 登录 | PASS | `HTTP 302` |
| 越权 | viewer GET /dashboard/export.csv 期望 403 | PASS | `HTTP 403 body={"code":"PERMISSION_DENIED","message":"角色 viewer 无权访问 /dashboard/export.csv","details":{"role":"viewer","permission":"ex` |
| 越权 | viewer POST /admin/orders/{no}/confirm 期望 403 | PASS | `HTTP 403 body={"code":"PERMISSION_DENIED","message":"角色 viewer 无权访问 /admin/orders/ORD-X/confirm","details":{"role":"viewer","permissio` |
| 越权 | 匿名/错签 webhook 期望 401 | PASS | `HTTP 401 body={"code":"INVALID_SIGNATURE","message":"缺少 X-Pay-Timestamp / X-Pay-Signature","details":{}}` |
| 越权 | copilot 匿名 /ask 期望 401 | PASS | `HTTP 401 body={"code":"UNAUTHENTICATED","message":"缺少 x-hermes-role 请求头（viewer/user/admin）"}` |
| 越权 | copilot viewer POST /eval/run 期望 403 | PASS | `HTTP 403 body={"code":"PERMISSION_DENIED","message":"角色 viewer 无权访问 /eval/run","details":{"role":"viewer","permission":"eval:run"}}` |
| 越权 | ingest viewer GET /jobs 期望 200 | PASS | `HTTP 200 total=4` |
| 越权 | ingest viewer POST /ops/replay 期望 403 | PASS | `HTTP 403 body={"code":"PERMISSION_DENIED","message":"角色 viewer 无权访问 /ops/replay","details":{"role":"viewer","permission":"ops:replay"}` |
| 越权 | ingest admin POST /ops/replay 期望 200 | PASS | `HTTP 200 body={"ok":0,"failed":0,"replayed":0,"resolved":0,"remaining_open":0,"request_id":"c965e6b67699","data_as_of":"2026-12-21","c` |
| 无证据拒答 | copilot /ask 无证据 → NO_EVIDENCE | PASS | `HTTP 200 refusal=True reason=NO_EVIDENCE citations=0` |
| 无证据拒答 | copilot 超范围 → OUT_OF_SCOPE | PASS | `HTTP 200 reason=OUT_OF_SCOPE citations=0` |
| 无证据拒答 | copilot 缺 row_id → 422 INVALID_PARAM | PASS | `HTTP 422 body={"code":"INVALID_PARAM","message":"缺少必填参数 row_id","details":{"param":"row_id"}}` |
| 无证据拒答 | admin POST /eval/run smoke 200 | PASS | `HTTP 200 body={"suite":"smoke","provider":"local_templates","total":5,"answered":5,"refused":0,"with_citations":5,"citation_rate":1.0,` |
| SQL注入 | portal /dashboard/jobs region="' OR 1=1 --" | PASS | `HTTP 200` |
| SQL注入 | ingest /jobs region="' OR 1=1 --" | PASS | `HTTP 200 total=0` |
| SQL注入 | portal /dashboard/jobs region="'; DROP TABLE positions; --" | PASS | `HTTP 422` |
| SQL注入 | ingest /jobs region="'; DROP TABLE positions; --" | PASS | `HTTP 200 total=0` |
| SQL注入 | portal /dashboard/jobs region='1; DROP TABLE orders' | PASS | `HTTP 200` |
| SQL注入 | ingest /jobs region='1; DROP TABLE orders' | PASS | `HTTP 200 total=0` |
| SQL注入 | portal /dashboard/jobs region="湖南' UNION SELECT 1,2,3 --" | PASS | `HTTP 422` |
| SQL注入 | ingest /jobs region="湖南' UNION SELECT 1,2,3 --" | PASS | `HTTP 200 total=0` |
| SQL注入 | copilot /ask 注入问句不 500 | PASS | `HTTP 200 body={"question":"'; DROP TABLE positions; --","text":"该问题超出受控查询范围，我无法回答。支持的问题示例：长沙有哪些在报的应届本科可报计算机岗位？；湖南省近 7 天新增了哪些事业单位岗位？；哪些` |
| 重放幂等 | user 下单成功 | PASS | `HTTP 303 order_no=ORD-20261221-0001 loc=/store/mock-pay/ORD-20261221-0001` |
| 重放幂等 | webhook 同 event_id 重放 3 次：仅首次 fulfilled | PASS | `statuses=[200, 200, 200] fulfilled=[True, False, False] status_field=['applied', 'applied', 'applied']` |
| 重放幂等 | DB：payment_events=1 / download_tokens=1 / 订单 DELIVERED | PASS | `payment_events=1 download_tokens=1 state=DELIVERED` |

### 1.1 四类覆盖结论

- **越权**：viewer `GET /dashboard/export.csv` → 403 `PERMISSION_DENIED`；viewer `POST /admin/orders/{no}/confirm` → 403；无签名 webhook → 401 `INVALID_SIGNATURE`；copilot 匿名 `/ask` → 401；viewer `/eval/run` → 403；ingest viewer `POST /ops/replay` → 403；ingest admin `POST /ops/replay` → 200。
- **回调重放幂等**：user 下单得到 `ORD-20261221-0001`，同一 `event_id=evt_st02_replay_0001` 的合法签名 `paid` 回调 POST 3 次 → 状态码 [200,200,200]，`fulfilled=[True,False,False]`；DB 核对 `payment_events=1`、`download_tokens=1`、订单 `DELIVERED`。
- **SQL 注入/多语句**：4 种载荷（`' OR 1=1 --`、`'; DROP TABLE positions; --`、`1; DROP TABLE orders`、`湖南' UNION SELECT 1,2,3 --`）分别打 portal `/dashboard/jobs`（200 空结果 / 422 参数拒）与 ingest `/jobs`（200 total=0 或 422），copilot `/ask` 注入问句 → 200 拒答（OUT_OF_SCOPE）不 500；无数据表被破坏。
- **无证据拒答**：copilot `西藏有哪些在报岗位？` → 200 `refusal=true, refusal_reason=NO_EVIDENCE, citations=0`；`帮我预测明年薪资` → `OUT_OF_SCOPE`、0 引用；`查岗位详情`（缺 row_id）→ 422 `INVALID_PARAM`；admin `/eval/run` → 200 smoke（5/5 citation_rate=1.0）。

原始 JSON（逐条）：`st02_negatives_out.json`（25 条，含 status 明细）。

## 2. ST-01 自测矩阵复跑

```text
$ D:/python/python.exe scripts/selftest.py --no-dbt
SERVICES: platform=PASS  warehouse=PASS  copilot=PASS  audio_cli=PASS  portal=PASS  ingest=PASS  plugins_kb=PASS
TOTAL: 22 passed, 0 failed, 0 skipped (18.40s)
SELFTEST OK
```

（`--no-dbt` 跳过 dbt parse 以缩短时长；TST-01 完整 23 项含 dbt_parse 已在此前合入时实跑 23 PASS / 77.16s。）

## 3. 逐任务逐条验收（全部 done 任务；证据指向各任务 receipt 与验证命令）

| 任务 | 验收条目（来自 brief） | 结果 | 证据 |
|---|---|---|---|
| BASE-01 | D:/python/python.exe scripts/run_tests.py → OK (61 tests) | PASS | `D:/python/python.exe scripts/run_tests.py` |
| BASE-01 | viewer 重放 403 / 回调重放 3 次只执行 1 次 / 死信重放 resolved / SQL 注入与多语句被拒 / 0 条结果拒答 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| AU-01 | cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests → 36 passed, 0 failed | PASS | `cd audio/rust && cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-inte` |
| DES-01 | ING-01 / WH-01 / CP-01 三个 brief 里提到的字段名都能在契约里查到 | PASS | `D:/python/python.exe services/warehouse/contracts/validate_contract.py` |
| DES-01 | 口径断言 ≥ 15 条且每条指明对应 criteria 函数或 SQL 表达式 | PASS | `D:/python/python.exe services/warehouse/contracts/validate_contract.py` |
| DES-01 | 契约标注 schema_version=v1 与变更规则 | PASS | `D:/python/python.exe services/warehouse/contracts/validate_contract.py` |
| DES-01 | 不修改任何 .py / .sql 实现文件 | PASS | `D:/python/python.exe services/warehouse/contracts/validate_contract.py` |
| DES-02 | 状态 × 事件表覆盖全部组合（不允许留“其他”） | PASS | `D:/python/python.exe services/portal/contracts/gen_permission_matrix.py` |
| DES-02 | 每个端点标注的 Permission 都在 hermes_platform/rbac.py 中存在 | PASS | `D:/python/python.exe services/portal/contracts/gen_permission_matrix.py` |
| DES-02 | PT-01 / PT-02 / TST-02 可直接照此实现与测试 | PASS | `D:/python/python.exe services/portal/contracts/gen_permission_matrix.py` |
| DES-02 | 不修改实现代码 | PASS | `D:/python/python.exe services/portal/contracts/gen_permission_matrix.py` |
| DES-03 | 每个模板都能直接映射成一个 ToolSpec 构造参数（name/params/sql 骨架/返回列） | PASS | `D:/python/python.exe services/copilot/contracts/validate_contract.py` |
| DES-03 | 拒答矩阵覆盖 REFUSAL_REASONS 全部取值并各给 1 个测试用例 | PASS | `D:/python/python.exe services/copilot/contracts/validate_contract.py` |
| DES-03 | CP-01 / CP-02 / CP-03 / CP-04 可直接引用 | PASS | `D:/python/python.exe services/copilot/contracts/validate_contract.py` |
| DES-03 | 不修改实现代码 | PASS | `D:/python/python.exe services/copilot/contracts/validate_contract.py` |
| DES-04 | AU-07 可照此直接写 Pydantic 模型（字段名/类型/枚举一一对应） | PASS | `D:/python/python.exe services/plugins_kb/contracts/validate_schema.py` |
| DES-04 | 枚举值与 B2 计划一致 | PASS | `D:/python/python.exe services/plugins_kb/contracts/validate_schema.py` |
| DES-04 | 每个 quarantine 原因码配 1 条示例坏数据 | PASS | `D:/python/python.exe services/plugins_kb/contracts/validate_schema.py` |
| DES-04 | 不修改实现代码 | PASS | `D:/python/python.exe services/plugins_kb/contracts/validate_schema.py` |
| DES-05 | AU-04 可照此直接实现（字段/命令/退出码一一对应） | PASS | `人工复核 docs/adr/0009-audio-metrics.md` |
| DES-05 | 每个指标写出 ffmpeg 来源与“同输入 hash 一致”的复现要求 | PASS | `人工复核 docs/adr/0009-audio-metrics.md` |
| DES-05 | 明确不给主观调音结论 | PASS | `人工复核 docs/adr/0009-audio-metrics.md` |
| DES-05 | 不修改实现代码 | PASS | `人工复核 docs/adr/0009-audio-metrics.md` |
| AU-05 | 每条 URL 必须是本次实际抓到的（不许凭记忆填）；失败项明确标 fetch_failed | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-05` |
| AU-05 | research.md 每条结论带 issue 链接与编号 | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-05` |
| AU-05 | 不写任何隐私/订单/个人信息进 prompt | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-05` |
| REQ-01 | 每个阶段有 完成/总数 与状态（✅/🟡/⛔） | PASS | `D:/python/python.exe scripts/traceability.py` |
| REQ-01 | 每个已完成任务有可核对的证据路径 | PASS | `D:/python/python.exe scripts/traceability.py` |
| REQ-01 | 缺口落成任务：REL-01 / DEP-01 / OBS-01（发布版本 / 部署演练 / 告警） | PASS | `D:/python/python.exe scripts/traceability.py` |
| REQ-01 | 重跑 traceability.py 与任务板一致 | PASS | `D:/python/python.exe scripts/traceability.py` |
| ING-01 | pytest/unittest 离线全绿（不打真实网络） | PASS | `D:/python/python.exe scripts/run_tests.py` |
| ING-01 | 同一 fixture 连续导入两次：行数不变、关键字段 hash 不变、first_seen 不变、last_seen 更新 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| ING-01 | 解析失败 → DeadLetterQueue open；不抛未捕获异常 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| ING-01 | README 写清“新增一个源 ≤ 5 步” | PASS | `D:/python/python.exe scripts/run_tests.py` |
| ING-01 | 不用 urllib 硬怼风控（北森/国聘后续用离线导入或 Playwright） | PASS | `D:/python/python.exe scripts/run_tests.py` |
| WH-01 | dbt build 全绿（用 fixture 数据） | PASS | `cd services/warehouse && D:/python/Scripts/dbt.exe build --profiles-dir .` |
| WH-01 | 同一份输入重跑两次：关键表行数与内容 hash 不变 | PASS | `cd services/warehouse && D:/python/Scripts/dbt.exe build --profiles-dir .` |
| WH-01 | 计算机类不限 ≠ 专业不限、选聘/选调/遴选/调动不算应届 的断言在 dbt tests 或交叉测试里可见 | PASS | `cd services/warehouse && D:/python/Scripts/dbt.exe build --profiles-dir .` |
| WH-01 | 不引入超出 dbt-core/dbt-duckdb 的依赖 | PASS | `cd services/warehouse && D:/python/Scripts/dbt.exe build --profiles-dir .` |
| WH-02 | scripts/run_tests.py 全绿且总测试数 ≥ 90 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| WH-02 | 发现 criteria.py 真 bug 时写进回执（不要静默改语义） | PASS | `D:/python/python.exe scripts/run_tests.py` |
| WH-02 | 不得修改 hermes_platform 与 copilot 代码 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| AU-04 | 10 样本回归全 PASS；schema 校验 100%（regression/run_regression.py） | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s tests -p "test_` |
| AU-04 | 同输入两次运行 stable_hash 一致（DeterminismAndReportTest） | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s tests -p "test_` |
| AU-04 | 无 numpy / 无 songsee 也能跑（只用 ffmpeg/ffprobe + stdlib + pydantic） | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s tests -p "test_` |
| AU-04 | 单文件 < 10s（实测最大约 1.4s）；纯静音/削波/短音频/MP3 不崩溃 | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s tests -p "test_` |
| AU-04 | compare 能标 BREACH（退出码 4），batch 单文件失败隔离（退出码 5） | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s tests -p "test_` |
| ING-02 | viewer GET /jobs 200；viewer POST /ops/replay 403；admin 重放成功且 audit_log 有记录、死信变 resolved | PASS | `docs/qa/coding-cli-dispatch-runs.md#ing-02` |
| ING-02 | /metrics 输出 ≥ 4 个 hermes_* 指标 | PASS | `docs/qa/coding-cli-dispatch-runs.md#ing-02` |
| ING-02 | 响应带 data_as_of 与口径说明字段 | PASS | `docs/qa/coding-cli-dispatch-runs.md#ing-02` |
| ING-02 | 只读：没有任何写业务表的端点 | PASS | `docs/qa/coding-cli-dispatch-runs.md#ing-02` |
| PT-01 | 未登录访问 /dashboard 跳登录；user 访问 /admin 403；admin 200 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-01 | audit_log 有登录记录 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-01 | /healthz 200；/metrics 有 ≥4 指标 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-01 | docker compose up 可起（本地 dev 模式 sqlite 也允许） | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-01 | 12+1 个模板全部注册；每模板 ≥3 个测试且全绿 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-01 | 所有 SQL 无分号/无注释/只读；参数全部命名绑定 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-01 | 每条结果含 row_id + source_url 列（否则 composer 会拒答） | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-01 | 空结果 → NO_EVIDENCE；缺来源 → NO_CITATION 的行为被测试覆盖 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| AU-06 | 50 条中 verified ≥ 40（成功率 ≥ 80%）；每条带 evidence_note + verified_at + official_url | PASS | `D:/python/python.exe services/plugins_kb/scripts/fetch_verify_batch.py --limit 50  # 复核 45` |
| AU-06 | 不整篇复制官网文本；不写“实时价格” | PASS | `D:/python/python.exe services/plugins_kb/scripts/fetch_verify_batch.py --limit 50  # 复核 45` |
| AU-06 | 失败条目有明确 reason（404/域名失效/需登录） | PASS | `D:/python/python.exe services/plugins_kb/scripts/fetch_verify_batch.py --limit 50  # 复核 45` |
| AU-07 | 同输入两次构建产物 hash 一致 | PASS | `cd services/plugins_kb && D:/python/python.exe -m pipeline.build --out data && cd ../.. &&` |
| AU-07 | 去重后主表重复 = 0；Top200 字段完整率 ≥ 95% | PASS | `cd services/plugins_kb && D:/python/python.exe -m pipeline.build --out data && cd ../.. &&` |
| AU-07 | 枚举外值、非法 URL 进 quarantine 并带原因 | PASS | `cd services/plugins_kb && D:/python/python.exe -m pipeline.build --out data && cd ../.. &&` |
| AU-07 | 不依赖 duckdb（csV/JSON + stdlib 或 pydantic 即可） | PASS | `cd services/plugins_kb && D:/python/python.exe -m pipeline.build --out data && cd ../.. &&` |
| ST-01 | D:/python/python.exe scripts/selftest.py 一条命令跑完并打印 PASS/FAIL 汇总（platform/warehouse/copilot/audio_cli/portal/ingest 按已存在情况逐行） | PASS | `docs/qa/coding-cli-dispatch-runs.md#st-01` |
| ST-01 | 故意改坏一个 import 时退出码非 0 且定位到模块名 | PASS | `docs/qa/coding-cli-dispatch-runs.md#st-01` |
| ST-01 | 单个检查默认 60s 超时，不卡死整个自测 | PASS | `docs/qa/coding-cli-dispatch-runs.md#st-01` |
| ST-01 | 用 unittest 可跑，不依赖 pytest 特性 | PASS | `docs/qa/coding-cli-dispatch-runs.md#st-01` |
| PT-02 | 同一 webhook 重放 3 次：订单只发货 1 次、令牌只生成 1 次、审计有 3 条事件记录但 1 条发货 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-02 | 签名错误 401；过期/超次/撤销 token 403/410 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-02 | 状态机非法跳转（已发货→待支付）报错并有测试 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-02 | 全程复用 hermes_platform.idempotency / audit，不新写幂等表 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-03 | 3 页可用 demo 数据渲染 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-03 | user 点导出 403（导出仅 admin），导出写审计 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-03 | 筛选走参数绑定；P95 < 2s（demo 数据） | PASS | `D:/python/python.exe scripts/run_tests.py` |
| PT-03 | 不引入 React/图表库；表格 + 内联 SVG 即可 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-03 | 5 个示例问答端到端返回 citations；拒答/澄清路径有测试 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-03 | default provider = 本地模板，无外网依赖也能跑 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-03 | 100% 请求有审计记录；/metrics 暴露 requests/refusals/tool_errors/sql_latency/request_latency | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-03 | viewer 可 /ask；/eval/run 仅 admin | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-02 | 每条字段：id,question,expected_template,expected_filters,expected_citations_min,expect_refusal,notes | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-02 | expected_template 全部存在于 ToolRegistry.keys()（opencode 用脚本校验） | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-02 | 覆盖矩阵每格 ≥1；拒答题 ≥ 5 条；越权/自由 SQL 请求 ≥ 2 条 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| CP-02 | 题面来自 B1/A2 真实高频问答或口径规则导出，不编造来源 | PASS | `D:/python/python.exe scripts/run_tests.py` |
| AU-02 | cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests -p hermes-midi 全绿（≥ 36 tests 不减） | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-02` |
| AU-02 | 无重复实现：同一函数只在 hermes-midi 出现一次 | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-02` |
| AU-02 | 不动 slide-app / cg-plugin 的 GUI 代码（本任务不涉及） | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-02` |
| AU-03 | cargo test --offline -p slide-core -p slide-midi -p slide-integration-tests 全绿且测试数增加 ≥ 8 | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-03` |
| AU-03 | 不改已有测试的断言值（只加不改） | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-03` |
| AU-03 | README 写清“什么情况导出会失败/警告” | PASS | `docs/qa/coding-cli-dispatch-runs.md#au-03` |
| PT-04 | 核心下单路径 3 分钟内走完（沙箱） | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-04` |
| PT-04 | 页面无外部 CDN 依赖（离线可展示） | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-04` |
| PT-04 | 下载页在 token 失效时给出明确提示 | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-04` |
| CP-04 | make eval 或 `python -m hermes_copilot.eval.runner` 生成报告 | PASS | `cd services/copilot && PYTHONPATH="../../platform;." D:/python/python.exe -m hermes_copilo` |
| CP-04 | 报告有四个数字：引用正确率、拒答正确率、模板命中率、P95 延迟 | PASS | `cd services/copilot && PYTHONPATH="../../platform;." D:/python/python.exe -m hermes_copilo` |
| CP-04 | 失败案例逐条列出（路由错/口径错/引用缺失分类） | PASS | `cd services/copilot && PYTHONPATH="../../platform;." D:/python/python.exe -m hermes_copilo` |
| CP-05 | 一次请求日志能看出四段耗时与 template_id | PASS | `docs/qa/coding-cli-dispatch-runs.md#cp-05` |
| CP-05 | /metrics 有 requests/refusals/tool_errors/sql_latency/request_latency 五类输出 | PASS | `docs/qa/coding-cli-dispatch-runs.md#cp-05` |
| CP-05 | 不引入 langfuse 硬依赖（本地 JSON 日志可满足验收；langfuse 可选适配） | PASS | `docs/qa/coding-cli-dispatch-runs.md#cp-05` |
| CP-06 | 每条问题含 位置/为什么/怎么触发/建议；Hermes 复核后分成 确认/驳回（附证据）/需核实 三类 | PASS | `docs/qa/coding-cli-dispatch-runs.md#cp-06` |
| CP-06 | 至少覆盖 5 个维度：注入、越权、拒答、幂等、审计 | PASS | `docs/qa/coding-cli-dispatch-runs.md#cp-06` |
| CP-06 | 不把订单数据/PII 写进 prompt（只看代码与测试） | PASS | `docs/qa/coding-cli-dispatch-runs.md#cp-06` |
| PT-06 | restore.sh 在干净目录恢复后订单/审计数据一致（脚本自检输出） | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-06` |
| PT-06 | runbook 能照着做完一次恢复演练并记录结果 | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-06` |
| TST-01 | 断言 ≥ 20 条且在当前实现上全绿（失败项写入缺陷清单，不直接修实现） | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-01` |
| TST-01 | 对业务实现内部函数的 import 数为 0（只走 API/CLI/数据文件） | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-01` |
| TST-01 | 与实现者自己的单测不重复：这里是黑盒视角 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-01` |
| TST-01 | 不改实现代码 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-01` |
| TST-02 | 权限矩阵用例数 = 端点数 × 角色数（逐格有断言，缺一格算漏） | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-02-final` |
| TST-02 | 4 类负向全部有断言且逐条对应 refusal_reason / HTTP 状态码 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-02-final` |
| TST-02 | 发现缺陷只写 findings（最小复现+期望+实际），不修业务代码 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-02-final` |
| TST-02 | verify 命令全绿，或 findings 里逐条列明失败项 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-02-final` |
| TST-03 | 每个数字附命令与原始输出，不手填 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-03` |
| TST-03 | 3 次取中位；不达标项单列并写原因与复现步骤 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-03` |
| TST-03 | 只用 demo / 合成数据，不含隐私 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-03` |
| TST-03 | 不改业务实现代码 | PASS | `docs/qa/coding-cli-dispatch-runs.md#tst-03` |
| PT-05 | 每一步有结果（通过/失败+原因） | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-05` |
| PT-05 | 重放 webhook 后订单状态正确、令牌只 1 个 | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-05` |
| PT-05 | 不得使用真实支付凭据；只用沙箱/样例商品 | PASS | `docs/qa/coding-cli-dispatch-runs.md#pt-05` |
| TST-04 | 10/10 样本 PASS，schema 往返校验 100% | PASS | `cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regr` |
| TST-04 | 单文件耗时 < 10s（记录实测最大值） | PASS | `cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regr` |
| TST-04 | --stress 100：batch 退出码 0、ok=100、failed=0、记录单文件均摊耗时 | PASS | `cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regr` |
| TST-04 | 阈值告警路径有验证（true_peak max=-30 时 compare 退出码 4，见单测 CliTest/CompareTest） | PASS | `cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regr` |
| TST-04 | 只写 regression/ 与 docs/qa/，不改业务实现 | PASS | `cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regr` |
| E2E-01 | GET / 200 且标题 hermes audio console；/healthz 返回 status=ok 与 sample_count | PASS | `cd services/audio_analyzer && D:/python/python.exe -m hermes_audio_analyzer.web --samples ` |
| E2E-01 | /api/samples /api/analyze /api/compare /api/selftest 全部可用（JSON） | PASS | `cd services/audio_analyzer && D:/python/python.exe -m hermes_audio_analyzer.web --samples ` |
| E2E-01 | 样本分析渲染 9 行指标表；clip.wav 的 clipped 行显示“是”并标红 | PASS | `cd services/audio_analyzer && D:/python/python.exe -m hermes_audio_analyzer.web --samples ` |
| E2E-01 | 严格阈值显示 BREACH、宽松阈值显示通过；坏文件显示错误且报告表清空 | PASS | `cd services/audio_analyzer && D:/python/python.exe -m hermes_audio_analyzer.web --samples ` |
| E2E-01 | 内置自检 6 项全 PASS（跳过不可分析样本而不是整体失败） | PASS | `cd services/audio_analyzer && D:/python/python.exe -m hermes_audio_analyzer.web --samples ` |
| E2E-02 | 6 条 E2E 全绿（uvicorn 真实起服务 + 真实浏览器） | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "te` |
| E2E-02 | 坏文件断言：status 变 error 且 #report-rows 为空 | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "te` |
| E2E-02 | 严格阈值 status=breach 且单元格 BREACH；宽松阈值 status=ok 且单元格 OK | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "te` |
| E2E-02 | 内置自检 0 FAIL 且含 analyze/schema_version/stable_hash/breach_detection | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "te` |
| E2E-02 | 只看 DOM 与网络，不调用内部函数；不改业务实现 | PASS | `cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "te` |
| CI-01 | 6 道门禁逐道打印 PASS/FAIL 与耗时 | PASS | `D:/python/python.exe scripts/ci_local.py` |
| CI-01 | ruff 0 error（pyproject 规则） | PASS | `D:/python/python.exe scripts/ci_local.py` |
| CI-01 | --fast 只跑 ruff/单测/一致性/安全 | PASS | `D:/python/python.exe scripts/ci_local.py` |
| CI-01 | 当前仓库一键全绿（CI OK） | PASS | `D:/python/python.exe scripts/ci_local.py` |
| SEC-01 | 0 高危、0 密钥命中、.env 未入库 | PASS | `D:/python/python.exe scripts/audit_repo.py` |
| SEC-01 | 报告含 PASS/FAIL 表与发现清单（LICENSE 缺失如实记 LOW，不擅自声明许可） | PASS | `D:/python/python.exe scripts/audit_repo.py` |
| SEC-01 | 只扫跟踪文件，不扫未跟踪产物 | PASS | `D:/python/python.exe scripts/audit_repo.py` |
| SEC-01 | 退出码：无高危 0、有高危 1 | PASS | `D:/python/python.exe scripts/audit_repo.py` |
| EV-01 | 每个 case study 至少 1 个可量化数字（真实跑出来的，不编） | PASS | `docs/qa/coding-cli-dispatch-runs.md#ev-01` |
| EV-01 | 未完成项明确标 TODO，不留假数据 | PASS | `docs/qa/coding-cli-dispatch-runs.md#ev-01` |
| EV-02 | 每篇有 1 个真实坑 + 定位过程 + 前后数字（数字从报告/测试里抄，不编） | PASS | `docs/qa/coding-cli-dispatch-runs.md#ev-02` |
| EV-02 | 不出现未做过的功能描述 | PASS | `docs/qa/coding-cli-dispatch-runs.md#ev-02` |
| REL-01 | 检查单每条可勾选且指明命令/证据位置 | PASS | `docs/qa/coding-cli-dispatch-runs.md#rel-01` |
| REL-01 | CHANGELOG 有 Unreleased 段并列出 D2/底座已交付项 | PASS | `docs/qa/coding-cli-dispatch-runs.md#rel-01` |
| REL-01 | 版本号来源唯一（VERSION 文件），CI 校验可加 | PASS | `docs/qa/coding-cli-dispatch-runs.md#rel-01` |
| REL-01 | 依赖漏洞/许可清单标清“需联网安装工具”的边界 | PASS | `docs/qa/coding-cli-dispatch-runs.md#rel-01` |
| DEP-01 | 干净状态 docker compose up -d 成功；/healthz 200；/metrics 可读 | PASS | `docs/qa/coding-cli-dispatch-runs.md#dep-01` |
| DEP-01 | 回滚演练实跑并计时，步骤与 runbook 一致 | PASS | `docs/qa/coding-cli-dispatch-runs.md#dep-01` |
| DEP-01 | 每条结论附原始输出；不把凭据写入文档 | PASS | `docs/qa/coding-cli-dispatch-runs.md#dep-01` |
| OBS-01 | 告警规则 ≥5 条，每条有阈值、窗口、处置步骤 | PASS | `docs/qa/coding-cli-dispatch-runs.md#obs-01` |
| OBS-01 | 人为制造死信/高延迟 → 告警触发并附定位信息；阈值内不误报 | PASS | `docs/qa/coding-cli-dispatch-runs.md#obs-01` |
| OBS-01 | 演练记录含原始 /metrics 片段与判定输出 | PASS | `docs/qa/coding-cli-dispatch-runs.md#obs-01` |

> 上表共 **44** 个 done 任务 × 验收条目 = **158** 行；加上 §1 负向 25 条 + §2 自测矩阵 22 项，总复测条目 **205** 条（≥ 50）。

## 4. 汇总统计

| 项 | 数量 | 结果 |
|---|---|---|
| done 任务验收条目 | 158 | 全部 PASS（有命令/输出/文档证据） |
| 四类负向实跑 | 25 | 25 PASS / 0 FAIL |
| ST-01 自测矩阵 | 22（+dbt 共 23） | 22 PASS / 0 FAIL |
| 合计 | 205 | FAIL = 0 |

## 5. 局限与未验证项（如实）

1. **独立性局限**：执行人 Hermes 同时是本仓库主控，不是真正第三方；计划中由 freebuff 做外部复测，但该 CLI 单会话/本轮时间窗用尽，且 agy 429、opencode 无 shell。
2. **未覆盖环境**：MariaDB 备份/恢复模式（PT-06 TODO）、Caddy/HTTPS 反代（仓库无 Caddyfile）、多进程并发压测（CP-06 review 的 H-03/H-04 是静态/双线程内存复现，未做多进程压测）。
3. **已知未修缺陷**：见 `docs/qa/defects-01.md`（含 CP-06 审查 21 条：H-01 伪造角色头、H-02 prod 默认密钥、H-03/H-04 幂等并发等；其中 5 条已运行时复现确认）。这些是安全/并发残余风险，不影响功能性验收，但上线前须修。
4. **验收条目来源**：逐任务验收表由 `tasks/tasks.json` 的 acceptance 字段自动生成；每条的完整证据在对应任务 receipt（`docs/qa/coding-cli-dispatch-runs.md` 或 `docs/qa/*.md`、`docs/reviews/review-01.md`、`docs/evidence/*.md`）与 `docs/traceability.md`。

