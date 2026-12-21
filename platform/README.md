# hermes_platform —— K0 企业内核（已实现，61 条单测全绿）

原规划里每个项目都要“嵌入 K0”，在 hermes 里只保留这一份实现，所有服务 import 它。

| 模块 | 内容 | 关键约束 |
|---|---|---|
| `config.py` | `Settings.from_env()`，环境变量前缀 `HERMES_` | 配置错误早失败，不静默回退 |
| `errors.py` | 统一错误码：INVALID_PARAM / TEMPLATE_NOT_FOUND / TIMEOUT / DB_UNAVAILABLE / NO_EVIDENCE / PERMISSION_DENIED / RATE_LIMITED / PARSE_FAILED | 写进 API 响应与审计 |
| `rbac.py` | 三角色 viewer / user / admin + 权限枚举 | viewer 调重放/导出必 403 |
| `audit.py` | `AuditLog`（SQLite，追加式）+ `record/query/count` | before/after/meta 全留痕 |
| `logging.py` | JSON 格式化 + `request_id` 上下文 + `BoundLogger` | 每个 span 带 request_id |
| `metrics.py` | Counter / Gauge / Histogram + Prometheus 文本渲染 + 标准指标集 | /metrics 至少 5 个指标 |
| `retry.py` | `retry`（指数退避）+ `RateLimiter`（令牌桶）+ `DeadLetterQueue`（可重放） | 人为失败 → open → 重放 → resolved |
| `idempotency.py` | `IdempotencyStore.run_once(key, fn)` | 回调重放 3 次只执行 1 次；fn 抛错不占 key |

运行测试：`D:/python/python.exe D:/xiangmu/hermes/scripts/run_tests.py`（或根目录 `make test`）
