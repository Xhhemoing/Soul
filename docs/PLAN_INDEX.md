# 计划索引

只做导航。当前进展看 [STATUS](STATUS.md)；协作规则看 [AGENTS](../AGENTS.md)。2026-10-25 重整前的完整索引（全部历史设计、实验与评审入口）见[归档](archive/PLAN_INDEX_20261025_before_reset.md)；重整前的 STATUS 见[归档](archive/STATUS_20261025_before_reset.md)。

## 先读

| 要确认什么 | 文件 |
| --- | --- |
| 产品定位与边界 | [PRODUCT_LOCK](PRODUCT_LOCK.md)（开头“当前定位”一节） |
| 阶段框架（第 0–6 步）与阶段验收 | [项目重整计划](plans/2026-10-25-project-reset-plan.md) |
| 当前执行顺序、作者待办、任务队列 | [长时间开发计划](plans/2026-10-28-long-run-development-plan.md)（D127；取代三线计划“当前执行顺序”一节） |
| 下一阶段做什么（建议稿，待作者确认） | [下一阶段开发建议](plans/2026-11-06-next-stage-recommendations.md)；确认前队列仍以长计划为准 |
| 本人声音与回复效果的当前切片 | [本人声音计划](plans/2026-10-30-owner-voice-plan.md)：M1 裁判校准 D0–D4（取代长计划 M1-6，D131）与之后的本人声音工作；先后仍以长计划为准 |
| 评测设计与指标门槛 | [三线自动评测计划](plans/2026-10-27-auto-replay-eval-plan.md)（曾取代重整计划 §19 的 B 组逐条评分排期）；D124 授权以 DECISIONS 的统一版为准（D131） |
| 架构、模块与工作线所有权 | [ARCHITECTURE](ARCHITECTURE.md) |
| 已拍板的决定 | [DECISIONS](DECISIONS.md) 与 [ADR](decisions/ADR-001-repository-governance.md)，按实际条目查阅 |
| 安全、加密、遗忘 | [SECURITY](SECURITY.md) |
| 算法与常量 | [algorithms/DECISION](algorithms/DECISION.md) |
| 研究与实验 | [research/](../research/README.md)、[实验总表](../research/registry.md)、[跨实验证据复核](../research/analyses/2026-10-27-reply-eval-evidence-review.md) |

## 按主题

| 主题 | 入口 |
| --- | --- |
| 长时间开发（当前工作线） | [计划](plans/2026-10-28-long-run-development-plan.md)：[作者待办](plans/2026-10-28-long-run-development-plan.md#4-作者待办)、[任务队列](plans/2026-10-28-long-run-development-plan.md#5-任务队列) |
| 无人值守执行与交互恢复 | [autodev](operations/autodev.md)（D128）、[handoff](../handoff.md)（恢复快照，当前状态看 STATUS） |
| 感知与建模架构（D129：采纳方向，暂不实施） | [v0.5 修订稿](design/2026-11-04-perception-modeling-v0.5.md)，替代作者附件 v0.4；开工前先定其第 9 节 A2、A3 |
| 三线自动回放评测 | [计划](plans/2026-10-27-auto-replay-eval-plan.md)、EXP-006–010（见[实验总表](../research/registry.md)）、[评测 harness](../scripts/soul-eval/README.md) |
| QQ 本机读取（接入线） | [方法与已知问题](operations/qq-local-reading.md)、[脚本](../scripts/qq-readonly/README.md) |
| S1 回复（阶段 3 前置材料） | [R0–R7 计划与回执](plans/2026-10-24-s1-reply-development.md)、[S1 API 计划](plans/2026-10-25-s1-api-implementation.md)、[反馈工具](../scripts/s1-feedback/README.md) |
| 本地 API / runtime | [architecture/local-api.md](architecture/local-api.md)、[ADR-002](decisions/ADR-002-local-api-runtime.md) |
| 长期路线与评价口径 | [长期战略](plans/2026-10-23-long-term-strategy.md)（§4.3/§4.4 反馈字段与指标分母仍沿用）；ROADMAP 已按 D130 作废 |
| 日常命令、失败处理、CI | [协作与检查](operations/repository-workflow.md)、[CI](operations/ci.md)、[脚本索引](../scripts/README.md) |
| 发布前正式门禁（D119） | 验收条件已随 ACCEPTANCE 按 D130 作废，发布前须先重新制定，写定前不得宣称通过发布验收；[gates/README](gates/README.md) 只说明旧门禁怎样运行 |
| 已作废的旧文档（D130） | [作废归档索引](archive/void-20261106/README.md)：2026-10-22 及以前的 ROADMAP、ACCEPTANCE、GOAL1/GOAL2、Wave 1、设计、评审、门禁记录与 history，只作历史证据 |

## 目录归属

| 路径 | 放什么 |
| --- | --- |
| `crates/` | 根 Rust workspace |
| `apps/desktop/` | React UI 与独立的 `src-tauri` workspace |
| `handoff.md` | 跨会话恢复快照与本地分支整理；当前状态仍由 STATUS 维护 |
| `research/` | 实验卡、运行记录、数据集登记、跨实验复核（`analyses/`）与总表工具（`tools/`） |
| `fixtures/` | 合成测试材料 |
| `scripts/` | 工具脚本与本机测试，见[索引](../scripts/README.md)；评测 harness 在 `scripts/soul-eval/` |
| `docs/plans/` | 每阶段一份计划，任务回执（≤3 行，D123）追加在计划末尾 |
| `docs/decisions/` | 需要展开理由的 ADR；DECISIONS 为编号索引 |
| `docs/archive/` | 归档，保留原日期、失败与未完成项；`void-20261106/` 是 D130 作废的旧文档（含原 `docs/history/`） |
| `docs/design/`、`docs/reviews/` | 2026-10-23 以后的方案与评审；新研究写入 `research/`，新评审结论写回任务回执 |
