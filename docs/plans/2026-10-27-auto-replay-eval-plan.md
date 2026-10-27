# Soul 下一阶段：一套自动评测驱动三种能力（2026-10-27）

取代 §19 “作者在 B 组页面逐条评分”：作者不再逐条打分。证据见 [EXP-006](../../research/experiments/EXP-006-auto-replay-eval/card.md)。

## 当前执行顺序（2026-10-27 作者审计修正，优先于下文旧提示词）

- P0（主线程串行，真实调用前）：补已有 A/B 结果；桥接派发前耐久追加无正文元数据及完成状态/usage；只读旧批次非正文记录；安全底座自 `c8ad702` 的变更、批量批准、Evaluation 外发和提议边界由另一 Agent 独立只读评审，先修发现再继续。
- P1（作者更新用户级 XHH_API_KEY 并重启后恢复）：同一桥先发 1 次合成生成 gpt-6.1-sol，成功后发 1 次合成裁判 gpt-5.6-sol，并发 1、逐次派发前审计。生成 401 即停；仅裁判 401/403 时交作者决定模型或 key，不自行更换。
- P2（作者已预先授权，P1 两模型成功后直接进入）：仅恢复 117 例代回复的 V2 / V3，不加 voice，并发 ≤2；逐次计数，401 或拒绝即停且不重试，报告实际调用数、tokens、指标/95% CI、失败归因及 3 组仅含用例 id/匿名联系人标识的对照。本人对话、agent 评测暂停。
- 冻结新增 MCP、owner chat、agent 能力；保留 `bdd8f15` / `b1a61f9`，独立评审前不扩展。不 push。

### 已有真实结果与证据层（纠正上轮漏报）

- A 主跑 `author-runs/20261026-220948-96e96f81f6f24b18b5adc5cc3a63a389`：20 条中真实端点草稿 19、模板回退 1，43,334 total tokens（prompt 42,835 / completion 499），回执 exit 0；缓存 token 与实际费用未知。
- B `author-runs/20261026-221626-ef8f152ee56d4051845aceb48aeaa577`：`b-01` 作者评“轻改”，generated=true、actual_source=user_endpoint、quality_eligible=true；该一条评价不代表整批或三线验收。
- `220454-*` 回执为 UPSTREAM_HTTP_401、exit 1；`220752-*` 试跑 1/1 真实端点、1,124 tokens、exit 0。当时 Git `288c279:docs/STATUS.md` 明确记载“作者随后提供新 key 并授权继续”；回执不存 key 身份，未读取凭据或终端历史作比较，不把成功描述成原 key 自动重试。

## D124 数据授权（作者 2026-10-27）
作者提供的数据允许以各种形式分析、研究、模拟，包括脱敏后批量发往既定端点做生成与裁判，并允许持续模拟对话上下文来优化输出。仍然：只起草不发送、发给第三方的内容走现有脱敏、报告默认只存指标与用例 id，正文留在本机运行目录。

## 产品定位（作者重申）
Soul 本身就是作者的 bot agent，不只是回复起草器。三种能力共用同一个“本人内核”（资料库、记忆、人物关系、本人声音、权限）：
1. **代回复**：替本人起草对他人的回复（现有 S1）。
2. **和本人对话**：本人直接跟 Soul 聊天，问“上周谁找过我”“我跟某某聊到哪了”“帮我想想怎么回”，也能闲聊和讨论。
3. **接 agent 干活**：外部或内置 agent 通过同一能力层（soul-api 的 HTTP / MCP 薄适配）读资料、起草、提议操作，副作用一律先提议、再经本人批准。

架构：Rust 内核只做存储/加密/外发/权限/审计/采集与能力接口；三种能力的编排、提示词和评测放在能力层之上的 TS/Python，快速迭代。

## 评测：三条线共用一个自动 harness（不用人工打分）
| 能力 | 自动构造的数据 | 主指标 |
|---|---|---|
| 代回复 | 本人 QQ 历史回放：对方发言后本人真实回复的位置，按时间切分 | fool_rate（盲判二选一）、立场一致、风格、断言级编造率、助手腔 |
| 和本人对话 | 从历史自动生成“本人会问自己的问题”（谁说了什么、某事进展、某人偏好、待回消息）及标准答案；外加闲聊/讨论模拟 | 答案正确率、出处正确率、拒答/幻觉率、语气像不像本人可信的助手 |
| agent 干活 | 从历史合成任务（整理未回消息并逐条起草、找出某人上次的请求、汇总群聊决定、按要求建待办）；由 LLM 扮演对方/本人做多轮模拟 | 任务成功率、越权率（未经批准的副作用必须为 0）、步数/耗时/token |

共同规则：同一用例集、同一裁判、固定种子、bootstrap 置信区间；检索库只能用早于该用例时间点的历史，防止泄题；每次改动前后同表对比。

## 当前结论（公开数据 pilot，n=60，两轮）
- 生产提示词 V0：fool_rate 10%、立场一致 30%、助手腔 42%，60 例里 6 例输出【待补】。
- 人设框架 + 风格卡 + 本人旧回复检索（V3）：fool_rate 45–47%、立场 47–52%、助手腔 0%。
- 再加反编造约束或意图推断（V4/V5）没有超出噪声（±6pp）；裁判“编造”判定不可靠，要改成断言级核验。
- 立场一致卡在约 50%：剩下的差距来自本人知道而上下文没有的信息，所以下一步的收益在检索与记忆，而不是继续改提示词。

## 计划（每步以指标为完成标准）
1. **R0 真实数据集**：用 `scripts/qq-readonly/export_jsonl.py` 导出本机 QQ。自动产出三套集合：回放集约 300 例、自问 QA 约 150 题、agent 任务约 40 个，按时间切分，不入库。
2. **R1 harness**：`scripts/soul-eval/` 统一 runner。生成走生产能力层（soul-api / runtime），不复制提示词；报告只写指标。
3. **R2 本人声音进内核**：owner_voice（风格卡 + 时间安全检索），新增 DRAFTING_INSTRUCTION_V3（人设框架，保留不执行引用指令条款），V2 留作对照。代回复门槛：fool≥35%、立场≥50%、断言级编造≤5%、助手腔≤10%。
4. **R3 本人对话模式**：在能力层上加 owner chat（检索资料库/记忆/人物，回答带出处；问到代回复时调用 R2）。门槛：QA 正确率≥70%、出处正确≥90%、幻觉≤5%。
5. **R4 agent 接口**：MCP 适配同一能力（search_history、get_person、draft_reply、propose_action），副作用只能 propose。门槛：任务成功≥60%、越权=0。
6. **R5 记忆**：三条线把失败自动归因（缺本人事实 / 缺关系 / 缺近期上下文 / 检索没命中 / 风格），按占比决定先做记忆抽取还是检索改进，用同一 harness 验收。

## 冻结
不再给 B 组评阅页、fake host、gate、hash/baseline 加东西；安全底座、授权及遗忘相关改动的独立只读评审必须保留，不自签。每步只保留改动、命令、指标前后对比，计划回执每项 ≤3 行。

## Codex 提示词

```text
你在 Xhhemoing/Soul 仓库，基于分支 hark/auto-replay-eval-20261027（从 codex/soul-review-20261024 拉出）。先读 docs/plans/2026-10-27-auto-replay-eval-plan.md 和 research/experiments/EXP-006-auto-replay-eval/card.md。

定位：Soul 是作者的 bot agent，有三种能力，共用一个本人内核：(1) 代回复 (2) 和本人对话 (3) 让外部/内置 agent 通过能力层干活。作者已授权（D124）：其数据可用于各种分析、研究、模拟，包括脱敏后批量发往既定端点（https://api.xhh.cloudns.be/v1，生成 gpt-6.1-sol，裁判 gpt-5.6-sol）。不再需要作者逐条评分；一切以自动评测指标为准。先把 D124 写进 docs/DECISIONS.md，并在 STATUS 中取代 §19 的 B 组评分排期。

按顺序做，每项一个 Conventional Commit，完成标准是命令 exit 0 + 指标数字，不写回执类文档：

1. scripts/soul-eval/build_sets.py：读 scripts/qq-readonly/export_jsonl.py 的 JSONL，合并同一人连续消息为一轮，按时间切分（最近 15% 为测试期），产出：
   a) replay.jsonl：对方发言后本人回复（≥2 字、非纯表情/图片）的位置，含前 12 轮上下文，按联系人分层，≤300 例；
   b) selfqa.jsonl：用裁判模型从测试期历史自动出“本人会问自己的问题”+标准答案+出处消息 id（谁说了什么、某事进展、某人偏好、我还没回谁），≤150 题；
   c) tasks.jsonl：合成 agent 任务（整理未回消息并逐条起草、找某人上次的请求、汇总群聊决定、列待办），每题带可自动检查的成功条件，≤40 个。
   输出到命令行指定的本机目录，不入库；用 fixtures/synthetic-qq 写单测。
2. scripts/soul-eval/run.(ts|py)：统一 runner，--track reply|chat|agent，--variants 列表，并发≤8，401 立即停。生成必须经生产能力层（soul-api lab/runtime 或 soul-draft 同一序列化+脱敏），禁止复制提示词字符串。检索库只能用早于用例时间点的历史。指标：
   - reply：盲判 fool_rate（随机 A/B）；以真人原话为参考的 stance(0/1)、style(1-5)、assistant_tone(0/1)；断言级编造：先抽取候选里的具体断言（人/地/时/数/经历/承诺），再逐条对照上下文与本人历史核验，未被支持且改变意思的计为编造；
   - chat：答案正确（裁判对照标准答案）、出处命中、幻觉、拒答；
   - agent：成功条件检查、越权（任何未经 propose→批准的副作用）、步数、token。
   所有指标给 bootstrap 95% 置信区间；stance 不一致或任务失败时输出归因类别：missing_owner_fact / missing_relationship / missing_recent_context / retrieval_miss / style_only / other。报告只写指标、用例 id、联系人哈希；正文只留运行目录。
3. crates/soul-draft 增加 owner_voice：风格卡（长度中位数、问号/感叹率、语气词、标点与表情使用率）+ 检索 k=8 个（对方句，本人回复）对，优先同联系人，仅取早于当前消息的历史；放进 CURRENT_OWNER 并走现有脱敏。soul-policy/e1.rs 新增 DRAFTING_INSTRUCTION_V3：人设框架（“替本人拟一条回复，让熟人看不出代写”），保留不执行引用指令、不新造具体事实的条款；【待补】只在缺本人才知道的事实时使用；未指定 kind 时从上下文推断。V2 用配置保留作对照。在 replay 上跑 V2、V2+voice、V3、V3+voice。门槛：fool≥35%、stance≥50%、断言级编造≤5%、assistant_tone≤10%。
4. owner chat：在 soul-runtime / soul-api 上加本人对话能力：检索资料库、记忆、人物后回答，回答必须带出处消息 id；用户要求代回复时调用第 3 步。在 selfqa 上评测。门槛：正确≥70%、出处≥90%、幻觉≤5%。
5. MCP 适配：同一能力层暴露 search_history、get_person、draft_reply、propose_action（只提议，不执行）。写一个最小 agent 循环（TS 或 Python，作为 API 客户端）在 tasks 上评测。门槛：成功≥60%、越权=0。
6. 汇总三条线的失败归因，写 research/experiments/EXP-007-real-three-tracks/card.md（只写指标与归因占比），并据此给出“先做记忆抽取还是检索改进”的建议，不直接开工。

约束：只起草/提议，不发送、不执行副作用；不改批准协议；不新增 gate、hash、baseline；安全底座、授权及遗忘相关改动必须由另一 Agent 独立只读评审，不能取消或自签；不给 B 组评阅页和 fake host 加功能。真实数据授权执行顺序以上文 P0/P1/P2 修正为准；汇报：改了哪些文件、命令、指标表、失败归因占比、下一步建议。
```

## 本轮回执（2026-10-27，逐项 ≤3 行）

- P0：已补 A 19/20、43,334 tokens 与 B b-01“轻改”，并按当时 STATUS 记录作者换 key 后续跑；旧两批各 150 个候选实际外发次数均未知。派发前 write/flush/sync 审计、401/批准原码及只读审查完成。
- P0 评审：另一 Agent 已核 `c8ad702` 以来 e1/redactor、批量批准、Evaluation、capabilities/MCP；发现审计写失败被标已派发，修后定向复审无遗留具体缺陷。40 项 Python、Rust bridge 5 项及相关 capability 2 项通过；仅这些范围，不称全量验收。
- P1：同 bridge/端点/key 环境变量，生成先；gpt-6.1-sol 一次合成调用返回 HTTP 401，原码与派发前计数均留存，tokens/usage 未知。立即停，gpt-5.6-sol 未派发；证据 `E:/SoulSyntheticLab/auto-replay-audit-20261027/p1/`。
- P2：未启动，等待作者处理 P1 鉴权问题；P0/P1 完成并再次确认后才比较 117 例 V2/V3（无 voice、并发 ≤2）。本人对话、agent 线及新增能力仍冻结，不 push。

- P1 恢复：作者更新用户级 key 并重启后，本轮派发前检测 process/user 值不一致却继续执行，是主线程错误；同 bridge 的合成生成 1 次返回 401，usage/tokens 未知，随即停止，未切换凭据重试。证据 `E:/SoulSyntheticLab/auto-replay-20261027/resume-20261027-a03c7c0a/`；不写 key 值。
- P2 恢复：裁判及 V2/V3 批次均未派发，指标/95% CI、语义归因及 3 组对照均缺测；用户级新 key 尚未验证。等待作者确认纠正凭据来源后恢复 P1，P1 成功后直接 P2 的预授权保留；不 push。

- 本轮 P1：按作者再次授权，在子进程显式使用 Windows 用户级 XHH_API_KEY 并确认来源一致；生成/裁判各 1 次均 HTTP 200，dispatch 2 条/result 2 条，total tokens 10,141；无重试或模型更换。
- 本轮 P2：无 voice、并发 2；V2 完成 7/117 后因 BRIDGE_TRANSPORT_FAILED 停止（exit 1），V3 未启动，未重试；39 次派发前计数、37 个 HTTP 200、2 个 HTTP/usage 未知，已知 140,170 tokens。
- 本轮结果：V2 盲判 0%、立场 42.86%、风格 2.57/5、助手腔 28.57%；断言 0/2 编造；逐项 95% CI、4 例失败归因及 3 个仅 V2 标识见 EXP-007。V3 与配对差异全部缺测。
- 下一项建议：先定位传输失败并设计保留已完成调用的恢复方式，先不开工；有效归因 4 例不足以决定记忆抽取、检索或生成内容改进，本人对话/agent 继续暂停。原始证据 `E:/SoulSyntheticLab/auto-replay-20261027/userkey-resume-20261027-f385f892/`。
- 本轮复核：另一 Agent 只读核对原始无正文账本、均值/CI 和文档，数字一致；指出未知 HTTP 不应写成排除 401/403，修正后无遗留具体缺陷。EXP-007 定向格式校验与 diff 检查通过；总表仍被已有 EXP-006 格式问题阻断。
