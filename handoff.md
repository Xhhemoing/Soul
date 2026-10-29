# Soul 交接

更新：2026-10-29（America/Los_Angeles）。工作区 `E:/Project/Soul`，分支 `hark/auto-replay-eval-20261027`；本轮起点 `2adb82c`。当前调度以[长计划](docs/plans/2026-10-28-long-run-development-plan.md)第4、5、8节为准，本文件是本轮交接快照。

**本轮已代发 Claude 评审，并推进完 P 池可做的本机切片。M1 和整体目标仍未完成。** 新复现了一项遗忘元数据状态复活，已留 RED，没有修改生产遗忘语义。真实数据/端点验证仍等 owner；没有下载、安装、改锁或 push。

## 本轮交付与车道状态

| 车道 | 当前状态 | 成果 / 下一步 |
| --- | --- | --- |
| Claude 计划评审 | 已返回、已核对处置 | 用户明确授权的一次计划文本调用，exit0；发现主体硬停、单写者、RED/验收矛盾，本轮执行澄清见计划§2.6。原评审不是全部通过；没有发送真实材料 |
| M0 | 原范围已完成 | 本轮未重新验收 |
| M1-1/2/5 | 原范围已完成 | 测量、拒绝停止及校准准备已有；不等于真实实验完成 |
| M1-3 | 等 owner #3 | 严格白名单逐例输出尚未提供；获准输出目录检查时不存在 |
| M1-4 | 等 owner #4 | 本机准备已有，真实 QQ/SQLCipher/VFS、原参数和完整超时/kill链待私有回执 |
| M1-6 | 等 owner #6 | 真实校准报告完整路径未提供，不推导位置偏差结论 |
| M1-7 | 等 M1-3/4 与 #5 | 真实计数目录检查时不存在；不得用mock计数替代 |
| M1-8 / M2 / M5 | 等依赖 | M1未完成；本轮不运行真实比较、不做产品增量 |
| M3 / M4 | 原合成范围已完成 | 本轮未扩展，MCP继续冻结 |
| E-1 / E-2 / T-1 | 原范围已完成 | 本轮未改派发/停止/预算行为 |
| E-3 | 等 owner #8 | E0扫描范围和既有URL命中决定仍暂缓 |
| P-1 | 合成切片交付；遗留 #11/#12 | `3c15b5a`，3控制通过+1明确ignore的RED；生产缺陷未修、到期执行未验 |
| P-2 | 已完成本机工具与独立精确枚举验收 | `6d8a229`，新增13项测试；当前计划`0416a54`已改用独立精确枚举，不冒充精确文献表验证 |
| P-3 | 已完成静态报告 | `69d1534`，[预检报告](docs/reviews/2026-10-29-author-command-preflight.md)；未执行作者命令 |
| P-4 | 已完成诊断；处理等 #13 | `d6afcb9`，[16处命中报告](docs/reviews/2026-10-29-denylist-score-hits.md)；审计仍exit1 |

P-1、P-2分别由独立路径实现者推进，主线程在等待时完成P-3/P-4并统一串行构建；只读评审者核对四项候选及原始结果。子agent实际均为 `gpt-6.1-sol/high`。

## 实际验证与限制

本轮日志目录：`E:/Project/Soul-longrun-logs/20261029-continuation/`。所有测试只用合成 fixtures/临时库/既有 loopback mock，TEMP/TMP/TMPDIR设为该目录的 `temp`。

| 检查 | 当前候选实际结果 | 证据文件 |
| --- | --- | --- |
| 原样 Python 完整 discover | **215 tests / 123.541秒 / OK / exit0**；包括13项P-2，无BASE重写、过滤或跳过 | `python-final.stdout.log`、`python-final.stderr.log`、`python-final.exit.txt` |
| P-1默认 | **3 passed / 1 ignored / exit0** | `p1-r1-default.*` |
| P-1显式RED | **1 failed / 3 filtered / exit101**，重启状态Active而非Forgotten | `p1-r1-red-explicit.*` |
| P-1严格Clippy | exit0，`cargo clippy -p soul-store --test forget_writer_retention --locked --offline -- -D warnings` | `p1-r1-clippy.*` |
| 根工作区格式检查 | exit0，`cargo fmt --all -- --check` | `p1-r1-fmt.*` |
| P-2实际CLI示例 | q=.4、delta=.1、α=.05、power=.8，首次329对，功效.801242671217603 | `p2-main-example.json` |
| P-3 | 5段文档+1脚本静态解析0错误；指定现代语法token零、UTF-8 BOM有 | `p3-preflight.ps1`、`p3-preflight.json` |
| 当前源码denylist | **94词 / 207文件 / 16命中 / exit1**，失败保留 | `p4-current-source.*` |
| 独立评审 | 无剩余新增候选具体阻塞；既有P-1缺陷仍RED；P-4一处描述错误已定向修正 | `independent-review-summary.md` |
| Claude计划评审 | exit0，原意见及原始JSON均保留；无工具文件访问，仅所供文本 | `claude-plan-review.md`、`claude-plan-review.json`、`claude-plan-review.exit.txt` |

`p1-initial.*` 是首次3通过/1失败；`p1-final.*` 是ignore落盘前一次同样失败的旧候选，名字不代表最终通过。最终候选只引用 `p1-r1-*`。P-2子agent早期transcript缺stderr明细，最终215项原始stderr和CLI JSON已由主线程补齐并由评审者核对。

本轮未重跑根/桌面完整Rust合成测试、E0全扫描或advisories；没有修改其生产源码/检查器，沿用的历史根2项audit失败、E0 20处、denylist16处和CVSS4.0解析限制继续保留，不能称当前全部通过。未做真实效果、Windows平台人工验收、远端CI、部署或发布。

## P-1覆盖盘点

下表“已有”仅指本轮静态盘点到相关断言，没有把历史结果充作本轮运行。

| 失败场景 | 已有覆盖锚点 | 本轮增补 / 未覆盖 |
| --- | --- | --- |
| 遗忘后重启、CK不能重铸 | `soul-store/tests/forget.rs:223/333` | 新测试：遗忘前已打开第二连接，旧CK读写均拒绝；无关CK继续可用；重启再查，实测通过 |
| 中断多CK删除 | `soul-store/tests/crash_recovery.rs:271/309`、`src/forget.rs:1070` | 既有failpoint/回滚断言；未重复运行，不把“全回滚”写成“删除已完成” |
| 发布期间第二writer与源失效 | `src/research_retention/tests.rs:515/537`、`tests/research_retention.rs:159/206` | 新测试：另一连接遗忘后held dataset在发布回调前拒绝，重启来源不可用，实测通过 |
| 派生匹配索引/namespace | `src/forget.rs`现有索引清理实现 | 新测试：Contact遗忘后participant/message索引为空，旧identity不能重插，namespace不能重新激活，无关namespace保留，实测通过 |
| 派生缓存/已准备上下文 | `soulcore/tests/insight_commands.rs:212`、`session_memory_context.rs:129`、`session_forget_summary.rs:123/186` | 已有失效、摘要清除及旧上下文拒绝断言；不是所有行物理删除的承诺 |
| 旧Memory回写 | `put_memory`普通upsert覆盖tombstone | **本轮RED**：重启Active；此前CK销毁断言通过，不能称正文恢复。仅该反例ignore，等#11 |
| 到期整批删除 | 库内RetentionMode元数据不等于执行器；`scripts/s1-feedback/README.md`指向仓外具体批次清理器 | 未获准读该清理器/真实批次，未验证到期、重启或并发下的整批删除；等#12 |

## Owner待办

| 编号 | Owner要提供或决定的内容 | 入口 / 结果放置 |
| --- | --- | --- |
| #1剩余 | push/发布前解决advisories工具与缓存CVSS4.0兼容，补公告检查 | 计划附录B；现有离线分项通过不代替advisories |
| #2 | 明确此前7日志核对的实际结论，移除回复中的二选一占位；不粘贴敏感值 | 计划第4节；会话继续不读原7日志 |
| #3 | 在本人终端执行严格白名单逐例转写 | [可复制命令](research/analyses/2026-10-29-m1-3-author-run.md)；只交 `E:/Project/Soul-longrun-logs/m1-3-input/` 输出 |
| #4/#5 | 本人运行2a/2b，确认私有链只读及原窗口/typed partitions，交固定摘要和计数 | [2a/2b命令](scripts/qq-readonly/replay_gap_online.md)；只交 `E:/Project/Soul-longrun-logs/m1-7-input/`；需CONSUMED/exit0/cleanup_confirmed=true/DIAGNOSTIC_OK同时成立 |
| #6 | 本人按计划§8.1运行40对缓存、120盲判/0生成校准；失败按原规则停止 | 只提供实际 `judge-calibration.report.json` 完整路径；会话仅读该单文件，不列目录/读private/config |
| #8/#9/#10 | 仍暂缓E0范围/URL、旧CPED停止调整、新真实来源 | 不代跑、不因此解冻M2/MCP或扩大外发 |
| #11新增 | 批准并界定普通Memory回写不能复活Forgotten的生产修复；同事务保护及独立安全评审 | 原反例命令见下；本轮只留RED |
| #12新增 | 明确现有具体批次清理器、时钟/调用边界与允许验证范围 | 当前未读仓外清理器或真实批次；先合成验证再按具体许可实核 |
| #13新增 | 决定16处score采用只改三个私有函数名、逐文件例外附撤销条件，还是维持失败 | [P-4报告](docs/reviews/2026-10-29-denylist-score-hits.md)；本轮保持失败 |

已知RED可复制复现（仅合成，**预期exit101**）：

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'E:/Project/Soul'
$env:TEMP = 'E:/Project/Soul-longrun-logs/20261029-continuation/temp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
cargo test -p soul-store --test forget_writer_retention --locked --offline -- --ignored --nocapture
$redExit = $LASTEXITCODE
Write-Output "known RED exit=$redExit"
if ($redExit -ne 101) { throw 'Known RED result changed; inspect the output before claiming repair' }
```

P-2合成示例（不读实验输出）：

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'E:/Project/Soul'
python -B scripts/soul-eval/mcnemar_power.py --q .4 --delta .1 --alpha .05 --power .8 --max-pairs 2000
if ($LASTEXITCODE -ne 0) { throw 'Synthetic power example failed' }
```

## 恢复与工作区归属

原有计划/.codex配置修改已由另一会话自行提交 `0416a54`，不是本轮代签。一次报告提交误纳期间出现的外来暂存内容，已重建本轮两个报告提交并保留其原暂存状态，随后核实由外来提交接收；没有还原外来工作。之后均用 `git commit --only` 限定本轮文件。

本轮新增测试、工具、两份报告、计划回执及STATUS均本地提交；交接文档也本地提交。恢复时先查HEAD/status及计划第4/5/8节，先处理新到的获准输出，不照旧回执直接重跑P池。没有可做项时只表示队列收口，不能标M1或整体goal完成。

子agent仓外访问仅任务所需技能和上述周期日志：P-1只读using-superpowers与ai-engineering-discipline；P-2只读using-superpowers、test-driven-development及writing-good-tests、brainstorming、verification-before-completion、ai-engineering-discipline，写p2本周期日志；reviewer只读ai-engineering-discipline及候选对应本周期日志。没有读取记忆rollout、禁读数据、凭据或终端历史。主线程使用的文档技能引用`tool-index.md`缺失，未安装补齐，实际所需pwsh/git/cargo/python/node/rg均已确认存在。
