---
id: HIST-001
title: 32 条候选内，词面、MMR 与受限语义排序谁覆盖更多必要事实
stage: context
status: done
dataset: DS-008
metrics: facts_covered_top8, facts_covered_top3
decision: 待定
created: 2026-10-21
source: docs/archive/void-20261106/design/2026-10-21-retrieval-controls.md
---

# HIST-001 检索策略对照（历史补登）

## 问题

在同一 32 条候选池内，更强的词面方法、去重分组与多样性（MMR）能否缩小与受限语义排序的差距。

## 设计

6 个合成任务 × 3 种候选条件（duplicate32 / compact14 / distinct32）× 5 种方法，最终取 8 条；必要事实分母 39。

## 结论

| 方法 | 覆盖 / 39 |
| --- | ---: |
| 完整任务 bigram | 22 |
| 加权 BM25 | 30 |
| BM25 + 精确分组 | 33 |
| BM25 + 分组 + MMR | 38 |
| 受限语义排序 | 39 |

BM25 + 分组 + MMR 已接近语义排序。限制：只有 6 个任务，不能支持显著性；只在小候选池内，没有测全库检索。**对产品**：EXP-002 以 BM25（FTS5）+ MMR 作为词面基线。详细过程见原文。
