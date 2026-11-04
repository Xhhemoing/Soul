# STATUS
更新：2026-11-04。本轮整理入口与历史归档，收敛剩余本地分支；分支与工作区记录见 [handoff](../handoff.md)。总体队列见[长计划](plans/2026-10-28-long-run-development-plan.md)，回复效果切片见[本人声音计划](plans/2026-10-30-owner-voice-plan.md)。

## 能用什么
- 本地工作台：导入、资料浏览、选材/检索、起草脱敏预览、单次批准、生成取消/回读、纠正与遗忘；QQ 接入仍是仓外私有只读链配合脚本。
- 评测：main 的三线评测在 `scripts/soul-eval/`（逐例报告、精确 McNemar、token 上限、停止账本）；voice 的 D124 回放构集、评测与裁判诊断在 `scripts/soul-eval/voice/`（dev 240 / test 60，经 `replay_eval_bridge`）。两套分别运行单测。
- 项目模型凭据存 Windows Credential Manager `Soul/Xhhemoing-Soul/model-api`，经 `scripts/model-endpoint/` 只注入子进程；模型只用 GPT-6/GPT-6.1。
- M0、M1-1/2/5、M3/M4 合成、E-1～E-4、T-1、P 池已按各自范围完成；MCP 保持冻结。

## 在做什么
- 有效 main 工作区为 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`；`E:/Project/Soul` 仍为保留旧现场，不能当作最新 main。其余 worktree、本地分支与远端分支保留，本轮只做本地合并、不 push。
- voice 线停在 D1：第二次盲判 `TRANSPORT_FAILED`，HTTP/usage 未知，按规则停止；D2–D4、V0、M2–M6 未开始。

## 卡在哪
- replay 桥把 401 以外的错误全并成 `TRANSPORT_FAILED`、不写审计、不走 `capabilities::prepare_approved`；runner 传空姓名表，第三人姓名/昵称只按形状脱敏；降级模板回复仍会被打分。修好之前真实重跑判断不了失败原因。
- 长计划 M1-3/4/6/7/8 仍等作者逐例输出、私有 2a/2b 回执和裁判校准报告；M1-6 与 voice D1–D3 可能重复，且旧命令用已禁用的 gpt-5.6-sol。
- DECISIONS 有两份 D124 原文并存，待作者统一；统一前冲突处按更严格的一方执行。
- 既有验证记录中 advisories 因 CVSS 4.0 不兼容 exit 1，denylist 有 7 处命中；本轮只整理文档，未重跑构建或门禁。真实 QQ/VFS、原生 Windows 与发布仍缺证据；Actions 当前开关未重新核验。

## 下一步
- 合成工程：replay 桥复用 main 桥的错误分类并接回审计，传入导入姓名表，排除降级回复；全用 loopback mock，安全底座改动独立评审。
- 之后经作者授权与预算重跑 D1–D4，通过再跑 V0 dev 与 M2；作者本人运行项照旧并行。
- 结构债：研究探针移出 soulcore、拆 `ipc_roundtrip.rs`/`session.rs`、core.ts 与 fakeCore.ts 一致性测试；入口文档去矛盾。
- 本轮局部整理覆盖入口导航、剩余分叉历史与 4 份计划/设计归档；未核对启用周整理以来全部材料及所有旧锚点，不记完整周整理完成或延后到期。
