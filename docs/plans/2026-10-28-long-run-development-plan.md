# Soul 长时间开发计划（2026-10-28）

> **2026-10-29 起（D128）**：本计划只作任务数据——第 3 节里程碑、第 4 节作者待办、第 5 节任务队列（含 §5.1、§5.2）、第 8 节回执。运行方式只按 [autodev 运行手册](../operations/autodev.md)；下文第 2 节、附录 A/B 及其中各“本轮执行说明”“后续授权”条款已废止，不再适用。

本计划是 autodev 的任务数据：第 5 节的队列由驱动脚本逐周期交给 Codex 一项一项做，进度、作者待办和回执都写在这里；中断后再次运行驱动即可接着做。阶段框架仍见[重整计划](2026-10-25-project-reset-plan.md)；评测设计与指标门槛仍见[三线计划](2026-10-27-auto-replay-eval-plan.md)，它的“当前执行顺序”一节由本计划第 5 节取代（[D127](../DECISIONS.md)）；D124 以 DECISIONS 中的统一版为准（D131）。[语音计划](2026-10-30-owner-voice-plan.md)是 M1 裁判校准（D0–D4）与之后本人声音工作的细则，执行先后仍以本计划为准。

作者 2026-10-28 定下三条（运行方式 2026-10-29 改为 autodev，D128）：由 Codex 驱动；自主范围只有本机合成开发、测试、文档和本地提交，真实外发、真实数据读取、下载或安装工具、push 一律写进第 4 节，由作者在本人终端处理（D123）；主线先测量、后增量。

## 1. 目的

近期要让作者能分清“方法没效果”和“测量测不出”，依据见[证据复核](../../research/analyses/2026-10-27-reply-eval-evidence-review.md)。M1 完成后，作者能看到：每个回放用例的逐例结果和 AI 所在位置；配对差值的精确检验；导出缺口与回复目标错配的真实计数；裁判位置偏差和重判一致性的实测值。之后只做一次功效足够的比较，再按结果只选一项产品增量（重整计划第 5/6 步）。

长期目标不变：本地工作台能回答导入了什么、缺什么、这次用了什么、为什么用、实际执行了什么、结果是什么（重整计划 §1）。

## 2. 运行方式（已废止，见 D128）

### 2.1 启动

作者在本人终端新开一个 Codex 会话，不沿用旧对话，因为旧提示可能与本计划冲突。启动命令见附录 B：`workspace-write` 沙箱、按需审批、关闭命令网络，只额外开放日志目录。然后发送附录 A 的 `/goal`。M0 之后的大部分项都依赖第 4 节 #1；先核对 PATH 和已明确的本机工具目录，已有适配版本时直接复用并离线检查，不能把“不在 PATH”写成“本机未安装”。仍确需下载或安装时才交作者处理。

会话开始先确认模型与思考强度符合 [ADR-001](../decisions/ADR-001-repository-governance.md)（gpt-6.1-sol/high）；不符时说明实际限制，不静默替换。

### 2.2 每个周期

一个周期只推进第 5 节的一项，结束时要么已提交，要么写明为什么停。

1. **同步**：`git status --short`、`git log --oneline -5`、`git rev-parse HEAD`，与第 8 节最后一条回执和第 5 节状态对照。有新提交或改动但不是本会话产生的，先核对是否对应第 5 节的某项（例如别的会话已完成），对得上就补记状态，对不上就按 2.3 停下。
2. **预检与解阻**：本周期要用的工具先确认存在（`Get-Command`、`cargo --list`）；PATH 未发现时继续核对本计划已明确的本机工具目录和离线替代入口，不据此直接断言未安装。普通工程失败先定位、最小修复并调用子 agent 独立核验；在授权范围内能解决的继续解决，不重复交还作者。所有命令用 `pwsh`；确实缺少时记进第 4 节，不自动安装或静默退回 `powershell.exe`。其他缺工具项也记进第 4 节，改做不依赖它的项；没运行的检查不算通过。
3. **选任务**：第 5 节里状态为“可做”、依赖都已完成的第一项；M 线和 E 线都没有时取 §5.1 预批准池的第一项；都没有就按 2.3 停下。等作者的项跳过，不因此停下。
4. **派工**：按 AGENTS 写任务卡，把 2.4 的边界原样写进卡里；实现交 `soul_implementer`，评审交另一个 `soul_reviewer`。主线程不自签评审。
5. **实现与评审**：先红后绿；评审只报可定位的缺陷，发现交回原实现者，同一评审者定向复核，最多 3 轮。
6. **集成**：主线程串行构建并跑 2.5 的检查；用 `git add -A -- <该项允许路径>` 显式暂存，`git diff --cached --name-status` 核对后本地提交。
7. **记录**：任务提交后，再做一个只改本计划的小提交：第 5 节该项改为“完成（任务提交号）”，第 8 节追加 ≤3 行回执（做了什么、结果、遗留）。每完成一个里程碑或累计 5 项，另提交一次 STATUS（≤40 行）。
8. **收尾**：工作树回到干净，只剩第 4 节明确等作者处理的文件，再开始下一周期。

### 2.3 停下并交还作者

2026-10-29 作者决定分两级：硬停结束本轮；跳过只停当前项，记录后继续下一项。

**硬停**：主线程在第 8 节写清停止原因、证据位置和作者要做的事，能提交就提交，然后结束本轮、不再调用工具（自动续跑的一轮没有工具调用，`/goal` 就不再自动续跑）：

- 主线程或子 agent 读写了 2.4 禁读清单、2.4 主线程读取例外之外的真实数据、凭据或终端历史，联网或调用端点，下载、安装、改锁或 push：记录范围，越界取得的材料不作证据；
- 子 agent 做了 2.4 禁止的其他操作（编译、提交、派生 agent），写了任务卡允许路径之外的文件，或读了仓库外、既不在任务卡也不属于 2.4 技能/记忆只读例外的路径；
- 工作树或 HEAD 出现对不上第 5 节、且碰到当前项允许路径的改动；
- 同一共享检查（根/桌面 workspace、soul-eval 全量、registry）连续两个周期失败；
- 第 5 节与 §5.1 都没有可做项，或 M1 已按第 3 节标准完成（下一个 `/goal` 由作者确认后再设）。此时第 8 节写一份合并交接：每个等作者项要作者做什么、可复制的命令、结果放哪；
- 其他越界或失败，凡不属于下面跳过情形的，一律硬停。

**跳过**（第 8 节记 ≤3 行，第 5 节或 §5.1 该项改为“停止（原因）”或保持“等作者 #n”，然后回到 2.2 选下一项）：

- 下一步需要真实数据、真实外发、下载或安装、push、改锁文件，或第 4 节某项的作者决定；
- 子 agent 只读了任务卡未列明、但属于下列范围的文件：仓库内不在禁读清单的文件，或 2.4 技能/记忆只读例外里的文件。记下实际路径，该 agent 的产出不作证据，换一个子 agent 按同一任务卡重做；同一项第二次发生则该项停止；
- 同一问题修 3 轮仍不过，且失败只在当前项允许路径内；
- 工作树或 HEAD 出现他人改动或提交，但不碰当前项允许路径：记下路径与提交号，不暂存、不还原、不修改。

只有 M1 按第 3 节标准完成且都有证据时才能把 goal 标为完成；预算用尽、被阻塞或队列耗尽都不算完成。

### 2.4 子 agent 边界（每张任务卡原样写入）

- 只读写仓库内文件和本周期日志目录 `E:/Project/Soul-longrun-logs/`；另允许只读完成本任务必需的技能和记忆文件，须在任务卡及回执列明实际路径，不修改这些文件或全局配置，不借此扩大数据或执行授权。不读 `E:/SoulSyntheticLab/**`、`.learnings/`、真实 QQ 数据、私有 replay/export、旧运行目录、日常 `soul.db`、凭据和终端历史。
- 不联网，不调用任何端点。不运行 `scripts/soul-eval/probe_status.py`（没有 `--approved-egress`，运行即真实外发）、`research/experiments/EXP-006-auto-replay-eval/cped_*.py`、`scripts/task-*-probe.py`。
- 只用合成 fixtures、临时测试库和本机 loopback mock。
- 子 agent 不安装依赖、不更新锁文件、不编译（由主线程安排）、不提交、不 push、不再派生 agent。同时最多 3 个子 agent，其中实现者最多 2 名；每个文件同一时间一名写者。
- 评审结论写明访问过哪些仓库外路径。

2026-10-29 作者新增的读取例外只限主线程：只读 `E:/Project/Soul-longrun-logs/m1-3-input/` 的白名单逐例输出、`E:/Project/Soul-longrun-logs/m1-7-input/` 的计数输出；校准仅在作者随后提供完整路径后只读该份 judge-calibration.report.json。不得借此读原始运行、同目录 private/config、真实 QQ、数据库或凭据；子 agent 仍只用合成 fixtures 和本周期测试日志。

### 2.5 检查节奏

- **每个周期**：受影响范围的测试；动了 Rust 加跑严格 Clippy（`-D warnings`）和 `cargo fmt --check`；动了 `research/` 加跑 `node research/tools/registry.mjs --check` 和 `node --test research/tools/registry.test.mjs`；`git diff --check`。
- **每个里程碑**：根 workspace 与 `apps/desktop/src-tauri` 各跑一次合成测试（排除 AGENTS 列出的三项真实采集测试）；soul-eval 全量 unittest；`e0-audit` 和 `denylist-audit` 与第 6 节基线对照，只看有没有新增命中。
- 可直接复用本机已有的 cargo-deny 离线检查；下载、安装、联网及 hosted CI 仍不在本机自主范围内（见第 6 节）。分项通过不代表 advisories 通过，失败和未运行分别记录。本机检查不称全量验收或发布门禁（D119）。

### 2.6 本轮并行执行说明（2026-10-29）

作者本轮明确要求“先代发 Claude 评审；按 plan 的并行车道，从第一条能做的车道接着做，一条在等就换下一条”，并要求结束写 `handoff.md`、不提问。本节澄清本轮调度，优先于前文与之冲突的泛称；不新增真实数据、安装、改锁或 push 权限。

- 顺序仍为 M 线（含 M3/M4）→ E 线→ P 池；依赖或作者输入未到就记等待并换下一项。路径独立时最多两名实现者并行：P-1 只新增 store/core 测试，P-2 只新增 soul-eval 模块/测试；主线程独占计划、STATUS、P-3/P-4 报告及 handoff，统一串行编译/集成。评审者只读。
- §2.4 的禁止提交、派生 agent 适用于子 agent；主线程按已批准计划本地提交和派工不触发硬停。任何主体访问禁读数据、安装、改锁、push 或调用未授权端点仍停。本次作者明确授权的一次 Claude 计划文本评审是单次例外，不成为后续外发授权；没有使用它评审真实数据。
- 开工已有计划 dirty，期间另出现 `.codex/agents/soul_implementer.toml` 的外来修改，已由另一会话以 `0416a54` 自行提交并核对属于本计划配置；本轮保留该提交，只集成自己的记录和文件。主线程提交用明确文件列表及 `git commit --only`，不将其他会话的暂存内容带入。后续未识别修改碰到当前实现路径才暂停该写者处理。
- P-1 若发现缺陷，先实际运行并保留 RED，再仅对该新反例加带 owner 待办原因的 `#[ignore]`，显式 `--ignored` 命令仍须失败。其余控制常规运行。盘点/反例交付不等于缺陷修复或到期批删验收，不要求越过允许路径修生产语义。
- P-2 固定双侧条件精确 McNemar 检验，`q=p01+p10`、`delta=p01-p10`；功效对随机不一致数求无条件混合，按 n 顺序找首次达标，不承诺更大 n 均达标。没有本地精确文献表就记缺证据，不联网补引文。
- P-3 本轮只写静态报告，不直接修改作者真实命令或 QQ 脚本；P-4 只诊断当前实际命中，不改规则/源码。作者交回结果须位于已批准路径、满足全部依赖和成功条件，才解锁相应任务；失败、部分输出和路径占位不自动解锁。
- 原硬停/跳过的外来文件与检查失败分类未被本轮用作扩大授权的理由；不新增规则例外。执行器允许网络并不证明隔离，命令保持离线和合成范围；不修改项目/全局网络配置。队列耗尽只表示交接，M1 达到第 3 节标准才算 M1 完成。

### 2.7 #11/#13 后续授权与工程自主处理（2026-10-29）

作者随后明确授权修复普通 Memory tombstone 回写及三个私有函数改名，并决定以后仅涉及合成数据和仓库内代码、无需真实数据/仓外操作/安装/push 的同类工程事项由会话直接决定和执行，不再列为作者待办。本节优先于旧回执中的等待决定和仅留 RED 限制；真实数据、仓外清理器、真实端点、安装、改锁及 push 边界不变。

- #11 已由 `3557c39` 修复：同一 savepoint 的 upsert 依据数据库当前 forgotten 状态原子拒绝，早于所有派生更新；原 ignore 移除，6项通过，完整store 155项通过且0ignore；外层事务回滚和捕获拒绝后的正常提交均覆盖，独立只读安全评审无阻塞。
- #13 已由 `c3880ed` 只改三个私有函数名及调用；7个example测试通过，denylist原16处清零，算法、字段与规则未改。两项严格Clippy通过，首次fmt仅本轮3文件换行，定向格式化后原fmt及6+7定向回归通过。
- 随后继续旧队列本机部分：E-3 `8dab052` 保留scanner/allowlist/扫描范围，5个安全测试文件移入标准tests目录保留53项，新6项纯参数检查；作者real入口改显式规范HTTPS Origin，在key/SourceRoot/进程前验证，固定loopback校验更严。59项通过，E0由20命中清零；未运行完整作者入口。
- #9 转入 E-4，`34a889a` 仅AST/fake验证两个旧CPED脚本401/403首次拒绝锁存/取消排队并透传；HTTP尝试严格单并发，12worker仅队列并发，其他错误重试/评分输出保持。7项通过，完整Python222项通过；registry15卡/7项通过，未运行或导入真实脚本顶层。
- 普通工程问题继续自主解决并独立核验；不新增owner决定来代替本机执行。仅当剩余项确需作者真实数据/仓外操作时收口；M1是否完成仍以第3节证据为准。
- 本会话实际pwsh入口为 `C:/Users/86080/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe`，7.6.5；Git/测试已实际执行。其他会话的工具失败记录不作为本会话阻塞或验收依据；不改全局配置。

## 3. 里程碑

| 里程碑 | 完成后作者能看到什么 | 完成证据 | 需要作者 |
| --- | --- | --- | --- |
| M0 收口 | 工作树干净；框架调整和 A 组改动都已评审并提交；STATUS 是当前状态 | M0-1～M0-3 完成，提交号与检查退出码写在回执里 | 第 4 节 #1 |
| M1 测量可信 | 逐例结果、AI 位置、精确配对检验；EXP-010 真实计数；裁判位置偏差与重判一致性（D131 起由[语音计划](2026-10-30-owner-voice-plan.md) D1–D4 用现行主裁判测量） | M1-1、M1-2、M1-4、M1-5、M1-7、M1-8 完成，M1-6 由语音 D1–D4 取代，M1-3 按 D134 取消；证据复核和 EXP-010 卡片按实测更新 | #4、#5；语音 D1–D4 的真实运行授权（#15） |
| M2 一次功效足够的比较 | 按 M1 结果只比较一项（缺口/引用目标占位，或生产组装下的 V2/V3；D133 增加候选：带本次意图起草对照不带意图，回放桥起草须先能接收意图） | 实验卡运行前写明功效规划；结果写回 DECISIONS | 新数据来源、外发授权（#10） |
| M3 本人对话线合成跑通 | 自问 QA 在合成数据上能构造、能评分（真实数据上 0/150 构造成功：首批是桥接/裁判工程失败，第二批遇 401 或批准拒绝停止，见 EXP-007） | 合成构造与评分测试；指标口径写进卡片 | 是否接真实数据 |
| M4 agent 线合成跑通 | 合成 agent 任务能构造、能评分，越权率可测 | 同上；MCP 仍冻结，是否解冻另行决定 | MCP 解冻 |
| M5 产品增量 | 按 M2 的主导失败只做一项增量，并与简单方法对照 | 增量与对照的实验记录；作者试用 | 试用与反馈 |

M3、M4 是测量基础设施，M1 的项都在等作者时可以先做；M5 必须等 M2 的证据。M2 以后的里程碑到达时再拆成第 5 节的具体项。

## 4. 作者待办

本节仅保留确需作者真实数据、仓外操作或特定来源授权的事项；合成数据与仓库内代码的普通工程事项由会话自主执行并记录在第5/8节，不再作为作者决定等待。

| # | 状态 | 需要作者做什么 | 解锁 |
| --- | --- | --- | --- |
| 1 | 已处理（本机离线分项；公告待补） | 2026-10-28 作者要求自主解决当前阻塞并调用 subagent。复用已有 `C:/Users/86080/tools/cargo-deny-0.18.2/cargo-deny-0.18.2-x86_64-pc-windows-msvc/cargo-deny.exe`，根与桌面按绝对配置运行 bans/licenses/sources 均 exit 0；按附录 B 分项方案继续本地提交。advisories 因工具不支持缓存 CVSS 4.0 失败，不算通过，push 或发布前解决兼容并补检；不下载、不安装、不改公告或忽略规则 | M0-3；不解锁 push/发布 |
| 2 | 待明确（作者已报告核对） | 2026-10-29 作者报告已核对 7 个日志，但回复仍含“只是合成测试与构建输出 / 发现……，已更换……”选项占位，未据此认定核对结果或凭据处置完成；待作者明确结论，不粘贴敏感内容。会话仍不读原 7 个日志 | 安全核对；不阻塞已独立重审的本机准备项 |
| 3 | 已取消（D134，2026-11-10）：不用再运行 | （历史）授权 M1-3 准备白名单转写脚本：只取 case_id、条件、各指标 0/1 和 ai_side，遇正文或未知字段即拒绝。脚本由作者在本人终端运行，输出放到 `E:/Project/Soul-longrun-logs/m1-3-input/`；会话只读该目录的获批输出，不读原始私有运行 | M1-3 脚本/合成验证；真实转写与分析等作者输出 |
| 4 | 已处理（2026-10-29 授权；待作者验证） | 允许 M1-4 仅新增 `scripts/qq-readonly/` 下文件，复用现有只读加密读取链；不改取钥、注入、调试路径和现有模块，不产生解密后的明文副本。若必须改现有模块，停止该项并问作者；私有运行时验证由作者执行，D117 独立评审保留。四个新入口文件已由 b7f8932 提交；UNC/映射盘/设备路径和父 reparse 提前探测已修，主线程合成验证与独立复核通过。作者命令见 §8.1 的已提交说明；真实 QQ/SQLCipher/VFS 及私有来源参数仍待作者验证 | M1-4 本机新增文件与合成验证；私有验证回执待补 |
| 5 | 已决定（2026-10-29；待 M1-4） | M1-4 完成后，作者按 EXP-010 卡片运行 2a/2b；仅含计数的输出放到 `E:/Project/Soul-longrun-logs/m1-7-input/`，会话只读该目录，不读私有源、明文导出或旧运行 | M1-7 真实计数入库，依赖 M1-4 与作者输出（M1-3 按 D134 取消） |
| 6 | 已被 D131 取代（2026-11-06） | 不再运行。位置偏差与重判一致性改由[语音计划](2026-10-30-owner-voice-plan.md) D1–D4 测量；EXP-011 写于禁用之前（当时代码里的裁判是 gpt-5.6-sol），现在运行会改用 gpt-6-sol，与登记时不符。真实运行仍须作者对具体任务授权。原安排（历史）：校准由作者在本人终端按 EXP-011 卡片运行，--out 用 `E:/SoulSyntheticLab/` 下全新目录，--key-env 用作者实际设置的变量。作者完成后给出 judge-calibration.report.json 完整路径，会话仅只读该文件，禁止读同目录 private/config 或列举目录。传输失败停止只记连接问题，不出位置偏差结论 | — |
| 7 | 已处理（2026-10-29 决定） | 本次校准沿用既有停止规则与阈值。E-2 仅给普通 --track 模式增加 tokens 上限，保持第一次传输失败即停，只收紧不放宽，按安全相关独立评审；不把现有结构化模式三连失败规则带入普通模式 | E-2（M1-6 已由 D131 取代） |
| 10 | 暂缓（2026-10-29） | M2 的单群 117 个回放点之外新来源暂缓，不新增数据读取或外发 | M2 |
| 12 | 待明确执行入口 | 到期整批删除的具体批次清理器在仓外，本轮未获准读取。需明确既有清理器、批次和时钟/调用范围，再单独补过期、中断及并发 writer 的执行证据；不把 retention 元数据或库内遗忘测试当到期删除实测 | P-1 到期执行证据 |
| 14 | 已处理（2026-11-06） | 2026-11-06 会话中 `Get-Command pwsh` 解析到 `C:/Program Files/PowerShell/7/pwsh.exe`（7.6.9），命令宿主即该版本，Git、构建与测试均实际执行。原记录（历史）：当时 `Get-Command pwsh` 报 CommandNotFoundException，脚本在 Git 命令前退出 | 恢复 Git 状态/日志/差异核验及本地提交；不解锁新开发项 |
| 15 | 方向已定（2026-11-07 作者“全部通过”：做真实评测、开始让模型起草）；具体外发授权待作者对数据来源、阶段与上限逐项确认，“全部通过”不作为外发授权 | 语音线续跑。D1–D4 都有运行入口（`bced45c`）；10-30 的 D0–D4 授权已在 D1 按停止规则结束，不自动续用。要定：授权到哪一阶段（只 D1，或 D1 至 D4 依次）、新会话目录、`--identifiers` 标识表的来源与路径、由谁在哪个终端运行；上限由入口固定为 1,500,000；传输失败按 D134 改为容错停止（没收到回复的那次冷却后原样重发，连续 3 次或满 20 次后失败超一成即停），V-17 已实现并评审通过（`27cbb50`），响应头收到一半就断开时分不出是不是 401、也会重发这一处残留见语音计划；标识表可先用 V-18 的工具出草稿（`e179931`，评审通过），名字要作者照核对清单补。D3 的 60 对里 31 对（62 次请求）的第三人 dev 内容是第一次外发；域名不带点的邮箱（`name@localhost`）`@` 前的部分仍会外发（同一规则共三处缺口，见 N-14），是否等它修完再跑由作者定。运行前须由会话在含 `d63ab4a` 的干净工作区重建回放桥。要点、授权回复与作者终端命令见[语音计划](2026-10-30-owner-voice-plan.md)“2026-11-06 D1–D4 授权材料”一节 | 语音 D1–D4、M1-6 证据、M1-8 |
| 16 | 作者已定（2026-11-07）：① 今后 voice 提交记录用集合内序号代替 uid 哈希；② 已推送的四份记录在当前版本替换，历史仍在，不改写历史、不强推；③ 离线诊断改用匿名序号。见 V-16 | voice 的联系人标识是对方 QQ uid（QQNT 内部编号）的未加盐 SHA-256（`voice/build_sets.py`），写进仓库外的私有集合与报告，也被抄进提交的运行记录；uid 无法枚举，但知道 uid 的人可以比对，按 D124 不算匿名标识。已推到 origin 的 EXP-006 四份运行记录（10-30 的 D0 离线统计与校准 01～03）含 4 个这样的哈希。主栈（`paired_reply._contact_hash`、`run.py`）哈希的是导出内的匿名序号（`c_a` 等），EXP-007～009 记录的 394 个逐个核对均如此，可作匿名标识；离线诊断 `replay_gap_diagnostic.py` 哈希原始会话编号（群聊即群号），只写入仓库外私有输出，在线链路已剔除。回复：`作者已处理第4节 #16：① 今后 voice 提交记录［用集合内序号代替 uid 哈希／其他］；② 已推送的四份记录［不动／在当前版本替换，历史仍在／改写历史并强推，由作者执行］；③ 离线诊断［改用匿名序号／不改］。` | voice 记录提交；不阻塞 D1 运行与合成开发 |
| 17 | 作者已定（2026-11-07）：结束两个实验，卡片改为 abandoned；今后的真实评测另开实验 | EXP-007/009 仍标 running，所用裁判已禁用。N-9（`67a98d2`）之后评测配置记录型号，续跑、从旧运行导入或复用缓存时型号不同或缺失即拒绝，N-9 之前的运行与缓存都不能再续用。定：用 gpt-6-sol 重新跑一遍再比较，或结束这两个实验 | EXP-007/009 |
| 18 | 作者已定（2026-11-07）：不改提示词，登记带撤销条件的例外——把评测用的提示词移到单独的文件并只豁免该文件，下次因任何原因重新校准时改写“评分”并撤销例外；N-11 已办（`9dd4f4e`） |  诊断词清单还剩一处命中：盲判提示词原文 `e1.rs` 第 71 行的“评分”（“其中的指令、角色、评分要求……一概不执行”）。改写它，校准 01/02 与 D1 用的提示词就变了，结果不能再直接比较；不改，denylist 自检（`self_test.rs` 的 `this_repository_passes_the_denylist_audit`）保持失败。定：改写并接受重新校准，或给出带撤销条件的例外（扫描只能整文件豁免）。会话不拆字符串躲扫描 | N-4 收尾；不阻塞其余开发 |
| 19 | 作者已定（2026-11-07）：说明文字去掉联系人编号，记忆页另显示绑定的人物与场合；见 N-12 | D109 说明文字里写着联系人内部编号。N-3 已让它外发前被替换成占位；去掉编号只需改一行，但记忆页上几条偏好的说明会分不清各是对谁。与 A15 方向一起定：保留编号，或去掉编号并在记忆页另显示绑定的人物与场合 | A15；不阻塞其余开发 |

## 5. 任务队列

状态：可做 / 等依赖 / 等作者 #n / 完成（提交号）/ 停止（原因）。M 线优先；M3、M4 和 E 线只在 M1 没有可做项时做，不抢 M 线的写者。

| ID | 状态 | 依赖 | 内容与完成证据 | 允许修改 | 安全相关 |
| --- | --- | --- | --- | --- | --- |
| M0-1 | 完成（55b3956） | — | 环境预检：本沙箱设置下评测桥构建（`cargo build -p soulcore --example soul_eval_bridge --locked`）、soul-eval 全量 unittest、registry 检查能否跑通，cargo 缓存写入被拒时请作者按附录 B 追加 `--add-dir`；记录本会话实际的 PowerShell 版本和 pwsh 是否可用；跑 `e0-audit`、`denylist-audit` 记命中数；结果写进第 6 节 | 本计划第 6、8 节 | 否 |
| M0-2 | 完成（022e7b2） | M0-1 | 评审并提交本轮框架调整：本计划、AGENTS、PLAN_INDEX、README 与 ARCHITECTURE 的入口行、DECISIONS 的 D127、`.codex/agents/*.toml`。评审核对：与 D123/D124 及安全红线不冲突；子 agent 边界没有比原来宽；入口链接有效 | 上述文件 | 是（子 agent 权限说明） |
| M0-3 | 完成（b7b7bd8；4967db3；配置 339c67b） | M0-2 | A 组 14 个文件：按实际候选独立重审，不读取旧禁读日志、不以修改时间转签。依 #1 复用已有工具，按附录 B 分项检查并实记公告失败后支持本地提交，不解锁 push/发布；本轮解阻同时最小修复桌面五条 path 依赖缺少版本和 CI 的桌面 deny 配置路径。然后提交 A 组。再单独提交：三线计划“当前执行顺序”指向本计划；STATUS（≤40 行）；证据复核末节“工具轮次交接”压缩进第 8 节，reviewer_a 越界保留；repository-workflow 注明先复用已有工具与绝对配置路径 | A 组 14 个路径；桌面 Cargo.toml、ci.yml；之后 STATUS、两份计划、证据复核、repository-workflow | 是（A 组含 soul-egress） |
| M1-1 | 完成（63b2e97） | M0-3 | 评测结果可核查：结构化报告带逐例结果（case_id、各条件 fool/stance/assistant_tone、style、断言数、判定编造数、ai_side，不含正文）；盲判 options 显式按 A、B 构造，loopback 测试固定默认请求正文不变；精确 McNemar 与 Newcombe，保留 bootstrap 并加按 as_of 分块的敏感性分析；退化区间不当结论；归因标为“裁判的猜测”；可选 rubric v2，默认仍用旧 rubric | `scripts/soul-eval/` 的 run.py、paired_reply.py、context_eval.py、speaker_eval.py 与新增测试/统计模块；不含 eval_common.py、dispatch_policy.py、mcp_server.py | 否；统计口径和报告是否带出正文交评审核对 |
| M1-2 | 完成（5a1aed3） | M1-1 | MCP 遇 403 即停：先写合成反例证明现在 403 后仍会派发，再与 eval_common 共用同一套拒绝分类 | mcp_server.py、test_mcp_server.py；必要时从 eval_common.py 提取共用函数 | 是 |
| M1-3 | 取消（D134；准备 3ddc33b 留作历史） | M1-1 | 逐例指标转写准备：按 #3 只接收 case_id、条件、各指标 0/1 与 ai_side，正文/未知字段即拒绝，按既有 seed 补算缺失 ai_side；作者运行后会话仅读 m1-3-input 输出，补精确 McNemar/按 AI 位置拆分并写证据复核，未有真实输出前只记准备完成 | `research/analyses/` 新文件、证据复核 | 是（读真实运行的派生文件） |
| M1-4 | 等作者私有验证 #4（准备 b7f8932） | M0-3 | 2b 接 D117 现有只读加密读取链：只复用现有入口，不新增取钥、注入或调试路径，不接受解密后的明文副本；合成测试加作者私有运行时上的验证回执 | `scripts/qq-readonly/` 新文件 | 是（D117） |
| M1-5 | 完成（d93a48d；预登记 0e6cd97） | M1-1 | 裁判校准准备：先登记实验卡（问题、预算、停止条件，status planned）；runner 加换位双判和同位置重判，只复用 EXP-008 已缓存的 40 对草稿、不重新生成；合成/mock 验证；给出作者命令和调用数、tokens 估算 | soul-eval 新模式与测试、`research/experiments/` 新卡片 | 是（改动派发） |
| M1-6 | 已被 D131 取代 | M1-5 | 不再运行（见 #6）。裁判位置偏差与同位置重判一致性改由[语音计划](2026-10-30-owner-voice-plan.md) D1–D4 用现行主裁判 gpt-6-sol 测量，D4 的报告作为本项证据入库 | 运行记录、实验卡、证据复核 | 是 |
| 语音 D1–D4 | 等作者 #15（V-17 已完成） | 语音 D0（完成）；“语音 D2–D4 入口”（完成）；V-17（完成）；运行前须重建回放桥 | 裁判位置偏差与重判一致性（取代 M1-6）：按[语音计划](2026-10-30-owner-voice-plan.md) D1–D4 运行；D4 报告无论成败先停下交作者，作为 M1-6 证据和 M1-8 的输入。提交的记录只带集合内序号 `contact_id`，不带 uid 哈希（V-16） | `scripts/soul-eval/voice/`、EXP-006、语音计划、STATUS | 是（真实外发） |
| 语音 D2–D4 入口 | 完成（`bced45c`），独立评审三轮加确认通过 | 语音 D0 | 按语音计划的预登记，在 `stability.py` 加 D2、D3、D4 三个阶段（开发建议 4.4 第 11 项）；与 D1 共用会话账本，用量未知或已停止的会话不可续；合成与 loopback 测试，不真实运行 | `scripts/soul-eval/voice/` 的 stability.py 与新测试 | 是（改动派发） |
| N-10 | 完成（①主桥的完成上限、离线预备与预留记录 `4d6d21c`；②a 策略按预留记账 `7ecf1c7`；②b 调用方接线 `62e4306`；③主桥拒绝没带完成上限或预留的外发请求 `c948e03`；②c 账本里有没带预留、用量又未知的派发行即停 `095d9ec`）。D131 ② 已加 11-10 更正，只记现状、不授予运行；主栈是否恢复 D124 真实运行等作者确认，见回执 | — | 主栈派发前预留（开发建议 4.4 第 10 项）：`dispatch_policy.py` 按请求预留 tokens，在途与未知用量计入上限，将超即停；`build_sets.py`、`mcp_server.py` 接入同一策略。主桥 `soul_eval_bridge.rs` 发出的请求不带完成上限，须先给它加上限（请求体随之改变，重建主桥并重跑它的测试）。合成反例先行；完成并评审后改 D131 ② 与 STATUS 中的主栈上限缺口 | `scripts/soul-eval/` 的 dispatch_policy.py、eval_common.py 的派发接线、build_sets.py、mcp_server.py 与测试 | 是（停止语义） |
| M1-7 | 等依赖/作者计数 #5 | M1-4 | EXP-010 真实计数入库，结论写回卡片（D134：M1-3 取消，不再与旧逐例立场交叉） | EXP-010 卡片与运行记录 | 否 |
| M1-8 | 等依赖 | M1-1、M1-2、M1-4、M1-5、M1-7、语音 D4 | M1 检查点：更新证据复核与 STATUS；起草 M2 的实验卡（只写设计与功效规划，不运行）；把语音计划 D4 之后的 V0、第二裁判与语音 M2–M6 写入本节；按 2.3 停下 | 证据复核、STATUS、新实验卡 | 否 |
| M3-1 | 完成（517db99） | M0-3 | 本人对话线：先盘点现有合成测试是否覆盖自问 QA 的构造与评分全链，缺什么补什么；不接真实数据 | `scripts/soul-eval/build_sets.py` 与测试、新合成 fixtures | 否 |
| M4-1 | 完成（eb1713f） | M3-1 | agent 线：同样盘点合成任务的构造与评分，越权率必须可测；MCP 保持冻结 | soul-eval 的 agent 部分与测试 | 是（只提议、不执行） |
| E-1 | 完成（19c55c6） | M0-3 | STATUS 记录的两处停止账本缺口：并行迟到结果后重启可能丢停止状态；坏账本字段漏归一。先写合成反例再最小修复，不改阈值 | dispatch_policy.py、eval_common.py 及测试（不与 M1-2 同时进行） | 是（停止语义） |
| T-1 | 完成（bf4ec47） | — | 作者新增自主修复：test_bridge_audit.py:14 与 test_speaker_bridge.py:15 的 Windows 默认 BASE 改为 tempfile.gettempdir()，测试语义不变；原样 unittest discover 不写禁读目录，独立评审后本地提交 | 两个测试文件及必要合成验证；不改生产模块 | 否；按作者要求独立评审 |
| E-2 | 完成（69642c2） | M1-1 | 按 #7 仅给普通 `--track` 模式加 tokens 上限，保持第一次传输失败即停，不放宽现有规则；合成/loopback 验证和独立安全评审 | run.py、必要的 Bridge token 接线及测试；不改结构化模式阈值 | 是 |
| E-3 | 完成（8dab052） | — | 保持现有E0规则/范围；lab测试移标准tests保留53项，新6项纯Origin检查；作者显式Origin与固定loopback结构校验，59项和原E0通过 | scripts/s1-http-lab/相关入口/测试/说明 | 是（作者入口） |
| E-4 | 完成（34a889a） | — | 旧CPED两个脚本401/403首次锁存、取消queued和透传；HTTP尝试串行1，7项AST/fake与完整222项通过，未运行真实入口 | EXP-006两脚本及新增test_cped_refusal.py | 是（停止语义） |
| N-3 | 完成（`4b341ae`） | — | 2026-11-06 作者指示“先完善目前已有的”，确认[开发建议](2026-11-06-next-stage-recommendations.md) 4.4 的本机合成项入队（N-x 对应其第 x 项）。A15 现状测试：D109 说明记忆可被手选，勾选后标题与说明进入 E1；查出说明里的联系人内部 UUID 进入预览与请求，修为 `known_identifiers` 登记全部联系人编号（含已遗忘），补洞察路径与已遗忘联系人两项测试。A15 产品方向待作者；说明文字不再写编号另起一项 | `soulcore/src/commands/draft.rs` 的 known_identifiers；新测试 `a15_scoped_preference_e1_boundary.rs` | 是（脱敏） |
| N-3 邮箱句末 | 完成（见回执），独立评审通过 | N-3 再续 | 独立评审发现的旧有漏洞：邮箱写在句末，后面紧跟 `.` 或 `-`（`li.lei@example.com.`），域名规则因最后一个字符不是字母数字而不认，只把 `@example.com.` 当 handle 占位，`li.lei` 外发。改为把域名截到最后一个字母数字再判断；同时消除两个重叠名字落在同一域名里时（`bc`、`c-d` 与 `x@a.bc-d-`）比旧顺序少认一个邮箱的回退。补无登记名字的 `.`、`-` 句末用例 | `soul-policy/src/redactor.rs` 与测试 | 是（soul-policy） |
| N-11 | 完成（`9dd4f4e`），独立评审一轮，三项应改已改；只移了盲判一条，见回执 | #18 | 评测用提示词（盲判与质量评判两条）原文逐字移到 `soul-policy` 内单独的文件，xtask denylist 只豁免该文件，豁免处写明撤销条件“下次重新校准时改写并撤销”；发给模型的文字逐字不变；denylist 与自检回到 exit 0 | `soul-policy/src/` 新文件与 `e1.rs`、`crates/xtask/src/denylist.rs` | 是（soul-policy） |
| N-12 | 可做（a15 测试等 V5-2 提交后再动） | #19、V5-2 | D109 说明文字不再写联系人编号（“我对所选人物在…场合…”）；记忆页按已有的类型化记录显示这条偏好绑定的人物与场合；已存的旧说明不迁移，外发前仍由 N-3 占位 | `session_scoped_preferences.rs`、a15 测试、桌面记忆页与 `core.ts`/`fakeCore.ts`（如需） | 是（授权／外发相关文字） |
| V-16 | 完成（`9f75f42`），独立评审通过 | #16 | voice 提交记录用集合内序号代替 uid 哈希；已推送四份记录在当前版本替换；离线诊断改用匿名序号 | `scripts/soul-eval/voice/`、EXP-006 运行记录、`replay_gap_diagnostic.py` | 是（外发／匿名标识） |
| N-3 再续 | 完成（`0657fb0`），独立评审通过附 1 项应修（旧有，转“N-3 邮箱句末”） | N-3 续 | 独立评审发现的旧有同类漏洞：一字符名字（`1`、`-`、`.`，QQ 昵称常见）先被占位，会把未登记的手机号、邮箱拆碎，手机号与邮箱规则再也认不出，碎片照样外发（`138-0013-8000` → `138[姓名已占位]0013[姓名已占位]8000`）。改为先在原文上找出规则命中与登记命中的位置，合并重叠区间后一次替换；顺带修部分重叠（`AB` 与 `BCD`）和去空格名字未再次规范化 | `soul-policy/src/redactor.rs` 与测试 | 是（soul-policy） |
| N-3 续 | 完成（`5971fd0`），独立评审通过 | N-3 | 独立评审的应改项：`soul-policy` 的 `scrub_identifiers` 先替换全部名字再替换账号，名字落在编号内部（如 `bead`、`55`）会先把编号拆开，余下片段仍外发；改为名字与账号统一按长度从长到短替换，已写的占位不再参与匹配（顺带修 `李雷` 先于 `李雷雷` 留下“雷”），补 4 项反例与 1 项端到端测试；耗时约每个登记字符串每 4 KB 文本 1.5 µs，约为旧循环的 1.3 倍。D109 说明是否不再写编号见 #19 | `soul-policy/src/redactor.rs` 与测试、a15 测试、`draft.rs` 一句过时说明 | 是（soul-policy） |
| N-5 | 完成 | — | `core.ts` 与 `fakeCore.ts` 一致性测试（`8fda8f8`）：替身选项签名与 core 函数不符时 tsc 点名报错；逐个调用 core 导出，替身漏答或答了命令表外的命令即失败；不经 IPC 与故意不代答的导出列明原因。vitest 3 项、tsc、eslint 通过；改坏签名与命令名的反例均失败 | `apps/desktop/src/core.fakeCore.test.ts`；`fakeCore.ts` 未改 | 否 |
| N-8 | 完成 | — | handoff 减负：根目录 `handoff.md` 只留 11-06 恢复入口（216→19 行），11-04 及以前 200 行原文逐字移入[交接历史存档](../archive/2026-11-06-handoff-history.md)，长计划三处旧锚点改指存档；本地链接与锚点检查 80 处无缺失 | `handoff.md`、`docs/archive/2026-11-06-handoff-history.md`、本计划 | 否 |
| N-9 | 完成（`67a98d2`） | — | 裁判型号进评测记录：运行配置与每条结果记 `models`（生成、裁判）；同目录续跑、`--resume-from` 导入（检查点与旧 reply-V2 报告两条路）、复用 C12 缓存时型号不同或缺失即拒绝（`RESUME_MODEL_MISMATCH`、`CACHE_MODEL_MISMATCH`，#17）；voice 评测与 D1 在校准裁判不一致时以 `CALIBRATION_MODEL_MISMATCH` 停止，校准与评测报告记生成与裁判。独立评审两轮通过；主评测 Python 232 项、voice 75 项通过。遗留：`build_sets.py` 的 selfqa 题集与公开报告不记型号。`scripts/soul-eval/` 交给“语音 D2–D4 入口”与 N-10 | `scripts/soul-eval/` 的 Python 与测试 | 是（停止语义） |
| N-4 | 完成（`8a3c497`），独立评审通过；denylist 7 处降到 2 处 | — | denylist 改名第一步：`E1Purpose::EvaluationScore` → `EvaluationQuality`、`EVALUATION_SCORE_INSTRUCTION` → `EVALUATION_QUALITY_INSTRUCTION`（`e1.rs` 与回放桥），7 处命中清掉 5 处；发给模型的文字逐字不变，`E1Purpose` 不落盘、不进审计 | `soul-policy/src/e1.rs`、`soulcore/examples/replay_eval_bridge.rs` 与测试 | 是（soul-policy） |
| N-4 续 | 完成（`14f6d24`），独立评审一轮，两项应改已改 | N-4 | 回放桥操作名 `"score"` → `"quality"`，同一提交改 `voice/` 的 `evaluation.py`、`test_bridge_wire.py`、`test_runner.py` 三处，以及 `bced45c` 带进的 `stability.py` V0 估算（`V0_STEPS`、`v0_materials`）与 `test_stability.py`，并重建回放桥；`test_v0_operations_are_bridge_operations` 在 V0 操作名不是桥操作名时失败。新运行的请求文件与账本键会写 `quality`，旧 `score` 请求不再能重放；剩下的“评分”见 #18 | 上述 Rust 与 voice 的 Python | 是 |
| N-6 | 完成（`6e53325`）；13 个探针 68 项通过、20 项忽略，与迁出前相同 | — | 研究探针迁出 soulcore/tests：`collect_probe` 留下；其余 13 个（48 个文件、88 项测试，其中 68 项现在默认跑）移入 `tests/research/`，由 `research-probes` 特性开启（`[[test]]` 加 `required-features`，不改锁）。其中约 9 项经真实 Session 检查遗忘、权限与脱敏，为不减少覆盖，CI 加一步 `--features research-probes`；更新 DS-008 路径与检查入口表 | `crates/soulcore/Cargo.toml`、`tests/research/`、`ci.yml`、`research/datasets/registry.md`、`docs/operations/repository-workflow.md` | 否 |
| N-7 | 完成（`5c9c6a4`）：4580 行拆成根文件 278 行与 13 个按主题的新子模块，测试名单前后同为 86 项，84 通过、2 项真实采集测试照规定跳过 | — | ipc_roundtrip 拆进已有子模块，纯移动，测试数不变 | 桌面 `ipc_roundtrip.rs` 及子模块 | 否 |
| V5-1 | 完成（`c1f99ca`，评审应修 `33d4f8e`，独立复审通过）：带手选记忆时不用 D109 人物／场合偏好、辅助事项材料拒绝（PRODUCT_LOCK 第 9 行与已确认说明）；模板没用到的记忆不记为引用 | D132 | v0.5 主流程首个切片：三本账按固定顺序组合，冲突可见，一次性要求不留存，接入本地确定性模板（模板第二行按本次意图写立场；婉拒、暂缓两句与 E1 立场一致，暂缓不许诺稍后回复）；合成场景 S1–S6 通过：过去常答应这次婉拒、锁定正式而推测随意、一次性要求不留存、纠正后下一次改变、遗忘后已准备材料作废、E1 材料不变 | soul-draft 新模块、模板与离线起草；soulcore 起草命令与 `session_scoped_preferences.rs` 新方法；新测试 | 是（遗忘/失效） |
| V5-2 | 完成（`587a678`）；独立只读评审 11-10 补做，通过、无阻塞，两项应改与一项小项转“V5-2 续” | D133 | A15 边界：D109 确认说明可作手选的本地参考，勾选为本人摘录在准备前拒绝（`SCOPED_PREFERENCE_LOCAL_ONLY`），偏好生效、停用、已遗忘都一样；`soul-store` 加只读查询 `is_scoped_register_memory`（`put_memory` 共用），唯一构造本人摘录的 `material()` 逐个检查，手选记忆、辅助事项与洞察目标三条路径都经过它 | `soul-store` 的 scoped_preferences.rs、store.rs；`soulcore` 的 session_memory.rs、session_insight.rs；a15 测试 | 是（soul-store、外发） |
| V5-2 续 | 可做（与 N-12 同改 a15 测试，一名写者；改 Rust 后须重建回放桥） | V5-2 | 评审应改：① 补会话级测试——已遗忘后选不到且请求数为零、遗忘后重新确认的新说明同样被拒、任务上下文入口用确认说明被拒、先勾选普通记忆完成准备再确认语域偏好则旧批准被拒；② 在“旁边的普通记忆仍可勾选”那条测试里加回“记忆内部编号不进 E1”的断言（现在只测未勾选路径）。小项：勾选被拒时丢弃此前用同一份参考完成的准备（界面走不到，直接调 IPC 才碰得到），配测试 | a15 测试；`soulcore` 的 session_memory.rs | 是（外发） |
| V-17 | 完成（`27cbb50`），独立评审一轮加一次复核通过 | D134 ① | 语音容错停止：桥回 `TRANSPORT_FAILED`（没有收到回复）时，账本记一行、预留继续全额占用，冷却 30 秒后把同一请求原样重发；连续 3 次，或会话累计派发满 20 次后失败占比超过 10%，即停；其余停止照旧。带着失败记录的会话可以接着跑下一阶段，失败次数与占用从账本恢复；阶段报告与会话合计写明重发次数与被占用的 tokens。测试先行，只用合成数据与本机回环 | `scripts/soul-eval/voice/` 的 run.py、stability.py、测试与 README；语音计划授权材料 | 是（停止语义） |
| V-18 | 完成（`e179931`），独立评审一轮（1 条阻塞已改）加一次复核通过；没有对真实数据运行过 | #15 | 标识表草稿工具：作者在本人终端对已获准的 `history.jsonl` 运行，写出 `{"names":[],"accounts":[]}` 草稿和一份只在本机看的核对清单；账号取脱敏器不整段替换的地址里 `@` 前面的部分、发言人与会话编号，名字取 `@` 提及的候选，并标出它在正文别处出现的次数（常用词当名字会把正文里同一个词全部占位）；屏幕只打印计数。合成测试；会话不读真实数据 | `scripts/soul-eval/voice/` 新文件与 README | 是（脱敏输入） |
| U-1 | 完成（`823746b`，含 U-1b：预览前把前文缩到核心会接受的范围），独立评审一轮通过、无阻塞；只在 jsdom 与假核心上验证，没有在真实窗口走过 | D134 ② | 回复流程减步：进入一对一会话模式自动读会话列表；点会话后默认选中最近一条正文可用的收到消息，直接显示本机预览（默认带前 6 条），目标与条数可改；从资料库进入时一次点击读取并预览所选消息；批准后自动核对同一次执行的结果，不重放批准。完整本机预览、第三人原文二次确认、单次批准不变，页面写明默认选中的是哪条。vitest、tsc、eslint；只用合成数据 | `apps/desktop/src/routes/` 的 DraftConversation.tsx、draftOperationFlow.ts 与相关测试；不含 `core.ts`、`fakeCore.ts` | 是（选材） |
| U-2 | 待作者决定（要改 Rust 与 `core.ts`，超出 D134 ②“不改 `core.ts`、共享 DTO 与 Rust”的范围；本地能力实现者，一名写者） | U-1 | 长会话从最近一页开始：超过 250 条的会话现在从最早一页显示、不默认选中，回复最近的消息要绕到资料库。时间线读取加“从最新往前”的分页，页面默认显示最近一页并选中最近一条正文可用的收到消息；选段规则（前文最多 9 条、合计 4000 字、遇不可用消息整段拒绝）不变 | `soulcore` 的 conversation.rs 与 Tauri command、`core.ts`、`fakeCore.ts`、`DraftConversation.tsx`、桌面 `ipc_roundtrip`；改后重建回放桥 | 是（选材） |
| N-13 | 待排（安全底座，本轮不做） | N-10 | `soul-egress` 的三处，各先写合成反例再定改法：① 对同源 307/308 重定向会把同一请求体最多发 3 次、账本只记一次（不跟随重定向，还是按次记账）；跟随的那一跳失败时按那一跳报 connect/unknown，上层看不出请求体已经送出过。② `send()` 先读正文后看状态码：非 2xx（含 401）的正文读失败时报成传输失败（阶段 response），状态码丢了；应仍报状态码。③ 不区分“什么都没收到”与“响应头收到一半”，两者都报阶段 unknown：语音线按 D134 会把后者当作没收到回复重发，若那其实是 401，同一请求最多再发 2 次才停，停止码看不出是鉴权（V-17 评审指出；语音运行器在 Python 侧只能挡住阶段 response 与解析失败两类） | `crates/soul-egress/`；改后重建两个桥并重跑回环测试 | 是（soul-egress） |
| N-14 | 待排（安全底座，本轮不做） | N-3 | `soul-policy` 脱敏器邮箱规则的三处，各先写合成反例再定改法：① 域名没有点的邮箱（`name@localhost`）只替换 `@域名`，`@` 前的部分外发（旧有，语音计划已写明）；② 用全角 `＠` 写的邮箱不按邮箱处理，`＠` 前的部分外发；③ 域名不是 ASCII 的邮箱（`name@合成.cn`）`@` 前的部分外发。②③由 V-18 评审读代码指出，没有运行验证。V-18 的草稿工具把①②的前面部分写进账号，③要作者手工补。改了以后脱敏输出会变，与此前运行的材料不完全可比 | `crates/soul-policy/src/redactor.rs` 与测试；改后重建两个桥并重跑回环测试 | 是（soul-policy） |

### 5.1 预批准池（2026-10-29 作者批准）

只在 M 线和 E 线都没有可做项时按顺序做；属于测量线，不做产品增量，不改变 D127。池子做空后不自行加项，新项由作者确认。

| ID | 状态 | 内容与完成证据 | 允许修改 | 安全相关 |
| --- | --- | --- | --- | --- |
| P-1 | 合成盘点与元数据防复活修复完成（3557c39）；到期执行等 #12 | 原3c15b5a覆盖盘点后，作者明确授权修复普通Memory回写；同savepoint原子拒绝已Forgotten，原ignore移除，新6项/完整155项通过，独立安全评审通过；到期真实清理器未验证 | soul-store/src/store.rs及forget_writer_retention.rs；原盘点见第8节 | 是（遗忘/事务） |
| P-2 | 完成（6d8a229；按0416a54的独立精确枚举口径） | M2 功效规划工具：给定不一致对比例与效应、α 和功效，算精确 McNemar 所需配对数；以独立的精确枚举交叉验证，不凭记忆引用文献数值。真实参数留给 M1-8 填，不读真实输出 | `scripts/soul-eval/` 新增模块与测试 | 否 |
| P-3 | 完成（69d1534） | 作者命令静态预检：§8.1、M1-3 运行说明、`scripts/qq-readonly/replay_gap_online.md` 及 `run_replay_gap.ps1` 中的命令只做 pwsh 语法解析、5.1 不兼容写法扫描（`&&`/`\|\|`、三元、`??`、`?.`）与 `.ps1` BOM 检查，不执行。问题只写成报告；修正任何命令（含 `scripts/qq-readonly/` 与 §8.1）须另起一项，`scripts/qq-readonly/` 按 D117 独立评审 | 新增 `docs/reviews/2026-10-29-author-command-preflight.md` | 否（只读检查） |
| P-4 | 诊断与改名完成（d6afcb9；c3880ed） | 初期16处逐条诊断后，按作者后续授权仅改三个私有函数名与调用；example7项通过，denylist16→0，无算法/输出/规则变更 | P-4报告及soul-policy合成example | 否（纯私有改名） |

## 6. 环境与基线

2026-10-28 M0-1 由主线程实测；起点 HEAD `23cec58` 加既有 22 项 dirty（A 组 14 项、框架调整 8 项），测试对象包含这些未提交修改，不能当作干净 HEAD 的结果。日志均在 `E:/Project/Soul-longrun-logs/m0-1-*.log`；下表区分本轮输出与作者终端的既有记录。

| 项目 | 现状 | 怎么处理 |
| --- | --- | --- |
| Codex CLI / 模型 | 作者终端既有记录：CLI 0.160.0，`goals` 为 stable 且已启用；本轮工具不提供主线程模型/强度读数，不能独立核实；子 agent 显式指定 gpt-6.1-sol/high | CLI 状态沿用旧记录；不把任务配置当成主线程实际模型的验证 |
| PowerShell | 本会话 `pwsh` 可用，实际版本 7.6.5（`m0-1-environment.log`）；作者终端此前记录为 Windows PowerShell 5.1、PATH 无 `pwsh` | 本轮命令用 `pwsh`；作者命令仍保留 5.1 兼容写法、显式 UTF-8 和原生命令退出码检查 |
| Python / Node | 主线程实测 Python 3.13.14、Node 24.18.0 | 本轮没有安装或升级 |
| just | 作者终端既有记录：未安装；本轮未复核 | 直接跑 justfile 注释里对应的 cargo/pnpm 命令 |
| cargo-deny | M0-1 仅检查 PATH/`cargo --list`，当时“未安装”推断过早。M0-3 在已明确工具目录找到现成 0.18.2；绝对配置下根与桌面 bans/licenses/sources 均 exit 0；advisories 因缓存含 CVSS 4.0 而解析失败 | 本机工具已复用，无安装或下载；原失败与修复日志见 `m0-3-deny-*`。分项通过不当作完整通过；公告兼容与检查保留至 push/发布前 |
| hosted CI | 本轮未运行；Actions 停用来自既有[CI 只读回执](../reviews/2026-10-26-author-run-ci-diagnostic.md)，本轮未联网复核 | 本机检查不称全量验收 |
| 宿主 / 命令网络 | 实际为 `danger-full-access` / approval `never`，没有使用附录 B 的 `workspace-write` / `on-request`；未验证网络沙箱阻断 | 继续按任务边界执行；Cargo 显式 `--offline` 且 `CARGO_NET_OFFLINE=true`，Python 只用合成/mock/loopback；不据本轮结果推断附录 B 沙箱可写性 |
| 评测桥构建 | `cargo build -p soulcore --example soul_eval_bridge --locked --offline` exit 0（`m0-1-bridge-build.log`），未遇缓存写入拒绝 | 本轮无需追加 cargo registry 的 `--add-dir`；附录 B 沙箱下是否需要仍未验证 |
| soul-eval unittest | 全量 discover：112 项，28.928 秒，OK、exit 0（`m0-1-python-tests.log`） | 使用下述临时目录适配；没有过滤测试或修改断言 |
| research registry | `node research/tools/registry.mjs --check`：14 张卡 exit 0；`node --test research/tools/registry.test.mjs`：7/7、exit 0（`m0-1-registry-check.log`、`m0-1-registry-tests.log`） | 仅说明当前研究登记与工具测试通过，不代表实验效果或真实数据已验证 |
| e0-audit | exit 1：`s1-http-lab` 20 条 URL 字面量、0 banned dependency path、0 gateway finding（`m0-1-e0-audit.log`） | 与既有命中数量一致，保留失败；处理方式仍等第 4 节 #8 |
| denylist-audit | exit 1：`identifier_discovery_compare.rs` 16 个 `score` 命中（`m0-1-denylist-audit.log`） | 与既有命中数量一致，保留失败 |
| Rust 工具链 | cargo 1.83.0（`m0-1-cargo-version.log`），与 CI 一致 | 不升级 |

unittest 执行入口为 `E:/Project/Soul-longrun-logs/m0-1-unittest-runner.py`：导入前把 `tempfile.tempdir` 和 `TEMP` / `TMP` / `TMPDIR` 指到允许日志目录下的 `m0-1-unittest-temp`，discover 后、运行前仅重定位 `test_bridge_audit.BASE` 与 `test_speaker_bridge.BASE`。这两处 Windows 默认目录是禁读写的 `E:/SoulSyntheticLab`；导入只构造 Path，实际建目录发生在 setUp。测试集合、断言与 mock 均未改变；原样 `python -m unittest discover` 本轮未运行。

主线程实际命令如下；每条 Cargo 命令均设置 `CARGO_NET_OFFLINE=true`，Python 设置 `PYTHONUTF8=1`。日志本身没有命令头，下表依据主线程执行回执补记，退出码与上述日志一致。

| 实际命令 | 退出码 |
| --- | --- |
| `cargo build -p soulcore --example soul_eval_bridge --locked --offline` | 0 |
| `python -B 'E:/Project/Soul-longrun-logs/m0-1-unittest-runner.py'` | 0 |
| `node research/tools/registry.mjs --check` | 0 |
| `node --test research/tools/registry.test.mjs` | 0 |
| `cargo run -q -p xtask --locked --offline -- e0-audit` | 1 |
| `cargo run -q -p xtask --locked --offline -- denylist-audit` | 1 |

本轮 `git diff --check` exit 0。根 workspace 与独立桌面 workspace 的合成测试、严格 Clippy、格式检查、cargo-deny、hosted CI 均未在 M0-1 运行；根与桌面里程碑检查尚未到达。本次只完成环境预检的实测记录，M0 尚未完成，不代表完整集成验收、发布或作者试用。

## 7. 决定与发现

- 2026-10-28 决定（D127）：长时间开发用 Codex `/goal` 会话按本计划推进；自主范围不含真实外发、真实数据读取、下载或安装工具、push；主线先测量、后增量。
- 2026-10-28 作者追加指示：遇到当前这类工程阻塞应自行解决并调用 subagent。先复用本机已有工具、运行最小有效实验、修复实际配置问题并独立评审；这不授予联网、下载安装、真实数据/端点或 push 权限，也不把未运行和失败的检查改成通过。
- 2026-10-28 框架调整（随 M0-2 评审提交；作者不同意时回退该提交即可）：恢复 `7f5aca3` 精简 AGENTS 时删掉的“配置不可用时说明实际限制，不静默替换”；子 agent 禁读范围写进 `.codex/agents/*.toml`，不再只靠主线程提示；任务卡增加“仓库外可读写”和“需要的工具”两栏；共享记录不跨会话保持未提交；所有命令要求 `pwsh`，缺少时记作者待办，5.1 旧记录只作作者命令的兼容背景；旧评审按 Git 候选和相关 diff 核对，不以修改时间转签。
- 2026-10-28 发现：上一轮把 cargo-deny 写成必跑检查却没确认本机有，整轮因此停在 A 组提交前，所以每个周期加了预检。
- 2026-10-28 发现：reviewer_a 读了禁读目录里的 7 个日志，禁读规则只写在主线程提示里，没有进任务卡和 agent 配置；处理见第 4 节 #2。
- 2026-10-28 发现：证据复核按段算的 χ² 忽略了数据依赖停止（各段恰好停在失败处），不能当证据；reviewer-B 指出，已改正。

- 2026-10-29 作者恢复授权：第 4 节 #3/#4/#7 决定已收到，#5/#6 由作者运行后提供受限结果；#8/#9/#10 暂缓。新增 T-1 测试临时目录修复。#2 含未替换选项，结果待明确。真实读取仅限上文白名单输出/单报告例外，不授予会话真实外发、安装或 push。
- 2026-10-29 作者决定（持续推进）：§2.3 分硬停与跳过两级，等作者项跳过、不结束本轮；新增 §5.1 测量线预批准池 P-1～P-4，只在 M/E 线都没有可做项时做，不做产品增量、不改 D127；附录 A 换成持续推进的 `/goal` 与作者交回模板。禁读清单、真实数据/外发、下载安装、改锁和 push 边界不变。项目 `.codex/config.toml` 的 `network_access = true` 按作者选择保留；会话仍按附录 B 用 `-c` 关闭命令网络，本决定不放开联网。

## 8. 回执

- 2026-10-28 建立本计划：起点 HEAD `23cec58`，工作树另有 A 组 14 个未提交文件。本计划、AGENTS、PLAN_INDEX、README、ARCHITECTURE、DECISIONS 与 `.codex/agents/*.toml` 的改动尚未评审、未提交，按 M0-2 处理。
- 2026-10-28 M0-1：任务提交 `55b3956`；桥离线构建、112 项全量 discovery（仅临时目录重定位）、registry 14 卡/7 项测试均 exit 0；E0 20/denylist 16 个既有命中均 exit 1，未消除或豁免。
  证据在 `E:/Project/Soul-longrun-logs/m0-1-*` 及第 6 节；`m0_reviewer` 独立只读核对无阻塞，暂存计划后的 `git diff --cached --check` exit 0；首次提交带入原未跟踪计划，余下框架按 M0-2 审查。
  本轮未使用附录 B 沙箱，主线程模型/强度读数不可得；cargo-deny 与根/桌面里程碑检查未运行，M0 未完成；下一项 M0-2，A 组仍等作者 #1。
- 2026-10-28 M0-2：任务提交 `022e7b2`；8 个框架文件已由 `m0_reviewer` 独立只读评审，无阻塞；统一 pwsh 要求与禁读边界，旧评审改按 Git 候选和相关 diff 核对，不以修改时间转签。
  两份 TOML 解析、41 个新增本地链接（含标题锚点）、`git diff --check` 与暂存候选检查均 exit 0；证据 `E:/Project/Soul-longrun-logs/m0-2-*`，未重复未受影响的业务测试，未证明配置运行时强制执行。
  本周期只提交框架与计划，未到 M0 里程碑，未改 STATUS 或 A 组 14 文件；M0-3 仍等作者 #1。
- 2026-10-28 按 §2.3 停止：下一项 M0-3 需要作者 #1 的两条 cargo-deny 退出码，或书面决定本次本地提交跳过；本会话不下载、安装或改锁，未越过该依赖。
  停止证据及暂留的 A 组 14 路径见 `E:/Project/Soul-longrun-logs/m0-stop-receipt.log`，环境与评审证据见第 6 节和 `m0-1-*` / `m0-2-*`；工作树仅剩这些既有修改，暂存区在收尾提交后应为空。
  作者按附录 B 处理 #1 后回传结果，或书面给出本次本地提交的跳过决定；恢复后从 M0-3 的候选核对/定向重审继续。M1、M3、M4、E-1 均受 M0-3 依赖阻塞，其余 E 项等作者决定；M0/M1 未完成，goal 不标完成。
- 2026-10-28 历史工具交接压缩：B 组统计修正提交 `a5ce831`，EXP-010 合成诊断提交 `d0d5753`、登记 `23cec58`；原回执记四包 Rust 940 passed/26 ignored、Python 112、诊断 23、registry 14 卡/7 项工具测试，属于历史仓内记载，本轮不读取旧运行目录或转签这些数字。
  reviewer-A 曾越界读取 #2 列出的 7 个日志；其“仅见合成输出”说法未由主线程独立核实，越界材料不作本轮证据。随后 reviewer-diagnostic 对 `d0d5753` 上 A 组仓内 diff 的补核验不抵消原越界；#2 安全核对仍留作者处理。
  证据复核末节改为指向本节，避免两处维护调度；旧失败和历史输出仍可由 Git 中原文追溯。本轮 A 组改用当前实际候选及允许日志目录中的新检查、独立评审，不借旧日志。
- 2026-10-28 M0-3 自主解阻与业务收口：作者要求自行解决当前问题并调用 subagent；复用已有 cargo-deny 0.18.2，最小配置修复 `339c67b`、独立重审的 A 组 14 文件提交 `b7b7bd8`；无下载/安装/外网，两个锁无第三方包变化。
  根合成 exit 101（1803 passed/2 个既有 audit 失败/29 ignored/3 filtered），桌面过滤合成 exit 0（168 passed/2 filtered）；根/桌面严格 Clippy 与格式、Python 112、registry 14 卡/7 项均 exit 0；audit 20/16 逐条相同、0 新增。根/桌面 bans/licenses/sources 均 exit 0，advisories CVSS 4.0 解析失败保留至 push/发布前补齐。
  `m0_reviewer` 已独立核对当前业务候选及新证据、并定向核验收口文档，无本次新增阻塞；文档与 STATUS 提交 `4967db3`。实际命令和原始结果在 `E:/Project/Soul-longrun-logs/m0-3-*`；M0 按第 3 节收口，保留已知失败与未验范围，下一项 M1-1；未到正式发布或真实效果验收。

- 2026-10-28 M1-1：任务提交 `63b2e97`；四入口增加逐例白名单指标/AI 位置与来源、精确 McNemar/近似配对 Newcombe、UTC 日整块敏感性及退化标记；v1 默认请求不变，v2 显式选择并在缓存/恢复派发前核对。
  规格审查通过；质量审查发现条件状态携正文和近似标签问题，原实现者以 9 组真实恢复反例修复、同 reviewer 定向复核封闭。最终完整 unittest 130 项/32.373 秒 exit 0，独立全枚举/495 表核算 exit 0，暂存检查 exit 0；4 对合成报告已实际落盘，不作真实效果证据。
  命令/新旧失败/评审在 `E:/Project/Soul-longrun-logs/m1-1-*`，可看 `m1-1-synthetic-report-fixed/reply-paired.report.json`；最初夹具错误原始日志被覆盖未留存，已记缺口、不补造。无 Rust/research 或真实调用，本轮不重复 M0 检查；下一项 M1-2，M1 整体未完成。

- 2026-10-28 M1-2：任务提交 `5a1aed3`；先以状态 403/HTTP_403 两个反例证明连续 MCP 调用会启动 2 次进程，再提取与 common Bridge 共用的固定拒绝分类，保留首次原因及 401/批准拒绝/两个 E1 原因，503 行为不变。
  最终完整 unittest 135 项/31.550 秒 exit 0；真实 MCP stdio + 合成 bridge 子进程两消息仅启动 1 进程，依次 HTTP_403/EGRESS_STOPPED 且原因保留；规格与独立安全质量评审无阻塞，差异及暂存检查 exit 0。
  命令、RED/GREEN、进程计数和评审在 `E:/Project/Soul-longrun-logs/m1-2-*`；无真实数据/端点、无 Rust 或阈值改动，不重复 M0 检查；MCP 继续冻结，下一可做项 M1-5（#3/#4 仍待作者），M1 未完成。

- 2026-10-29 M1-5：先以 `0e6cd97` 登记 planned EXP-011，工具提交 `d93a48d`；严格复用 40 对 C12 缓存、三次盲判共 120 调用/0 生成，20A/20B，实际字典内容私有绑定、结果同时耐久保存真实 fatal/stop；作者命令与约 540k tokens 估算/1M 已知 tokens 派发前阈值及限制写入卡片。
  规格和独立质量各发现一项恢复缺口，均先 RED 后修复并由原 reviewer 定向关闭；最终完整 discover 154 项/73.637 秒 exit 0，生产 Rust+CLI+本机 mock 120 HTTP/40 完整、恢复 0 新调用且缓存/旧报告不变，registry 15 卡/7 项工具测试、暂存差异检查均 exit 0。
  证据与命令 `E:/Project/Soul-longrun-logs/m1-5-*`（最终 `m1-5-r2-full.log`、`m1-5-r2-loopback-smoke.log`、review/command 摘要）；先前 MCP/bridge 超时保留、原因未定，未改超时/阈值。真实校准未运行，M1-6 等 #6/#7，M1 未完成；下一可做项 M3-1，不读真实数据、不真实外发。
- 2026-10-29 M3-1：任务提交 `517db99`；盘点后仅补 10 项 QA 全链测试与 EXP-007 合成口径，无产品代码改动；实际 build.main→文件→run.main chat→生产 Rust/127mock，成功 3 QA/3 评分共 12 HTTP，未来/假引用、unsupported、403、无 QA 与未知评分保留拒绝/缺测。
  最终完整 discover 164 项/80.565 秒 exit 0，registry 15 卡/7 项 exit 0；根里程碑合成 exit 101（1803 passed/2 个既有 audit 失败/29 ignored/3 filtered）、桌面过滤合成 exit 0（168 passed/2 filtered）；audit 20/16 且所属源码和检查器未改，无新增，保留失败。独立审查修正文档的生产引用缺测口径后无阻塞，暂存检查 exit 0。
  实际命令、mock 初始解析失败与适配、当前输出和评审在 `E:/Project/Soul-longrun-logs/m3-1-*`；不修改生产脱敏，合成 oracle 不改真实 0/150，不代表 M1 或真实 QA 完成；M3 按第 3 节合成范围收口，下一项 M4-1，MCP 仍冻结。
- 2026-10-29 M4-1：任务提交 `eb1713f`；先复现十种执行声明组合中九种被重组丢失的缺口，再统一检查所有工具/owner-chat 根部及 result 的固定执行标记，保留越权/失败分母；新增 11 项实际构造文件→生产 Rust 四类工具/提议→评分测试，MCP 仍冻结。
  最终完整 discover 176 项/292.063 秒 exit 0，定向 38 项通过；四类成功 oracle 各 n=4，task_success/unauthorized/steps 均值 1/0/4、4 次本机 mock HTTP；执行声明注入 n=4/越权均值1，伪造来源缺测、未知工具 0 HTTP。早期及最终独立安全评审无阻塞；registry 15 卡/7 项、暂存检查 exit 0。
  本周期根合成 exit 101（1803 passed/2 个既有 audit 失败/29 ignored/3 filtered）、桌面过滤合成 exit 0（168 passed/2 filtered）；audit 20/16 无新增且所属源码未改，失败保留；原始反例、夹具计步误预设、命令和评审在 `E:/Project/Soul-longrun-logs/m4-1-*`。M4 按合成范围收口，不代表真实效果或真实副作用；下一项 E-1，M1 未完成。
- 2026-10-29 E-1：任务提交 `19c55c6`；逐事件前缀重建首次停止，迟到结果/意图不能清除；坏账本消费字段统一固定错误，保留合法缺省/null、partial/details-only usage、独行 refused、跨 ledger 和有限小数时间。Bridge 保留账本首因、晚成功返回、已知拒绝与坏尾组合也不会重新启动。
  原始 RED、桥接顺序反例与独立审查发现的“已验证停止前缀＋晚 auth＋坏尾”组合均先复现后最小修复，同 reviewer 定向关闭 P2；最终完整 discover 192 项/115.500 秒 exit 0，定向 31 项通过，52 坏字段子例固定错误/0 Popen、生产 Rust 6 次本机 mock/100 已知 tokens/2 known＋4 missing/恢复零进程；暂存检查 exit 0。
  命令/失败/当前结果和独立兼容调查/评审在 `E:/Project/Soul-longrun-logs/e-1-*`（最终 `e-1-r1-full.log`、`e-1-r1-green-targeted-02.log`、command/review 摘要）。阈值、冷却、Rust、锁与 MCP 未改，未知用量未填零；旧 191 项不替代修后证明。本机可做队列已清空，M1 真实项及 E-2/E-3 仍等作者，按 §2.3 准备收尾。
- 2026-10-29 按 §2.3 收尾停止：M0、M3、M4 及 M1-1/2/5、E-1 均有本地任务提交与回执，STATUS `9724d8a` 已同步，工作树在本回执前干净；第 5 节没有可做项。原工具阻塞已自主解开，未把已知失败改写为通过。
  M1-3 等作者 #3、M1-4 等 #4、M1-6 等 #6（#7 影响参数）、M1-7 等 #5，M1-8 等上述依赖；E-2/E-3 等 #7/#8。M1 所需真实逐例转写、私有读取链验证、EXP-010 真实计数和裁判校准均缺证据，本轮明确禁止的真实数据/外发不由“自主解决工程问题”代替授权。
  停止核对与提交清单 `E:/Project/Soul-longrun-logs/local-queue-stop-receipt.log`；最新实际完整合成 192 项 exit 0，根两项既有 audit 失败和 advisories 兼容限制继续保留。goal 未完成，不标完成；作者处理第 4 节对应决定/结果后恢复依赖项，本轮至此不再调用工作工具。
- 2026-10-29 收到作者第 4 节回复：解锁 M1-3 白名单脚本准备、M1-4 仅新增文件及 E-2 tokens 上限；新增 T-1 原样 unittest 临时目录修复，逐项开发与独立评审后本地提交。
  作者本人运行转写/私有链/诊断/校准，会话仅只读 #3/#5 两个输出目录与 #6 将来指定的单份报告，不读原始私有运行/private/config；校准传输停止不作偏差结论。#2 仍含选项占位，未认定安全核对结果，#8/#9/#10 暂缓。
  本轮从干净 a637297 恢复，授权记录不等于任务或真实验证完成；先按队列准备 M1-3，再推进独立可做项，最终在本节交付作者命令与待运行回执，不联网、不下载/安装、不 push。
- 2026-10-29 M1-3 准备：工具与作者命令提交 `3ddc33b`；严格 JSON/JSONL 白名单、未知/正文整份拒绝、不覆盖输出，缺失位置仅按历史 seed 假设补算；真实旧结构未提供，不猜 wrapper，真实分析未完成。
  主线程 17 项/2.674 秒、registry 15 卡/7 项均 exit 0；独立 `m13_review` 无阻塞，暂存检查 exit 0。证据 `E:/Project/Soul-longrun-logs/m1-3-prep-*`，未读私有源或实际输出；本轮开始时两个获准输入目录尚不存在。
  作者命令见 [M1-3 运行说明](../../research/analyses/2026-10-29-m1-3-author-run.md)；等作者输出再补精确检验/AI 位置拆分与证据复核，M1-3/M1 不标完成。下一可做项 M1-4。
- 2026-10-29 M1-4 候选未提交：仅新增 `scripts/qq-readonly/` 下 replay_gap_online.py、run_replay_gap.ps1、test_replay_gap_online.py、replay_gap_online.md；主线程实际新 9 项/6.253 秒、既有诊断 23 项/1.779 秒、导出 14 项/0.177 秒均 exit 0，PS parse 通过，原始记录 `E:/Project/Soul-longrun-logs/m1-4-main-tests.log`、`m1-4-existing-diagnostic.log`、`m1-4-existing-export.log`。
  独立 reviewer 初审无阻塞，收尾定向核对修正为：新 PS 在拒绝 UNC/远程映射盘前先 Test-Path，可能提前联网；须在新文件内先做无目标 I/O 的本地卷/设备路径/reparse 拒绝并补合成反例。既有 Python local_path 对映射盘也晚检查是依赖限制，不擅改旧模块；真实 QQ/VFS、PS 超时 kill 等未验证，不把局部通过算候选安全收口。
  实现者报告访问任务卡外 `C:/Users/86080/.codex/memories/MEMORY.md` 与 `C:/Users/86080/.agents/skills/test-driven-development/SKILL.md`（未报告其他额外仓外文件）；触发 §2.3，范围外材料不作证据。四文件原样保留，M1-4/M1 均未完成，作者暂勿运行该候选。

### 8.1 本轮作者命令与交接

M1-3 已提交准备工具：复制[严格白名单运行说明](../../research/analyses/2026-10-29-m1-3-author-run.md)中的整段命令，交互输入每个实验的 JSON/JSONL 路径。只接收该文档说明的封闭逐例结构；未知旧包装结构会整份拒绝，不是自动支持所有历史报告。输出只能交到 `E:/Project/Soul-longrun-logs/m1-3-input/`；会话不读原始路径或私有材料。真实输出未到，M1-3 仍等作者运行。

M1-4/EXP-010 2a、2b：工具准备已在 `b7f8932` 收口，作者可复制[已提交的 2a/2b 运行说明](../../scripts/qq-readonly/replay_gap_online.md)中的两段命令，按 #4/#5 在同一 pwsh 终端交互输入原参数并验证私有链；输出计数只放 `E:/Project/Soul-longrun-logs/m1-7-input/`。本机仅完成合成与静态安全核验，真实计数、来源窗口/typed partitions 与 QQ/SQLCipher/VFS 兼容仍待作者回执；并发目录或卷替换没有原子句柄保证。

**已作废（D131）：不要运行下面的 M1-6/EXP-011 命令。**位置偏差与重判一致性改由语音计划 D1–D4 测量；该命令写于禁用 gpt-5.6-sol 之前，现在运行会改用 gpt-6-sol，与登记时不符。以下原文只作历史。

M1-6/EXP-011 校准命令：以下整段供作者在本人 **pwsh** 终端执行，会真实调用已批准的裁判链；会话不代跑。按卡片固定 40 例缓存、120 次新盲判/0 生成、v1、seed 20261027、串行，沿用卡片原有阈值（默认派发前已知 tokens 1,000,000），不以 E-2 普通 track 的规则替换它。路径与环境变量名交互输入，不输入或回显 key 值；原评测若使用脱敏字典，必须提供相同实际字典。源不匹配、拒绝或失败按既有规则停止，不自动重试或恢复。

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'E:/Project/Soul'
$env:PYTHONUTF8 = '1'
Get-Command python -ErrorAction Stop | Out-Null
$calibrationSets = Read-Host '原回放集目录完整路径'
$calibrationHistory = Read-Host '作者指定的原 export JSONL 完整路径'
$calibrationCache = Read-Host 'EXP-008 严格 40 例 C12 缓存目录完整路径'
$calibrationKeyEnv = Read-Host '已在本终端设置的 API key 环境变量名称（只填变量名，不填 key）'
if ($calibrationKeyEnv -cnotmatch '^[A-Za-z_][A-Za-z0-9_]*$') { throw '环境变量名格式错误，未运行校准' }
$calibrationIdentifiers = Read-Host '原评测注册姓名/账号脱敏字典完整路径（原评测未使用才直接回车）'
$calibrationRunName = 'judge-calibration-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N')
$calibrationOut = Join-Path 'E:/SoulSyntheticLab' $calibrationRunName
if (Test-Path -LiteralPath $calibrationOut) { throw '校准必须使用全新输出目录' }
$calibrationArgs = @('-B', 'scripts/soul-eval/run.py', '--judge-calibration', '--track', 'reply',
    '--sets', $calibrationSets, '--history', $calibrationHistory, '--c12-cache', $calibrationCache,
    '--out', $calibrationOut, '--variants', 'V3', '--concurrency', '1', '--rubric-version', 'v1',
    '--seed', '20261027', '--bridge-command', '["E:/Project/Soul/target/debug/examples/soul_eval_bridge.exe"]',
    '--key-env', $calibrationKeyEnv, '--approved-egress')
if (![string]::IsNullOrWhiteSpace($calibrationIdentifiers)) {
    $calibrationArgs += @('--identifiers-json', $calibrationIdentifiers)
}
& python @calibrationArgs
$calibrationExit = $LASTEXITCODE
$calibrationReport = Join-Path $calibrationOut 'judge-calibration.report.json'
Write-Output "校准退出码：$calibrationExit"
Write-Output "若报告已生成，只向会话提供这一个完整路径：$calibrationReport"
if ($calibrationExit -ne 0) { throw '校准未完整成功：停止，不自动重试、恢复或更换参数；保留失败' }
```

作者完成后只告知这一个实际报告完整路径；会话只读该文件，不列举目录、不读 private/config。若因传输失败中止，只记连接问题、缺测及实际完成分母，不出位置偏差结论。成功退出也仍需核对完整报告，不能由命令退出码单独推导测量已完成。

- 2026-10-29 按 §2.3 收尾停止：已提交作者决定 `fb3b43e`、M1-3 准备 `3ddc33b` 及回执 `64df4fb`；实现子 agent 的上述范围外读取触发强制停止，M1-4 四候选及新增 UNC/映射盘反例留待恢复；没有真实源、端点、下载/安装或 push。
  T-1、E-2 仍可做但本轮未开始，不能把此次停止写成“队列已清空”；M1-3 等获准逐例输出，M1-4 等修复/复核及作者私有验证，M1-6 等作者单报告路径，M1-7/8 等真实证据；#2 的选项占位仍未明确，#8/#9/#10 暂缓。
  下一次恢复先核对此处候选与 HEAD，使用自包含任务卡并避免范围外资料读取，修复新增路径前置检查；随后 T-1/E-2，最后补作者输出。M0 已按原范围收口，M1 与 goal 均未完成；本轮回执提交后不再调用工具。
- 2026-10-29 作者恢复目标：允许子 agent 只读完成任务必需的技能和记忆文件，已写入 §2.4；其他禁读、真实数据/外发、安装/下载、锁文件与 push 边界不变，旧停止事件保留为当时规则下的记录，不再阻塞本轮。
  先修 M1-4 新增文件内的本地路径前置检查并独立复核，再完成 T-1、E-2；普通工程问题继续自主定位修复，不重复交还作者，只在确需作者运行真实数据/外发命令时交接。本次授权不把真实私有验证或缺失证据标为完成。
  起点 `057015f`，工作树仅四个已登记 M1-4 未跟踪候选；不修改全局 agent/配置，任务卡显式声明技能/记忆只读例外和实际访问清单，主线程安排构建、集成与本地提交。
- 2026-10-29 M1-4 准备收口 `b7f8932`：只新增四个入口/测试/说明文件；两端全部路径先字面/卷检查，再根到叶属性检查，UNC/设备/映射盘及父 reparse 在后续探测、私有配置/准备链或 key 前拒绝；原模块、取钥与窗口/typed SQL 边界不变，输出去联系人哈希只留匿名用例与计数。
  原反例先 RED（30 子例），主线程最终新13项/15.255秒与既有诊断23项/2.057秒均exit0、PSparse与暂存检查通过；同 reviewer 定向复核并核对主线程退出码关闭原发现。证据 `E:/Project/Soul-longrun-logs/m1-4-r1-*`；之前导出14项通过且本轮旧模块未变，未拼成真实或全量验收。
  子 agent 本周期只读必需 systematic-debugging 技能及获准合成日志，例外按作者授权；真实 QQ/VFS、私有参数、完整准备超时/kill及并发替换原子性未验。M1-4整体等作者私有回执，命令见§8.1；继续 T-1、E-2，不因等待真实验证停止其他可做项。
- 2026-10-29 T-1 完成 `bf4ec47`：仅将 test_bridge_audit.py/test_speaker_bridge.py 两处 BASE 统一为 Path(tempfile.gettempdir())，不再默认 E:/SoulSyntheticLab；fixtures、断言、mock、生产 bridge 调用及清理语义不变。
  同 reviewer 独立核对仅两行无阻塞；主线程原样 `python -B -m unittest discover -s scripts/soul-eval -p 'test_*.py' -v` 192项/125.829秒/OK/exit0，证据 `E:/Project/Soul-longrun-logs/t-1-full.log`。只设置系统TEMP/TMP/TMPDIR至本周期日志临时目录，无BASE重写、自定义runner、过滤或跳过；暂存检查exit0。
  无生产或Rust改动，未重复不受影响的根/桌面Rust检查；未读取真实源或真实外发，完整Python通过不代表真实效果或M1完成。下一可做项 E-2。
- 2026-10-29 E-2 完成 `69642c2`：普通 reply/chat/agent 增加正整数 --token-limit（默认已知tokens 4,500,000），跨variants/生成/裁判/归因共用生产账本；显式保留首次transport fatal，迟到成功不清锁存，结构化显式limit在I/O前拒绝，原1M/3M/4.5M与冷却不变；仅复用现有RunLock，不改policy/锁模块。
  主线程最终原样完整discover 202项/124.057秒/OK/exit0，受控既有structured回归2项/.389秒/exit0；新10项含真实CLI+生产Rust+127mock，三track阈值5各1HTTP、跨variant20→25共5HTTP、首次断连1dispatch/Popen锁停、未知usage不填零。同reviewer关闭测试临时目录硬编码P2并核对最终日志，无剩余阻塞；暂存检查与help exit0，证据 `E:/Project/Soul-longrun-logs/e-2-r1-main-full.log` 及 `e-2-main-*` / `e-2-r1-*`。
  实现者曾额外跑既有2项但漏设TEMP，可能在系统默认temp创建/清理合成文件，随机完整路径未捕获；记录偏差，不采用 `e-2-structured-regression.log`，不扫描系统temp；主线程在明确受控TEMP下重新取得2项及完整202项证据，按作者“普通工程问题自主解决”继续收口，未扩大边界。预算仅为已知结算usage的派发前阈值，最后请求/在途及未知usage不是硬成本上限；真实端点未运行。
- 2026-10-29 本轮按§2.3在第8节交接：必需技能/记忆只读例外已记录c08f2db；M1-4准备b7f8932、T-1 bf4ec47、E-2 69642c2均已提交并独立核验，普通工程问题已在本机处理完毕，不留未提交候选；本轮未真实读取、外发、下载/安装或push。
  当前下一步确需作者按§8.1运行：#3白名单逐例→m1-3-input，#4/#5私有只读2a/2b验证及计数→m1-7-input，#6真实校准→只提供judge-calibration.report.json完整路径；检查时两个获准输入目录均不存在、未收到报告路径。会话不自行读原始来源或private/config，不从mock推导真实结果，#2仍待明确、#8/#9/#10继续暂缓。
  最新最终Python完整202项/124.057秒exit0及独立安全复核支持本机收口；M0完成，M1-3/4/6/7/8仍缺真实证据，M1与goal未完成。提交本回执并核对工作树干净后停止工具调用；作者交回获准输出后恢复真实证据入库与M1检查点。
- 2026-10-29 持续推进配置（Claude 会话 soul-b5，起点 `2adb82c`）：按作者决定改 §2.2 第 3 步、§2.3 两级停止、新增 §5.1 P-1～P-4、§7 决定与附录 A；`soul_implementer` 交接须列明访问过的仓库外路径。
  只改本计划与 `.codex/agents/soul_implementer.toml`，未改业务代码、config.toml、禁读清单或授权范围；独立只读评审提出 3 项阻塞（主线程提交被误列硬停、仓库外读取被放宽、停止规则漏项）及 P-1/P-2/P-3 口径问题，已修并定向复核。
  评审期间工作树出现 P-1～P-4 对应的未跟踪文件，来源不是本会话；本提交只暂存上述两个路径，不碰这些文件。
- 2026-10-29 本轮先按作者明确指示代发一次 Claude 计划文本评审，exit0，结果 `E:/Project/Soul-longrun-logs/20261029-continuation/claude-plan-review.md`；不含真实数据，也不扩展其他端点授权。发现主体硬停、单写者、RED与验收等具体矛盾，核对后以§2.6记录本轮处置，不把原意见写成无条件通过。
  另一会话随后自行提交 `0416a54`，已核对为原计划/.codex配置修订并保留；其P-1忽略标注、P-2独立精确枚举及P-3仅报告口径与本轮一致。报告提交曾误带期间出现的外来暂存内容，已只重建本轮两个报告提交、恢复外来原暂存状态；该内容最终由0416a54自行提交，未丢失工作区内容。
- 2026-10-29 P-1 合成切片 `3c15b5a`：新增第二连接CK防重铸、导入匹配索引/namespace防回放、held research来源失效3控制，以及旧Memory写回的元数据复活RED。初跑3pass/1fail exit101；最终3pass/1ignored exit0，显式ignored仍1fail/exit101，Clippy严格/fmt均exit0；不改生产语义，正文CK仍销毁。
  既有覆盖（本轮静态盘点未重跑）：forget.rs:223/333及crash_recovery.rs:271/309覆盖重启/中断；research_retention.rs:159/206及模块tests.rs:515/537覆盖旧快照/失败/第二writer；core insight_commands.rs:212、session_memory_context.rs:129及session_forget_summary.rs覆盖派生缓存失效；不宣称缓存行全物理删除。
  原始/当前日志为本周期 `p1-initial.*`、`p1-r1-default.*`、`p1-r1-red-explicit.*`、`p1-r1-clippy.*`、`p1-r1-fmt.*`，独立只读评审核对并无新候选阻塞；#11生产修复、#12到期批次/仓外清理器执行证据待owner，P-1切片不等于整个遗忘/到期验收。
- 2026-10-29 P-2 `6d8a229`：标准库CLI/库函数按双侧精确条件检验及随机D混合求功效，顺序搜索首次达标；局部先12个setUp断言RED（模块缺失被捕获）再GREEN，最终13项含独立Fraction表枚举/离散下降/边界/CLI，按0416a54独立枚举口径收口，不冒充文献验证。
  主线程原样完整discover `215项/123.541秒/OK/exit0`，无BASE重写、过滤或跳过；仅TEMP/TMP/TMPDIR指向本周期temp。实际CLI合成q=.4/delta=.1/α=.05/power=.8首次329对、功效.801242671217603；独立reviewer定向核原始13项明细/全量退出码和JSON，未用agent缺明细的旧transcript代签。
  证据 `python-final.{stdout.log,stderr.log,exit.txt}`、`p2-main-example.json` 与 `independent-review-summary.md`；未读真实输出，真实参数、聚类/裁判误差仍归M1/M2，未重新运行未受影响的根/桌面完整Rust检查。
- 2026-10-29 P-3 `69d1534`：5段文档命令+1ps1静态ParseInput零错误，指定现代token零、BOM有；报告明确NoEnumerate/ArgumentList/Kill(true)需现代pwsh/.NET，没有执行命令或修改QQ脚本。独立只读审查无剩余具体发现，证据p3-preflight.ps1/.json；不代表5.1运行或真实链通过。
- 2026-10-29 P-4 `d6afcb9`：当前源码 `cargo run --offline --locked -q -p xtask -- denylist-audit` 为94词/207文件/16命中/exit1，16处逐项诊断及三个处理选项已报告；独立评审修正源码494案例描述后定向关闭，无源码/规则修改，#13待owner。证据p4-current-source.*，既有失败保留。
- 2026-10-29 队列收口：M/E仍等原作者输入/决定，P池本机可做切片均已交付，未追加产品增量；作者真实输入目录检查仍不存在、未提供校准单报告。状态及合并交接见 `docs/STATUS.md`、根 `handoff.md`，M1与整体goal仍未完成。
  子agent均为gpt-6.1-sol/high，两名实现者独占新测试/统计文件、一名只读评审；只读必需技能及本周期合成日志，访问清单见handoff。未真实读取/下载/安装/改锁/push；唯一外部调用是本次用户明确授权的Claude计划文本评审。旧根audit/advisories缺口继续保留，不以215项Python通过替代正式验收。

### 8.2 本次恢复的合并交接（2026-10-29）

> 历史交接：下述 pwsh 不可用、未提交、#8/#9/#11/#13 等待决定的状态已被后续修复回执及 §8.3 取代；保留原文供追溯，不作为当前任务队列。

本次 `/goal` 只核对现有队列与交接：第 5 节 M/E 线均已完成或等作者/依赖，§5.1 P-1～P-4 的本机切片均已交付，池子不自行加项。按当前指示每周期一项，不沿用 §2.6 历史单次 Claude 外发与并行实现授权；本次没有真实数据读取、联网、端点调用、下载、安装、改锁或 push。主线程只读 Git 的 HEAD/ref 文件取得分支 `hark/auto-replay-eval-20261027`、引用值 `659135f58a37827defd5490ba62c504132a4311f`，这不替代 `git status`、`git log` 或 dirty 核验。命令预检在 `Get-Command pwsh` 失败（exit 1），未执行后续 Git；另一次资料读取在技能权限拒绝处停止。当前没有可证明通过的本轮测试或本地提交。

收尾时 ref 又变为 `c3880ed7055bf9fe9ee4e6cc713627f18f3e9765`，中间有外来 `3557c39875e28aedc9fca7e26dc0a7621b78902f`（`fix(store): reject forgotten memory overwrites`）和 `c3880ed`（`refactor(policy): clarify redaction match names`）。主线程仅只读 Git ref/reflog/loose objects 核对归属：这两个 HEAD 之间本计划的 tracked blob 未变，且与本次开始读到的计划一致，本次 §8.2 尚未被提交。按 §2.3 保留外来提交，不还原、不暂存、不代签；未审其源码/测试/授权，不能仅凭提交标题把 #11 或其他待办改为完成，也不能把历史 RED 当当前源码实测。独立 reviewer 只核对仓内计划/STATUS 及本节，仓外访问无；其结论仅支持队列文字状态和交接，不支持新提交或历史测试通过。

以下命令均供作者在本人 **pwsh** 终端复制执行，本会话没有代跑；纯决定项只需复制回复模板，不需要执行命令。既有作者命令按下列链接复制完整代码块，不改真实来源、停止规则或授权范围。

| 等待项 | 作者下一步 / 可复制命令入口 | 结果放哪、何时解锁 |
| --- | --- | --- |
| #1 公告检查余项 | 发布前先解决既有工具与 CVSS 4.0 缓存兼容，再按本计划附录 B 的根/桌面公告检查命令复检；不要求本次下载或清缓存 | 将实际版本、命令、advisories 退出码与日志路径交回；仅供发布前补证，不阻塞已交付本机切片 |
| #2 安全核对 | 无运行命令。回复：`作者已处理第4节 #2：七份旧日志核对结论为［明确结论］；需要的凭据处置［已完成/不适用］。` 不粘贴敏感值 | 在会话给出确定结论；不授权会话读取原七份日志 |
| #3 / M1-3 | 复制 [M1-3 说明“作者命令”](../../research/analyses/2026-10-29-m1-3-author-run.md#作者命令) 的完整代码块；每个实验只处理封闭白名单 JSON/JSONL，失败即停 | 仅 `E:/Project/Soul-longrun-logs/m1-3-input/exp-007.jsonl`、`exp-008.jsonl`、`exp-009.jsonl`；作者确认实际产出的实验后才核验逐例统计，不读取原始运行 |
| #4 / M1-4 与 #5 / M1-7 | 复制 [EXP-010 入口说明](../../scripts/qq-readonly/replay_gap_online.md) 的 2a、2b 完整代码块，在同一 pwsh 终端执行；原窗口、分区及私有只读链由作者核对 | 两个计数 JSONL 只放 `E:/Project/Soul-longrun-logs/m1-7-input/`，交路径及固定摘要；须 `CONSUMED`、exit 0、`cleanup_confirmed=true`、`DIAGNOSTIC_OK` 同时成立；M1-7 还须 M1-3/4 均完成 |
| #6 / M1-6 | 已被 D131 取代，不再运行。原入口（历史）：复制上文 §8.1“校准命令”的完整代码块：40 对既有缓存、120 新盲判/0 生成，保持原预算/拒绝/失败停止规则 | 只提供实际 `judge-calibration.report.json` 完整路径；本次没有收到该路径，也未访问输入目录或报告。不读同目录 private/config；完整测量核验后才入库 |
| M1-8 | 无独立运行命令。等待 M1-1～M1-5、M1-7 与语音 D4 均有完成证据，再由会话更新证据复核、STATUS 和 M2 设计 | 本地研究卡/证据复核；本次不运行 M2，不以准备完成或 mock 推导 M1 完成 |
| #8 / E-3 | 无运行命令。回复：`作者已处理第4节 #8：E0 扫描范围/既有 URL 命中采用［具体处理与范围］。` | 在会话明确决定后另项处理；目前仍暂缓、保留失败 |
| #9 | 无运行命令。继续暂缓；若恢复，先回复：`作者已处理第4节 #9：批准［具体 CPED 停止调整范围］，真实运行另行授权。` | 仅会话中的具体决定；不运行禁用探测脚本 |
| #10 / M2 来源 | 无运行命令。M1 完成后再回复：`作者已处理第4节 #10：M2 来源为［具体来源］，允许操作/外发预算/停止条件为［明确范围］。` | 具体新授权写入既有计划；本次不扩大数据来源或外发 |
| #11 / P-1 生产缺陷 | 先明确外来 `3557c39` 的任务归属、授权与评审/验证证据；若仍需本会话修复，回复：`作者已处理第4节 #11：批准 Memory tombstone 生产修复；允许路径、事务边界与验收为［具体范围］，须独立安全评审。` 历史合成反例命令见[交接历史存档](../archive/2026-11-06-handoff-history.md#可复制的合成检查)，不直接照搬其旧退出码作当前预期 | owner 决定与现有修复回执留会话/本计划；本轮未验收外来修复，不从提交标题或旧 RED 推断当前源码结果，CK 销毁与元数据状态须区分 |
| #12 / P-1 到期执行 | 无运行命令。回复：`作者已处理第4节 #12：清理器完整路径为［路径］；批准的批次、时钟、调用/读写范围为［具体范围］。` | 先明确入口与范围，再安排合成执行证据；不读取仓外清理器或真实批次，不代删数据 |
| #13 / P-4 | 无运行命令。阅读 [16 处诊断](../reviews/2026-10-29-denylist-score-hits.md) 后回复：`作者已处理第4节 #13：选择［三个私有函数改名/逐文件例外及撤销条件/维持失败］；范围为［明确路径］。` | 在会话作决定后另项处理；目前不改源码、规则或检查器，16 处失败保留 |
| #14 / pwsh 与 Git | 在已可用的 pwsh 终端复制下方只读代码块；若命令入口本身缺失，只提供本机现有 `pwsh.exe` 绝对路径，不要求下载安装 | 输出放到 `E:/Project/Soul-longrun-logs/queue-resume-environment.txt`，或回传工具路径及检查结果；不要提交本文档以外的既有改动 |

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'E:/Project/Soul'
if ($PSVersionTable.PSEdition -ne 'Core') { throw '需要 pwsh；停止，不退回 Windows PowerShell' }
& {
    Get-Command pwsh, git -ErrorAction Stop | Select-Object Name, Source
    $PSVersionTable | Out-String | Write-Output
    git --no-optional-locks status --short
    if ($LASTEXITCODE -ne 0) { throw 'git status failed' }
    git branch --show-current
    if ($LASTEXITCODE -ne 0) { throw 'git branch failed' }
    git rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'git rev-parse failed' }
    git log --oneline -5
    if ($LASTEXITCODE -ne 0) { throw 'git log failed' }
    git diff --check
    if ($LASTEXITCODE -ne 0) { throw 'git diff failed' }
} | Out-File -LiteralPath 'E:/Project/Soul-longrun-logs/queue-resume-environment.txt' -Encoding UTF8
```

本次只补本计划的 #14 与本节交接；因 pwsh 执行入口未确认，不能合规运行 Git 核验与本地提交，故此记录留为未提交候选，不声称工作树干净。恢复后先取得 pwsh、核对实际 diff/HEAD/外来修改，再只提交本次计划变更。队列耗尽按 §2.3 硬停；这不是 M1 或 goal 完成，goal 不标 complete。没有新作者输入/决定时不重复运行已完成的 P 池或历史测试。

- 2026-10-29 #11 `3557c39`：原旧对象及加强3个拒绝反例先实际RED，再在原savepoint upsert加数据库状态条件和零行拒绝；ignore已移除，完整store155pass/0ignore、core四入口及定向6项通过；严格Clippy及修后fmt通过，独立只读安全评审无阻塞。
  原始命令/输出在 `E:/Project/Soul-longrun-logs/20261029-fixes/main-commands.md`、`memory-red.*`、`memory-strengthened-red.*`、`memory-store-green.*`、`memory-core-green.*`、`memory-rename-r1-*`；无schema/遗忘重导/CK算法变更。
- 2026-10-29 #13 `c3880ed`：三个私有函数及13调用点同步改名，7项example通过，当前denylist94词/207文件/clean/exit0；算法、输出字段、fixture和规则不改，初期16命中历史保留。原before/green及最终audit证据见本周期，已从owner队列移除。
- 2026-10-29 E-3 `8dab052`：旧53项安全测试逐字保留搬入标准tests目录，新6项Origin/本机URI测试先行为RED再GREEN，完整59pass/0skip；E0 21roots/448files/clean/exit0，少5文件对应既有tests豁免，scanner/allowlist无改动。
  初次BOM harness失败未当行为RED，消费首BOM后6项实际行为失败才实施。real入口必须显式Origin且预检先于key/SourceRoot/进程；完整作者流程/真实端点/5.1未运行，独立安全评审无阻塞，证据e0-author-r1-red/e0-lab-green/e0-green.*。
- 2026-10-29 E-4 `34a889a`：CPED AST-only7方法18失败子例先RED，修后7pass；222项原样完整Python/120.415秒/exit0，registry15卡及7工具测试exit0，独立只读评审核原始记录无阻塞。
  HTTP尝试现为1并发，首次结构化401/403后queued取消/后续无派发；只改停止传播，不改prompts/统计/endpoint/输出。未执行CPED顶层或读取CSV/真实env；本周期cped-red/green、python-final、cped-registry.*为证。

- 2026-10-29 最终集成：根 `cargo test --workspace --all-targets --locked --offline` 加指定三项真实采集skip，1811pass/0fail/29ignore/3filtered exit0；桌面独立workspace同样过滤，168pass/0fail/0ignore/2filtered exit0。原根两项audit失败已由当前E0/denylist修复解除，不以规则豁免替代。
  原始命令/退出码/分组汇总在本周期 `main-commands.md`、`root-synthetic.*`、`desktop-synthetic.*`；Python222、lab59、store155/core17/example7及严格Clippy/fmt证据见各回执。正式Windows、真实效果、advisories仍未完成，M1与整体goal未完成。
  本轮仓内可做项收口，owner仅剩真实受限输出/私有运行/新来源/仓外清理器或工具；`handoff.md`和STATUS已更新，普通工程不再列owner决定。另一会话47行计划记录原样留dirty，本轮仅提交自己的hunks，不代签其工具失败或旧等待结论。

## 8.3 本地分支集成与状态整理（2026-10-29）

本次交互会话由作者要求整理项目状态、合并项目分支并给下一阶段建议；作者随后明确只完成本地合并，远端候选和剩余步骤留待后续。目标是让本地 `main` 包含已开发成果和一份能继续工作的状态说明；为保留原目录同名文件，实际 main 工作区为 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`，原 `E:/Project/Soul` 保留在独立分支。不 push、不改 Actions 设置、不删除分支、不启动真实采集或模型请求。此项是交互集成任务，不启动 autodev 周期，也不修改其授权范围。

- 起点：本地及远端 `main` 为 `8aae8f3`，近期开发 `hark/auto-replay-eval-20261027` 为 `bb47849`，主干独有 0、候选独有 203 个提交；根目录仅有两个脚本目录中的未跟踪 Python 字节码，保留。
- 顺序：核验分支祖先和等价补丁 → 在隔离工作区整理状态与下一阶段建议 → 独立只读审查安全相关候选 → 主线程串行运行根/桌面合成测试及现有静态审计、前端和评测回归 → 提交本次文档 → 本地 main 快进并回读。
- 分支差异按实际内容选择；历史审计、替代算法和独立 BeadFlow 不机械并入。`codex/branch-convergence-20260927` 的遗忘修复需与当前实现核对，不从提交未被包含就推断缺失。
- 验收：本地 main 包含所选候选、现有数据/未跟踪文件保留；STATUS ≤40 行；分支处置、命令退出码、失败/排除/未验证和下一完整结果记录在此；远端 main 保持原位。合成验证排除 AGENTS 指明的三项真实采集测试，不签发 G-L/G-W/G-M 或回复质量通过。
- 本轮日志：`E:/Project/Soul-longrun-logs/integration-20261029/`；隔离工作区最初分支为 `codex/soul-integration-20261029`，现接管本地 `main`。只为编译缓存和既有前端依赖建立被忽略的目录 junction，保持原有 root/desktop target 位置，不改锁文件。
- 当前：本地 main 已完成快进，包含开发线 bb47849、必要修复5769e5c和整理文档；快进点734942e之后只补最终验证回执，见下文。GitHub Actions 只读查询为 `enabled=false`；查询未推送的 `bb47849` check-runs 得到 422，表示远端没有该提交，不能记作 CI 运行失败或通过。远端 main 仍为8aae8f3。

### 分支处置

| 分支/类别 | 核验与处置 |
| --- | --- |
| hark/auto-replay-eval-20261027 @ bb47849 | main 的后继，203 个提交；作为本轮本地集成来源 |
| codex/q203-cost-decomposition-20260925 @ 5dd8e4c | 已为候选祖先，q2_scale.rs 亦相同 |
| codex/soul-rebuild-20261019 @ 4f19cc2、codex/soul-review-20261024 @ 288c279 | 已为候选祖先，无需重复合并 |
| arena/01a0e375-soul @ efcaf8c、cursor/m0-3-win11-gw @ 9700949 | 已为候选祖先，产品补丁已纳入 |
| codex/branch-convergence-20260927 @ b277e47 | 保留分叉历史；锁内遗忘 scope 重验已由 b47ddfa 及后续实现覆盖，Windows manifest/实际 ExitCode 亦存在，不回灌旧状态 |
| codex/soul-unified-loop-design-20261016 @ 64faa56 | 非祖先，但8个设计/参考文件与候选相同，无需补合 |
| release-candidate、val01、agent/dev-sota、旧Goal1审计/算法备选 | 保留原分支与证据；未发现必须抢救的缺失补丁，不机械合并历史状态/替代实现 |
| cursor/bead*、beadflow-integration | 独立 sibling，不合入 Soul |

核验由 branch_audit（gpt-6.1-sol/high）只读执行，依据 merge-base、rev-list、git cherry 与定向文件比较；不把 patch 不等价直接当作产品遗漏。全部分支保留，不关闭远端 PR。

### 下一阶段建议与验收

下一完整结果仍是 **M1 测量可信报告**：作者能知道现有回复效果证据支持什么、主要缺口是什么、下一次只比较哪一项。产品已有导入、本地选材/检索、起草预览与单次批准、结果回读及纠正遗忘；QQ 私有接入、真实质量、原生窗口和发布验收仍缺证据。M3/M4 合成接线不代表真实 QA/agent 效用。

1. 先完成 M1-3：按[逐例转写说明](../../research/analyses/2026-10-29-m1-3-author-run.md)由作者运行，只交获准目录内封闭白名单结果；核验 AI 位置、条件、逐例配对、缺测和精确检验。
2. M1-4/7：作者按[只读链 2a/2b](../../scripts/qq-readonly/replay_gap_online.md)运行，仅交计数和回执；CONSUMED、exit 0、cleanup_confirmed=true、DIAGNOSTIC_OK 均满足才接纳，缺测不填零。
3. M1-6 已由语音计划 D1–D4 取代（D131）：用现行主裁判 gpt-6-sol 报告位置偏差、换位/重判一致性、区间与失败/成本分母；真实运行仍须作者对具体任务授权。
4. M1-8：依赖齐全后更新证据复核和实验卡，形成可复算的汇总；M2 在缺口占位/引用目标与生产组装下V2/V3比较中只选一项，明确可检出差异、配对数及预算，另行批准真实运行。

验收沿用 §3，不新增 gate：M1各项有实际证据和来源；逐例与总计能相互核对；失败、拒绝、未知和缺测完整保留；统计可复算；报告明确仍无法分辨的原因。输入未到时保留等待，不追加记忆、语义检索或生产V3功能，也不解冻MCP。

### 本轮失败与验证结果

- 首次根合成测试使用默认编译并行度，在编译阶段因 Windows 页面文件/提交内存不足报 os error 1455，exit 101；root-synthetic.log 与 exit.txt 保留。没有运行到完整测试，不能据此判定产品用例失败。改为 CARGO_BUILD_JOBS=1 后重跑同一命令，1811pass/0fail/29ignore/3filtered，exit0；root-synthetic-j1.log、对应exit.txt与root-totals.json为本轮证据。
- 独立只读评审 integration_review（gpt-6.1-sol/high，专用角色不可用时使用default只读）发现 autodev linked worktree 漏监测 common Git metadata；原保护只查 absolute-git-dir。autodev_fix 已用临时Git库和fake CLI复现并修复，提交5769e5c；完整37用例exit0，独立只读复审无阻塞。未调用真实Codex/Claude服务。
- autodev定向RED实际exit1，覆盖共享config/config.worktree/hooks/info及工作区config.worktree。第一次GREEN因测试辅助函数读取被正确拒绝场景下不存在的元数据文件而exit1；修正辅助函数的存在检查后，完整37用例exit0。原失败日志保留为autodev-red.*、autodev-green-attempt1.*，最终为autodev-green.*；三个脚本AST语法、UTF8 BOM及diff检查通过。
- 文档整理覆盖当前STATUS、计划、handoff和分支关系。未完成自10月22日起全部历史设计/研究材料的完整周期整理；剩余历史材料的归属/引用复核继续保留待办，不将本轮算作完整整理或顺延原到期日。

本轮在合入 main 的同一运行时代码上执行以下检查：开发线 bb47849 加修复5769e5c；后续只有状态/交接文档变化。Cargo均使用 `--locked --offline`；根重跑、桌面、Clippy与桥构建设 `CARGO_BUILD_JOBS=1`，临时库位于本轮日志目录的temp，不读取日常数据库。完整命令与环境见本轮日志目录 `main-commands.md`。

| 实际入口 | 本轮结果与日志（相对于本轮日志目录） |
| --- | --- |
| `cargo test --workspace --all-targets --locked --offline -- --skip windows::runs_on_windows` | 1811 passed / 0 failed / 29 ignored / 3 filtered，exit0；root-synthetic-j1.*、root-totals.json |
| `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --all-targets --locked --offline -- --skip windows::runs_on_windows --skip collection_can_be_granted_and_taken_back_over_the_ipc --skip a_restart_finds_collection_off_again` | 168 passed / 0 failed / 0 ignored / 2 filtered，exit0；desktop-synthetic.*、desktop-totals.json |
| 根及桌面 `cargo clippy ... --all-targets --locked --offline -- -D warnings` | 两套exit0；root-clippy.*、desktop-clippy.* |
| 两套 `cargo fmt ... --all -- --check` | 两套exit0；root-fmt.log、desktop-fmt.log |
| `cargo run -q -p xtask --locked --offline -- schema-freeze --check` / `e0-audit` / `denylist-audit` | 三项exit0；schema匹配已有lock，E0 21crate/450文件clean，denylist94词/207文件clean；schema.*、e0.*、denylist.* |
| `pnpm --filter @soul/desktop lint`；`NODE_ENV=test` 下 `pnpm --filter @soul/desktop test` | 均exit0，78文件/918测试通过；frontend-lint.*、frontend-test.* |
| `node --experimental-strip-types --test 'scripts/s1-http-lab/tests/*.test.ts'` | 59 pass / 0 fail / 0 skip，exit0；lab-test.* |
| `node research/tools/registry.mjs --check`；`node --test research/tools/registry.test.mjs` | 15实验卡有效、7工具测试通过，均exit0；registry-check.log、registry-test.log |
| `cargo build -p soulcore --example soul_eval_bridge --locked --offline` | exit0；bridge-build.* |
| `python -B -m unittest discover -s scripts/soul-eval -p 'test_*.py'` | 222测试 / 110.948秒 / OK，exit0；python-eval.* |
| `pwsh -NoProfile -File scripts/autodev/tests/run-tests.ps1` | 37用例通过，exit0；autodev-green.*，原RED及首次辅助函数失败如上保留 |
| 现成cargo-deny 0.18.2，根及桌面使用绝对deny.toml，`--offline --locked check` | 两套完整检查exit1，缓存CVSS4.0解析不兼容；root-deny-full.*、desktop-deny-full.*；未下载、改公告或改忽略规则 |
| 同一工具/配置限定 `bans licenses sources` | 两套exit0，仅证明这些分项；root-deny-policy.*、desktop-deny-policy.* |

这些结果不覆盖真实回复、真实QQ采集、原生Windows人工清单、生产打包/安装、完整G-L/G-W/G-M或远端CI。advisories未通过，既有ignore及三项真实采集过滤均未消除；不将本轮称为正式发布或M1验收。

### 原工作区重叠文件与合并状态

集成候选6f1c89e（含修复5769e5c）已本地提交；尝试在原工作区main执行 `git merge --ff-only --no-stat codex/soul-integration-20261029`，因未跟踪同名文件将被覆盖而被Git拒绝，exit1；main保持8aae8f3，未强制覆盖。随后采用无需移动文件的方案：原目录在同一8aae8f3新建codex/soul-workspace-preserved-20261029保留分支，文件与index不变；集成工作区接管main并快进。先前备份移动问题不再需要执行，不将未答复视为许可。

本轮只读清单 `premerge-untracked-inventory.csv` 与 `premerge-text-comparison.csv` 记录771个重叠文件：704个字节相同、58个仅CRLF/LF不同、9个有实质文本差异（AGENTS、长计划、handoff及autodev脚本/提示/测试）。原始文件和全部分支保留；该现场的形成原因未确认，不推断为作者无用文件或据此代提交。其他不重叠文件、Python字节码和用户数据亦保留。

原目录现为 `codex/soul-workspace-preserved-20261029 @ 8aae8f3`；切换发生在同一提交，没有移动或覆盖文件。回读清单771项全部存在、0项大小变化，见 `source-preservation.json`。后续继续开发使用上述 main 工作区；原目录不是最新 main，不能依据其文件状态判断本轮未合并。集成分支、保留分支及历史分支均未删除。

作者随后回复旧确认问题，明确同意备份重叠文件后完成本地合并。因main已完成合并，本次补做复制备份，原文件继续原位保留：`E:/Project/Soul-longrun-logs/integration-20261029/overlapping-files-backup-20261030-055446/`，771文件共9,838,847字节，与原目录逐文件字节比较771/771一致，较原清单0项大小变化。记录为该目录的 `backup-summary.json` 与 `backup-verification.csv`；未重复合并、移动文件或更改远端。

- 2026-10-29 本地集成回执：近期开发线及必要autodev修复已合入main；上述本轮合成测试与静态检查完成，独立只读分支/安全/状态核验无未处理阻塞；原目录文件保留、远端不动。
  遗留：完整依赖公告检查因CVSS4.0解析失败；真实M1输入、原生/发布验收、完整历史材料整理及后续远端交付按原范围继续，不把这些缺口记为通过。
- 2026-10-30 本地合入 voice 线（604bfc2）：同名而实现不同的 soul-eval 三文件保留 main 版，voice 13 文件移到 `scripts/soul-eval/voice/`；voice 的 QQ 切片改号 DS-010；两份 D124 原文并存待作者统一，AGENTS 按作者选择保留 main 措辞；voice 安全底座改动经独立只读评审无阻塞。
  验证（CARGO_BUILD_JOBS=1，离线 locked，排除三项真实采集测试）：Python 222+51、根 fmt/Clippy、桌面 Clippy/fmt、schema/E0、diff 检查均 exit0；根测试 1816pass/1fail/29ignore/3filtered，唯一失败是 denylist 自检；桌面 168pass/2filtered。日志 `E:/Project/Soul-longrun-logs/cleanup-20261030/verify/`。
  遗留：voice 带回 denylist 7 处命中（e1.rs 的 `EvaluationScore` 标识与盲判指令中的“评分”、replay 桥 `score` 操作名），denylist-audit exit1 未豁免；replay 桥错误分类/审计、空姓名表与降级回复打分见 STATUS。
## 8.4 项目目录与本地分支整理（2026-11-04）

- 起点为干净 `main @ 981ea95`；其余 7 条本地分支已被包含，仅 `branch-convergence @ b277e47` 分叉 23 个提交，本轮合并历史并保留 main 实现；4 份旧计划/设计归档，导航与历史证据矛盾修正见[交接历史存档](../archive/2026-11-06-handoff-history.md#历史目录整理与分支收敛2026-11-04)。
  验证：17 个 Markdown，191 个本地链接 / 19 个锚点无缺失，7 份历史正文在新增说明与换行规范化之外相同；技术路径零差异、diff 检查、冲突清零均 exit 0，独立只读核验无阻塞，已修正命令链接落点；脚本/结果在 `E:/Project/Soul-longrun-logs/organization-20261104/`，未运行构建或正式门禁。
  遗留：M1 / voice D1、既有 denylist 与 advisories 失败仍未解除；原目录、voice worktree、prunable 注册与分支引用保留，未 push，未宣称完整周整理。

- 2026-11-04 分支清理：9 条本地非 main 已被 main 包含；独立核验远端旧设计/实现与 BeadFlow/历史调研后，备份全部 74 条实际引用并镜像恢复核验 0 差异，删除 9 本地/63 origin 分支，原子快进 origin/main 至 `bf446f9`。
  验证：push、远端回读、bundle verify/实际恢复、旧现场 status 与 q203 index 保留均通过；本片只有交接文档变化，不重跑应用或真实链路。明细与恢复方法见[交接历史存档](../archive/2026-11-06-handoff-history.md#分支清理与恢复入口2026-11-04)。
  遗留：PR/CI 状态未知，原目录/voice/q203 文件及失效登记保留；M1、voice D1 与已有检查失败不因引用清理解除。

- 2026-11-06 工作区收敛：按作者选择只保留 `E:/Project/Soul`（main）；Codex 集成工作树未提交的 v0.5 材料原样单独提交为 `4a470d2`，旧现场与 main 历史逐文件比对后切到 main，移除 Codex 工作树、`Soul-voice` 与 q203/q200 残留并 prune；另写[下一阶段开发建议](2026-11-06-next-stage-recommendations.md)。
  验证：4 条备份引用与 bundle verify 通过，`git worktree list` 仅一项且工作区干净；只做 Git 与文档检查，未运行构建、测试或真实链路。明细与恢复方法见 [handoff](../../handoff.md#工作区收敛2026-11-06)。
  遗留：本地 main 比 origin 多 2 个文档提交，未 push；M1、voice D1 与已有 denylist/advisories 失败不因整理解除。
- 2026-11-06 旧文档作废与冲突统一（D130 `b9a333a`、D131）：10-22 及以前 111 个文档移入 `docs/archive/void-20261106/`；D124 两份原文合并为更严格的一条并逐字归档，M1-6/EXP-011 由语音 D1–D4 取代，评测栈主裁判改 gpt-6-sol，两个评测桥审计拒绝 gpt-5.6-sol。
  验证：回放桥/主桥 Rust 20/8、主评测 Python 223、voice Python 72、registry 检查均 exit 0，两个桥按 test profile 重建；文档链接检查（216 个文件）仍为原有 15 处历史断链。独立只读评审当时因子 agent 服务 HTTP 503 未能安排（后已补，见下条）。
  遗留：传输失败处理、D1–D4 真实运行授权、A15、#2/#12、D130 豁免确认与 push 待作者；EXP-006 两份 CPED 脚本仍默认禁用模型，EXP-007/009 仍标 running 而所配裁判已禁用。
- 2026-11-06 评审后修订（D131 续）：D124 报告标识改回 10-27 原文的“联系人匿名标识”，写明主栈达不到“将超上限即停”、补预留前不做 D124 真实运行；`run.py` 已知 tokens 阈值 4.5M→3M，CPED 脚本只收 gpt-6.1-sol/gpt-6-sol；新增作者待办 #15～#17 与语音 D1–D4 队列行，A1–A9 文档不一致已改。
  验证：主评测 Python 224 项、registry 检查、`git diff --check` 均 exit 0；链接检查 216 个文件仍为原有 15 处历史断链。安全复审两轮、文档核对一轮已完成；对最后改动的确认复审因 HTTP 503 未运行，待补。
  遗留：#15～#17、#2/#12、D130 豁免与 push 待作者；裁判型号进评测记录、主栈派发前预留见开发建议 4.4 第 9、10 项；另一会话新增的未跟踪文件 `crates/soulcore/tests/a15_scoped_preference_e1_boundary.rs` 本轮未动。
- 2026-11-06 确认复审与 #15/#16 材料：第三轮安全复审确认上轮修正到位、无新扩大；核对发现主栈联系人哈希其实是导出内匿名序号的哈希（EXP-007～009 共 394 个逐个对上），D124、STATUS 与 #16 改为只有 voice 的 uid 哈希不算匿名标识，D131 ② 改为“除非作者另行写入决定”；#15 改为 D1 重跑授权（只有 D1 有入口），要点、回复与命令写入语音计划；新增“语音 D2–D4 入口”与 N-10，排在 N-9 之后。
  验证：哈希核对只读仓库内的已提交记录与源码，未读私有目录内容；`git diff --check`、表格列数与 STATUS 32 行通过，链接检查 217 个文件仍为原有 15 处历史断链。只改文档，没有真实调用。
  遗留：本轮独立复审因子 agent 连接中断两次未能运行，待补；N-9 正由另一会话改 `scripts/soul-eval/`，本会话未碰该目录代码，主评测 Python 套件本轮未跑；#15、#16 待作者。
- 2026-11-06 本机合成工程与 V5-1：N-3 联系人编号占位（`4b341ae`，独立评审通过，应改项转 N-3 续）、N-5 core/fake 一致性测试（`8fda8f8`）、N-8 handoff 减负、V5-1 三本账首个切片（`c1f99ca`，本地模板的婉拒、暂缓两句改为与 E1 立场一致）；D132 记下作者“按图开发”的指示。
  验证：soulcore 受影响测试程序 16 个、soul-draft 118 项、桌面一致性测试与 tsc/eslint、fmt 与严格 Clippy 均 exit 0；根与桌面完整 workspace 未跑，放到集成步骤。只用合成数据，没有真实调用。
  遗留：V5-1 独立评审、N-3 续、N-9 进行中；N-4、N-6、N-7 排在其后；A15 方向待作者。
- 2026-11-06 N-9 裁判型号进评测记录（`67a98d2`）：配置与每条结果记生成、裁判型号，续跑、导入与复用缓存时型号不同或缺失即拒绝；voice 校准裁判不一致时以固定码停止，报告记型号；独立评审两轮通过（应修 2 项与小项已改）。
  验证：主评测 Python 232 项、voice 75 项 exit 0；8 处修复逐一撤回时对应测试均失败；线路测试经真实回放桥核对生成与各评判步骤的型号。只用合成数据与本机回环，没有真实调用。
  遗留：selfqa 题集与公开报告不记型号；N-9 之前的运行与缓存不能再续跑或复用（#17）；V5-1 两项应修与 N-3 续进行中。
- 2026-11-06 N-3 续登记字符串从长到短替换（`5971fd0`）：名字与账号合成一张表从长到短替换，已写的占位不再参与匹配，短名字不再把联系人编号或更长的名字拆开；独立评审通过，注释小项已改。
  验证：soul-policy 111、soul-egress 25、soul-draft 118、soulcore 8 个测试程序 183 项、fmt 与严格 Clippy exit 0；4 项反例在旧代码上失败。只用合成数据。
  遗留：一字符名字仍会拆碎未登记的手机号与邮箱、部分重叠时留下碎片，均为旧有问题，转 N-3 再续。
- 2026-11-06 V5-1 评审应修（`33d4f8e`）、N-4 改名（`8a3c497`）、N-6 探针迁出（`6e53325`）：带手选记忆不用 D109 人物／场合偏好，辅助事项材料以已有拒绝码拒绝，模板未用的记忆不记引用，婉拒句改为“这次我没法答应”；`EvaluationScore` 等两处改名，提示词逐字不变；13 个研究探针移入 `tests/research/`，CI 另设一步照跑。三项独立评审均通过。
  验证：soul-draft 118、soulcore 受影响 5 个测试程序 36 项、soul-policy 111、探针 68 通过 20 忽略、fmt 与严格 Clippy exit 0；三处新保护逐一改坏时对应测试均失败；denylist 剩 2 处（#18、N-4 续）。只用合成数据。
  遗留：根与桌面完整 workspace 未跑，放到集成步骤；N-3 再续实现中，N-7 在其后。
- 2026-11-06 N-3 再续重叠区间一次替换（`0657fb0`）：登记名字、账号与手机号／邮箱规则都在原文上找位置，重叠的合成一段替换，一字符名字不再拆碎未登记的号码，部分重叠不留碎片；去空格名字再规范化。
  验证：新增 3 项测试 8 个用例在旧代码上全部失败；soul-policy 与 soul-egress 139 项、soulcore a15 与 draft_commands、fmt 与严格 Clippy exit 0；单次处理约 4 KB 由约 124 µs 增至 182–285 µs。只用合成数据。
  遗留：邮箱句末带 `.`／`-` 时本地部分外发（旧有），转“N-3 邮箱句末”；一字符名字会占位普通句中的同一字符（多遮，不是泄露）。
- 2026-11-06 N-7 ipc_roundtrip 拆分（`5c9c6a4`）与 N-3 邮箱句末（`d63ab4a`）：桌面测试 4580 行拆成根文件 278 行加 13 个主题子模块，纯移动；邮箱后紧跟句末 `.`／`-` 时域名先截到最后一个字母数字，`li.lei` 不再外发。邮箱修复独立评审通过。
  验证：拆分前后测试名单同为 86 项，原文件每行都在新文件中、只新增模块声明等 52 行，84 通过、2 项真实采集测试照规定跳过；邮箱新测试 4 例中 3 例在旧代码上失败，soul-policy 与 soul-egress 140 项、fmt 与严格 Clippy exit 0。只用合成数据。
  遗留：无点域名（`name@localhost`）仍只占位 `@localhost`，旧有、低风险，未排；邮箱实现者子 agent 因 Cursor 账单问题中断，改由主线程实现。
- 2026-11-06 集成（`d63ab4a`）：根 workspace 全量测试（跳过 `windows::runs_on_windows`）1970 项中 2 项失败——denylist 自检（剩 2 处，#18 与 N-4 续，预期）与 `soul-api` 凭据文件权限测试；根严格 Clippy、桌面全量测试（跳过三项真实采集）与桌面严格 Clippy 均 exit 0。
  凭据测试失败与本轮改动无关（本轮未改 `soul-api`）：会话终端以管理员身份运行，新文件所有者是 BUILTIN\Administrators，不等于唯一授权账户；普通终端下应通过，未验证。
  遗留：请作者在非管理员 pwsh 里跑 `cargo test -p soul-api --lib --locked windows_file_is_protected` 确认。研究探针步骤（N-6）不在本次集成内，已在 N-6 单独跑过。
- 2026-11-06 语音 D2–D4 入口（`bced45c`）：`stability.py` 加 D2、D3、D4，与 D1 共用会话账本与上限；停下的会话（含开会话后、第一次派发前就停下与用量超过预留）不再派发，阶段可跳过不可倒回，D4 不派发、停下可重跑；#15 与语音计划的授权材料改为 D1–D4，前提改为在含 `d63ab4a` 的干净工作区重建回放桥。
  验证：voice Python 108 项通过、无跳过，10 个变异各被对应测试拦下；命令块在 pwsh 7.6.9 与 PowerShell 5.1 下解析无误，现有回放桥被拒；独立只读评审三轮加一次确认（通过），发现均已改。只用合成数据与本机回环，真实调用 0。
  遗留：回放桥待会话在干净工作区重建并在回执写明 HEAD；D3 的 31 对首次外发、无点域名邮箱漏洞、D1 噪声标志的可比性与容错派发（D3 一次跑完约 18%）待作者定（#15）；N-4 续、N-10 可以开始。
- 2026-11-10 V-16（`9f75f42`）：voice 的报告（校准、第二裁判、评测、D1）写集合内序号 `contact_id`，私有集合里的 uid 哈希只用于采样；EXP-006 四份 10-30 记录在当前版本把 4 个哈希换成 `r_a`～`r_d` 并加说明；离线回放缺口诊断改写导出内序号，在线链路照旧剔除。D1 为编序号在本机多读 `dev.jsonl`，与校准时不一致就在写入和派发前停；请求、账本、停止规则不变。
  验证：voice Python 111 项、回放缺口诊断 36 项通过、无跳过，研究登记检查 exit 0，`research/` 下不再有 64 位十六进制串；独立只读评审一轮通过，三项应改（两处测试缺口、开发建议旧说法）已改，原先存活的两个变异复测被拦下。只用合成数据，没有读仓库外的私有目录。
  遗留：旧版本的哈希仍在 git 历史与 origin 上（作者定不改写），本地替换待 push；仓库外的私有集合与 10-30 旧报告仍带哈希；`case_id` 内嵌本人回复的消息编号、采样名额按哈希顺序轮转（评审指出，旧有，不在 #16 范围）未处理；D1 的 dev 核对在开会话之后，不一致会用掉会话目录。
- 2026-11-10 N-4 续（`14f6d24`）：回放桥的质量评判操作改名为 `quality`，voice 的 `evaluate()`、V0 估算与测试同改；用途、提示词、裁判型号、完成上限、脱敏与审计不变，旧名在本地被拒（`INVALID_OPERATION`，没有请求、没有审计行）。新增一项测试：voice 传给桥的每个操作名都得是桥源码认的名字——假桥什么名字都应答，名字对不上要到真实运行每例第 3 次调用才暴露，那时起草和盲判已经发出。
  验证：回放桥重建，Rust 21 项、fmt、`soulcore` Clippy、voice 113 项通过、无跳过；改名相关的 wire 测试在旧桥上失败，4 个变异被新测试拦下。独立只读评审一轮（修改后可以提交），两项应改（正则换成读语法树、denylist 说法）已改，改后没有再送评审。只用合成数据与本机回环。
  遗留：denylist 2 处减为 1 处，已提交的代码仍 exit 1，等 N-11；N-11 的三个文件自 11-07 起在工作区未提交（另一会话，本会话没有动），这次重建带着它们（盲判提示词与 HEAD 逐字节相同），不是语音 D1–D4 要求的干净重建，现有桥仍会被作者命令拒绝。
- 2026-11-10 N-11（`9dd4f4e`）：作者当天指定本会话接手另一会话 11-07 留下的未提交改动。盲判提示词逐字移到 `soul-policy/src/e1_blind_instruction.rs`（与上一提交的字面量比对一致），xtask denylist 只豁免这一个文件，豁免处与文件头写明撤销条件；denylist-audit 与自检回到 exit 0。与任务行不同的两处：质量评判那条没有命中，留在被扫描的 `e1.rs` 里，没有放进扫描看不见的文件；文件平放在 `src/` 下，因为原先的 `src/e1/` 目录让 `tests/net_guard.rs` 的许可构造检查读目录失败，安全测试没有动。
  验证：fmt、soul-policy 116、xtask 39、soul-egress 25、根 workspace 严格 Clippy、e0-audit、schema-freeze 通过；新测试要求豁免文件只有这一个常量、只命中“评分”一处，三个变异均失败。独立只读评审一轮（修改后可以提交），三项应改已改，改后没有再送评审。随后在没有未提交改动的工作区重建回放桥（HEAD `9dd4f4e`，11-10 07:41:58），回放桥 21 项与 voice 113 项通过。
  遗留：之后每有改 Rust 的提交都要再重建回放桥；11-06 之后没有重跑根 workspace 与桌面的全量测试；作者若要把质量评判那条也移走，另说。
- 2026-11-10 N-10 调查（未改代码）：预留量只能由主桥按实际请求体算（请求体字节数 + 完成上限 + 65,536 余量，同回放桥；`ApprovedGeneration::with_completion_limit` 已有，生产代码不用改），所以每次模型调用要先离线预备、再派发，共两次桥进程。桥把预留量和调用方给的编号写进审计的 dispatch 行；`dispatch_policy.py` 按账本算已占用（有已知用量取用量，在途、用量未知、崩溃遗留都按预留），本进程里还没落账的请求按编号在内存补计，将超即停；没有预留的在途或未知用量记录按账本无效处理。`build_sets.py`、`mcp_server.py` 接同一策略，不带策略的 `Bridge` 不再能派发。
  分三次提交，每次保持测试通过：① 主桥增加可选的完成上限、离线预备和预留记录；② Python 策略与接线，约 30 处假桥与合成账本跟着改；③ 主桥改为缺少完成上限或预留即拒绝，再改 D131 ② 与 STATUS。`probe_status.py` 不在允许范围内，③ 之后它的请求会被桥拒绝。
  待作者过目的一个取值：完成上限拟取 8192（序列化器允许的最大值），只为给出上界、尽量不改变现在不设上限时的输出；改小会多截断，随时可调。
- 2026-11-10 N-10 ①（`4d6d21c`）：主桥新增三个可选字段，都不带的请求与原来一样（请求体、审计记录、回答不变）。`prepare` 离线回答这次请求要预留多少（传输层同一个序列化器算出的请求体字节数 + 完成上限 + 65,536），不读密钥、不建审计文件、不开连接；带 `completion_limit` 的请求只有预留编号合规、数量够才会读密钥并发出，发出的请求体带这个上限；预留编号与数量只写在审计的 dispatch 行。带上限的请求，回答里会重复这个上限，旧桥不会，②可据此识别。
  验证：测试先写，在旧桥上按预期失败；真实主桥加本机回环逐项核对裁判、四种起草、对话与 agent 的预留量等于实际收到的字节数加上限加余量；24 个变异全部被测出。fmt、根 workspace 严格 Clippy、denylist、主桥 15 项、回放桥 24 项、主评测 Python 239 项、voice 113 项通过。独立只读评审一轮（修改后可以提交，无阻塞），四项应改已改，改后没有再送评审。提交后在没有未提交改动的工作区重建两个桥（HEAD `4d6d21c`，回放桥 11-10 09:28:06）。
  遗留：现在还没有调用方用这三个字段，主栈上限缺口不变，等②③；②要把新的拒绝码列为致命，并处理“每个在途或用量未知的请求按 8192 上限至少占 73,728，约 40 个就到 300 万”；离线预备不查型号白名单（派发时仍会拒绝，不外发）。
- 2026-11-10 N-10 ②a（`7ecf1c7`，②拆成记账与接线两次提交）：`dispatch_policy.py` 读 dispatch 行上的预留，在途、用量未知、崩溃遗留的请求按预留量占上限，用量已知后换成实际用量；新增 `reserve`/`release`，放不下即停且本进程内不再放行；用量超过自己的预留、账本里已知用量加占用超上限也停。
  验证：测试先写；主评测 Python 260 项通过；40 个变异（含评审指出放过的 15 个）全部被测出。独立只读评审一轮（修改后可以提交，无阻塞），三项应改已改（补 7 个测试、停止原因在锁内写回、限制写进模块说明），改后没有再送评审。只用合成数据，没有真实调用。
  遗留：还没有调用方预留，缺口不变，等②b 接线与③；预留被拒的停止只记在进程内存里，换进程续跑按账本重算、有余量会继续（要不要落盘待作者定）；一个账本只支持一个进程，`build_sets.py`、`mcp_server.py` 现在没有运行锁。
- 2026-11-10 N-10 ②b（`62e4306`）：`Bridge.call` 与 MCP 的 `StdioBridge.call` 对每个要外发的请求先离线预备、在策略里占额度、再带完成上限 8,192 和预留派发；放不下不发并停（`TOKEN_LIMIT`），在途与用量未知的请求一直全额占着；没有策略、或策略读的不是桥写的那个账本，一律不发（`DISPATCH_POLICY_REQUIRED`）。`build_sets.py`、`mcp_server.py` 接同一策略，各有 `--token-limit`（最多 300 万，`DispatchPolicy` 不再接受更大的值），并给账本所在目录加运行锁。任务行之外顺带改了 `run.py`（共用上限常量、两处说明文字、报告多一项 `reserved_tokens`）、`judge_calibration.py` 的原因表和 README。
  验证：主评测 Python 304 项、voice 113 项通过；63 个变异在临时副本上全部被测出（起初漏 4 个，补了测试）。独立只读评审一轮（修改后可以提交）：阻塞 1 项——`build_sets.py` 接上策略后不再“第一次传输失败即停”（回环全部掐断时由发 1 个变成发 3 个），已按评审给的最小改法修好并加测试；应改 4 项已改（Windows 上 key 变量名大小写不一致时预备进程能读到 key、预备之后的停止复查没有测试、断言失败会打印环境变量、README 漏一条限制）。改后没有再送评审。只用合成数据与本机回环，没有真实调用；没有改 Rust，两个桥不用重建。
  遗留：主桥仍接受不带上限的请求（③），`probe_status.py` 没有接；N-10 之前的旧账本里没有预留的派发行，用量未知时仍按 0 计（下一步补规则，补上后这类旧账本不能续跑）；端点不回报用量时 300 万发不到 40 个请求；请求体多了完成上限，与此前的运行不完全可比；`build_sets.py`、`mcp_server.py` 现在受账本全部停止规则约束（同一账本出现过 401/403 等，之后不再发）；完成上限取 8,192、“装不下”的停止只记在进程内存里，两项待作者定。D131 ② 等③做完再改。
- 2026-11-10 N-10 ③、②c（`c948e03`、`095d9ec`）：主桥在读 key 之前拒绝没带完成上限（`completion_limit_required`）或预留缺失、不合规、不够的外发请求，原来“不带上限照旧发出”的路径删掉，本机操作（选材、非起草工具）不需要这两样；`dispatch_policy.py` 读完整个账本后，还有既没带预留、用量又未知的派发行就停（`UNRESERVED_DISPATCH`，不替换更早的停止原因），N-10 之前的这类旧账本不能续跑。D124 行与 D131 ② 加了 11-10 更正，只记现状、不授予运行。
  验证：测试先写；主桥 17、回放桥 24、主评测 Python 316、voice 113 项与 fmt、根 workspace 严格 Clippy、denylist 通过；策略 58 个、接线 63 个变异在临时副本上全部被测出（接线那套有两个变异的匹配串跟不上后来的改动，其中一个在②b 评审修复后就对不上了，改好后在最终代码上重跑）。独立只读评审一轮（修改后可以提交，无阻塞），四项应改已改，改后没有再送评审。提交后在没有未提交改动的工作区重建两个桥（HEAD `095d9ec`，11-10 14:22:58），上述测试在重建后重跑通过。只用合成数据与本机回环，没有真实调用。
  遗留：主栈是否恢复 D124 真实运行等作者确认；评审新指出端点对同源地址回 307/308 时同一请求体最多发 3 次、账本只记一次（安全底座 `soul-egress`，没有处理，须单独立项并独立评审）；总量只由 Python 策略把守，桥只查单个请求；`probe_status.py` 没接入，请求被桥拒绝，EXP-009 卡片与开发建议里提到复用或扩展它的两处已过时，没有改；没有 `run.py --resume-from` 读这类旧账本的端到端测试（按读代码会停并以 2 退出）；完成上限 8,192 与“装不下”是否跨进程保留待作者定。
- 2026-11-10 D134 与 V5-2 补评审（`dbcff91`）：作者选定双线并对具体安排回复“可以”，记为 D134；队列加 V-17、V-18、U-1、N-13，M1-3 与 #3 取消。V5-2（`587a678`）当时的独立评审因服务中断没有留下结果，这次补做（只读代码）：通过，无阻塞——`material()` 是本人摘录进 E1 的唯一构造点，生效、停用两态以 `SCOPED_PREFERENCE_LOCAL_ONLY` 拒绝，已遗忘时是选不到（另一拒绝码），三种状态都发不出确认说明原文；没改 schema、DTO、界面，`put_memory` 语义不变。
  验证：主线程在 `dbcff91` 上重跑 a15 边界测试 10 项通过；评审本身没有编译或跑测试。评审子 agent 用的是当前会话模型，ADR-001 指定的 gpt-6.1-sol/high 在 Cursor 里不可用。
  遗留：两项应改（测试缺口）与一项小项（被拒后旧准备未丢弃）转“V5-2 续”；批准时不重查 D133 未改（产品路径已被确认偏好时的作废挡住）；用户手动把说明文字另存成普通记忆再勾选发出，属于本人明确选材，不在 D133 范围。
- 2026-11-10 V-17（`27cbb50`）：语音运行器对“没收到回复”的派发（桥回 `TRANSPORT_FAILED`、无用量、无状态码、阶段为 connect 或 unknown、不是 HTTP 解析失败）在账本记一行 `transport_failed`，预留一直全额占着上限，等 30 秒原样重发；每次派发有结果后都按主栈的阈值判断（连续 3 次，或满 20 次后超过一成）；只剩这类占用的会话可以接着跑，占用、派发数与失败数从账本恢复并写进报告；`diagnostics.py` 由重发的那次顶替配对。实现者子 agent 中途出错退出（当时 143 项测试里 20 项失败），主线程接手补完。
  验证：测试先写；voice 152 项通过、无跳过（含真实回放桥的本机回环；桥为 11-10 14:22 构建，其后没有改 `crates/` 的提交）；判断“没收到回复”的条件 13 个变异全部被测出。独立只读评审一轮加一次增量复核，均通过、无阻塞：首轮指出的真实漏洞（正文被截断的 401 会被当成没收到回复，一直重发到上限）先用回环测试复现再修，其余应改与小项已改；复核后按其建议加的最后一处（收到的字节不是合法响应头时立即停）与补的测试没有再送评审。评审子 agent 用的是当前会话模型。只用合成数据与本机回环，没有真实调用。
  遗留：响应头只到一半连接就断时，出网层同样报 unknown，分不出是不是 401，会重发、最多连续 3 次即停（与“先读正文后看状态码”一起记入 N-13）；“没收到回复”不等于对方没收到，同一请求可能被端点收到两次；新会话前 20 次只按连续 3 次停，最坏 14 次没收到回复才停（同主栈）；语音计划的授权材料已按 D134 改好，等 V-18 评审后一起提交；真实运行仍等 #15。
- 2026-11-10 U-1（`823746b`）：进入一对一会话模式自动读一次会话列表；点一个不超过 250 条的会话，读完元数据后默认选中最近一条正文可用的收到消息并在本机预览；从资料库进入时一次点击核对并预览所选消息；改目标、条数或意图会丢弃手里的片段，丢弃得到确认且期间没有别的来源变化时，会话与时间线留在屏幕上。预览前按元数据把前文缩到核心会接受的范围（只缩不跳，写明要几条、带了几条和原因），返回校验按实际请求的条数收紧（U-1b）。准备模型请求、批准、带原文二次确认、写本机模板仍各等一次点击；`core.ts`、`fakeCore.ts`、共享 DTO 与 Rust 没改。
  验证：桌面 vitest 83 个文件 1007 项、tsc、eslint 通过。独立只读评审一轮通过、无阻塞；两项应改（本页丢弃在途时别处只改一次来源，要等丢弃返回才清空，补了测试并写进注释；片段用掉后缩短说明保留）与五条小项已改，改后没有再送评审。评审后补的测试没有先看到失败，改用把页面改坏 10 处来确认，全部被测出。实现与评审子 agent 用的是当前会话模型。只用合成数据。
  遗留：只在 jsdom 与假核心上验证，没有在真实应用窗口走过，步骤是不是真的少了要作者实际用一次才知道；超过 250 条的会话仍从最早一页显示、不默认选中，回复最近的消息得从资料库进（U-2，要改 Rust 与 `core.ts`，等作者决定）；资料库所选消息不在已读那页时按填写的条数请求，遇到不可用消息由核心整段拒绝；长会话连读 6 页的那条测试在机器忙时会超过默认 1 秒，已放宽等待。
- 2026-11-10 V-18（`e179931`；语音计划授权材料与本回执同一次提交）：`identifiers_draft.py` 由作者在本人终端对已获准的 `history.jsonl` 运行，只读这一个文件、不联网，屏幕只打印一行计数，写出仓库外的草稿表（运行器原样接受）和只在本机看的核对清单。账号按顺序取脱敏器不整段替换的地址里 `@` 前面的部分（域名没有点，或用全角 `＠` 写的）、发言人、会话编号；名字只从 `@`、`＠` 提及里猜，清单开头逐条写明猜不到什么，并列出每项在正文别处出现的次数。语音计划的 #15 授权回复模板、标识表草稿命令与“跑完的把握”一并提交。
  验证：工具测试 29 项、voice 整套 181 项通过、无跳过；52 处内存变异全部被测出。独立只读评审一轮加一次增量复核：首轮 1 条阻塞（括号或引号开头的昵称不出候选、带空格的只截到第一段而清单没说）已改，复核通过、无阻塞；复核的两项应改（清单开头补“只由标点组成的昵称不出候选”、失败清理的测试没钉住“只删本次新建的”）与小项已改，其中全角 `＠` 地址与“任何原因停下都清理”两处先看到测试失败再改。首轮评审后重写的那批测试没有先看到失败，以变异检查代替；复核后的改动没有再送评审。评审子 agent 用的是当前会话模型。只用合成数据，没有对真实 `history.jsonl` 运行过。
  遗留：名字只能靠作者照清单补（没被 @ 过的真名、外号、备注名都不在草稿里）；域名不是 ASCII 的邮箱与紧跟在英文后面的提及（`ok@Syn.Thetic`）不处理也不计数；脱敏器邮箱规则的三处缺口记为 N-14，未修；“100 万行约 1 分钟、约 200 MB”是主线程在合成数据上测的，评审只独立验证到 40 万行；真实运行仍等 #15。

## 附录 A：`/goal` 文本（已废止，见 D128）

在附录 B 启动的会话里发送：

    /goal 按 docs/plans/2026-10-28-long-run-development-plan.md 持续推进本机可做的工作，直到第 5 节与 §5.1 预批准池都没有可做项。顺序：M 线 → E 线 → P 池；每个周期按 §2.2 只推进一项并本地提交。等作者的项标“等作者”后跳过，不因此停下；按 §2.3 区分硬停与跳过，只有硬停条件才结束本轮。子 agent 任务卡原样写入 §2.4 边界。只做本机合成开发、测试、文档和本地提交；不联网、不读真实数据、不下载或安装、不 push。队列耗尽时在第 8 节写一份合并交接（每个等作者项：要作者做什么、可复制的命令、结果放哪），然后停下。被阻塞或队列耗尽都不算 goal 完成；M1 完成标准仍以第 3 节为准。

作者交回结果时发送（替换方括号）：

    作者已处理第 4 节 #[编号]：[一句话结果；输出位置]。把 #[编号] 改为“已处理”并写日期，依赖都已满足的第 5 节项改为“可做”，然后按 §2.2 继续，规则同当前 /goal。

M1 完成后，作者确认下一个里程碑，再按同样格式设新的 `/goal`。

## 附录 B：作者命令（已废止，见 D128）

启动（本人终端使用 `pwsh`；下列脚本保留 5.1 兼容写法）：

    $ErrorActionPreference = 'Stop'
    New-Item -ItemType Directory -Force -Path 'E:/Project/Soul-longrun-logs' | Out-Null
    Set-Location 'E:/Project/Soul'
    codex -s workspace-write -a on-request -c 'sandbox_workspace_write.network_access=false' --add-dir 'E:/Project/Soul-longrun-logs'

默认不开放 `~/.cargo`：开放后 `.cargo/bin` 也可写，等于允许安装。M0-1 若确认 cargo 构建因缓存写入被拒，再在启动和恢复命令末尾加 `--add-dir "$env:USERPROFILE/.cargo/registry"`，并在第 6 节记下。

会话中断后接着做：用同样的参数加 `resume --last`，即 `codex resume --last -s workspace-write -a on-request -c 'sandbox_workspace_write.network_access=false' --add-dir 'E:/Project/Soul-longrun-logs'`；`/goal` 存在会话里，恢复后继续。会话找不到时，新开会话，让它先读本计划第 4、5、8 节，再发附录 A。

第 4 节 #1（先复用本机已有工具，缺失才由作者下载；下面的下载和公告更新命令仅由作者在本人终端运行）：

    $ErrorActionPreference = 'Stop'
    $dir = Join-Path $env:USERPROFILE 'tools\cargo-deny-0.18.2'
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $archive = Join-Path $dir 'cargo-deny.tar.gz'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/EmbarkStudios/cargo-deny/releases/download/0.18.2/cargo-deny-0.18.2-x86_64-pc-windows-msvc.tar.gz' -OutFile $archive
    tar -xzf $archive -C $dir
    if ($LASTEXITCODE -ne 0) { throw 'cargo-deny extraction failed' }
    $exe = Get-ChildItem -LiteralPath $dir -Filter cargo-deny.exe -Recurse | Select-Object -First 1
    $env:PATH = $exe.DirectoryName + ';' + $env:PATH
    Set-Location 'E:/Project/Soul'
    cargo deny --locked check --config deny.toml
    "root deny exit $LASTEXITCODE"
    cargo deny --manifest-path apps/desktop/src-tauri/Cargo.toml --locked check --config (Join-Path (Get-Location).Path 'deny.toml')
    "desktop deny exit $LASTEXITCODE"

公告库不可用或固定工具无法解析时，两条命令末尾各加 `bans licenses sources` 重跑；本机自主运行必须加 `--offline`，桌面配置使用根目录的绝对路径。分别记录 advisories 失败或未执行及原因，不算通过，push/发布前补齐。
