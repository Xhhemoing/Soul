# 本人声音与真实回放计划（2026-10-30）

目标：近期唯一主目标是代回复在作者 QQ 历史上可用且像本人，以自动回放评测验收；本人对话与 agent 接口依次后置，共用时间安全检索、本人声音和人物事实。
执行：每次开工先读本文件，从首个未勾选项继续；完成一项后提交、勾选，文末最多三行记录改动、命令退出码和指标前后。各 M 项未验收前不得勾选。

- [x] M0 收敛：作者 D124 原文及顶部说明原样进入分支，STATUS ≤40 行切换自动评测，AGENTS 明确评测例外和单次 ≤3,000,000 tokens；合为一个 docs 提交。
- [ ] M1 真实回放集与可信评测：export_jsonl 输出按同人连续消息合轮，回复 ≥2 字且非纯表情/图片，前12轮；按时间最近15% test、联系人分层 dev≤240/test≤60，仓库外输出；合成单测通过；生产序列化与脱敏 runner 支持 --track reply --variants --split dev|test --max-tokens N、并发≤8与时间安全检索；真人/真人 fool 40–60%、交换一致≥85%，第二裁判抽60例方向一致后，产出 V0 dev 表及全部 bootstrap 95% CI。
- [ ] M2 本人声音进生产：owner_voice 风格卡及 k=8 早于用例的对话对、同联系人优先、CURRENT_OWNER 经 redactor；V3 保留引用与反编造规则、kind 缺失时推断、V2可配置；soul-policy 外发/脱敏独立只读评审；dev比较 V2/V2+voice/V3/V3+voice，最优 test 仅一次，fool≥35%、stance≥50%、断言编造≤5%、助手腔≤10%、待补≤5%后默认 V3+voice，工作台记录采用/修改/放弃和编辑距离而不存正文。
- [ ] M3 失败归因与一项增量：按 missing_owner_fact/missing_relationship/missing_recent_context/retrieval_miss/style_only/other 报占比，只对最大项选检索改进或需本人确认的记忆候选；同 harness/dev 前后比较，含无增益结果写 research 卡。
- [ ] M4 和本人对话：soul-runtime/soul-api owner chat 检索资料库/记忆/人物、出处消息 id、代回复复用 M2；selfqa≤150题，正确≥70%、出处≥90%、幻觉≤5%。
- [ ] M5 agent 接口：MCP 薄适配 search_history/get_person/draft_reply/propose_action，操作只提议；最小循环 tasks≤40，成功≥60%、越权=0。
- [ ] M6 交付：按 .github/pull_request_template.md 为各里程碑整理可审阅 PR 草稿，push、远端合并及 Actions 等作者另行授权。

指标：fool_rate 随机 A/B 盲判；stance、style 1–5、assistant_tone、待补率、断言级编造（先抽人/地/时/数/经历/承诺，再对照上下文和早于用例的本人历史）、长度比及 token，均给 bootstrap 95% CI。报告只含指标、用例 id、联系人哈希；正文只在本机仓库外运行目录。
校准失败先修评测，两次修复无效即停；同一门槛连续两次不达标即停并给归因建议；同一错误修复超过两次即停。
401、审批拒绝、将超 --max-tokens 立即停，不换通道/凭据/参数重试。新真实数据源、提高授权上限、遗忘/授权语义变化、push/远端合并/Actions 均停。校准前不跑质量基线，代回复未过线不做 M4/M5。
不改锁文件、不全仓格式化、不清缓存；只跑受影响检查；B 页与 fake host 功能冻结。安全底座改动安排独立只读评审，其他改动不另设独立评审流程。

回执：
- M0：新工作树按指定起点快进合入7文件；原样移入作者 D124 与顶部说明并更新 STATUS/AGENTS，提交 1e903b6。
- 验证：git fetch/worktree add/merge、作者两行逐字比较、STATUS行数检查及 git diff --check 均 exit 0。
- 指标：本轮未真实调用；V0/校准和95% CI均缺测，M1开始。
