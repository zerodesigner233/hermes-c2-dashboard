# D1 · DeepGliss 维护交付包子系统设计（SDLC-07）

- 文档版本：v1.0（W9 / S2，2026-12-21）
- 泳道：架构设计（design）——只出设计/契约，不改实现代码
- 事实基线：`contrib/deepgliss/research.md`、`contrib/deepgliss/README.md`、`docs/adr/0001-monorepo-consolidation.md`、`docs/01-功能综合对照表.md`、`docs/case-studies/d1.md`、`audio/rust/Cargo.toml`
- 状态标记：**已实现（证据）** = 仓库已有文档/证据；**提案（未实现）** = 本轮设计、无落盘/无代码；**待建** = 依赖其它任务；**非目标** = 仓库明确不做。

## 1. 现状

### 1.1 项目定位与目录落点

- D1 = 给第三方 GPLv3 仓库 DeepGliss（Rust、VST2/MPE、alpha 0.1.x）做上游 issue 调研与维护交付包；**不放进 `services/`**，只放 `contrib/` 的过程证据与协作文档（`contrib/deepgliss/README.md`、`docs/adr/0001-monorepo-consolidation.md` 的目录分层与"共享内核只此一份"边界）。
- 功能映射见 `docs/01-功能综合对照表.md`（D1 → `contrib/deepgliss` + `audio/rust`）。
- 许可红线（`contrib/deepgliss/README.md`）：不自称原创、不分发二进制补丁、fork 保留 GPLv3 与 LICENSE；上游代码不进 hermes 主仓。
- 关联的 `audio/rust/Cargo.toml` 是 hermes 自有的 Rust workspace（sonar-slide / chordglide 等），**不含 DeepGliss 代码**，二者不可混为一谈。

### 1.2 实际落盘文件（仅 2 个）

| 路径 | 内容事实 |
|---|---|
| `contrib/deepgliss/research.md` | AU-05 调研（日期 2026-12-21）：覆盖上游全部 **22 条 open issue**（#1–#27，其中 #13/#17/#24/#25/#26 已关闭）；分类计数 **P0 = 10、P1 = 1、P2 = 1、排除 = 10（合计 22）**；3 个候选：A=#20（Cakewalk 注册失败，`can_do()` 默认 `Yes`，推荐优先）、B=#5（现场演奏爆音）、C=#4（Step 路径最后一步弯音丢失）；标注未实机复现：#19、#23、#21、#27、#15、#18；§8 声明本文件为调研证据，不包含代码改动 |
| `contrib/deepgliss/README.md` | 说明 `contrib/` 与 `services/` 的区别、GPLv3 红线、本地线索 `D:/Hermes/work/deepgliss_shim/deepgliss_shim.c`；并在「本目录只放过程证据与协作文档」下列出规划文件：`repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md` |

### 1.3 服务 / 端点 / 数据面现状

- D1 **没有** HTTP 端点、**没有** `services/` 下实现、**没有**运行时进程、**没有**数据库表、**没有**租户/计费面（`contrib/deepgliss/` 目录实际只有 `README.md` 与 `research.md`；`services/` 下 6 个服务均不属于 D1）。
- 上游 issue 仅做调研分类与根因推断；**没有** fork 提交记录、**没有** PR、**没有**复现脚本落盘、**没有**性能基线文件。

### 1.4 已登记缺口（与 §3 呼应）

- `contrib/deepgliss/README.md` 规划的 `repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md` **均未创建**（目录实际只有 2 个 .md）。
- 6 条 issue 未实机复现（`contrib/deepgliss/research.md` §8）；#18 需交叉编译环境，明确不在本轮范围。

## 2. 设计

范围：D1 当前无代码、无服务，因此设计只定义**证据/文档契约与字段枚举**，供后续实现/文档任务直接引用；所有服务化、API、租户、计费均为**提案（未实现）**，不得写成已实现。

### 2.1 证据文件契约（文件名与字段写死）

| 文件（落点 `contrib/deepgliss/`） | 现状 | 设计字段（提案（未实现）的落盘契约） |
|---|---|---|
| `research.md` | 已落盘 | 保持现有结构：#编号、issue 链接、labels、分类、一句话理由；计数必须满足 `P0 + P1 + P2 + 排除 = open 总数` |
| `repro/<issue_no>.md` | 未创建 | `issue_no:int`、`host:str`、`os:str`、`plugin_build:str`、`steps:list[str]`（≥1 步）、`expected:str`、`actual:str`、`log_excerpt:str`（≤4000 字）、`captured_at:str`（ISO-8601）、`repro_status:enum`。每条须有 expected 与 actual 对照 |
| `FIX_NOTES.md` | 未创建 | 每条：`issue_no:int`、`root_cause_file:str`（如 `src/lib.rs`、`src/midi/paths.rs`、`src/midi/mapper.rs`）、`root_cause_summary:str`、`fix_commit:str`（fork 仓库 commit sha，未提交时留空并标 `repro_status=FIX_PROPOSED`）、`verification:str`、`verified_host:str` |
| `PERF_BASELINE.md` | 未创建 | 每行：`host:str`、`cpu_idle_pct:float`、`load_ms:float`、`pdc_report_ms:float`、`buffer_sizes:list[int]`（固定 `[64,128,256]`）、`median_ms:float`、`p95_ms:float`；须含修复前后两列 |
| `host-matrix.md` | 未创建 | 每行：`daw:str`、`daw_version:str`、`os:str`、`arch:enum`（`x86_64`/`arm64`）、`plugin_format:str`、`scan_result:enum`、`load_result:str`、`ui_ok:bool`、`crash:bool`、`notes:str` |

### 2.2 枚举（写死）

- `triage`（与 `contrib/deepgliss/research.md` 分类口径逐字对齐）：`P0_BUG`（可复现 bug）、`P1_BUILD_DOC`（构建/打包/文档）、`P2_MINOR_BUG`（轻微非阻塞）、`EXCLUDED`（排除）。
- `exclusion_reason`：`ENHANCEMENT`、`SHOWCASE`、`EXPERIMENTAL`、`REFACTOR`、`DSP_REWRITE`、`FEATURE`。
- `repro_status`：`ROOT_CAUSE_IDENTIFIED`（源码/作者评论定位根因）、`NOT_REPRODUCED`（未实机复现，必须显式标注）、`FIX_PROPOSED`（仅有修复方向）、`FIXED`（fork 有提交 + 复测证据）。
- `scan_result`：`REGISTERED`、`NOT_A_VST_PLUGIN`、`CRASH`、`NO_UI`。
- `candidate_id`：`A`（#20）、`B`（#5）、`C`（#4）；顺序沿用 `contrib/deepgliss/research.md` §7（A 推荐优先）。

### 2.3 交付流程设计（提案（未实现））

1. `research.md` 分类 → 选候选（≤3 个）→ 写 `repro/<issue_no>.md`（先 expected/actual，允许 `repro_status=NOT_REPRODUCED`，但不得伪装成已复现）。
2. 仅根因确认的条目进 `FIX_NOTES.md` 草案（`FIX_PROPOSED`）；在独立 fork 仓库（保留 GPLv3 与 LICENSE）提 PR，不向主仓提交上游代码。
3. fork PR 通过后回填 `FIX_NOTES.md`（`FIXED` + `fix_commit` + `verification`）、`PERF_BASELINE.md`（修复前后）、`host-matrix.md`（宿主矩阵行）。
4. 校验（提案（未实现））：若后续把上述记录落为 JSON，应提供 schema 校验脚本，要求枚举外值直接拒绝；当前无任何校验脚本。

### 2.4 服务化 / 租户 / 计费口径（全部提案（未实现））

- **不新建服务**：`docs/adr/0001-monorepo-consolidation.md` 与 `requirements/mvp-boundary.md` 要求变更只映射到现有 6 服务或 `contrib/`；D1 的业务形态是上游维护，不进入运行时。
- 若未来要提供只读证据查询，**提案（未实现）**：挂在 `services/plugins_kb` 既有只读导出管道旁（不新增独立服务），端点示例 `GET /evidence/deepgliss`（**提案（未实现）**），要求 `Permission.QUERY`（viewer 起）、写审计、复用 `platform/hermes_platform/retry.py` 的 `RateLimiter`（限流键 `{tenant_id}:{role}:GET:/evidence/deepgliss`，60 次/分）。
- 租户：D1 目前无客户数据面；GPLv3/隐私红线要求客户数据、真实订单、个人信息一律不得进入 `contrib/` 或上游 issue/PR。若服务化，`tenant_id` 只用于证据读取审计，不与上游仓库共享（提案（未实现））。
- 计费：D1 不按次/按量计费；若作为增值文档包交付，计费模型归 SDLC-08 的 billing 口径（**提案（未实现）**），账本挂 SDLC-10 待建表。
- 红线（不可协商）：GPLv3 代码、`.dll` / `.so` / `.vst3` 二进制、上游源码副本不得进入主仓或任何 `services/`（`contrib/deepgliss/README.md`、`docs/adr/0001-monorepo-consolidation.md`）。

### 2.5 提案（未实现）清单

| 提案 | 内容 | 状态 |
|---|---|---|
| `repro/` 目录与最小复现模板 | 见 §2.1 | 提案（未实现） |
| `FIX_NOTES.md` / `PERF_BASELINE.md` / `host-matrix.md` | 见 §2.1 | 提案（未实现） |
| 证据 schema 校验脚本 | 枚举/必填校验，非法值拒绝 | 提案（未实现） |
| 证据只读端点 `GET /evidence/deepgliss` | 挂现有只读导出（见 §2.4） | 提案（未实现） |
| 租户 / 计费 | 见 §2.4；当前不适用 | 提案（未实现） |
| VST3 大移植 / Apple Silicon 原生构建（#18） | #18 需交叉编译环境；VST3 大移植为 stretch | 非目标 |

## 3. 缺口

| 缺口 | 现状证据 | 影响 | 挂接 | 状态 |
|---|---|---|---|---|
| README 列出的 4 项文件（`repro/`、`FIX_NOTES.md`、`PERF_BASELINE.md`、`host-matrix.md`）未创建 | `contrib/deepgliss/README.md` 目录清单 vs 实际目录仅 `README.md`、`research.md` | 验收对照 `research.md` 候选 A/B/C 时无复现产物可核对 | 任务板当前无 D1 实现任务 | 待建 |
| 6 条 issue 未实机复现（#19/#23/#21/#27/#15/#18） | `contrib/deepgliss/research.md` §8 | 根因多为作者评论推断，不能当已复现 | 需宿主矩阵环境 | 待建 |
| 无 fork PR / 修复提交记录 | `contrib/deepgliss/research.md` 仅研究，无提交 | 候选 A/B/C 修复效果未验证 | 独立 fork 仓库（GPLv3） | 待建 |
| 候选无复现/验证产物 | `research.md` §7 复现步骤仅为草案 | "候选修复是否有效"不可核对 | 本设计 §2.1–§2.3 | 待建 |
| 无证据 schema 校验 | 目录无校验脚本 | 枚举/必填无门禁 | 本设计 §2.3 | 提案（未实现） |
| 无服务/端点/数据库表 | `contrib/deepgliss/` 只有 2 个 .md；`services/` 不含 D1 | 无运行时、无租户/计费 | 本设计 §2.4 | 设计如此；服务化为提案（未实现） |
| 多租户 / 计费 | 无实现 | D1 当前无客户数据面，不适用 | SDLC-08 billing 口径（提案） | 提案（未实现） |
| Apple Silicon（#18）与 VST3 大移植 | `contrib/deepgliss/research.md` §8、`docs/00-整合总览.md` | 不在本轮范围 | — | 非目标 / stretch |

## 4. 验收

### 4.1 文档门禁（Hermes 复跑）

```bash
D:/python/python.exe scripts/check_sdlc.py --wave W9 --task SDLC-07
```

期望：`design/d1/` 对应 3 条检查 PASS，整任务 12 条 PASS。

### 4.2 现状可核对项（正例）

| AC-ID | 可核对验收点 | 验证方式 | 当前状态 |
|---|---|---|---|
| AC-D1-01 | 调研覆盖 22 条 open issue，且计数自洽：P0=10、P1=1、P2=1、排除=10（10+1+1+10=22） | 对照 `contrib/deepgliss/research.md` §2 表与计数行 | 已实现（证据） |
| AC-D1-02 | 3 个候选写死为 A=#20 / B=#5 / C=#4，且 §7 有复现步骤草案 | `contrib/deepgliss/research.md` §7 | 已实现（证据） |
| AC-D1-03 | 未实机复现条目显式标注（#19/#23/#21/#27/#15/#18），未写成已复现 | `contrib/deepgliss/research.md` §3/§8 | 已实现（证据） |
| AC-D1-04 | GPLv3 隔离：`contrib/deepgliss/` 只有证据文档（2 个 .md），无 DeepGliss 源码/二进制；不新增 `services/` 实现 | 目录核对 + `git status --short` | 已实现（证据） |
| AC-D1-05 | 本设计不改任何实现代码，只新增 `design/d1/README.md` | `git status --short` | 由 Hermes 核对 |

### 4.3 反例 / 非法输入用例（文档与红线层）

| AC-ID | 反例 / 非法输入 | 期望 | 说明 |
|---|---|---|---|
| AC-D1-10 | 把 `repro_status=NOT_REPRODUCED` 的 issue（如 #23、#27）写成“已实机复现/已修复” | 验收判不通过 | 必须保留未复现标注（`research.md` §8） |
| AC-D1-11 | 把 `FIX_PROPOSED`（修复方向）写成 `FIXED` 或“已提 PR” | 验收判不通过；无 fork 提交/复测证据不得标已修 | `research.md` §3 只有“修复方向” |
| AC-D1-12 | 将 DeepGliss 源码（`.rs`）或插件二进制（`.dll`/`.so`/`.vst3`）放入 `contrib/`、`services/` 或 `audio/rust/` | 违反 GPLv3 隔离红线，直接拒收 | `contrib/deepgliss/README.md`、`docs/adr/0001-monorepo-consolidation.md` |
| AC-D1-13 | 在 `contrib/` 证据中写入真实订单/支付凭据/个人信息 | 违反隐私红线，拒收 | `AGENTS.md` 隐私红线、`requirements/mvp-boundary.md` |
| AC-D1-14 | 记录中 `triage` 取枚举外值（如 `P3`）或 `scan_result` 取枚举外值（如 `OK`） | 提案校验脚本实现后应拒绝（非 0 退出）；当前无脚本，人工核对判错 | 本设计 §2.2 |
| AC-D1-15 | 新增 D1 独立服务目录或独立部署 | 与 ADR-0001/边界冲突，拒收 | `docs/adr/0001-monorepo-consolidation.md`、`requirements/mvp-boundary.md` §6 |

### 4.4 提案能力验收（实现后适用，本轮不计通过）

- `repro/<issue_no>.md` 每条含全部必填字段；`expected` 与 `actual` 均非空。
- `host-matrix.md` 行覆盖 Windows 10 x86_64 至少 1 行 Cakewalk 扫描结果；`scan_result` 只取 §2.2 枚举值。
- `PERF_BASELINE.md` 修复前后两列齐全，`buffer_sizes` 固定 `[64,128,256]`。
- 证据校验脚本对枚举外值返回非 0；`GET /evidence/deepgliss`（若实现）缺身份头 → 401、viewer 越权写 → 403、超 60 次/分 → 429 `RATE_LIMITED`。
