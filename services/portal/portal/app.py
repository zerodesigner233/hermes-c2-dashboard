"""hermes portal 骨架（PT-01）：FastAPI + Jinja2 + HTMX。

路由组：`/`、`/healthz`、`/metrics`、`/login`、`/dashboard*`、`/store*`、`/admin*`。
权限口径对齐 DES-02 权限矩阵（services/portal/contracts/permission_matrix.json）：
  - 未登录访问 session 路由：JSON 客户端 401；浏览器（Accept: text/html）302 → /login?next=…；
  - 权限不足 → 403（PermissionDeniedError 统一处理）；角色门槛（min_role）与权限同时校验（DES-02 §floor）。
PT-01 骨架 + PT-02 交易核心：订单状态机 / 支付回调验签幂等 / 下载令牌（portal/store/*）；看板数据与真实商品仍待 PT-04/PT-05。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)
from fastapi.templating import Jinja2Templates
from hermes_platform.audit import AuditLog
from hermes_platform.config import Settings
from hermes_platform.errors import HermesError, PermissionDeniedError
from hermes_platform.idempotency import IdempotencyStore
from hermes_platform.metrics import Registry
from hermes_platform.rbac import Permission, Role, has_permission, parse_role
from starlette.middleware.base import BaseHTTPMiddleware

from .auth import (
    COOKIE_NAME,
    Session,
    SessionSigner,
    User,
    load_users,
    verify_credentials,
)
from .dashboard import queries as dashboard_queries
from .store import downloads as downloads_mod
from .store.models import PortalStore, iso_from_epoch
from .store.payments import InvalidPaymentParamsError, PaymentService, sign_payload
from .store.state_machine import IllegalTransitionError

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"
ROLE_LEVEL: dict[Role, int] = {Role.VIEWER: 0, Role.USER: 1, Role.ADMIN: 2}
_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,80}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_TOKEN_ERROR_META: dict[str, tuple[str, str]] = {
    "TOKEN_NOT_FOUND": ("下载链接无效或不存在", "未能找到对应的下载令牌，可能链接已被截断、拼写错误或从未签发。"),
    "TOKEN_EXPIRED": ("下载令牌已过期", "该下载令牌已超过 72 小时有效期，无法继续下载。"),
    "TOKEN_REVOKED": ("下载令牌已被撤销", "关联订单可能已退款，或该令牌已被管理员主动撤销。"),
    "TOKEN_LIMIT": ("下载次数已达上限", "每个下载令牌最多允许下载 5 次，已达到使用上限。"),
}
PORTFOLIO_CASES: tuple[dict, ...] = (
    {
        "slug": "a1-copilot",
        "code": "A1 / A2",
        "track": "AI 工程",
        "title": "受控招聘问答 Copilot（结构化 SQL + 原文 FTS）",
        "summary": "基于预置工具契约与只读 SQL 执行器，结合 SQLite FTS5 原文检索；回答强制携带 row_id 与 source_url 引用，无证据即拒答。",
        "stack": ("FastAPI", "ToolSpec", "SQLite FTS5", "引用校验"),
        "module_path": "services/copilot",
        "contract": "docs/adr/0007-copilot-contract.md",
        "metric_highlight": "13 个受控工具（T01–T12 + T13）；golden_30/20 离线评测引用与拒答率 100%",
        "highlights": (
            "所有查询限定在预置 SQL 模板与命名参数白名单内，执行前经过只读语句校验。",
            "结构化统计与公告原文 FTS5 分段检索统一收敛到 /ask 入口与同一套引用/拒答规范。",
            "配套 golden_30（结构化）+ golden_20（原文）离线评测集与失败分类报告。",
        ),
        "entry_href": "/dashboard/criteria",
        "entry_label": "查看口径说明 →",
        "store_product_id": "demo-1",
    },
    {
        "slug": "b1-warehouse",
        "code": "B1",
        "track": "数据工程",
        "title": "招聘情报数据仓库与看板（唯一口径 + dbt 分层）",
        "summary": "将采集与建模解耦，围绕唯一口径实现专业、应届、学历、截止判定，并通过 Portal 看板提供指标概览、HTMX 筛选与 CSV 导出。",
        "stack": ("Python", "DuckDB / SQLite", "dbt", "HTMX", "内联 SVG"),
        "module_path": "services/warehouse",
        "contract": "docs/adr/0005-data-model.md",
        "metric_highlight": "32 条演示在报岗位 + 30 天趋势；看板 P95 < 2s，导出受 RBAC 与审计约束",
        "highlights": (
            "口径唯一实现于 criteria.py（区分“专业不限”与“计算机类不限”，排除选聘/选调误判应届）。",
            "看板 3 页（总览 / 岗位筛选 / 口径说明）使用内联 SVG 与本地 vendored HTMX，零外部 CDN。",
            "全部筛选参数走绑定查询与白名单校验，导出 CSV 写入 dashboard.export 审计日志。",
        ),
        "entry_href": "/dashboard",
        "entry_label": "打开数据看板 →",
        "store_product_id": "demo-1",
    },
    {
        "slug": "d2-audio-analyzer",
        "code": "D2",
        "track": "音频工程",
        "title": "音频特征分析与阈值回归 CLI",
        "summary": "调用 ffprobe / ffmpeg 输出响度（LUFS）、峰值、削波、静音段与三频段能量报告，支持基线阈值对比与目录批处理失败隔离。",
        "stack": ("Python", "Pydantic", "ffmpeg / ffprobe", "JSON Schema"),
        "module_path": "services/audio_analyzer",
        "contract": "docs/adr/0009-audio-metrics.md",
        "metric_highlight": "37 条单测 + 10 样本可复现回归；同输入 stable_hash 一致",
        "highlights": (
            "只输出客观声学指标与 BREACH 阈值判定，不做无依据的自动调音建议。",
            "报告模型由 Pydantic 作为唯一真源并导出 JSON Schema（report.schema.json）。",
            "支持批处理隔离单文件错误，作为 D1 音频渲染管线的回归门禁工具。",
        ),
        "entry_href": "/store/products/demo-2",
        "entry_label": "查看样例商品 →",
        "store_product_id": "demo-2",
    },
)
__version__ = "0.1.0"


def _safe_next(raw: str | None) -> str:
    """防开放重定向：只允许站内绝对路径（以单个 / 开头）。"""
    if not raw or not isinstance(raw, str):
        return "/dashboard"
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return "/dashboard"
    return raw


def _wants_html(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "")


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


class _ObservabilityMiddleware(BaseHTTPMiddleware):
    """请求计数 + 延迟直方图 + request_id + 基础安全响应头。"""

    async def dispatch(self, request: Request, call_next):
        rid = uuid.uuid4().hex[:12]
        request.state.request_id = rid
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        metrics = request.app.state.metrics
        path = request.url.path
        # 路径归一（避免把 id 打成高基数标签）
        for prefix in ("/store/products/", "/store/orders/", "/store/mock-pay/", "/store/download/", "/admin/orders/", "/cases/"):
            if path.startswith(prefix):
                path = prefix + "{id}"
        metrics["requests_total"].inc(path=path, status=str(response.status_code))
        metrics["request_latency_ms"].observe(elapsed_ms)
        response.headers.setdefault("x-request-id", rid)
        response.headers.setdefault("x-content-type-options", "nosniff")
        response.headers.setdefault("x-frame-options", "DENY")
        response.headers.setdefault("referrer-policy", "same-origin")
        return response


def create_app(
    *,
    audit_db_path: str = ":memory:",
    users_raw: str | None = None,
    session_secret: str | None = None,
    settings: Settings | None = None,
    session_ttl_s: int | None = None,
    store_db_path: str = ":memory:",
    idem_db_path: str = ":memory:",
    pay_secret: str | None = None,
    now_epoch=None,
    sample_file: str | None = None,
    dashboard_conn=None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    audit = AuditLog(audit_db_path)
    users: dict[str, User] = load_users(users_raw)
    secret = session_secret or os.environ.get("HERMES_PORTAL_SECRET", "dev-secret-change-me")
    signer = SessionSigner(secret, ttl_s=session_ttl_s or 8 * 3600)

    registry = Registry()
    metrics = {
        "requests_total": registry.counter("hermes_requests_total", "HTTP 请求总数", ("path", "status")),
        "request_latency_ms": registry.histogram(
            "hermes_request_latency_ms",
            "端到端请求耗时(ms)",
            buckets=(10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000),
        ),
        "logins_total": registry.counter("hermes_portal_logins_total", "登录尝试次数", ("result",)),
        "active_sessions": registry.gauge("hermes_portal_active_sessions", "活跃会话数（进程内近似）"),
        "up": registry.gauge("hermes_up", "服务存活（1=up）"),
    }
    metrics["up"].set(1)

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    app = FastAPI(title="hermes portal", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.audit = audit
    app.state.users = users
    app.state.signer = signer
    app.state.metrics = metrics
    app.state.registry = registry
    store = PortalStore(store_db_path)
    store.seed_default_products(sample_file)
    idem = IdempotencyStore(idem_db_path)
    payments = PaymentService(store, audit, idem, secret=pay_secret, now_epoch=now_epoch)
    app.state.store = store
    app.state.idem = idem
    app.state.payments = payments
    if dashboard_conn is None:
        dashboard_conn = dashboard_queries.build_demo_mart_db()
    app.state.dashboard_conn = dashboard_conn
    app.state.db_lock = threading.Lock()
    app.state.templates = templates
    app.state.version = __version__
    app.add_middleware(_ObservabilityMiddleware)

    # ---------------- 会话 / 权限 ----------------
    def current_session(request: Request) -> Session | None:
        return signer.verify(request.cookies.get(COOKIE_NAME))

    def guard(request: Request, perm: Permission, *, min_role: Role = Role.VIEWER, html: bool = True):
        """返回 (session, None) 表示通过；否则返回 (None, response/raise)。失败抛 PermissionDeniedError（403）。"""
        sess = current_session(request)
        if sess is None:
            if html and _wants_html(request):
                return None, RedirectResponse(f"/login?next={quote(request.url.path)}", status_code=302)
            return None, JSONResponse({"code": "UNAUTHENTICATED", "message": "请先登录"}, status_code=401)
        role = parse_role(sess.role)
        if not has_permission(role, perm) or ROLE_LEVEL[role] < ROLE_LEVEL[min_role]:
            raise PermissionDeniedError(f"角色 {role.value} 无权访问 {request.url.path}", role=role.value, permission=perm.value)
        return sess, None

    app.state.guard = guard

    def ctx(request: Request, sess: Session | None, **extra) -> dict:
        base = {
            "request": request,
            "user": sess.sub if sess else None,
            "role": sess.role if sess else None,
            "active": "",
            "version": __version__,
        }
        base.update(extra)
        return base

    # ---------------- 异常处理 ----------------
    @app.exception_handler(PermissionDeniedError)
    async def _perm_denied(request: Request, exc: PermissionDeniedError):
        if _wants_html(request):
            body = templates.get_template("error.html").render(
                request=request, code=403, title="无权访问", message=exc.message, user=None, role=None, active="", version=__version__
            )
            return HTMLResponse(body, status_code=403)
        return JSONResponse({"code": exc.code, "message": exc.message, "details": exc.details}, status_code=403)

    @app.exception_handler(HermesError)
    async def _hermes_error(request: Request, exc: HermesError):
        return JSONResponse({"code": exc.code, "message": exc.message, "details": exc.details}, status_code=exc.http_status)

    # ---------------- 公共路由 ----------------
    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request):
        sess = current_session(request)
        return templates.TemplateResponse(request, "home.html", ctx(request, sess, active="home"))

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok", "service": "portal", "version": __version__}

    @app.get("/static/htmx.min.js")
    async def static_htmx():
        return FileResponse(str(STATIC_DIR / "htmx.min.js"), media_type="application/javascript")

    @app.get("/static/app.css")
    async def static_css():
        return FileResponse(str(STATIC_DIR / "app.css"), media_type="text/css; charset=utf-8")

    @app.get("/metrics")
    async def metrics_endpoint(request: Request):
        sess, resp = guard(request, Permission.ADMIN, min_role=Role.ADMIN, html=False)
        if resp is not None:
            return resp
        return PlainTextResponse(registry.render(), media_type="text/plain; version=0.0.4; charset=utf-8")

    # ---------------- 登录 / 登出 ----------------
    @app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request, next: str = "/dashboard", error: str | None = None):
        sess = current_session(request)
        return templates.TemplateResponse(
            request, "login.html", ctx(request, sess, active="login", next=_safe_next(next), error=error)
        )

    @app.post("/login")
    async def login_submit(
        request: Request,
        username: str = Form(default=""),
        password: str = Form(default=""),
        next: str = Form(default="/dashboard"),
    ):
        rid = getattr(request.state, "request_id", "")
        user = verify_credentials(users, username.strip(), password)
        if user is None:
            audit.record(
                actor=(username.strip() or "anonymous")[:40], role="anonymous", action="auth.login_failed",
                resource="session", request_id=rid, ip=_client_ip(request),
            )
            metrics["logins_total"].inc(result="failure")
            return RedirectResponse("/login?error=1", status_code=302)
        token, sess = signer.issue(user.username, user.role)
        audit.record(
            actor=user.username, role=user.role.value, action="auth.login", resource="session",
            resource_id=sess.jti, request_id=rid, ip=_client_ip(request),
        )
        metrics["logins_total"].inc(result="success")
        metrics["active_sessions"].set(metrics["active_sessions"].value() + 1)
        response = RedirectResponse(_safe_next(next), status_code=302)
        response.set_cookie(
            COOKIE_NAME, token, max_age=signer.ttl_s, httponly=True, samesite="lax", path="/",
            secure=os.environ.get("HERMES_COOKIE_SECURE", "0") == "1",
        )
        return response

    @app.post("/logout")
    async def logout(request: Request):
        rid = getattr(request.state, "request_id", "")
        sess = current_session(request)
        if sess is not None:
            audit.record(actor=sess.sub, role=sess.role, action="auth.logout", resource="session", resource_id=sess.jti, request_id=rid)
        response = RedirectResponse("/login", status_code=302)
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    # 看板（C2）路由：portal/dashboard/routes.py（PT-03 注册在 create_app 末尾）

    # ---------------- 作品案例（公开浏览：A1 / B1 / D2 入口） ----------------
    cases_by_slug = {c["slug"]: c for c in PORTFOLIO_CASES}

    @app.get("/cases", response_class=HTMLResponse)
    async def cases_index(request: Request):
        sess = current_session(request)
        return templates.TemplateResponse(
            request, "cases/index.html", ctx(request, sess, active="cases", cases=PORTFOLIO_CASES)
        )

    @app.get("/cases/{slug}", response_class=HTMLResponse)
    async def cases_detail(request: Request, slug: str):
        sess = current_session(request)
        safe_slug = slug[:40]
        case = cases_by_slug.get(safe_slug)
        status = 200 if case is not None else 404
        return templates.TemplateResponse(
            request,
            "cases/detail.html",
            ctx(request, sess, active="cases", case=case, slug=safe_slug),
            status_code=status,
        )

    # ---------------- 商店（PT-02 核心 + PT-04 前台页面） ----------------
    @app.get("/store", response_class=HTMLResponse)
    async def store_page(request: Request):
        sess = current_session(request)
        return templates.TemplateResponse(
            request, "store/list.html",
            ctx(request, sess, active="store", products=store.list_products()),
        )

    @app.get("/store/products/{product_id}", response_class=HTMLResponse)
    async def store_product(request: Request, product_id: str):
        sess = current_session(request)
        safe_id = product_id[:40]
        product = store.get_product(safe_id)
        return templates.TemplateResponse(
            request, "store/detail.html",
            ctx(request, sess, active="store", product_id=safe_id, product=product),
        )

    @app.post("/store/orders")
    async def store_create_order(request: Request):
        ctype = request.headers.get("content-type", "").lower()
        is_form = ctype.startswith("application/x-www-form-urlencoded") or ctype.startswith("multipart/form-data")
        rid = getattr(request.state, "request_id", "")
        if is_form:
            form = await request.form()
            raw_pid = str(form.get("product_id") or "").strip()
            sess = current_session(request)
            if sess is None:
                target = f"/store/products/{raw_pid}" if _SAFE_ID_RE.match(raw_pid) else "/store"
                return RedirectResponse(f"/login?next={quote(target)}", status_code=302)
            role = parse_role(sess.role)
            if not has_permission(role, Permission.QUERY) or ROLE_LEVEL[role] < ROLE_LEVEL[Role.USER]:
                raise PermissionDeniedError(
                    f"角色 {role.value} 无权访问 {request.url.path}",
                    role=role.value,
                    permission=Permission.QUERY.value,
                )
            order = payments.create_order(sess.sub, sess.role, raw_pid, request_id=rid)
            return RedirectResponse(f"/store/mock-pay/{order['order_no']}", status_code=303)

        sess, resp = guard(request, Permission.QUERY, min_role=Role.USER)
        if resp is not None:
            return resp
        try:
            payload = await request.json()
        except Exception as exc:  # noqa: BLE001
            raise InvalidPaymentParamsError('请求体必须是 JSON: {"product_id": "..."}') from exc
        if not isinstance(payload, dict):
            raise InvalidPaymentParamsError("请求体必须是 JSON 对象")
        order = payments.create_order(sess.sub, sess.role, payload.get("product_id"), request_id=rid)
        return JSONResponse(order, status_code=201)

    @app.get("/store/mock-pay/{order_no}", response_class=HTMLResponse)
    async def store_mock_pay_page(request: Request, order_no: str):
        sess, resp = guard(request, Permission.QUERY, min_role=Role.USER)
        if resp is not None:
            return resp
        order = payments.get_order_for(order_no[:40], sess.sub, sess.role)
        product = store.get_product(order["product_id"])
        event_id = f"evt_sbx_{order['order_no']}_{uuid.uuid4().hex[:6]}"
        return templates.TemplateResponse(
            request,
            "store/mock_pay.html",
            ctx(request, sess, active="store", order=order, product=product, event_id=event_id,
                error_code=None, error_message=None, outcome_title=None, outcome_note=None),
        )

    @app.post("/store/mock-pay/{order_no}/confirm", response_class=HTMLResponse)
    async def store_mock_pay_confirm(request: Request, order_no: str):
        sess, resp = guard(request, Permission.QUERY, min_role=Role.USER)
        if resp is not None:
            return resp
        order = payments.get_order_for(order_no[:40], sess.sub, sess.role)
        product = store.get_product(order["product_id"])
        form = await request.form()
        outcome = str(form.get("outcome") or "").strip().lower()
        event_id = str(form.get("event_id") or "").strip()
        if outcome not in ("paid", "failed"):
            return templates.TemplateResponse(
                request,
                "store/mock_pay.html",
                ctx(request, sess, active="store", order=order, product=product,
                    event_id=f"evt_sbx_{order['order_no']}_{uuid.uuid4().hex[:6]}",
                    error_code="INVALID_PARAMS", error_message="沙箱支付结果只允许 paid 或 failed。",
                    outcome_title=None, outcome_note=None),
                status_code=422,
            )
        if not _EVENT_ID_RE.match(event_id):
            return templates.TemplateResponse(
                request,
                "store/mock_pay.html",
                ctx(request, sess, active="store", order=order, product=product,
                    event_id=f"evt_sbx_{order['order_no']}_{uuid.uuid4().hex[:6]}",
                    error_code="INVALID_PARAMS", error_message="event_id 格式非法（仅允许字母、数字、下划线、短横线，4–80 位）。",
                    outcome_title=None, outcome_note=None),
                status_code=422,
            )
        now = payments.now()
        payload = {
            "event_id": event_id,
            "order_no": order["order_no"],
            "amount_cents": int(order["amount_cents"]),
            "status": outcome,
            "paid_at": iso_from_epoch(now),
        }
        raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        ts = str(int(now))
        sig = sign_payload(payments.secret, ts, raw_body)
        rid = getattr(request.state, "request_id", "")
        try:
            result = payments.handle_webhook(raw_body, ts, sig, request_id=rid)
        except IllegalTransitionError as exc:
            fresh_order = store.get_order(order["order_no"]) or order
            return templates.TemplateResponse(
                request,
                "store/mock_pay.html",
                ctx(request, sess, active="store", order=fresh_order, product=product, event_id=event_id,
                    error_code=exc.code, error_message=exc.message, outcome_title=None, outcome_note=None),
                status_code=exc.http_status,
            )
        fresh_order = store.get_order(order["order_no"]) or order
        if outcome == "paid":
            return templates.TemplateResponse(
                request,
                "store/download.html",
                ctx(request, sess, active="store", order=fresh_order, product=product, event_id=event_id,
                    duplicate=bool(result.get("duplicate")), download_url=result.get("download_url"),
                    error_code=None, error_title=None, error_message=None, http_status=None),
            )
        return templates.TemplateResponse(
            request,
            "store/mock_pay.html",
            ctx(request, sess, active="store", order=fresh_order, product=product, event_id=event_id,
                error_code=None, error_message=None,
                outcome_title="已模拟支付失败",
                outcome_note="订单状态已更新为 CANCELLED，未签发下载令牌。如需重试请返回商店重新下单。"),
        )

    @app.get("/store/orders/{order_no}")
    async def store_order_detail(request: Request, order_no: str):
        sess, resp = guard(request, Permission.QUERY, min_role=Role.USER)
        if resp is not None:
            return resp
        order = payments.get_order_for(order_no[:40], sess.sub, sess.role)
        if _wants_html(request):
            product = store.get_product(order["product_id"])
            return templates.TemplateResponse(
                request, "store/order_detail.html",
                ctx(request, sess, active="store", order=order, product=product),
            )
        return JSONResponse({
            "order_no": order["order_no"], "user_id": order["user_id"], "product_id": order["product_id"],
            "amount_cents": order["amount_cents"], "state": order["state"],
            "refund_from_state": order["refund_from_state"], "created_at": order["created_at"],
            "paid_at": order["paid_at"], "delivered_at": order["delivered_at"],
        })

    @app.post("/store/payments/webhook")
    async def payments_webhook(request: Request):
        raw = await request.body()
        rid = getattr(request.state, "request_id", "")
        result = payments.handle_webhook(
            raw, request.headers.get("x-pay-timestamp"), request.headers.get("x-pay-signature"), request_id=rid
        )
        return JSONResponse(result, status_code=200)

    @app.get("/store/download/{token}")
    async def store_download(request: Request, token: str):
        rid = getattr(request.state, "request_id", "")
        try:
            token_row = downloads_mod.consume_download(store, token, now_epoch=payments.now())
            order = store.get_order(token_row["order_no"])
            product = store.get_product(order["product_id"]) if order else None
            if product is None:
                raise downloads_mod.TokenNotFoundError("令牌对应的商品不存在")
            file_path = Path(product["file_path"])
            if not file_path.is_file():
                raise downloads_mod.TokenNotFoundError("商品文件缺失")
        except downloads_mod.DownloadTokenError as exc:
            if _wants_html(request):
                sess = current_session(request)
                title, detail = _TOKEN_ERROR_META.get(exc.code, ("下载链接失效", exc.message))
                body = templates.get_template("store/download.html").render(
                    ctx(
                        request, sess, active="store", order=None, product=None, event_id=None,
                        duplicate=False, download_url=None, error_code=exc.code, error_title=title,
                        error_message=detail, http_status=exc.http_status,
                    )
                )
                return HTMLResponse(body, status_code=exc.http_status)
            raise
        audit.record(
            actor="token", role="anonymous", action="download.served", resource="token",
            resource_id=token_row["token_hash"][:8], request_id=rid,
            after={"order_no": token_row["order_no"], "downloads_count": token_row["downloads_count"]},
        )
        return FileResponse(path=str(file_path), filename=file_path.name, media_type="application/octet-stream")

    # ---------------- 管理台 ----------------
    @app.get("/admin", response_class=HTMLResponse)
    async def admin_home(request: Request):
        sess, resp = guard(request, Permission.ADMIN, min_role=Role.ADMIN)
        if resp is not None:
            return resp
        return templates.TemplateResponse(
            request, "admin.html", ctx(request, sess, active="admin", section="overview", orders=None)
        )

    @app.get("/admin/orders", response_class=HTMLResponse)
    async def admin_orders(request: Request):
        sess, resp = guard(request, Permission.ORDERS_MANAGE, min_role=Role.ADMIN)
        if resp is not None:
            return resp
        return templates.TemplateResponse(
            request, "admin.html", ctx(request, sess, active="admin", section="orders", orders=store.list_orders())
        )

    @app.post("/admin/orders/{order_no}/confirm")
    async def admin_order_confirm(request: Request, order_no: str):
        sess, resp = guard(request, Permission.ORDERS_MANAGE, min_role=Role.ADMIN)
        if resp is not None:
            return resp
        rid = getattr(request.state, "request_id", "")
        return JSONResponse(payments.admin_confirm(order_no[:40], sess.sub, sess.role, request_id=rid), status_code=200)

    @app.post("/admin/orders/{order_no}/refund")
    async def admin_order_refund(request: Request, order_no: str):
        sess, resp = guard(request, Permission.ORDERS_MANAGE, min_role=Role.ADMIN)
        if resp is not None:
            return resp
        rid = getattr(request.state, "request_id", "")
        return JSONResponse(payments.admin_refund(order_no[:40], sess.sub, sess.role, request_id=rid), status_code=200)

    from .dashboard.routes import register_dashboard_routes

    register_dashboard_routes(app)
    return app


# uvicorn portal.app:app（生产用 HERMES_PORTAL_SECRET / HERMES_AUDIT_DB_PATH 等环境变量）
app = create_app(audit_db_path=os.environ.get("HERMES_AUDIT_DB_PATH", ":memory:"))
