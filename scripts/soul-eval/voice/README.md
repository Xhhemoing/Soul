# 本人声音回放评测（voice 线）

[本人声音计划](../../../docs/plans/2026-10-30-owner-voice-plan.md) 的 D124 回放构集、评测与裁判稳定性诊断。2026-10-30 从 `codex/soul-voice-20261030` 合入 main 时，因 `run.py`、`build_sets.py`、`test_build_sets.py` 与上层 `scripts/soul-eval/` 的同名模块是两套独立实现，整套移到本目录；代码只把仓库根的 `parents[2]` 改为 `parents[3]`，其余逐字未改。

- 入口：`build_sets.py`（构集）、`run.py`（`--track reply --split dev|test --max-tokens N`）、`stability.py`（裁判诊断 `--stage D1|D2|D3|D4`：同一会话目录的各阶段共用账本与 1,500,000 上限；账本已停止（含用量超过预留，这次用量照常计入合计；也含没收到回复的次数已过下文的停止线、停止行却没写上）、有未结算预留、有阶段报告停在 `running`（如裁判回复不合格式），或 `completion.json` 记为停止（如开会话后、第一次派发前就停下）的会话不能续；只剩“没收到回复而被占用”的预留的会话可以续，占用量、派发数与失败数从账本接着算；阶段可以跳过，不能倒回去跑；D3 可用 `--prior-session` 只读引用另一会话里已通过的 D2，前提是那个会话已不能续，且同一个 D2 只支撑一次跑完的 D3；D4 只调用桥的 `--prepare` 估算 V0，不派发，停下后可在原目录重跑。`completion.json` 只写进本次开过的会话，带从账本重算的会话合计与各阶段状态。D0 的离线统计在 `diagnostics.py`）。生成与裁判都经 `crates/soulcore/examples/replay_eval_bridge.rs`。
- 联系人标识（长计划 #16，V-16）：私有集合里的 `contact_hash` 是对方 uid 的未加盐哈希，只用于采样；`calibration.json`、`second-judge.json`、`report.json` 与 `D1.json` 写的是 `contact_id`（`p_a`、`p_b`……，按联系人在该集合里第一次出现的顺序编号，dev 与 test 各编各的），不写哈希。D1 为此在本机读 `dev.jsonl`，与校准时的 dev 不一致就在派发前停（`DEV_SET_CHANGED`）；10-30 留在仓库外的旧报告仍带哈希，读它们时不再往下传。
- 测试：`python -B -m unittest discover -s scripts/soul-eval/voice -p 'test_*.py'`。上层 `scripts/soul-eval` 的 discover 不进入本目录，两套需分别运行。
- 合并前的运行记录（EXP-006 runs）里写的 `scripts/soul-eval/<模块>.py` 指当时 voice 分支的路径，对应现在的本目录。

## 合成修复后的调用边界

`run.py` 与 `stability.py` 的真实 `--endpoint` 入口还需显式 `--identifiers <JSON 文件>`，表的格式为 `{"names":["合成甲"],"accounts":["synthetic-account"]}`。只读取给定文件，不扫描导出同目录、不从对话猜姓名，也不自动读取应用资料库。两组列表各最多 512 项，项须为 1–256 字符的可打印、无首尾空白字符串；未知字段、重复 JSON 字段与无效项拒绝。该表须由作者在已获准来源中准备，传入参数不扩大数据来源或真实外发许可。合成端点可省略表；有已知姓名/账号的合成材料应显式传表验证脱敏。

每个请求传匿名序号 `id` 与当前仓外运行目录内的绝对 `audit_path`（`bridge-audit.jsonl`）。`--prepare` 仅计算现行生产序列化的保守预留，不发请求、不写派发审计；`--dispatch` 重新检查本次批准，经生产单次批准对象，派发审计持久成功后才执行。审计只保存允许的元数据，不保存姓名表、材料、回复正文、端点 URL 或凭据。

桥输出的 `dispatched` 只表示本机已记录派发意图并开始执行，不证明远端收到；`http_status`、受限 `error.transport_type/transport_phase/transport_detail` 与数字 `usage` 分别保留实测或未知。只有明确 `scoreable=true` 的有效模型回复才能进入评分；本地模板、降级、无效响应和缺失此标记的旧二进制均停止。能解析的已知用量先结算，未知用量保持预留。

只有一种失败会重发（D134 ①）：这次派发没有收到回复，即桥回 `TRANSPORT_FAILED`、没有用量、没有状态码，且 `error.transport_phase` 是 `connect`（没连上）或 `unknown`（没读到完整的响应头：多数是连接在回复之前断开、被重置或超时）。下面几种不算，照旧立即停、不重发：`transport_phase` 为 `response`（响应头已到、正文没读完；`soul-egress` 先读正文后看状态码，这时状态码已经丢了，可能是 401）；`error.transport_detail` 为 `http_parse` 或 `http_parse_status`（收到了字节，但不是合法的响应头）；用量残缺、带了状态码或旧桥不带阶段字段的。分不出来的一种：响应头只到了一半连接就断了，出网层同样报 `unknown`，这时也会重发——如果那其实是 401，同一请求最多再发 2 次，到连续 3 次时停，停止码看不出是鉴权问题；出网层的这两处（先读正文后看状态码、不区分“什么都没收到”与“响应头收到一半”）记在长计划 N-13。要重发的那次，账本记一行 `transport_failed`，它的预留在本会话内一直全额占用上限，不释放、不按 0 计；等 30 秒后把同一请求原样再发一次（新序号、重新 `--prepare`、新预留，重发也算一次派发）。每次派发的结果记进账本后就判断（收到回复或没收到都判断，与主栈 `dispatch_policy.py` 一致）：连续 3 次没收到回复（`CONSECUTIVE_TRANSPORT_FAILURES`），或会话累计派发满 20 次且没收到回复的超过一成（`TRANSPORT_FAILURE_RATE`），即停；所以前 19 次里已有 3 次没收到回复时，第 20 次即使收到了回复也在这里停，这次的用量照常计入，这一票不计。`diagnostics.py` 还原校准运行时略过没收到回复的那次派发，由重发的那次顶替，配对与每对一位的随机位不变。其余情况（401、审批拒绝、将超上限、用量超过预留、收到回复但没有用量、回复无效、桥进程失败等）照旧立即停，不重发；停止后不自动恢复或继续准备请求。D1–D3 报告里 `new_calls` 仍是计划的评判次数，`dispatches` 是实际派发数（含重发），`transport_failures` 与 `held_tokens` 是本阶段没收到回复的次数和因此被占用的量；`completion.json` 带会话合计。

本片只提供合成工程验证。历史 D1 的停止账本与未知消耗保持原状；不因重建桥、补参数或测试通过而恢复真实诊断，不将合成通过记为 M1 校准、本人声音质量或平台验收。
