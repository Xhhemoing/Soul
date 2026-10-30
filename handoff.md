# Soul 交接

## 当前交互集成（2026-10-29）

本轮作者要求整理状态、合并分支与给出下一阶段建议，已明确只完成本地合并。集成起点 bb47849，分支核验、当轮验证、失败与下一阶段建议统一见[长计划 §8.3](docs/plans/2026-10-28-long-run-development-plan.md#83-本地分支集成与状态整理2026-10-29)。下方旧工作区、dirty、工具失败和未push描述仅对应各自原回合，不作为当前状态。

当前产品与剩余任务以[STATUS](docs/STATUS.md)和长计划 §3/4/5 为准；运行规则以 D128/autodev 及本次用户指示为准。下一完整结果为 M1 可信测量报告，依赖作者逐例输出、私有只读回执与裁判校准；本轮不产生这些真实效果证据。远端 main 与 Actions 保持原状，后续推送/远端合并单独处理。

本地 main 已在 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul` 快进，包含 bb47849 开发线、5769e5c autodev修复及本轮整理提交。**后续开发使用此 main 工作区。** 原 `E:/Project/Soul` 为 `codex/soul-workspace-preserved-20261029 @ 8aae8f3`，保留原始同名文件；771项重叠文件回读均存在、0项大小变化，未移动/覆盖。远端main仍为8aae8f3，未push或删除分支。

本轮合成验证、失败、排除项和命令统一记在长计划 §8.3，原始输出在 `E:/Project/Soul-longrun-logs/integration-20261029/`。旧版本的通过数不冒充当前结果；下文仅作为历史证据保留。

## 历史恢复与验证回执

更新：2026-10-29（America/Los_Angeles）。工作区 `E:/Project/Soul`，分支 `hark/auto-replay-eval-20261027`；本次恢复起点 `5de755b`。作者再次明确 #11/#13 和同类仓内合成工程自主执行、不 push、不安装、不读真实数据。本次核实两项及后续 E-3/E-4 已在当前分支提交，完成新的定向验证与独立静态评审；没有重复改写已完成的生产实现。

## 本次恢复核验

- #11 对应 `3557c39`：`put_memory` 在原 savepoint 的 upsert 中依据持久化 `forget_state` 拒绝已 Forgotten 行，拒绝早于派生更新；原 RED 的 ignore 已移除。两个 store 文件相对该提交无差异。
- #13 对应 `c3880ed`：三个私有函数和调用已统一改名，example 相对该提交无差异；独立评审核对逆替换名字并去除空白后源码一致，算法和输出字段未改。
- 新的运行结果只依据本次主线程工具输出；以下命令依次串行执行，每条立即检查退出码，均为 **exit 0**。Cargo 使用离线和 locked 模式，临时合成库放在仓内 `target/verification-20261029/temp/`，没有读取旧仓外日志或真实数据。

| 本次实际命令 | 结果 |
| --- | --- |
| `cargo test -p soul-store --locked --offline` | **155 passed / 0 failed / 0 ignored**，含 `forget_writer_retention` 全部 6 项，覆盖旧 Active 回写、tombstone 普通回写、外层回滚及捕获拒绝后继续提交 |
| `cargo test -p soul-policy --example identifier_discovery_compare --locked --offline` | **7 passed / 0 failed / 0 ignored** |
| `cargo clippy -p soul-store -p soul-policy --all-targets --locked --offline -- -D warnings` | 通过 |
| `cargo fmt --all -- --check` | 通过 |
| `cargo run -q -p xtask --locked --offline -- denylist-audit` | **94 词 / 207 文件 / clean**；原 16 处已消失，没有新命中 |

独立只读评审 `forget_review` 使用 **gpt-6.1-sol / high**，只读仓内实际 diff 和必要上下游，未访问仓外路径；遗忘语义、拒绝前后的派生写、savepoint 与外层事务、CK 与重导边界，以及纯函数改名均未发现具体阻塞。该结论是静态审查；运行结果由主线程本次执行负责，不称评审者独立运行测试。

继续核对长计划第 5 节及 §5.1：E-3/E-4 已完成，现无依赖已满足的仓内可做项。M1-3/4/6/7 等作者真实输出或私有回执；M1-8 虽是仓内文档/设计，仍被这些真实证据依赖阻塞；#12 等仓外清理器的具体入口与操作范围，advisories 等工具兼容处理。M1 和整体目标仍未完成，本次没有重跑无新改动的根/桌面集成，也不把前轮结果称为本次全量验收。

本次仅更新并本地提交 `handoff.md`。开工已有的长计划 dirty（#14/§8.2）及 `scripts/autodev/` 未跟踪候选均保留，不代提交或还原；本次 pwsh 和 Git 已实际可用，旧工具失败不构成本次 owner 待办。后续同类仓内合成工程继续自主处理，不重复索取决定；剩余真实数据/仓外事项的入口见下文。没有 push、安装、改锁或真实端点调用。

## 前轮交付记录

以下保留起点 `cce6079` 的交付及证据记录；其中测试数量和仓外日志位置属于前轮，未在本次重新读取或全部重跑。

## 本轮交付和各车道

| 车道 | 状态 | 作者现在能看到什么 |
| --- | --- | --- |
| #11 / P-1 | 修复完成，3557c39 | `put_memory`在原savepoint的同一upsert按数据库当前forgotten状态原子拒绝，早于关联表更新；去掉RED的ignore，6项全部通过，外层事务回滚和捕获拒绝后正常提交均覆盖 |
| #13 / P-4 | 改名完成，c3880ed | 三个私有函数已改为matches_positive_redaction、changes_negative_input、evaluate_outputs，全部调用同步；算法/输出字段/fixture/规则不改，7个example测试通过，16处禁词命中清零 |
| E-3 / 原#8 | 本机处理完成，8dab052 | 保留E0 scanner/范围/allowlist；5个lab测试移到标准tests目录并保留原53项，新增6项纯参数检查；作者real入口必须显式-Origin，先验证再读key/来源/启动，当前E0清零 |
| E-4 / 原#9 | 合成修复完成，34a889a | 两旧CPED脚本首次结构化401/403锁存、取消queued、向顶层传播；HTTP尝试严格串行1，12worker只排队；没有运行/导入真实入口 |
| P-2 / P-3 | 前轮本机范围已完成 | 精确McNemar功效工具、作者命令静态报告已有；未用真实参数，不把静态解析称真实链验收 |
| M0、M1-1/2/5、M3/M4、E-1/E-2/T-1 | 原约定范围已完成 | 本轮未扩大这些功能；MCP继续冻结 |
| M1-3/4/6/7/8 | 等作者真实受限输出/私有回执 | 逐例指标、QQ/SQLCipher/VFS私有链、真实计数、裁判校准尚缺证据；本轮不读真实数据 |
| M2 / M5 | 等M1与后续真实来源 | 不运行真实比较，不增加产品功能 |
| 到期整批删除 / #12 | 等仓外执行范围 | 仓外具体批次清理器/时钟/来源未获准，不读该清理器或真实批次 |

普通仓库内工程问题不再列为owner决定；该授权及本轮结果已独立提交到长计划§2.7和第5/8节（1ad2873）。安全和事务变更仍安排独立只读评审。所有子agent实际为gpt-6.1-sol/high，最多两名实现者、主线程串行构建。

## 实际验证

所有原始日志在 `E:/Project/Soul-longrun-logs/20261029-fixes/`。TEMP/TMP/TMPDIR设为其中的temp，Cargo离线/locked；仅合成fixtures、临时库与loopback/fake，无真实数据或外部端点。

| 检查 | 实际结果 | 证据 |
| --- | --- | --- |
| #11 修前RED | 原旧对象1fail；加强后3pass/3fail/0ignore，均失败于未拒绝普通回写 | memory-red.*、memory-strengthened-red.* |
| 完整soul-store | **155 passed / 0 failed / 0 ignored，exit0**；原RED已正常启用并通过 | memory-store-green.* |
| 受影响core四入口 | **17 passed / 0 failed / 0 ignored，exit0** | memory-core-green.*及totals.json |
| #13 example | 改名前后均7pass；格式修正后再次7pass，exit0 | rename-before-tests.*、rename-green-tests.*、memory-rename-r1-targeted.* |
| 严格Clippy | soul-store+soul-policy全targets，`-D warnings`，exit0 | memory-rename-clippy.* |
| fmt | 首轮仅本轮3文件换行；定向格式化后原`cargo fmt --all -- --check`通过；6+7定向回归通过 | memory-rename-fmt.*、memory-rename-r1-fmt.*、memory-rename-r1-targeted.* |
| CPED局部 | 7方法/18失败子例RED→7pass，exit0；12worker/36queued假请求首拒绝后无后续opener | cped-red.*、cped-green.* |
| 完整Python | **222 tests / 120.415秒 / OK / exit0**；原样discover，无BASE重写、过滤或跳过 | python-final.* |
| registry | 15张实验卡检查、7项工具测试均exit0 | cped-registry* |
| lab | 原53pass；当前**59pass / 0fail / 0skip / 0cancel，exit0** | e0-lab-before.*、e0-lab-green.* |
| E0 | **21roots / 448files / clean / exit0**，原20处消失；少5文件仅因原测试搬入既有tests豁免目录 | e0-before.*、e0-green.* |
| denylist | **94词 / 207文件 / clean / exit0**，原16处消失 | rename-before-audit.*、rename-green-audit.*、denylist-final.* |
| 根workspace合成集成 | **1811 passed / 0 failed / 29 ignored / 3 filtered，exit0** | root-synthetic.*及totals.json |
| 独立桌面workspace合成集成 | **168 passed / 0 failed / 0 ignored / 2 filtered，exit0** | desktop-synthetic.* |
| 独立只读评审 | #11/#13及后续E-3/E-4均未发现具体阻塞；核原始RED/GREEN，未签发发布或正式Windows验收 | independent-review-summary.md |

首次Origin测试因为harness保留BOM而误判命令，`e0-author-red.*`不作为行为RED；仅消费首BOM后，`e0-author-r1-red.*`才取得6项实际行为失败，再实施生产修改。未扩大harness执行白名单。

根和桌面检查都按项目约定跳过三项真实采集测试：`windows::runs_on_windows`、`collection_can_be_granted_and_taken_back_over_the_ipc`、`a_restart_finds_collection_off_again`。这些是过滤后的合成结果，不能称真实采集、正式完整Windows验收、真实效果或发布通过。

本轮未补advisories：既有工具不兼容缓存CVSS4.0仍待外部工具处理，未下载、安装、清缓存或修改忽略规则。真实QQ/VFS、准备链完整超时/kill、真实模型效果、平台人工观察也未完成。

## 关键行为边界

- #11拒绝对已Forgotten行的任何普通回写，包括旧Active对象和同tombstone回写；不会重铸CK。新内层savepoint拒绝不会自行结束调用者事务：传播错误则外层回滚，调用者捕获则无关更新可继续提交。
- lab real必须提供规范HTTPS authority作为-Origin，不接受路径、userinfo、query/fragment或空白；默认443规范化。fake不需要Origin且拒绝配置真实Origin。固定127.0.0.1本机诊断仍要求显式合法端口；原预算、单次批准、来源、隐藏窗口和cleanup保护保留。
- CPED停止锁存仅限本进程本次运行，HTTP现为1并发，是有意的吞吐收紧；不承诺跨进程恢复锁存或硬成本上限。模型、endpoint、prompts、评分/输出schema与其他错误重试保持。合成测试只AST提取纯定义/受检初值/假执行器语句块，不执行CSV、真实env或真实urllib入口。

## 剩余owner事项

| 项目 | 必须由owner完成的真实数据/仓外操作 | 入口与回交边界 |
| --- | --- | --- |
| #1剩余 | 发布前解决cargo-deny与外部缓存CVSS4.0兼容，补advisories | 计划附录B；分项通过不等于公告通过 |
| #2 | 给出本人七份旧日志核对的明确结论，去除二选一占位；不粘贴敏感内容 | 不授权会话读取原七份日志或凭据 |
| #3 / M1-3 | 本人运行严格白名单逐例转写 | [完整命令](research/analyses/2026-10-29-m1-3-author-run.md)；只交m1-3-input获准输出 |
| #4/#5 / M1-4/7 | 本人运行私有2a/2b，确认只读链、原窗口和typed partitions | [2a/2b命令](scripts/qq-readonly/replay_gap_online.md)；只交m1-7-input计数及固定成功摘要 |
| #6 / M1-6 | 本人按计划§8.1运行40对缓存/120盲判/0生成校准 | 只提供实际judge-calibration.report.json单文件完整路径；失败按原规则停止 |
| #10 / M2 | M1完成后明确新的真实来源/操作/预算/停止条件 | 没有新来源读取或真实外发授权 |
| #12 | 明确仓外具体批次清理器、时钟/调用与允许验证范围 | 不读取真实批次、不执行删除；先确认入口再验证 |

#8/#9/#11/#13已在本机处理，不再等owner决定。当前没有新真实输出或校准路径，因此M1依赖项未解锁。

## 可复制的合成检查

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'E:/Project/Soul'
$env:TEMP = 'E:/Project/Soul-longrun-logs/20261029-fixes/temp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
cargo test -p soul-store --test forget_writer_retention --locked --offline
if ($LASTEXITCODE -ne 0) { throw 'memory tombstone regression failed' }
node --experimental-strip-types --test 'scripts/s1-http-lab/tests/*.test.ts'
if ($LASTEXITCODE -ne 0) { throw 'lab synthetic regression failed' }
python -B -m unittest discover -s scripts/soul-eval -p test_cped_refusal.py -v
if ($LASTEXITCODE -ne 0) { throw 'CPED fake refusal regression failed' }
```

全部实际命令、前后退出码及失败处理在日志的main-commands.md。不要执行CPED顶层或作者真实入口来“补测试”。

## 工作区与恢复

另一会话已自行提交659135f的scripts/longrun启动器，本轮只核stat并保留，没有读取或修改脚本。期间它还在长计划添加工具入口失败/#14/§8.2记录；这些未提交文本原样保留，不是本轮验收结论。当前会话pwsh7.6.5实际入口为 `C:/Users/86080/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe`，已实际运行Git/测试，不受那份旧工具阻塞影响。

本轮计划只通过独立patch暂存自己的授权/状态/回执，并逐字核对index后提交1ad2873；外来新增记录没有代提交或还原。因此收尾可留一处长计划外来dirty，不能声明工作树干净；本轮代码和交接均各自本地提交，未push。

恢复时先核HEAD/status和本计划§2.7，优先接收获准真实输出；不重复跑已完成P/E工程项，不把旧等待行或另一会话工具失败当当前阻塞。子agent仓外访问仅必要技能和本周期合成日志：#11实现者只读systematic-debugging/test-driven-development及writing-good-tests；其他实现任务无新增仓外访问；reviewer只读获准fixes日志。无记忆rollout、真实源、凭据或终端历史读取。
