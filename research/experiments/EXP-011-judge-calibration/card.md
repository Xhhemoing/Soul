---
id: EXP-011
title: 裁判位置偏差与同位置重判一致性有多大
stage: model
status: abandoned
dataset: DS-001, DS-003
metrics: complete_cases, position_bias, position_disagreement_rate, same_position_agreement_rate, attempts, known_tokens, usage_missing
decision: D131
created: 2026-10-28
---

# EXP-011 裁判校准准备

> 2026-11-06 放弃（[D131](../../../docs/DECISIONS.md#2026-11-06-旧文档作废与并存冲突统一)），未运行。本卡写于禁用 gpt-5.6-sol 之前，当时代码里的裁判就是它，现在运行会改用 gpt-6-sol，与登记时不符；位置偏差与重判一致性改由[语音计划](../../../docs/plans/2026-10-30-owner-voice-plan.md) D1–D4 用 gpt-6-sol 测量。下文作业命令不要运行。

## 问题与预期

M1 需要区分生成方法的差异与裁判自身的位置偏差、重判噪声。本实验只校准测量器，不重新生成草稿，不据 40 例的点估计决定采用某项产品增量。运行前的零偏差预期是：交换 A/B 后更像本人的内容应保持相同；同位置重复判断应一致。实际偏差和一致性连同分母、区间与缺测报告，不预设达标率或新增发布门禁。

（历史，D131 前）当前仅登记设计并准备合成工具。DS-001 作为既有合成夹具种子，测试中临时构造 40 例缓存；DS-003 的实际缓存、回放集和导出不在本轮读取范围。真实实验仍为 planned，须经长时间计划作者待办 #6 决定后由作者运行或按该任务明确授权；本卡不是外发授权。

## 固定材料与顺序

- 固定复用 EXP-008 已完成的 40 份 V3/no-voice/C12 草稿，各与同一回放用例的本人参考回复组成盲判对；不比较新的生成条件、不重新生成 C12，不换例补缺测。
- 使用已有 `c12-cache.metadata.json` / `c12-cache.private.jsonl` 的严格读取链，核对 EXP-008、C12、seed、完整 40 例、原 case identity 和来源；拒绝缺例、重复、身份漂移、不同 rubric 或不完整缓存，首次裁判前验证整个输入。
- rubric 固定 v1；本项的“同位置重判”是本次新判断的复判，不把历史裁判分数混入新的重测样本。历史评分不复用为本次三次判断之一。
- seed 固定 20261027：先按 case_id 排定集合，再固定种子打乱；20 例首判 AI 在 A、20 例在 B，交换顺序相互平衡。每例依次首判、换位判、同首判位置重判，共三次新盲判。报告逐次记录实际 AI 位置与选择，不从结果反推位置。
- 三次使用同一份缓存草稿、本人参考、严格早于 as_of 的材料与旧盲判 rubric，经既有生产 Rust bridge 的脱敏、单次批准、精确 origin 与审计链。默认其他评测请求正文保持不变；不新增直连 HTTP 或生成入口。
- 实际 `identifiers.names/accounts` 是脱敏材料的一部分，必须按内容绑定到私有配置；恢复不能只核对字典路径，更换同一路径内容也要在新派发前拒绝。仅绑定实际姓名/账号配置，不保存 API key 或环境变量值，也不把字典写进公开报告；未提供字典时绑定实际空配置，不据此声称已做注册姓名脱敏。

## 指标、分母与限制

完整三判的用例才进入共同校准分母。报告每例阶段状态、AI 位置、A/B 选择和是否选择 AI；只留固定枚举、计数和指标，不含草稿、参考、上下文或裁判原始正文。

- position_bias：同例 AI 在 A 时被选为更像真人的比例，减 AI 在 B 时的比例；配对 McNemar、近似配对 Newcombe 与原 case bootstrap 保留其适用限制。
- position_disagreement_rate：同一内容对换位后内容判断不一致的比例。
- same_position_agreement_rate：首判与同位置重判内容判断一致的比例。
- complete_cases、attempts、known_tokens、usage_missing：完整/缺测与调用账本口径分别保留；未知用量不填零，不把三判缺一的例子当完整配对。

单群、同源缓存、40 例、裁判调用时段和同例连续调用的相关性均不能由本工具消除；顺序平衡不证明不存在时段效应。退化区间不作等价、方向或安全结论；本实验不提供生成收益或真实用户认可证据。

## 调用估算、预算与停止

完整成功运行固定 40 × 3 = 120 次新裁判调用，0 次草稿生成。按仓内证据复核的历史约 4,500 tokens/裁判作机械估算为约 540,000 tokens；输入、输出与缓存时段差异会改变实际值，该数不是费用承诺。拟定派发前已知 tokens 停止阈值 1,000,000，真实运行前由作者 #6/#7 确认；最后一次请求的用量可能跨过该阈值，已有未知 usage 也不计为零，因此它不是实际总用量或费用的硬上限保证。

复用现有派发策略：401/403/批准拒绝和两个 E1 拒绝即时锁存；连续 3 次传输失败、至少 20 次尝试后失败率 >10%、已知 tokens 达上限即停，保留既有失败后冷却；不修改 shared policy 或阈值。单次失败不重试，不给中断阶段更换请求身份或补用例；未知结果保留并跳过，未派发明确标记。协议/固定 fatal 错误沿现有 fail-closed 处理。

每次派发前耐久保存阶段意图；完成后追加结果，重启不重判已完成或中断未知阶段。恢复只读相同配置/来源的既有记录，不清停止账本、不覆盖旧报告；输出新鲜目录并按既有编号报告机制追加。任何来源、配置、预算关联不明，停止并保留失败。

## 工具准备与作者命令

新模式为 `scripts/soul-eval/run.py --judge-calibration`，固定 reply / V3 / rubric v1 / 串行；缓存必须恰有 40 个完成例，原回放集可以有更多例，仅选择缓存指定 cohort。完整成功上限 120 次新盲判、0 次生成，默认已知 tokens 上限 1,000,000。相同配置使用 `--resume`，只完成尚未派发的阶段；中断未知所在用例不补判，不清停止账本。

**已作废（D131），勿运行；以下为历史原文。**以下仅是给作者的命令模板。先由作者处理长时间计划 #6/#7、核对具体来源和预算，再在本人终端执行；当前 agent 不运行这些私有输入，也不调用真实端点。`SOUL_EVAL_API_KEY` 是环境变量名，不把 key 值写入命令、仓库或回执。输出目录必须全新；恢复时只追加 `--resume`，不得更换材料、seed 或预算来清除停止状态。

如果原批准评测材料使用了注册姓名/账号字典，在命令中追加 `--identifiers-json '<原字典路径>'` 并保留相同实际内容；路径相同不代表内容相同，路径不同但内容一致也不应改变恢复口径。

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'E:/Project/Soul'
python -B scripts/soul-eval/run.py --judge-calibration --track reply --sets '<原回放集目录>' --history '<作者指定的export.jsonl>' --c12-cache '<EXP-008严格40例缓存目录>' --out '<全新运行目录>' --variants V3 --concurrency 1 --rubric-version v1 --seed 20261027 --bridge-command '["E:/Project/Soul/target/debug/examples/soul_eval_bridge.exe"]' --key-env SOUL_EVAL_API_KEY --approved-egress
if ($LASTEXITCODE -ne 0) { throw "judge calibration exit $LASTEXITCODE" }
```

实验设计先登记于 `0e6cd97`，工程候选经规格及独立质量审查发现问题、修复并定向复核后收口；真实实验保持 planned。提交号及 M1-5 回执见长时间开发计划第 5、8 节：

- 规格审查先发现实际姓名/账号脱敏字典没有纳入恢复配置；原实现者用首判已耐久保存的 CLI 反例复现（同文件改内容仍错发余下 119 判），再按实际 `names/accounts` 内容及顺序私有绑定。同 reviewer 定向复核关闭该问题；改字典恢复 0 派发，异路径同内容正常完成余下 119 判，公开报告无字典或合成 key sentinel。RED/GREEN 分别在 `m1-5-r1-red-identifiers-01.log`、`m1-5-r1-green-identifiers-02.log`，后者 17 项通过，退出码由实现者回执记录。
- 独立质量审查再发现 fatal 错误用例已落盘、尾部 run_stop 未落盘的恢复窗口；五种 fatal 的 RED 均错误续 117 判。最终每个结果同时保存实际 Bridge 的 fatal/stop 锁存，恢复按白名单保留首次非空值；五种 fatal 和 403 恢复 0 调用，普通传输失败仍续 117。同 reviewer 定向关闭该 P1；定向 7 项 / 11.176 秒、模块 19 项 / 36.400 秒通过，退出码为实现者回执。证据 `m1-5-r2-red-durable-error-01.log`、`m1-5-r2-green-durable-error-02.log`、`m1-5-r2-green-module-03.log`；没有从所有 EvalError 推断 fatal。
- 最终 R2 候选主线程完整 discover 154 项 / 73.637 秒 / OK / exit 0，只将临时目录移至授权日志目录、未过滤测试。此前一轮 690.309 秒出现 1 个 MCP 子进程超时，另一次成功 smoke 在 104 请求后遇 `BRIDGE_TIMEOUT`；原失败保留、原因未定。相同 MCP 单例控制 0.393 秒通过，之后完整测试与 smoke 串行运行通过；没有修改超时或停止阈值。证据 `E:/Project/Soul-longrun-logs/m1-5-r2-full.log`、`m1-5-r1-mcp-timeout-control.log`，此前失败在 `m1-5-r1-python-tests.log` / `m1-5-r1-loopback-smoke.log`。
- 主线程最终 R2 候选实际执行完整 CLI + 生产 Rust bridge + 127.0.0.1 mock：117 个合成输入中只取缓存 40 例，成功 120 次裁判、0 生成，首判 20A/20B；恢复 0 新 HTTP、缓存和旧报告未改，未使用未来历史未复制。mock 固定选择 A，工具得到位置差 1、换位内容不一致率 1、同位置一致率 1，与预设 oracle 相符；这不是实际裁判偏差测量。
- mock 返回的每次 5 tokens 合计 600 仅验证账本接线，不能当真实用量估算依据。修复后 smoke 的原始脚本、报告和日志在 `E:/Project/Soul-longrun-logs/m1-5-r2-loopback-smoke*`；初始缺模式 RED、合成夹具浮点时间/索引错误和首轮候选通过记录均单独保留于 `m1-5-*`，不覆盖失败或转签旧候选。命令与评审摘要为 `m1-5-command-receipt.log`、`m1-5-independent-review.log`。

## 结论

真实位置偏差与重判一致性均未测量，不填零。真实运行与入库属于 M1-6；工程 mock 只证明读取、调度、账本、统计和输出边界，不完成本实验或 M1。
