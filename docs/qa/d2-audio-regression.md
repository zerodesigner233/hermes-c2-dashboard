# D2 audio_analyzer 独立回归报告（TST-04 → Freebuff）

- 日期：2026-12-20
- 命令：`cd services/audio_analyzer && D:/python/python.exe regression/run_regression.py --out regression/out --stress 100`
- 样本：10 个（ffmpeg 现场合成，脚本见 `services/audio_analyzer/regression/run_regression.py`）
- 结论：**10/10 PASS，schema 往返校验 100%，批处理压测 100/100 PASS**
- 单文件耗时：最大 **1.339s**（上限 10s）
- 批处理压测（--stress 100）：100 文件，退出码 0，ok=100，failed=0，总耗时 **97.72s**（均摊 0.977s/文件）
- 说明：只写 `regression/` 与 `docs/qa/`，未修改业务实现；样本与报告产物在 `regression/out/`（已 gitignore，可重跑生成）。

## 10 样本回归结果

| 样本 | 结果 | 耗时(s) | LUFS | 真峰 | 样本峰 | 削波 | 静音占比 | 备注 |
|---|---|---|---|---|---|---|---|---|
| 01_sine_440_-6dB | PASS | 1.339 | -27.75 | -24.06 | -24.1 | False | 0.0 | — |
| 02_sine_440_clipped | PASS | 1.073 | -0.35 | 0.6 | 0.0 | True | 0.0 | — |
| 03_tone_then_silence | PASS | 1.259 | -28.46 | -24.06 | -24.1 | False | 0.5 | — |
| 04_pure_silence | PASS | 1.117 | None | None | -91.0 | False | 1.0 | — |
| 05_quiet_sine_-40dB | PASS | 1.048 | -61.75 | -58.0 | -58.1 | False | 1.0 | — |
| 06_stereo_sine | PASS | 1.243 | -21.75 | -21.07 | -21.1 | False | 0.0 | — |
| 07_48k_sine | PASS | 1.213 | -21.75 | -18.06 | -18.1 | False | 0.0 | — |
| 08_short_200ms | PASS | 0.929 | None | -18.06 | -18.1 | False | 0.0 | — |
| 09_lowfreq_60hz | PASS | 1.032 | -24.66 | -18.06 | -18.1 | False | 0.0 | — |
| 10_mp3_encoded | PASS | 0.975 | -22.25 | -18.45 | -18.5 | False | 0.0 | — |

## 批处理压力测试（--stress 100）

- 退出码 0，成功 100，失败 0，总耗时 97.72s（单文件 0.977s）
- 结论：PASS（失败隔离另由单测 `CliTest::test_batch_failure_isolated` 覆盖：混入坏文件时退出码 5、好文件照常出报告）

## 阈值告警路径（单测覆盖）

- `CompareTest::test_threshold_breach`：`true_peak_dbfs max=-30` 判 `BREACH` 且 `ok=False`
- `CliTest::test_compare_exit_codes_and_output`：严格阈值退出码 **4**、宽松阈值 0，并写 `compare.json/md`
- `CompareTest::test_change_between_samples_detected`：样本变化被记入 `changed`（delta 计算正确）

## 备注（读报告时要注意的两个真实行为）

- `05_quiet_sine_-40dB` 的 `silence_ratio=1.0`：源信号约 -58 dB，低于 silencedetect 的 -50 dB 阈值，整段被判静音——符合口径，不是 bug。
- `08_short_200ms` / `04_pure_silence` 的 `integrated_lufs=None`：loudnorm 对过短或全静音输入给 `-inf`，按 DES-05 契约记 null 并写 warning（不是 0）。
