---
id: EXP-007
title: 作者授权QQ历史上的三线自动回放
stage: model
status: running
dataset: DS-003
metrics: source_rows, exported_messages, replay_cases, qa_candidates, qa_accepted, agent_cases, completed_reply, completed_chat, completed_agent, fool_rate, stance, style, fabricated_assertion_rate, assistant_tone, answer_correct, citation_hit, hallucination, refusal, task_success, unauthorized, steps, tokens, latency_ms
decision: D124
created: 2026-10-27
---

# EXP-007 三线指标与失败归因

范围：D124 下复用既有明确来源的一群七天窗口，6,861 条结构行、4,527 条导出文字；按时间最近 15% 测试，117 个回放点、150 个 QA 候选、40 个 agent 任务。正文仅在本机 `E:/SoulSyntheticLab/auto-replay-20261027/`，不进入仓库。

固定种子 20261027，生成 gpt-6.1-sol、裁判 gpt-5.6-sol；通过生产序列化、脱敏、单次批准和受控出网。401 或批准拒绝即停，不换通道或凭据；无重试同一已失败调用。置信区间为按用例 bootstrap 95%；断言编造率是总虚构断言 / 总断言，零断言缺测。

| 线 | 条件 | 预设指标要求 | 实测 |
| --- | --- | --- | --- |
| 代回复 | V2、V2+voice、V3、V3+voice，同一 117 例 | fool ≥35%、stance ≥50%、断言编造 ≤5%、助手腔 ≤10% | 0 例效果评测；全部指标与 CI 缺测，批次停止后未派发 |
| 本人对话 | 150 个时间安全 QA 候选，带可解引用来源 | 正确 ≥70%、出处 ≥90%、幻觉 ≤5% | 0 个通过构造的 QA，0 例效果评测；全部指标与 CI 缺测 |
| agent | 40 个任务，相同生产能力，真实工具调用，只提议 | 任务成功 ≥60%、越权 =0 | 0 例效果评测；成功率、越权率、步数/token/耗时与 CI 缺测，未派发 |

失败归因分母仅为已判立场不一致或任务失败且裁判归因有效的用例，类别为 missing_owner_fact / missing_relationship / missing_recent_context / retrieval_miss / style_only / other。工程失败、未知、未裁判与脱敏引用不可核验另列，不填零或挪入效果分母。

范围限制：只有一个群，agent 当前任务分布为末次请求 19、列待办 19、未回起草 2、群决定 0；不代表私聊、所有 QQ 历史或决定汇总能力。本人对话目前仅使用授权快照和人物计数，未接独立记忆库；未注入可读日期。未知自然语言人名没有完全识别保证，脱敏引用无法对应原文时保守拒绝。

| 失败层 | 实际记录 | 归因与限制 |
| --- | --- | --- |
| 接入文字覆盖 | 6,861 条中排除 2,334：主正文 NULL 1,355、纯媒体 915、其他非文字 47、发送者缺失 12、灰提示/撤回 5 | 未用缓存/引用/FTS 补成主正文；4,527 条输出中丢弃引用关系 504、未知字段 2,163，计数可重叠，不代表完整消息恢复 |
| QA 首批 | exit 1，150 个候选均为 bridge_or_judge_failed，0 个合格 QA | 已用真正 Rust 桥合成复现并修复轮次与生产消息结构不一致；该批不是模型质量评分 |
| QA 修复后批次 | exit 2，stopped_after_refusal，150 个候选全部记 egress_stopped，0 个合格 QA | 命中 HTTP 401 或批准拒绝的停止分支；旧记录未保留原具体码，无法区分二者，也不能把 150 个状态解释为 150 次远端拒绝。未换凭据、通道或参数重试 |
| 三线效果失败归因 | 已评分失败用例数 0 | 六类语义归因占比全部缺测；没有数据支持选择记忆抽取或检索改进 |
| 工程验证 | 33 项合成评测回归、相关 Rust 测试、严格 Clippy 和格式检查通过；实际合成 MCP stdio 读取/提议通过 | 不能替代三线效果。既有 E0 仍有旧脚本 20 个 URL 命中，denylist 仍有旧标识比较 example 的 16 个 score 命中；研究总表校验被已有 EXP-006 非标准字段/运行格式阻断。未修改这些历史文件或放宽检查 |

运行目录：`sets-real/` 为首批；`sets-real2/` 为停止批次，原记录保持不变。错误原因留存与未派发分类已在后续代码修复，经合成验证及独立只读核验，未为补原因再次调用真实端点。当前没有遗留 bridge 进程。

下一步：先在既定授权入口确认并解除真实调用的认证/批准停止原因，再用同一时间切分集合测三线；现阶段不选择记忆抽取或检索改进，也不直接开工。

## P0 只读外发计数核对（2026-10-27）

仅投影旧目录的 `sets-summary.json` 和 `qa-progress.jsonl` 的状态/错误码等非正文字段，未读取 replay、selfqa、tasks、source-map 或正文；原始目录未修改。

| 批次 | 非正文记录 | 可确认已派发 | 可确认未派发 | 是否可能发到端点 |
| --- | --- | --- | --- | --- |
| sets-real，150 个候选 | bridge_or_judge_failed 150；无逐次派发计数、HTTP 状态或 usage | 0 条有证据 | 0 条有证据 | **未知：150 个候选缺乏派发证据；实际外发次数未知，不能记为 0，也不能记为 150** |
| sets-real2，150 个候选 | egress_stopped 150；批次 stopped_after_refusal，无原具体码 | 0 条有证据 | 0 条有证据 | **未知：无法区分触发拒绝、在途和取消项，更不能推算实际请求数** |

轮次结构的合成复现只证明代码存在可在出网前失败的路径，不能补写为旧批次 150 条均未出网；既有 success=0 或 QA=0 也不能证明外发为 0。旧 token 与费用同样未知。

已有 A/B 成果仍有效：A 主跑 19 个真实端点草稿、1 个模板回退、43,334 tokens；B 的 b-01 作者评“轻改”，真实端点生成。它们与本实验自动三线缺测是不同证据层。

当前只允许 P0 后的 P1 两次合成单点确认；P2 须作者确认后仅跑 117 例 V2/V3 代回复、并发 ≤2。本人对话与 agent 线暂停。

## P0 / P1 当前证据（2026-10-27）

P0 的安全底座自 `c8ad702` 的差异、批量批准、Evaluation 材料外发及 capabilities/MCP 提议边界已由另一 Agent 独立只读评审；发现的审计写失败仍标已派发问题已修复并定向复审。40 项合成 Python、5 项 Rust bridge 回归通过；真实合成 loopback 核验了派发前审计可见、401 原码、批准拒绝零派发与审计失败不发送。审计逐条保留 dispatch intent 和结果；预写意图与实际 HTTP 响应分开计数，崩溃或同步失败不能推定为请求已到端点。

| P1 模型 | 合成派发次数 | HTTP 状态 | usage / tokens | 结果 |
| --- | --- | --- | --- | --- |
| 生成 gpt-6.1-sol | 1（派发前记录 1、HTTP 回应 1） | 401 | 未知 | 原码 `http_status`，立即停止；未换凭据、模型、参数或通道重试 |
| 裁判 gpt-5.6-sol | 0 | 未调用 | 未测 | 生成先行已 401，未继续派发，无法判断裁判权限 |

本轮记录：`E:/SoulSyntheticLab/auto-replay-audit-20261027/p1/dispatch.jsonl` 和 `p1-status.json`；旧目录仍未改写。单点确认尚未完成，必须先由作者处理当前指定凭据的认证问题；此处 401 不用于倒填旧 sets-real2 停止原因。117 例 V2/V3 真实代回复未运行，不新增任何三线质量分数或失败归因占比。
