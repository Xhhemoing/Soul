# Soul 交接

## 工作区收敛（2026-11-06）

本轮按作者要求“只保留一个最新的工作区”，属于重整计划第 0 步的入口维护。**现行唯一工作区是 `E:/Project/Soul`，在 main 上且干净，`git worktree list` 只剩这一项。**[历史回合](docs/archive/2026-11-06-handoff-history.md)（含 2026-11-04 两节）写的“有效工作区”及原目录、voice、q203 现场只描述当时状态，以本节为准。

- 合入：Codex 集成工作树中未提交的 v0.5 感知与建模材料（D129、PLAN_INDEX 入口、详细设计、11-04 采纳方向归档、评阅回执、框架图及其源文件）原样单独提交为 `4a470d2`；唯一改动是删去详细设计末尾两行空行，以通过 diff 检查。
- 核对：旧现场 `E:/Project/Soul`（原在 `8aae8f3` detach）与 main 全部历史逐文件比对，不在 main 历史中的只有 8 个 pyc 缓存、被 D117 修订的旧 D3 文字、D128 已废止的 `/goal` 段与 `scripts/longrun` 启动器，以及被 `80fb07f`/`5769e5c` 取代的 autodev 早期稿；作者 D124 原文在 main 中逐字存在。核对后本目录切到 main，重算的工作区树与 HEAD 相同。
- 移除：Codex 集成工作树 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`、`E:/Project/Soul-voice`、q203 与 q200 残留目录（各只剩一份已在历史中的 `.cargo/config.toml`），以及 `.codex/worktrees` 下 4 个空目录（`branch-convergence` 等）；随后 `git worktree prune`。两处 `target/` 缓存合计约 6 GB 一并释放。
- 备份：`refs/backup/20261106-workspace-consolidation/` 下 4 条引用，分别是旧现场、Codex 工作树、q203 残留的完整快照，以及 voice 原 HEAD `604bfc2`。仓外 `E:/Project/Soul-longrun-logs/workspace-consolidation-20261106/` 有 `workspace-backup.bundle`（含上述引用与 main，`git bundle verify` 通过）及移除前的 worktree 列表、status 与引用清单。恢复单个文件用 `git restore --source=<备份引用> -- <路径>`，恢复整个现场用 `git worktree add --detach <新目录> <备份引用>`。
- 保留：`refs/t3/*`、`refs/codex/*` 与 4 个 stash；`soul-integration-20261029`、`soul-pilot-cleanup` 中 Codex 的名称标记文件；其他项目的 Codex 工作树；本目录被忽略的缓存（`target/`、`node_modules` 等）。T3 Code 或 Codex 中绑定旧路径的会话已找不到原目录，继续开发请在本目录新开会话。
- 影响：引用 `E:/Project/Soul-voice` 或 Codex 工作树的作者命令，改在本目录运行。`replay_eval_bridge` 与 `soul_eval_bridge` 原是 10-31 旧构建，同日稍后已按 test profile 重建（含 11-04 加固与 D131 模型白名单）。
- 同日稍后：D130 把 2026-10-22 及以前的文档移入 `docs/archive/void-20261106/` 作废；D131 统一并存冲突（D124 两份原文合并为更严格的一条、M1-6 由语音 D1–D4 取代、评测栈禁用 gpt-5.6-sol、主栈单次 token 上限降到 3,000,000），并实际运行两个桥的 Rust 测试与两套 Python 单测。历史回合提到的 D124 冲突、M1-6 与旧桥构建以此为准，当前状态看 [STATUS](docs/STATUS.md)。

收敛本身只做 Git 引用、文件比对与文档检查，未运行应用测试、构建、真实采集或模型请求；D131 的重建与测试见上一条。均未 push。下一阶段见[开发建议](docs/plans/2026-11-06-next-stage-recommendations.md)。

## 历史回合

2026-11-04 及以前的交接回合原文已移到[交接历史存档](docs/archive/2026-11-06-handoff-history.md)（长计划 N-8），只作历史证据。
