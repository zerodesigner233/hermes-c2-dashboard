# TST-02 安全负向验收发现清单（security-findings-01）

- 任务：`tasks/briefs/TST-02.md`（安全负向验收套件：越权矩阵 × SQL 注入/多语句 × 回调重放幂等 × 无证据拒答）
- 矩阵契约：`services/portal/contracts/permission_matrix.json`（v1，31 端点 × 4 角色 = 124 格）
- 套件位置：`tests/acceptance/security/`

## 1. 交付用例

| 文件 | 覆盖内容 |
|---|---|
| `tests/acceptance/security/test_rbac_matrix.py` | 动态读取 `permission_matrix.json`，每个端点 × 角色生成 1 个独立测试（共 124 个），逐格断言 HTTP 状态码；401 断言 `UNAUTHENTICATED`，403 断言 `PERMISSION_DENIED`。portal 提供带占位符的端点（订单详情/确认/退款/下载令牌/签名回调）均通过公开 HTTP 流程准备真实资源。 |
| `tests/acceptance/security/test_sql_injection.py` | 注入载荷（`' OR 1=1`、`' OR '1'='1`、`; DROP TABLE`、`--`、`/*`、`/* */`、`UNION SELECT`、`'; DROP TABLE positions; --`、长串 `UNION SELECT ...`）覆盖 portal `GET /dashboard/jobs?region=...` 与 `/dashboard/export.csv`、ingest `GET /jobs` 的 `region/source/keyword/q` 及数值/布尔参数、copilot `POST /ask` 原文检索与岗位问题追加注入串；断言 200 且 0 行/字面量处理，或 422 `INVALID_PARAM`，绝不 500，并验证注入后数据仍完整。 |
| `tests/acceptance/security/test_replay_idempotency.py` | 同一 `event_id` 支付回调重放 3 次：第 1 次 `fulfilled=true` 且返回唯一 `download_token`，第 2/3 次 `fulfilled=false`、`duplicate=true`、不再返回令牌；`payment_events=1`、`download_tokens=1`、订单 `DELIVERED`；审计 `payment.applied/fulfill.done/token.issued` 各 1 次、`payment.duplicate` 2 次。另含：同 `event_id` 篡改 body 仍幂等、错签 401 `INVALID_SIGNATURE` / 过期时间戳 400 `STALE_TIMESTAMP` 不消费事件。 |
| `tests/acceptance/security/test_refusal_matrix.py` | copilot `/ask`：无证据（西藏岗位 / 不存在的 FTS 词）→ 200 `refusal_reason=NO_EVIDENCE`；越界与自由 SQL（含 `SELECT/DELETE/UPDATE/DROP/删库/手机号` 等）→ 200 `OUT_OF_SCOPE` 且 citations 为空；缺 `row_id`（“查岗位详情/岗位明细”）→ 422 `INVALID_PARAM`；viewer/user `POST /eval/run` → 403 `PERMISSION_DENIED`（匿名 401、admin 200 smoke 正常）。正向对照：“湖南有哪些在报岗位？”→ 200、`refusal=false`、`template_id=T01`、每条 citation 带真实 `row_id` + `https://ex/...` source_url。 |

## 2. 验证命令

```bash
D:/python/python.exe -m unittest discover -s tests/acceptance/security -v
```

## 3. 复跑状态（阻塞说明）

- **本会话的执行工具不可用**：`shell` 工具对任意命令均返回 `Unable to execute command: <cmd>`（包括 `pwd`、以及 lead 侧 subagent 复核），无法在本环境启动 Python 进程，因此**尚未取得该验证命令的真实运行输出**。
- 交付前已逐文件进行静态核对（导入路径、`TestClient(follow_redirects=False)`、HTTP 状态码与 JSON `code` 字段、状态机流转与审计动作名）；实际执行结果以 Hermes 在本 worktree 复跑上面的验证命令为准。

## 4. 已确认缺陷

- 暂无（本环境未能执行套件，未取得可复现的失败项；复跑若失败，按失败用例的最小复现 + 期望 + 实际补录到本节/回执）。

## 5. 静态审计备注（非缺陷，供实现方/验收参考）

- `permission_matrix.json` 与实现一致的口径已按矩阵逐格断言：`/dashboard/export.csv` 为 `anonymous 401 / viewer 403 / user 200 / admin 200`；`/metrics` 为 `401/403/403/200`；portal 回调与下载端点按 HMAC/令牌鉴权不走会话。
- portal `POST /login` 按契约对四种角色均期望 302（匿名错误凭据也 302 `/login?error=1`）；RBAC 用例使用独立客户端承接 `POST /login`，避免污染匿名客户端会话。
- ingest `GET /jobs` 中 `source` 参数上限 32、`region` 上限 64、`keyword`/`q` 上限 100，超长注入串按 FastAPI/业务校验返回 422 `INVALID_PARAM`；套件已分别覆盖字面量 0 行与 422 两种路径。

## 6. Hermes 复跑（2026-12-21）

- 命令：`D:/python/python.exe -m unittest discover -s tests/acceptance/security -v`（worktree `D:/xiangmu/hermes-wt/TST-02`）
- 结果：**Ran 140 tests in 3.6s — OK**（RBAC 124 格逐格断言 + SQL 注入 6 + webhook 重放 4 + 拒答矩阵 6；无失败、无 skip）
- 说明：opencode 会话自身无 shell（文档 §3 已注明），以上真实输出由 Hermes 复跑取得；**已确认缺陷：暂无（140/140 通过）**；与实现相关的安全残余风险见 `docs/reviews/review-01.md`（CP-06 审查，非本套件失败项）
