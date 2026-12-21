# hermes 部署与运维 runbook（PORTAL / 备份 / 恢复 / 回填 / 回滚）

> 适用：`services/portal`（作品站 + 交易交付 + 看板）、`services/ingest`（采集/死信）、`services/warehouse`（dbt/DuckDB）。
> 交付范围：PT-06（`services/portal/scripts/backup.sh`、`services/portal/scripts/restore.sh`、本文件）。
> 约定：**命令均在仓库根目录执行**（标注另有所在目录的除外）；示例中的 `D:/python/python.exe` 是本机 Python 3.13 路径，其他环境用 `HERMES_PYTHON` 或等价的 `python3` 覆盖。
> **重要**：本文中所有“执行记录”在 PT-06 交付时均为**待执行**，标记为 `待执行 / 由执行人填写` 的表格不得预填或编造输出；执行人跑完后把真实输出摘要填回即可。

---

## 0. 前置条件与目录约定

### 0.1 目录与文件归属

| 路径 | 说明 | 是否入库 |
|---|---|---|
| `data/` | portal 运行数据目录（sqlite + 私有商品文件），默认由 `backup.sh` 使用 | 否（gitignore） |
| `data/portal_store.db` | 订单/商品/用户/支付事件/下载令牌（`PortalStore`） | 否 |
| `data/audit.db` | 审计日志（`hermes_platform.audit.AuditLog`） | 否 |
| `data/portal_idem.db` | 幂等键（`hermes_platform.idempotency.IdempotencyStore`） | 否 |
| `data/private_products/` | 私有商品文件目录（默认私有文件位置） | 否 |
| `data/backups/<UTC 时间戳>/` | 备份产物目录 | 否 |
| `data/backups/LATEST` | 最近一次成功备份的绝对路径指针（纯文本，不是符号链接） | 否 |
| `data/restore-drill/restore-<UTC 时间戳>/` | 默认恢复演练目标目录（干净目录） | 否 |

> 隐私红线：备份产物包含订单、审计、私有商品文件，可能含个人信息/未公开内容。**不得**提交到 git、塞进 prompt 或放到公开可读目录；异地留存需自行加密（脚本本身不做加密）。

### 0.2 工具要求

- `bash`（git-bash / WSL / Linux 均可）与带 `sqlite3` 标准库的 Python 3.10+（本机 `D:/python/python.exe`）。
- Python 查找顺序：`HERMES_PYTHON`（显式指定）→ `python3` → `python` → `D:/python/python.exe` → `/d/python/python.exe`。
- 可选：`docker` + `docker compose`（portal 容器启动，见 §1.2）；`dbt`（`D:/python/Scripts/dbt.exe`，回填/重跑，见 §3）；`mariadb-dump` / `mariadb`（MySQL 客户端，MariaDB 备份模式，见 §2.3）。

### 0.3 环境变量总表

| 变量 | 用于 | 默认值 | 说明 |
|---|---|---|---|
| `HERMES_PYTHON` | backup/restore | 自动探测 | 指定 Python 解释器（必须能用 `sqlite3/json/hashlib`） |
| `HERMES_ENV` | backup | `dev` | `prod`/`production` 时**禁止自动造演示数据**，源库缺失直接失败（exit 3） |
| `HERMES_PORTAL_DATA_DIR` | backup | `data` | portal 数据目录（相对仓库根或绝对路径） |
| `HERMES_PORTAL_STORE_DB` | backup | `<DATA>/portal_store.db` | 订单库 sqlite 路径 |
| `HERMES_AUDIT_DB_PATH` | backup | `<DATA>/audit.db` | 审计库 sqlite 路径（与 portal 应用同名环境变量） |
| `HERMES_IDEMPOTENCY_DB_PATH` | backup | `<DATA>/portal_idem.db` | 幂等库 sqlite 路径 |
| `HERMES_PRIVATE_FILES_DIR` | backup | `<DATA>/private_products` | 私有商品文件目录 |
| `HERMES_BACKUP_ROOT` | backup/restore | `data/backups` | 备份根目录（`LATEST` 也在这里） |
| `HERMES_BACKUP_ENGINE` | backup | `sqlite` | `sqlite` 或 `mariadb`（`--engine` 优先） |
| `HERMES_BACKUP_KEEP` | backup | `0` | 保留最近 N 份（0=不清理；`--keep` 优先） |
| `HERMES_RESTORE_ROOT` | restore | `data/restore-drill` | 默认恢复目标根目录 |
| `HERMES_RESTORE_DB` | restore | 空 | MariaDB 恢复目标库名（`--target-db` 优先） |
| `HERMES_MARIADB_HOST` | backup/restore | `127.0.0.1` | MariaDB 主机 |
| `HERMES_MARIADB_PORT` | backup/restore | `3306` | MariaDB 端口（1–5 位数字） |
| `HERMES_MARIADB_DB` | backup | `hermes` | MariaDB 业务库名（字母/数字/下划线，1–64 位） |
| `HERMES_MARIADB_USER` | backup/restore | `hermes` | MariaDB 用户 |
| `HERMES_MARIADB_PASSWORD` | backup/restore | 空（回退 `MYSQL_PWD`） | 只通过子进程环境变量 `MYSQL_PWD` 传，不出现在命令行与日志 |
| `HERMES_MARIADB_DUMP` | backup | 自动探测 `mariadb-dump`/`mysqldump` | 备份工具路径覆盖 |
| `HERMES_MARIADB_CLIENT` | backup/restore | 自动探测 `mariadb`/`mysql` | 客户端路径覆盖 |

### 0.4 脚本退出码约定

| 脚本 | 退出码 0 | 退出码 1 | 退出码 2 | 退出码 3 |
|---|---|---|---|---|
| `backup.sh` | 备份成功 | 备份/完整性/表指纹失败 | 参数非法（未知选项、非法引擎、`--keep` 非整数、`--out` 非空） | 运行环境或源库缺失（找不到 Python、prod 下源库不存在、找不到 MariaDB 工具） |
| `restore.sh` | 恢复并自检 PASS（或 `--verify-only` 通过） | 完整性校验失败 / 恢复失败 / 自检 FAIL | 参数或目标目录非法（未知参数、目标非空未加 `--force`、目标与备份/仓库重叠、缺 `--target-db`） | 运行环境缺失（Python / MariaDB 客户端 / 手工指定的工具不存在） |

---

## 1. 启动（Start）

### 1.1 本地直接启动 portal（开发/演练）

> **已知接线缺口（务必注意）**：`services/portal/portal/app.py:604-605` 的全局入口 `portal.app:app` 只用 `HERMES_AUDIT_DB_PATH` 接了审计库；`create_app()` 的 `store_db_path` / `idem_db_path` 默认都是 `:memory:`。直接用 `uvicorn portal.app:app` 启动时**订单与幂等数据不会落盘**，`backup.sh` 默认找的 `data/portal_store.db` / `data/portal_idem.db` 也不会有真实运行数据。需要持久化时用下面的 factory 方式显式传入三个路径。

```bash
# 方式 A：持久化启动（订单/幂等/审计都落 data/，与 backup.sh 默认路径一致）
cd <仓库根>/services/portal
PYTHONPATH=../platform:. D:/python/python.exe -c "import uvicorn; from portal.app import create_app; app=create_app(audit_db_path='../../data/audit.db', store_db_path='../../data/portal_store.db', idem_db_path='../../data/portal_idem.db'); uvicorn.run(app, host='127.0.0.1', port=8000)"

# 方式 B：README 的本地 dev 入口（仅审计库可由 HERMES_AUDIT_DB_PATH 指定，订单/幂等为内存态）
cd <仓库根>/services/portal
PYTHONPATH=../platform:. D:/python/python.exe -m uvicorn portal.app:app --port 8000
```

启动后验证：

```bash
curl -sf http://127.0.0.1:8000/healthz
# 期望：{"status":"ok","service":"portal","version":"..."}
```

演示账号（dev 默认，生产必须用 `HERMES_PORTAL_USERS` 覆盖）：`admin:admin123` / `user:user123` / `viewer:viewer123`；生产必须设置 `HERMES_PORTAL_SECRET`，`HERMES_COOKIE_SECURE=1` 走 HTTPS。

### 1.2 Docker Compose 启动 portal

```bash
cp .env.example .env
docker compose up -d portal
curl -sf http://127.0.0.1:8000/healthz
```

注意 `docker-compose.yml` 中 portal 挂载命名卷 `portal_data:/app/data`，容器内 `HERMES_AUDIT_DB_PATH=/app/data/audit.db`。**容器内 `/app/data` 不是宿主机仓库的 `data/`**：对容器部署做备份时，要么把 `HERMES_*` 指向宿主机实际挂载路径，要么在容器/挂载卷内执行备份脚本（见 §2.2 注意项）。Docker 构建上下文必须是仓库根（`docker compose build portal` 已按此配置）。

### 1.3 启动 ingest API（死信重放/查询）

```bash
cd <仓库根>/services/ingest
PYTHONPATH=../platform:../warehouse:. D:/python/python.exe -m uvicorn hermes_ingest.api.main:app --port 8002
curl -sf http://127.0.0.1:8002/healthz
# 期望：{"status":"ok","service":"ingest","version":"..."}
```

> **当前限制**：全局 `hermes_ingest.api.main:app` 使用 `IngestStore(":memory:")`（并写入 demo 种子）和默认内存 DLQ；重启即丢，且不读环境变量里的持久化路径。生产或需要跨重启重放死信时，需通过 `create_ingest_app(store=IngestStore("<db路径>", dlq=DeadLetterQueue("<dlq路径>")), audit_db_path=..., replay_handler=...)` 显式装配（见 §5）。

### 1.4 启动仓库数据仓（可选）

`services/warehouse` 是 dbt 项目（DuckDB），按 §3.2 执行 `dbt build` 生成/刷新模型；`profiles.yml` 的 DuckDB 路径可用 `HERMES_WAREHOUSE_PATH` 覆盖。

---

## 2. 备份（Backup）

### 2.1 sqlite 默认模式（PT-06 验证命令覆盖的路径）

```bash
# 一键备份 + 恢复演练（worktree / 新环境可直接跑；非 prod 且无源库时会自动写入合成演示数据）
bash services/portal/scripts/backup.sh && bash services/portal/scripts/restore.sh
```

`backup.sh` 支持参数：

```bash
bash services/portal/scripts/backup.sh [--engine sqlite|mariadb] [--out DIR]
                                       [--seed-demo] [--no-seed] [--keep N]
```

行为要点：

- **输出目录**：默认 `data/backups/<UTC 时间戳>/`（`<UTC 时间戳>` 形如 `20261221-031500`，同秒冲突自动加 `-1`）；`--out DIR` 可指定目录，但目标已存在且非空时拒绝（exit 2）。先写 `<OUT>.tmp-$$` 临时目录，全部成功后再 `mv` 成正式目录，最后原子更新 `data/backups/LATEST`。
- **演示造数（仅非 prod，自动/`--seed-demo`）**：当 `HERMES_ENV` 不是 `prod`/`production`，且订单库缺失或 `orders=0` 时，脚本会调用真实模块（`PortalStore` / `PaymentService` / `AuditLog` / `IdempotencyStore`）写入确定性的合成演示数据：`demo-1`（已支付并交付、含下载令牌）、`demo-private-1`（已取消）、`demo-private-2`（待支付），以及 `demo-private-1.txt` / `demo-private-2.txt` 私有文件。
- **生产保护**：`HERMES_ENV=prod`（或 `production`）时**绝不自动造数**；源库缺失直接 exit 3，`orders=0` 按空数据备份并打印提示。`--no-seed` 只初始化缺失 sqlite 的空 schema，不造演示数据。
- **备份内容**（`manifest.json` 记录全部元数据）：

| 文件/目录 | 说明 |
|---|---|
| `portal_store.sqlite3` | 订单库一致性快照（sqlite online backup API，不是裸拷贝） |
| `audit.sqlite3` | 审计库快照 |
| `idempotency.sqlite3` | 幂等库快照 |
| `private_products/**` | 私有商品文件副本（保持相对路径） |
| `manifest.json` | `schema_version`、`engine`、创建时间、各库表行数与内容 sha256、各文件 sha256、私有文件清单、warnings |
| `checksums.sha256` | 备份目录内除自身外所有文件的 sha256 清单（`<hex>  <相对路径>`，每行两个空格） |

- **表指纹**：`users(username)` / `products(product_id)` / `orders(order_no)` / `payment_events(id)` / `download_tokens(id)` / `audit_log(id)` / `idempotency_keys(key)` 按主键排序后连同列名一起做 JSON 规范化哈希，写入 manifest。恢复自检会用同一算法重算比对。
- **成功输出**（字段说明，真实数值以运行输出为准）：

```text
[backup] bootstrap: ...（或 seeded synthetic demo dataset orders=3 ...）
[backup] snapshot portal_store: file=portal_store.sqlite3 sha256=... tables=[users=..., products=..., orders=3, payment_events=1, download_tokens=1]
[backup] snapshot audit: file=audit.sqlite3 sha256=... tables=[audit_log=...]
[backup] snapshot idempotency: file=idempotency.sqlite3 sha256=... tables=[idempotency_keys=1]
[backup] private_files=2 manifest=manifest.json checksums=... entries warnings=0
[backup] summary engine=sqlite orders=3 audit_log=...
[backup] LATEST=<绝对路径>/data/backups/<UTC 时间戳>
[backup] OK backup_dir=<绝对路径>/data/backups/<UTC 时间戳>
```

### 2.2 定时备份（cron / Windows 任务计划程序）

**Linux / WSL / git-bash cron**（示例：每天 03:15 UTC，生产模式，保留 14 份；按实际仓库路径改 `cd` 目标）：

```cron
15 3 * * * cd /d/xiangmu/hermes && HERMES_ENV=prod HERMES_PYTHON=D:/python/python.exe HERMES_BACKUP_KEEP=14 bash services/portal/scripts/backup.sh >> data/backups/backup.log 2>&1
```

**Windows 任务计划程序（schtasks）**（示例：每天 03:15，用 Git Bash 执行；`<repo>` 换成实际仓库根，例如 `D:\xiangmu\hermes`）：

```powershell
schtasks /Create /TN "hermes-portal-backup" /SC DAILY /ST 03:15 /F /TR "C:\Program Files\Git\bin\bash.exe -lc \"cd /d/xiangmu/hermes && HERMES_ENV=prod HERMES_PYTHON=D:/python/python.exe HERMES_BACKUP_KEEP=14 bash services/portal/scripts/backup.sh >> data/backups/backup.log 2>&1\""
```

定时任务注意事项：

1. **保留策略**：`--keep N` / `HERMES_BACKUP_KEEP=N` 只删除各备份目录中除当前这份外的旧目录（按 mtime+目录名排序），不会删除备份根目录里的 `LATEST`。
2. **退出码监控**：定时任务应把非 0 退出码接入告警（0/1/2/3 见 §0.4）；`backup.log` 需定期轮转，避免无限增长。
3. **Docker 部署**：`docker-compose.yml` 的 portal 把数据放在命名卷 `portal_data:/app/data`（容器内）。在宿主机跑 `backup.sh` 默认读仓库根 `data/`，**备份不到容器卷**。两种做法：
   - 在容器内挂载仓库根或单独备份卷执行脚本；或
   - 把 `portal_data` 卷挂到宿主机固定路径后，用 `HERMES_PORTAL_DATA_DIR=<宿主挂载路径>`、`HERMES_PORTAL_STORE_DB=<...>/portal_store.db`、`HERMES_AUDIT_DB_PATH=<...>/audit.db`、`HERMES_IDEMPOTENCY_DB_PATH=<...>/portal_idem.db`、`HERMES_PRIVATE_FILES_DIR=<...>/private_products` 指向它。
4. **先确认端口/进程写入一致性**：sqlite 快照用 online backup API 并带 30s busy timeout；仍建议备份窗口避开高峰，且将备份目录放在与数据目录不同的磁盘/异地位置（脚本不负责异地复制）。
5. **MariaDB 部署**：当前 portal 应用代码（`services/portal/portal/store/models.py`）与 `docker-compose.yml` 只使用 sqlite，未接 MariaDB。MariaDB 备份模式为后续切换/部署契约预留，需单独实跑验证（见 §2.3）。

### 2.3 MariaDB 模式（可选，切换 MariaDB 后使用）

```bash
# 凭据只放环境变量（不要写进命令行/README/日志）
export HERMES_MARIADB_HOST=127.0.0.1
export HERMES_MARIADB_PORT=3306
export HERMES_MARIADB_DB=hermes
export HERMES_MARIADB_USER=hermes
export HERMES_MARIADB_PASSWORD='***'
bash services/portal/scripts/backup.sh --engine mariadb --keep 14
```

- 依赖：`mariadb-dump`（或 `mysqldump`）+ `mariadb`（或 `mysql`）；找不到工具 exit 3。可用 `HERMES_MARIADB_DUMP` / `HERMES_MARIADB_CLIENT` 指定完整路径。
- 备份产物：`portal_mariadb.sql`（`--single-transaction --quick --routines --triggers --events --hex-blob` 逻辑 dump）+ `audit.sqlite3` + `idempotency.sqlite3`（审计/幂等仍是 sqlite 快照）+ `private_products/**` + `manifest.json`（`engine=mariadb`，含 `portal_mariadb` 表行数/内容指纹）+ `checksums.sha256`。
- 密码只通过子进程环境变量 `MYSQL_PWD` 传入，不出现在命令行参数与脚本输出中；失败时 stderr 会截断显示客户端错误。
- **未验证声明**：默认验证命令只覆盖 sqlite 模式；MariaDB 分支需要真实 MariaDB 实例才能实跑，交付时未在本机执行（见回执“未完成项”）。恢复时使用 `--target-db <干净库名>`，且拒绝与备份源库同名（见 §4.4）。

### 2.4 私有商品文件备份说明

- **默认源目录**：`data/private_products/`（可用 `HERMES_PRIVATE_FILES_DIR` 覆盖）。脚本按文件树复制所有普通文件到备份目录的 `private_products/` 下，保持相对路径；每个文件在 `manifest.private_files["private_products/<相对路径>"]` 记录 `sha256` 和 `size`，并计入 `checksums.sha256`。
- **符号链接**：源目录中的符号链接会被跳过并在 `manifest.warnings` 记录 `跳过符号链接: ...`，不会跟随复制；需要备份链接目标文件时请直接放实体文件。
- **目录不存在**：按空集合备份并打印提示，不失败。
- **大文件/容量**：每次备份都全量复制私有文件，不做去重/增量；请预留磁盘空间并配合 `--keep` 控制份数，或把大文件单独放对象存储并记录引用（当前脚本不集成对象存储）。
- **权限与保密**：备份目录包含付费/未公开商品文件与订单数据，脚本**不加密**。请限制目录权限（如 `chmod 700 data/backups` / 仅服务账号可读），异地归档使用加密通道/加密盘；不要把 `data/` 或备份目录入 git。
- **路径注意**：`products.file_path` 在订单库中保存的是商品源文件的绝对路径（如 `D:\...\data\private_products\demo-private-1.txt`）。把恢复结果搬到另一台主机/另一个目录时，数据库里的旧路径可能失效，需按新位置更新 `products.file_path`（或保持原路径挂载）。恢复脚本只负责把私有文件放回 `<restore-target>/private_products/` 并校验 sha256，不改库内路径。
- **避免重叠**：不要把 `HERMES_PRIVATE_FILES_DIR` 设到 `HERMES_BACKUP_ROOT` 内部（或反之），否则备份会递归/自包含；建议保持默认的 `data/private_products` 与 `data/backups` 并列。

---

## 3. 重跑与回填（Rerun / Backfill）

### 3.1 全仓回归 / 本地 CI 重跑

```bash
D:/python/python.exe scripts/run_tests.py
D:/python/python.exe scripts/ci_local.py          # 完整门禁；--fast 可跳慢门禁
```

### 3.2 数据仓 dbt 重跑与按日回填

`as_of_date` 是 dbt var（默认 `2026-12-20`，`is_active/days_to_deadline` 按它计算）；回填指定日期时用 `--vars` 显式覆盖：

```bash
cd services/warehouse
# 常规重跑（用默认 as_of_date）
D:/python/Scripts/dbt.exe build --profiles-dir .

# 按指定日期回填（重复执行幂等；把日期换成目标业务日）
D:/python/Scripts/dbt.exe build --profiles-dir . --vars '{"as_of_date":"2026-12-21"}'

# 幂等自检：同一 as_of_date 重跑两次，快照应完全一致
D:/python/python.exe scripts/snapshot.py > s1.json
D:/python/Scripts/dbt.exe build --profiles-dir . --vars '{"as_of_date":"2026-12-21"}'
D:/python/python.exe scripts/snapshot.py > s2.json
diff s1.json s2.json
```

- DuckDB 文件位置取 `HERMES_WAREHOUSE_PATH`（缺省 `D:/xiangmu/hermes/services/warehouse/warehouse.duckdb`，按实际部署覆盖到持久化路径）。
- 改 seeds 后先 `D:/python/python.exe seeds/build_seeds.py` 再 `dbt build`。
- 回填前建议先跑一次 `bash services/portal/scripts/backup.sh` 留存 portal 数据（dbt/DuckDB 可从 seeds/源数据重建，不属于 sqlite 备份脚本范围）。

### 3.3 采集（ingest）重跑

`IngestStore` 的落库是幂等 upsert：同一公告 `url` / 同一岗位 `dedupe_key` 重跑不会新增行，`first_seen` 保持不变、`last_seen` 更新，解析失败进死信不中断批次。

- **库入口**（当前没有独立的采集 runner CLI；ING-02 只提供只读/运维 API）：
  - 适配器 + 列表项重跑：`ingest_items(adapter, items, store, now=..., as_of=date(YYYY, M, D))`（单条 `fetch_detail` 抛 `ParseError` 时 `store.record_failure(...)` 写入死信，返回 `{"ok": n, "failed": m}`）。
  - 已有记录重放：`store.ingest(records, now=..., as_of=...)`，返回 `announcements_created/updated`、`positions_created/updated`。
  - 历史日期回填：调用 `ingest_items(..., as_of=date(2026, 12, 21))` 或 `store.ingest(records, as_of=...)`，`is_active` / `needs_manual_review` 按 `as_of` 计算。
- **重跑验证 SQL**（对 `IngestStore` 使用的 sqlite 库）：重跑前后对比 `SELECT COUNT(*) FROM announcements`、`SELECT COUNT(*) FROM positions`、`SELECT first_seen, last_seen FROM announcements WHERE url=?`；行数不变且 `first_seen` 不变、`last_seen` 前进即为幂等。
- **注意**：全局 API 默认 `:memory:`，见 §1.3；持久化重跑需自己装配 `IngestStore("<db路径>", dlq=DeadLetterQueue("<dlq路径>"))`。

### 3.4 支付回调重放（幂等验证）

`POST /store/payments/webhook` 的四层幂等（`payment_events.event_id UNIQUE` → `IdempotencyStore.run_once("pay:<event_id>")` → 状态机 → “无有效令牌才签发”）保证同一 `event_id` 重放只生效一次：响应 `duplicate=true`、`fulfilled=false`；审计追加 `payment.duplicate`，但 `payment.applied` / `fulfill.done` / `download_tokens` 不会翻倍。验签：`X-Pay-Signature = hex(HMAC_SHA256(HERMES_PAY_SECRET, f"{timestamp}.{raw_body}"))`，时间窗 ±300s，验签先于解析。不要在生产用真实支付凭据做手工重放；演练用沙箱密钥和合成订单。

---

## 4. 恢复演练（Restore Drill）

> 验收口径：`restore.sh` 在**干净目录**恢复后订单/审计数据一致，由脚本自检输出 `SELF-CHECK PASS ...` + `RESTORE OK ...`，并落盘 `<target>/restore-summary.json`。
> 本章节可逐条照做；把真实输出填入 §4.6 记录表。**本节不含已执行结果**，表格初始为待执行。

### 4.1 演练命令（最小完整流程）

```bash
# 1) 备份（非 prod 的干净 worktree 会自动造合成演示数据；已有数据则直接备份真实数据）
bash services/portal/scripts/backup.sh

# 2) 只校验备份完整性（可选，不落盘）
bash services/portal/scripts/restore.sh --verify-only

# 3) 恢复到默认干净目录 data/restore-drill/restore-<UTC 时间戳> 并自检
bash services/portal/scripts/restore.sh

# 4) 查看恢复摘要（记录到 §4.6）
cat <上一步输出中的 RESTORE OK target=...>/restore-summary.json
```

`restore.sh` 用法：

```bash
bash services/portal/scripts/restore.sh [BACKUP_DIR] [--target DIR] [--force]
                                       [--verify-only] [--target-db NAME]
```

- `BACKUP_DIR` 省略：取 `$HERMES_BACKUP_ROOT/LATEST` 指向的目录；没有 `LATEST` 时取 `$HERMES_BACKUP_ROOT` 下最新含 `manifest.json` 的目录；都没有则 exit 2。
- `--target DIR` 省略：新建 `data/restore-drill/restore-<UTC 时间戳>`（同秒冲突加 `-1`）。目标已存在且非空默认拒绝（exit 2）；显式 `--force` 才清空重建。
- 恢复时安全检查：拒绝恢复到文件系统根、仓库根/上级目录；拒绝目标与备份目录重叠；拒绝备份目录内符号链接；`checksums.sha256` 校验格式、路径穿越、重复条目、缺文件、清单外多余文件与所有 sha256；校验 `manifest.json` 的 `schema_version=1`、`engine`、数据库键与表指纹格式、私有文件清单。
- 恢复内容：`portal_store.db` / `audit.db` / `portal_idem.db`（sqlite 引擎）、`private_products/**`、`restore-summary.json`。
- 自检项（全部通过才打印 `SELF-CHECK PASS ...` 并写摘要）：
  1. 每个 sqlite 恢复文件的 `PRAGMA integrity_check` 为 `ok`，文件 sha256 与 manifest 一致；
  2. 各表行数 + 内容 sha256 与 manifest 完全一致；
  3. 私有文件 sha256 与 manifest 一致，无缺失/多余/符号链接；
  4. 业务交叉一致性：每个订单都有 `order.created` 审计；`DELIVERED` 订单都有 `fulfill.done` 审计与下载令牌记录；`payment_events`、审计中 `resource=order` 的 `resource_id` 不指向不存在的订单。
- 退出码：`0` 成功；`1` 校验/恢复/自检失败；`2` 参数或目标目录非法；`3` 环境缺失。

### 4.2 期望输出形态（示例格式，数值以现场输出为准）

```text
[backup] ...
[backup] LATEST=<repo>/data/backups/<ts>
[backup] OK backup_dir=<repo>/data/backups/<ts>
[restore] checksums OK (<N> files, manifest schema_version=1)
[restore] backup=<repo>/data/backups/<ts> engine=sqlite
[restore] target=<repo>/data/restore-drill/restore-<ts>
[restore] restored portal_store: portal_store.sqlite3 -> portal_store.db
[restore] restored audit: audit.sqlite3 -> audit.db
[restore] restored idempotency: idempotency.sqlite3 -> portal_idem.db
[restore] restored private_files=<K> -> <target>/private_products
[self-check] integrity: audit=ok idempotency=ok portal_store=ok
[self-check] counts: orders=<n> products=<n> users=<n> payment_events=<n> download_tokens=<n> audit_log=<n> idempotency_keys=<n> private_files=<n>
[self-check] content-hash: audit=ok idempotency=ok portal_store=ok
[self-check] cross-check: orders=<n> delivered=<n> missing_order_created_audit=0 missing_fulfill_audit=0 delivered_without_token=0 orphan_payment_events=0 orphan_order_audits=0
SELF-CHECK PASS orders=<n> audit=<n> payment_events=<n> tokens=<n> idempotency_keys=<n> private_files=<n>
RESTORE OK target=<target>
```

在干净 worktree（自动演示造数）下，预期合成数据为 `orders=3`（1 DELIVERED + 1 CANCELLED + 1 PENDING_PAYMENT）、`payment_events=1`、`download_tokens=1`、`idempotency_keys=1`、`private_files=2`；`audit_log` 为对应审计追加条数（以实际输出为准）。**实际数字必须由执行人跑出并记录，不得照抄本段示例。**

### 4.3 反例 / 非法输入验证（提交自测必做至少 1 个）

以下命令都会在失败时返回非 0；在 `set -e` 的 shell 中请单独执行并观察 `echo $?`（或包在 `set +e` 里）。

```bash
# 反例 A：目标目录非空未加 --force → 应 exit 2，且不破坏原目标内容
bash services/portal/scripts/restore.sh
bash services/portal/scripts/restore.sh --target data/restore-drill/restore-<同上一次的时间戳>; echo "rc=$?"
# 期望 stderr: [restore] ERROR: 目标目录非空，拒绝覆盖（换干净目录或显式加 --force）: ...
# 期望 rc=2

# 反例 B：非法参数 → 应 exit 2
bash services/portal/scripts/backup.sh --engine oracle; echo "rc=$?"
# 期望 stderr: [backup] ERROR: 不支持的 --engine: 'oracle'（可选 sqlite|mariadb）
# 期望 rc=2

# 反例 C：篡改备份文件 → 应 exit 1（在副本上操作，勿改真实备份）
cp -r data/backups/<ts> data/backups/tampered-copy
printf 'x' >> data/backups/tampered-copy/portal_store.sqlite3
bash services/portal/scripts/restore.sh data/backups/tampered-copy --verify-only; echo "rc=$?"
# 期望 stderr: [restore] FAIL: 校验和不匹配: portal_store.sqlite3（期望 ...，实际 ...）
# 期望 rc=1；验证完删除 data/backups/tampered-copy

# 反例 D：prod 模式缺源库不自动造数 → 应 exit 3
HERMES_ENV=prod HERMES_PORTAL_DATA_DIR=data/empty-prod-demo bash services/portal/scripts/backup.sh --out data/backups/should-not-exist; echo "rc=$?"
# 期望 stderr: [backup] ERROR: 生产环境源库不存在: ...（先启动/迁移；演练可用 --seed-demo）
# 期望 rc=3（注意：该命令会创建空的 data/empty-prod-demo 目录，验证后可删）

# 反例 E：拒绝恢复到仓库根 → 应 exit 2
bash services/portal/scripts/restore.sh --target .; echo "rc=$?"
# 期望 stderr: [restore] ERROR: 拒绝恢复到仓库根: ...（若尚无备份会先报找不到备份，同为 exit 2）
# 期望 rc=2
```

### 4.4 MariaDB 备份恢复演练（有 MariaDB 实例时）

```bash
# 备份已由 §2.3 产出（manifest.engine=mariadb）
# 1) 校验
bash services/portal/scripts/restore.sh --verify-only
# 2) 恢复到干净目录 + 独立目标库（禁止与备份源库同名；库名只允许字母/数字/下划线）
bash services/portal/scripts/restore.sh --target data/restore-drill/restore-mariadb-<ts> --target-db hermes_restore
# 3) 反例：目标库已有表且未加 --force → 应 exit 2
bash services/portal/scripts/restore.sh --target data/restore-drill/restore-mariadb-<ts2> --target-db hermes_restore; echo "rc=$?"
```

MariaDB 恢复会先校验 `portal_mariadb.sql` 的 sha256/checksums，再把 dump 导入 `--target-db`；恢复后按 manifest 逐表重算行数与 `SELECT * FROM <表> ORDER BY <主键>` 的内容 sha256，并读取恢复出的 `audit.db` 做订单↔审计交叉校验。**该分支未在本机实跑验证；执行人需在 MariaDB 环境补跑并把真实输出记入 §4.6。**

### 4.5 环境恢复（把备份真正用于故障恢复）

演练通过后，若要把备份用于真实故障恢复：

1. 停止 portal 进程/容器（避免继续写入），先对当前现场做一次备份或改名保留（如 `data.broken-<ts>`）。
2. 用 `restore.sh --target <临时干净目录>` 恢复到临时目录并确认 `SELF-CHECK PASS`；**不要直接覆盖线上目录**（`restore.sh` 默认拒绝非空目标，是故意的保护）。
3. 将恢复出的 `portal_store.db`、`audit.db`、`portal_idem.db`、`private_products/` 停服后移入运行目录（或直接用 `create_app(store_db_path=..., idem_db_path=..., audit_db_path=..., ...)` 指向恢复目录启动）。
4. 如私有文件目录或主机变了，按 §2.4 更新 `products.file_path`（或保持原绝对路径挂载）。
5. 启动 portal，验证 `/healthz`、登录、订单详情/下载、`/metrics`，并核对订单/审计数量与 `restore-summary.json` 一致。
6. 记录恢复时间、备份时间点、丢失数据窗口（RPO，取决于备份频率）与恢复耗时（RTO）。

### 4.6 恢复演练记录（执行人填写真实结果）

> 当前状态：**已执行（2026-12-21，Hermes 复跑）**，以下为 worktree `D:/xiangmu/hermes-wt/PT-06` 的真实输出摘要（同时修复 `sqlite_table_fingerprint` 的 `row[col]` 字符串下标 bug，否则 backup/restore 均报 `tuple indices must be integers or slices, not str`）。

| 字段 | 填写内容 |
|---|---|
| 演练日期 / 执行人 | 2026-12-21 / Hermes（复跑并修复脚本 bug） |
| 仓库 commit（`git rev-parse --short HEAD`） | `5b32975`（PT-06 分支基线）+ 本次修复 |
| 引擎（sqlite / mariadb） | sqlite（MariaDB 模式未演练，见下方可选表） |
| `backup.sh` 命令与退出码 | `bash services/portal/scripts/backup.sh` → exit 0；输出 `[backup] OK backup_dir=D:/xiangmu/hermes-wt/PT-06/data/backups/20261221-005617` |
| 备份目录（`backup_dir` / `LATEST`） | `data/backups/20261221-005617`；`LATEST` 指向同目录 |
| `restore.sh` 命令与退出码 | `bash services/portal/scripts/restore.sh` → exit 0；`RESTORE OK target=.../data/restore-drill/restore-20261221-005619` |
| 恢复目标目录 | `data/restore-drill/restore-20261221-005619`（脚本自动新建干净目录） |
| 自检摘要（`SELF-CHECK PASS` 整行） | `SELF-CHECK PASS orders=3 audit=8 payment_events=1 tokens=1 idempotency_keys=1 private_files=2` |
| 计数：orders / products / users / payment_events / download_tokens | 3 / 4 / 1 / 1 / 1 |
| 计数：audit_log / idempotency_keys / private_files | 8 / 1 / 2 |
| 交叉校验（missing_*/orphan_* 应全为 0） | `missing_order_created_audit=0 missing_fulfill_audit=0 delivered_without_token=0 orphan_payment_events=0 orphan_order_audits=0` |
| `restore-summary.json` 路径与关键字段 | `data/restore-drill/restore-20261221-005619/restore-summary.json`：`self_check="PASS"`、`engine="sqlite"`、`backup_name="20261221-005617"`、`restored_at="2026-12-21T00:56:19+00:00"` |
| `--verify-only` 结果 | `restore.sh --verify-only` → exit 0，`[restore] checksums OK (6 files, manifest schema_version=1)` + `VERIFY-ONLY OK` |
| 反例结果（至少 1 个：命令 + 期望/实际 exit code） | ① `restore.sh --target data/restore-drill/restore-20261221-005619`（非空目标未加 `--force`）→ 标称拒绝，**实际 exit 2**（`目标目录非空，拒绝覆盖`）；② `backup.sh --engine bogus` → **实际 exit 2**（`不支持的 --engine: 'bogus'`） |
| 结论（通过/阻塞项） | sqlite 备份→恢复→自检全链路 PASS；阻塞项：MariaDB 模式需真实 MariaDB 环境未演练（TODO） |

可选 MariaDB 演练追加表：

| 字段 | 填写内容 |
|---|---|
| MariaDB 版本 / 目标库名 | `待执行 / 由执行人填写` |
| backup/restore 命令与退出码 | `待执行 / 由执行人填写` |
| 自检输出与交叉校验 | `待执行 / 由执行人填写` |
| 同名库/非空库反例结果 | `待执行 / 由执行人填写` |

---

## 5. 死信重放（Dead-letter Replay）

### 5.1 查看未处理死信

```bash
# 方式 1：通过 ingest API（需 admin 角色头）
curl -sf -H "X-Hermes-Role: admin" http://127.0.0.1:8002/stats | D:/python/python.exe -m json.tool | head -n 40
# stats.dead_letters_open / dead_letters_total / by_source 等字段

# 方式 2：直接查持久化 DLQ sqlite（若本机有 sqlite3 CLI；没有则用方式 3）
sqlite3 <dlq.db> "SELECT id, source, task_type, error, retry_count, status, last_failed_at FROM dead_letters WHERE status='open' ORDER BY id;"

# 方式 3：Python
PYTHONPATH=platform D:/python/python.exe -c "from hermes_platform.retry import DeadLetterQueue; q=DeadLetterQueue('<dlq.db>'); print([(d.id,d.source,d.task_type,d.error,d.retry_count) for d in q.list('open')])"
```

> 全局 `hermes_ingest.api.main:app` 的 store/DLQ 默认在内存里（§1.3），只适合演示；真实死信必须落在持久化 sqlite 文件里，否则 API 重启后死信丢失。

### 5.2 执行重放并核对

```bash
# 重放全部 open 死信（仅 admin；缺头 401，viewer/user 403）
curl -sS -X POST -H "X-Hermes-Role: admin" http://127.0.0.1:8002/ops/replay | D:/python/python.exe -m json.tool

# 重建进程内检索索引（仅 admin；写审计 ops.reindex）
curl -sS -X POST -H "X-Hermes-Role: admin" http://127.0.0.1:8002/ops/reindex | D:/python/python.exe -m json.tool
```

- `/ops/replay` 响应：`ok`（成功数）、`failed`（失败数）、`replayed`（总数）、`resolved`（同 ok）、`remaining_open`、`request_id`；同时写审计 `action="ops.replay"`、`resource="dead_letter"`，并更新 `hermes_ops_replays_total` / `hermes_dead_letters_open` 指标。
- 重放语义（`DeadLetterQueue.replay` / `replay_all`）：成功 → `status='resolved'` 且 `retry_count+1`；失败 → `status='open'`、`retry_count+1`、写回最新 `error`，不会让整批中断。`POST /ops/replay` 使用 `replay_handler`，默认 handler 只是返回 `{"task_type": ..., "replayed": True}`——**生产必须通过 `create_ingest_app(replay_handler=...)` 注入真正重新抓取/解析/入库的 handler，否则会把死信标成 resolved 但没有真正修复数据**。
- 重放后核对：`/stats` 或 `hermes_dead_letters_open`（`GET /metrics`，需 admin 头）回到 `0`；`open` 列表为空或只剩预期失败项；`audit_log` 新增 `ops.replay` 记录；必要时跑一次 dbt/看板检查数据质量。
- 权限说明：`/ops/replay`、`/ops/reindex` 需要 `X-Hermes-Role: admin`；角色头缺失返回 401 `UNAUTHENTICATED`，权限不足返回 403 `PERMISSION_DENIED`。该头是 dev/内网口径，公网部署需前置网关鉴权，不要直接暴露 ingest API 端口。

---

## 6. 回滚（Rollback）

### 6.1 回滚前准备

```bash
git rev-parse HEAD
git tag --sort=-v:refname | head -n 5
bash services/portal/scripts/backup.sh      # 回滚前先留一份当前数据
```

记录：当前版本、目标回滚 commit/tag、对应备份目录。发布检查单（`docs/release-checklist.md` D3/D4/D5）要求发布记录里写清回滚目标。

### 6.2 应用回滚（有上一已知良好版本/commit）

```bash
git checkout <last-known-good-tag-or-commit>
# Docker 方式
docker compose build portal && docker compose up -d portal
# 本地 uvicorn 方式：停掉旧进程，按 §1.1 方式 A/B 重新启动
curl -sf http://127.0.0.1:8000/healthz
# 再用管理员会话验证 /metrics 与关键页面/订单读取
```

验证：`/healthz` 200；登录/关键只读接口正常；订单与审计数量与回滚前备份一致（以 `restore-summary.json` / sqlite 计数为准）。

### 6.3 首发 v0.1.0 无上一正式 tag 的专门回滚方案（release-checklist D5）

本版没有上一正式 tag 时的回滚 = 放弃本次发布候选并切回已知良好 commit：

1. **收尾 tag**：仅当 `v0.1.0` 是本地未推送 tag 时 `git tag -d v0.1.0`；若已推送，按 `docs/release-checklist.md` §3 的不可变规则**不删除/不移动远端 tag**，改为发布撤回说明并按规范发修复版（新 `PATCH` 或 `-rc`）。
2. **切回已知良好 commit**：`git checkout <known-good-commit>`。
3. **重建并重启 portal**：`docker compose build portal && docker compose up -d portal`（或重启本地 uvicorn 进程）。
4. **验证**：`curl -sf http://127.0.0.1:8000/healthz`、`/metrics`（admin）与关键页面检查。
5. **数据层回滚**：当前没有已交付的正式数据库迁移，数据在 sqlite/DuckDB 本地文件；数据回滚依赖 §4 的备份恢复（先备份当前现场 → `restore.sh` 恢复到干净目录自检 → 停服替换或指向恢复目录）。

### 6.4 回滚演练记录（执行人填写真实结果）

> 当前状态：**待执行**（PT-06 未执行；DEP-01/D4 演练时填写，不允许预填）。

| 字段 | 填写内容 |
|---|---|
| 演练日期 / 执行人 | `待执行 / 由执行人填写` |
| 回滚前版本 / commit | `待执行 / 由执行人填写` |
| 回滚目标（tag/commit，或 v0.1.0 无上一 tag 场景） | `待执行 / 由执行人填写` |
| 回滚步骤命令与耗时 | `待执行 / 由执行人填写` |
| `/healthz` 与 `/metrics` 结果 | `待执行 / 由执行人填写` |
| 数据一致性检查（订单/审计计数 vs 备份） | `待执行 / 由执行人填写` |
| 数据恢复命令与 `SELF-CHECK PASS` 摘要 | `待执行 / 由执行人填写` |
| 结论 / 遗留问题 | `待执行 / 由执行人填写` |

---

## 7. 已知坑与待决策点（给执行人/Hermes）

1. **portal 全局入口未接持久化订单库/幂等库**：`portal.app:app` 只从 `HERMES_AUDIT_DB_PATH` 接审计库，`store_db_path`/`idem_db_path` 默认 `:memory:`（`services/portal/portal/app.py:165-178,604-605`）。生产需按 §1.1 方式 A 用 `create_app(...)` 显式传入，或后续任务补一个正式的持久化 launcher/ASGI 入口。
2. **Docker 卷路径与宿主机 `data/` 不同**：`docker-compose.yml` 的 `portal_data:/app/data` 是命名卷，宿主机直接跑 `backup.sh` 默认备份的是仓库 `data/`，不是容器数据；需按 §2.2 第 3 点指向实际卷路径。
3. **MariaDB 分支未实跑**：portal 当前仅实现 sqlite 仓储，compose 也没有 MariaDB 服务；`--engine mariadb` 的 dump/恢复逻辑需在真实 MariaDB 环境补跑验证，并注意恢复必须给 `--target-db` 且不能与源库同名。
4. **ingest 全局 app 为内存态**：`create_ingest_app` 默认 `IngestStore(":memory:")` + 内存 DLQ，且默认 `replay_handler` 不会真正重抓/入库（只返回成功）；生产需自行装配文件库 store/DLQ 与真实 handler。
5. **自动造数只在非 prod**：非 prod 干净环境跑 `backup.sh` 会自动写入合成演示数据（`data/` 下 3 个订单 + 2 个私有文件）；若想备份“空库”用 `--no-seed`，生产务必设置 `HERMES_ENV=prod`。
6. **私有文件路径与加密**：恢复不改 `products.file_path` 中的绝对路径；备份不加密，需自行限制权限/加密归档。
7. **备份脚本的写权限与磁盘**：私有文件全量复制、保留份数默认不清理（`KEEP=0`），定时任务必须配置 `--keep` 与磁盘/告警监控。
