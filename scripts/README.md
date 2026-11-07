# scripts

工具脚本与配套测试。执行约定见 [AGENTS](../AGENTS.md#执行) 和[检查与失败处理](../docs/operations/repository-workflow.md#检查与失败处理)；真实端点调用和真实数据读取按 AGENTS 安全红线与 D123/D124 执行。这里的 Python/Node 测试不在远端 CI（[ci.yml](../.github/workflows/ci.yml)）和 `just ci` 里，改动后按下表在本机运行。

## 子目录

| 目录 | 用途 | 测试 |
| --- | --- | --- |
| [qq-readonly/](qq-readonly/README.md) | 本人 QQ 只读读取与 soul-import-v1 导出（D117） | 合成验证入口（pwsh / Python / Node）见目录 README；`test_cipher_pipeline.py` 需要原私有配置所指的 Python 3.12 / SQLCipher 运行时 |
| [s1-feedback/](s1-feedback/README.md) | S1 本机反馈记录、编辑比例与汇总 | `node --test scripts/s1-feedback/feedback.test.mjs`（其余 `*.test.mjs` 同法） |
| [s1-http-lab/](s1-http-lab/README.md) | 合成 HTTP 实验台、B 组评阅、作者入口 `author-real-run.ps1`（D123） | `node --experimental-strip-types --test "scripts/s1-http-lab/tests/*.test.ts"`（6 个测试文件，含作者参数纯预检） |
| [s1-replay/](s1-replay/README.md) | 合成回放事件到反馈记录的适配 | `node --test scripts/s1-replay/feedback-adapter.test.mjs` |
| [soul-eval/](soul-eval/README.md) | 三线自动评测 harness（EXP-006–009） | 先构建评测桥，见目录 README |
| [soul-eval/voice/](soul-eval/voice/README.md) | 本人声音回放、评测与裁判诊断；与三线 harness 分开运行 | 构建 `replay_eval_bridge` 后运行目录 README 的独立单测入口 |
| `autodev/` | 作者启动的开发驱动；操作方式见 [运行手册](../docs/operations/autodev.md) | `pwsh -NoProfile -File scripts/autodev/tests/run-tests.ps1`，临时仓库与假 codex/claude，不联网 |
| [model-endpoint/](model-endpoint/README.md) | 项目 Credential Manager 模块与子进程注入入口 | 合成验证见目录 README；导航不授权读取真实凭据或调用端点 |
| `tests/` | 根目录 Python 脚本的单元测试 | `python -B -m unittest discover -s scripts/tests -p 'test_*.py'` |

## 根目录文件

这些文件被 Rust 测试、`justfile`、门禁脚本或文档按路径引用，暂不移动。

| 文件 | 用途 | 主要引用方 |
| --- | --- | --- |
| `gate-win.ps1` | 完整 G-W 门禁（发布前，D119） | [gates/README](../docs/gates/README.md)、[repository-workflow](../docs/operations/repository-workflow.md)；原 ACCEPTANCE 已作废（D130），发布前重新制定验收 |
| `install-smoke.ps1` | 安装与 headless smoke | `gate-win.ps1`、`justfile` 的 `smoke-lint`、`crates/soulcore/tests/install_smoke_script.rs`、桌面安装钩子 |
| `test-install-smoke-*.ps1` | `install-smoke.ps1` 的回归测试 | 只由 `crates/soulcore/tests/install_smoke_script.rs` 调用 |
| `author-manual-checklist.md` | G-M 作者手动清单，已作废（D130），只作历史证据 | `gate-win.ps1` 与 `soul-headless` 仍输出这个路径，所以留在原处 |
| `read-research-retention.py` | 研究留存 ZIP 的独立读取器 | `crates/soulcore/src/commands/research_archive.rs` 和 Rust 测试写死了这个路径 |
| `task-model-probe.py`、`task-gpt-probe.py`、`task-open-probe.py` | 2026-10-22 研究的 runner（已结束）：前两个属于任务信息与模型比较（HIST-003），`task-open-probe.py` 属于开放任务流程 | 已作废的 `docs/archive/void-20261106/design/2026-10-22-task-model-comparison.md`、`docs/archive/void-20261106/design/2026-10-22-open-task-flow.md`，以及 `scripts/tests/`；三个都会调用真实端点（`task-open-probe.py` 经 `task-gpt-probe.py` 的 `main()`），key 只读显式环境变量。不要运行（AGENTS、D131）：`task-model-probe.py` 的 jev 后端发往 `api.typesafe.ai`，既不是 GPT-6/GPT-6.1，也不经指定 origin；`task-gpt-probe.py` 的端点就是指定 origin，但 key 读 `SOUL_PROBE_GPT_KEY` 而不经[共享凭据入口](model-endpoint/README.md)，型号还可选 D124 以外的 gpt-6-luna、gpt-6-astra。重跑须作者对该任务另行授权，并改用共享凭据与现行型号 |
| `probe-forget-presentation.cjs`、`probe-forget-wal.py` | 2026-09-29 遗忘语义的一次性本地探针（已结束） | 仅 [历史进度](../docs/archive/void-20261106/history/SOUL_FORGET_PROGRESS_2026-09-29.md) |

## 注意

- 私有输出、正文和原始日志放在仓库外；`soul-eval` 会拒绝仓库内的输出目录。
- `cargo run -p xtask -- e0-audit` 扫描 `crates/`、`apps/`、`scripts/` 中 rs/ts/tsx/js/jsx/json/html/css/toml/conf/ps1/psm1/sh/cmd/bat 文件里的 URL 字面量，只允许 loopback 等白名单前缀，跳过 `fixtures`、`tests`、`target`、`node_modules` 目录（`crates/xtask/src/egress.rs:144`、`:536-556`）。它不扫 `.py`、`.mjs`、`.cjs`、`.md` 和 `research/`，所以上面几个 Python probe 和 `soul-eval/eval_common.py` 里的端点地址不受它检查。`s1-http-lab/` 的历史 20 处命中已在 E-3（`8dab052`）处理，回执见[长计划](../docs/plans/2026-10-28-long-run-development-plan.md)；旧失败不代表当前 HEAD 的复检结果。
