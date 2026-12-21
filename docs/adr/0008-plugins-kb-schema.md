# ADR-0008：插件知识库 schema 与质量门禁设计（DES-04）

- 状态：已采纳（2026-12-20）　负责人：OpenCode　schema_version：**v1**
- 契约文件：`services/plugins_kb/contracts/plugin.schema.json`（JSON Schema 2020-12；`$defs`: Plugin / Chain / Step / QuarantineRecord；枚举集中在 `x-hermes-enums`）
- 校验脚本：`services/plugins_kb/contracts/validate_schema.py`
- 下游：`AU-07`（Pydantic 模型 + 清洗 + 构建）、`AU-06`（官网复核批次写入 verified 批次）。本任务只出设计，不改实现代码。

## 1. Plugin 字段表（`$defs.Plugin`）

| 字段 | 类型 | 必填 | 枚举/格式 | 说明 / 来源列 |
|---|---|---|---|---|
| plugin_id | str | ✅ | `^[a-z0-9]+(-[a-z0-9]+)*$` | **稳定 ID** = `slug(vendor)-slug(name)`；重名补 `-2/-3`；生成后永不改（改名走 `status=renamed` + 新 plugin_id） |
| name | str ≤120 | ✅ | — | 插件名称 |
| vendor | str ≤80 | ✅ | — | 厂商 |
| product_line | str/null ≤80 | | — | 细分特性/产品线（可空） |
| top_category | enum | ✅ | effect / instrument / effect_midi_utility / other | 顶层分类（效果器→effect；音源→instrument；效果器(MIDI辅助)→effect_midi_utility） |
| category | enum | ✅ | eq / comp / reverb / delay / modulation / saturation / pitch / filter / multi_fx / synth / sampler / utility / meter / midi / other | 体系二_声学功能类别经映射表归一 |
| tags | str[] ≤8 项, 每项≤24 | | — | 具体功能(原三级) 去星级前缀 ★ |
| platforms | enum[] 唯一 | | win / mac / linux | 可空数组 |
| formats | enum[] 唯一 | | VST2 / VST3 / AU / AAX / CLAP | 可空数组 |
| license_status | enum | ✅ | free / trial / commercial / subscription / bundle / discontinued / unknown | 非 unknown 比例目标 ≥90%（Top200） |
| official_url | uri/null | ⚠️ 与 source_url 至少一个 | `^https?://` | 官网产品页 |
| source_url | uri/null | ⚠️ 同上 | `^https?://` | 证据来源页 |
| source_type | enum | ✅ | manual / official / vendor / community | 证据类型 |
| evidence_note | str/null ≤200 | | — | 官方原文**短摘录**（≤200 字，不整篇复制）或核对说明 |
| price_note | str/null ≤80 | | — | 文本/区间/“见官网”；**不声称实时价格** |
| price_checked_at | date/null | | ISO date | 价格核对日 |
| status | enum | ✅ | active / discontinued / renamed / unknown | “已更新→active；已清退/已删除→discontinued；其余→unknown” |
| last_verified_at | date/null | | ISO date | 最近复核日（verified 必填） |
| review_state | enum | ✅ | pending / verified / stale / quarantined | 复核状态机见 §5 |
| quality_flags | enum[] 唯一 | ✅（可空数组） | missing_url / ambiguous_vendor / duplicate_name / needs_review / stale / missing_license | 质量标记 |
| dataset_version | str | ✅ | `^\d{4}\.\d{2}\.\d+$`（如 `2026.12.1`） | 构建写入 |
| legacy_ref / legacy_db_id | str/null | | — | 原 CSV 的 序号（含 `*`）与 db_id，仅追溯用，不进 plugin_id |

## 2. Chain 字段表（`$defs.Chain` + `$defs.Step`）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| chain_id | str `^chain-[a-z0-9-]+$` | ✅ | 稳定 id |
| name | str ≤80 | ✅ | 效果链名 |
| use_case | enum | ✅ | vocal / drums / bass / guitar / keys / master / mixbus / fx / other |
| steps | Step[] 1–12 | ✅ | `{order:int≥1, plugin_category:str≤40, plugin_ref:str|null, parameter_note:str|null≤160}` |
| plugin_refs | str[]（可含 null） | ✅ | 与 steps 对位；`null` 表示未匹配到 plugin_id（`quality_flags` 加 `needs_review`） |
| source_url | uri/null | | 来源页 |
| source_type | enum | ✅ | 同上 |
| notes | str/null ≤400 | | |
| last_verified_at | date/null | ✅ | |

## 3. 去重键与 normalize

- `normalize(s)`：NFKC → 小写 → 去掉所有非 `[0-9a-z\u4e00-\u9fff]` 字符（空格/标点/全角符号全去）。
- `dedupe_key = sha1(f"{normalize(name)}|{normalize(vendor)}|{','.join(sorted(formats))}")` 取前 16 位 hex。
  - `formats` 为空 → 用空串；同一插件不同格式（VST2/VST3）算同一实体（formats 合并取并集）。
  - **冲突判定**：dedupe_key 相同但 name/vendor 原文不同（如大小写/标点差异）→ 合并保留字段更全的一条；若 category 枚举不同或 vendor 不同 → 进 quarantine `duplicate_conflict`。
- 现状提示：源 CSV 664 条里存在同名多条（`Waves StudioVerse Audio Effects` 3 条、`Waves TrueVerb` 3 条、`GTR Solo` 2 条）——**先按 dedupe_key 合并**，合并不了的进 quarantine。

## 4. quarantine 原因码（`$defs.QuarantineRecord`，每条必须有示例）

| reason | 触发 | 示例坏数据（raw 片段） |
|---|---|---|
| missing_required_field | 缺 name/vendor/category/license_status/source_type/status 任一 | `{"插件名称": "", "厂商": "Acme", "顶层分类": "效果器", ...}` |
| invalid_url | official_url/source_url 非 `http(s)://` 或不合法 | `{"official_url": "acme-audio dot com/reverb"}` |
| enum_out_of_range | 枚举字段不在清单（如 顶层分类=`插件`） | `{"顶层分类": "插件", "体系二_声学功能类别": "未知类别"}` |
| duplicate_conflict | dedupe_key 相同且 vendor/category 冲突 | 两条 `2B Clipped 3`：vendor 一为 `2B Played Music` 一为 `2B Played`，category 一个 saturation 一个 other |
| ambiguous_vendor | vendor 为空/“未知/见备注”或一厂商多名（别名） | `{"厂商": "未知（见备注）"}` |
| name_vendor_mismatch | 备注/官网定位里出现与 vendor 不一致的域名且无法确认 | `{"厂商": "Waves", "官网定位": "official site: fabfilter.com"}` |
| evidence_too_long | evidence_note 去空白后 > 200 字 | 把整段官网描述粘进 官网定位（>200 字） |
| no_usable_url_top200 | Top200 范围内 official_url 与 source_url 都为空 | `{"序号": "*12", "官网定位": "", "备注": ""}` |

> QuarantineRecord = `{reason, source_row(原 CSV 含表头行号), raw{列名→值}, detail≤200, detected_at}`；quarantine 记录**带原因**，不静默丢数据。

## 5. 复核状态机（`review_state`）

```
pending ──复核通过(官网核对+URL有效)──► verified
verified ──超过 180 天未复核 或 URL 404 或 vendor/category 变────► stale
stale ──重新复核通过──► verified
任意 ──校验失败(§4 原因码)──► quarantined（不进入主表）
verified/pending ──缺失 Top200 必填完整度字段──► 保持原状态 + quality_flags 标记
```
- `verified` 必须：`last_verified_at` 非空、有 evidence_note、official_url 或 source_url 有效；`verified → stale` 阈值 = 180 天（`today - last_verified_at > 180`）。
- 免费模型（freebuff browser-use）可做公开页面核对，但只写 `evidence_note`（短摘录）+ `last_verified_at`，不得写付费/账户数据。

## 6. Top200 完整率与质量门禁

- **Top200 定义**：按 CSV 原序（`序号` 递增）取效果器前 200 条（去重合并后计数；不足 200 时记录实际条数）。
- **完整率**：计入的 8 个字段 = `name, vendor, category, license_status, official_url|source_url（任一非空）, source_type, status, last_verified_at`；
  `完整率 = 200 条中这 8 项都非空的条数 / 200`，目标 **≥ 95%**。
- `license_status != unknown` 比例目标 **≥ 90%**；抽检 20 条官方链接有效率 ≥ 95%；去重后重复 = 0；schema 校验 100% 通过（失败进 quarantine）。
- 质量报告输出（AU-07）：`字段完整率 / 重复数 / unknown license 数 / 缺 URL 数 / quarantine 分布（按 reason）`。

## 7. dataset_version 与 manifest

- `dataset_version` = `YYYY.MM.N`（构建日 + 当日序号，如 `2026.12.1`）；写入每条 Plugin。
- `manifest.json`（`x-hermes-manifest`）：`{dataset_version, generated_at, schema_version:"v1", counts:{plugins_total, top200, verified, stale, pending, quarantined}, input_hashes:{文件名→sha256}, outputs:{输出文件名→sha256}}`。
- **确定性**：同输入两次构建 `outputs` 的 sha256 必须完全相同（比较时排除 `generated_at`）；输出按 `plugin_id` 排序、键序固定。
- 变更日志（AU-07 可选加分）：`changelog/{dataset_version}.json` 记录字段级新增/修改/删除摘要。

## 8. 源 CSV 字段映射（现状：664 条数据行，14 列）

| CSV 列 | 去向 |
|---|---|
| 序号（`*1`、`**2`…） | `legacy_ref`（`*` = 星级，不入 id） |
| 插件名称 | `name` |
| 厂商 | `vendor` |
| 顶层分类（效果器 499 / 音源 164 / 效果器(MIDI辅助) 1） | `top_category` |
| 体系二_声学功能类别（39 种） | `category`（映射表，未命中→other） |
| 细分特性(原二级) | `product_line` |
| 具体功能(原三级)（带 ★ 星级前缀） | `tags`（去 ★） |
| 官网定位 | `evidence_note`（截 ≤200 字）+ 可选 official_url |
| 备注（含“官网 xxx.com；判定：…”） | `evidence_note` 补充 / `official_url` 解析来源 |
| 状态（已更新 484 / 已清退 75 / 已删除 68 / 其余 12 种） | `status` |
| db_id | `legacy_db_id` |
| 体系一_工作流应用、评价与使用建议、当前friendly_name | 暂不进 schema（`friendly_name` 属于 Cakewalk 菜单命名，不是知识库字段） |

## 9. 验收对照

| 验收项 | 证据 |
|---|---|
| AU-07 可照此直接写 Pydantic 模型 | `plugin.schema.json` 的 `$defs.Plugin/Chain/Step/QuarantineRecord` 字段名/类型/枚举/必填一一对应（`validate_schema.py` 校验 required ⊂ properties、枚举与 `x-hermes-enums` 一致） |
| 枚举与 B2 计划一致 | category / license_status / status / source_type / platforms / formats 六组与 B2 计划原文同值域，缺的（如 modulation/pitch/filter/multi_fx）显式扩展并在 §1 列表 |
| 每个 quarantine 原因码配 1 条示例坏数据 | §4 表 8 行各带 raw 示例 |
| 不改实现代码 | 只新增 `contracts/` 与 ADR-0008 |
