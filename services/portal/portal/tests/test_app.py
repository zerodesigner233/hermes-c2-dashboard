"""PT-01 portal 骨架单测：会话、RBAC（矩阵口径）、审计、metrics、安全头、占位端点。"""
from __future__ import annotations

import unittest

from fastapi.testclient import TestClient
from hermes_platform.audit import AuditLog
from portal.app import create_app
from portal.auth import SessionSigner, load_users, verify_credentials

HTML = {"accept": "text/html,application/xhtml+xml"}
PASSWORDS = {"admin": "admin123", "user": "user123", "viewer": "viewer123"}


class _Base(unittest.TestCase):
    def setUp(self):
        self.app, self.client = self._new()
        self.audit: AuditLog = self.app.state.audit

    @staticmethod
    def _new():
        app = create_app(audit_db_path=":memory:", session_secret="test-secret")
        return app, TestClient(app, follow_redirects=False)

    def login(self, username: str, *, client: TestClient | None = None, next_: str = "/dashboard"):
        c = client or self.client
        return c.post("/login", data={"username": username, "password": PASSWORDS[username], "next": next_})


class PublicRoutesTest(_Base):
    def test_healthz_public_200(self):
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")

    def test_home_store_product_public_200(self):
        for path in ("/", "/store", "/store/products/demo-1", "/login"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertIn("text/html", r.headers["content-type"])

    def test_security_headers_present(self):
        r = self.client.get("/")
        self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(r.headers.get("x-frame-options"), "DENY")
        self.assertTrue(r.headers.get("x-request-id"))

    def test_dashboard_requires_session_401_json_or_302_html(self):
        r = self.client.get("/dashboard")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["code"], "UNAUTHENTICATED")
        r2 = self.client.get("/dashboard", headers=HTML)
        self.assertEqual(r2.status_code, 302)
        self.assertTrue(r2.headers["location"].startswith("/login?next="))

    def test_unknown_route_404(self):
        self.assertEqual(self.client.get("/nope").status_code, 404)


class LoginLogoutTest(_Base):
    def test_login_success_sets_cookie_and_audit(self):
        r = self.login("user")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/dashboard")
        self.assertIn("hermes_session", r.cookies)
        page = self.client.get("/dashboard", headers=HTML)
        self.assertEqual(page.status_code, 200)
        self.assertIn("数据看板", page.text)
        rows = self.audit.query(action="auth.login")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["actor"], rows[0]["role"], rows[0]["resource"]), ("user", "user", "session"))
        self.assertTrue(rows[0]["resource_id"])

    def test_login_failure_redirects_and_audits(self):
        r = self.client.post("/login", data={"username": "user", "password": "wrong", "next": "/dashboard"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/login?error=1")
        self.assertNotIn("hermes_session", r.cookies)
        self.assertEqual(len(self.audit.query(action="auth.login_failed")), 1)
        self.assertEqual(len(self.audit.query(action="auth.login")), 0)

    def test_empty_or_unknown_user_fails(self):
        r = self.client.post("/login", data={"username": "", "password": "", "next": "/dashboard"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/login?error=1")
        self.assertEqual(self.client.get("/dashboard").status_code, 401)

    def test_open_redirect_blocked(self):
        for bad_next in ("//evil.example/x", "https://evil.example", "/\\evil"):
            r = self.login("user", next_=bad_next)
            self.assertEqual(r.status_code, 302, bad_next)
            self.assertEqual(r.headers["location"], "/dashboard", bad_next)
            self.client.post("/logout")
        r = self.login("user", next_="/dashboard/jobs")
        self.assertEqual(r.headers["location"], "/dashboard/jobs")

    def test_tampered_cookie_rejected(self):
        self.login("admin")
        token = self.client.cookies.get("hermes_session")
        self.client.cookies.set("hermes_session", token[:-1] + ("0" if token[-1] != "0" else "1"))
        self.assertEqual(self.client.get("/dashboard").status_code, 401)

    def test_logout_clears_session_and_audits(self):
        self.login("viewer")
        self.assertEqual(self.client.get("/dashboard").status_code, 200)
        r = self.client.post("/logout")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/login")
        self.assertEqual(self.client.get("/dashboard").status_code, 401)
        self.assertEqual(len(self.audit.query(action="auth.logout")), 1)
        self.assertEqual(self.audit.query(action="auth.logout")[0]["actor"], "viewer")

    def test_expired_token_rejected(self):
        signer = SessionSigner("test-secret")
        token, sess = signer.issue("user", "user", ttl_s=-5)
        self.assertIsNone(signer.verify(token))
        self.assertTrue(sess.expired)
        good, _ = signer.issue("user", "user")
        self.assertIsNotNone(signer.verify(good))
        self.assertIsNone(signer.verify("garbage"))
        self.assertIsNone(signer.verify(None))


class RbacMatrixTest(_Base):
    def test_viewer_dashboard_ok_export_forbidden(self):
        self.login("viewer")
        for path in ("/dashboard", "/dashboard/jobs", "/dashboard/criteria"):
            self.assertEqual(self.client.get(path, headers=HTML).status_code, 200, path)
        r = self.client.get("/dashboard/export.csv", headers=HTML)
        self.assertEqual(r.status_code, 403)
        self.assertIn("无权访问", r.text)
        self.assertEqual(self.client.get("/dashboard/export.csv").json()["code"], "PERMISSION_DENIED")

    def test_user_export_ok_admin_forbidden(self):
        self.login("user")
        r = self.client.get("/dashboard/export.csv")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.headers["content-type"])
        self.assertIn("row_id,source,source_url,region,unit,name", r.text)
        self.assertIn("attachment", r.headers.get("content-disposition", ""))
        self.assertIn("hermes-jobs.csv", r.headers.get("content-disposition", ""))
        self.assertEqual(self.client.get("/admin", headers=HTML).status_code, 403)
        self.assertEqual(self.client.get("/admin/orders").status_code, 403)
        self.assertEqual(self.client.post("/admin/orders/O1/confirm").status_code, 403)

    def test_admin_can_open_admin_pages(self):
        self.login("admin")
        r = self.client.get("/admin", headers=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertIn("管理台", r.text)
        self.assertEqual(self.client.get("/admin/orders", headers=HTML).status_code, 200)
        self.assertEqual(self.client.get("/dashboard", headers=HTML).status_code, 200)

    def test_metrics_rbac_and_has_four_metrics(self):
        self.assertEqual(self.client.get("/metrics").status_code, 401)
        self.login("viewer")
        self.assertEqual(self.client.get("/metrics").status_code, 403)
        self.client.post("/logout")
        self.login("user")
        self.assertEqual(self.client.get("/metrics").status_code, 403)
        self.client.post("/logout")
        self.login("admin")
        r = self.client.get("/metrics")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/plain", r.headers["content-type"])
        names = {line.split()[2] for line in r.text.splitlines() if line.startswith("# TYPE ")}
        for expected in (
            "hermes_requests_total", "hermes_request_latency_ms", "hermes_portal_logins_total",
            "hermes_up", "hermes_portal_active_sessions",
        ):
            self.assertIn(expected, names)
        self.assertGreaterEqual(len(names), 4)
        self.assertIn('hermes_requests_total{path="/login",status="302"}', r.text)  # 中间件在响应后计数

    def test_store_order_stubs_respect_rbac(self):
        self.assertEqual(self.client.post("/store/orders").status_code, 401)
        self.login("viewer")
        self.assertEqual(self.client.post("/store/orders").status_code, 403)
        self.client.post("/logout")
        self.login("user")
        r = self.client.post("/store/orders", json={"product_id": "demo-1"})
        self.assertEqual(r.status_code, 201)
        order_no = r.json()["order_no"]
        self.assertEqual(self.client.get(f"/store/orders/{order_no}").status_code, 200)
        self.assertEqual(self.client.get("/store/orders/ORD-NOPE").status_code, 404)
        self.client.post("/logout")
        self.login("admin")
        self.assertEqual(self.client.post("/admin/orders/ORD-NOPE/confirm").json()["code"], "ORDER_NOT_FOUND")
        self.assertEqual(self.client.post("/admin/orders/ORD-NOPE/refund").status_code, 404)
        # 公开的 webhook / 下载：非法输入不通过（PT-02 实现后 401 验签 / 404 未知令牌）
        self.assertEqual(self.client.post("/store/payments/webhook", content=b"{}").status_code, 401)
        self.assertEqual(self.client.get("/store/download/not-a-token").status_code, 404)

    def test_dashboard_has_mobile_viewport(self):
        self.login("viewer")
        r = self.client.get("/dashboard", headers=HTML)
        self.assertIn('name="viewport"', r.text)
        self.assertIn("width=device-width", r.text)


class AuthUnitTest(unittest.TestCase):
    def test_load_users_and_verify(self):
        users = load_users("alice:secret1:admin,bob:pw:viewer")
        self.assertEqual(users["alice"].role.value, "admin")
        self.assertIsNotNone(verify_credentials(users, "alice", "secret1"))
        self.assertIsNone(verify_credentials(users, "alice", "nope"))
        self.assertIsNone(verify_credentials(users, "ghost", "x"))

    def test_bad_users_raw_raises(self):
        with self.assertRaises(ValueError):
            load_users("bad-entry")

    def test_default_users_raw(self):
        users = load_users("")
        self.assertEqual(set(users), {"admin", "user", "viewer"})
        self.assertEqual(users["admin"].role.value, "admin")


if __name__ == "__main__":
    unittest.main()
