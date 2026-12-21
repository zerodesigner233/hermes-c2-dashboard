"""portal 冒烟测试（ST-01，unittest，不依赖 pytest）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_ROOT.parents[1]

for _p in (REPO_ROOT / "platform", SERVICE_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


class TestPortalSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from fastapi.testclient import TestClient
        from portal.app import app

        cls.client = TestClient(app)

    def test_import(self) -> None:
        import portal
        import portal.app

        self.assertIsNotNone(portal)
        self.assertTrue(hasattr(portal.app, "create_app"))

    def test_healthz(self) -> None:
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body.get("status"), "ok")
        self.assertEqual(body.get("service"), "portal")

    def test_home_html(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers.get("content-type", ""))

    def test_negative_metrics_unauthenticated(self) -> None:
        resp = self.client.get("/metrics")
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json().get("code"), "UNAUTHENTICATED")

    def test_negative_bad_login_rejected(self) -> None:
        resp = self.client.post(
            "/login",
            data={"username": "no-such-user", "password": "wrong-password", "next": "/dashboard"},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login?error=1", resp.headers.get("location", ""))


if __name__ == "__main__":
    unittest.main()
