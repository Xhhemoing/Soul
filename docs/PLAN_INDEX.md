# 计划索引

只做导航。当前进展看 [STATUS](STATUS.md)；协作规则看 [AGENTS](../AGENTS.md)。2026-10-25 重整前的完整索引（全部历史设计、实验与评审入口）见[归档](archive/PLAN_INDEX_20261025_before_reset.md)。

## 先读

| 要确认什么 | 文件 |
| --- | --- |
| 产品定位与边界 | [PRODUCT_LOCK](PRODUCT_LOCK.md)（开头“当前定位”一节） |
| 当前排期与阶段验收 | [项目重整计划](plans/2026-10-25-project-reset-plan.md) |
| 架构、模块与工作线所有权 | [ARCHITECTURE](ARCHITECTURE.md) |
| 已拍板的决定 | [DECISIONS](DECISIONS.md)（最新为 D116–D122） |
| 安全、加密、遗忘 | [SECURITY](SECURITY.md) |
| 算法与常量 | [algorithms/DECISION](algorithms/DECISION.md) |
| 研究与实验 | [research/](../research/README.md) |

## 按主题

| 主题 | 入口 |
| --- | --- |
| QQ 本机读取（接入线） | [方法与已知问题](operations/qq-local-reading.md)、[脚本](../scripts/qq-readonly/README.md) |
| S1 回复（阶段 3 前置材料） | [R0–R7 计划与回执](plans/2026-10-24-s1-reply-development.md)、[S1 API 计划](plans/2026-10-25-s1-api-implementation.md)、[反馈工具](../scripts/s1-feedback/README.md) |
| 本地 API / runtime | [architecture/local-api.md](architecture/local-api.md)、[ADR-002](decisions/ADR-002-local-api-runtime.md) |
| 长期路线与评价口径 | [ROADMAP](ROADMAP.md)、[长期战略](plans/2026-10-23-long-term-strategy.md)（§4.3/§4.4 反馈字段与指标分母仍沿用） |
| 日常命令、失败处理、CI | [协作与检查](operations/repository-workflow.md)、[CI](operations/ci.md) |
| 发布前正式门禁（D119） | [ACCEPTANCE](ACCEPTANCE.md)、[gates/README](gates/README.md)、[作者手动清单](../scripts/author-manual-checklist.md) |
| 历史设计与评审 | `docs/design/`、`docs/reviews/` 原地保留；按日期查找或经归档索引进入 |

## 目录归属

| 路径 | 放什么 |
| --- | --- |
| `crates/` | 根 Rust workspace |
| `apps/desktop/` | React UI 与独立的 `src-tauri` workspace |
| `research/` | 实验卡、运行记录、数据集登记与评测运行器 |
| `fixtures/`、`scripts/` | 合成测试材料、工具脚本 |
| `docs/plans/` | 每阶段一份计划，任务回执（≤5 行）追加在计划末尾 |
| `docs/decisions/` | 需要展开理由的 ADR；DECISIONS 为编号索引 |
| `docs/archive/`、`docs/history/` | 归档；保留原日期、失败与未完成项 |
| `docs/design/`、`docs/reviews/` | 历史方案与评审；新研究写入 `research/`，新评审结论写回任务回执 |
