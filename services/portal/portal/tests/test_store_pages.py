"""PT-04 前台页面单测：作品案例、商店列表/详情、沙箱下单→支付→下载闭环、token 失效提示、离线无 CDN、反例与安全。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from portal.app import create_app
from portal.store.models import SAMPLE_FILE

HTML = {"accept": "text/html,application/xhtml+xml"}
USERS = "admin:admin123:admin,user:user123:user,user2:user2123:user,viewer:viewer123:viewer"
PASSWORDS = {"admin": "admin123", "user": "user123", "user2": "user2123", "viewer": "viewer123"}
EXTERNAL_URL_RE = re.compile(r"""(?:src|href|action)\s*=\s*["']https?://|@import\s+["']?https?://|url\(["']?https?://""", re.I)


class FakeClock:
    def __init__(self, start: float = 1_800_000_000.0):
        self.t = float(start)

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def _extract_value(html: str, pattern: str) -> str:
    m = re.search(pattern, html)
    assert m is not None, f"pattern not found: {pattern}"
    return m.group(1)


class PortalFrontendTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.app = create_app(
            audit_db_path=":memory:",
            users_raw=USERS,
            session_secret="test-secret",
            pay_secret="test_pay_secret",
            now_epoch=self.clock,
            store_db_path=":memory:",
            idem_db_path=":memory:",
        )
        self.client = TestClient(self.app, follow_redirects=False)

    def login(self, username: str, next_: str = "/store"):
        r = self.client.post("/login", data={"username": username, "password": PASSWORDS[username], "next": next_})
        self.assertEqual(r.status_code, 302)
        return r

    def logout(self):
        self.client.post("/logout")

    # ---- 静态资源 / 移动端 / 无外部 CDN ----
    def test_app_css_served_offline_and_mobile_ready(self):
        r = self.client.get("/static/app.css")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/css", r.headers["content-type"])
        self.assertIn("@media (max-width: 640px)", r.text)
        self.assertIsNone(EXTERNAL_URL_RE.search(r.text))
        self.assertNotIn("http://", r.text)
        self.assertNotIn("https://", r.text)

    def test_public_pages_have_no_external_cdn_and_viewport(self):
        for path in ("/", "/cases", "/cases/a1-copilot", "/cases/b1-warehouse", "/cases/d2-audio-analyzer", "/store", "/store/products/demo-1", "/login"):
            r = self.client.get(path, headers=HTML)
            self.assertEqual(r.status_code, 200, path)
            self.assertIn('href="/static/app.css"', r.text, path)
            self.assertIn('src="/static/htmx.min.js"', r.text, path)
            self.assertIn('name="viewport"', r.text, path)
            self.assertIn("width=device-width", r.text, path)
            self.assertIsNone(EXTERNAL_URL_RE.search(r.text), f"external URL found on {path}")

    # ---- 作品案例页 ----
    def test_cases_index_and_details(self):
        r = self.client.get("/cases", headers=HTML)
        self.assertEqual(r.status_code, 200)
        for kw in ("A1 / A2", "B1", "D2", "a1-copilot", "b1-warehouse", "d2-audio-analyzer"):
            self.assertIn(kw, r.text)
        for slug, marker in (
            ("a1-copilot", "services/copilot"),
            ("b1-warehouse", "services/warehouse"),
            ("d2-audio-analyzer", "services/audio_analyzer"),
        ):
            d = self.client.get(f"/cases/{slug}", headers=HTML)
            self.assertEqual(d.status_code, 200, slug)
            self.assertIn(marker, d.text)

    def test_case_unknown_slug_404_html(self):
        r = self.client.get("/cases/no-such-case", headers=HTML)
        self.assertEqual(r.status_code, 404)
        self.assertIn('data-testid="case-not-found"', r.text)

    # ---- 商店列表 / 详情 / 空数据 ----
    def test_store_list_and_product_states(self):
        r = self.client.get("/store", headers=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertIn("demo-1", r.text)
        self.assertIn("demo-2", r.text)
        # 未登录查看详情：显示登录下单引导
        d_anon = self.client.get("/store/products/demo-1", headers=HTML)
        self.assertEqual(d_anon.status_code, 200)
        self.assertIn('data-testid="btn-login-to-buy"', d_anon.text)
        self.assertIn("¥99.00", d_anon.text)
        # viewer 查看详情：提示无下单权限
        self.login("viewer")
        d_viewer = self.client.get("/store/products/demo-1", headers=HTML)
        self.assertEqual(d_viewer.status_code, 200)
        self.assertIn("无下单权限", d_viewer.text)
        self.assertNotIn('data-testid="btn-create-order"', d_viewer.text)
        self.logout()
        # user 查看详情：显示下单按钮
        self.login("user")
        d_user = self.client.get("/store/products/demo-1", headers=HTML)
        self.assertEqual(d_user.status_code, 200)
        self.assertIn('data-testid="btn-create-order"', d_user.text)

    def test_store_unknown_product_and_empty_catalog(self):
        r = self.client.get("/store/products/missing-sku", headers=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertIn('data-testid="product-not-found"', r.text)
        # 清空商品（空数据反例）
        self.app.state.store.conn.execute("UPDATE products SET active=0")
        self.app.state.store.conn.commit()
        r_empty = self.client.get("/store", headers=HTML)
        self.assertEqual(r_empty.status_code, 200)
        self.assertIn('data-testid="product-empty"', r_empty.text)

    # ---- 端到端 HTML 沙箱闭环：下单 → 支付 → 下载 → 重放幂等 ----
    def test_html_checkout_sandbox_pay_download_and_replay(self):
        # 1. 登录并从商品详情表单下单
        self.login("user", next_="/store/products/demo-1")
        order_resp = self.client.post("/store/orders", data={"product_id": "demo-1"}, headers=HTML)
        self.assertEqual(order_resp.status_code, 303)
        pay_url = order_resp.headers["location"]
        self.assertTrue(pay_url.startswith("/store/mock-pay/ORD-"))
        order_no = pay_url.rsplit("/", 1)[-1]

        # 2. 打开沙箱支付确认页
        pay_page = self.client.get(pay_url, headers=HTML)
        self.assertEqual(pay_page.status_code, 200)
        self.assertIn("PENDING_PAYMENT", pay_page.text)
        self.assertIsNone(EXTERNAL_URL_RE.search(pay_page.text))
        event_id = _extract_value(pay_page.text, r'name="event_id"\s+value="([^"]+)"')

        # 3. 提交沙箱支付成功 → 交付页含一次性下载链接
        confirm = self.client.post(
            f"/store/mock-pay/{order_no}/confirm",
            data={"outcome": "paid", "event_id": event_id},
            headers=HTML,
        )
        self.assertEqual(confirm.status_code, 200)
        self.assertIn('data-testid="fulfill-banner"', confirm.text)
        self.assertIsNone(EXTERNAL_URL_RE.search(confirm.text))
        dl_url = _extract_value(confirm.text, r'href="(/store/download/[^"]+)"')
        self.assertTrue(dl_url.startswith("/store/download/"))

        # 4. 下载文件字节校验
        dl = self.client.get(dl_url, headers=HTML)
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.content, Path(SAMPLE_FILE).read_bytes())

        # 5. 重放同一事件：duplicate=true，不重复签发令牌
        replay = self.client.post(
            f"/store/mock-pay/{order_no}/confirm",
            data={"outcome": "paid", "event_id": event_id},
            headers=HTML,
        )
        self.assertEqual(replay.status_code, 200)
        self.assertIn('data-testid="replay-banner"', replay.text)
        self.assertNotIn('data-testid="btn-download-file"', replay.text)
        self.assertEqual(self.app.state.store.count("download_tokens"), 1)
        self.assertEqual(self.app.state.store.count("payment_events"), 1)

        # 6. 订单详情 HTML vs JSON 双模态
        html_detail = self.client.get(f"/store/orders/{order_no}", headers=HTML)
        self.assertEqual(html_detail.status_code, 200)
        self.assertIn('data-testid="order-detail"', html_detail.text)
        self.assertIn("DELIVERED", html_detail.text)
        json_detail = self.client.get(f"/store/orders/{order_no}")
        self.assertEqual(json_detail.status_code, 200)
        self.assertEqual(json_detail.json()["state"], "DELIVERED")

    # ---- 反例：支付失败 / 晚到支付 409 / 非法参数与 XSS ----
    def test_sandbox_fail_and_late_payment_rejected(self):
        self.login("user")
        r = self.client.post("/store/orders", data={"product_id": "demo-2"}, headers=HTML)
        order_no = r.headers["location"].rsplit("/", 1)[-1]
        fail_res = self.client.post(
            f"/store/mock-pay/{order_no}/confirm",
            data={"outcome": "failed", "event_id": f"evt_fail_{order_no}"},
            headers=HTML,
        )
        self.assertEqual(fail_res.status_code, 200)
        self.assertIn("CANCELLED", fail_res.text)
        self.assertEqual(self.app.state.store.count("download_tokens"), 0)

        # 已取消订单再发起 paid → 409 ILLEGAL_TRANSITION
        late_res = self.client.post(
            f"/store/mock-pay/{order_no}/confirm",
            data={"outcome": "paid", "event_id": f"evt_late_{order_no}"},
            headers=HTML,
        )
        self.assertEqual(late_res.status_code, 409)
        self.assertIn("ILLEGAL_TRANSITION", late_res.text)

    def test_sandbox_invalid_params_and_xss_escaped(self):
        self.login("user")
        r = self.client.post("/store/orders", data={"product_id": "demo-1"}, headers=HTML)
        order_no = r.headers["location"].rsplit("/", 1)[-1]
        bad_outcome = self.client.post(
            f"/store/mock-pay/{order_no}/confirm",
            data={"outcome": "free", "event_id": "evt_bad_1234"},
            headers=HTML,
        )
        self.assertEqual(bad_outcome.status_code, 422)
        self.assertIn("INVALID_PARAMS", bad_outcome.text)

        bad_eid = self.client.post(
            f"/store/mock-pay/{order_no}/confirm",
            data={"outcome": "paid", "event_id": "<script>alert(1)</script>"},
            headers=HTML,
        )
        self.assertEqual(bad_eid.status_code, 422)
        self.assertNotIn("<script>alert(1)</script>", bad_eid.text)

        # 未知 case slug XSS 转义
        xss_case = self.client.get("/cases/%3Cimg%20src=x%20onerror=alert(1)%3E", headers=HTML)
        self.assertEqual(xss_case.status_code, 404)
        self.assertNotIn("<img src=x onerror=alert(1)>", xss_case.text)

    # ---- 反例：越权 / 未登录重定向 / 跨用户访问 ----
    def test_checkout_rbac_and_idor(self):
        # 匿名表单下单 → 302 回到商品页登录
        anon = self.client.post("/store/orders", data={"product_id": "demo-1"}, headers=HTML)
        self.assertEqual(anon.status_code, 302)
        self.assertEqual(anon.headers["location"], "/login?next=/store/products/demo-1")

        # viewer 表单下单 → 403
        self.login("viewer")
        v_resp = self.client.post("/store/orders", data={"product_id": "demo-1"}, headers=HTML)
        self.assertEqual(v_resp.status_code, 403)
        self.assertIn("无权访问", v_resp.text)
        self.logout()

        # user 创建订单，user2 访问沙箱支付页和提交确认 → 403
        self.login("user")
        order_no = self.client.post("/store/orders", data={"product_id": "demo-1"}, headers=HTML).headers["location"].rsplit("/", 1)[-1]
        self.logout()
        self.login("user2")
        self.assertEqual(self.client.get(f"/store/mock-pay/{order_no}", headers=HTML).status_code, 403)
        self.assertEqual(
            self.client.post(f"/store/mock-pay/{order_no}/confirm", data={"outcome": "paid", "event_id": "evt_idor_1234"}, headers=HTML).status_code,
            403,
        )

    # ---- 下载页 token 失效提示（4 种状态全覆盖） ----
    def _issue_download_url(self) -> tuple[str, str]:
        self.login("user")
        order_no = self.client.post("/store/orders", data={"product_id": "demo-1"}, headers=HTML).headers["location"].rsplit("/", 1)[-1]
        confirm = self.client.post(
            f"/store/mock-pay/{order_no}/confirm",
            data={"outcome": "paid", "event_id": f"evt_tok_{order_no}"},
            headers=HTML,
        )
        dl_url = _extract_value(confirm.text, r'href="(/store/download/[^"]+)"')
        return order_no, dl_url

    def test_download_token_invalid_html_messages(self):
        # 1) 不存在 404（HTML 与 JSON 双验证）
        nf_html = self.client.get("/store/download/definitely-not-a-token", headers=HTML)
        self.assertEqual(nf_html.status_code, 404)
        self.assertIn('data-error-code="TOKEN_NOT_FOUND"', nf_html.text)
        self.assertIn("下载链接无效或不存在", nf_html.text)
        nf_json = self.client.get("/store/download/definitely-not-a-token")
        self.assertEqual(nf_json.status_code, 404)
        self.assertEqual(nf_json.json()["code"], "TOKEN_NOT_FOUND")

        # 2) 超限 429
        _, url_limit = self._issue_download_url()
        for _ in range(5):
            self.assertEqual(self.client.get(url_limit, headers=HTML).status_code, 200)
        lim = self.client.get(url_limit, headers=HTML)
        self.assertEqual(lim.status_code, 429)
        self.assertIn('data-error-code="TOKEN_LIMIT"', lim.text)
        self.assertIn("下载次数已达上限", lim.text)

        # 3) 退款撤销 410
        order_rev, url_rev = self._issue_download_url()
        self.logout()
        self.login("admin")
        self.assertEqual(self.client.post(f"/admin/orders/{order_rev}/refund").status_code, 200)
        rev = self.client.get(url_rev, headers=HTML)
        self.assertEqual(rev.status_code, 410)
        self.assertIn('data-error-code="TOKEN_REVOKED"', rev.text)
        self.assertIn("下载令牌已被撤销", rev.text)
        self.logout()

        # 4) 过期 410
        _, url_exp = self._issue_download_url()
        self.clock.advance(72 * 3600 + 5)
        exp = self.client.get(url_exp, headers=HTML)
        self.assertEqual(exp.status_code, 410)
        self.assertIn('data-error-code="TOKEN_EXPIRED"', exp.text)
        self.assertIn("下载令牌已过期", exp.text)


if __name__ == "__main__":
    unittest.main()
