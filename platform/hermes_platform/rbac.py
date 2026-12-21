"""最小 RBAC：角色 → 权限集合的一次定义，API 与 OPS 共用。

原 B1（viewer/admin）、A1（viewer/admin）、C1（admin/user）、C2（admin/user）各写一套；
这里统一成三个角色。user 是 C 线的登录买家/普通用户，viewer 是只读分析访客。
"""
from __future__ import annotations

from enum import StrEnum

from .errors import PermissionDeniedError


class Role(StrEnum):
    VIEWER = "viewer"
    USER = "user"
    ADMIN = "admin"


class Permission(StrEnum):
    QUERY = "query"            # 只读查询 / 看板 / copilot 问答
    EXPORT = "export"          # 导出 CSV / 下载
    EVAL_RUN = "eval:run"      # 触发离线评测
    OPS_REPLAY = "ops:replay"  # 死信重放 / 重建索引 / 回填
    ORDERS_MANAGE = "orders:manage"  # 订单手动确认 / 退款标记
    ADMIN = "admin"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.QUERY}),
    Role.USER: frozenset({Permission.QUERY, Permission.EXPORT}),
    Role.ADMIN: frozenset(Permission),
}


def parse_role(raw: str | Role | None) -> Role:
    if isinstance(raw, Role):
        return raw
    if not raw:
        return Role.VIEWER
    try:
        return Role(str(raw).strip().lower())
    except ValueError as exc:
        raise PermissionDeniedError(f"未知角色: {raw!r}") from exc


def has_permission(role: str | Role, perm: Permission) -> bool:
    return perm in ROLE_PERMISSIONS[parse_role(role)]


def require(role: str | Role, perm: Permission) -> Role:
    """权限不足抛 PermissionDeniedError（403）。返回解析后的 Role 便于链式使用。"""
    resolved = parse_role(role)
    if perm not in ROLE_PERMISSIONS[resolved]:
        raise PermissionDeniedError(
            f"角色 {resolved.value} 无权执行 {perm.value}", role=resolved.value, permission=perm.value
        )
    return resolved
