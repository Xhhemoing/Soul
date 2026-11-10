# 本人声音回放评测（voice 线）

[本人声音计划](../../../docs/plans/2026-10-30-owner-voice-plan.md) 的 D124 回放构集、评测与裁判稳定性诊断。2026-10-30 从 `codex/soul-voice-20261030` 合入 main 时，因 `run.py`、`build_sets.py`、`test_build_sets.py` 与上层 `scripts/soul-eval/` 的同名模块是两套独立实现，整套移到本目录；代码只把仓库根的 `parents[2]` 改为 `parents[3]`，其余逐字未改。

- 入口：`build_sets.py`（构集）、`run.py`（`--track reply --split dev|test --max-tokens N`）、`stability.py`（裁判诊断 `--stage D1|D2|D3|D4`：同一会话目录的各阶段共用账本与 1,500,000 上限；账本已停止（含用量超过预留，这次用量照常计入合计）、有未结算预留、有阶段报告停在 `running`（如裁判回复不合格式），或 `completion.json` 记为停止（如开会话后、第一次派发前就停下）的会话不能续；阶段可以跳过，不能倒回去跑；D3 可用 `--prior-session` 只读引用另一会话里已通过的 D2，前提是那个会话已不能续，且同一个 D2 只支撑一次跑完的 D3；D4 只调用桥的 `--prepare` 估算 V0，不派发，停下后可在原目录重跑。`completion.json` 只写进本次开过的会话，带从账本重算的会话合计与各阶段状态。D0 的离线统计在 `diagnostics.py`）。生成与裁判都经 `crates/soulcore/examples/replay_eval_bridge.rs`。
- 联系人标识（长计划 #16，V-16）：私有集合里的 `contact_hash` 是对方 uid 的未加盐哈希，只用于采样；`calibration.json`、`second-judge.json`、`report.json` 与 `D1.json` 写的是 `contact_id`（`p_a`、`p_b`……，按联系人在该集合里第一次出现的顺序编号，dev 与 test 各编各的），不写哈希。D1 为此在本机读 `dev.jsonl`，与校准时的 dev 不一致就在派发前停（`DEV_SET_CHANGED`）；10-30 留在仓库外的旧报告仍带哈希，读它们时不再往下传。
- 测试：`python -B -m unittest discover -s scripts/soul-eval/voice -p 'test_*.py'`。上层 `scripts/soul-eval` 的 discover 不进入本目录，两套需分别运行。
- 合并前的运行记录（EXP-006 runs）里写的 `scripts/soul-eval/<模块>.py` 指当时 voice 分支的路径，对应现在的本目录。

## 合成修复后的调用边界

`run.py` 与 `stability.py` 的真实 `--endpoint` 入口还需显式 `--identifiers <JSON 文件>`，表的格式为 `{"names":["合成甲"],"accounts":["synthetic-account"]}`。只读取给定文件，不扫描导出同目录、不从对话猜姓名，也不自动读取应用资料库。两组列表各最多 512 项，项须为 1–256 字符的可打印、无首尾空白字符串；未知字段、重复 JSON 字段与无效项拒绝。该表须由作者在已获准来源中准备，传入参数不扩大数据来源或真实外发许可。合成端点可省略表；有已知姓名/账号的合成材料应显式传表验证脱敏。

每个请求传匿名序号 `id` 与当前仓外运行目录内的绝对 `audit_path`（`bridge-audit.jsonl`）。`--prepare` 仅计算现行生产序列化的保守预留，不发请求、不写派发审计；`--dispatch` 重新检查本次批准，经生产单次批准对象，派发审计持久成功后才执行。审计只保存允许的元数据，不保存姓名表、材料、回复正文、端点 URL 或凭据。

桥输出的 `dispatched` 只表示本机已记录派发意图并开始执行，不证明远端收到；`http_status`、受限 `error.transport_type/transport_phase/transport_detail` 与数字 `usage` 分别保留实测或未知。只有明确 `scoreable=true` 的有效模型回复才能进入评分；本地模板、降级、无效响应和缺失此标记的旧二进制均停止。能解析的已知用量先结算，未知用量保持预留；失败或停止后不自动重试、恢复或继续准备请求。

本片只提供合成工程验证。历史 D1 的停止账本与未知消耗保持原状；不因重建桥、补参数或测试通过而恢复真实诊断，不将合成通过记为 M1 校准、本人声音质量或平台验收。
