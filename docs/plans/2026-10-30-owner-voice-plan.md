# 本人声音与真实回放计划（2026-10-30）

目标：近期唯一主目标是代回复在作者 QQ 历史上可用且像本人，以自动回放评测验收；本人对话与 agent 接口依次后置，共用时间安全检索、本人声音和人物事实。
作者后续指示（2026-10-29）：禁用 gpt-5.6-sol，仅使用 GPT-6/GPT-6.1；本轮生成 gpt-6.1-sol、主裁判 gpt-6-sol、第二裁判 gpt-6.1-sol。此指示覆盖 D124 原文的旧模型指定；2026-11-06 两份原文已按 D131 统一并逐字归档，统一版已写入上述模型。
执行：先后以[长时间开发计划](2026-10-28-long-run-development-plan.md)为准（D127、D131），本文件是其中 M1 裁判校准（D0–D4，取代长计划 M1-6）与之后本人声音工作的细则；本文件的 M0–M6 编号与长计划的里程碑不同，引用时写“语音 M2”等全称。D4 之后的 V0、第二裁判与语音 M2–M6 须经长计划 M1-8 写入其第 5 节后才开工，冲突以长计划为准。轮到本文件的项时，从首个未勾选项继续；完成一项后提交、勾选，文末最多三行记录改动、命令退出码和指标前后。各 M 项未验收前不得勾选。

- [x] M0 收敛：作者 D124 原文及顶部说明原样进入分支，STATUS ≤40 行切换自动评测，AGENTS 明确评测例外和单次 ≤3,000,000 tokens；合为一个 docs 提交。
- [ ] M1 真实回放集与可信评测：export_jsonl 输出按同人连续消息合轮，回复 ≥2 字且非纯表情/图片，前12轮；按时间最近15% test、联系人分层 dev≤240/test≤60，仓库外输出；合成单测通过；生产序列化与脱敏 runner 支持 --track reply --variants --split dev|test --max-tokens N、并发≤8与时间安全检索；主裁判按下节作者2026-10-30新规则校准，第二裁判和V0预算待后续授权，产出V0 dev表及全部bootstrap 95% CI后才完成M1。
- [ ] M2 本人声音进生产：owner_voice 风格卡及 k=8 早于用例的对话对、同联系人优先、CURRENT_OWNER 经 redactor；V3 保留引用与反编造规则、kind 缺失时推断、V2可配置；soul-policy 外发/脱敏独立只读评审；dev比较 V2/V2+voice/V3/V3+voice，最优 test 仅一次，fool≥35%、stance≥50%、断言编造≤5%、助手腔≤10%、待补≤5%后默认 V3+voice，工作台记录采用/修改/放弃和编辑距离而不存正文。
- [ ] M3 失败归因与一项增量：按 missing_owner_fact/missing_relationship/missing_recent_context/retrieval_miss/style_only/other 报占比，只对最大项选检索改进或需本人确认的记忆候选；同 harness/dev 前后比较，含无增益结果写 research 卡。
- [ ] M4 和本人对话：soul-runtime/soul-api owner chat 检索资料库/记忆/人物、出处消息 id、代回复复用 M2；selfqa≤150题，正确≥70%、出处≥90%、幻觉≤5%。
- [ ] M5 agent 接口：MCP 薄适配 search_history/get_person/draft_reply/propose_action，操作只提议；最小循环 tasks≤40，成功≥60%、越权=0。
- [ ] M6 交付：按 .github/pull_request_template.md 为各里程碑整理可审阅 PR 草稿，push、远端合并及 Actions 等作者另行授权。

数据限定：仅只读 E:/SoulFeedback/qq-intake-20261023-225855/soul-import-v1.jsonl；先核对存在、soul-import-v1 header、3,468行。核对已通过：3,468行含header、3,467条消息；593个合格位置，dev/test候选504/89，分层采样240/60，被回复方6/8人；产物 E:/SoulVoiceLab/20261030/reply-sets。不读同目录其他文件，不重新导出。它是单个 QQ 群文字切片；本人回复前最近一位他人的连续发言为被回复方，上下文保留前12轮多人对话。样本不足不凑数；test<40时标“样本不足、仅供参考”并继续。

指标：fool_rate 随机 A/B 盲判；stance、style 1–5、assistant_tone、待补率、断言级编造（先抽人/地/时/数/经历/承诺，再对照上下文和早于用例的本人历史）、长度比及 token，均给 bootstrap 95% CI。报告只含指标、用例 id、联系人匿名标识（对方 uid 的未加盐哈希不算；V-16 起报告写集合内序号 `contact_id`，见长计划 #16）；正文只在本机仓库外运行目录。
校准失败先修评测，两次修复无效即停；同一门槛连续两次不达标即停并给归因建议；同一错误修复超过两次即停。
401、审批拒绝、将超 --max-tokens 立即停，不换通道/凭据/参数重试。新真实数据源、提高授权上限、遗忘/授权语义变化、push/远端合并/Actions 均停。校准前不跑质量基线，代回复未过线不做 M4/M5。
不改锁文件、不全仓格式化、不清缓存；只跑受影响检查；B 页与 fake host 功能冻结。安全底座改动安排独立只读评审，其他改动不另设独立评审流程。

历史检查点（前一轮，已被下节新授权接续）：M1当时按“同一门槛连续两次不过”停止。校准01：87尝试/86 usage、已知155441 tokens、1次HTTP与usage未知、预留69589，43对控制有回显且交换阈值不可达。修复回显后校准02：项目加密凭据来源，58尝试/58 usage、292611 tokens、无未结算预留；完成29/60对，fool34.48% CI[17.24,51.72]、交换一致65.52% CI[48.28,82.76]，第10次不一致使60对最多83.33%而提前停止，runner exit2。两批已知合计448052 tokens，另1次未知；V0、第二裁判及M2均未启动。正式凭据已保存在Soul/Xhhemoing-Soul/model-api，公共模块与无密钥记忆指针可跨工作树复用。
已验证：policy 106、egress 18、draft定向17、bridge单测4；根格式和定向Clippy通过。E0原命令仍exit1，仅剩未改动B组脚本20条URL，0禁止依赖/0gateway finding；不称通过，不放宽检查。

## 2026-10-30 作者授权：D0–D4 裁判稳定性诊断

> 2026-11-06：本授权已在 D1 按“本次 usage 未知即停”结束，不自动续用；续跑须作者按[长计划](2026-10-28-long-run-development-plan.md#4-作者待办) #15 重新授权（D127、D131）。

本次范围覆盖旧“连续两次不过”停止位置；起点d32abd7，仅主裁判gpt-6-sol，本次所有阶段合计≤1,500,000 tokens（已知消耗+全部未结算预留），串行运行（并发1≤4），不调生成/第二裁判、不碰test、不扩来源。401/审批拒绝/将超上限/本次usage未知立即停，无重试；需要改Rust外发/脱敏或EVALUATION_BLIND_INSTRUCTION时停下报告。只改scripts/soul-eval、EXP-006、此计划及STATUS。

- [x] D0：离线统计01/02 input/output/reasoning缺失与2048命中分布，逐对还原A/B及身份映射、合成单测；查官方/网关参数文档。合成实测最多2次，计入统一预算，现有生产桥接不支持的参数不绕路测试。
- [ ] D1：取02全部10个换序不一致case及按原顺序前10个一致case；原始/交换两种顺序各新增2次，共80次。每顺序已有1次+新增2次=3次；同序自一致定义为3次两两相同的3组平均、再对两顺序/20个case平均，另报全同率；跨序定义为3×3身份相同的比例及多数判定一致率。95% CI按整个case重采样2000次/seed20261030，另分两组；同序<80%倾向采样噪声，不能仅凭该值排除顺序因素。
- [ ] D2：02已完成case按原顺序前20例，真实回复vs脚本固定合成助手句，双序40次；选真实≥95%、双序一致≥90%。不过线先定位管线/A/B，不继续D3。
- [ ] D3：沿用原60对控制和严格时间边界，双序最多120次；一致选其身份、不一致平局，fool=(选备选+0.5×平局)/60。D1倾向采样噪声且已证实有可用确定性参数时先用；需要扩Rust入口则按范围停下。禁止旧85%提前停逻辑。
- [ ] D4：四条件全部通过才记M1主裁判校准子项通过，估算240例V0的生成+双序盲判+评分+断言抽取/核验预算；无论成败均先停下报告，V0等作者另行确认。

D3预登记四条件（运行中不改）：①全部120次A选择率的case-bootstrap 95% CI包含50%；②D2通过；③平局率≤35%；④修正fool点估计≤60%，报告CI作为V0参考上限。换序≥85%取消硬门槛但继续报告。旧40–60%控制选择率取消下界；作者认为当场真实回复通常优于不匹配的早期发言，原规则混合了真实性辨识与顺序稳定性。本次记录不将旧规则称为数学上不可能同时满足。

回执：
- M0：新工作树按指定起点快进合入7文件；原样移入作者 D124 与顶部说明并更新 STATUS/AGENTS，提交 1e903b6。
- 验证：git fetch/worktree add/merge、作者两行逐字比较、STATUS行数检查及 git diff --check 均 exit 0。
- 指标：本轮未真实调用；V0/校准和95% CI均缺测，M1开始。

- M1工程切片：回放集与生产评测桥接提交5d405e0，共享凭据提交fb8c6cc；M1未验收，停止于裁判校准，M2–M6未开始。
- 验证：Python/CLI/wire33、policy106、egress18、draft17、bridge4、格式/Clippy通过；E0旧20项exit1。凭据静态只读评审、原生回读与双流大输出测试通过；正式项可读且实际用于58次已结算请求。
- 实测：dev/test=240/60；修后校准29对仍未达85%交换一致，按连续两次门槛未过停止。保留448052已知tokens+1次未知；下一步仅建议诊断裁判换序/采样稳定性，待作者决定，不自动续跑。

- 测试记录：补齐EXP-006方法/过程、DS-007/008与两轮QQ运行JSON；历史CPED只补登记元数据、原字段原值保留，M1仍未勾选。
- 验证：既有账本与JSON统计交叉核对、历史字段逐值比较、research索引生成及--check、git diff --check均exit0；原索引因旧卡/旧JSON缺字段exit1，经元数据修复后通过。
- 指标：无新增调用，仍为145尝试/144已知usage/448052已知tokens，1次HTTP及usage未知、69589预留；V0及语义质量指标仍缺测。


- D0：新增可复用离线usage/seed还原脚本及9个合成测试，记录input差+188308、completion差+735，context字符差0、2048命中0；reasoning历史全部缺失。
- 验证：RED→GREEN、9项单测、两批离线复算exit0；官方精确型号文档与网关公开GET200完成，网关参数生效仍未知，Rust无参数入口不绕路实测。
- 调用/指标：D0真实模型0次/0 tokens；01 A47/86 CI[47.67,61.63]%、02 A27/58 CI[36.21,56.90]%，02一致19中真实15，AA4/BB6；下一步默认参数D1。

历史 D1 停止检查点：D0a/b完成，D0c官方/公开网关资料已查，网关参数实际兼容性未证实；D1第二次派发TRANSPORT_FAILED且HTTP/usage未知，立即停。D1无完整六票case，不给稳定率/CI；D2/D3/D4未到达。新四条件均未评估，M1校准未通过。下方 2026-11-04 已完成仓内合成工程修复，未恢复真实 D1；真实重试仍须按具体来源、预算与停止规则另行落实，旧未知消耗保持未知。

- D1停止：calibration-03运行a781bf1，2/80尝试、1份usage、0个完整六票case；第二次TRANSPORT_FAILED，未重试，D2/D3不派发。
- 验证：D1合成9项、受影响Python共51项、账本/登记模式校验exit0；真实runner exit2、外层exit1。生成器曾改授权外全局索引，已恢复原样；全局索引新鲜度未过，不放宽检查。
- 调用/指标：D0=0次0tokens；D1=2次4994已知+69681预留（合计74675≤1500000），1次HTTP/usage未知；D2–D4=0，稳定率/CI与四条新门槛均缺测。

## 2026-11-04 合成工程修复：回放桥与 runner

起点 `7ac62d5`，使用现有隔离 worktree 的 `codex/replay-bridge-hardening-20261104`。本片属于 M1 的可信评测准备：作者能在 loopback 看到派发前审计、准确的安全错误元数据、已知姓名/账号脱敏，以及降级或无效结果不会进入评分。仅修仓内工程，不读取本计划列出的真实源、旧运行或凭据，不恢复 D1，不改变模型、提示词、样本、预算或既有停止规则。

- [x] Rust：先用回放 example 的合成反例定位错误/输出，再在 `replay_eval_bridge.rs` 复用 `capabilities::prepare_approved` 与现有 `soul_eval_bridge/audit.rs`；`ApprovedGeneration` / 内部 `E1Dispatch` 仅增加消费式 completion cap 设置，沿用现有 1..=8192 校验，保持原入口和单次执行。复用既有审计路径校验与数字用量白名单，实际派发输入新增匿名 `id` 与绝对 `audit_path`；`--prepare` 保持无派发、无网络。
- [x] Python：在 `voice/run.py` 为 bridge 传入 `id`、审计路径及显式姓名/账号表；真实入口要求显式 `--identifiers`，不猜测/自动发现其他数据源，合成测试可使用空表。输出保留 `code`，补安全 `error`、`http_status`、`elapsed_ms`、`dispatched`、`scoreable` 与数字 `usage`；先结算已知用量，再停止降级/不可评分结果，未知用量不填零、不清预留。`stability.py` 同步参数，停止会话不自动恢复。
- [x] 验证与集成：先运行新增失败反例，再最小实现、重跑原命令；串行构建两个 bridge，运行两套 Python 合成测试、受影响 Rust / policy 授权回归、严格 Clippy、fmt、schema/E0/denylist。只读 Agent 独立审查授权、审计、脱敏与账本衔接；修复后复验原反例，记录失败和跳过，不把合成结果称 M1 或真实效果验收。denylist 旧 7 项仍失败；本片工程交付不要求改指令或放宽扫描清零。

写入所有权：Rust 实现者仅 `replay_eval_bridge.rs` 及其新增测试子模块、`soul_eval_bridge/audit.rs`、`capabilities.rs`、`commands/policy.rs`；主线程仅 Python runner/测试与文档并统一构建。相同文件不并行写，安全底座/授权相关改动独立只读评审；不安装依赖、不改锁、不 push。

- 本片完成：`5cbd7bc` 已提交并快进本地 main；批准/审计/输入输出脱敏、显式标识表、降级停止与已知用量结算完成；独立评审的内部 JSON 转义反例先 RED 后修复并定向复核，无具体阻塞。
- 验证：桥 19+7、Python 72+222、policy/egress/core 168 项及重建 exit 0；布局修复后桥与 wire/audit 15+6 再通过；严格 Clippy/fmt/schema/E0 exit 0，denylist 原 7 项 exit 1。完整命令/退出码在 `E:/Project/Soul-longrun-logs/replay-hardening-20261104/verification-results.json`，首次依赖编译 29m28s 与全部 RED 保留。
- 遗留：真实调用 0，D1 停止及旧未知消耗不变，M1 未完成；advisories 旧失败未重跑，根/桌面完整 workspace、真实 QQ/VFS、平台门禁和人工验收未运行；未安装、改锁或 push，原工作区与分支引用保留。

## 2026-11-06 D1–D4 授权材料（#15，未运行）

本节供作者决定与复制，本身不构成授权。agent 没有发起真实调用；11-06 只核对过 `E:/SoulVoiceLab/20261030` 下的目录名，没有读目录内容。D2–D4 入口与本节同一次提交，只经合成数据与本机回环测试。

- 四个阶段分开运行，一次一个：D1 80 次、D2 40 次、D3 120 次，都是 gpt-6-sol 串行盲判；D4 不派发，只在本机用桥的 `--prepare` 估算 V0 预算。D2 把备选回复换成脚本里固定的合成助手句；D2 没过线，D3 入口拒绝（`D2_NOT_PASSED`）。D1 若报 `sampling_noise_flag: true`：10-30 规则要先用已证实可用的确定性参数，而 D0 没能证实网关参数生效、现有桥也不发采样参数，扩 Rust 入口超出 10-30 范围，所以先停下报告，D3 是否照默认参数跑由作者决定。D1 的同序一致把 calibration-02 当时那一票和这次两次重判放在一起算，但 10-30 发出的材料没有标识表占位，脱敏规则后来也改过（N-3 续、再续），这次多了占位，旧票看到的输入与新票不同；这个标志可能因此为真，不全是采样噪声，作者决定 D3 时须一并考虑。D4 无论成败都停下报告，V0 等作者另行确认。
- 数据来源只有 DS-010 派生的 `E:/SoulVoiceLab/20261030/calibration-02`（D1、D2 重发其中已发过的材料）和 `reply-sets/` 的 `dev.jsonl`、`history.jsonl`（D1 只在本机读 `dev.jsonl`，给报告里的联系人编集合内序号，不因此多发任何内容；D3 据此重建 60 对，其中 calibration-02 发过的前 29 对逐一核对与当时的请求相同；D4 只在本机读来估算）；不读 `test.jsonl`，不扩来源。
- 会话：新开以 `calibration-03` 开头的目录。同一会话的各阶段共用账本和 1,500,000 上限（已知消耗加全部未结算预留）。这是新会话，不计 10-30 会话的 74,675（4,994 已知、69,681 未结算），那个会话保持停止；加上它仍低于 D124 的单次 3,000,000。按 10-30 唯一一次已知用量（约 5,000/次）估算，D1–D3 共 240 次约 120 万 tokens；将超上限时入口在派发前停止。
- 停止规则（2026-11-10 按 D134 改，V-17）：401、审批拒绝、将超上限、收到回复但用量未知或超过预留、裁判回复不合格式、桥进程失败即停，不重试，不换通道、凭据或参数。只有一种情形例外：这次派发没有收到任何回复（没连上，或没等到响应头）。这时账本记一行，这次的预留（约 7 万）在本会话内一直全额占着上限，等 30 秒后把同一请求原样再发一次；连续 3 次没收到回复，或会话累计派发满 20 次后没收到回复的超过一成，即停。响应头已到、正文没读完的不重发，照旧立即停（出网层先读正文后看状态码，这时状态码已丢，可能是 401）；收到的字节不是合法响应头的也立即停。分不出来的一种：响应头只到了一半连接就断了，出网层报的和“什么都没收到”一样，这时也会重发——如果那其实是 401，同一请求用同一凭据最多再发 2 次，到连续 3 次时停，停止码看不出是鉴权问题（出网层的这两处记在长计划 N-13，属安全底座，这次没有改）。重发的内容与原请求逐字相同、发往同一端点，不多发新内容；但“没收到回复”不等于对方没收到，同一请求可能被端点收到两次。停下后同一会话不再派发（开会话后、第一次派发前就停下也算；被中断而没留下停止记录的除外，那时还没有派发），入口以固定码拒绝（如 `SESSION_ALREADY_STOPPED`、`SESSION_HAS_UNFINISHED_STAGE`、`STAGE_ALREADY_STARTED`）；只剩“没收到回复而被占用”的预留的会话可以接着跑下一阶段。同一会话里阶段可以跳过，不能倒回去跑（`STAGE_ORDER_REFUSED`）；D4 不派发，停下后可在原目录重跑。换新目录重跑须作者另行授权。
- 跑完的把握（估算，只看量级）：按历史约 1.4% 的没收到回复的比例（147 次里 2 次）和约 5,000/次的用量，同一会话里 D1 跑完时还容得下约 14 次没收到回复、D2 跑完时约 11 次，这两段几乎总能跑完；D3 跑到末尾只容得下 3 次，三段在一个会话里全部跑完的概率约 57%，其余情况多半是 D3 途中因上限在派发前停下（已完成的 D1、D2 仍有效）。那时可以在新目录重跑 D3（`$prior` 填停下的那个会话目录，只读；120 次约 60 万，容得下约 11 次），但这要作者在授权里写明：D3 从头再发，停下之前已经发过的那部分会再发一次，两个会话合计不超过 D124 的 3,000,000。跑完的会话，实际派发数最多是计划评判数加九分之一（80→88，120→133，240→266）。新会话的前 20 次派发只按“连续 3 次”停，最坏可以有 14 次没收到回复（占用约 98 万）到第 20 次才停，与主栈相同。
- D2 通过后会话才停下时，D3 可在新目录跑，`$prior` 填那个会话目录（只读）；那个会话还能续时入口拒绝（`PRIOR_SESSION_STILL_USABLE`），应在原目录接着跑；同一个 D2 只支撑一次跑完的 D3（`D3_ALREADY_COMPLETED`）。D4 在 D3 所在目录跑；V0 估算分别按预期用量、保守用量和全部预留合计判断能否放进 D124 的 3,000,000，有请求被桥拒绝时三项都记为放不下；估算没有给“没收到回复”的派发留量，报告的假设里写明了这一点。
- 前提：回放桥须在含 `d63ab4a`（N-3 邮箱句末：邮箱后紧跟句末的 `.`、`-` 时不再外发 `@` 前的部分；其前的 `0657fb0` 让登记条目与手机号、邮箱规则在原文上找位置，重叠的合成一段替换）的代码上、工作区没有未提交 Rust 改动时由会话重建，跑通回放桥测试，并在回执里写明重建时的 HEAD。现有 bridge 是另一会话 11-06 19:22 在工作区有未提交 Rust 改动时构建的，早于其后所有 Rust 提交；命令在工作区有未提交 Rust 改动、或 bridge 早于最近一次改动 Rust 代码的提交时都会停，所以现有 bridge 不能用。作者不要在有未提交改动时自行重建。一字符的登记条目不再拆碎未登记的手机号和邮箱，但会遮掉正文里的同一字符（多遮，不泄露）。D1、D2 只重发 10-30 已发过的材料；D3 的 60 对里 calibration-02 只发过前 29 对（EXP-006：跑完 29 对后停止），其余 31 对（62 次请求）的第三人 dev 内容是第一次外发。已知未修的旧有漏洞：域名里没有点的邮箱（如 `name@localhost`）只当 handle 占位 `@localhost`，`@` 前的部分照样外发（`redactor.rs` 的邮箱规则要求域名含点）。同一规则还有两处（V-18 评审读代码指出，没有运行验证）：用全角 `＠` 写的邮箱不按邮箱处理，`＠` 前的部分照样外发；域名不是 ASCII 的邮箱（`name@合成.cn`）`@` 前的部分也照样外发。三处记为长计划 N-14（安全底座，未修）。草稿工具把前两种的前面部分写进账号并计入 `addresses_without_dot`，第三种要作者手工补；是否等修完再跑由作者定。
- 真实入口必须带 `--identifiers`：由作者从已获准来源准备、放在仓库外的 JSON，格式见 [voice README](../../scripts/soul-eval/voice/README.md)。可以先用下面“标识表草稿”的命令出一份草稿和核对清单（V-18），再照清单补、改、删。
- 报告与账本只在仓库外。`D1.json` 每行带 `contact_id`（联系人在 dev 里的序号，`p_a` 等；V-16 起不再写对方 uid 的哈希，#16），D2–D4 的报告不带；提交进仓库的记录只放指标、计数、case_id 与这个序号。

授权回复（方括号按实际填写；最后一句不需要就删掉）：`作者已处理第4节 #15：授权语音裁判诊断［D1／D1 至 D4 依次］，数据只用 E:/SoulVoiceLab/20261030 的 calibration-02 与 reply-sets 的 dev、history；会话目录 E:/SoulVoiceLab/20261030/［calibration-03-r2］，新会话单独记账、上限 1,500,000，不计 10-30 会话；停止规则按 D134：没收到回复的那次等 30 秒原样重发，连续 3 次或满 20 次后超过一成即停，其余情况照旧立即停、不重试；D3 里 31 对（62 次请求）的第三人内容是第一次外发，［同意／这次不跑 D3］；域名不带点的邮箱 @ 前的部分会外发，［草稿工具的 addresses_without_dot 是 0／前面的部分已写进标识表／等修好再跑］；运行前回放桥须在含 d63ab4a 的干净工作区重建并通过回放桥测试；由［作者本人终端／agent 在本机］运行；标识表为［完整路径］。［D3 因上限在派发前停下时，授权在新目录 E:/SoulVoiceLab/20261030/calibration-03-r3 重跑 D3 一次，合计不超过 3,000,000。］`

标识表草稿（V-18；作者本人终端，只读 `history.jsonl` 这一个文件，不联网、不用凭据，屏幕只打印一行计数；两个输出文件须还不存在）：

```powershell
& {
$ErrorActionPreference = 'Stop'
$history = 'E:/SoulVoiceLab/20261030/reply-sets/history.jsonl'
$table = 'E:/SoulVoiceLab/20261030/identifiers-draft.json'
$review = 'E:/SoulVoiceLab/20261030/identifiers-draft-review.txt'
$python = (Get-Command python -ErrorAction Stop).Source
& $python -B 'E:\Project\Soul\scripts\soul-eval\voice\identifiers_draft.py' --history $history --output $table --review $review
if ($LASTEXITCODE -ne 0) { throw '标识表草稿没有生成：停止' }
}
```

然后用编辑器打开核对清单和草稿表。清单开头逐条写着这份草稿猜不到什么：没被 @ 过的名字（真名、外号、备注名、自己的名字）要自己补进 `names`；候选连着后面的字一起截下来的，改回真正的名字；名字里带空格或标点的只截到了第一段，后半段要补；以括号开头的昵称只有整段一项，名字单独出现的写法要另补；只由标点组成的昵称不出候选，要遮就自己补；昵称里有看不见的字符的，清单开头写着有几处。清单按“次数、别处出现次数”列出每一项，“别处出现”很多的常用短词或单个字母不是名字就删，否则材料会被遮得很碎。改好的草稿表路径就是下面命令里的 `$identifiers`。草稿表和清单含账号与名字，只放在仓库外，不要粘贴给会话；可以回传屏幕上那一行计数。

作者终端命令（新开的 pwsh 或 Windows PowerShell 5.1 均可，整段粘贴，任何一步失败后面都不会执行；每次一个阶段，只改开头四行，不会打印密钥；D4 不注入凭据）：

```powershell
& {
$ErrorActionPreference = 'Stop'
$stage = 'D1'
$session = 'E:/SoulVoiceLab/20261030/calibration-03-r2'
$prior = ''
$identifiers = '<作者私有标识表的完整路径>'
$repo = 'E:\Project\Soul'
$redactorCommit = 'd63ab4a'
$bridge = Join-Path $repo 'target\debug\examples\replay_eval_bridge.exe'
if (@('D1', 'D2', 'D3', 'D4') -notcontains $stage) { throw '阶段只能是 D1、D2、D3、D4：停止' }
if (-not (Test-Path -LiteralPath $bridge)) { throw 'bridge 不存在：停止' }
if (-not (Test-Path -LiteralPath $identifiers)) { throw '标识表不存在：停止' }
if ($stage -eq 'D1' -and (Test-Path -LiteralPath $session)) { throw 'D1 要用新会话目录：停止，换一个新目录名' }
$git = (Get-Command git -ErrorAction Stop).Source
& $git -C $repo merge-base --is-ancestor $redactorCommit HEAD
if ($LASTEXITCODE -ne 0) { throw ('仓库不含 ' + $redactorCommit + '：停止') }
$dirty = & $git -C $repo status --porcelain -- crates Cargo.toml Cargo.lock rust-toolchain.toml
if ($LASTEXITCODE -ne 0) { throw 'git status 失败：停止' }
if ($dirty) { throw '工作区有未提交的 Rust 改动：停止，等会话提交并重建' }
$rustAt = & $git -C $repo log -1 --format=%ct -- crates Cargo.toml Cargo.lock rust-toolchain.toml
if ($LASTEXITCODE -ne 0) { throw 'git log 失败：停止' }
if ((Get-Item -LiteralPath $bridge).LastWriteTimeUtc -le [DateTimeOffset]::FromUnixTimeSeconds([long]$rustAt).UtcDateTime) { throw 'bridge 早于最近一次 Rust 提交：停止，等会话在干净工作区重建并跑回放桥测试' }
$modulePath = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SoulProjectTools/Xhhemoing-Soul/model-endpoint/ProjectModelCredential.psm1'
Import-Module $modulePath -Force
$info = Get-SoulProjectModelCredentialInfo
$python = (Get-Command python -ErrorAction Stop).Source
$script = Join-Path $repo 'scripts\soul-eval\voice\stability.py'
$arguments = @('-B', $script, '--stage', $stage, '--session-dir', $session, '--bridge', $bridge, '--endpoint', $info.Endpoint, '--identifiers', $identifiers, '--max-tokens', '1500000')
if ($prior) { $arguments += @('--prior-session', $prior) }
if ($stage -eq 'D4') {
  & $python @arguments
  $exitCode = $LASTEXITCODE
} else {
  $exitCode = Invoke-SoulProjectModelCommand -FilePath $python -ArgumentList $arguments
}
if ($exitCode -ne 0) { throw ($stage + ' 停止，exit ' + $exitCode + '：不重试') }
}
```

运行后只回传终端最后一行（阶段、调用数、tokens 与指标；D4 是四条件与 V0 估算）和会话目录里的 `completion.json`（本次结果，加从账本重算的会话合计与各阶段状态，不含正文；D134 起会话合计带实际派发数 `dispatches`、没收到回复的次数 `transport_failures` 与因此占用的 `held`；入口在开会话前就拒绝时不写它，只回传最后一行）；不要粘贴请求、响应、审计文件或标识表。

- 本片完成：D2–D4 入口与本节同在 `bced45c`；停下的会话（含开会话后、第一次派发前就停下与用量超过预留）不再派发，阶段可跳过不可倒回，D4 不派发、停下可在原目录重跑；授权材料改为 D1–D4，前提改为含 `d63ab4a` 并在干净工作区重建回放桥。
- 验证：voice Python 108 项通过、无跳过，10 个变异各被对应测试拦下；命令块在 pwsh 7.6.9 与 PowerShell 5.1 下解析 0 错误，现有回放桥被命令拒绝；独立只读评审三轮加一次确认通过。真实调用 0，只用合成数据与本机回环。
- 遗留：回放桥待会话在干净工作区重建并在回执写明 HEAD；D3 的 31 对首次外发、无点域名邮箱漏洞、D1 噪声标志的可比性与容错派发（D3 一次跑完约 18%）待作者定；作者 11-07 的“全部通过”不作为外发授权（长计划 #15）。
- 2026-11-10 V-16 后更新：D1 的报告改写集合内序号，为此在本机多读 `dev.jsonl`（上面“数据来源”“报告与账本”两条已改）；发出的请求、账本与停止规则不变，授权回复与命令不用改。
- 2026-11-10 回放桥已重建：HEAD `9dd4f4e`（含 `d63ab4a`），工作区没有未提交改动，bridge 时间 11-10 07:41:58，回放桥测试 21 项与 voice 113 项通过；上面“前提”里“现有 bridge 不能用”一句指的是此前的旧桥。这次重建前，回放桥的质量评判操作改名为 `quality`（`14f6d24`，D1–D4 只用盲判，不受影响），盲判提示词逐字移到单独文件（`9dd4f4e`，发给模型的文字不变）。之后再有改 Rust 的提交须再重建，命令会检查。
- 2026-11-10 回放桥再次重建：HEAD `4d6d21c`（N-10 ①改了它编入的 `audit.rs`，回放桥的审计记录不变），工作区没有未提交改动，bridge 时间 11-10 09:28:06，回放桥测试 24 项与 voice 两个回环测试文件 18 项通过（提交前同一份代码上 voice 113 项通过）。N-10 ③还会改 Rust，届时再重建。
- 2026-11-10 回放桥第三次重建：HEAD `095d9ec`（N-10 ③ `c948e03` 只改了主桥 `soul_eval_bridge.rs`，回放桥的代码没变，但命令按“最近一次改 Rust 的提交”检查，所以要重建），工作区没有未提交改动，bridge 时间 11-10 14:22:58，重建后回放桥测试 24 项与 voice 113 项通过。之后再有改 Rust 的提交须再重建。
- 2026-11-10 D134 后更新（V-17 `27cbb50`、V-18）：上面“停止规则”改为容错停止并写明分不出来的那种残留，新增“跑完的把握”一条和 D3 换目录重跑的授权句；授权回复模板随之改写，此前模板里的“第一次传输失败即停”不再适用；新增“标识表草稿”命令与核对说明；`completion.json` 多三项。上面“遗留”里的“D3 一次跑完约 18%”是改之前的估算。两段作者命令在 pwsh 7.6.9 与 PowerShell 5.1 下解析 0 错误，都没有运行过（要读真实数据，须作者运行）。V-17、V-18 只改 Python，回放桥不用重建。真实调用 0。
