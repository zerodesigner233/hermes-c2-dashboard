"""PT-03 看板单测：3 页渲染、筛选参数绑定/分页/非法输入、HTMX 局部刷新、口径页、导出 RBAC+审计、P95<2s。"""
from __future__ import annotations

import time
import unittest

from fastapi.testclient import TestClient
from hermes_platform.audit import AuditLog
from portal.app import create_app
from portal.dashboard import queries as q

HTML = {"accept": "text/html"}
HX = {"accept": "text/html", "hx-request": "true"}


class QueriesUnitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = q.build_demo_mart_db()

    def test_demo_db_shape(self):
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM mart_jobs_active").fetchone()[0], 32)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM mart_jobs_daily").fetchone()[0], 30)
        regions = q.list_regions(self.conn)
        self.assertEqual(set(regions), {"湖南", "江西", "广东", "贵州", "广西"})

    def test_metrics(self):
        m = q.dashboard_metrics(self.conn)
        self.assertEqual(m["total_active"], 32)
        self.assertEqual(m["data_as_of"], "2026-12-20")
        self.assertEqual(m["trend_days"], 30)
        self.assertGreater(m["match_count"], 0)
        self.assertGreater(m["new_7d"], 0)
        self.assertEqual(len(m["by_region"]), 5)
        self.assertEqual(m["by_region"][0]["region"], "湖南")
        self.assertGreaterEqual(m["fresh_count"], 1)
        self.assertGreaterEqual(m["degree_count"], 1)
        self.assertGreaterEqual(m["expiring_7d"], 1)
        trend = m["trend"]
        self.assertLess(trend[0]["stat_date"], trend[-1]["stat_date"])

    def test_search_and_binding(self):
        r = q.search_jobs(self.conn, page=1, page_size=5)
        self.assertEqual(r["total"], 32)
        self.assertEqual(len(r["items"]), 5)
        self.assertEqual(r["pages"], 7)
        p2 = q.search_jobs(self.conn, page=2, page_size=5)
        self.assertNotEqual([x["row_id"] for x in r["items"]], [x["row_id"] for x in p2["items"]])
        # 排序：deadline 非空升序、NULL 最后
        deadlines = [x["deadline"] for x in p2["items"] if x["deadline"] is not None]
        self.assertEqual(deadlines, sorted(deadlines))

    def test_filters_combination(self):
        r = q.search_jobs(self.conn, region="湖南", fresh=1, degree=1, major_mode="cs", page=1, page_size=50)
        self.assertGreaterEqual(r["total"], 1)
        for it in r["items"]:
            self.assertEqual(it["region"], "湖南")
            self.assertEqual(it["fresh_ok"], 1)
            self.assertEqual(it["degree_ok"], 1)
            self.assertEqual(it["major_cs"], 1)
        r_u = q.search_jobs(self.conn, major_mode="unlimited", page_size=50)
        self.assertTrue(all(it["major_unlimited"] == 1 for it in r_u["items"]))
        self.assertEqual(q.search_jobs(self.conn, region="西藏")["total"], 0)
        self.assertEqual(q.search_jobs(self.conn, region="西藏")["pages"], 0)

    def test_invalid_params_raise(self):
        for kwargs in (
            {"page": 0}, {"page_size": 0}, {"page_size": 51}, {"major_mode": "evil"},
            {"fresh": 2}, {"degree": "yes"}, {"page": "abc"}, {"region": "湘" * 21},
        ):
            with self.assertRaises(Exception, msg=str(kwargs)) as ctx:
                q.search_jobs(self.conn, **kwargs)
            self.assertEqual(ctx.exception.code, "INVALID_PARAM", str(kwargs))

    def test_injection_is_literal(self):
        r = q.search_jobs(self.conn, region="湖南' OR 1=1 --", page_size=50)
        self.assertEqual(r["total"], 0)  # 绑定参数，被当字面量
        self.assertEqual(q.search_jobs(self.conn, page_size=50)["total"], 32)  # 表还在

    def test_export_csv_rows_and_filters(self):
        text, n = q.export_jobs_csv(self.conn, region="江西")
        self.assertGreaterEqual(n, 4)
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), n + 1)
        self.assertTrue(lines[0].startswith("row_id,source,source_url,region,unit,name"))
        self.assertTrue(all(",江西," in ln for ln in lines[1:]))
        text_all, n_all = q.export_jobs_csv(self.conn)
        self.assertEqual(n_all, 32)

    def test_svg_points(self):
        res = q.svg_points([1, 3, 2])
        self.assertEqual(len(res["points"].split()), 3)
        self.assertEqual(res["max"], 3)
        self.assertEqual(q.svg_points([])["points"], "")

    def test_criteria_cards(self):
        cards = q.criteria_cards()
        self.assertEqual([c["key"] for c in cards], ["major_unlimited", "major_cs", "fresh", "degree", "deadline"])
        joined = " ".join(c["rule"] for c in cards)
        for kw in ("专业不限", "计算机类不限", "选聘", "本科及以上", "报名时间"):
            self.assertIn(kw, joined)

    def test_demo_db_deterministic(self):
        conn2 = q.build_demo_mart_db()
        self.assertEqual(q.dashboard_metrics(conn2)["total_active"], 32)
        ids1 = sorted(r[0] for r in self.conn.execute("SELECT row_id FROM mart_jobs_active"))
        ids2 = sorted(r[0] for r in conn2.execute("SELECT row_id FROM mart_jobs_active"))
        self.assertEqual(ids1, ids2)


class DashboardPagesTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(audit_db_path=":memory:", session_secret="test-secret")
        self.client = TestClient(self.app, follow_redirects=False)
        self.audit: AuditLog = self.app.state.audit

    def login(self, name: str):
        pw = {"admin": "admin123", "user": "user123", "viewer": "viewer123"}[name]
        r = self.client.post("/login", data={"username": name, "password": pw, "next": "/dashboard"})
        self.assertEqual(r.status_code, 302)

    def logout(self):
        self.client.post("/logout")

    # ---- 3 页渲染 ----
    def test_overview_page_renders_metrics_and_svg(self):
        self.login("viewer")
        r = self.client.get("/dashboard", headers=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertIn("数据看板", r.text)
        self.assertIn("在报岗位", r.text)
        self.assertIn(">32<", r.text)  # 在报总数
        self.assertIn("2026-12-20", r.text)  # 数据更新时间
        self.assertIn("<svg", r.text)
        self.assertIn("<polyline", r.text)
        self.assertIn("地区分布", r.text)
        self.assertIn("湖南", r.text)

    def test_jobs_page_renders_table_and_filters(self):
        self.login("viewer")
        r = self.client.get("/dashboard/jobs", headers=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertIn("岗位筛选", r.text)
        self.assertIn("株洲市财政局", r.text)
        self.assertIn("共 32 条", r.text)
        self.assertIn('hx-get="/dashboard/jobs"', r.text)
        self.assertIn("下一页 →", r.text)
        self.assertIn("每页 10", r.text)

    def test_jobs_filter_and_pagination(self):
        self.login("viewer")
        r = self.client.get("/dashboard/jobs?region=%E6%B1%9F%E8%A5%BF&page_size=2&page=1", headers=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertIn("南昌市科技局", r.text)
        self.assertNotIn("株洲市财政局", r.text)
        self.assertIn("下一页 →", r.text)
        r2 = self.client.get("/dashboard/jobs?region=%E6%B1%9F%E8%A5%BF&page_size=2&page=2", headers=HTML)
        self.assertNotEqual(r.text, r2.text)
        # 组合筛选
        r3 = self.client.get("/dashboard/jobs?fresh=1&degree=1&major_mode=cs&page_size=50", headers=HTML)
        self.assertEqual(r3.status_code, 200)
        self.assertIn("共 ", r3.text)
        # 空结果
        r4 = self.client.get("/dashboard/jobs?region=%E8%A5%BF%E8%97%8F", headers=HTML)
        self.assertEqual(r4.status_code, 200)
        self.assertIn("没有符合条件的记录", r4.text)

    def test_htmx_partial_refresh(self):
        self.login("viewer")
        full = self.client.get("/dashboard/jobs", headers=HTML)
        part = self.client.get("/dashboard/jobs?region=%E6%B9%96%E5%8D%97", headers=HX)
        self.assertEqual(part.status_code, 200)
        self.assertIn("<table", part.text)
        self.assertIn("株洲市财政局", part.text)
        self.assertNotIn("<header", part.text)  # 只有表格片段
        self.assertNotIn("htmx.min.js", part.text)
        self.assertIn("<header", full.text)

    def test_jobs_invalid_query_422(self):
        self.login("viewer")
        for qs in ("page=0", "page_size=999", "major_mode=evil", "fresh=2", "page=abc"):
            r = self.client.get(f"/dashboard/jobs?{qs}", headers=HTML)
            self.assertEqual(r.status_code, 422, qs)
            self.assertEqual(r.json()["code"], "INVALID_PARAM", qs)
        # 注入串按字面量处理 → 200 空结果
        r = self.client.get("/dashboard/jobs?region=%E6%B9%96%E5%8D%97%27%20OR%201%3D1%20--", headers=HTML)
        self.assertEqual(r.status_code, 200)
        self.assertIn("没有符合条件的记录", r.text)

    def test_criteria_page(self):
        self.login("viewer")
        r = self.client.get("/dashboard/criteria", headers=HTML)
        self.assertEqual(r.status_code, 200)
        for kw in ("专业不限", "计算机类不限", "选聘", "本科可报", "报名截止", "报名时间"):
            self.assertIn(kw, r.text)

    def test_dashboard_requires_login(self):
        self.assertEqual(self.client.get("/dashboard").status_code, 401)
        self.assertEqual(self.client.get("/dashboard/jobs").status_code, 401)
        self.assertEqual(self.client.get("/dashboard/criteria").status_code, 401)
        r = self.client.get("/dashboard", headers=HTML)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["location"].startswith("/login"))

    def test_htmx_static_asset_served(self):
        r = self.client.get("/static/htmx.min.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.headers["content-type"])
        self.assertGreater(len(r.content), 10000)

    # ---- 导出 RBAC + 审计（DES-02 矩阵：export ∈ user/admin；viewer 403） ----
    def test_export_rbac_and_audit(self):
        self.assertEqual(self.client.get("/dashboard/export.csv").status_code, 401)
        self.login("viewer")
        r = self.client.get("/dashboard/export.csv", headers=HTML)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(self.audit.query(action="dashboard.export")), 0)
        self.logout()
        self.login("user")
        r = self.client.get("/dashboard/export.csv?region=%E6%B1%9F%E8%A5%BF")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.headers["content-type"])
        self.assertIn("attachment", r.headers["content-disposition"])
        lines = r.text.strip().splitlines()
        self.assertGreaterEqual(len(lines), 5)  # 表头 + 江西 ≥4 行
        self.assertTrue(all(",江西," in ln for ln in lines[1:]))
        rows = self.audit.query(action="dashboard.export", limit=10)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor"], "user")
        self.assertEqual(rows[0]["role"], "user")
        self.assertEqual(rows[0]["meta"]["row_count"], len(lines) - 1)
        self.assertEqual(rows[0]["meta"]["filters"]["region"], "江西")
        self.logout()
        self.login("admin")
        self.assertEqual(self.client.get("/dashboard/export.csv").status_code, 200)
        self.assertEqual(len(self.audit.query(action="dashboard.export", limit=10)), 2)

    def test_export_invalid_filter_422_and_no_audit(self):
        self.login("user")
        r = self.client.get("/dashboard/export.csv?major_mode=evil")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(len(self.audit.query(action="dashboard.export")), 0)

    def test_p95_under_2s(self):
        self.login("viewer")
        lat: list[float] = []
        for i in range(20):
            page = (i % 4) + 1
            t0 = time.perf_counter()
            r = self.client.get(f"/dashboard/jobs?page={page}&page_size=10", headers=HTML)
            lat.append((time.perf_counter() - t0) * 1000.0)
            self.assertEqual(r.status_code, 200)
        lat.sort()
        p95 = lat[max(0, int(len(lat) * 0.95) - 1)]
        self.assertLess(p95, 2000.0, f"p95={p95:.1f}ms")


if __name__ == "__main__":
    unittest.main()
