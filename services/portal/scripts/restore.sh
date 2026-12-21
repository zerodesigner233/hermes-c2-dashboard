#!/usr/bin/env bash
# PT-06 · portal 恢复演练脚本（默认恢复到干净目录；校验 checksums + manifest + 业务一致性自检）
#
# 用法：
#   bash services/portal/scripts/restore.sh [BACKUP_DIR] [--target DIR] [--force]
#                                           [--verify-only] [--target-db NAME]
#
# 默认：
#   - BACKUP_DIR 省略时取 $HERMES_BACKUP_ROOT/LATEST（否则取最新含 manifest.json 的备份目录）
#   - 目标目录省略时新建 data/restore-drill/restore-<UTC 时间戳>（干净目录）
#   - 目标目录已存在且非空：拒绝（exit 2）；显式 --force 才清空重建
#   - 恢复后自动执行自检：sqlite integrity_check / 各表行数+内容哈希 / 私有文件 sha256 /
#     订单↔审计↔令牌↔支付事件交叉校验；全部通过打印 `SELF-CHECK PASS ...`
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RAW_REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
CYGPATH="$(command -v cygpath 2>/dev/null || true)"
if [ -n "$CYGPATH" ]; then
  REPO_ROOT="$(cygpath -m "$RAW_REPO_ROOT")"
else
  REPO_ROOT="$RAW_REPO_ROOT"
fi
cd "$REPO_ROOT"

usage() {
  cat <<'USAGE'
用法: bash services/portal/scripts/restore.sh [BACKUP_DIR] [选项]

位置参数:
  BACKUP_DIR              备份目录（默认读 $HERMES_BACKUP_ROOT/LATEST 或最新备份）

选项:
  --target DIR            恢复到哪个干净目录（默认 data/restore-drill/restore-<UTC 时间戳>）
  --force                 目标目录非空时允许清空重建（危险；默认拒绝）
  --verify-only           只校验备份 checksums + manifest，不落盘恢复
  --target-db NAME        MariaDB 恢复目标库名（也读 HERMES_RESTORE_DB；仅 mariadb 备份需要）
  -h, --help              显示本帮助

环境变量:
  HERMES_BACKUP_ROOT      备份根目录（默认 data/backups）
  HERMES_RESTORE_ROOT     默认恢复根目录（默认 data/restore-drill）
  HERMES_RESTORE_DB       MariaDB 目标库名（--target-db 优先）
  HERMES_PYTHON           Python 解释器覆盖（需带 sqlite3）
  HERMES_MARIADB_HOST/PORT/USER/PASSWORD（MariaDB 连接；密码不落盘不打印）
  HERMES_MARIADB_CLIENT   覆盖 mariadb/mysql 客户端路径

退出码: 0 恢复且自检 PASS（或 --verify-only 通过）；1 完整性/恢复/自检失败；2 参数或目标目录非法；3 运行环境缺失（Python / MariaDB 客户端）
USAGE
}

abspath_repo() {
  local raw="$1"
  case "$raw" in
    /*)
      if [ -n "$CYGPATH" ]; then cygpath -m "$raw"; else printf '%s\n' "$raw"; fi
      ;;
    ?:/*|?:\\*)
      printf '%s\n' "$raw"
      ;;
    *)
      printf '%s\n' "$REPO_ROOT/$raw"
      ;;
  esac
}

BACKUP_ARG=""
TARGET_RAW=""
FORCE=0
VERIFY_ONLY=0
TARGET_DB_ARG=""

while [ $# -gt 0 ]; do
  case "$1" in
    --target)
      [ $# -ge 2 ] || { echo "[restore] ERROR: --target 缺少参数" >&2; exit 2; }
      TARGET_RAW="$2"; shift 2 ;;
    --target=*) TARGET_RAW="${1#*=}"; shift ;;
    --force) FORCE=1; shift ;;
    --verify-only) VERIFY_ONLY=1; shift ;;
    --target-db)
      [ $# -ge 2 ] || { echo "[restore] ERROR: --target-db 缺少参数" >&2; exit 2; }
      TARGET_DB_ARG="$2"; shift 2 ;;
    --target-db=*) TARGET_DB_ARG="${1#*=}"; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "[restore] ERROR: 未知参数: $1" >&2; usage >&2; exit 2 ;;
    *)
      if [ -n "$BACKUP_ARG" ]; then
        echo "[restore] ERROR: 只能指定一个 BACKUP_DIR（收到 '$BACKUP_ARG' 与 '$1'）" >&2; exit 2
      fi
      BACKUP_ARG="$1"; shift ;;
  esac
done

PYTHON="${HERMES_PYTHON:-}"
if [ -n "$PYTHON" ]; then
  if ! "$PYTHON" -c 'import sqlite3, json, hashlib' >/dev/null 2>&1; then
    echo "[restore] ERROR: HERMES_PYTHON='$PYTHON' 不可用或缺少 sqlite3" >&2
    exit 3
  fi
else
  for cand in python3 python "D:/python/python.exe" "/d/python/python.exe"; do
    if "$cand" -c 'import sqlite3, json, hashlib' >/dev/null 2>&1; then
      PYTHON="$cand"
      break
    fi
  done
fi
if [ -z "$PYTHON" ]; then
  echo "[restore] ERROR: 找不到带 sqlite3 的 Python（可用 HERMES_PYTHON 指定，本机通常为 D:/python/python.exe）" >&2
  exit 3
fi

BACKUP_ROOT="$(abspath_repo "${HERMES_BACKUP_ROOT:-data/backups}")"
RESTORE_ROOT="$(abspath_repo "${HERMES_RESTORE_ROOT:-data/restore-drill}")"
RUN_TS="$(date -u +%Y%m%d-%H%M%S)"
if [ -n "$TARGET_RAW" ]; then
  TARGET="$(abspath_repo "$TARGET_RAW")"
else
  TARGET="$RESTORE_ROOT/restore-$RUN_TS"
  n=1
  while [ -e "$TARGET" ]; do
    TARGET="$RESTORE_ROOT/restore-${RUN_TS}-${n}"
    n=$((n + 1))
  done
fi
BACKUP_RAW=""
if [ -n "$BACKUP_ARG" ]; then
  BACKUP_RAW="$(abspath_repo "$BACKUP_ARG")"
fi

export PT06_REPO_ROOT="$REPO_ROOT"
export PT06_BACKUP_ROOT="$BACKUP_ROOT"
export PT06_BACKUP_RAW="$BACKUP_RAW"
export PT06_TARGET="$TARGET"
export PT06_FORCE="$FORCE"
export PT06_VERIFY_ONLY="$VERIFY_ONLY"
export PT06_TARGET_DB="${TARGET_DB_ARG:-${HERMES_RESTORE_DB:-}}"

"$PYTHON" - <<'PY'
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


def die(message: str, code: int = 1) -> None:
    print(f"[restore] ERROR: {message}", file=sys.stderr)
    raise SystemExit(code)


def fail(message: str) -> None:
    print(f"[restore] FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


REPO = Path(os.environ["PT06_REPO_ROOT"]).resolve()
BACKUP_ROOT = Path(os.environ["PT06_BACKUP_ROOT"]).resolve()
BACKUP_RAW = os.environ.get("PT06_BACKUP_RAW", "").strip()
TARGET = Path(os.environ["PT06_TARGET"]).expanduser().resolve()
FORCE = os.environ.get("PT06_FORCE") == "1"
VERIFY_ONLY = os.environ.get("PT06_VERIFY_ONLY") == "1"
TARGET_DB = os.environ.get("PT06_TARGET_DB", "").strip()

SQLITE_TARGET_NAMES = {
    "portal_store": "portal_store.db",
    "audit": "audit.db",
    "idempotency": "portal_idem.db",
}
STORE_TABLES = {
    "users": "username",
    "products": "product_id",
    "orders": "order_no",
    "payment_events": "id",
    "download_tokens": "id",
}
AUDIT_TABLES = {"audit_log": "id"}
IDEM_TABLES = {"idempotency_keys": "key"}
ORDER_KEYS = {
    "portal_store": STORE_TABLES,
    "portal_mariadb": STORE_TABLES,
    "audit": AUDIT_TABLES,
    "idempotency": IDEM_TABLES,
}


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_join(base: Path, rel: str) -> Path:
    rel_norm = str(rel).replace("\\", "/")
    if not rel_norm or rel_norm.startswith("/") or ":" in rel_norm:
        fail(f"含非法绝对路径或盘符: {rel!r}")
    parts = rel_norm.split("/")
    if any(part in ("", ".", "..") for part in parts):
        fail(f"含非法路径片段: {rel!r}")
    out = base.joinpath(*parts)
    try:
        out.resolve().relative_to(base.resolve())
    except ValueError:
        fail(f"路径越出目标目录: {rel!r}")
    return out


def resolve_backup_dir() -> Path | None:
    if BACKUP_RAW:
        path = Path(BACKUP_RAW)
        if not path.is_absolute():
            path = REPO / path
        return path
    if BACKUP_ROOT.is_dir():
        latest = BACKUP_ROOT / "LATEST"
        if latest.is_file():
            lines = [line.strip() for line in latest.read_text(encoding="utf-8").splitlines() if line.strip()]
            if lines:
                path = Path(lines[0])
                if not path.is_absolute():
                    path = BACKUP_ROOT / path
                return path
        candidates = [
            p for p in BACKUP_ROOT.iterdir() if p.is_dir() and (p / "manifest.json").is_file()
        ]
        if candidates:
            return max(candidates, key=lambda p: (p.stat().st_mtime, p.name))
    return None


def verify_backup(backup_dir: Path) -> tuple[dict, int]:
    if not backup_dir.is_dir():
        die(f"备份目录不存在: {backup_dir}", 2)
    manifest_path = backup_dir / "manifest.json"
    checksums_path = backup_dir / "checksums.sha256"
    if not manifest_path.is_file():
        die(f"备份缺少 manifest.json，不是合法备份目录: {backup_dir}", 2)
    if not checksums_path.is_file():
        die(f"备份缺少 checksums.sha256，拒绝恢复: {backup_dir}", 2)

    expected: dict[str, str] = {}
    for lineno, raw_line in enumerate(checksums_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            fail(f"checksums.sha256 第 {lineno} 行格式非法")
        digest, rel = match.groups()
        rel_norm = rel.replace("\\", "/")
        parts = rel_norm.split("/")
        if rel_norm.startswith("/") or ":" in rel_norm or any(part in ("", ".", "..") for part in parts):
            fail(f"checksums.sha256 第 {lineno} 行含非法路径: {rel!r}")
        if rel_norm in expected:
            fail(f"checksums.sha256 重复条目: {rel_norm}")
        expected[rel_norm] = digest
    if not expected:
        fail("checksums.sha256 为空")
    if "manifest.json" not in expected:
        fail("checksums.sha256 未覆盖 manifest.json")

    actual: set[str] = set()
    for path in backup_dir.rglob("*"):
        if path.is_symlink():
            fail(f"备份目录含符号链接，拒绝恢复: {path.relative_to(backup_dir).as_posix()}")
        if path.is_file():
            rel = path.relative_to(backup_dir).as_posix()
            if rel != "checksums.sha256":
                actual.add(rel)
    missing = sorted(set(expected) - actual)
    if missing:
        fail(f"备份缺少清单中的文件: {missing}")
    extra = sorted(actual - set(expected))
    if extra:
        fail(f"备份包含清单外文件（疑似篡改）: {extra}")
    for rel in sorted(expected):
        actual_hash = sha256_file(safe_join(backup_dir, rel))
        if actual_hash != expected[rel]:
            fail(f"校验和不匹配: {rel}（期望 {expected[rel][:12]}...，实际 {actual_hash[:12]}...）")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail(f"manifest.json 不是合法 UTF-8 JSON: {exc}")
        raise AssertionError("unreachable")
    if not isinstance(manifest, dict):
        fail("manifest.json 顶层必须是对象")
    schema_version = manifest.get("schema_version")
    if isinstance(schema_version, bool) or schema_version != 1:
        fail(f"不支持的 manifest schema_version: {schema_version!r}")
    engine = manifest.get("engine")
    if engine not in ("sqlite", "mariadb"):
        fail(f"manifest.engine 非法: {engine!r}")
    databases = manifest.get("databases")
    if not isinstance(databases, dict) or not databases:
        fail("manifest.databases 缺失或为空")
    if engine == "sqlite":
        required_db_keys = ("portal_store", "audit", "idempotency")
        expected_kinds = {"portal_store": "sqlite", "audit": "sqlite", "idempotency": "sqlite"}
    else:
        required_db_keys = ("portal_mariadb", "audit", "idempotency")
        expected_kinds = {"portal_mariadb": "mariadb", "audit": "sqlite", "idempotency": "sqlite"}
    for key in required_db_keys:
        if key not in databases:
            fail(f"manifest.databases 缺少 {key}")
    unexpected_keys = sorted(set(databases) - set(required_db_keys))
    if unexpected_keys:
        fail(f"manifest.databases 含未知条目: {unexpected_keys}")
    for key, meta in databases.items():
        if not isinstance(meta, dict):
            fail(f"manifest.databases.{key} 必须是对象")
        if meta.get("kind") != expected_kinds[key]:
            fail(f"manifest.databases.{key}.kind 非法: {meta.get('kind')!r}（期望 {expected_kinds[key]}）")
        filename = meta.get("file")
        if not isinstance(filename, str) or filename not in expected:
            fail(f"manifest.databases.{key}.file 未列入 checksums.sha256: {filename!r}")
        tables = meta.get("tables")
        if not isinstance(tables, dict) or not tables:
            fail(f"manifest.databases.{key}.tables 缺失或为空")
        for table, table_meta in tables.items():
            if not isinstance(table_meta, dict):
                fail(f"manifest.databases.{key}.tables.{table} 必须是对象")
            count = table_meta.get("count")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                fail(f"manifest.databases.{key}.tables.{table}.count 非法")
            digest = table_meta.get("content_sha256")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                fail(f"manifest.databases.{key}.tables.{table}.content_sha256 非法")
    private_files = manifest.get("private_files", {})
    if not isinstance(private_files, dict):
        fail("manifest.private_files 必须是对象")
    for rel, meta in private_files.items():
        if not isinstance(rel, str) or not rel.startswith("private_products/"):
            fail(f"manifest.private_files 路径非法: {rel!r}")
        safe_join(backup_dir, rel)
        if rel not in expected:
            fail(f"私有文件未列入 checksums.sha256: {rel}")
        if not isinstance(meta, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(meta.get("sha256", ""))):
            fail(f"manifest.private_files.{rel}.sha256 非法")

    print(f"[restore] checksums OK ({len(expected)} files, manifest schema_version=1)")
    return manifest, len(expected)


def prepare_target(backup_dir: Path) -> None:
    repo = REPO.resolve()
    bdir = backup_dir.resolve()
    target = TARGET
    if target.parent == target:
        die(f"拒绝恢复到文件系统根目录: {target}", 2)
    if target == repo:
        die(f"拒绝恢复到仓库根目录: {target}", 2)
    if target in repo.parents:
        die(f"拒绝恢复到仓库上级目录: {target}", 2)
    if target == bdir or target in bdir.parents or bdir in target.parents:
        die(f"目标目录不能与备份目录重叠: target={target} backup={bdir}", 2)
    if target.exists():
        if not target.is_dir():
            die(f"目标路径存在且不是目录: {target}", 2)
        has_items = any(target.iterdir())
        if has_items and not FORCE:
            die(f"目标目录非空，拒绝覆盖（换干净目录或显式加 --force）: {target}", 2)
        if has_items and FORCE:
            shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)


def restore_sqlite_entries(backup_dir: Path, manifest: dict) -> dict[str, Path]:
    restored: dict[str, Path] = {}
    for key, meta in manifest["databases"].items():
        if meta.get("kind") != "sqlite":
            continue
        if key not in SQLITE_TARGET_NAMES:
            fail(f"manifest 含未知 sqlite 数据库键: {key}")
        src = backup_dir / meta["file"]
        dst = TARGET / SQLITE_TARGET_NAMES[key]
        shutil.copy2(src, dst)
        restored[key] = dst
        print(f"[restore] restored {key}: {meta['file']} -> {dst.name}")
    return restored


def restore_private_files(backup_dir: Path, manifest: dict) -> int:
    dest_root = TARGET / "private_products"
    dest_root.mkdir(parents=True, exist_ok=True)
    count = 0
    for rel in manifest.get("private_files", {}):
        src = safe_join(backup_dir, rel)
        dst = safe_join(TARGET, rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        count += 1
    print(f"[restore] restored private_files={count} -> {dest_root}")
    return count


def sqlite_table_fingerprint(conn: sqlite3.Connection, table: str, order_key: str) -> tuple[int, str]:
    columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    rows = conn.execute(f"SELECT * FROM {table} ORDER BY {order_key}").fetchall()
    data = [list(row) for row in rows]
    blob = json.dumps(
        {"columns": columns, "rows": data}, ensure_ascii=False, separators=(",", ":"), default=str
    ).encode("utf-8")
    return len(rows), hashlib.sha256(blob).hexdigest()


def compute_cross_check(
    orders: list[tuple[str, str]],
    audit_rows: list[tuple[str, str, str]],
    token_orders: set[str],
    event_orders: set[str],
) -> tuple[dict, list[str]]:
    """订单 ↔ 审计 ↔ 下载令牌 ↔ 支付事件 交叉校验（sqlite / mariadb 共用）。"""
    order_nos = {row[0] for row in orders}
    created = {rid for action, resource, rid in audit_rows if action == "order.created" and resource == "order"}
    fulfilled = {rid for action, resource, rid in audit_rows if action == "fulfill.done" and resource == "order"}
    orphan_audit = sorted(
        {rid for _action, resource, rid in audit_rows if resource == "order" and rid and rid not in order_nos}
    )
    missing_created = sorted(order_nos - created)
    delivered = {row[0] for row in orders if row[1] == "DELIVERED"}
    missing_fulfilled = sorted(delivered - fulfilled)
    delivered_no_token = sorted(delivered - token_orders)
    orphan_events = sorted(event_orders - order_nos)
    problems: list[str] = []
    if missing_created:
        problems.append(f"订单缺少 order.created 审计: {missing_created}")
    if missing_fulfilled:
        problems.append(f"DELIVERED 订单缺少 fulfill.done 审计: {missing_fulfilled}")
    if delivered_no_token:
        problems.append(f"DELIVERED 订单缺少下载令牌记录: {delivered_no_token}")
    if orphan_events:
        problems.append(f"payment_events 指向不存在订单: {orphan_events}")
    if orphan_audit:
        problems.append(f"audit_log 指向不存在订单: {orphan_audit}")
    info = {
        "orders": len(orders),
        "delivered": len(delivered),
        "missing_order_created_audit": len(missing_created),
        "missing_fulfill_audit": len(missing_fulfilled),
        "delivered_without_token": len(delivered_no_token),
        "orphan_payment_events": len(orphan_events),
        "orphan_order_audits": len(orphan_audit),
    }
    return info, problems


def self_check_sqlite(
    manifest: dict, restored: dict[str, Path], errors: list[str]
) -> tuple[dict[str, dict[str, int]], dict[str, str], dict[str, bool], dict | None]:
    integrity: dict[str, str] = {}
    hash_ok: dict[str, bool] = {}
    counts: dict[str, dict[str, int]] = {}
    for key, dst in restored.items():
        meta = manifest["databases"][key]
        if "sha256" in meta and sha256_file(dst) != meta["sha256"]:
            errors.append(f"{key}: 恢复后的文件 sha256 与 manifest 不一致")
        conn = sqlite3.connect(str(dst))
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            integ = row[0] if row else "unknown"
            integrity[key] = integ
            if integ != "ok":
                errors.append(f"{key}: integrity_check={integ}")
            table_counts: dict[str, int] = {}
            all_hash_ok = True
            for table, table_meta in meta["tables"].items():
                order_key = ORDER_KEYS[key].get(table)
                if order_key is None:
                    errors.append(f"{key}: manifest 含未知表 {table}")
                    all_hash_ok = False
                    continue
                count, fingerprint = sqlite_table_fingerprint(conn, table, order_key)
                table_counts[table] = count
                if count != int(table_meta["count"]):
                    errors.append(f"{key}.{table}: count={count} != manifest {table_meta['count']}")
                if fingerprint != table_meta["content_sha256"]:
                    all_hash_ok = False
                    errors.append(f"{key}.{table}: content_sha256 与 manifest 不一致")
            counts[key] = table_counts
            hash_ok[key] = all_hash_ok
        finally:
            conn.close()

    expected_private = manifest.get("private_files", {})
    priv_root = TARGET / "private_products"
    actual_private: dict[str, Path] = {}
    if priv_root.is_dir():
        for path in sorted(priv_root.rglob("*")):
            if path.is_symlink():
                errors.append(f"私有文件为符号链接: {path.name}")
            elif path.is_file():
                rel = f"private_products/{path.relative_to(priv_root).as_posix()}"
                actual_private[rel] = path
    for rel, private_meta in expected_private.items():
        path = TARGET / rel
        if not path.is_file():
            errors.append(f"私有文件缺失: {rel}")
        elif sha256_file(path) != private_meta.get("sha256"):
            errors.append(f"私有文件校验和不匹配: {rel}")
    extra_private = sorted(set(actual_private) - set(expected_private))
    if extra_private:
        errors.append(f"私有文件多余（manifest 外）: {extra_private}")

    cross: dict | None = None
    if "portal_store" in restored and "audit" in restored:
        store_conn = sqlite3.connect(str(restored["portal_store"]))
        audit_conn = sqlite3.connect(str(restored["audit"]))
        try:
            orders = [
                (str(row[0]), str(row[1]))
                for row in store_conn.execute("SELECT order_no, state FROM orders ORDER BY order_no").fetchall()
            ]
            audit_rows = [
                (str(row[0]), str(row[1]), str(row[2]))
                for row in audit_conn.execute("SELECT action, resource, resource_id FROM audit_log").fetchall()
            ]
            token_orders = {
                str(row[0]) for row in store_conn.execute("SELECT DISTINCT order_no FROM download_tokens").fetchall()
            }
            event_orders = {
                str(row[0]) for row in store_conn.execute("SELECT DISTINCT order_no FROM payment_events").fetchall()
            }
        finally:
            store_conn.close()
            audit_conn.close()
        cross, cross_errors = compute_cross_check(orders, audit_rows, token_orders, event_orders)
        errors.extend(cross_errors)
    return counts, integrity, hash_ok, cross


def find_client() -> str:
    override = os.environ.get("HERMES_MARIADB_CLIENT", "").strip()
    if override:
        if Path(override).is_file() or shutil.which(override):
            return override
        die(f"HERMES_MARIADB_CLIENT 指向的客户端不存在: {override}", 3)
    for candidate in ("mariadb", "mysql"):
        found = shutil.which(candidate)
        if found:
            return found
    die("找不到 mariadb/mysql 客户端（可用 HERMES_MARIADB_CLIENT 指定路径）", 3)
    raise AssertionError("unreachable")


def mariadb_settings() -> tuple[str, str, str, str]:
    host = os.environ.get("HERMES_MARIADB_HOST", "127.0.0.1").strip()
    port = os.environ.get("HERMES_MARIADB_PORT", "3306").strip()
    user = os.environ.get("HERMES_MARIADB_USER", "hermes").strip()
    password = os.environ.get("HERMES_MARIADB_PASSWORD") or os.environ.get("MYSQL_PWD") or ""
    if not host or " " in host:
        die("HERMES_MARIADB_HOST 非法", 2)
    if not re.fullmatch(r"[0-9]{1,5}", port):
        die("HERMES_MARIADB_PORT 必须是 1-5 位端口号", 2)
    if not user:
        die("HERMES_MARIADB_USER 不能为空", 2)
    return host, port, user, password


def run_mariadb_query(
    client: str, host: str, port: str, user: str, password: str, db: str | None, sql: str
) -> bytes:
    cmd = [
        client,
        f"--host={host}",
        f"--port={port}",
        f"--user={user}",
        "--default-character-set=utf8mb4",
        "--batch",
        "--skip-column-names",
    ]
    if db:
        cmd += ["-D", db]
    cmd += ["-e", sql]
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=False)
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()[:300]
        fail(f"MariaDB 查询失败 (db={db or '-'}, sql={sql[:60]!r}): {msg}")
    return proc.stdout


def mariadb_table_fingerprint(
    client: str, host: str, port: str, user: str, password: str, db: str, table: str, order_key: str
) -> tuple[int, str]:
    out = run_mariadb_query(
        client, host, port, user, password, db, f"SELECT * FROM `{table}` ORDER BY `{order_key}`"
    )
    rows = len(out.splitlines()) if out else 0
    return rows, hashlib.sha256(out).hexdigest()


def mariadb_cross_check(
    client: str,
    host: str,
    port: str,
    user: str,
    password: str,
    db: str,
    audit_path: Path,
) -> tuple[dict, list[str]]:
    orders_out = run_mariadb_query(
        client, host, port, user, password, db, "SELECT order_no, state FROM orders ORDER BY order_no"
    ).decode("utf-8", "replace")
    orders: list[tuple[str, str]] = []
    for line in orders_out.splitlines():
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            return {}, [f"恢复后的 orders 行格式异常: {line[:120]!r}"]
        orders.append((parts[0], parts[1]))
    tokens_out = run_mariadb_query(
        client, host, port, user, password, db, "SELECT DISTINCT order_no FROM download_tokens"
    ).decode("utf-8", "replace")
    token_orders = {line.split("\t")[0] for line in tokens_out.splitlines() if line}
    events_out = run_mariadb_query(
        client, host, port, user, password, db, "SELECT DISTINCT order_no FROM payment_events"
    ).decode("utf-8", "replace")
    event_orders = {line.split("\t")[0] for line in events_out.splitlines() if line}
    audit_conn = sqlite3.connect(str(audit_path))
    try:
        audit_rows = [
            (str(row[0]), str(row[1]), str(row[2]))
            for row in audit_conn.execute("SELECT action, resource, resource_id FROM audit_log").fetchall()
        ]
    finally:
        audit_conn.close()
    return compute_cross_check(orders, audit_rows, token_orders, event_orders)


def restore_mariadb_database(
    backup_dir: Path, manifest: dict, restored: dict[str, Path], errors: list[str]
) -> tuple[dict[str, int], bool, dict | None]:
    meta = manifest["databases"].get("portal_mariadb")
    if not isinstance(meta, dict) or meta.get("kind") != "mariadb":
        fail("manifest 缺少 portal_mariadb 条目")
    if not TARGET_DB or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", TARGET_DB):
        die("MariaDB 恢复必须用 --target-db 或 HERMES_RESTORE_DB 指定合法目标库名（字母/数字/下划线，1-64 位）", 2)
    source_db = meta.get("database")
    if source_db and TARGET_DB == source_db:
        die(f"目标库名与备份源库同名（{TARGET_DB}），拒绝覆盖；演练请换独立库名（如 {TARGET_DB}_restore）", 2)
    client = find_client()
    host, port, user, password = mariadb_settings()
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    existing_raw = run_mariadb_query(
        client,
        host,
        port,
        user,
        password,
        None,
        f"SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = '{TARGET_DB}'",
    ).decode("utf-8", "replace").strip()
    try:
        existing_tables = int(existing_raw.splitlines()[0]) if existing_raw else 0
    except ValueError:
        die(f"无法确认目标库 {TARGET_DB} 是否为空（返回 {existing_raw!r}）", 1)
        raise AssertionError("unreachable")
    if existing_tables > 0 and not FORCE:
        die(f"目标 MariaDB 库 `{TARGET_DB}` 已有 {existing_tables} 张表，拒绝覆盖（换干净库名或显式加 --force）", 2)
    if existing_tables > 0 and FORCE:
        run_mariadb_query(client, host, port, user, password, None, f"DROP DATABASE IF EXISTS `{TARGET_DB}`")
    run_mariadb_query(
        client,
        host,
        port,
        user,
        password,
        None,
        f"CREATE DATABASE IF NOT EXISTS `{TARGET_DB}` CHARACTER SET utf8mb4",
    )
    sql_path = backup_dir / meta["file"]
    import_cmd = [
        client,
        f"--host={host}",
        f"--port={port}",
        f"--user={user}",
        "--default-character-set=utf8mb4",
        "--database",
        TARGET_DB,
    ]
    with open(sql_path, "rb") as fh:
        proc = subprocess.run(
            import_cmd, stdin=fh, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=False
        )
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()[:400]
        die(f"导入 MariaDB dump 失败: {msg}", 1)
    print(f"[restore] restored portal_mariadb -> database `{TARGET_DB}`")
    counts: dict[str, int] = {}
    hashes_ok = True
    for table, table_meta in meta["tables"].items():
        order_key = STORE_TABLES.get(table)
        if order_key is None:
            errors.append(f"portal_mariadb: 未知表 {table}")
            hashes_ok = False
            continue
        count, fingerprint = mariadb_table_fingerprint(
            client, host, port, user, password, TARGET_DB, table, order_key
        )
        counts[table] = count
        if count != int(table_meta["count"]):
            errors.append(f"portal_mariadb.{table}: count={count} != manifest {table_meta['count']}")
        if fingerprint != table_meta["content_sha256"]:
            hashes_ok = False
            errors.append(f"portal_mariadb.{table}: content_sha256 与 manifest 不一致")
    cross: dict | None = None
    audit_path = restored.get("audit")
    if audit_path is not None:
        cross, cross_errors = mariadb_cross_check(client, host, port, user, password, TARGET_DB, audit_path)
        errors.extend(cross_errors)
    return counts, hashes_ok, cross


def main() -> None:
    backup_dir = resolve_backup_dir()
    if backup_dir is None:
        die("找不到备份（请先运行 backup.sh，或传入 BACKUP_DIR）", 2)
    manifest, _file_count = verify_backup(backup_dir)
    engine = manifest["engine"]
    if VERIFY_ONLY:
        print(f"[restore] VERIFY-ONLY OK backup={backup_dir} engine={engine}")
        return

    prepare_target(backup_dir)
    print(f"[restore] backup={backup_dir} engine={engine}")
    print(f"[restore] target={TARGET}")

    errors: list[str] = []
    restored = restore_sqlite_entries(backup_dir, manifest)
    private_count = restore_private_files(backup_dir, manifest)
    counts, integrity, hash_ok, cross = self_check_sqlite(manifest, restored, errors)
    maria_counts: dict[str, int] = {}
    maria_hash_ok = True
    maria_cross: dict | None = None
    if engine == "mariadb":
        maria_counts, maria_hash_ok, maria_cross = restore_mariadb_database(backup_dir, manifest, restored, errors)

    store_counts = maria_counts if engine == "mariadb" else counts.get("portal_store", {})
    audit_count = counts.get("audit", {}).get("audit_log", 0)
    idem_count = counts.get("idempotency", {}).get("idempotency_keys", 0)
    if engine == "mariadb":
        cross = maria_cross

    integrity_parts = [
        f"{key}={'ok' if integrity[key] == 'ok' else integrity[key]}" for key in sorted(integrity)
    ]
    print("[self-check] integrity: " + " ".join(integrity_parts))
    print(
        "[self-check] counts: "
        + " ".join(
            [
                f"orders={store_counts.get('orders', 0)}",
                f"products={store_counts.get('products', 0)}",
                f"users={store_counts.get('users', 0)}",
                f"payment_events={store_counts.get('payment_events', 0)}",
                f"download_tokens={store_counts.get('download_tokens', 0)}",
                f"audit_log={audit_count}",
                f"idempotency_keys={idem_count}",
                f"private_files={private_count}",
            ]
        )
    )
    hash_parts = [f"{key}={'ok' if hash_ok.get(key) else 'MISMATCH'}" for key in sorted(hash_ok)]
    if engine == "mariadb":
        hash_parts.append(f"portal_mariadb={'ok' if maria_hash_ok else 'MISMATCH'}")
    print("[self-check] content-hash: " + " ".join(hash_parts))
    if cross is not None:
        print("[self-check] cross-check: " + " ".join(f"{key}={value}" for key, value in cross.items()))
    else:
        print("[self-check] cross-check: sqlite audit/idempotency verified; orders in MariaDB target")

    if errors:
        print("[self-check] FAIL", file=sys.stderr)
        for item in errors:
            print(f"[self-check]   - {item}", file=sys.stderr)
        die(f"自检失败 {len(errors)} 项：恢复数据与备份 manifest 不一致", 1)

    summary = {
        "schema_version": 1,
        "task": "PT-06",
        "restored_at": utc_now(),
        "backup_dir": str(backup_dir),
        "backup_name": manifest.get("backup_name"),
        "engine": engine,
        "target": str(TARGET),
        "self_check": "PASS",
        "counts": {
            "orders": store_counts.get("orders", 0),
            "products": store_counts.get("products", 0),
            "users": store_counts.get("users", 0),
            "payment_events": store_counts.get("payment_events", 0),
            "download_tokens": store_counts.get("download_tokens", 0),
            "audit_log": audit_count,
            "idempotency_keys": idem_count,
            "private_files": private_count,
        },
        "cross_check": cross,
    }
    (TARGET / "restore-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"SELF-CHECK PASS orders={store_counts.get('orders', 0)} audit={audit_count} "
        f"payment_events={store_counts.get('payment_events', 0)} "
        f"tokens={store_counts.get('download_tokens', 0)} idempotency_keys={idem_count} "
        f"private_files={private_count}"
    )
    print(f"RESTORE OK target={TARGET}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"[restore] ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
PY
