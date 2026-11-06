# Soul 交接

## 工作区收敛（2026-11-06）

本轮按作者要求“只保留一个最新的工作区”，属于重整计划第 0 步的入口维护。**现行唯一工作区是 `E:/Project/Soul`，在 main 上且干净，`git worktree list` 只剩这一项。**下方各节（含 2026-11-04 两节）写的“有效工作区”及原目录、voice、q203 现场只描述当时状态，以本节为准。

- 合入：Codex 集成工作树中未提交的 v0.5 感知与建模材料（D129、PLAN_INDEX 入口、详细设计、11-04 采纳方向归档、评阅回执、框架图及其源文件）原样单独提交为 `4a470d2`；唯一改动是删去详细设计末尾两行空行，以通过 diff 检查。
- 核对：旧现场 `E:/Project/Soul`（原在 `8aae8f3` detach）与 main 全部历史逐文件比对，不在 main 历史中的只有 8 个 pyc 缓存、被 D117 修订的旧 D3 文字、D128 已废止的 `/goal` 段与 `scripts/longrun` 启动器，以及被 `80fb07f`/`5769e5c` 取代的 autodev 早期稿；作者 D124 原文在 main 中逐字存在。核对后本目录切到 main，重算的工作区树与 HEAD 相同。
- 移除：Codex 集成工作树 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`、`E:/Project/Soul-voice`、q203 与 q200 残留目录（各只剩一份已在历史中的 `.cargo/config.toml`），以及 `.codex/worktrees` 下 4 个空目录（`branch-convergence` 等）；随后 `git worktree prune`。两处 `target/` 缓存合计约 6 GB 一并释放。
- 备份：`refs/backup/20261106-workspace-consolidation/` 下 4 条引用，分别是旧现场、Codex 工作树、q203 残留的完整快照，以及 voice 原 HEAD `604bfc2`。仓外 `E:/Project/Soul-longrun-logs/workspace-consolidation-20261106/` 有 `workspace-backup.bundle`（含上述引用与 main，`git bundle verify` 通过）及移除前的 worktree 列表、status 与引用清单。恢复单个文件用 `git restore --source=<备份引用> -- <路径>`，恢复整个现场用 `git worktree add --detach <新目录> <备份引用>`。
- 保留：`refs/t3/*`、`refs/codex/*` 与 4 个 stash；`soul-integration-20261029`、`soul-pilot-cleanup` 中 Codex 的名称标记文件；其他项目的 Codex 工作树；本目录被忽略的缓存（`target/`、`node_modules` 等）。T3 Code 或 Codex 中绑定旧路径的会话已找不到原目录，继续开发请在本目录新开会话。
- 影响：引用 `E:/Project/Soul-voice` 或 Codex 工作树的作者命令，改在本目录运行。`replay_eval_bridge` 与 `soul_eval_bridge` 原是 10-31 旧构建，同日稍后已按 test profile 重建（含 11-04 加固与 D131 模型白名单）。
- 同日稍后：D130 把 2026-10-22 及以前的文档移入 `docs/archive/void-20261106/` 作废；D131 统一并存冲突（D124 两份原文合并为更严格的一条、M1-6 由语音 D1–D4 取代、评测栈禁用 gpt-5.6-sol、主栈单次 token 上限降到 3,000,000），并实际运行两个桥的 Rust 测试与两套 Python 单测。下方各节提到的 D124 冲突、M1-6 与旧桥构建以此为准，当前状态看 [STATUS](docs/STATUS.md)。

收敛本身只做 Git 引用、文件比对与文档检查，未运行应用测试、构建、真实采集或模型请求；D131 的重建与测试见上一条。均未 push。下一阶段见[开发建议](docs/plans/2026-11-06-next-stage-recommendations.md)。

## 分支清理与恢复入口（2026-11-04）

本轮由作者要求清理无用分支并把有用成果集中到 main，属于重整计划第 0 步及长计划 §8.3 的集成收尾。有效工作区为 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`；下方各旧回合的“保留分支”“未 push”只描述当时状态，以本节结果为准。

- 9 条本地非 main 分支的提交均已被 `main @ bf446f9` 包含，本轮没有新增产品代码或重复合并。解除旧工作区的分支绑定后用 `git branch -d` 删除，未使用 `-D`。
- 远端 63 条非 main 分支已在一次 `git push --atomic` 中删除，同时把 main 从 `981ea95` 快进到 `bf446f9`。每条删除带精确 tip lease，main 保持普通快进；push exit 0，随后 `ls-remote --heads origin` 仅返回该 main，`fetch --prune` 后本地仅 main、origin/main 和 origin/HEAD。
- 远端分叉分别由两名 `gpt-6.1-sol/high` agent 只读核验：统一闭环设计、算法与旧安全修复已被现行实现吸收；22 条 BeadFlow 为独立产品历史，不并入 Soul。历史预测/编排候选在备份的 `ae8119d:.agent_workspace/predict/ESSENCE.md`，不构成现行决定、运行证据或实现授权；必要时只读提取该单文件复评，不恢复旧工作目录或 prompt。
- 删除前创建 `E:/Project/Soul-longrun-logs/branch-cleanup-20261104-115946/Soul-branches-before-cleanup.bundle`。`git bundle verify` exit 0；在独立 bare 检验库实际恢复后，全部 74 条实际引用（10 本地、64 origin）逐条 SHA 相同、0 差异。`origin/HEAD` 是清单中的额外别名，不计为独立分支。完整清单、删除回执及恢复方法见该目录的 `refs-to-restore.txt`、`local-deletions.csv`、`remote-delete-plan.csv`、`RECOVER.md`。
- `E:/Project/Soul` 在原 `8aae8f3` detach，782 条 status 与盘点完全一致；`E:/Project/Soul-voice` 在原 `604bfc2` detach，仍干净。q203 目录实际仍存在，仅 `.git` 指针缺失；用显式 worktree git-dir 的 `update-ref --no-deref HEAD` 在原 `5dd8e4c` detach，index 的 52,596 字节及写入时间保持，目录和失效登记保留，未 prune、移动或删除工作区。

本轮验证限于 Git 引用/快进关系、bundle 实际恢复、工作区状态与 q203 index 保留、文档和源码零差异检查。未重跑应用测试、真实采集或模型请求；未核验 PR、hosted CI 或人工验收。GitHub CLI 未登录、未认证 API 返回 404，未读取凭据。直连 GitHub 的连接重置/443 超时后，仅单次 Git 进程复用 Windows 已启用的 `127.0.0.1:10808` 系统代理恢复访问，未改全局设置。

运行时复用已有 pwsh 7.6.5，未安装工具。首次备份比较误含 origin/HEAD 别名、一次空 status 管道未生成文本文件、一次 `-join` 比较表达式有歧义，均停止于对应检查处，随后定向修正；初始失败及复验说明留在该备份目录，不记为首次全通过。下一完整产品结果与 M1/voice 限制仍以 STATUS 和原计划为准。


## 当前恢复入口：回放桥合成修复（2026-11-04）

适用项目与有效工作区：Soul，`C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`。起点 `main @ 7ac62d5`，本片在已有隔离 worktree 的 `codex/replay-bridge-hardening-20261104` 开发；实现 `5cbd7bc` 已提交并快进本地 main，工作分支引用保留。属于[本人声音计划](docs/plans/2026-10-30-owner-voice-plan.md)的 M1 可信评测准备。作者现在能用本机 loopback 验证批准、审计、脱敏、错误分类与停止结算的实际衔接；这不产生本人声音质量或 M1 校准结论。

### 成果与决定

- replay 桥保留模型、提示词、操作名与原预留计算，通过 `capabilities::prepare_approved` 获取 owned 单次批准；消费式 completion cap 沿用既有范围，首设后只能保持或降低。派发审计持久成功才执行，不再自行裸 send。
- 复用主桥严格审计路径检查，支持原裁判 `gpt-6-sol`；匿名序号与绝对审计路径由 runner 显式传入。审计只保存固定元数据，派发标记不等于远端收到；HTTP、传输分类、耗时与数字 usage 各自保留已知或未知。
- 输入 JSON 的 key/字符串叶子和输出正文均脱敏；结构化裁判正文额外解码一层，防止 JSON 转义在 Python 恢复已知姓名、账号或凭据。凭据回显拒绝，保留数字用量。最终审计写失败同样保留已收到的 usage/status/dispatched/elapsed，移除正文。
- runner 与 stability 的真实入口要求显式 `--identifiers`，不扫描其他来源；已知用量先结算再停止错误、降级或不可评分结果，未知保留预留。已停止流程不会再准备、落盘请求或派发，不自动恢复历史 D1。

### 验证与剩余限制

实际合成证据在 `E:/Project/Soul-longrun-logs/replay-hardening-20261104/`：Rust 原反例 2 项失败、裁判模型审计 1 项失败；旧实际桥的一次 loopback 确认无派发前审计、姓名/账号/电话泄漏及缺少可评分标记。独立评审又发现内部 JSON 转义遗漏，新增反例实际失败后修复并定向复核，无残留具体阻塞项。所有真实模型调用为 0，不读取真实聊天、私有导出、旧真实日志或凭据。

修复后实际通过：replay Rust 19 项、主桥 Rust 7 项，两个桥重建；voice Python 72 项、主评测 Python 222 项；policy/egress 与核心授权合成回归 168 项（其中核心 36，`ephemeral_endpoint` 当前配置为 0 项）。上述命令均 exit 0、无 ignored/skip。根 fmt 首次仅本片格式差异，定向格式化后通过。受影响 Rust 目标（soulcore/policy/egress all-targets、test profile）的严格 Clippy 首次报测试模块位置，移位后原命令 exit 0；主桥 main、审计运行体与测试块逐字保留证明见 `layout-only-proof.json`。布局调整后再跑 19+7、重建两个桥，并复验实际 wire 15 项、主桥 audit 6 项，均 exit 0；两套全量 Python 的行为证据复用，不重复其余未变路径。

schema 与 E0 均 exit 0；denylist 实际扫描 209 个文件，仍为 e1 指令/评测命名与 replay `score` 操作的原 7 处，exit 1、无新增，保留失败。全部命令、数值退出码及日志索引见本周期 `verification-results.json`，静态分项另见 `repository-static-results.json`。独立只读安全评审使用 `gpt-6.1-sol/high`，先报告具体 JSON 转义反例，修复后定向核验无残留具体阻塞；主线程负责实际运行，不把评审当完整平台验收。

当前文档检查 27 个本地链接、4 个章节锚点均有效，STATUS 26 行；历史目录回执改指本页历史章节，避免新恢复入口挤掉原锚点。脚本与输出为本周期 `verify-current-documents.mjs` / `documentation-check-final.json`。

没有运行根或独立桌面完整 workspace、前端、真实 QQ/VFS、G-L/G-W/G-M、发布或人工验收。advisories 的旧 CVSS 4.0 兼容失败未重跑；denylist 不改提示词、不隐藏命中、不放宽规则。没有安装依赖、改锁、真实外发或 push。原 `E:/Project/Soul`、`E:/Project/Soul-voice`、其他本地分支与远端保留。

下一动作：本片工程与本地集成已交付；真实 D1–D4 仍需针对具体来源、标识表、预算与停止规则的授权，旧未知消耗不推算、不清零。M1-3/4/6/7/8 的作者证据、D124 两份原文冲突、结构债和平台验收仍见 STATUS/长计划。

## 历史目录整理与分支收敛（2026-11-04）

适用项目：Soul。本轮起点为干净的 `main @ 981ea95`，有效工作区仍为 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`。本文件记录恢复快照与分支整理，产品当前状态仍以 [STATUS](docs/STATUS.md) 为准。本轮属于重整计划第 0 步的入口/记录维护与长计划 §8.3 的集成收尾：作者可从统一入口查到现行工作区、回复效果切片、历史材料和实际分支去向。

### 本地分支与工作区

| 分支 / 位置 | 本轮处理 |
| --- | --- |
| `codex/branch-convergence-20260927 @ b277e47` | 唯一分叉的本地分支，起点相对 main 为 176 / 23；本地合并其历史，保留 main 的现行实现、人工清单与治理规则 |
| `codex/q203-cost-decomposition-20260925`、`codex/soul-integration-20261029`、`codex/soul-rebuild-20261019`、`codex/soul-review-20261024` | 提交已全部包含于起点 main，保留分支引用 |
| `codex/soul-voice-20261030`、`hark/auto-replay-eval-20261027`、`codex/soul-workspace-preserved-20261029` | 提交已全部包含于起点 main，保留分支引用 |
| `E:/Project/Soul` | 保留旧现场 `8aae8f3`；本轮 status 元数据有 310 行，未读其中业务内容，不覆盖、迁移或代提交 |
| `E:/Project/Soul-voice` | `604bfc2`，本轮 status 干净，未移动或注销 |
| q203 worktree 注册 | Git 报 `prunable`，路径已不存在；未 prune，未把旧分支或潜在证据删除 |

2026-11-04 对 origin 的 main 与 branch-convergence 做定向 fetch（exit 0），起点 main 与最新 `origin/main` 同为 `981ea95`；未操作其他远端分支、push、GitHub 合并或 Actions 开关。远端其余历史分支只按缓存列表识别，含 BeadFlow 等其他工作历史，未纳入本轮本地分支合并。

### 整理与冲突取舍

根目录的 `crates/`、`apps/`、`fixtures/`、`scripts/`、`research/`、`docs/` 已有明确职责，保留现状。README / PLAN_INDEX 补本人声音、autodev、handoff 导航，scripts 索引补 voice / autodev / model-endpoint，架构分别说明两条评测桥，STATUS 更正旧工作区收敛说法。旧分支 4 份计划/设计放入 `docs/archive/` 并加原路径/原版本说明；2 份历史评审仍放 `docs/reviews/`，9 月 27 日回执仍放 `docs/gates/`。新补入的历史正文保留，本轮不读取其仓外原始证据，不复签历史 PASS。

合并预演和实际合并均产生 11 个冲突路径。源码仅 `session.rs` / `memory_outcome_tests.rs` 冲突，保留 main：`b47ddfa` 已在同一锁内比较完整 `ForgetScope`，覆盖旧 `b277e47` 的影响面重算，并识别等计数换行身份/密文；不引入旧实现的重复加锁或改变拒绝后预览生命周期。独立只读核验（`gpt-6.1-sol/high`）未发现遗失旧修复的缺口，最终以源码零差异检查为准。现行入口和人工清单保留较新版本，GOAL2 / ROADMAP 采用历史证据缺失更正，不回退 10 月运行记录与限制。

### 本轮验证与限制

本轮候选只有 17 个 Markdown 文件。`git diff --cached --check`、`git diff --check`、未合并索引检查与技术路径相对 `981ea95` 的零差异检查均 exit 0；代码、脚本实现、fixtures、research、锁文件、治理配置与人工清单保持原状。文档脚本核对 191 个本地链接、19 个章节锚点，STATUS 24 行；7 份补入历史材料在移除新增说明、统一换行与末尾空行后正文相同。首次发现长计划旧 handoff 锚点缺失并已修正；两个新归档文件仅末尾空行规范化，首轮严格字符串比较的差异保留。结果与可复现脚本在 `E:/Project/Soul-longrun-logs/organization-20261104/`（`documentation-check-initial.json`、`documentation-check-final.json`、`verify-documents.mjs`）。

独立只读目录复核未发现阻塞，提出的历史命令链接落点已改为“可复制的合成检查”；遗忘代码另经独立只读核验，现行完整 scope 校验和既有反例保留。以上为静态审查与文档/源码保留验证。未运行 Rust/桌面/前端构建、真实采集、真实模型、平台门禁或人工验收；本轮没有实现或锁文件变化，不重复整套构建。既有 denylist / advisories 失败与 voice D1 停止仍保留，不以目录整理解决这些问题。

工具首次 `exec_command` 未按指定 shell 进入 pwsh，另有命令解析失败；没有据此写入源码或安装工具。随后经显式绝对路径实际执行 pwsh 7.6.5，设置仅当前进程的 PATHEXT 与 UTF-8 输出；后续 Git 命令均在该 pwsh 执行。未改用户或项目全局设置。

下一完整结果仍是修复 replay 桥的合成工程缺口，再由明确授权与预算决定 D1–D4 真实重跑；本次整理不推进真实测量或 M1 完成。全部历史与原始保留现场不因分支合入而自动清理。

## 历史交互集成（2026-10-29）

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
