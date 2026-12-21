"""C2 看板查询层（PT-03）：只读、全参数绑定、sqlite/duckdb 通用 SQL。

- `dashboard_metrics(conn)` 总览指标 + 近 30 天趋势 + 地区分布 + data_as_of；
- `search_jobs(conn, ...)` 岗位筛选（分页 1..50，参数白名单，未知/越界 → InvalidParamError 422）；
- `export_jobs_csv(conn, ...)` 导出 CSV（上限 5000 行，同样走绑定参数）；
- `criteria_cards()` 口径说明页内容（与 criteria.py / data_dictionary 对齐）；
- `build_demo_mart_db()` sqlite 内存 demo 库（32 条在报岗位 + 30 天 mart_jobs_daily），仅用于本地演示与单测。
"""
from __future__ import annotations

import csv
import io
import math
import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Any

from hermes_platform.errors import InvalidParamError

DEMO_AS_OF = "2026-12-20"
MAJOR_MODES = ("any", "cs", "unlimited")
MAX_PAGE_SIZE = 50
EXPORT_LIMIT = 5000

DEMO_SCHEMA = """
CREATE TABLE IF NOT EXISTS mart_jobs_active (
    row_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_url TEXT NOT NULL,
    region TEXT NOT NULL,
    unit TEXT NOT NULL,
    name TEXT NOT NULL,
    headcount INTEGER,
    degree_ok INTEGER NOT NULL,
    fresh_ok INTEGER NOT NULL,
    major_unlimited INTEGER NOT NULL,
    major_cs INTEGER NOT NULL,
    match INTEGER NOT NULL,
    publish_date TEXT,
    deadline TEXT,
    days_to_deadline INTEGER,
    needs_manual_review INTEGER NOT NULL DEFAULT 0,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    data_as_of TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mart_jobs_daily (
    stat_date TEXT NOT NULL,
    region TEXT NOT NULL,
    source TEXT NOT NULL,
    new_count INTEGER NOT NULL,
    expired_count INTEGER NOT NULL,
    active_count INTEGER NOT NULL,
    match_count INTEGER NOT NULL
);
"""

_CRITERIA_CARDS: tuple[dict[str, str], ...] = (
    {
        "key": "major_unlimited",
        "title": "专业不限（major_unlimited）",
        "rule": "专业要求写“专业不限 / 不限专业 / 专业要求:不限”（或整串只有“不限/无”）才算；"
                "写“计算机类不限 / 类内不限 / 工学类不限 / 电子信息类不限”不算专业不限。",
        "tip": "问“专业不限”的岗位时，不会把“计算机类不限”的岗位混进来。",
    },
    {
        "key": "major_cs",
        "title": "计算机类可报（major_cs）",
        "rule": "专业写“计算机类不限 / 类内不限 / 工学类不限 / 电子信息类不限”，或列出计算机相关专业"
                "（计算机、软件工程、软件技术、网络工程、信息安全、网络空间安全、电子信息、数据科学、人工智能、物联网、数字媒体技术）任一，即算。",
        "tip": "“专业不限”的岗位 major_cs=0，用 match=1 表达“计算机能报”。",
    },
    {
        "key": "fresh",
        "title": "应届可报（fresh_ok）",
        "rule": "文本含“应届 / 高校毕业生 / 毕业生 / 20xx届 / 20xx—20xx届”可报；"
                "出现“选聘 / 选调 / 遴选 / 调动 / 在职在编 / 在编人员 / 在编在职”一律不算应届可报。",
        "tip": "选聘、选调公告即使出现“高校毕业生”也不计入应届可报岗位。",
    },
    {
        "key": "degree",
        "title": "本科可报（degree_ok）",
        "rule": "含“本科及以上 / 本科或以上 / 大学本科以上 / 大专及以上 / 学历不限”，或出现“本科”字样即可报；"
                "“仅限硕士 / 仅限博士 / 硕士及以上 / 研究生 / 博士研究生 / 高层次人才引进（无本科放宽）”不算。",
        "tip": "“高层次人才引进（博士）”不算本科可报。",
    },
    {
        "key": "deadline",
        "title": "报名截止（deadline / 在报）",
        "rule": "报名时间区间（至 / 到 / — / – / ~ / ～ 或“报名时间/起止”）取后一个日期；只有一个日期且含“截止”取该日期；"
                "无法解析则 deadline 为空 = 默认在报并标记“待人工确认”（不等于“快截止”）。",
        "tip": "无截止日期的岗位不会进入“N 天内截止”。",
    },
)


def criteria_cards() -> list[dict[str, str]]:
    return [dict(c) for c in _CRITERIA_CARDS]


# ---------------- 校验 ----------------
def _check_tri(value: Any, name: str) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or value not in (0, 1, "0", "1"):
        raise InvalidParamError(f"{name} 只能为 1 或 0", param=name)
    return int(value)


def _norm_filters(
    region: str | None = None,
    fresh: Any = None,
    degree: Any = None,
    major_mode: str | None = "any",
) -> dict:
    reg = (region or "").strip()
    if len(reg) > 20:
        raise InvalidParamError("region 最长 20 字", param="region")
    mode = (major_mode or "any").strip()
    if mode not in MAJOR_MODES:
        raise InvalidParamError(f"major_mode 只能取 {list(MAJOR_MODES)}", param="major_mode", allowed=list(MAJOR_MODES))
    return {"region": reg, "fresh": _check_tri(fresh, "fresh"), "degree": _check_tri(degree, "degree"), "major_mode": mode}


def _where(f: dict) -> tuple[str, list]:
    clauses = ["1 = 1"]
    params: list = []
    if f["region"]:
        clauses.append("region = ?")
        params.append(f["region"])
    if f["fresh"] is not None:
        clauses.append("fresh_ok = ?")
        params.append(f["fresh"])
    if f["degree"] is not None:
        clauses.append("degree_ok = ?")
        params.append(f["degree"])
    if f["major_mode"] == "cs":
        clauses.append("major_cs = 1")
    elif f["major_mode"] == "unlimited":
        clauses.append("major_unlimited = 1")
    return " AND ".join(clauses), params


# ---------------- 查询 ----------------
_JOB_COLS = (
    "row_id, source, source_url, region, unit, name, headcount, degree_ok, fresh_ok, major_unlimited, major_cs, match,"
    " publish_date, deadline, days_to_deadline, needs_manual_review, first_seen, data_as_of"
)


def list_regions(conn) -> list[str]:
    rows = conn.execute("SELECT DISTINCT region FROM mart_jobs_active ORDER BY region").fetchall()
    return [str(r[0]) for r in rows]


def search_jobs(
    conn,
    *,
    region: str | None = "",
    fresh: Any = None,
    degree: Any = None,
    major_mode: str | None = "any",
    page: Any = 1,
    page_size: Any = 10,
) -> dict:
    try:
        pg = int(page)
        ps = int(page_size)
    except (TypeError, ValueError) as exc:
        raise InvalidParamError("page/page_size 需为整数") from exc
    if isinstance(page, bool) or isinstance(page_size, bool):
        raise InvalidParamError("page/page_size 需为整数")
    if pg < 1:
        raise InvalidParamError("page 必须 >= 1", param="page")
    if ps < 1 or ps > MAX_PAGE_SIZE:
        raise InvalidParamError(f"page_size 必须在 1..{MAX_PAGE_SIZE}", param="page_size")
    f = _norm_filters(region, fresh, degree, major_mode)
    where, params = _where(f)
    total = int(conn.execute(f"SELECT COUNT(*) FROM mart_jobs_active WHERE {where}", params).fetchone()[0])
    rows = conn.execute(
        f"SELECT {_JOB_COLS} FROM mart_jobs_active WHERE {where}"
        " ORDER BY (deadline IS NULL), deadline, row_id LIMIT ? OFFSET ?",
        [*params, ps, (pg - 1) * ps],
    ).fetchall()
    cols = [c.strip() for c in _JOB_COLS.split(",")]
    items = [dict(zip(cols, r, strict=False)) for r in rows]
    pages = math.ceil(total / ps) if total else 0
    return {
        "items": items, "total": total, "page": pg, "page_size": ps, "pages": pages,
        "filters": f, "clamped_page": min(pg, pages) if pages else 1,
    }


def export_jobs_csv(conn, *, region: str | None = "", fresh: Any = None, degree: Any = None, major_mode: str | None = "any") -> tuple[str, int]:
    f = _norm_filters(region, fresh, degree, major_mode)
    where, params = _where(f)
    rows = conn.execute(
        f"SELECT {_JOB_COLS} FROM mart_jobs_active WHERE {where}"
        " ORDER BY (deadline IS NULL), deadline, row_id LIMIT ?",
        [*params, EXPORT_LIMIT],
    ).fetchall()
    cols = [c.strip() for c in _JOB_COLS.split(",")]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(cols)
    for r in rows:
        writer.writerow(["" if v is None else v for v in r])
    return buf.getvalue(), len(rows)


def dashboard_metrics(conn) -> dict:
    """总览页数据：指标卡 + 近 30 天趋势（mart_jobs_daily）+ 地区分布 + data_as_of。"""
    total = int(conn.execute("SELECT COUNT(*) FROM mart_jobs_active").fetchone()[0])
    match = int(conn.execute("SELECT COUNT(*) FROM mart_jobs_active WHERE match = 1").fetchone()[0])
    fresh = int(conn.execute("SELECT COUNT(*) FROM mart_jobs_active WHERE fresh_ok = 1").fetchone()[0])
    degree = int(conn.execute("SELECT COUNT(*) FROM mart_jobs_active WHERE degree_ok = 1").fetchone()[0])
    expiring7 = int(
        conn.execute(
            "SELECT COUNT(*) FROM mart_jobs_active WHERE deadline IS NOT NULL AND days_to_deadline BETWEEN 0 AND 7"
        ).fetchone()[0]
    )
    review = int(conn.execute("SELECT COUNT(*) FROM mart_jobs_active WHERE needs_manual_review = 1").fetchone()[0])
    as_of_row = conn.execute("SELECT MAX(data_as_of) FROM mart_jobs_active").fetchone()
    data_as_of = str(as_of_row[0]) if as_of_row and as_of_row[0] else None

    trend_rows = conn.execute(
        "SELECT stat_date, new_count, active_count, match_count FROM mart_jobs_daily"
        " ORDER BY stat_date DESC LIMIT 30"
    ).fetchall()
    trend = [
        {"stat_date": str(r[0]), "new_count": int(r[1]), "active_count": int(r[2]), "match_count": int(r[3])}
        for r in reversed(trend_rows)
    ]
    if trend:
        last_day = date.fromisoformat(trend[-1]["stat_date"])
        cutoff = (last_day - timedelta(days=6)).isoformat()
        new_7d = sum(t["new_count"] for t in trend if t["stat_date"] >= cutoff)
    else:
        new_7d = 0

    region_rows = conn.execute(
        "SELECT region, COUNT(*) AS total, SUM(CASE WHEN match = 1 THEN 1 ELSE 0 END) AS match_count"
        " FROM mart_jobs_active GROUP BY region ORDER BY total DESC, region LIMIT 8"
    ).fetchall()
    by_region = [{"region": str(r[0]), "total": int(r[1]), "match_count": int(r[2])} for r in region_rows]

    return {
        "total_active": total, "match_count": match, "fresh_count": fresh, "degree_count": degree,
        "expiring_7d": expiring7, "new_7d": new_7d, "needs_review": review,
        "data_as_of": data_as_of, "trend": trend, "by_region": by_region,
        "trend_days": len(trend),
    }


def svg_points(values: list[float], width: int = 560, height: int = 96, pad: int = 6) -> dict:
    """把序列映射成内联 SVG polyline 坐标（不引图表库）。返回 {points, max, min}。"""
    if not values:
        return {"points": "", "max": 0, "min": 0}
    vmax = max(values)
    vmin = min(values)
    span = (vmax - vmin) or 1
    n = len(values)
    pts = []
    for i, v in enumerate(values):
        x = pad + (width - 2 * pad) * (i / max(1, n - 1))
        y = height - pad - (height - 2 * pad) * ((v - vmin) / span)
        pts.append(f"{x:.1f},{y:.1f}")
    return {"points": " ".join(pts), "max": vmax, "min": vmin}


# ---------------- demo 数据 ----------------
_BASE_ROWS: tuple[tuple, ...] = (
    ("r01", "qgsydw", "https://ex/1", "湖南", "株洲市财政局", "综合管理岗", 1, 1, 1, 1, 0, 1, "2026-11-20", "2026-12-31", 11, 0),
    ("r02", "qgsydw", "https://ex/2", "湖南", "株洲市大数据中心", "信息技术岗", 2, 1, 1, 0, 1, 1, "2026-11-20", "2026-12-31", 11, 0),
    ("r03", "qgsydw", "https://ex/3", "湖南", "株洲市发改委", "项目管理岗", 1, 1, 0, 0, 1, 1, "2026-11-20", "2026-12-25", 5, 0),
    ("r04", "qgsydw", "https://ex/4", "湖南", "株洲市卫健委", "财务岗", 1, 0, 0, 0, 0, 0, "2026-11-20", "2027-01-10", 21, 0),
    ("r05", "beisen", "https://ex/5", "江西", "江西省科学院", "技术岗", 1, 1, 0, 0, 1, 1, "2026-12-05", None, None, 1),
    ("r06", "beisen", "https://ex/6", "湖南", "湖南省高速公路集团", "管培生", 2, 1, 1, 1, 0, 1, "2026-12-10", "2026-12-22", 2, 0),
    ("r07", "offline", "https://ex/7", "广东", "广东省某局", "综合岗", 1, 1, 0, 0, 1, 1, "2026-11-05", "2026-12-10", -10, 0),
    ("r08", "qgsydw", "https://ex/8", "湖南", "株洲市农科所", "研究员岗", None, 0, 0, 0, 1, 1, "2026-11-20", "2027-02-01", 43, 0),
)

_EXTRA_UNITS: dict[str, tuple[tuple[str, str], ...]] = {
    "湖南": (
        ("长沙市财政局", "预算管理岗"), ("长沙市发改委", "产业规划岗"), ("岳阳市人社局", "综合管理岗"), ("衡阳市教育局", "信息技术岗"),
        ("株洲市中心医院", "信息科岗"), ("湘潭市国资委", "财务审计岗"), ("常德市审计局", "审计岗"), ("益阳市水利局", "工程管理岗"),
    ),
    "江西": (("南昌市科技局", "项目管理岗"), ("赣州市教育局", "教师岗"), ("九江市国资委", "综合岗"), ("景德镇市文旅局", "宣传岗")),
    "广东": (("广州市财政局", "预算岗"), ("深圳市科创局", "技术岗"), ("珠海市人社局", "综合岗"), ("佛山市审计局", "审计岗")),
    "贵州": (("贵阳市财政局", "财务岗"), ("遵义市人社局", "综合岗"), ("六盘水市教育局", "教师岗"), ("安顺市卫健委", "信息岗")),
    "广西": (("南宁市财政局", "预算岗"), ("柳州市教育局", "教师岗"), ("桂林市人社局", "综合岗"), ("北海市文旅局", "宣传岗")),
}


def build_demo_mart_db() -> sqlite3.Connection:
    """sqlite 内存 demo 库：8 条基础 + 24 条扩展 = 32 条在报岗位；mart_jobs_daily 30 天。"""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.executescript(DEMO_SCHEMA)
    now = datetime.now(UTC)
    last_seen = now.isoformat(timespec="seconds")
    rows: list[tuple] = []
    idx = 0
    for r in _BASE_ROWS:
        row_id, source, url, region, unit, name, hc, deg, fr, unlim, cs, match, pub, dl, dleft, review = r
        first_seen = (now - timedelta(days=(40 if idx % 5 else 2))).isoformat(timespec="seconds")
        rows.append((row_id, source, url, region, unit, name, hc, deg, fr, unlim, cs, match, pub, dl, dleft, review, first_seen, last_seen, DEMO_AS_OF))
        idx += 1
    as_of_day = date.fromisoformat(DEMO_AS_OF)
    for region, units in _EXTRA_UNITS.items():
        for j, (unit, name) in enumerate(units):
            idx += 1
            row_id = f"d{idx:02d}"
            fresh = 1 if j % 3 != 0 else 0
            degree = 1 if j % 4 != 1 else 0
            cs = 1 if j % 2 == 0 else 0
            unlim = 1 if j % 5 == 0 else 0
            match = 1 if (cs or unlim) else 0
            dleft = 3 + (j * 7 + idx) % 45
            deadline = (as_of_day + timedelta(days=dleft)).isoformat()
            pub = (as_of_day - timedelta(days=10 + j)).isoformat()
            first_seen = (now - timedelta(days=(j % 20))).isoformat(timespec="seconds")
            rows.append((
                row_id, "qgsydw" if idx % 3 else "beisen", f"https://ex/d{idx}", region, unit, name,
                1 + (j % 2), degree, fresh, unlim, cs, match, pub, deadline, dleft, 0, first_seen, last_seen, DEMO_AS_OF,
            ))
    conn.executemany(
        "INSERT INTO mart_jobs_active (row_id, source, source_url, region, unit, name, headcount, degree_ok, fresh_ok,"
        " major_unlimited, major_cs, match, publish_date, deadline, days_to_deadline, needs_manual_review,"
        " first_seen, last_seen, data_as_of) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    today = datetime.now(UTC).date()
    daily = []
    for i in range(30):
        d = (today - timedelta(days=29 - i)).isoformat()
        active = 120 + (i % 6) * 4 + i
        daily.append((d, "ALL", "all", 2 + (i % 4), i % 3, active, active // 3 + (i % 5)))
    conn.executemany(
        "INSERT INTO mart_jobs_daily (stat_date, region, source, new_count, expired_count, active_count, match_count)"
        " VALUES (?,?,?,?,?,?,?)",
        daily,
    )
    conn.commit()
    return conn
