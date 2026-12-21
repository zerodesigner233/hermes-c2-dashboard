# ADR-0004：音频线组织方式（单 Rust workspace + D1 隔离 + hermes-midi 公共 crate）

- 状态：已采纳（2026-12-20）

## 背景

- 已有两个 Rust 项目：`chordglide-mvp`（VST，nice-plug + egui 0.37，cg-core 715 行 / cg-plugin 364 行）与
  `sonar-slide-note`（SONAR 滑音 MIDI 工具，egui 0.29，4 个 crate + 集成测试约 4600 行）。
- D1 是给第三方 GPLv3 项目 DeepGliss 提 PR，交付物必须是 fork 仓库 + PR + 基准。
- D2 是 Python CLI，定位是给 D1 做渲染回归。

## 决策

1. 两个 Rust 项目并入 `audio/rust` 单一 cargo workspace（target-dir 统一 `D:/Hermes/tmp/hermes-rust-target`），
   已验证 `cargo test --offline -p slide-core -p slide-midi -p cg-core -p slide-integration-tests` = 36 passed。
   `eframe 0.29` 与 `egui 0.37` 并存由 cargo 多版本机制处理（GUI crate 本次不参与测试构建）。
2. AU-02 抽公共 crate `crates/hermes-midi`（SMF 读写、Pitch Bend 0–16383/8192、S 曲线、音符配对），
   `slide-midi` / `cg-core` 改引用它；禁止复制粘贴实现。
3. D1 代码留在独立 fork 仓库；本仓库 `contrib/deepgliss/` 只放 `repro/ FIX_NOTES PERF_BASELINE host-matrix research.md`。
4. D2 以 `services/audio_analyzer` 存在，只出客观指标（LUFS/峰值/频段/静音），不输出调音建议。

## 后果

- 正面：共享 MIDI 逻辑一处维护；许可隔离清楚；D1 与 D2 互相引用形成“插件 + 测试工具链”组合证据。
- 负面：workspace 首次全量编译较慢（GUI crate 未在离线测试中构建）；抽 crate 时需保持 slide-midi/cg-core 原公开 API 或显式说明破坏面。
