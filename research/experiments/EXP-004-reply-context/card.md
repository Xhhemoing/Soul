---
id: EXP-004
title: 自动带上下文后回复是否更可用、更像本人
stage: model
status: planned
dataset: DS-002, DS-005
metrics: acceptable_rate, edit_ratio_median, severe_error_rate, task_seconds_median
decision: 待定
created: 2026-10-25
---

# EXP-004 回复质量随上下文配置变化

## 问题

在试用显示“材料充分但结果错误”或需要确定默认材料时启动；第 4 步的作者反馈记录可直接作为本实验的真实运行。需要比较：只有待回消息、加会话片段、再加人物摘要与相关记忆，回复的可接受率与编辑负担如何变化，决定默认带哪些材料。沿用 S1 的 C0/C1/C2 设计与[战略 §4.3/§4.4](../../../docs/plans/2026-10-23-long-term-strategy.md#44-指标口径) 的字段和分母。

## 假设与预期

- 加人物摘要与相关记忆（C2+）比只有会话片段（C1）可接受率高，严重错误率不升。
- 真实使用 20 次是探索性观察，只用来定方向，不当作显著性结论。

## 设计

- 数据集：DS-002（合成，先验证流程与统计）→ DS-005（作者真实待回消息，需单独授权）。
- 条件：C0 只有待回消息 / C1 + 会话片段 / C2 + 人物摘要 / C2+ + 相关记忆。
- 指标：`acceptable_rate`、`edit_ratio_median`、`severe_error_rate`、`task_seconds_median`；未生成、未评与缺测单独计数。
- 停止条件：连续两次生成失败即停并定位原因（沿用 R4 的失败停止规则）。

## 结论

未运行。

补注（2026-10-27 整理）：D124 取消了 B 组逐条人工评分。DS-003 上的自动回放中，[EXP-007](../EXP-007-real-three-tracks/card.md) 比较的是生成指令（V2/V3），[EXP-008](../EXP-008-context-selection/card.md) 比较的是上下文窗口与检索（C12/C40/C12+R），都没有测本卡的 C2（人物摘要）和 C2+（相关记忆）。本卡指标依赖作者反馈；是改用自动指标，还是标为 abandoned 并指向后续实验，由作者决定。
