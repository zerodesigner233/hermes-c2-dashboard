# design/infrastructure/cicd-pipeline.md

## 依据

- `scripts/ci_local.py` – 8 道门禁（顺序）：`ruff`、`unit-tests`（`scripts/run_tests.py`）、`dbt-build`、`e2e-playwright`、`rust-workspace`、`repo-consistency`、`contracts`、`security-audit`（`scripts/audit_repo.py`）；`--fast` 跳过 `dbt-build` / `e2e-playwright` / `rust-workspace`。
- `.github/workflows/ci.yml` – 现有 CI 流水线（Python 测试、Rust 测试）。
- `platform/hermes_platform/rbac.py` – 权限枚举（viewer/user/admin）与 `has_permission`；`services/portal/contracts/permission_matrix.json` 由 `contracts` 门禁校验。
- `X-Hermes-Role` – 请求头鉴权；`tests/acceptance/security/` 的 140 条负向用例（含 124 格 RBAC 矩阵）由 `unit-tests` 门禁执行（`scripts/run_tests.py` 发现 tests/）。
- `requirements/enterprise-requirements.md` – 明确 OAuth2/多租户/计费为待建。
- `scripts/check_sdlc.py` – SDLC 文档波次验收器（`--wave W8|W9`，退出码 0=全 PASS / 1=有 FAIL / 2=参数错）。

## 目标

- 设计 SDLC 门禁扩展：在现有 8 道门禁基础上，增加设计文档完整性门禁 `design-doc-validate`，复用验收器 `scripts/check_sdlc.py`（它已校验 ≥5 文件、四节齐全、关键词、引用真实路径、不发明端点/表/指标）。
- 明确 K8s/Helm/Flyway/Grafana/SonarQube 为非目标或给出本地等价物（`scripts/ci_local.py` 8 道门禁 + `scripts/check_sdlc.py`）。

## 迁移步骤

1. 在 `scripts/ci_local.py` 的 `main()` 中新增 `run_gate("design-doc-validate", lambda: _run([sys.executable, str(ROOT / "scripts" / "check_sdlc.py"), "--wave", "W9"], ROOT))`（W8 收口后可追加 `--wave W8`）；退出码 0=PASS，1=FAIL（有检查项不通过），2=参数/任务号错误。
2. 在 `.github/workflows/ci.yml` 的 Python job 中加等价的 `python scripts/check_sdlc.py --wave W9` 步骤。
3. 保持 `scripts/ci_local.py` 现有 8 道门禁的语义与顺序不变，新门禁只做追加。
4. 设计口径：design 目录的完整性由 `scripts/check_sdlc.py` 兜底；不引入 SonarQube / 覆盖率插件（沿用「按模块验收」口径，覆盖率数字如实记录不虚报）。

## 非目标

- 不部署 Jenkins、GitLab CI、ArgoCD 等外部 CI 系统。
- 不使用 Kubernetes、Helm、Flyway、Grafana、SonarQube 等组件。
- 不修改 `scripts/ci_local.py` 的现有门禁逻辑。
- 不将 CI 密钥写入仓库。
