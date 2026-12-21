# ST-02 · 缺陷清单（defects-01）

- 日期：2026-12-21　整理：Hermes（基于 CP-06 独立审查 + 验收复测期间实际复现/修复记录）
- 状态口径：**已修复** = 修复 commit 已入 main 且有复测；**未修** = 已记录待排期（含安全残余风险）；**流程返工** = 交付质量事件，未进入产品代码。

## 1. 验收期间已修复缺陷（有 commit 与复测证据）

| ID | 缺陷 | 最小复现 | 期望 | 实际（修复前） | 状态 |
|---|---|---|---|---|---|
| D-01 | PT-06 `backup.sh`/`restore.sh` 的 `sqlite_table_fingerprint` 用字符串下标取 tuple 行 | `bash services/portal/scripts/backup.sh` | 备份成功 | `ERROR: 读取表失败 portal_store.sqlite3:users: tuple indices must be integers or slices, not str`（exit 1） | **已修复**（`[list(row) for row in rows]`；backup exit 0 / restore `SELF-CHECK PASS`，commit `580531e`） |
| D-02 | TST-03 `bench.py` 的 copilot /ask 基准未带角色头，测的是 401 路径 | 原 `tests/perf/bench.py`（无 header 调 /ask） | 断言 200 并测真实 /ask | 状态 401、延迟仅 3–5ms 被当 P95 写入报告 | **已修复**（加 `x-hermes-role: viewer` + 15 样本 + 逐次断言 200；Hermes 复跑 P95=64.57ms `status_ok=true`） |
| D-03 | TST-03 portal 基准“未认证”请求实际携带 cookie | 原 bench 先 `cookies.set` 再测 unauth | 未认证 401/302 | unauth 也 200 | **已修复**（先测未认证 401，再带 cookie 10 次取 P95=17.89ms） |
| D-04 | EV-01/EV-02 文档引用了旧状态/错误数字 | c1.md 写“全仓 377 tests OK”而 worker 实跑 360；d1/a1 写 AU-05/CP-05 “未做” | 数字与状态与 main 一致 | 过期数字与 TODO | **已修复**（commit `e37e6e8` 及后续） |
| D-05 | OBS-01 `alerts.yml` 注释称 ING-02/CP-05 “尚在 todo” | 读 `ops/alerts.yml` 顶部 | 注释与事实一致 | 过期注释 | **已修复**（commit `33c1a88`） |

## 2. 已运行时复现确认、尚未修复（CP-06 审查重点，安全/并发残余风险）

| ID | 缺陷 | 最小复现（Hermes 已实跑） | 期望 | 实际 | 状态 |
|---|---|---|---|---|---|
| H-01 | Copilot 仅凭可伪造 `X-Hermes-Role` 头鉴权 | 无头 `POST /eval/run` → 401；带 `x-hermes-role: admin` → **200** | 生产应校验会话/网关可信身份，头仅 dev 可模拟 | 任意调用方自封 admin 可调 /eval/run /metrics /ask | **未修**（建议 P0） |
| H-03 | `IdempotencyStore.run_once` 先查后执行、锁在 fn 前释放 | 两线程 barrier 并发 `run_once("pay:X", fn)`，fn 内 Barrier(2) | fn 只执行 1 次 | **fn 执行 2 次**；后写者读 JSON 结果抛 `TypeError: the JSON object must be str... not dict` | **未修**（建议 P0：DB 原子 claim） |
| M-03 | `/ask` 请求体校验先于鉴权，匿名非法 body 返回 422 | 匿名 `POST /ask {"question": ""}` | 401 UNAUTHENTICATED | **422** FastAPI 默认 `{"detail":[...]}`（非 INVALID_PARAM 信封，无 ask.error 审计） | **未修** |
| L-02 | T07 `LIKE` 通配符未转义（参数已绑定，非 SQLi） | `ReadOnlyExecutor.execute(T07, {"keyword": "%"})` | 0 行或字面量 | 返回 **8 行**（demo 全部在报岗位） | **未修**（低危） |
| L-03 | Router 危险/自由 SQL 守卫在规则 1/2 之后且清单不全 | `route("执行 SELECT 查询岗位")` → clarify=True；`route("删除公告原文里的内容")` → T13 | 均 OUT_OF_SCOPE | 前者 CLARIFY、后者进 T13 | **未修**（低危） |

## 3. CP-06 独立审查其余 16 条（静态确认，未修，详见 docs/reviews/review-01.md §9）

H-02（prod 默认账号/密钥/非 Secure cookie 未 fail-fast）、H-04（回调事务外读订单 + UPDATE 无状态条件，并发可覆盖终态）、M-01（默认 `:memory:` 持久化缺口；portal `app:app` 只接审计库）、M-02（500 绕过 api.request 审计/指标）、M-04（T09 混合空 source_url 仍作答 + row_ids/source_urls 错位）、M-05（mock-pay 自助确认 prod 未关闭）、M-06（event_id 静默截断 80、幂等键不绑定订单/金额）、M-07（审计与业务事务非原子、被拒回调仍写 payment.received）、M-08（令牌 validate 与消费非原子、失败下载先扣次数）、L-01（限流未接）、L-04（T10 row_id 未校验 16hex）、L-05（/eval/run 共用 request_id 污染指标/审计）、L-06（登出无服务端撤销）、L-07（回调先全量读 body 再查 64KB、amount 无上界、payload 整包落库）、L-08（订单号 COUNT+1 并发撞主键）、L-09（指标 path 原始路径高基数）。

建议修复顺序：P0 H-01/H-02/H-03/H-04 → P1 M-01/M-05/M-07/M-08 → P2 其余（见 `docs/reviews/review-01.md` §9.4）。

## 4. 流程返工事件（交付质量，不进入产品代码）

- F-01：TST-02 freebuff 首轮交付为占位 stub（`assertTrue(False)`，自测 37 failures）→ 打回，改 opencode 重写（后 140 tests OK，merge 并入）；首轮回执存档 `logs/TST-02-receipt-freebuff-rejected.md`。
- F-02：TST-01 freebuff 把文件写到主仓而非 worktree，且 `.gitignore` 的 `data/` 规则把 `tests/acceptance/data/` 整个忽略 → Hermes 迁回 worktree 并给 `.gitignore` 加 `!tests/acceptance/data/` 例外，修 2 条测试后 26 tests OK。
- F-03：ST-01 opencode 首轮 0 产出（Windows 无 shell）→ 改派 agy 成功；agy 随后配额耗尽（429）改用 freebuff/Hermes。

## 5. 未验证的已知缺口（TODO，非缺陷）

- PT-06：MariaDB 备份/恢复模式未演练（无 MariaDB 环境）。
- PT-05：仓库无 Caddyfile，HTTPS/反代未落地。
- DEP-01：postgres 仅基础设施起停，portal 业务库仍 SQLite。
