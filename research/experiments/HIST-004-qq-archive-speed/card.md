---
id: HIST-004
title: QQ 归档身份查询能否提速且不丢行
stage: connector
status: done
dataset: DS-003
metrics: archive_seconds, missing_rows, conflict_rows
decision: D117
created: 2026-10-24
source: docs/reviews/2026-10-24-qq-archive-fast.md
---

# HIST-004 QQ 归档读取提速（历史补登）

## 问题

QQ 旧归档的完整身份查询太慢（原 SQL 约 22–24 秒），能否在不丢行的前提下提速。

## 设计

按 rowid 中位数拆两路并行，保留完整 group/time/NULL 条件；与原 SQL 对照两次。

## 结论

- 优化后 15.8 / 17.9 秒，原 SQL 21.9 / 24.3 秒。
- 两次完整身份映射均 1408 条，缺失、多取、冲突均为 0。
- 首次 refresh 仍需 24.5 / 26.3 秒。
- 这 1408 条在原归档中的正文仍为 NULL（只取回身份元数据），3 份引用投影保留，未解决。

**对产品**：读取链可用但首次耗时偏长；增量与完整性由 EXP-001 继续验证。详见原文。
