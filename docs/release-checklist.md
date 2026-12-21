# hermes 发布检查单（REL-01）

> 适用：hermes 单仓库发布（当前候选 `0.1.0`）。版本号唯一来源是仓库根 `VERSION`；本文件只定义规则、检查项、命令与证据位置，
> 不代替 Hermes 复核。所有“当前已有记录”栏均指向仓库内真实文件/输出，执行发布时必须在目标 commit 上重新跑一遍并把输出贴进发布记录。
> 泳道：docs（REL-01）；依赖：CI-01（已完成）。

## 0. 发布产物与角色

| 项 | 规定 |
|---|---|
| 版本文件 | 仓库根 `VERSION`（纯 `MAJOR.MINOR.PATCH[-prerelease]`，不带 `v`、不带 `hermes` 前缀） |
| 变更记录 | 仓库根 `CHANGELOG.md`（Keep a Changelog 风格，必须保留 `## [Unreleased]` 段） |
| 检查单 | 本文件 `docs/release-checklist.md` |
| Git tag | `vX.Y.Z`（见第 3 节），只由 Hermes/维护者在合并后的 `main` 上打 |
| 执行人 | Hermes 主控（worker 不 commit、不 merge、不打 tag；只交文档与回执） |
| 发布记录 | 每次发布在签核表（第 7 节）填：版本 / commit / tag / 每项勾选与证据 / 阻塞项 |

## 1. 版本规则（Semantic Versioning 2.0.0）

### 1.1 号段含义

格式：`MAJOR.MINOR.PATCH[-PRERELEASE][+BUILD]`；`VERSION` 写 `0.1.0`，tag 写 `v0.1.0`。

- **MAJOR**：不兼容的公共接口/契约变更（如 `docs/adr/000x` 契约破坏性升级、HTTP API 破坏性变更、CLI 退出码语义变更）。
- **MINOR**：向后兼容的新增（新服务/新模板/新指标/新端点；`0.y.z` 初始开发阶段按 MINOR 递增功能集）。
- **PATCH**：向后兼容的缺陷修复、文档/测试/性能修正，不改公共行为。
- **PRERELEASE**：候选/预发布用 `-rc.N`（如 `0.1.0-rc.1`），排在对应正式版之前；`+BUILD` 不用于发布版本比较。
- **YANK / 撤回**：不删除已推送 tag、不改写已发布 tag；发新 PATCH/新 rc 并在 `CHANGELOG.md` 标注被替代原因。

### 1.2 版本号唯一来源与一致性检查

`VERSION` 是唯一发布版本号来源。仓库内现有两处硬编码需要与 `VERSION` 保持相等（REL-01 泳道只写文档，未改业务代码）：

- `audio/rust/Cargo.toml` 的 `[workspace.package] version`（当前 `0.1.0`，`slide-core / slide-midi / slide-app / slide-integration-tests` 通过 `version.workspace = true` 继承）；
- `services/audio_analyzer/hermes_audio_analyzer/__init__.py` 的 `__version__`（当前 `0.1.0`）。

**已知偏差（TODO，需 Hermes/后续任务决策）**：

- `audio/rust/chordglide/crates/cg-core/Cargo.toml` 与 `cg-plugin/Cargo.toml` 当前各自写死 `0.0.1`，不继承 workspace，也未纳入下方一致性断言；发布前需决定“对齐 `VERSION`”或“明确豁免为内部 crate 版本”。
- `services/warehouse/dbt_project.yml` 的 `version: '1.0.0'` 是 dbt 项目配置版本，不是发布版本，不参与一致性断言。

**CI 校验（可接入 `scripts/ci_local.py::gate_repo_consistency()`；REL-01 只出文档，未改脚本）**：

```python
# 需要 import re；ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_RE = r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?"
v = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
assert re.fullmatch(VERSION_RE, v), f"VERSION 非法: {v!r}"
cargo = re.search(
    r'(?ms)^\[workspace\.package\].*?^version\s*=\s*"([^"]+)"',
    (ROOT / "audio/rust/Cargo.toml").read_text(encoding="utf-8"),
).group(1)
pkg = re.search(
    r'__version__\s*=\s*"([^"]+)"',
    (ROOT / "services/audio_analyzer/hermes_audio_analyzer/__init__.py").read_text(encoding="utf-8"),
).group(1)
assert (cargo, pkg) == (v, v), f"版本不一致: VERSION={v} cargo={cargo} pkg={pkg}"
assert "## [Unreleased]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
print("VERSION_OK", v)
```

等价单行命令（目标 commit 上执行，期望输出 `VERSION_OK 0.1.0`）：

```bash
D:/python/python.exe -c "import pathlib,re; v=pathlib.Path('VERSION').read_text(encoding='utf-8').strip(); assert re.fullmatch(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?', v), 'invalid VERSION: '+repr(v); cargo=re.search(r'(?ms)^\[workspace\.package\].*?^version\s*=\s*\"([^\"]+)\"', pathlib.Path('audio/rust/Cargo.toml').read_text(encoding='utf-8')).group(1); pkg=re.search(r'__version__\s*=\s*\"([^\"]+)\"', pathlib.Path('services/audio_analyzer/hermes_audio_analyzer/__init__.py').read_text(encoding='utf-8')).group(1); assert cargo==pkg==v, (v,cargo,pkg); assert '## [Unreleased]' in pathlib.Path('CHANGELOG.md').read_text(encoding='utf-8'); print('VERSION_OK', v)"
```

**反例（非法输入必须被上述规则拒绝，示例见第 6 节自测）**：`0.1`（缺 PATCH）、`v0.1.0`（VERSION 不得带 `v`）、`01.0.0`（前导零）、空串/纯空白。

## 2. 发布检查单（逐项勾选，全部通过才可打 tag）

### A. 版本与变更记录

- [ ] **A1 版本号已按规则递增**且 `VERSION` 为合法 SemVer：`cat VERSION`；上一版对比 `git tag --sort=-v:refname | head -n 2`（首次发布记录“无上一 tag”）；证据：`VERSION`、步骤 A1 输出。
- [ ] **A2 版本号一致性检查通过**：执行第 1.2 节单行命令，期望 `VERSION_OK <版本>`；证据：命令输出（同时建议把第 1.2 节断言接入 `scripts/ci_local.py` 的 `repo-consistency` 门禁，接入后以 CI 输出为准）。
- [ ] **A3 `CHANGELOG.md` 有 `## [Unreleased]` 段且已把本次发布内容从 Unreleased 整理为 `## [X.Y.Z] - YYYY-MM-DD`**：`grep -n "^## \[" CHANGELOG.md`；证据：`CHANGELOG.md`。
- [ ] **A4 变更记录覆盖本次范围**：本次涉及的服务/模块/契约/安全修复逐条有 Added/Changed/Fixed/Security 归类并附证据路径；证据：`CHANGELOG.md` 与 `docs/traceability.md` 对照。
- [ ] **A5 候选/预发布标记正确**（如使用 `-rc.N`）：`VERSION` 与 tag 同号，发布说明写明正式版条件；证据：`VERSION`、发布说明。

### B. CI 全绿

- [ ] **B1 本地完整门禁全绿（不得只用 `--fast`）**：在仓库根执行 `D:/python/python.exe scripts/ci_local.py`，退出码 0 且末尾打印 `CI OK`；证据：命令输出摘要（各门禁 PASS/FAIL 与耗时）。门禁项：`ruff` / `unit-tests` / `dbt-build` / `e2e-playwright` / `rust-workspace` / `repo-consistency` / `contracts` / `security-audit`（见 `scripts/ci_local.py`）。已有基线记录：`scripts/ci_local.py` 与 `docs/traceability.md` 的 CI-01 行。
- [ ] **B2 远端 GitHub Actions 全绿**：`.github/workflows/ci.yml` 的 `python-tests`、`rust-tests` 在目标 commit 上通过；命令/入口：推送或 PR 后查看 Actions 运行页；证据：运行 URL/截图（需联网与 GitHub，离线环境记 TODO，不得口头声称通过）。
- [ ] **B3 仓库一致性门禁通过**：`D:/python/python.exe scripts/run_tests.py` 全绿 + 任务板/brief 数量对齐（`scripts/ci_local.py` 的 `repo-consistency` 会检查 `tasks/tasks.json` ↔ `tasks/briefs/*.md`、必需文档存在）；证据：输出摘要。注意不要信任 README 里可能过期的测试数字（本检查单只认目标 commit 重跑输出）。
- [ ] **B4 契约校验全绿**：`D:/python/python.exe scripts/ci_local.py` 的 `contracts` 门禁，或逐个执行 `services/warehouse/contracts/validate_contract.py`、`services/portal/contracts/gen_permission_matrix.py`、`services/copilot/contracts/validate_contract.py`、`services/plugins_kb/contracts/validate_schema.py`；证据：4/4 OK 输出。

### C. 任务板与测试证据齐全

- [ ] **C1 任务板 done 项证据齐全、且发布范围内无 TODO 阻塞**：`D:/python/python.exe scripts/traceability.py` 重生成 `docs/traceability.md` 后人工核对 done 行的“证据”列（当前基线：`docs/traceability.md` 记录 26/45 完成；REL-01 待 Hermes 验收；本候选未纳入项见 `CHANGELOG.md`）；证据：`docs/traceability.md`、`docs/03-任务板.md`。
- [ ] **C2 W6 门禁已完成**：独立验收 `TST-01` / `TST-02` / `TST-03`、浏览器验收 `PT-05`、独立复测 `ST-02` 均 done 且证据在 `docs/qa/`（当前基线为 todo，未完成前只能发候选 `-rc`，不得直接打正式 `v0.1.0`）；命令：`D:/python/python.exe scripts/traceability.py` 后核对 `docs/traceability.md` 对应行；证据：`docs/traceability.md`、`docs/qa/`。
- [ ] **C3 全仓 Python 单测通过**：`D:/python/python.exe scripts/run_tests.py`；证据：输出摘要（记录 `Ran N tests` / `OK`，以本次输出为准）。
- [ ] **C4 D2 音频 10 样本回归通过**：`cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regression/out`；证据：本次输出 + `docs/qa/d2-audio-regression.md`（历史记录：10/10 PASS、schema 100%、最大单文件 1.339s；`--stress 100` 100/100 PASS）。
- [ ] **C5 Playwright E2E 通过**：`cd services/audio_analyzer && D:/python/python.exe -m unittest discover -s e2e -t . -p "test_*.py" -v`；证据：6 tests OK 输出 + `docs/evidence/e2e/` 截图（历史记录见 `docs/06-全生命周期覆盖与缺口.md`）。
- [ ] **C6 Rust workspace 库测试通过**：`cd audio/rust && cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests`；证据：输出摘要（历史记录 36 passed，见 `audio/rust/README.md`）。
- [ ] **C7 安全基线扫描无高危**：`D:/python/python.exe scripts/audit_repo.py`；证据：输出 + `docs/qa/security-baseline-01.md` / `.json`（历史记录：高危 0、密钥命中 0、`.env` 未入库、大文件 0；1 项 LOW LICENSE 缺失见第 5 节）。
- [ ] **C8 本地可复现冒烟（服务启动）**：`docker compose config -q`（或 WSL 内同命令）校验编排；portal 启动后 `GET /healthz` 返回 200；证据：`docs/evidence/deploy-drill-01.md`（DEP-01，当前 TODO）。

### D. 部署与回滚方案

- [ ] **D1 部署演练记录已产出**：按 `DEP-01` 在 WSL 执行 `docker compose up -d`（postgres + portal），访问 `/healthz` 与 `/metrics` 并记录原始输出；证据：`docs/evidence/deploy-drill-01.md`（当前 TODO；依赖 `PT-02`、`PT-06`、`ING-02`）。
- [ ] **D2 备份/恢复可用**：`bash services/portal/scripts/backup.sh && bash services/portal/scripts/restore.sh` 在干净目录恢复后订单/审计一致；证据：`docs/runbook.md`（PT-06，当前 TODO；`services/portal/scripts/` 尚未交付）。
- [ ] **D3 回滚目标已确认**：记录回滚目标版本与 commit（上一 tag 或本版 commit 的逆操作）；命令 `git tag --sort=-v:refname | head -n 5` 与 `git rev-parse HEAD`；证据：发布记录（上一 tag、commit SHA）。
- [ ] **D4 回滚步骤已在演练中实跑**：按 `docs/runbook.md` 回滚到上一版本并计时，验证 `/healthz`、`/metrics`、关键数据一致；证据：`docs/evidence/deploy-drill-01.md` 回滚演练段（当前 TODO）。
- [ ] **D5 首发版本（v0.1.0）专门回滚方案已写明**：本版无上一正式 tag，回滚 = 放弃/删除本地 tag（未推送时 `git tag -d v0.1.0`；已推送则发布撤回说明并按 tag 规范发修复版）+ `git checkout <known-good-commit>` + 重建 portal 镜像 `docker compose build portal && docker compose up -d` + 重新验证 `/healthz`；数据层回滚依赖 D2 的备份恢复（当前无已交付的正式迁移，sqlite/DuckDB 为本地数据文件）。证据：发布记录、D2/D4 结果。

### E. 发布后验证

- [ ] **E1 镜像/产物可构建**：`docker build -f services/portal/Dockerfile -t hermes-portal:<版本> .` 成功；证据：构建输出摘要。
- [ ] **E2 tag 指向正确 commit 且为 annotated tag**：`git show --stat v<版本>`、`git describe --tags --exact-match HEAD`；证据：命令输出（tag 规范见第 3 节）。
- [ ] **E3 发布记录签核完成**：第 7 节签核表填写完整（版本、commit、tag、CI 输出位置、回滚目标、未决项）；证据：本次发布记录。

## 3. Git tag 规范

1. **命名**：`v<MAJOR>.<MINOR>.<PATCH>`，与 `VERSION` 完全一致（`VERSION=0.1.0` → tag `v0.1.0`；预发布 `VERSION=0.1.0-rc.1` → `v0.1.0-rc.1`）。`VERSION` 本身不写 `v`。
2. **类型**：annotated tag（带说明、打 tag 人与时间）：`git tag -a v0.1.0 -m "hermes v0.1.0"`；禁止 lightweight tag。
3. **位置**：只打在合并后的 `main` 发布 commit 上（Hermes 验收合并后）；worktree / 任务分支不打发布 tag。
4. **时机**：第 2 节全部勾选通过后由 Hermes/维护者创建；先本地 `git show v0.1.0` 核对，再 `git push origin v0.1.0`（推送需联网，离线环境记 TODO）。
5. **不可变**：已推送 tag 不移动、不删除、不重写；错误发布用新版本号（`PATCH` 或新 `rc`）修正，并在 `CHANGELOG.md` 说明。
6. **标签检查命令**：`git tag -n --sort=-v:refname`；`git show v0.1.0`；远端 `git ls-remote --tags origin`（需联网）。
7. **与 CHANGELOG 对应**：打 tag 后将 `CHANGELOG.md` 顶部 `[Unreleased]` 内容改为 `## [0.1.0] - YYYY-MM-DD`，并新开空 `## [Unreleased]`；`VERSION`、tag、CHANGELOG 标题、发布说明版本号四处一致（第 1.2 节断言可扩展检查 CHANGELOG）。

## 4. v0.1.0 候选说明

- **候选版本号**：`0.1.0`（`VERSION` 文件当前值；`audio/rust/Cargo.toml` workspace version 与 `hermes_audio_analyzer.__version__` 均为 `0.1.0`）。
- **定位**：首个可运行的整合基线候选（W0 底座 + W1–W4 已交付开发/测试 + W6 部分门禁），不是最终正式发布；**当前未创建 `v0.1.0` tag**。
- **已包含**：共享底座 BASE-01、口径与数据线（ING-01 / WH-01 / WH-02 / AU-07 / AU-06）、D2 audio_analyzer（AU-04 / TST-04 / E2E-01 / E2E-02）、Portal（PT-01 / PT-02 / PT-03）、Copilot（CP-01 / CP-02 / CP-03 / CP-04）、Rust workspace 合并（AU-01）、本地 CI 与安全基线（CI-01 / SEC-01）、追溯（REQ-01）；明细与证据见 `CHANGELOG.md` 和 `docs/traceability.md`（该文件生成时为 26/45 done）。
- **正式打 `v0.1.0` 前必须关闭的阻塞**：
  1. W6 门禁任务 `TST-01` / `TST-02` / `TST-03` / `PT-05` / `ST-02` 未完成（见 `docs/traceability.md`）→ 建议先发 `v0.1.0-rc.1`；
  2. `DEP-01` 部署与回滚演练、`PT-06` 备份恢复未完成 → 第 2 节 D 组无法勾选；
  3. 依赖漏洞/许可清单（第 5 节）中 `pip-audit` / `cargo-audit` / 许可扫描未执行，且存在 LICENSE 缺失 LOW 项与 root LICENSE 未决；
  4. 版本号唯一来源需收口：`cg-core` / `cg-plugin` 的 `0.0.1` 与 `VERSION` 的关系待决策；建议把第 1.2 节一致性断言接入 `scripts/ci_local.py` 后再发布。
- **可以确认的事实**：第 6 节自测（本文件与 `VERSION` / `CHANGELOG.md` 的存在性、格式、反例校验）在提交前的 worktree 内执行并记录在回执；未做的项均标 TODO，不编造数字。

## 5. 依赖与许可清单（含“需联网安装工具”边界）

> 原则：本仓库当前**没有** `requirements.txt` / Python 锁文件，也没有依赖许可扫描报告。下面只列出可从仓库文件直接确认的“声明依赖”；漏洞与许可结论在工具执行前一律为 **TODO / 未验证**，不得写成“无漏洞/已合规”。

### 5.1 直接依赖清单（来自仓库文件，离线可核对）

| 生态 | 依赖 | 声明/记录版本 | 来源文件 | 备注 |
|---|---|---|---|---|
| Python | fastapi | CI `>=0.110`；portal 镜像 `>=0.115,<1` | `.github/workflows/ci.yml`、`services/portal/Dockerfile` | 两处范围不一致，实际解析版本未锁定（TODO `pip freeze`） |
| Python | pydantic | `>=2` | `.github/workflows/ci.yml`、各服务 schema | v2 API |
| Python | uvicorn | `>=0.30,<1` | `services/portal/Dockerfile` | portal/audio web 运行 |
| Python | jinja2 | `>=3.1,<4` | `services/portal/Dockerfile` | 模板渲染 |
| Python | python-multipart | `>=0.0.9` | `services/portal/Dockerfile` | 表单/上传 |
| Python | httpx | 未在仓库声明固定版本 | `docs/qa/au06-batch-a-verification.md`、测试客户端使用 | 需补声明与版本锁定（TODO） |
| Python | playwright | `1.63.0`（环境记录） | `docs/06-全生命周期覆盖与缺口.md` | 仅 E2E 测试用，非运行时依赖 |
| Python | dbt-core + dbt-duckdb | 未在仓库声明版本；本机 `D:/python/Scripts/dbt.exe` | `services/warehouse/profiles.yml`（`type: duckdb`）、`README.md` | 版本需 `dbt --version` 记录（TODO） |
| Python | ruff | `0.17.8`（环境记录） | `docs/06-全生命周期覆盖与缺口.md` | 仅 lint |
| Rust | midly | `0.5` | `audio/rust/sonar-slide/crates/slide-midi/Cargo.toml`、`sonar-slide/tests/Cargo.toml` | 直接依赖 |
| Rust | eframe / rfd / serde / toml | `0.29` / `0.15` / `1` / `0.8` | `audio/rust/sonar-slide/crates/slide-app/Cargo.toml` | GUI crate（发布门禁跳 GUI 测试） |
| Rust | nice-plug / nice-plug-egui / egui | `=0.4.2` / `0.6.0` / `0.37.0` | `audio/rust/chordglide/crates/cg-plugin/Cargo.toml` | VST/egui crate |
| Rust | 传递依赖 | 见 `audio/rust/Cargo.lock` | `audio/rust/Cargo.lock` | 完整列表/版本以锁文件为准，许可与漏洞需工具扫描 |
| 系统/容器 | Python | `3.13`（本机 `D:/python`）/ CI `3.11` / 镜像 `python:3.13-slim` | `AGENTS.md`、`.github/workflows/ci.yml`、`services/portal/Dockerfile` | CI 与本地/镜像 Python 小版本不一致，发布前确认 |
| 系统/容器 | ffmpeg / ffprobe | 外部工具，不入库 | `services/audio_analyzer/README.md`、`docs/adr/0009-audio-metrics.md` | 默认从 `D:/Hermes/tools/ffmpeg/bin/` 找，可用环境变量覆盖；发布包不包含二进制 |
| 系统/容器 | postgres | 镜像 `postgres:16-alpine` | `docker-compose.yml` | 本地编排依赖 |
| 前端（vendored） | htmx | `1.9.12` | `services/portal/portal/static/htmx.min.js`、`docs/qa/pt03-dashboard-notes.md` | 离线 vendored；仓库内未见许可声明文件，许可待确认（TODO） |
| 外部数据 | 插件元数据 CSV | 输入 hash 记录于 manifest | `services/plugins_kb/data/manifest.json`、`services/plugins_kb/README.md` | 数据再分发许可/来源条款未记录（TODO） |

### 5.2 仓库与上游许可状态

- **根目录 LICENSE**：仓库根当前没有 `LICENSE` 文件（根目录条目：`.agents/ .github/ audio/ contrib/ docs/ platform/ scripts/ services/ tasks/ .env.example .gitignore AGENTS.md docker-compose.yml Makefile pyproject.toml README.md`）→ 发布前必须由 Hermes/法务决策项目许可（TODO）。
- **自有 Rust crate**：SEC-01 记录 `audio/rust/chordglide`、`audio/rust/sonar-slide` 缺 LICENSE（LOW，不擅自声明），见 `docs/qa/security-baseline-01.md`；发布前补齐或记录豁免决策（TODO）。
- **DeepGliss（D1）**：`contrib/deepgliss/README.md` 记录上游为 GPLv3，主仓库只放证据文档、代码在独立 fork 仓库；不得把 GPLv3 上游代码混入主仓库发布包（当前目录仅 `README.md`）。
- **第三方 Python/Rust/前端依赖许可**：**未收集**（需联网安装工具，见 5.3）；不得凭记忆填写许可证列表。
- **ffmpeg/ffprobe**：不作为仓库产物分发，仅运行环境外部工具；其许可（含构建选项差异）需部署时单独确认（TODO）。

### 5.3 漏洞与许可扫描：离线/联网边界

| 检查项 | 命令 | 是否需联网/安装 | 当前状态（2026-12-21） |
|---|---|---|---|
| 声明依赖清单 | 人工核对上表来源文件；`git ls-files` 查锁文件 | 否（离线） | 已完成（仅清单，非漏洞结论） |
| 仓库安全基线（密钥/.env/大文件/LICENSE） | `D:/python/python.exe scripts/audit_repo.py` | 否（本地脚本） | 已有记录：`docs/qa/security-baseline-01.md`（高危 0；LICENSE LOW 1）；发布时重跑 |
| Python 依赖漏洞 | `D:/python/python.exe -m pip install pip-audit`（需联网安装工具）→ `pip-audit`（PATH 未含脚本目录时用 `D:/python/Scripts/pip-audit.exe`；或对导出的 requirements/lock 执行 `pip-audit -r <lock>`） | **是（需联网安装 pip-audit，漏洞库需联网更新）** | **TODO / 未执行**；仓库无 Python 锁文件，需先 `D:/python/python.exe -m pip freeze > requirements.lock.txt` 并确认是否入库（TODO） |
| Python 依赖许可 | `D:/python/python.exe -m pip install pip-licenses`（需联网安装工具）→ `pip-licenses --format=markdown --with-urls`（PATH 未含脚本目录时用 `D:/python/Scripts/pip-licenses.exe`） | **是（需联网安装 pip-licenses）** | **TODO / 未执行**；结果落 `docs/qa/deps-license-01.md`（未创建） |
| Rust 依赖漏洞 | `cargo install cargo-audit`（需联网安装工具）→ `cd audio/rust && cargo audit` | **是（需联网安装 cargo-audit，RustSec 公告库需联网）** | **TODO / 未执行**；`Cargo.lock` 已存在，可离线测试但 `cargo test --offline` 不等于漏洞审计 |
| Rust 依赖许可 | `cargo install cargo-license`（或 `cargo install cargo-about`，均需联网安装工具）→ `cd audio/rust && cargo license` / `cargo about generate` | **是（需联网安装工具）** | **TODO / 未执行**；直接依赖见 5.1，传递依赖许可未收集 |
| GitHub Actions 远端结果 | 推送后查看 `.github/workflows/ci.yml` 运行页 | **是（需联网/GitHub 权限）** | **TODO / 未执行**（本地 `scripts/ci_local.py` 不能替代远端记录） |
| 发布后镜像构建/部署演练 | `docker build ...` / WSL `docker compose up -d` | 依赖本机 Docker/WSL 环境（非 PyPI/Crates 网络） | **TODO**（DEP-01 未完成） |

> 结论口径：离线能确认的只有“声明了哪些依赖、哪些许可文件缺失、基线扫描结果”；**“无已知漏洞 / 许可全部兼容”必须等 pip-audit、cargo-audit、pip-licenses、cargo-license 实际输出，当前一律写 TODO，不写 PASS**。

## 6. REL-01 自测记录

- **正例**：
  - 交付物存在且非空：`VERSION`、`CHANGELOG.md`、`docs/release-checklist.md`；
  - `VERSION` 为 `0.1.0`（合法 SemVer，与 `audio/rust/Cargo.toml` workspace version、`hermes_audio_analyzer.__version__` 一致）；
  - `CHANGELOG.md` 含 `## [Unreleased]`，且列出底座（BASE-01/AU-01/5 契约）与 D2（AU-04/TST-04/E2E-01/E2E-02）已交付项；
  - 本检查单每条为 `- [ ]` 可勾选项，并带命令与证据位置。
- **反例/非法输入（版本正则与来源一致性检查必须拒绝）**：
  - `VERSION` = `0.1`（缺 PATCH）→ 拒绝；
  - `VERSION` = `v0.1.0`（VERSION 不得带 `v`）→ 拒绝；
  - `VERSION` = `01.0.0`（前导零）→ 拒绝；
  - `VERSION` = 空串/纯空白 → 拒绝；
  - `VERSION` 与 `audio/rust/Cargo.toml` workspace version 或 `hermes_audio_analyzer.__version__` 不一致 → 拒绝。
- **实际执行输出**：提交前在 worktree `D:/xiangmu/hermes-wt/REL-01` 内运行第 1.2 节命令与上述反例脚本，把真实输出贴进 REL-01 回执（本文件不伪造命令输出）。

## 7. 发布签核表（每次发布复制填写）

| 版本（`VERSION`） | commit SHA | tag | 检查人/日期 | CI 输出证据位置 | 回滚目标 | 阻塞/豁免项 |
|---|---|---|---|---|---|---|
| `0.1.0-rc.?` / `0.1.0`（候选，未打 tag） | 待填 | 未创建 | REL-01 文档自测：见回执 | 本地 `scripts/ci_local.py` 历史记录（CI-01）；远端 Actions TODO | 首次发布无上一 tag，见 D5 | W6 独立验收（TST-01/02/03、PT-05、ST-02）、DEP-01、PT-06、依赖/许可审计 TODO |
