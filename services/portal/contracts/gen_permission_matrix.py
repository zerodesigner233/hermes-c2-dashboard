#!/usr/bin/env python3
"""DES-02 权限矩阵生成器：端点数 × 角色数 逐格生成 expected_status，并校验 permission 都是 rbac.Permission 的值。

用法：D:/python/python.exe services/portal/contracts/gen_permission_matrix.py
产物：services/portal/contracts/permission_matrix.json（TST-02 的断言源）
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "platform"))

from hermes_platform.rbac import ROLE_PERMISSIONS, Permission, Role  # noqa: E402

ROLES = ["anonymous", "viewer", "user", "admin"]

# (service, method, path, permission, min_role, auth, expected_status)
E = [
    # ---- portal：公开页 ----
    ("portal", "GET", "/", None, None, "public", (200, 200, 200, 200)),
    ("portal", "GET", "/healthz", None, None, "public", (200, 200, 200, 200)),
    ("portal", "GET", "/login", None, None, "public", (200, 200, 200, 200)),
    ("portal", "POST", "/login", None, None, "public", (302, 302, 302, 302)),
    ("portal", "GET", "/metrics", "admin", "admin", "session", (401, 403, 403, 200)),
    # ---- portal：看板（C2） ----
    ("portal", "GET", "/dashboard", "query", "viewer", "session", (401, 200, 200, 200)),
    ("portal", "GET", "/dashboard/jobs", "query", "viewer", "session", (401, 200, 200, 200)),
    ("portal", "GET", "/dashboard/criteria", "query", "viewer", "session", (401, 200, 200, 200)),
    ("portal", "GET", "/dashboard/export.csv", "export", "user", "session", (401, 403, 200, 200)),
    # ---- portal：商店（C1） ----
    ("portal", "GET", "/store", None, None, "public", (200, 200, 200, 200)),
    ("portal", "GET", "/store/products/{id}", None, None, "public", (200, 200, 200, 200)),
    ("portal", "POST", "/store/orders", "query", "user", "session", (401, 403, 201, 201)),
    ("portal", "GET", "/store/orders/{order_no}", "query", "user", "session+owner", (401, 403, 200, 200)),
    ("portal", "POST", "/store/payments/webhook", None, None, "hmac", (200, 200, 200, 200)),
    ("portal", "GET", "/store/download/{token}", None, None, "token", (200, 200, 200, 200)),
    # ---- portal：后台 ----
    ("portal", "GET", "/admin", "admin", "admin", "session", (401, 403, 403, 200)),
    ("portal", "GET", "/admin/orders", "orders:manage", "admin", "session", (401, 403, 403, 200)),
    ("portal", "POST", "/admin/orders/{order_no}/confirm", "orders:manage", "admin", "session", (401, 403, 403, 200)),
    ("portal", "POST", "/admin/orders/{order_no}/refund", "orders:manage", "admin", "session", (401, 403, 403, 200)),
    # ---- ingest（ING-02） ----
    ("ingest", "GET", "/healthz", None, None, "public", (200, 200, 200, 200)),
    ("ingest", "GET", "/metrics", "admin", "admin", "session", (401, 403, 403, 200)),
    ("ingest", "GET", "/jobs", "query", "viewer", "session", (401, 200, 200, 200)),
    ("ingest", "GET", "/stats", "query", "viewer", "session", (401, 200, 200, 200)),
    ("ingest", "GET", "/reports/latest", "query", "viewer", "session", (401, 200, 200, 200)),
    ("ingest", "POST", "/ops/replay", "ops:replay", "admin", "session", (401, 403, 403, 200)),
    ("ingest", "POST", "/ops/reindex", "ops:replay", "admin", "session", (401, 403, 403, 200)),
    # ---- copilot（CP-03） ----
    ("copilot", "GET", "/healthz", None, None, "public", (200, 200, 200, 200)),
    ("copilot", "GET", "/metrics", "admin", "admin", "session", (401, 403, 403, 200)),
    ("copilot", "GET", "/tools", "query", "viewer", "session", (401, 200, 200, 200)),
    ("copilot", "POST", "/ask", "query", "viewer", "session", (401, 200, 200, 200)),
    ("copilot", "POST", "/eval/run", "eval:run", "admin", "session", (401, 403, 403, 200)),
]

PERM_VALUES = {p.value for p in Permission}
ROLE_PERM = {r.value: sorted(p.value for p in ROLE_PERMISSIONS[r]) for r in Role}
ROLE_LEVEL = {"anonymous": 0, "viewer": 1, "user": 2, "admin": 3}


def validate() -> list[str]:
    errs: list[str] = []
    for svc, method, path, perm, min_role, _auth, status in E:
        if perm is not None and perm not in PERM_VALUES:
            errs.append(f"{svc} {method} {path}: permission {perm!r} 不在 rbac.Permission")
        if min_role is not None and min_role not in ROLE_PERM:
            errs.append(f"{svc} {method} {path}: min_role {min_role!r} 不在 Role")
        # 权限与状态一致性：allowed = 具备该 permission 且达到 min_role 门槛（min_role 是附加门槛）
        if perm is not None:
            for idx, rname in enumerate(ROLES):
                if rname == "anonymous":
                    continue
                has_perm = perm in ROLE_PERM.get(rname, [])
                floor_ok = min_role is None or ROLE_LEVEL[rname] >= ROLE_LEVEL[min_role]
                allowed = has_perm and floor_ok
                expect_ok = status[idx] in (200, 201, 302)
                if allowed != expect_ok:
                    errs.append(
                        f"{svc} {method} {path}: 角色 {rname} allowed={allowed} (perm={has_perm}, floor={floor_ok}) 但 expected={status[idx]}"
                    )
    return errs


def main() -> int:
    errs = validate()
    if errs:
        print("permission matrix validation FAILED:")
        for e in errs:
            print(" -", e)
        return 1
    doc = {
        "version": "v1",
        "generated_by": "DES-02 / services/portal/contracts/gen_permission_matrix.py",
        "source_of_truth": "platform/hermes_platform/rbac.py (Role / Permission / ROLE_PERMISSIONS)",
        "roles": ROLES,
        "role_permissions": ROLE_PERM,
        "permissions": sorted(PERM_VALUES),
        "notes": [
            "anonymous = 无会话；auth=session 的端点在匿名时 401（TST-02 断言 401/403 均可，以本表为准）",
            "session+owner：user 只能访问自己的订单，非 owner 的 user 期望 403",
            "hmac / token：不走会话，用签名/令牌校验替代（公开可调用）",
            "permission 为 null 的端点不做 RBAC 检查（public / healthz / 登录 / 回调 / 下载）",
        ],
        "endpoints": [
            {
                "service": svc, "method": method, "path": path, "permission": perm, "min_role": min_role, "auth": auth,
                "expected_status": {r: status[i] for i, r in enumerate(ROLES)},
            }
            for svc, method, path, perm, min_role, auth, status in E
        ],
        "summary": {"endpoint_count": len(E), "roles": len(ROLES), "cells": len(E) * len(ROLES)},
    }
    out = HERE / "permission_matrix.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"written {out}: endpoints={len(E)} cells={len(E) * len(ROLES)} permissions_ok={PERM_VALUES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
