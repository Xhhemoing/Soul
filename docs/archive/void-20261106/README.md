# 已作废文档（2026-11-06，D130）

作者 2026-11-06 指示“半个月之前的文档全部作废”。本目录收存 2026-10-22（含）及以前的文档：`docs/<路径>` 移到本目录下同一 `<路径>`，文内链接已改到新位置。这些文档不再作为计划、设计、验收、门禁或授权的依据，只作历史证据，规则见 [D130](../../DECISIONS.md#2026-11-06-旧文档作废与并存冲突统一)。

现行入口：[STATUS](../../STATUS.md)、[PLAN_INDEX](../../PLAN_INDEX.md)、[长时间开发计划](../../plans/2026-10-28-long-run-development-plan.md)。

## 移入本目录（111 个文件）

| 原位置 | 内容 | 数量 |
| --- | --- | --- |
| `docs/` 根 | ACCEPTANCE、GOAL1_PLAN、GOAL2_PLAN、ROADMAP、SOUL_WAVE1_IMPLEMENTATION_PLAN_2026-09-27，以及 architecture / framework-design / project-overview 三张 HTML 展示页 | 8 |
| `docs/architecture/` | 2026-10-15 的四张架构图（`.mmd` 与 `.svg`）；`local-api.*` 未移动 | 8 |
| `docs/design/` | 2026-09-25 至 2026-10-22 的 32 份设计，配套的图、脚本、HTML，以及 `reference/unified-loop/` | 46 |
| `docs/reviews/` | 2026-09-12 至 2026-10-22 的评审 | 33 |
| `docs/gates/` | 20260903 至 20261019 的门禁运行记录；`gates/README.md` 未移动 | 12 |
| `docs/history/` | 全部 | 4 |

`framework-design.html` 内的相对链接在移动前就已失效（它曾从 `docs/design/` 移到 `docs/`），本次未修。

## 原地作废

- `scripts/author-manual-checklist.md`：`scripts/gate-win.ps1` 与 `soul-headless` 仍输出这个路径，所以留在原处并加作废说明。
- `docs/archive/` 中 2026-09-25 的四份：本来就在归档目录。

## 不作废（待作者确认）

- `docs/algorithms/`：冻结规格，仍被测试读取（`crates/soul-draft/tests/projection_sentences.rs`）并被常量注释引用；作废会解除 ALGO_FROZEN，属于更宽松的选择。
- `fixtures/` 下的说明、`research/experiments/_template/`、`.github/pull_request_template.md`、`apps/desktop/src-tauri/icons/README.md`：测试数据、模板与资源说明，不是计划或设计。
- HIST-001 至 HIST-003 研究卡：2026-10-25 补登，`source` 已改指本目录。
