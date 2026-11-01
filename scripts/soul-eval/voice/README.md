# 本人声音回放评测（voice 线）

[本人声音计划](../../../docs/plans/2026-10-30-owner-voice-plan.md) 的 D124 回放构集、评测与裁判稳定性诊断。2026-10-30 从 `codex/soul-voice-20261030` 合入 main 时，因 `run.py`、`build_sets.py`、`test_build_sets.py` 与上层 `scripts/soul-eval/` 的同名模块是两套独立实现，整套移到本目录；代码只把仓库根的 `parents[2]` 改为 `parents[3]`，其余逐字未改。

- 入口：`build_sets.py`（构集）、`run.py`（`--track reply --split dev|test --max-tokens N`）、`stability.py`（D0–D4 诊断）。生成与裁判都经 `crates/soulcore/examples/replay_eval_bridge.rs`。
- 测试：`python -B -m unittest discover -s scripts/soul-eval/voice -p 'test_*.py'`。上层 `scripts/soul-eval` 的 discover 不进入本目录，两套需分别运行。
- 合并前的运行记录（EXP-006 runs）里写的 `scripts/soul-eval/<模块>.py` 指当时 voice 分支的路径，对应现在的本目录。
