# STATUS
更新：2026-11-06。工作区已收敛为 `E:/Project/Soul` 单一 main，恢复入口见 [handoff](../handoff.md#工作区收敛2026-11-06)；下一阶段见[开发建议](plans/2026-11-06-next-stage-recommendations.md)（建议稿，待作者确认）。总体队列见[长计划](plans/2026-10-28-long-run-development-plan.md)，回复效果切片见[本人声音计划](plans/2026-10-30-owner-voice-plan.md)。

## 能用什么
- 本地工作台：导入、资料浏览、选材/检索、起草脱敏预览、单次批准、生成取消/回读、纠正与遗忘；QQ 接入仍是仓外私有只读链配合脚本。
- 评测：main 的三线评测在 `scripts/soul-eval/`（逐例报告、精确 McNemar、token 上限、停止账本）；voice 的 D124 回放构集、评测与裁判诊断在 `scripts/soul-eval/voice/`（dev 240 / test 60，经 `replay_eval_bridge`）。两套分别运行单测。
- 回放桥经生产单次批准能力执行，派发前持久审计；返回固定错误分类、状态与耗时。输入/输出的已知姓名、账号及结构化 JSON 转义被脱敏，凭据回显拒绝；模板/降级/无效回复不进入评分，先结算已知用量，未知保留预留。
- 项目模型凭据存 Windows Credential Manager `Soul/Xhhemoing-Soul/model-api`，经 `scripts/model-endpoint/` 只注入子进程；模型只用 GPT-6/GPT-6.1。
- M0、M1-1/2/5、M3/M4 合成、E-1～E-4、T-1、P 池已按各自范围完成；MCP 保持冻结。

## 在做什么
- 唯一工作区 `E:/Project/Soul`，在 main 且干净；Codex 集成工作树、`E:/Project/Soul-voice` 与 q203/q200 残留目录已移除，移除前的快照引用与 bundle 已核验。本地 main 比 origin 多 2 个文档提交，未 push。
- D129 的 v0.5 感知与建模材料已原样提交（`4a470d2`）；方向采纳、暂不实施，开工前先定 A2/A3。
- voice 线停在 D1：第二次盲判 `TRANSPORT_FAILED`，HTTP/usage 未知，按规则停止；D2–D4、V0、M2–M6 未开始。

## 卡在哪
- 11-04 回放桥合成修复后，真实入口新增必填的显式 `--identifiers` 表，须来自已获准来源。历史 D1 的 HTTP/usage 仍未知，不能用新桥推算旧消耗或自动恢复。
- voice 授权规定“用量未知即停”；按历史约 1.4% 的传输失败率，D1–D3 约 240 次一次跑完的概率约 4%。主栈 `dispatch_policy.py` 已有容错停止策略，voice 未接入；恢复前须由作者定失败处理。
- 长计划 M1-3/4/6/7/8 仍等作者逐例输出、私有 2a/2b 回执和裁判校准报告；M1-6 的两项指标已被 voice D1 覆盖，且主栈 `eval_common.py` 仍写死已禁用的 gpt-5.6-sol。
- DECISIONS 有两份 D124 原文并存，待作者统一；统一前冲突处按更严格的一方执行。
- 11-04 回放桥：桥测试 19+7、两套 Python 72+222、policy/egress 与核心授权回归 168 项通过；受影响 Rust 目标严格 Clippy、根 fmt、schema/E0 通过。独立安全评审的 JSON 转义缺口已修复并复核；未跑根/桌面完整 workspace、真实 QQ/VFS、平台门禁或人工验收，Actions 未重新核验。
- denylist 实测仍为原 7 处命中、exit 1，无新增，不改提示词或放宽扫描清零；既有 advisories 的 CVSS 4.0 兼容失败未重跑。
- 本工作区 `target/` 中的两个评测桥是 10-31 旧构建，早于 11-04 加固；任何真实运行前须先重建。

## 下一步
- 按[开发建议](plans/2026-11-06-next-stage-recommendations.md)：作者先定是否以 voice D1–D4 取代 M1-6、传输失败如何处理及真实运行授权；之后传输自检 → D1–D4，M1-4/M1-7 并行，M1-3 等 D2 结论再定。
- 等待期间的本机合成工程（禁用模型拦截、voice 接入派发策略、A15 现状测试、denylist 改名、core/fake 一致性、探针迁出、拆大测试文件、文档减负）须作者确认后入队，不自动开始。
- 11-04 与 11-06 两轮局部整理覆盖入口导航、分支与工作区；未核对启用周整理以来全部材料及所有旧锚点，不记完整周整理完成或延后到期。
