# STATUS
更新：2026-11-04。本轮完成分支清理与 main 远端同步，恢复入口见 [handoff](../handoff.md)。回放桥修复属于[本人声音计划](plans/2026-10-30-owner-voice-plan.md)的 M1 合成工程准备；总体队列见[长计划](plans/2026-10-28-long-run-development-plan.md)。

## 能用什么
- 本地工作台：导入、资料浏览、选材/检索、起草脱敏预览、单次批准、生成取消/回读、纠正与遗忘；QQ 接入仍是仓外私有只读链配合脚本。
- 评测：main 的三线评测在 `scripts/soul-eval/`（逐例报告、精确 McNemar、token 上限、停止账本）；voice 的 D124 回放构集、评测与裁判诊断在 `scripts/soul-eval/voice/`（dev 240 / test 60，经 `replay_eval_bridge`）。两套分别运行单测。
- 回放桥经生产单次批准能力执行，派发前持久审计；返回固定错误分类、状态与耗时。输入/输出的已知姓名、账号及结构化 JSON 转义被脱敏，凭据回显拒绝；模板/降级/无效回复不进入评分，先结算已知用量，未知保留预留。
- 项目模型凭据存 Windows Credential Manager `Soul/Xhhemoing-Soul/model-api`，经 `scripts/model-endpoint/` 只注入子进程；模型只用 GPT-6/GPT-6.1。
- M0、M1-1/2/5、M3/M4 合成、E-1～E-4、T-1、P 池已按各自范围完成；MCP 保持冻结。

## 在做什么
- 有效 main 工作区为 `C:/Users/86080/.codex/worktrees/soul-integration-20261029/Soul`；已同步到 origin，删除 9 条本地与 63 条远端旧分支，两端仅 main。74 条原引用已备份并实际恢复核验；原目录/voice/q203 在原提交 detach，文件与 index 保留。
- voice 线停在 D1：第二次盲判 `TRANSPORT_FAILED`，HTTP/usage 未知，按规则停止；D2–D4、V0、M2–M6 未开始。

## 卡在哪
- 本片合成链路已修复；真实入口新增必填的显式 `--identifiers` 表，须来自已获准来源。历史 D1 的 HTTP/usage 未知仍未知，不能用新桥推算旧消耗或自动恢复。
- 长计划 M1-3/4/6/7/8 仍等作者逐例输出、私有 2a/2b 回执和裁判校准报告；M1-6 与 voice D1–D3 可能重复，且旧命令用已禁用的 gpt-5.6-sol。
- DECISIONS 有两份 D124 原文并存，待作者统一；统一前冲突处按更严格的一方执行。
- 本轮桥测试 19+7、两套 Python 72+222、policy/egress 与核心授权回归 168 项通过；受影响 Rust 目标严格 Clippy、根 fmt、schema/E0 通过。独立安全评审的 JSON 转义缺口已修复并复核；未跑根/桌面完整 workspace、真实 QQ/VFS、平台门禁或人工验收，Actions 未重新核验。
- denylist 实测仍为原 7 处命中、exit 1，无新增，不改提示词或放宽扫描清零；既有 advisories 的 CVSS 4.0 兼容失败未重跑。

## 下一步
- 本片合成工程与本地集成已完成，后续依既有队列处理真实诊断、作者证据与结构债，不自动扩大本片范围。
- 之后经作者对具体来源、标识表与预算的授权重跑 D1–D4，通过再跑 V0 dev 与 M2；作者本人运行项照旧并行。
- 结构债：研究探针移出 soulcore、拆 `ipc_roundtrip.rs`/`session.rs`、core.ts 与 fakeCore.ts 一致性测试；入口文档去矛盾。
- 本轮局部整理覆盖入口导航、剩余分叉历史与 4 份计划/设计归档；未核对启用周整理以来全部材料及所有旧锚点，不记完整周整理完成或延后到期。
