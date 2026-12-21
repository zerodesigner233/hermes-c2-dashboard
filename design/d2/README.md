# D2 · 音频特征分析子系统设计（SDLC-07）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）——只出设计/契约，不改实现代码
- 事实基线：`docs/adr/0009-audio-metrics.md`、`docs/adr/0003-unified-web-portal.md`、`services/audio_analyzer/contracts/report.schema.json`、`services/audio_analyzer/hermes_audio_analyzer/web/app.py`、`services/audio_analyzer/hermes_audio_analyzer/cli.py`、`services/audio_analyzer/hermes_audio_analyzer/schema.py`、`services/audio_analyzer/hermes_audio_analyzer/compare.py`、`services/audio_analyzer/README.md`、`docs/qa/d2-audio-regression.md`
- 状态标记：**已实现（证据）** / **提案（未实现）** / **待建** / **非目标**。

## 1. 现状

### 1.1 定位与契约

- D2 = `services/audio_analyzer`：音频文件 → ffprobe 元信息 + 响度/峰值/静音/三频段 → Pydantic JSON + Markdown 报告 → 基线阈值对比 → 目录批处理；**只出客观指标，不给自动调音/母带建议**（`docs/adr/0009-audio-metrics.md` §1、`services/audio_analyzer/README.md`）。
- 范围边界：`true_peak_dbfs` 是 ffmpeg `loudnorm` 的 `input_tp` 估算值（`true_peak_is_approx=true`），不是认证级真峰值；`band.low/mid/high_rms_dbfs` 二阶滤波近似，仅作相对比较；静音/过短输入 `integrated_lufs=null` 并写 warning（`docs/adr/0009-audio-metrics.md` §1–§2）。
- 可复现：`stable_dict()` / `stable_hash()` 排除 `analyzed_at`；`input.path` 只记文件名，不记绝对路径（`services/audio_analyzer/hermes_audio_analyzer/schema.py`）。
- 契约：`services/audio_analyzer/contracts/report.schema.json`（由 `AudioReport.model_json_schema()` 生成，`SCHEMA_VERSION = "1.0"`；`services/audio_analyzer/hermes_audio_analyzer/schema.py`）。
- 报告顶层字段：`schema_version`、`analyzed_at`、`input`、`metrics`、`tool_versions{ffmpeg,ffprobe,analyzer}`、`warnings[]`；指标字段名见 `docs/adr/0009-audio-metrics.md` §2（`integrated_lufs`、`true_peak_dbfs`、`sample_peak_dbfs`、`rms_dbfs`、`clipped`、`silence_ratio`、`band.*`）。

### 1.2 CLI 现状（`services/audio_analyzer/hermes_audio_analyzer/cli.py`）

| 子命令 | 行为 | 退出码（已实现） |
|---|---|---|
| `analyze <file> [--out DIR] [--stdout] [--timeout 120.0]` | 写 `<stem>.report.json` + `<stem>.report.md`；`--stdout` 只打 JSON | 0 成功 / 2 文件不存在或参数错 / 3 分析失败 |
| `compare --baseline B --current C [--thresholds T] [--delta-tolerance X] [--out DIR]` | 输出 Markdown；`--out` 写 `compare.json` / `compare.md` | 0 通过 / 4 存在 `BREACH` / 2 输入/JSON/schema 错误 |
| `batch <dir> [--out DIR] [--timeout 120.0]` | 逐文件分析、失败隔离，写 `batch_summary.json` / `batch_summary.md` | 0 全成功 / 5 有失败 / 2 目录不存在 |

- 默认阈值（`services/audio_analyzer/hermes_audio_analyzer/compare.py` 的 `DEFAULT_THRESHOLDS`）：`integrated_lufs[-24,-9]`、`true_peak_dbfs max -1.0`、`sample_peak_dbfs max -0.1`、`silence_ratio max 0.25`、`band.low_rms_dbfs min -60.0`；状态枚举 `OK` / `BREACH` / `NO_VALUE`。
- 音频扩展名白名单（`AUDIO_EXTENSIONS`）：`.wav/.mp3/.flac/.ogg/.m4a/.aac/.aiff/.aif/.opus`。

### 1.3 Web 控制台现状（`services/audio_analyzer/hermes_audio_analyzer/web/app.py`）

| 方法 | 路径 | 现状鉴权 | 请求体 | 成功响应 | 现状错误 |
|---|---|---|---|---|---|
| GET | `/` | 无 | — | 200 HTML（读 `web/static/index.html`） | — |
| GET | `/healthz` | 无 | — | 200 `{status:"ok", samples_dir, sample_count}` | — |
| GET | `/api/samples` | 无 | — | 200 `{samples:[{name,size_bytes}], default_thresholds}` | — |
| POST | `/api/analyze` | 无 | `AnalyzeRequest{name:str}` | 200 `{ok:true, report}` | 400 `{ok:false, error}`（样本不存在/非白名单扩展名/分析失败） |
| POST | `/api/compare` | 无 | `CompareRequest{baseline:str, current:str, thresholds?:dict}` | 200 `{ok:true, compare}` | 400 `{ok:false, error}`（样本缺失/分析失败/阈值格式错误） |
| POST | `/api/selftest` | 无 | — | 200 `{ok:bool, checks:[{name,ok,detail}]}`，检查 `samples_listed / analyze / schema_version / stable_hash / breach_detection / pass_when_within_threshold` | 200 `ok:false`（样本为空或全部不可分析） |

- 现有安全控制（已实现）：`_ReportCache.resolve(name)` 要求 `Path(name).name == name`（拒绝路径穿越）且后缀在 `AUDIO_EXTENSIONS` 白名单，仅允许读取 `samples_dir` 下文件；`_ReportCache` 按 `(name, mtime, size)` 缓存，避免重复调 ffmpeg。
- 无鉴权 / 无 RBAC / 无限流 / 无租户 / 无审计 / 无 Prometheus 指标；FastAPI 未关闭自带 `/docs` 与 `/openapi.json`（`app.py` 未传 `docs_url=None`，与 copilot `api/main.py` 关闭不同）。
- 信息暴露现状：`GET /healthz` 返回本地绝对路径 `samples_dir`；`GET /api/samples` 返回 `default_thresholds`；`_ReportCache._cache` 无容量上限。
- 外部门户边界（ADR-0003）：统一 Web 应用是 portal；本控制台只是软件内置测试入口（`docs/adr/0003-unified-web-portal.md`、`services/audio_analyzer/README.md`）。

### 1.4 回归 / E2E 现状（引用已有报告，不重算）

- 单测：`services/audio_analyzer/tests/test_audio_analyzer.py`（`services/audio_analyzer/README.md` 记 37 条 unittest）。
- 回归：`services/audio_analyzer/regression/run_regression.py`（10 样本 + `--stress 100`；`docs/qa/d2-audio-regression.md` 记 10/10 PASS、100 文件压测 ok=100 failed=0）。
- E2E：`services/audio_analyzer/e2e/test_audio_console_e2e.py`（Playwright 6 条场景，截图在 `docs/evidence/e2e/`；`docs/06-全生命周期覆盖与缺口.md`）。
- 汇总：`docs/reports/00-index.md`。

## 2. 设计

设计原则：只扩展现有 6 个端点的安全 / 限流 / 租户口径；不改变客观指标口径与 `report.schema.json` v1.0 字段；任何新端点、新指标名、计费、审计接入均标「提案（未实现）」。字段名、错误码、枚举写死。

### 2.1 现有端点扩展矩阵

| 端点 | 建议权限门槛（复用 `platform/hermes_platform/rbac.py`） | 限流（提案（未实现）） | 租户口径（提案（未实现）） | 验收响应变化（提案（未实现）） |
|---|---|---|---|---|
| GET `/` | 保持公开（仅静态页，不内嵌样本数据） | 不限流 | 不适用 | 无 |
| GET `/healthz` | 无鉴权（存活探针） | 不限流 | 不适用 | 去掉 `samples_dir` 绝对路径，只回 `{status:"ok", schema_version:"1.0", sample_count}` |
| GET `/api/samples` | `Permission.QUERY` + `Role.VIEWER` | 60 次/分，burst 10 | 只列本租户 `samples_dir` 样本 | 保持响应字段 |
| POST `/api/analyze` | `Permission.QUERY` + `Role.VIEWER` | 10 次/分，burst 2 | 本租户样本 + 租户配额 | 错误加 `code` 字段（见 §2.2） |
| POST `/api/compare` | `Permission.QUERY` + `Role.VIEWER` | 10 次/分，burst 2 | 同租户；baseline/current 必须同租户 | 错误加 `code` 字段 |
| POST `/api/selftest` | `Permission.OPS_REPLAY` + `Role.ADMIN`（重操作，不对外） | 1 次/分，burst 1 | 只允许本租户样本 | 保持 `{ok, checks}` |

- 鉴权方式：dev 模式沿用请求头 `X-Hermes-Role: viewer|user|admin`（`platform/hermes_platform/rbac.py`）；生产走 OAuth2 JWT（SDLC-06，**待建**）。缺省/空 → 401 `UNAUTHENTICATED`；角色权限不足或角色值非法 → 403 `PERMISSION_DENIED`。
- 鉴权顺序固定（与 A1 一致）：路由 → 认证(401) → RBAC(403) → 限流(429) → 请求体/参数校验(422) → 执行。现状 `/api/*` 无任何鉴权，全部为提案（未实现）。
- 统一错误码（写死；`code` 为新增字段，保留现有 `ok:false` 与 `error` 以兼容 `web/static/index.html`）：

| code | HTTP | 触发 | 状态 |
|---|---|---|---|
| `UNAUTHENTICATED` | 401 | 缺/空身份头（或 JWT 无效） | 提案（未实现） |
| `PERMISSION_DENIED` | 403 | 权限或角色等级不足 | 提案（未实现） |
| `RATE_LIMITED` | 429 | 超端点限流（复用 `hermes_platform.errors.RateLimitedError`；带 `Retry-After`） | 提案（未实现） |
| `QUOTA_EXCEEDED` | 429 | 超租户配额 | 提案（未实现） |
| `SAMPLE_NOT_FOUND` | 404 | `name`/`baseline`/`current` 不在白名单或不存在 | 提案（未实现）；现状 400 |
| `INVALID_AUDIO` | 400 | `AudioAnalysisError`（非音频/坏文件/ffmpeg 失败） | 提案（未实现）；现状 400 `error` |
| `THRESHOLD_INVALID` | 400 | `thresholds` 形状错误（非 `{metric:{min?,max?}}`） | 提案（未实现）；现状 400 |
| `INVALID_PARAM` | 422 | 请求体缺字段/类型错误（FastAPI 默认 `detail` → 统一为 `{code,message,details}`） | 提案（未实现） |
| `TENANT_FORBIDDEN` | 403 | 身份无 `tenant_id` 或跨租户访问样本 | 提案（未实现） |

- 错误体建议形状（提案（未实现））：`{"ok": false, "code": "<上表>", "error": "<人类可读>", "details": {...}}`；现状 400 仅有 `{"ok": false, "error": "..."}`，FastAPI 422 为 `{"detail":[...]}`，两者不一致。

### 2.2 提案（未实现）：新端点与新能力

| 提案 | 路径 / 能力 | 权限 | 说明 |
|---|---|---|---|
| 报告查询 | `GET /api/reports/{report_id}` | `Permission.QUERY` + viewer | `report_id` = `input.sha256[:16] + "-" + schema_version`；不存在 404 `REPORT_NOT_FOUND`；当前无该端点 |
| 批处理 | `POST /api/batch` | `Permission.QUERY` + viewer | body `{names:[str]}`，上限 20 个；逐个失败隔离，响应 `{ok, results:[{name, ok, code?, error?}], summary:{total, ok, failed}}`；当前仅 CLI `batch` |
| Prometheus 指标 | `GET /metrics` | `Permission.ADMIN` + admin | 复用 `platform/hermes_platform/metrics.py` 的 `Registry`；指标名 `hermes_requests_total`、`hermes_request_latency_ms`、`hermes_tool_errors_total`（`code` 维度）与 D2 专用（提案新名）：`hermes_audio_analyze_total`、`hermes_audio_analyze_duration_ms`；当前无 `/metrics` |
| 审计接入 | 中间件 + 业务事件 | — | `api.request`（每请求）、`audio.analyze`、`audio.compare`、`audio.selftest`；落共享内核 `platform/hermes_platform/audit.py`（SQLite `audit_log`） |
| 限流 | 令牌桶 | — | 复用 `platform/hermes_platform/retry.py` 的 `RateLimiter.per_minute`；键 `{tenant_id}:{role}:{method}:{path_template}`；429 响应头 `Retry-After`、`X-RateLimit-Limit`、`X-RateLimit-Remaining`、`X-RateLimit-Reset` |
| 关闭自带文档端点 | `/docs`、`/redoc`、`/openapi.json` | — | 与 copilot `create_copilot_app` 一致（`docs_url=None, redoc_url=None, openapi_url=None`）；对外 OpenAPI 只由 SDLC-09 汇总 |
| 缓存上限 | `_ReportCache` | — | LRU 上限 64 条；`/api/selftest` 改为仅查缓存/轻量校验，避免未鉴权触发 ffmpeg 分析 |

### 2.3 租户与配额口径（提案（未实现））

- `tenant_id` 只取自认证主体（JWT claim 或 dev 显式配置），禁止接受 `X-Hermes-Tenant` 客户端自报头；无 `tenant_id` → 403 `TENANT_FORBIDDEN`。
- 样本目录按租户隔离：`samples_dir/<tenant_id>/`（提案），`resolve(name)` 仍只允许 basename + 白名单扩展名，且限定在本租户目录内；跨租户 `name` → `SAMPLE_NOT_FOUND` 404（不泄露存在性）或 `TENANT_FORBIDDEN` 403（显式跨租户访问）。
- 配额（提案值，写死）：每租户每日 `analyze` 请求 1000 次、累计音频时长 36000 秒（按 `report.input.duration_s` 累加）；`compare` 不单独计配额（复用分析缓存）；`selftest` 不计配额。超限 → 429 `QUOTA_EXCEEDED`，`details={"limit":1000,"window":"1d","unit":"analyze_requests"}` 或 `{"limit":36000,"window":"1d","unit":"audio_seconds"}`。
- 审计与指标带 `tenant_id`；`/metrics` 的 `hermes_audio_analyze_total` 维度固定 `(tenant_tier, status)`，不直接用 `tenant_id` 做 label（避免高基数）。

### 2.4 计费口径（提案（未实现））

- 计量事件 `audio.analyze.billable`：`{tenant_id, request_id, input_sha256, duration_s, units, ts}`；`units` 固定按次 = 1（按次计费），`duration_s` 仅作成本/配额核对，不作为对外计价单位；`compare`、`selftest`、CLI `batch`（本地）不计费。
- 幂等：同一 `request_id` 不重复计费；账本与账单挂 SDLC-10 待建表 `billing_accounts`（不进现有迁移脚本）。
- 不按“特征数/指标数”计费；不引入外部计费 SDK。

### 2.5 提案（未实现）与非目标

| 项 | 内容 | 状态 |
|---|---|---|
| 认证/限流/租户/计费接入 | 见 §2.1–§2.4 | 提案（未实现） |
| `GET /api/reports/{report_id}`、`POST /api/batch`、`GET /metrics` | 见 §2.2 | 提案（未实现） |
| 统一错误信封 | 见 §2.1 错误码表 | 提案（未实现） |
| 缓存 LRU 上限 / selftest 轻量化 / healthz 去绝对路径 | 见 §2.2 | 提案（未实现） |
| numpy / songsee / 向量化等分析栈 | 仅 ffmpeg/ffprobe 子进程 | 非目标（`requirements/mvp-boundary.md`） |
| 自动化调音/母带建议、认证级真峰值 | 只出客观指标（`docs/adr/0009-audio-metrics.md` §1） | 非目标 |
| 独立对外 Web 门户 | portal 承担（ADR-0003）；本控制台仅内置测试入口 | 非目标 |
| 多实例水平扩展 | 单进程本地工具；`/metrics` 抓取为后续设计 | 非目标 |

## 3. 缺口

| 缺口 | 现状证据 | 影响 | 挂接 | 状态 |
|---|---|---|---|---|
| Web 控制台完全无鉴权 | `services/audio_analyzer/hermes_audio_analyzer/web/app.py` 六路由均无 `_guard`；`platform/hermes_platform/rbac.py` 存在但未调用 | 任意调用方可触发 ffmpeg 分析与自检 | SDLC-06（OAuth2）+ 本设计 §2.1 | 待建 |
| 无限流 / 无配额 | `platform/hermes_platform/retry.py` 有 `RateLimiter`，audio_analyzer 未引用；`docs/qa/defects-01.md` L-01 | `/api/selftest`、`/api/analyze` 可被刷爆 CPU | 本设计 §2.2 + SDLC-06 网关 | 待建 |
| 无 `tenant_id` / 多租户 | `samples_dir` 单一目录，无租户概念 | 无法 SaaS 化、无法隔离样本 | SDLC-07 本设计 §2.3 / SDLC-10 待建表 | 待建 |
| 无计费 | 无计量事件、无账本 | 无法按次/按时长计费 | 本设计 §2.4 + SDLC-10 `billing_accounts` | 待建 |
| 无审计 / 无 Prometheus 指标 | `web/app.py` 未 import `AuditLog` / `Registry` | 无追责、无监控 | 本设计 §2.2 + SDLC-11 | 提案（未实现） |
| `/healthz` 暴露 `samples_dir` 绝对路径 | `web/app.py` healthz 返回 `samples_dir: str(samples)` | 路径信息泄露 | 本设计 §2.1 | 提案（未实现） |
| `/api/selftest` 无鉴权且会触发分析 | `api_selftest` 遍历样本调 `cache.get()` → `analyze()` | 未认证重操作/CPU 消耗 | 本设计 §2.1–§2.2 | 提案（未实现） |
| `/api/*` 错误语义不统一 | 400 `{ok,error}` 与 FastAPI 422 `{detail}` 并存 | 前端/调用方形不一致 | 本设计 §2.1 错误码表 | 提案（未实现） |
| FastAPI 自带 `/docs`、`/openapi.json` 未关闭 | `create_app()` 未传 `docs_url=None` 等 | 额外暴露接口面；与 copilot 不一致 | 本设计 §2.2 | 提案（未实现） |
| `_ReportCache._cache` 无上限 | `web/app.py` `_ReportCache` 字典只增不减 | 长时间运行内存增长 | 本设计 §2.2 | 提案（未实现） |
| 文本输入时长/体积未在 Web 侧设上限 | `AnalyzeRequest{name}` 仅文件名；`cli.py` 的 `--timeout` 默认 120 但 Web 不暴露 `--timeout` | 大文件耗时占资源 | 配额/耗时告警（提案） | 提案（未实现） |
| `true_peak_dbfs` 为近似值 | `docs/adr/0009-audio-metrics.md` §1、`schema.py` `true_peak_is_approx=True` | 不是认证级仪表；对外话术不得夸大 | — | 已声明（非缺陷） |
| 多租户/计费/身份实现任务缺失 | `tasks/tasks.json` W9 仅设计任务 | 设计不等于实现 | 需 Hermes 决策是否排实现任务 | 待建 |

## 4. 验收

### 4.1 文档门禁（Hermes 复跑）

```bash
D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-07
```

期望：`design/d2/` 对应 3 条检查 PASS，整任务 12 条 PASS。

### 4.2 现状可核对项（正例）

| AC-ID | 可核对验收点 | 验证方式 | 当前状态 |
|---|---|---|---|
| AC-D2-01 | 源码 `create_app` 中 `@app.get/post` 恰为 6 条：`/`、`/healthz`、`/api/samples`、`/api/analyze`、`/api/compare`、`/api/selftest` | 对照 `services/audio_analyzer/hermes_audio_analyzer/web/app.py` | 已实现（证据） |
| AC-D2-02 | 报告 schema v1.0 与 `docs/adr/0009-audio-metrics.md` 字段一致，`stable_hash` 排除 `analyzed_at` | `services/audio_analyzer/contracts/report.schema.json`、`services/audio_analyzer/hermes_audio_analyzer/schema.py` | 已实现（证据） |
| AC-D2-03 | CLI 退出码 0/2/3/4/5 与 `docs/adr/0009-audio-metrics.md` §5 一致 | `services/audio_analyzer/hermes_audio_analyzer/cli.py` | 已实现（证据） |
| AC-D2-04 | 内置自检 `POST /api/selftest` 覆盖 `samples_listed / analyze / schema_version / stable_hash / breach_detection / pass_when_within_threshold` | `web/app.py`、`services/audio_analyzer/e2e/test_audio_console_e2e.py` | 已实现（证据） |
| AC-D2-05 | 10 样本回归 10/10 PASS；100 文件压测 ok=100 failed=0 | `docs/qa/d2-audio-regression.md`、`services/audio_analyzer/regression/run_regression.py` | 已实现（证据） |
| AC-D2-06 | 客观指标口径不扩写：`integrated_lufs`、`true_peak_dbfs`、`sample_peak_dbfs`、`rms_dbfs`、`clipped`、`silence_ratio`、`band.*` 与 ADR-0009 一致 | `docs/adr/0009-audio-metrics.md` | 已实现（证据） |

### 4.3 反例 / 非法输入验收

| AC-ID | 输入 | 期望 | 现状证据 |
|---|---|---|---|
| AC-D2-10 | `POST /api/analyze` body `{"name":"../secret.wav"}`（路径穿越） | 拒绝；`resolve` 要求 basename 且扩展名白名单 → 400 `{ok:false, error}`；提案实现后为 404 `SAMPLE_NOT_FOUND` 或 400 `INVALID_AUDIO` 带 `code` | `web/app.py` `_ReportCache.resolve` |
| AC-D2-11 | `POST /api/analyze` 传目录内坏文件/非音频（如 `bad.wav`） | 400 `{ok:false, error:"..."}`；不 500 | `web/app.py` 捕获 `AudioAnalysisError` → 400 |
| AC-D2-12 | `POST /api/compare` 传形状错误的 `thresholds`（如 `{"silence_ratio": 0.2}`） | 400 `{ok:false, error:"阈值格式错误: ..."}` | `web/app.py` `api_compare` 捕获异常 → 400 |
| AC-D2-13 | `POST /api/analyze` 缺 `name` 或 `name` 非字符串 | 422（FastAPI 默认 `detail`；提案后 `{ok:false, code:"INVALID_PARAM", ...}`） | `AnalyzeRequest{name:str}` |
| AC-D2-14 | CLI `analyze` 不存在文件 → rc 2；非音频/分析失败 → rc 3；`compare` 超阈值 → rc 4；`batch` 含坏文件 → rc 5 | 退出码与 §1.2 一致 | `services/audio_analyzer/hermes_audio_analyzer/cli.py`、`docs/qa/d2-audio-regression.md` |
| AC-D2-15 | 纯静音/过短输入 | `metrics.integrated_lufs=null` 且 `warnings` 非空，不返回 `-inf` 数值 | `docs/adr/0009-audio-metrics.md` §2、`schema.py` |
| AC-D2-16 | 实现后：无 `X-Hermes-Role` 调 `POST /api/analyze` | 401 `UNAUTHENTICATED`（现状为可匿名调用，属缺口，不得按已实现验收） | 提案（未实现） |
| AC-D2-17 | 实现后：`viewer` 调 `POST /api/selftest` | 403 `PERMISSION_DENIED`（需 admin + `ops:replay`） | 提案（未实现） |
| AC-D2-18 | 实现后：同租户 1 分钟内第 11 次 `/api/analyze` | 429 `RATE_LIMITED` + `Retry-After`；响应头含 `X-RateLimit-Limit` | 提案（未实现） |
| AC-D2-19 | 实现后：`POST /api/analyze` 传 `X-Hermes-Tenant: other` 自报头读他租户样本 | 忽略该头，按主体租户过滤 → 404 `SAMPLE_NOT_FOUND`；无 `tenant_id` → 403 `TENANT_FORBIDDEN` | 提案（未实现） |
| AC-D2-20 | 实现后：租户当日 analyze 第 1001 次或累计时长超 36000 s | 429 `QUOTA_EXCEEDED`，不产生 `audio.analyze.billable` | 提案（未实现） |

### 4.4 与其它 W9 设计的接口

- 端点汇总（仅现有 6 条）由 SDLC-09 写入 `design/api/openapi.json`；本设计的提案端点不得预先写入现有 OpenAPI 当作已实现。
- 指标/日志/告警口径由 SDLC-11 统一；表结构（`billing_accounts` 等）由 SDLC-10 单列待建表。
- 认证方案由 SDLC-06 统一（OAuth2 + 双栈期）；本设计的 401/403/429 错误码与共享内核 `platform/hermes_platform/errors.py` 对齐。
