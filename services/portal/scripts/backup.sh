#!/usr/bin/env bash
# PT-06 · portal 备份脚本（sqlite 默认；也支持 MariaDB 业务库 dump）
#
# 用法：
#   bash services/portal/scripts/backup.sh [--engine sqlite|mariadb] [--out DIR]
#                                          [--seed-demo] [--no-seed] [--keep N]
#
# 默认（开发/演练，HERMES_ENV != prod）：
#   - sqlite 源库（portal_store.db / audit.db / portal_idem.db）不存在或 orders=0 时，
#     自动写入一份确定性的合成演示数据（1 个已支付并交付订单 + 1 个已取消订单 +
#     1 个待支付订单 + 私有商品文件），便于干净 worktree 直接跑通备份→恢复自检。
#   - HERMES_ENV=prod 时不会自动造数；源库缺失直接失败（exit 3）。
#
# 备份产物（默认 data/backups/<UTC 时间戳>/）：
#   manifest.json / checksums.sha256 / portal_store.sqlite3 / audit.sqlite3 /
#   idempotency.sqlite3 / private_products/**（sqlite 模式）
#   portal_mariadb.sql + audit.sqlite3 + idempotency.sqlite3 + private_products/**（mariadb 模式）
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
用法: bash services/portal/scripts/backup.sh [选项]

选项:
  --engine sqlite|mariadb   备份引擎（默认取 HERMES_BACKUP_ENGINE，未设置=sqlite）
  --out DIR                 指定备份目录（默认 data/backups/<UTC 时间戳>；已存在且非空则拒绝）
  --seed-demo               即使 HERMES_ENV=prod 也允许在空库写入合成演示数据
  --no-seed                 不写演示数据；缺失的 sqlite 库只初始化空 schema
  --keep N                  备份成功后仅保留最近 N 份（0=不清理；默认 HERMES_BACKUP_KEEP=0）
  -h, --help                显示本帮助

环境变量:
  HERMES_BACKUP_ENGINE       sqlite（默认）| mariadb
  HERMES_BACKUP_ROOT         备份根目录（默认 data/backups）
  HERMES_BACKUP_KEEP         保留份数（默认 0）
  HERMES_PORTAL_DATA_DIR     portal 数据目录（默认 data）
  HERMES_PORTAL_STORE_DB     订单库 sqlite 路径（默认 <DATA>/portal_store.db）
  HERMES_AUDIT_DB_PATH       审计库路径（默认 <DATA>/audit.db）
  HERMES_IDEMPOTENCY_DB_PATH 幂等库路径（默认 <DATA>/portal_idem.db）
  HERMES_PRIVATE_FILES_DIR   私有商品文件目录（默认 <DATA>/private_products）
  HERMES_PYTHON              Python 解释器覆盖（需带 sqlite3）
  HERMES_MARIADB_HOST/PORT/DB/USER/PASSWORD（mariadb 模式；密码不落盘不打印）
  HERMES_MARIADB_DUMP / HERMES_MARIADB_CLIENT（可覆盖 mariadb-dump/mysqldump、mariadb/mysql）

退出码: 0 成功；1 备份/完整性失败；2 参数非法；3 运行环境/源库缺失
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

ENGINE="${HERMES_BACKUP_ENGINE:-sqlite}"
OUT_DIR=""
SEED_MODE="auto"
KEEP="${HERMES_BACKUP_KEEP:-0}"

while [ $# -gt 0 ]; do
  case "$1" in
    --engine)
      [ $# -ge 2 ] || { echo "[backup] ERROR: --engine 缺少参数" >&2; exit 2; }
      ENGINE="$2"; shift 2 ;;
    --engine=*) ENGINE="${1#*=}"; shift ;;
    --out)
      [ $# -ge 2 ] || { echo "[backup] ERROR: --out 缺少参数" >&2; exit 2; }
      OUT_DIR="$2"; shift 2 ;;
    --out=*) OUT_DIR="${1#*=}"; shift ;;
    --seed-demo) SEED_MODE="seed"; shift ;;
    --no-seed) SEED_MODE="none"; shift ;;
    --keep)
      [ $# -ge 2 ] || { echo "[backup] ERROR: --keep 缺少参数" >&2; exit 2; }
      KEEP="$2"; shift 2 ;;
    --keep=*) KEEP="${1#*=}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[backup] ERROR: 未知参数: $1" >&2; usage >&2; exit 2 ;;
  esac
done

case "$ENGINE" in
  sqlite|mariadb) ;;
  *) echo "[backup] ERROR: 不支持的 --engine: '$ENGINE'（可选 sqlite|mariadb）" >&2; exit 2 ;;
esac
case "$KEEP" in
  ''|*[!0-9]*) echo "[backup] ERROR: --keep 必须是非负整数: '$KEEP'" >&2; exit 2 ;;
esac

PYTHON="${HERMES_PYTHON:-}"
if [ -n "$PYTHON" ]; then
  if ! "$PYTHON" -c 'import sqlite3, json, hashlib' >/dev/null 2>&1; then
    echo "[backup] ERROR: HERMES_PYTHON='$PYTHON' 不可用或缺少 sqlite3" >&2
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
  echo "[backup] ERROR: 找不到带 sqlite3 的 Python（可用 HERMES_PYTHON 指定，本机通常为 D:/python/python.exe）" >&2
  exit 3
fi

BACKUP_ROOT="$(abspath_repo "${HERMES_BACKUP_ROOT:-data/backups}")"
DATA_DIR="$(abspath_repo "${HERMES_PORTAL_DATA_DIR:-data}")"
STORE_DB="$(abspath_repo "${HERMES_PORTAL_STORE_DB:-$DATA_DIR/portal_store.db}")"
AUDIT_DB="$(abspath_repo "${HERMES_AUDIT_DB_PATH:-$DATA_DIR/audit.db}")"
IDEM_DB="$(abspath_repo "${HERMES_IDEMPOTENCY_DB_PATH:-$DATA_DIR/portal_idem.db}")"
PRIVATE_DIR="$(abspath_repo "${HERMES_PRIVATE_FILES_DIR:-$DATA_DIR/private_products}")"

RUN_TS="$(date -u +%Y%m%d-%H%M%S)"
if [ -z "$OUT_DIR" ]; then
  mkdir -p "$BACKUP_ROOT"
  OUT_DIR="$BACKUP_ROOT/$RUN_TS"
  n=1
  while [ -e "$OUT_DIR" ]; do
    OUT_DIR="$BACKUP_ROOT/${RUN_TS}-${n}"
    n=$((n + 1))
  done
else
  OUT_DIR="$(abspath_repo "$OUT_DIR")"
  if [ -e "$OUT_DIR" ] && [ ! -d "$OUT_DIR" ]; then
    echo "[backup] ERROR: --out 目标存在且不是目录: $OUT_DIR" >&2
    exit 2
  fi
  if [ -d "$OUT_DIR" ] && [ -n "$(ls -A "$OUT_DIR" 2>/dev/null || true)" ]; then
    echo "[backup] ERROR: --out 目标目录已存在且非空，拒绝覆盖: $OUT_DIR" >&2
    exit 2
  fi
fi

TMP_DIR="${OUT_DIR}.tmp-$$"
cleanup() {
  if [ -n "${TMP_DIR:-}" ] && [ -d "$TMP_DIR" ]; then
    rm -rf "$TMP_DIR"
  fi
}
trap cleanup EXIT
rm -rf "$TMP_DIR"
mkdir -p "$TMP_DIR"

export PT06_REPO_ROOT="$REPO_ROOT"
export PT06_BACKUP_DIR="$TMP_DIR"
export PT06_BACKUP_NAME="$(basename "$OUT_DIR")"
export PT06_ENGINE="$ENGINE"
export PT06_SEED_MODE="$SEED_MODE"
export PT06_DATA_DIR="$DATA_DIR"
export PT06_STORE_DB="$STORE_DB"
export PT06_AUDIT_DB="$AUDIT_DB"
export PT06_IDEM_DB="$IDEM_DB"
export PT06_PRIVATE_DIR="$PRIVATE_DIR"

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
    print(f"[backup] ERROR: {message}", file=sys.stderr)
    raise SystemExit(code)


REPO = Path(os.environ["PT06_REPO_ROOT"])
BACKUP_DIR = Path(os.environ["PT06_BACKUP_DIR"])
BACKUP_NAME = os.environ["PT06_BACKUP_NAME"]
ENGINE = os.environ["PT06_ENGINE"]
SEED_MODE = os.environ["PT06_SEED_MODE"]
DATA_DIR = Path(os.environ["PT06_DATA_DIR"])
STORE_DB = Path(os.environ["PT06_STORE_DB"])
AUDIT_DB = Path(os.environ["PT06_AUDIT_DB"])
IDEM_DB = Path(os.environ["PT06_IDEM_DB"])
PRIVATE_DIR = Path(os.environ["PT06_PRIVATE_DIR"])

STORE_TABLES = {
    "users": "username",
    "products": "product_id",
    "orders": "order_no",
    "payment_events": "id",
    "download_tokens": "id",
}
AUDIT_TABLES = {"audit_log": "id"}
IDEM_TABLES = {"idempotency_keys": "key"}


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def add_import_paths() -> None:
    for raw in (str(REPO / "platform"), str(REPO / "services" / "portal")):
        if raw not in sys.path:
            sys.path.insert(0, raw)


def sqlite_orders_count(path: Path) -> int:
    conn = sqlite3.connect(str(path), timeout=30)
    try:
        row = conn.execute("SELECT COUNT(*) FROM orders").fetchone()
        return int(row[0]) if row else 0
    except sqlite3.DatabaseError as exc:
        die(f"无法读取源库 {path}: {exc}", 1)
        raise AssertionError("unreachable")
    finally:
        conn.close()


def seed_demo_sqlite() -> None:
    add_import_paths()
    from hermes_platform.audit import AuditLog
    from hermes_platform.idempotency import IdempotencyStore
    from portal.store.models import PortalStore, iso_from_epoch
    from portal.store.payments import PaymentService, sign_payload

    PRIVATE_DIR.mkdir(parents=True, exist_ok=True)
    private1 = PRIVATE_DIR / "demo-private-1.txt"
    private2 = PRIVATE_DIR / "demo-private-2.txt"
    private1.write_text("hermes PT-06 synthetic demo private product #1 (not real)\n", encoding="utf-8")
    private2.write_text("hermes PT-06 synthetic demo private product #2 (not real)\n", encoding="utf-8")

    store = PortalStore(str(STORE_DB))
    audit = AuditLog(str(AUDIT_DB))
    idem = IdempotencyStore(str(IDEM_DB))
    try:
        if store.count("orders") > 0:
            print("[backup] bootstrap: orders 已存在，跳过演示造数")
            return
        for pid, name, price, path in (
            ("demo-1", "hermes 选岗手册（PDF/文本样例）", 9900, str(private1)),
            ("demo-2", "hermes 混音链路模板包（样例）", 19900, str(private1)),
            ("demo-private-1", "hermes 私有商品样例（PT-06 演练）", 12900, str(private1)),
            ("demo-private-2", "hermes 私有商品样例 2（PT-06 演练）", 19900, str(private2)),
        ):
            if store.get_product(pid) is None:
                store.add_product(pid, name, price, path)

        now = 1766300000.0
        secret = "pt06_drill_pay_secret"
        svc = PaymentService(store, audit, idem, secret=secret, now_epoch=lambda: now)
        order1 = svc.create_order("demo_user", "user", "demo-1", request_id="req-pt06-seed-1")
        payload = {
            "event_id": "evt_pt06_drill_0001",
            "order_no": order1["order_no"],
            "amount_cents": int(order1["amount_cents"]),
            "status": "paid",
            "paid_at": iso_from_epoch(now),
        }
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ts = str(int(now))
        sig = sign_payload(secret, ts, raw)
        svc.handle_webhook(raw, ts, sig, request_id="req-pt06-seed-webhook")
        order2 = svc.create_order("demo_user", "user", "demo-private-1", request_id="req-pt06-seed-2")
        svc.cancel_order(order2["order_no"], "demo_user", "user", request_id="req-pt06-seed-3")
        svc.create_order("demo_user", "user", "demo-private-2", request_id="req-pt06-seed-4")
        print(
            "[backup] bootstrap: seeded synthetic demo dataset "
            f"orders={store.count('orders')} users={store.count('users')} "
            f"products={store.count('products')} audit_log={audit.count()}"
        )
    finally:
        store.close()
        audit.close()
        idem.close()


def bootstrap() -> None:
    prod = os.environ.get("HERMES_ENV", "dev").strip().lower() in ("prod", "production")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for db_path in (STORE_DB, AUDIT_DB, IDEM_DB):
        db_path.parent.mkdir(parents=True, exist_ok=True)
    add_import_paths()
    from hermes_platform.audit import AuditLog
    from hermes_platform.idempotency import IdempotencyStore

    if ENGINE == "mariadb":
        if not AUDIT_DB.is_file() and prod:
            die(f"生产环境审计库不存在: {AUDIT_DB}", 3)
        AuditLog(str(AUDIT_DB)).close()
        IdempotencyStore(str(IDEM_DB)).close()
        print("[backup] bootstrap: engine=mariadb（业务库 mariadb-dump；审计/幂等 sqlite 快照）")
        return

    store_missing = (not STORE_DB.is_file()) or STORE_DB.stat().st_size == 0
    need_seed = False
    if SEED_MODE == "seed":
        if store_missing:
            need_seed = True
        else:
            existing = sqlite_orders_count(STORE_DB)
            if existing == 0:
                need_seed = True
            else:
                print(f"[backup] bootstrap: --seed-demo 但源库已有 orders={existing}，跳过造数")
    elif SEED_MODE == "none":
        if store_missing:
            from portal.store.models import PortalStore

            PortalStore(str(STORE_DB)).close()
            print(f"[backup] bootstrap: initialized empty schema {STORE_DB.name}")
    else:
        if store_missing:
            if prod:
                die(f"生产环境源库不存在: {STORE_DB}（先启动/迁移；演练可用 --seed-demo）", 3)
            need_seed = True
        else:
            existing = sqlite_orders_count(STORE_DB)
            if existing == 0:
                if prod:
                    print("[backup] bootstrap: 生产源库 orders=0（按空数据备份，不自动造数）")
                else:
                    need_seed = True

    AuditLog(str(AUDIT_DB)).close()
    IdempotencyStore(str(IDEM_DB)).close()
    if need_seed:
        seed_demo_sqlite()


def snapshot_sqlite(src: Path, dst: Path) -> None:
    if not src.is_file():
        die(f"sqlite 源库不存在: {src}", 3)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    src_conn = sqlite3.connect(str(src), timeout=30)
    try:
        src_conn.execute("PRAGMA busy_timeout=30000")
        dst_conn = sqlite3.connect(str(dst))
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()
        finally:
            dst_conn.close()
    finally:
        src_conn.close()
    chk_conn = sqlite3.connect(str(dst))
    try:
        row = chk_conn.execute("PRAGMA integrity_check").fetchone()
        result = row[0] if row else "unknown"
    finally:
        chk_conn.close()
    if result != "ok":
        die(f"快照完整性检查失败 {dst.name}: {result}", 1)


def sqlite_table_fingerprint(conn: sqlite3.Connection, table: str, order_key: str) -> tuple[int, str]:
    names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if table not in names:
        raise KeyError(f"table {table} missing")
    columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    rows = conn.execute(f"SELECT * FROM {table} ORDER BY {order_key}").fetchall()
    data = [list(row) for row in rows]
    blob = json.dumps(
        {"columns": columns, "rows": data}, ensure_ascii=False, separators=(",", ":"), default=str
    ).encode("utf-8")
    return len(rows), hashlib.sha256(blob).hexdigest()


def describe_sqlite_db(src: Path, backup_filename: str, tables: dict[str, str]) -> dict:
    dst = BACKUP_DIR / backup_filename
    snapshot_sqlite(src, dst)
    conn = sqlite3.connect(str(dst))
    try:
        table_meta: dict[str, dict] = {}
        for table, order_key in tables.items():
            try:
                count, fingerprint = sqlite_table_fingerprint(conn, table, order_key)
            except Exception as exc:  # noqa: BLE001
                die(f"读取表失败 {backup_filename}:{table}: {exc}", 1)
                raise AssertionError("unreachable")
            table_meta[table] = {"count": count, "content_sha256": fingerprint}
    finally:
        conn.close()
    return {
        "kind": "sqlite",
        "source_name": src.name,
        "file": backup_filename,
        "sha256": sha256_file(dst),
        "size": dst.stat().st_size,
        "integrity": "ok",
        "tables": table_meta,
    }


def find_tool(env_names: tuple[str, ...], candidates: tuple[str, ...], label: str) -> str:
    for name in env_names:
        override = os.environ.get(name, "").strip()
        if override:
            if Path(override).is_file() or shutil.which(override):
                return override
            die(f"环境变量 {name} 指向的工具不存在: {override}", 3)
    for candidate in candidates:
        found = shutil.which(candidate)
        if found:
            return found
    die(f"找不到 {label}（可设 {'/'.join(env_names)} 指定完整路径）", 3)
    raise AssertionError("unreachable")


def mariadb_settings() -> tuple[str, str, str, str, str]:
    host = os.environ.get("HERMES_MARIADB_HOST", "127.0.0.1").strip()
    port = os.environ.get("HERMES_MARIADB_PORT", "3306").strip()
    db = os.environ.get("HERMES_MARIADB_DB", "hermes").strip()
    user = os.environ.get("HERMES_MARIADB_USER", "hermes").strip()
    password = os.environ.get("HERMES_MARIADB_PASSWORD") or os.environ.get("MYSQL_PWD") or ""
    if not host or " " in host:
        die("HERMES_MARIADB_HOST 非法", 2)
    if not re.fullmatch(r"[0-9]{1,5}", port):
        die("HERMES_MARIADB_PORT 必须是 1-5 位端口号", 2)
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", db):
        die("HERMES_MARIADB_DB 只允许字母/数字/下划线，1-64 位", 2)
    if not user:
        die("HERMES_MARIADB_USER 不能为空", 2)
    return host, port, db, user, password


def mariadb_table_fingerprint(
    client: str, host: str, port: str, user: str, password: str, db: str, table: str, order_key: str
) -> tuple[int, str]:
    cmd = [
        client,
        f"--host={host}",
        f"--port={port}",
        f"--user={user}",
        "--default-character-set=utf8mb4",
        "--batch",
        "--skip-column-names",
        "-D",
        db,
        "-e",
        f"SELECT * FROM `{table}` ORDER BY `{order_key}`",
    ]
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=False)
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()[:300]
        die(f"查询 MariaDB 表失败 {table}: {msg}", 1)
    out = proc.stdout
    rows = len(out.splitlines()) if out else 0
    return rows, hashlib.sha256(out).hexdigest()


def backup_mariadb() -> dict:
    host, port, db, user, password = mariadb_settings()
    dump_bin = find_tool(("HERMES_MARIADB_DUMP",), ("mariadb-dump", "mysqldump"), "mariadb-dump/mysqldump")
    client = find_tool(("HERMES_MARIADB_CLIENT",), ("mariadb", "mysql"), "mariadb/mysql")
    dump_path = BACKUP_DIR / "portal_mariadb.sql"
    cmd = [
        dump_bin,
        f"--host={host}",
        f"--port={port}",
        f"--user={user}",
        "--single-transaction",
        "--quick",
        "--routines",
        "--triggers",
        "--events",
        "--default-character-set=utf8mb4",
        "--hex-blob",
        db,
    ]
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    with open(dump_path, "wb") as fh:
        proc = subprocess.run(cmd, stdout=fh, stderr=subprocess.PIPE, env=env, check=False)
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()[:500]
        die(f"mariadb-dump 失败 rc={proc.returncode}: {msg}", 1)
    if dump_path.stat().st_size == 0:
        die("mariadb-dump 输出为空（检查库名与凭据）", 1)
    tables: dict[str, dict] = {}
    for table, order_key in STORE_TABLES.items():
        count, fingerprint = mariadb_table_fingerprint(client, host, port, user, password, db, table, order_key)
        tables[table] = {"count": count, "content_sha256": fingerprint}
    return {
        "kind": "mariadb",
        "file": "portal_mariadb.sql",
        "database": db,
        "sha256": sha256_file(dump_path),
        "size": dump_path.stat().st_size,
        "tables": tables,
    }


def backup_private_files() -> tuple[dict[str, dict], list[str]]:
    dest_root = BACKUP_DIR / "private_products"
    dest_root.mkdir(parents=True, exist_ok=True)
    manifest_files: dict[str, dict] = {}
    warnings: list[str] = []
    if not PRIVATE_DIR.is_dir():
        print(f"[backup] private files: 目录不存在，按空集合备份 ({PRIVATE_DIR})")
        return manifest_files, warnings
    for src in sorted(PRIVATE_DIR.rglob("*")):
        if src.is_symlink():
            warnings.append(f"跳过符号链接: {src.relative_to(PRIVATE_DIR).as_posix()}")
            continue
        if not src.is_file():
            continue
        rel = src.relative_to(PRIVATE_DIR)
        dst = dest_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        manifest_files[f"private_products/{rel.as_posix()}"] = {
            "sha256": sha256_file(dst),
            "size": dst.stat().st_size,
        }
    return manifest_files, warnings


def main() -> None:
    if ENGINE not in ("sqlite", "mariadb"):
        die(f"不支持的引擎: {ENGINE}", 2)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    bootstrap()
    databases: dict[str, dict] = {}
    warnings: list[str] = []
    if ENGINE == "sqlite":
        databases["portal_store"] = describe_sqlite_db(STORE_DB, "portal_store.sqlite3", STORE_TABLES)
        databases["audit"] = describe_sqlite_db(AUDIT_DB, "audit.sqlite3", AUDIT_TABLES)
        databases["idempotency"] = describe_sqlite_db(IDEM_DB, "idempotency.sqlite3", IDEM_TABLES)
    else:
        databases["portal_mariadb"] = backup_mariadb()
        databases["audit"] = describe_sqlite_db(AUDIT_DB, "audit.sqlite3", AUDIT_TABLES)
        databases["idempotency"] = describe_sqlite_db(IDEM_DB, "idempotency.sqlite3", IDEM_TABLES)

    private_files, private_warnings = backup_private_files()
    warnings.extend(private_warnings)

    manifest = {
        "schema_version": 1,
        "task": "PT-06",
        "created_at": utc_now(),
        "backup_name": BACKUP_NAME,
        "engine": ENGINE,
        "databases": databases,
        "private_files": private_files,
        "warnings": warnings,
    }
    manifest_path = BACKUP_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    checksum_lines: list[str] = []
    for path in sorted(BACKUP_DIR.rglob("*")):
        if path.is_file() and path.name != "checksums.sha256":
            rel = path.relative_to(BACKUP_DIR).as_posix()
            checksum_lines.append(f"{sha256_file(path)}  {rel}")
    (BACKUP_DIR / "checksums.sha256").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")

    for key, meta in databases.items():
        table_desc = ", ".join(f"{table}={info['count']}" for table, info in meta["tables"].items())
        print(f"[backup] snapshot {key}: file={meta['file']} sha256={meta['sha256'][:16]}... tables=[{table_desc}]")
    store_meta = databases.get("portal_store") or databases.get("portal_mariadb") or {}
    store_tables = store_meta.get("tables", {})
    orders_count = store_tables.get("orders", {}).get("count", 0)
    audit_count = databases["audit"]["tables"]["audit_log"]["count"]
    print(
        f"[backup] private_files={len(private_files)} manifest=manifest.json "
        f"checksums={len(checksum_lines)} entries warnings={len(warnings)}"
    )
    print(f"[backup] summary engine={ENGINE} orders={orders_count} audit_log={audit_count}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"[backup] ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
PY

mkdir -p "$(dirname "$OUT_DIR")"
if [ -e "$OUT_DIR" ]; then
  rmdir "$OUT_DIR"
fi
mv "$TMP_DIR" "$OUT_DIR"
TMP_DIR=""

mkdir -p "$BACKUP_ROOT"
printf '%s\n' "$OUT_DIR" > "$BACKUP_ROOT/.LATEST.tmp.$$"
mv "$BACKUP_ROOT/.LATEST.tmp.$$" "$BACKUP_ROOT/LATEST"
echo "[backup] LATEST=$OUT_DIR"

if [ "$KEEP" -gt 0 ]; then
  "$PYTHON" - "$BACKUP_ROOT" "$OUT_DIR" "$KEEP" <<'PY'
import pathlib
import shutil
import sys

root = pathlib.Path(sys.argv[1])
current = pathlib.Path(sys.argv[2]).resolve()
keep = int(sys.argv[3])
if root.is_dir():
    dirs = [
        p
        for p in root.iterdir()
        if p.is_dir() and (p / "manifest.json").is_file() and p.resolve() != current
    ]
    dirs.sort(key=lambda p: (p.stat().st_mtime, p.name))
    while len(dirs) + 1 > keep:
        victim = dirs.pop(0)
        shutil.rmtree(victim)
        print(f"[backup] retention: removed {victim.name}")
PY
fi

echo "[backup] OK backup_dir=$OUT_DIR"
