---
id: HIST-003
title: 先判断必需信息与缺口再选材，哪个模型更可靠、成本如何
stage: model
status: done
dataset: DS-002
metrics: diagnosis_correct, false_sufficient, cost_per_task_usd
decision: 待定
created: 2026-10-22
source: docs/archive/void-20261106/design/2026-10-22-task-model-comparison.md
---

# HIST-003 任务必需信息判断与模型比较（历史补登）

## 问题

“本地筛候选 → 一次受限语义判断必需项与缺口 → 程序校验 → 选支持组”这条流程是否可行，GPT-6 Luna 与 GPT-6.1 Sol 谁更合适。

## 设计

合成任务集（24 family × 4 变体 = 96 case，开发/校准/留出各 32）；原始响应、失败、用量与延迟全部留存，无自动重试。

## 结论

- 流程可行，建议沿用。
- Sol：无错误充分，下一动作全部正确，约 $0.0058/任务。
- Luna：约 $0.0003/任务，作为低成本对照。
- 限制：合成任务，留出差异含标注边界；不足以定生产模型或做自动路由。

**对产品**：阶段 2 的选取层采用“先判断需求与缺口、再选支持组”的结构；模型由 EXP-004 在真实任务上再确认。详见原文。
