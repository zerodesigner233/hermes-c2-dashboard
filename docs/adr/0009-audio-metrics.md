# ADR-0009：音频分析指标口径与报告 schema（DES-05）

- 状态：已采纳（2026-12-20）　负责人：Antigravity（按 D2 分工）　落点：`services/audio_analyzer/`
- 契约文件：`services/audio_analyzer/contracts/report.schema.json`（由 `AudioReport.model_json_schema()` 生成）

## 1. 范围与边界

- 输入：常见音频文件（wav/mp3/flac/ogg/m4a/aac/aiff/opus），通过 ffprobe/ffmpeg 解码。
- 输出：**客观指标** JSON + Markdown；**不输出**主观调音/母带建议；`true_peak` 是 ffmpeg loudnorm 的估算值（`true_peak_is_approx=true`），不是认证级仪表。
- 可复现：同输入两次运行，`stable_hash` 必须相同（去掉 `analyzed_at` 后对规范化 JSON 取 sha256）；`input.path` 只记文件名，不记绝对路径。

## 2. 指标定义（字段名写死，实现与测试共用）

| 字段 | 来源 | 定义 / 近似说明 |
|---|---|---|
| `input.sha256` | `hashlib` | 文件内容 sha256，复现锚点 |
| `input.format_name/codec/sample_rate/channels/duration_s/bit_rate` | `ffprobe -show_format -show_streams` | 取第一条 audio 流 |
| `metrics.integrated_lufs` | `ffmpeg -af loudnorm=print_format=json` 的 `input_i` | EBU R128 积分响度（LUFS）。纯静音/过短输入为 `-inf` → 记 `null` 并写 warning |
| `metrics.true_peak_dbfs` | loudnorm `input_tp` | 过采样真峰估算（近似值），`-inf` → `null` |
| `metrics.sample_peak_dbfs` | `ffmpeg -af volumedetect` 的 `max_volume` | 样本峰值（dBFS） |
| `metrics.rms_dbfs` | volumedetect 的 `mean_volume` | 全片 RMS（dBFS） |
| `metrics.clipped` | 派生 | `sample_peak_dbfs >= -0.1 dBFS` |
| `metrics.silence_ratio` | `silencedetect=noise=-50dB:d=0.5` 输出按段累加 / 时长 | 0–1；阈值与最短时长写进报告字段 `silence_threshold_db` / `silence_min_duration_s` |
| `metrics.band.low/mid/high_rms_dbfs` | 分别 `lowpass=f=250`、`highpass=250,lowpass=4000`、`highpass=4000` 后再 `volumedetect mean_volume` | 三段 RMS 近似，二阶滤波非砖墙，**仅作相对比较**；边界写死 `band_edges_hz=(250, 4000)` |

选型说明：`loudnorm=print_format=json` 一次给齐 LUFS + 真峰（JSON 稳定可解析），比 `ebur128` 文本表更不易解析错；`volumedetect` 输出两行文本最稳；三频段用三次 `volumedetect`（与 `astats` 相比字段少但确定性强）。

## 3. 报告 schema（v1.0）

顶层：`schema_version` / `analyzed_at`(ISO UTC) / `input` / `metrics` / `tool_versions{ffmpeg,ffprobe,analyzer}` / `warnings[]`。
完整 JSON Schema 见 `contracts/report.schema.json`；Pydantic 模型见 `hermes_audio_analyzer/schema.py`（唯一真源，契约由它生成）。

`stable_dict()` / `stable_hash()`：排除 `analyzed_at`，用于「同输入结果可复现」验收。

## 4. 阈值对比（compare）

- 阈值格式：`{"<metric>": {"min": x, "max": y}}`（可只写一端），metric 取 `numeric_metrics()` 的扁平键：`integrated_lufs / true_peak_dbfs / sample_peak_dbfs / rms_dbfs / silence_ratio / band.low_rms_dbfs / band.mid_rms_dbfs / band.high_rms_dbfs / duration_s`。
- 默认阈值（未给 `--thresholds` 时）：见 `compare.py: DEFAULT_THRESHOLDS`。
- 判定：对 **current** 的每个指标检查 min/max；越界 → `BREACH`；当前无值 → `NO_VALUE`（不算越界）；`|current - baseline| > delta_tolerance` → 记入 `changed`。
- 结论：存在任意 BREACH → CLI 退出码 **4**。

## 5. CLI 契约

| 命令 | 行为 | 退出码 |
|---|---|---|
| `analyze <file> [--out DIR] [--stdout]` | 写 `<stem>.report.json` + `<stem>.report.md`；`--stdout` 只打 JSON | 0 / 2 文件不存在 / 3 分析失败 |
| `compare --baseline B --current C [--thresholds T] [--delta-tolerance X] [--out DIR]` | 打 Markdown，可选写 `compare.json/md` | 0 通过 / 4 有 BREACH / 2 输入错误 |
| `batch <dir> [--out DIR]` | 目录下音频逐个分析，失败隔离写 `batch_summary.json/md` | 0 全成功 / 5 有失败 / 2 目录不存在 |

工具定位顺序：`HERMES_FFMPEG`/`HERMES_FFPROBE` 环境变量 → `HERMES_FFMPEG_DIR`（默认 `D:/Hermes/tools/ffmpeg/bin`，D 盘副本）→ PATH。
原因：Windows 上 Hermes 自带的 ffmpeg 在 `Program Files\WindowsApps` 包目录里，原生 Python subprocess 调用会 `WinError 5 拒绝访问`（MSYS bash 能跑、Python 不能），必须在 D 盘放副本。

## 6. 验收对照（AU-04 / TST-04）

- 10 样本 schema 100%：`regression/run_regression.py`（10/10 PASS，实测最大单文件 1.4s < 10s）。
- 同输入可复现：`stable_hash` 两次一致（`tests/test_audio_analyzer.py::DeterminismAndReportTest`）。
- 阈值对比能标超阈值项：`CompareTest::test_threshold_breach` + CLI 退出码 4。
- 批处理不崩：`batch` 失败隔离测试 + `--stress 100` 压力测试（见 `docs/qa/d2-audio-regression.md`）。
