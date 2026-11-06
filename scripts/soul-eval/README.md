# soul-eval

三条能力线（代回复、本人对话、agent 任务）的自动评测 harness，对应[三线计划](../../docs/plans/2026-10-27-auto-replay-eval-plan.md)和 EXP-007–009（EXP-006 的公开数据 pilot 用的是实验目录里自带的脚本，见其 README）。生成与裁判只经过生产 Rust 评测桥（`crates/soulcore/examples/soul_eval_bridge.rs`），走生产的脱敏、单次批准和出网；运行代码里没有 HTTP 客户端（测试用本机 loopback 模拟端点），也没有生产拟稿提示词的副本。方法上的已知问题见[证据复核](../../research/analyses/2026-10-27-reply-eval-evidence-review.md)。

## 入口

| 文件 | 作用 | 退出码 |
| --- | --- | --- |
| `build_sets.py` | 从 soul-import-v1 JSONL 生成回放、自问 QA、agent 任务集和 source-map；`--local-only` 不调用端点 | 0 完成；1 失败；2 拒绝后停止 |
| `run.py` | 统一 runner：`--track reply\|chat\|agent`；结构化模式 `--paired-reply`（EXP-007）、`--context-eval`（EXP-008）、`--speaker-eval`（EXP-009）；`--resume` 在同一目录续跑 | 0 完成；1 缺测或输入/桥接错误；2 外发已停止 |
| `probe_status.py` | 生成与裁判各发 1 次合成探针 | 0 两次都成功；2 有失败；1 无法执行 |
| `mcp_server.py` | MCP stdio 适配（只提议，不执行）；按计划冻结 | 0 stdin 结束；1 启动失败（`MCP_SETUP_FAILED`） |

支撑模块：`eval_common.py`（读取、时间安全投影、`Bridge` 传输、仓库外输出检查）、`dispatch_policy.py`（读派发账本并判定停止）、`run_lock.py`（输出目录进程锁）、`agent_client.py`，以及 `run.py` 调用的 `paired_reply.py`、`context_eval.py`、`speaker_eval.py`。

## 停止与数据边界

- `Bridge` 遇到 401/403、批准拒绝或拒绝生成时锁存停止，之后不再派发（`eval_common.py`）。
- 四种结构化模式（`--paired-reply`、`--context-eval`、`--speaker-eval`、`--judge-calibration`）由 `dispatch_policy.py` 按账本判定连续传输失败、累计失败率和已知 tokens 上限；上限固定在 `run.py` 里（配对合计、上下文、说话人各 300 万，校准 100 万），均不超过 D124 的单次 300 万，各实验的阈值也记在实验卡里。中断的用例记为 `interrupted_unknown`，不自动重试。
- 普通 `--track` 模式按同一账本限制已知 tokens（`--token-limit`，默认且最多 3,000,000），第一次传输失败就锁存为 fatal，其余用例不再派发。
- `--out` 等私有输出必须在仓库外（`PRIVATE_OUTPUT_MUST_BE_OUTSIDE_REPOSITORY`）。正文、检查点和账本只留在那里，报告只写指标、用例 id 和联系人哈希。
- `run.py`、`build_sets.py`、`mcp_server.py` 的真实调用需要显式 `--approved-egress`，并按 AGENTS 与 D123/D124 由作者授权。`probe_status.py` 没有这个开关：环境变量里有 key 就会直接发 1 次真实生成，成功后再发 1 次裁判，运行它本身就是真实外发。key 只经环境变量传给桥接进程；`--key-env` 的默认值不一致：`run.py`、`build_sets.py` 为 `SOUL_EVAL_API_KEY`，`mcp_server.py`、`probe_status.py` 为 `XHH_API_KEY`。
- `mcp_server.py` 与 `eval_common.py` 共用拒绝分类，401、403、批准拒绝或拒绝生成都锁存停止（`5a1aed3`）；MCP 冻结期间没有真实运行。

## 测试

部分测试直接调用 `target/debug/examples/soul_eval_bridge.exe`，未构建时会失败而不是跳过。构建由主线程安排：

```pwsh
$ErrorActionPreference = 'Stop'
cargo build -p soulcore --example soul_eval_bridge --locked
if ($LASTEXITCODE -ne 0) { throw 'Bridge build failed' }
python -B -m unittest discover -s scripts/soul-eval -p 'test_*.py'
if ($LASTEXITCODE -ne 0) { throw 'soul-eval tests failed' }
```

测试只用合成数据、mock 和本机 loopback。各次运行的测试数量记在对应实验卡里。
