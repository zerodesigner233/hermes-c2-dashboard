"""C2 看板 3 页路由（PT-03）：/dashboard 总览、/dashboard/jobs 筛选（HTMX 局部刷新）、/dashboard/criteria 口径、/dashboard/export.csv。

导出权限说明（与 PT-03 brief 的差异，已与 DES-02 权限矩阵对齐）：
  brief 写“仅 admin 可导出”，但权威契约 permission_matrix.json + hermes_platform.rbac 规定：
  export 权限 ∈ {user, admin}，viewer 无 → 按矩阵执行：anonymous 401 / viewer 403 / user 200 / admin 200（TST-02 逐格断言）。
  每次导出写审计 `dashboard.export`（谁、角色、筛选条件、行数、request_id）。
"""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from hermes_platform.errors import InvalidParamError
from hermes_platform.rbac import Permission, Role

from . import queries as q


def _ctx(request: Request, sess, **extra) -> dict:
    base = {
        "request": request,
        "user": sess.sub if sess else None,
        "role": sess.role if sess else None,
        "active": "dashboard",
        "version": request.app.state.version,
    }
    base.update(extra)
    return base


def _parse_filters(request: Request) -> dict:
    params = request.query_params

    def _int(name: str, default: int) -> int:
        raw = params.get(name)
        if raw is None or raw == "":
            return default
        try:
            return int(raw)
        except ValueError as exc:
            raise InvalidParamError(f"{name} 需为整数", param=name) from exc

    region = (params.get("region") or "").strip()
    if len(region) > 20:
        raise InvalidParamError("region 最长 20 字", param="region")
    return {
        "region": region,
        "fresh": params.get("fresh", ""),
        "degree": params.get("degree", ""),
        "major_mode": params.get("major_mode", "any") or "any",
        "page": _int("page", 1),
        "page_size": _int("page_size", 10),
    }


def _query_string(f: dict) -> str:
    d = {k: v for k, v in f.items() if k in ("region", "fresh", "degree", "major_mode", "page_size") and v not in ("", None, "any", 10)}
    if "major_mode" in f and f["major_mode"] != "any":
        d["major_mode"] = f["major_mode"]
    return urlencode(d)


def register_dashboard_routes(app: FastAPI) -> None:
    guard = app.state.guard
    templates = app.state.templates
    audit = app.state.audit
    lock = app.state.db_lock

    def conn():
        return app.state.dashboard_conn

    # ---------------- 总览 ----------------
    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard_overview(request: Request):
        sess, resp = guard(request, Permission.QUERY, min_role=Role.VIEWER)
        if resp is not None:
            return resp
        with lock:
            metrics = q.dashboard_metrics(conn())
        metrics["new_points"] = q.svg_points([t["new_count"] for t in metrics["trend"]])
        metrics["match_points"] = q.svg_points([t["match_count"] for t in metrics["trend"]])
        return templates.TemplateResponse(request, "dashboard/overview.html", _ctx(request, sess, m=metrics))

    # ---------------- 岗位筛选（HTMX 局部刷新） ----------------
    @app.get("/dashboard/jobs", response_class=HTMLResponse)
    async def dashboard_jobs(request: Request):
        sess, resp = guard(request, Permission.QUERY, min_role=Role.VIEWER)
        if resp is not None:
            return resp
        f = _parse_filters(request)
        with lock:
            res = q.search_jobs(conn(), **f)
            regions = q.list_regions(conn())
        partial = request.headers.get("hx-request", "").lower() == "true"
        name = "dashboard/_jobs_table.html" if partial else "dashboard/jobs.html"
        return templates.TemplateResponse(
            request, name, _ctx(request, sess, res=res, f=res["filters"], regions=regions, qs=_query_string(f),
                                htmx=partial)
        )

    # ---------------- 口径说明 ----------------
    @app.get("/dashboard/criteria", response_class=HTMLResponse)
    async def dashboard_criteria(request: Request):
        sess, resp = guard(request, Permission.QUERY, min_role=Role.VIEWER)
        if resp is not None:
            return resp
        return templates.TemplateResponse(
            request, "dashboard/criteria.html", _ctx(request, sess, cards=q.criteria_cards())
        )

    # ---------------- 导出（DES-02 矩阵：user/admin 可导出，viewer 403） ----------------
    @app.get("/dashboard/export.csv")
    async def dashboard_export(request: Request):
        sess, resp = guard(request, Permission.EXPORT, min_role=Role.USER)
        if resp is not None:
            return resp
        f = _parse_filters(request)
        with lock:
            csv_text, n_rows = q.export_jobs_csv(
                conn(), region=f["region"], fresh=f["fresh"], degree=f["degree"], major_mode=f["major_mode"]
            )
        audit.record(
            actor=sess.sub, role=sess.role, action="dashboard.export", resource="dashboard",
            resource_id="jobs.csv", request_id=getattr(request.state, "request_id", ""),
            filters={k: f[k] for k in ("region", "fresh", "degree", "major_mode")}, row_count=n_rows,
        )
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"content-disposition": 'attachment; filename="hermes-jobs.csv"'},
        )
