# AU-06 官网复核批次 A 记录（Top 50 效果器）

- 日期：2026-12-20　负责人：Freebuff CLI（docs 泳道）　输入队列：`services/plugins_kb/verify_queue.json`（由 `data/plugins_top200.json` 原序生成，198 条，取前 50）
- 抓取脚本：`services/plugins_kb/scripts/fetch_verify_batch.py`（httpx + 线程池 8，UA 标注 `hermes-verify/0.1`，瞬时失败自动重试 1 次）
- 产物：`services/plugins_kb/verified_batch_a.json`（50 条）、`services/plugins_kb/quarantine_a.json`（5 条）

## 结果

| 指标 | 值 |
|---|---|
| total | 50 |
| **verified** | **45（90%，门槛 ≥40 / 80%）** |
| quarantined | 5 |

verified 判定（三条同时满足）：HTTP 2xx 且拿到 `final_url`；页面 `<title>` 或 meta description 有可摘录文本；
页面 HTML 同时含厂商词（≥4 字母 token）与产品名 token（仅厂商命中视为 `content_mismatch`，不放行）。
`evidence_note` = meta description（缺失时取 `<title>`）的**≤30 字**短摘录；不保存整页文本；不写任何价格。

## 失败条目（quarantine_a.json，原因明确）

| # | 插件 | 官网 | reason | detail |
|---|---|---|---|---|
| 14 | Blxck Magic | angelicvibes.com | blocked_403 | HTTP 403（可能需要登录/反爬） |
| 16 | Amorph_FX | artistsindsp.com | http_520 | HTTP 520（源站/CF 错误，重试仍 520） |
| 36 | Bark of Dog 3 | bozdigitallabs.com | blocked_403 | HTTP 403（可能需要登录/反爬） |
| 37 | DynaBunny | caelumaudio.com | content_mismatch | 首页未出现产品名 token（vendor_match=True, name_match=False） |
| 38 | Flux Mini 2 | caelumaudio.com | content_mismatch | 同上（产品页为站内二级页，首页无产品名） |

## 独立抽查 10 条（重新抓取官网，与 evidence_note 对原文）→ 10/10 一致

| 队列 | 插件 | 官网 | evidence_note（≤30 字） | 复抓状态 |
|---|---|---|---|---|
| 1 | Auralume Saturator Lite | 194dbaudio.com | Professional audio product for | 200 · in_page ✓ vendor ✓ |
| 6 | Limit | acondigital.com | Acon Digital offer professiona | 200 · ✓ ✓ |
| 11 | AIR Tape Double Track | airmusictech.com | AIR provides legendary virtual | 200 · ✓ ✓ |
| 18 | AtlasDSP DI Ken | atlasdsp.hu | We offer a range of remote pro | 200 · ✓ ✓ |
| 23 | BreadSlicer | audioblast.me | Audio Blast team develop music | 200 · ✓ ✓ |
| 27 | MoonEcho | audiothing.net | We offer a wide range of audio | 200 · ✓ ✓ |
| 32 | Bertom_EQCurveAnalyzer2 | bertomaudio.com | VST3, AU and AAX audio plug-in | 200 · ✓ ✓ |
| 40 | Canvas Audio - Double Dare | canvasaudio.net | Explore expressive audio plugi | 200 · ✓ ✓ |
| 45 | Cr8ive Audio - The Util | audioloom.com | Audioloom is the marketplace f | 200 · ✓ ✓ |
| 50 | Cymatics Deja Vu | cymatics.fm | The #1 site for Samplepacks, P | 200 · ✓ ✓ |

抽查方式：scratch 脚本 `spot_check_batch_a.py` 重新 `httpx.get` 每个 URL（3 次重试），断言 `evidence_note[:20]` 出现在页面/标题、
厂商 token 在页面里 → 10/10 PASS（首次跑有 2 条 TLS 瞬时 EOF，重试后 200）。

## 局限（如实写）

- 本批次用 httpx 直接抓官网首页，不是 browser-use 自动浏览；JS 渲染站可能只拿到静态 meta（本轮 45 条均成功拿到 title/desc）。
- 2 条 content_mismatch 是 Cael Audio 的两个产品：首页不含产品名 token（产品在站内子页）→ 保守进 quarantine，不冒充 verified。
- `license_hint` 只按首页 title/meta 的 free/trial 措辞给出提示（不覆盖全部，不写价格）；接入 AU-07 清洗时仅作参考字段。
- 未做 `verify_queue.json` 之外的复查；未改 `data/` 构建产物（这批证据留给后续 AU-07 增补 `verified_batch_a` 输入时使用）。
