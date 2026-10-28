---
id: EXP-002
title: 关键词、向量与混合检索谁能更好地找回回复所需材料
stage: index
status: planned
dataset: DS-002
metrics: recall_at_5, recall_at_10, irrelevant_ratio, latency_ms
decision: 待定
created: 2026-10-25
---

# EXP-002 检索方式对比

## 问题

只在试用（重整计划第 4–5 步）显示“正确材料找不到”是主导失败时启动。目标是让 Soul 自己找到与待回消息相关的历史与记忆。现在产品只有手选候选内的关键词子串匹配；历史实验（[HIST-001](../HIST-001-retrieval-controls/card.md)）在 32 条候选内比较过 BM25/MMR/受限语义排序，但没有全库检索。`soul-index` 已提供内存 BM25 全文查找；需要决定是否加语义候选、怎样融合，以及是否值得引入本地嵌入模型（D121）。

## 假设与预期

- 混合检索（`soul-index` BM25 + 向量，RRF 融合）Recall@10 比纯 BM25 高 ≥ 10 个百分点，才值得引入向量。
- 本地嵌入（候选：bge-m3、Qwen3-Embedding 0.6B）单条查询 ≤ 200 ms（不含首次加载）。

## 设计

- 数据集：DS-002（合成任务集 v2，96 case，已有 gold）；之后扩展为全库干扰（每 case 加 1000 条无关消息）。
- 条件：`soul-index` BM25（中文二元组 + 单字）/ 向量（两个嵌入模型）/ 混合。
- 指标：`recall_at_5`、`recall_at_10`（必要事实被取回的比例）、`irrelevant_ratio`、`latency_ms`。
- 停止条件：每个条件跑一次完整集；嵌入模型无法本地运行即记 `missing` 并跳过，不改用云端。

## 结论

未运行。

补注（2026-10-27 整理）：[EXP-008](../EXP-008-context-selection/card.md) 在 DS-003 上比较了 C12 与 C12 加现有 `soul-index` BM25 top-5，未证明增益（D125）；该实验的裁判固定只看 C12，没有测召回，不能回答本卡的全库召回问题。另：设计一节写“v2，96 case”，与数据集登记不符（v1 为 96 case、v2 为 72 case），启动时先确定用哪一版。
