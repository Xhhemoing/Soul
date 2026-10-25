---
id: EXP-001
title: QQ 读取链能否完整、可重复地导出本人会话
stage: connector
status: planned
dataset: DS-003
metrics: coverage_ratio, missing_rows, conflict_rows, first_run_seconds, incremental_seconds
decision: 待定
created: 2026-10-25
---

# EXP-001 QQ 读取链完整性与耗时

## 问题

D117 把 QQ 定为正式接入来源，首版用 sidecar 输出 `soul-import-v1` JSONL。需要确认：导出的消息相对 QQ 本机库是否完整（含引用、撤回、图片占位），重复导出是否稳定，首次与增量耗时是否可接受。结果决定 sidecar 是否够用，还是要改写为 Rust 接入器。

## 假设与预期

- 文字消息覆盖率 ≥ 99%；缺失行能被逐条分类（无正文、引用投影、媒体）。
- 同一范围重复导出两次，自然键集合完全一致。
- 增量导出 7 天单个会话 ≤ 10 秒（既有归档全量约 16–18 秒，见 [QQ 读取记录](../../../docs/operations/qq-local-reading.md)）。

## 设计

- 数据集：DS-001（合成 QQ 库，验证转换逻辑）→ DS-003（作者授权的单个会话 7 天，需单独授权）。
- 条件：全量导出 / 增量导出；重复两次。
- 指标：`coverage_ratio`（导出行 / 源库可读行）、`missing_rows`、`conflict_rows`（同键内容不同）、`first_run_seconds`、`incremental_seconds`。
- 停止条件：合成集通过后才申请真实授权；真实运行最多 3 次，任何一次出现密钥写盘或源库写入即停。

## 结论

未运行。
