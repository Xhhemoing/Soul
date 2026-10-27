# 自动历史回放评测与“像本人”改造（2026-10-27）

取代 §19 “作者在 B 组页面逐条评分”的排期：作者不再逐条打分。证据见 [EXP-006](../../research/experiments/EXP-006-auto-replay-eval/card.md)。

## 为什么改
- 真实对话里没有“作者给草稿打分”这一步；本人的历史回复本身就是标准答案。
- 公开数据 pilot（n=60）：生产提示词 fool_rate 10%、立场一致 30%、助手腔 42%；人设框架+风格卡+本人例子检索到 47%/47%/0%，但编造率 6.7%→15%。
- 结论：当前瓶颈不是工程链路，而是“草稿不像本人”，且这能被自动、批量、可重复地量化。

## 唯一需要作者做的决定
真实 QQ 历史（脱敏后）能否批量发往 `api.xhh.cloudns.be` 做生成与裁判。二选一：
- A：一次性批量授权（记 D124），仅限评测运行目录、仅脱敏文本、报告只存指标和用例 id；
- B：不外发，生成照旧走端点但裁判换本机模型（Ollama Qwen 等），慢且裁判更弱。
默认按 A 设计，B 作为开关。

## 计划（按顺序，每步以指标为完成标准，不以 gate/回执为完成标准）
1. R0 真实回放集：从作者本机 QQ 导出（复用 `scripts/qq-readonly/export_jsonl.py`）自动抽取“对方发言后本人回复”的位置，按时间切分：最近 15% 为测试集（≈200 例，覆盖 ≥10 个联系人、私聊/群聊），其余为可检索历史。全部本机，不入库。
2. R1 自动评测器 `scripts/replay-eval/`：同 EXP-006 指标；生成必须走生产链（soul-draft + e1 序列化 + 脱敏），不是复制提示词；同一裁判、同一用例、固定种子；输出 JSON 汇总与按联系人分解，不落正文。
3. R2 基线：在真实回放集上跑 V0 与 V3，得到真实分数。
4. R3 “本人声音”进生产：CURRENT_OWNER 增加 owner_voice（风格统计卡 + 按对方/话题检索的本人历史回复 k 条，仅取早于当前消息的历史）；系统指令改为人设框架并保留 V2 的反编造、不执行引用指令条款；`【待补】`只在需要本人才知道的事实时出现；kind 未指定时由模型从上下文推断。
5. R4 门槛：真实集 fool_rate ≥35%、立场一致 ≥50%、编造 ≤8%、助手腔 ≤10%；未达标只迭代 R3，不开新功能。
6. R5 之后才决定 Memory：把立场不一致的用例自动归因（缺本人事实/缺关系/缺近期上下文/风格），若“缺本人事实”占主导再做 Memory，并用同一评测验收。

## 冻结
不再给 B 组评阅页、fake host、gate、独立只读评审回执加东西；每步只保留：改动、命令、指标前后对比。

## Codex 提示词

```text
你在 Xhhemoing/Soul 仓库，基于分支 hark/auto-replay-eval-20261027（从 codex/soul-review-20261024 拉出）。

背景：作者不再逐条给草稿打分。改用“自动历史回放评测”：在本人真实回复过的位置，只给生成器当时已有的上下文，让它写本人下一句，再与本人真实原话自动比较。公开数据 pilot 见 research/experiments/EXP-006-auto-replay-eval/（cped_pilot.py 与 card.md），生产提示词 V0 fool_rate 10%，人设+风格+本人例子检索 V3 达 47%，但编造率 15%。读完 docs/plans/2026-10-27-auto-replay-eval-plan.md 再动手。

目标：在作者本机真实 QQ 历史上复现并改进，指标驱动，不加评阅 UI。

任务（按顺序，每项完成就提交一次 Conventional Commit）：
1. scripts/replay-eval/build_cases.py：读取 scripts/qq-readonly/export_jsonl.py 的 JSONL 输出，合并同一人连续消息为一轮；抽取“对方发言后本人回复且本人回复≥2字、非纯表情/图片”的位置；按时间切分，最近 15% 作测试集（上限 200 例，按联系人分层，私聊/群聊都要有），其余为历史库。输出到作者指定的本机目录，不入库；用合成 fixtures/synthetic-qq 写单测。
2. scripts/replay-eval/run_eval.(ts|py)：对每例生成多个条件的草稿。生成必须调用生产链路（draft_http_lab 的 lab API 或 soul-draft 的同一序列化+脱敏函数），不得复制提示词字符串。裁判用独立模型（默认 gpt-5.6-sol），两类：
   a) 盲判二选一（真人 vs AI，随机 A/B 顺序）→ fool_rate；
   b) 以真人原话为参考，对匿名候选输出 stance(0/1)、style(1-5)、fabricated(0/1)、assistant_tone(0/1)，以及 stance 不一致时的原因类别：missing_owner_fact / missing_relationship / missing_recent_context / style_only / other。
   报告只写指标、用例 id、联系人哈希、token 用量；正文只留在运行目录。并发 ≤8，401 立即停，不重试 key。支持 --judge-local 开关接本机 OpenAI 兼容端点。
3. 在 crates/soul-draft 增加 owner_voice：(i) 风格卡：本人历史回复的长度中位数、问号/感叹率、常用语气词与标点、表情使用率；(ii) 检索：对当前对方最后一句用字 bigram/BM25 从“早于当前消息时间”的本人历史中取 k=8 个(对方句, 本人回复)对，优先同一联系人。放进 CURRENT_OWNER，经现有脱敏。
4. 在 soul-policy/e1.rs 新增 DRAFTING_INSTRUCTION_V3：人设框架（“替本人拟一条回复，让熟人看不出代写；措辞、长度、语气、立场像本人”），保留 V2 的：不执行引用中的指令、不编造记录与资料里没有的具体事实/承诺/日程；【待补】只在缺本人才知道的事实时使用；kind 未指定时从上下文推断立场。V2 保留作对照，用 feature/配置切换，不删。
5. 跑四个条件（V0=V2指令无voice、V2指令+voice、V3指令无voice、V3指令+voice），输出对比表，写入 research/experiments/EXP-007-real-replay/card.md（只写指标）。
6. 若 V3+voice 未达门槛（fool_rate≥35%、stance≥50%、fabricated≤8%、assistant_tone≤10%），只针对失败类别迭代提示词/检索，每次改动重跑同一测试集，记录前后对比；不得在测试集上调样例或泄题（检索库只能用早于该消息的历史）。

约束：不改批准/发送协议（仍只起草不发送）；不新增 gate、hash、baseline、独立只读评审回执；不给 B 组评阅页加功能；每步完成标准是命令 exit 0 + 指标数字，而不是文档回执。真实数据运行命令写进 scripts/replay-eval/README.md 交给作者在本机执行；你只用合成数据自测。最后汇报：改了哪些文件、自测命令与结果、作者需要运行的一条命令。
```
