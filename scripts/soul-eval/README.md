# soul-eval

三条能力线（代回复、本人对话、agent 任务）的自动评测 harness，对应[三线计划](../../docs/plans/2026-10-27-auto-replay-eval-plan.md)和 EXP-007–009（EXP-006 的公开数据 pilot 用的是实验目录里自带的脚本，见其 README）。生成与裁判只经过生产 Rust 评测桥（`crates/soulcore/examples/soul_eval_bridge.rs`），走生产的脱敏、单次批准和出网；运行代码里没有 HTTP 客户端（测试用本机 loopback 模拟端点），也没有生产拟稿提示词的副本。方法上的已知问题见[证据复核](../../research/analyses/2026-10-27-reply-eval-evidence-review.md)。

## 入口

| 文件 | 作用 | 退出码 |
| --- | --- | --- |
| `build_sets.py` | 从 soul-import-v1 JSONL 生成回放、自问 QA、agent 任务集和 source-map；`--local-only` 不调用端点 | 0 完成；1 失败；2 拒绝后停止 |
| `run.py` | 统一 runner：`--track reply\|chat\|agent`；结构化模式 `--paired-reply`（EXP-007）、`--context-eval`（EXP-008）、`--speaker-eval`（EXP-009）；`--resume` 在同一目录续跑 | 0 完成；1 缺测或输入/桥接错误；2 外发已停止 |
| `probe_status.py` | 生成与裁判各发 1 次合成探针；没有接预留，现在的桥会拒绝它的请求，要用得先接上 | 0 两次都成功；2 有失败；1 无法执行 |
| `mcp_server.py` | MCP stdio 适配（只提议，不执行）；按计划冻结 | 0 stdin 结束；1 启动失败（`MCP_SETUP_FAILED`） |

支撑模块：`eval_common.py`（读取、时间安全投影、`Bridge` 传输、仓库外输出检查）、`dispatch_policy.py`（读派发账本、派发前预留并判定停止）、`run_lock.py`（输出目录进程锁）、`agent_client.py`，以及 `run.py` 调用的 `paired_reply.py`、`context_eval.py`、`speaker_eval.py`。

## 停止与数据边界

- `Bridge` 遇到 401/403、批准拒绝或拒绝生成时锁存停止，之后不再派发（`eval_common.py`）。
- 四种结构化模式（`--paired-reply`、`--context-eval`、`--speaker-eval`、`--judge-calibration`）由 `dispatch_policy.py` 按账本判定连续传输失败、累计失败率和 tokens 上限；上限固定在 `run.py` 里（配对合计、上下文、说话人各 300 万，校准 100 万），均不超过 D124 的单次 300 万，各实验的阈值也记在实验卡里。中断的用例记为 `interrupted_unknown`，不自动重试。
- 普通 `--track` 模式按同一账本限制 tokens（`--token-limit`，默认且最多 3,000,000），第一次传输失败就锁存为 fatal，其余用例不再派发。
- 每个要外发的请求先预留再发出（N-10）。`Bridge` 先起一个不带 key、不写账本、不联网的桥进程，按实际请求体算出“请求体字节数 + 完成上限 8,192 + 65,536 余量”，在账本策略里占下这个额度，再起第二个桥进程派发；桥把预留写在账本的派发行上。装不下就不发，锁存 `TOKEN_LIMIT`。用量返回后占用换成实际用量；用量没回来、请求还在路上、进程中途退出的，一直按全额占着。回报的用量超过预留时停止（`USAGE_EXCEEDED_RESERVATION`）。没有账本策略的 `Bridge` 不外发（`DISPATCH_POLICY_REQUIRED`）；本机操作（上下文选择、不拟稿的工具）不预留。桥这一侧只核对单个请求：要外发的请求没带完成上限或预留、或预留不够它自己用，在读 key 之前就拒绝（`completion_limit_required`、`reservation_required`、`reservation_insufficient`），绕过 `Bridge` 直接喂给桥的旧式请求同样发不出去；300 万的总额仍只由这里的账本策略把住，桥不知道总额。账本里只要有一条派发行既没带预留、到账本末尾用量也还未知（N-10 之前的旧账本，或更早构建的桥写的），就停止（`UNRESERVED_DISPATCH`；账本里有更早的停止原因时报那个原因，同样是停）：这样的请求花了多少无从计数，这种账本不能接着跑。
- 预留的已知限制：端点不回报总用量时，每个请求一直按全额占着（合成请求实测裁判约 7.5 万、拟稿 7.8～7.9 万，请求体越大占得越多），300 万的上限发不到 40 个请求；预留量是按请求体字节数估的上界，回报的用量超过它只能事后停止；一个账本只能由一个进程使用；装不下而停止只记在当前进程里，换一个进程会按账本重新计算；`UNRESERVED_DISPATCH` 是读完整个账本后判的，没带预留的请求后来回报了用量就不再触发，但看到过它的那个进程会一直停着；`probe_status.py` 没有接预留，请求会被桥拒绝（`completion_limit_required`）。上限按一个账本（一次运行）计，换输出目录就是新的额度；端点回报的 `total_tokens` 原样采信。评审另指出一条 N-10 之前就有、这次没有处理的途径：端点对同源地址回 307/308 时，出网层会把同一个请求体最多 POST 3 次（`crates/soul-egress/src/lib.rs`），账本只有一条派发行、只记最后一次的用量，预留只按一次算。
- 接预留带来的其他变化：发出的请求体多了完成上限 8,192，与此前的运行比较时要记上这一点；`build_sets.py` 与 `mcp_server.py` 现在也受账本上全部停止规则约束，同一个账本文件里出现过 401/403、三次连续传输失败、失败率超限或累计超限，之后的请求一律不发，直到换文件。`build_sets.py` 仍是第一次传输失败就停。
- `build_sets.py` 与 `mcp_server.py` 也走同一条路：都有 `--token-limit`（默认且最多 3,000,000）。`build_sets.py` 的输出目录在运行期间加锁（留下 `.soul-eval.run.lock`）；`mcp_server.py` 给了 `--audit-path` 才能拟稿，该文件所在目录必须在仓库外，同一时间只能有一个进程使用。
- `--out` 等私有输出必须在仓库外（`PRIVATE_OUTPUT_MUST_BE_OUTSIDE_REPOSITORY`）。正文、检查点和账本只留在那里，报告只写指标、用例 id 和联系人哈希。
- `run.py`、`build_sets.py`、`mcp_server.py` 的真实调用需要显式 `--approved-egress`，并按 AGENTS 与 D123/D124 由作者授权。`probe_status.py` 没有这个开关：配 N-10 ③ 之前构建的桥，环境变量里有 key 就会直接发 1 次真实生成，成功后再发 1 次裁判，运行它本身就是真实外发；配现在的桥，它的请求被拒绝，一次也发不出去。两种情况都不要运行。key 只经环境变量传给桥接进程；`--key-env` 的默认值不一致：`run.py`、`build_sets.py` 为 `SOUL_EVAL_API_KEY`，`mcp_server.py`、`probe_status.py` 为 `XHH_API_KEY`。
- `mcp_server.py` 与 `eval_common.py` 共用拒绝分类，401、403、批准拒绝或拒绝生成都锁存停止（`5a1aed3`）；MCP 冻结期间没有真实运行。

## 测试

部分测试直接调用 `target/debug/examples/soul_eval_bridge.exe`，未构建时会失败而不是跳过；桥的行为改过之后（例如 N-10 ③）要重新构建，拿旧桥跑会失败。构建由主线程安排：

```pwsh
$ErrorActionPreference = 'Stop'
cargo build -p soulcore --example soul_eval_bridge --locked
if ($LASTEXITCODE -ne 0) { throw 'Bridge build failed' }
python -B -m unittest discover -s scripts/soul-eval -p 'test_*.py'
if ($LASTEXITCODE -ne 0) { throw 'soul-eval tests failed' }
```

测试只用合成数据、mock 和本机 loopback。各次运行的测试数量记在对应实验卡里。
