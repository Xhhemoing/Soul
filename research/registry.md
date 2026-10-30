# 实验总表

由 `node research/tools/registry.mjs` 生成，不要手改。流程与字段见 [README](README.md)。

| 编号 | 问题 | 环节 | 状态 | 数据集 | 运行 | 决定 |
| --- | --- | --- | --- | --- | --- | --- |
| [EXP-001](experiments/EXP-001-qq-connector-completeness/card.md) | QQ 读取链能否完整、可重复地导出本人会话 | connector | running | DS-001, DS-003 | 1 次（最近 2026-10-25 partial，未成功 1） | 待定 |
| [EXP-002](experiments/EXP-002-retrieval-modes/card.md) | 关键词、向量与混合检索谁能更好地找回回复所需材料 | index | planned | DS-002 | — | 待定 |
| [EXP-003](experiments/EXP-003-fact-extraction/card.md) | LLM 从聊天记录抽取人物事实与承诺是否可靠 | process | planned | DS-004 | — | 待定 |
| [EXP-004](experiments/EXP-004-reply-context/card.md) | 自动带上下文后回复是否更可用、更像本人 | model | planned | DS-002, DS-005 | — | 待定 |
| [EXP-005](experiments/EXP-005-identifier-discovery/card.md) | 本机规则能否辅助发现未登记标识并保持可控误报 | process | done | DS-006 | 1 次（最近 2026-10-26 ok） | 待定 |
| [EXP-006](experiments/EXP-006-auto-replay-eval/card.md) | 不靠作者打分，能否用“历史回放 + 盲判”自动衡量“像不像本人” | model | done | DS-007, DS-008 | 5 次（最近 2026-10-30 failed，未成功 2） | 待定（作者授权D0–D4稳定性诊断，M1未验收） |
| [HIST-001](experiments/HIST-001-retrieval-controls/card.md) | 32 条候选内，词面、MMR 与受限语义排序谁覆盖更多必要事实 | context | done | DS-002 | — | 待定 |
| [HIST-002](experiments/HIST-002-evidence-stopping/card.md) | 固定取 K 条与按任务需求停止，哪个取材更合适 | context | done | DS-002 | — | 待定 |
| [HIST-003](experiments/HIST-003-task-model-comparison/card.md) | 先判断必需信息与缺口再选材，哪个模型更可靠、成本如何 | model | done | DS-002 | — | 待定 |
| [HIST-004](experiments/HIST-004-qq-archive-speed/card.md) | QQ 归档身份查询能否提速且不丢行 | connector | done | DS-003 | — | D117 |

合计 10：planned 3，running 1，done 6，abandoned 0。
