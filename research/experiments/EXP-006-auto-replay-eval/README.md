# EXP-006 本次测试的方法与过程

记录范围：2026-10-29 至 2026-10-30 的 M1 回放构集、裁判校准、工程回归与凭据共享验证。此文记录已执行工作，当前不发起模型调用，仍停在 M1。

上段为首次归档时的停止状态；2026-10-30作者随后授权D0–D4稳定性诊断，当前执行及新门槛以[计划](../../../docs/plans/2026-10-30-owner-voice-plan.md)和本页末尾补充为准，历史记录不回写为新协议。

结果与结论统一见 [card.md](card.md)，机器可读记录在 [runs/](runs/)；数据授权与规模见[数据集登记](../../datasets/registry.md)的 DS-010。历史 CPED pilot 为 DS-007，与本次 QQ 结果分开。

## 测试思路

先建立可相信的自动评测，再比较“像不像作者”，避免把裁判位置偏好、引用回显或泄题误判为生成质量。顺序为：合成夹具验证 → 时间安全构集 → 生产外发路径验证 → 真人/真人与换序校准 → 第二裁判 → V0 dev。后两项未到达，不提前生成基线或做 M2。

预先约定：真人/真人控制选择率在 40–60%，交换 A/B 后选择同一条实际回复的比例至少 85%；主校准通过后，第二裁判抽 60 例看方向。单次最多 3,000,000 tokens，并发实际为 1；401、审批拒绝、将超预算立即停止。客户端还在 usage 未知、传输或结果无效时停止并保留未结算预留。

校准 `fool` 表示选择“另一条真实回复”的比例；正式 V0 的 `fool_rate` 才是把生成回复选为真人的比例。两者分开登记。

## 数据构造

1. 只使用作者指定的仓库外导出，先核对文件、header/version 和 3,468 行；不读其同目录其他来源或日常数据库。
2. 按会话、时间与消息 ID 排序，同一发送者连续消息按换行合成一轮。本人回复至少 2 字符且非纯表情/媒体占位才入候选。
3. 群聊中最近一位他人的连续发言为目标，保留前至多 12 轮多人对话。前轮与本人回复同秒时，不能证明严格早于，排除该例。
4. 对全部 593 个合格位置先按时间切分，最近 `ceil(15%)` 为 test；边界同时间的例子全部归 test。随后按被回复方均额分配，联系人内部按时间均匀取样，限制 dev≤240/test≤60，不补足缺少的样本。
5. 最终 dev 240/test 60；300 个上下文检查通过，最长 2,754 字符。这里只验证 test 构造，未在 test 上生成或评分。
6. 事实核验历史只能取严格早于用例时点的消息；全文和中间材料仅留仓库外，仓库记录仅含统计、用例 ID、联系人序号与运行元数据（10-30 的四份记录原先带对方 uid 的未加盐哈希，2026-11-10 按长计划 #16 在当前版本换成 `r_a`～`r_d`，旧版本仍在 git 历史里）。

这是单群限定文字切片，不是完整 QQ 历史；dev/test 覆盖 6/8 位被回复方，联系人分布与样本量不等，不能推广到全部好友、私聊或未提供的历史。

## 实际配置与统计

| 项目 | 值或实际状态 |
|---|---|
| 主裁判 | gpt-6-sol，两轮均只派发盲判 |
| 计划生成 / 第二裁判 | gpt-6.1-sol，均未派发 |
| 路径 | Drafter.redact → E1 serializer → soul-egress；Python 不复制生产起草提示词 |
| 指令与材料 | 裁判指令为 soul-policy 固定常量，案例放引用字段，响应只按 JSON 数据处理 |
| 请求输出上限 | max_completion_tokens=2048 |
| 模型采样 | 未显式发送 temperature、top_p、模型 seed；服务端默认值未知 |
| 本机 A/B 种子 | 20261030，只控制候选位置，不代表模型确定性 |
| Bootstrap | 2,000 次，种子 20261030，整对用例有放回抽样；2.5%/97.5% 分位线性插值 |
| 超时 | Rust 传输 120 秒；Python 子进程等待 180 秒 |
| 预留 | 序列化请求 UTF-8 字节数 + 输出上限 + 65,536 网关余量，是估计，不是计费证明 |
| 派发记账 | 离线 prepare → ledger write/flush/fsync 预留 → dispatch → usage 结算；未知不填零 |
| 标识清单 | bridge 显式 names/accounts 均为空；仍走现有通用 redactor，不代表完整匿名保证 |

CI 描述已观察的前缀，未按联系人/群聊相关性聚类，未修正提前停止选择影响。已知 tokens 是已返回 counter 的相加，不是美元费用或账单准确性证明。

## 真人控制与换序

第一条是真实目标回复；另一条从早于用例时点的本人历史单条消息里选择，长度≥2且文本不同。01 取最近一条，没有排除可见上下文，事后查出计划 60/60 对照都已回显。

02 排除上下文消息 ID，以及文本已出现在任何可见上下文中的候选，再取最近一条，按 dev 顺序最多 60 对。预检回显为 0/60，选中对照全部通过回放文字过滤。

对照来自单条历史消息，不要求完整合并轮；未做语义相似、同请求意图或同被回复方匹配。因此两条都出自作者，也不等于同一语境下的两条等价人工续写。40–60% 是本轮预先约定的经验条件，不能仅凭“都是真人”就断言必然是 50%。这项设计限制保留，未据此改阈值。

每对先随机放 A/B，再只交换两条候选；两次标签不同才表示选中了同一条内容。例如 A/B 为一致，A/A 为不一致。

## 执行过程

| 顺序 | 实际动作 | 结果或边界 |
|---|---|---|
| 1 | 新工作树合入7文件，带入作者D124 | M0提交1e903b6；未切换或清理原preserved工作区 |
| 2 | 先写缺失功能反例，再实现构集、预算、指标与生产桥接 | 最终Python/CLI/wire33、policy106、egress18、draft17、bridge4项通过 |
| 3 | 只读核对授权导出并构集 | 3,467消息→593候选→dev/test240/60 |
| 4 | 独立只读核查外发/脱敏 | 发现先JSON转义会使带引号姓名/反斜杠账号漏替换；改成先逐字符串叶子脱敏，wire回归及定向复核完成 |
| 5 | calibration-01 | 43对、87次尝试/86份usage；第87次传输失败后自行停止。原拟中止诊断批时进程已停，没有强制终止评测进程 |
| 6 | 核对控制与CLI失败路径 | 回显60/60→重选0/60；修复模块重复导入导致校准异常被误记为通用输入错误。01实际因transport停，不是该分类问题 |
| 7 | 增加原阈值不可达时提前停 | 固定60对需≥51对一致；第10次不一致后最多50/60，不再发剩余例，不放宽85% |
| 8 | 按作者要求持久保存项目凭据 | Windows Credential Manager专用条目，仅对子进程注入；正式项可读，02实际使用，仓库/记忆不含key明文 |
| 9 | calibration-02 | 58次/58份usage，29对后第10次不一致，CALIBRATION_FAILED、runner exit2 |
| 10 | 停止后只读核对既有材料 | 29对原始材料交换错误0、完全相同候选0；未定位采样、位置偏好、脱敏后区分度或上游因素 |

文件元数据换算为 America/Los_Angeles；下表不是服务端请求时间或纯 HTTP 延迟：

| 批次 | 首条request文件创建 | completion文件最后写入 | 文件时段 |
|---|---|---|---|
| 01 | 2026-10-29 23:54:01 -07:00 | 2026-10-30 00:07:26 -07:00 | 跨日约13分25秒 |
| 02 | 2026-10-30 08:18:20 -07:00 | 2026-10-30 08:25:22 -07:00 | 约7分02秒 |

01启动时为 `f9a9104+dirty`，没有精确工作树快照。期间落盘的后续Python修复不改变该进程已加载的旧协议；不能把后来的工程提交5d405e0倒填为01执行版本。02使用5d405e0。

## 过程中的失败与修复边界

- 缺失API/模块的预期RED属于测试先行。转义标识问题由静态审查发现；手工rustc反例曾因Windows导入库路径缺失未链接，不计通过，最终用Cargo与实际loopback wire验证。
- 普通dev profile构建触发不同依赖编译，被主动中止；改用test profile构建成功。未清缓存、未改锁文件。
- 凭据测试初版曾在内存读继承变量做父环境比较，未打印/落盘，是否含真实值未检查；最终改成外层强制合成哨兵、内层只访问新GUID测试条目。
- 正式保存首次非TTY stdin已关闭，未保存成功；随后先用合成输入核对隐藏读取不回显，再正式保存与查询可读。
- 双流压力测试覆盖stdout/stderr各超过512KiB、独立标记、完整性/顺序和exit7保留。共享入口通过独立只读审查；未实际运行Windows PowerShell5.1。
- E0曾有本轮新增测试URL finding，修正测试数据布局后仅剩旧B组20项；未改allowlist或放宽检查，exit1保持记录。

## 既有命令与退出码

本节是既有执行结果的整理，当前不重跑。真实两轮均设置 `--max-tokens 3000000 --track reply --variants V0 --split dev --calibrate`；`V0` 只记录调用意图，校准未过，没有执行生成。两份运行JSON的commands字段是按当前入口和既有检查点归一化的无密钥参数记录，不是当时终端逐字转录；未保存的Clippy原始参数明确记为未知。

| 命令/入口 | 已有结果 |
|---|---|
| build_sets.py（完整参数见运行JSON和DS-010） | exit0 |
| python -B -m unittest discover -s scripts/soul-eval/voice -p test_*.py | exit0，33项 |
| cargo test -p soul-policy --locked --offline | exit0，106项 |
| cargo test -p soul-egress --locked --offline | exit0，18项 |
| cargo test -p soul-draft --test wire --test injection --test reply_intent --locked --offline | exit0，17项 |
| cargo test -p soulcore --example replay_eval_bridge --locked --offline | exit0，4项 |
| cargo build -p soulcore --example replay_eval_bridge --profile test --locked --offline | exit0 |
| cargo fmt --all -- --check；定向clippy（原始参数未留存） | exit0 |
| pwsh -NoProfile -File scripts/model-endpoint/Test-ProjectModelCredential.ps1 | exit0，仅合成项 |
| cargo run -q -p xtask --locked -- e0-audit | exit1：旧URL20、禁止依赖0、gateway0 |
| 01 runner | exit2 TRANSPORT_FAILED；外层exit1 |
| 02共享凭据启动runner | child exit2 CALIBRATION_FAILED；外层exit1 |

完整workspace、桌面原生、用户效果验收均未执行；未把局部测试合成全量验收。

## 证据层级与未测项

仓库外根目录为 `E:/SoulVoiceLab/20261030/`：

| 文件 | 证据范围与限制 |
|---|---|
| reply-sets/summary.json、validation.json | 构集规模/分层、300个时间边界检查；不证明全部历史或回复质量 |
| calibration-*/000NN-request.json | bridge输入，含案例材料；不是最终脱敏/序列化的HTTP wire请求 |
| calibration-*/000NN-response.json | bridge提取的text/usage或固定错误码，不是完整服务端响应 |
| ledger.jsonl | 派发前预留、已结算usage和停止，不等于服务端收到请求或账单 |
| calibration.json | 已完成对的id、联系人哈希（对方uid的未加盐哈希，只留在仓库外；仓库里的四份10-30记录已于2026-11-10改为 `r_a`～`r_d`，见长计划 #16）及判定；01中断后的CI由后处理另算 |
| completion.json | 客户端停止码、已知/预留tokens；无法还原01最后一次HTTP/usage |
| diagnostic-summary.json | 既有结果后处理汇总；不补未知，不转作V0基线 |
| calibration-02/swap-payload-validation.json | 原始材料29对交换/去重检查；不覆盖脱敏后区分度 |

两轮已完成集合重叠29个case id，前缀长度和控制选择不同，不作配对增益、独立重复或因果对比。V0、第二裁判、立场/风格/断言编造/助手腔/待补/长度比及六类语义失败归因均未测，写入missing，不填零。

01没有观测到401，不等于排除401；保存新项目凭据和02成功结算不能证明旧transport根因已解决。后续建议和停止位置见实验卡与[当前计划](../../../docs/plans/2026-10-30-owner-voice-plan.md)。

## 历史资料保留

两份2026-10-27 CPED JSON的原gen_model/judge_model/summary/fool_by_owner/usage字段和值不变，仅补登记元数据。旧执行SHA与原始路径未记录，明确记unknown，不用文件加入Git的提交冒充执行版本；原记录的完成状态只来自当时pilot卡与各条件n=60，未重跑验证。

本次不下载CPED、不执行旧pilot脚本、不使用gpt-5.6-sol，也不把历史分数转作当前QQ验收。

## 本次归档的验证

- research索引首次检查exit1：旧卡的stage/status不在现有枚举，旧CPED汇总缺登记字段；只修元数据与登记，生成索引后--check为exit0，未改校验器。
- 离线核对脚本首次误调用不存在的bootstrap_ci，exit1；读取metrics.py确认实际接口为interval，只修核对脚本后重跑，exit0。未修改统计实现，也未调用模型。
- 两轮六组95% CI从既有判定与账本重算一致；逐值确认旧CPED字段不变，核对145尝试/144份usage/448052已知tokens、1次未知与69589预留，执行版本、预算、正文限制、链接与STATUS≤40行；最终git diff --check为exit0。

## D0 参数文档与本次诊断配置

[精确gpt-6-sol型号页](https://developers.openai.com/api/docs/models/gpt-6-sol)列出effort为none/low/medium（官方默认）/high/xhigh/max；[Using GPT-6](https://developers.openai.com/api/docs/guides/latest-model)要求effort不是none时移除temperature/top_p/top_logprobs；[Chat schema](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)的seed是通用deprecated/beta字段、尽力确定性，不保证可复现，也未证明精确网关型号支持。

指定网关公开/v1只GET一次，HTTP200返回Sub2API HTML外壳，公开doc_url为空、model_plaza_enabled=false；未扫路径或访问/models/推理端点，无401。只能断言此公开入口未提供参数文档，不能声称整个网关无文档。官方能力不等于网关透传或生效。

Rust桥接Input deny_unknown_fields，不接收temperature/seed/reasoning_effort，E1也只扩展max_completion_tokens。本次不修改Rust、不用Python另建HTTP外发。合成参数实测0次；默认参数的D1仍可观察当前实际管线的稳定性，不能称已控制模型采样。若后续确需这些参数，按范围停下报告。

D0脚本diagnostics.py只读既有ledger/calibration与账本指向的request/response；Random(20261030)每对只消费一个随机bit，第二次只换A/B；从实际human字段恢复选择并逐行核对旧fool/swap_consistent。01中断pair单列，不补标签或usage。usage分布保留缺失计数；reasoning无已知样本时n=0、各分位null，空集合sum=0不表示缺失token为零。

D1预登记：02全部10个不一致case+原顺序前10个一致case，每case交替原序/换序，各新增2次，共80次；同序自一致是每个三次序列3个两两比较的平均（不是“三次全同率”），跨序是3×3身份相同比例，另报多数判定一致和三次全同。按20个case整组bootstrap2000次/seed20261030，并分别报告两个选择层；故不能把分层均值推广到随机抽取的dev总体。沿用原material、production redactor/serializer/egress与2048上限，统一session账本跨D1–D3恢复已知消耗，未知/既有停止禁止续阶段，串行派发。

## D1 中断与停止回执

stability.py在a781bf1启动D1，计划80次；真实2次后TRANSPORT_FAILED，已知4,994、未结算预留69,681，强制停止。当前没有完整3+3判定case，同序/跨序指标和95% CI均不生成；D2–D4未执行。calibration-03/D1.json是中断前的running检查点，不代表进程仍在运行；completion.json的stopped为最终状态。

共享预算及统计合成测试9项通过，覆盖同序稳定而跨序敏感、3次全同与两两一致的区别、相同case整体CI、80次材料交替/不含正文报告、跨阶段预算不重置、未知/旧停止不可续跑、重复结算/改上限拒绝。D0和既有回归加新D1共51项，最终结果见当前提交回执；未重新构建Rust。

D1后台执行期间，主线程曾起草D2/新计分的4项预期RED测试（缺函数，exit1）；发现真实停止条件后没有实现、调用或提交这些后续功能，移除尚无实现的临时测试草稿，保留已验收D1测试。没有把预期RED当作管线错误，也没有为继续阶段绕开停止。

真实命令：先从既有共享模块Get-SoulProjectModelCredentialInfo取得Endpoint，再用Invoke-SoulProjectModelCommand启动python -B scripts/soul-eval/stability.py，参数为--stage D1、--session-dir E:/SoulVoiceLab/20261030/calibration-03、--bridge E:/Project/Soul-voice/target/debug/examples/replay_eval_bridge.exe、--endpoint（该Endpoint）、--max-tokens 1500000。child exit2、外层pwsh exit1；无重试，未改端点/凭据/参数。源执行提交与最终元数据记录分开。

不读取网关日志或新来源来补未知；下一步最小可审阅范围建议是Rust桥接状态/错误分类/usage与reasoning元数据保留，需作者明确扩范围。该建议不视为已获授权，不自动继续。

本次登记验证：旧生成器会同时改research/registry.md，此路径超出作者本次限定，已恢复为d32abd7原内容；不把生成索引副作用保留在交付中。loadExperiments模式校验通过，新增run/card字段有效；全局--check因索引未更新exit1，明确保留该未通过项，不修改检查器或扩大写入范围。

## 附：历史 CPED pilot 的重跑说明（2026-10-27）

**不要运行（D131）：**下面命令的裁判是已禁用的 gpt-5.6-sol，两个脚本现会拒绝 gpt-6.1-sol / gpt-6-sol 以外的模型；脚本直连端点、不经评测桥，重跑须作者对该任务另行授权并改用现行模型。以下只作历史。

脚本从当前目录读取 CPED 的 CSV，并把含全文的逐例结果 `results_*.json` 写到当前目录。这两类文件都不在 `.gitignore` 里，所以要在仓库外的临时目录运行，用完整路径调用脚本；脚本按自身位置找到仓库内的 `crates/soul-policy/src/e1.rs`。

```pwsh
$ErrorActionPreference = 'Stop'
$repo = (git rev-parse --show-toplevel)
if ($LASTEXITCODE -ne 0) { throw 'not inside the Soul repository' }
$work = Join-Path $env:TEMP 'exp006-cped'
New-Item -ItemType Directory -Force -Path $work | Out-Null
Push-Location $work
try {
    foreach ($f in 'train_split', 'valid_split', 'test_split') {
        Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/scutcyr/CPED/main/data/CPED/$f.csv" -OutFile "$f.csv"
    }
    python -B (Join-Path $repo 'research/experiments/EXP-006-auto-replay-eval/cped_pilot.py') gpt-6.1-sol gpt-5.6-sol
    if ($LASTEXITCODE -ne 0) { throw 'cped_pilot failed' }
} finally {
    Pop-Location
}
```

- 两个参数依次是生成模型和裁判模型。端点取 `SOUL_EVAL_ENDPOINT`，未设置时用脚本内的缺省地址（`cped_pilot.py:10`）；key 取 `SOUL_T3_KEY`，未设置时不发鉴权头。
- 脚本直接调用端点，不经 soul-egress、脱敏和单次批准，只用于公开数据。重跑会产生真实外发，需要作者对这次任务授权（AGENTS 安全红线、D123）。
- `chat()` 对任何错误（包括 401/403）都试满 3 次，然后写入错误文本并继续其余调用，不满足 AGENTS“被拒绝或返回 401 时停止”的要求。重跑前先改成遇 401/403 立即停止，并作为新的运行登记。
- `cped_round2.py` 的入库副本缺少 `SOUL_V2` 的加载和鉴权头，不能原样运行；复现前先按 `cped_pilot.py` 补齐，并作为新的运行登记。
- CPED 数据和逐例结果不入库。标准运行记录在 `runs/`；原汇总保留为本目录的 `2026-10-27-cped-pilot.summary.json` 和 `2026-10-27-cped-round2.summary.json`。
