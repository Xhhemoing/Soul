# S1 合成回放反馈适配

本目录只消费 `s1_replay` 合成 mock example 的执行元数据；不调用模型、不读产品库、不生成评分，也不改已有 `scripts/s1-feedback/*`。输入明确要求 `synthetic_only:true`、`mode:"synthetic_mock"`，当前唯一模型标签为 `mock`。

## 独立的固定合成端点对照

`crates/soulcore/examples/s1_c1_c2_probe.rs` 是另外的显式选择入口。它经生产 Session 导入固定八组一对一合成前缀，对同一目标分别执行 C1（单条、默认 AnswerOnly）和 C2（之前三条加目标、预设意图），每模型16项。两条件都用默认空档案，同时改变上下文与意图，不能称为纯上下文消融。旧 `Case.reference` 只留作历史参考，部分暂缓参考含未授权后续动作，不能作为语义正确答案；reference/future 均不进入该入口的生成材料。

构建用 `cargo build --locked -p soulcore --example s1_c1_c2_probe -j 2`；运行必须显式传 `--run-synthetic-endpoint`。`SOUL_SYNTHETIC_PROBE_ENDPOINT` 由运行者提供，必须解析为已授权的 HTTPS host `api.xhh.cloudns.be`、443端口；路径按生产配置归一化。`SOUL_SYNTHETIC_PROBE_MODEL` 仅接受 `gpt-6.1-sol` 或 `gpt-6-luna`。密钥只从 stdin 读取，不写入命令行、源码或记录；临时 Session 沿用生产 DPAPI 密文设置，每项结束清端点并删除临时目录，失败如实记录。它不接受调用者材料文件、target 或其他端点。

输出是供本机独立评阅的合成 JSONL，含实际准备材料与回复、完整16项计划、started、真实 endpoint/template 来源、失败、unknown、not_started 和清理结果；费用/用量未知。它的事件格式与下文 mock adapter 不同，不能直接送入 `feedback-adapter.mjs`。出现 unknown、凭据回显、清理失败或预算到期时停止后续项；保留原记录，不自动重试掩盖失败。正常一次 Session approval/generate 不代表同源重定向时只有一个物理 HTTP 跳。

该入口的定向合成检查为 `cargo test --locked -p soulcore --example s1_c1_c2_probe -j 2`，Windows 覆盖实际 DPAPI／Authorization／清理路径。运行回执和预设语义标准见 [R4 当前实施记录](../../docs/plans/2026-10-24-s1-reply-development.md#2026-10-25独立事实反例与c1c2合成对照准备)。工具测试通过不代表模型质量、作者效用或平台正式验收通过。

## 使用

CLI 只收 stdin，不接受文件路径或其他参数，上限 8 MiB。仅将获准的合成元数据传入；错误只输出固定 `INVALID_INPUT` 到 stderr，不回显非法字段、正文或路径。

在仓库根目录执行以下完整入口，每次建立新的仓库外结果目录，不覆盖旧记录。默认8个固定合成case、每case三个条件，共24个计划项：C0为本地语气模板，C1为单条原文加默认意图，C2为连续片段加显式意图；C1/C2同时改变上下文与意图。mock只验证接线和统计，不用于判断模型质量。

```pwsh
$ErrorActionPreference = 'Stop'
$runDirectory = Join-Path 'E:/SoulSyntheticLab' ('s1-replay-' + [DateTimeOffset]::Now.ToString('yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Path $runDirectory | Out-Null
cargo run --locked -p soulcore --example s1_replay -j 2 2> "$runDirectory/runner.log" | Set-Content -LiteralPath "$runDirectory/events.jsonl" -Encoding UTF8
$runExit = $LASTEXITCODE
Add-Content -LiteralPath "$runDirectory/runner.log" -Encoding UTF8 -Value "EXIT_CODE=$runExit"
if ($runExit -ne 0) { throw 'Replay stopped; preserve the log and partial events' }
Get-Content -LiteralPath "$runDirectory/events.jsonl" -Encoding UTF8 -Raw | node scripts/s1-replay/feedback-adapter.mjs 2> "$runDirectory/adapter.log" | Set-Content -LiteralPath "$runDirectory/summary.json" -Encoding UTF8
$adapterExit = $LASTEXITCODE
Add-Content -LiteralPath "$runDirectory/adapter.log" -Encoding UTF8 -Value "EXIT_CODE=$adapterExit"
if ($adapterExit -ne 0) { throw 'Replay metadata adaptation failed; preserve the input and log' }
Write-Output $runDirectory
```

运行中断时，保留原始日志；完整JSONL行可另送adapter得到未结束快照，最后一行若未写完整则解析会拒绝，不能删行后冒充原运行完整结束。开发时按仓库约定串行安排构建。本目录定向测试：

```pwsh
$ErrorActionPreference = 'Stop'
node --test scripts/s1-replay/feedback-adapter.test.mjs
if ($LASTEXITCODE -ne 0) { throw 'Replay adapter tests failed' }
```

## 执行记录与完整分母

事件为普通 JSONL，所有行含 `type/run_id/at_ms`，时间为 Unix 毫秒，保留原事件时间。必须先有一个 manifest；按事件顺序时间不得倒退。主键是当前 run 内的 `(case_id, condition, model)`。

- manifest 的 cases 不重复；每 case 必须登记 C0/model=null，以及每个模型的 C1/C2。缺少计划、重复 slot、计划外事件均拒绝。
- started 最多一次；result 必须已有 started，且最多一次，不能用重复终态覆盖失败。
- finished 只说明事件流结束。没有 finished 时 `stream_finished=false`；started 缺 result 和明确 unknown 都计执行 unknown；planned 缺 started 保留为 not_started。
- `funnel.started = known_terminal + unknown`，`planned = started + not_started`。未知和从未开始项不伪投影成 S1 none/not_generated。
- 正常 endpoint、C0 本机模板、T3 降级模板分别计数；生成数包含降级模板，但降级不算 endpoint 输出。
- `mapped_started` 仅指 known terminal 的合法 S1 投影，`unmapped_started` 是执行 unknown。S1 的 total.started 是投影子集，不能代替外层完整 started。

`pair_coverage` 明确比较同 case/model 的 C1 与 C2，分别列 both_started、both_terminal_known、both_endpoint_generated、both_sufficiently_assessed。missing_conditions 是缺少 known terminal 的一侧；已知拒绝属于已结束流程，但不会被计为两边 endpoint 生成。

## S1 投影与人工反馈

按 condition/model 单独调用既有 `makeTask/validateRecord/summarize`，不复刻其统计。投影使用 started.at_ms 作为 task 时间，用 manifest 与当前最后事件时间闭合一次内存中的汇总批次；这个投影批次闭合不代表 Rust 事件流已 finished。

默认生成项是 `outcome:no_feedback`、内容未评（模板为 not_applicable）、严重错误未评、edit_ratio/task_seconds=null。固定的执行拒绝或放弃可映射已知 not_generated/abandoned；unknown 和 not_started 不映射。`recording_seconds` 也保持 null。

纯函数 `adaptReplay(events, syntheticFeedback = [])` 可显式接收测试预设的合成人工元数据。每行必须含与 manifest 完全相同的 `run_id`，及 `case_id/condition/model`；只能覆盖已知生成项，不能跨 run 复用同 slot。该 envelope 的 run_id 不进入严格 S1 TaskRecord。

人工字段白名单仅为 outcome、content_acceptable、severe_error、edit_ratio、task_seconds、correction_status、correction_opportunity、failure_layer、failure_type、severity。来源、模式、执行结果、自动指标、正文或自由备注禁止覆盖；缺字段保持原未评/空值，不补通过。CLI 没有评分文件选项或评分界面。

原 `s1_feedback.*.acceptability` 仍是“已生成、有反馈且已评子集”的原分母，输出另带 `s1_acceptability_definition`。它不是全部 started/generated 的内容可用率。

新增内容可用性只对 C1/C2 的 endpoint 输出定义：

- 充分已评：人工 outcome 属于 accepted/light_edit/heavy_edit/rejected，内容 yes/no，严重错误已评，实测 edit_ratio 非 null。
- known_usable：accepted/light_edit、内容 yes、severe_error=none，且 edit_ratio ≤0.3。
- whole_started_usable 分母为该条件全部 started；whole_generated_usable 分母为全部实际生成，含降级模板。
- 任一执行 unknown 或未充分评价的 endpoint 存在时，两种整体 rate 均为 null；无反馈的降级模板也使整体率保持 null。已填写反馈档的降级模板仍不是 endpoint 内容成功，不强迫其不适用的内容评价变成 yes/no。
- unassessed_endpoint、unassessed_generated、known_usable 和逐字段覆盖均单列。C0 内容可用率及 known_usable 为 null/N/A，只保留 S1 模板接受率与人工字段覆盖。

## 时间、成本与自动参考指标

`generation_elapsed_ms` 是整个单项 attempt 的耗时，包含临时目录、Session 打开、合成导入、voice、端点配置、prepare/generate；不是纯模型延迟，绝不填入代表人工任务完成的 task_seconds。只汇总实测数；缺测计数单列，有缺测时 whole_sum_ms 为 null。Unix 事件间隔与独立计时核对容许 1ms 取整差。

成本有 known/unknown/not_applicable 状态，known 才能带非负有限值，其他必须 null。C0 不适用，C1/C2 默认未知；有任一 started 成本未知，总成本保持 null，known_usd_sum 只是已知小计，不把它冒充总额。没有观测也不填 0。

`reference_metrics` 只转存 Rust 已计算的自动量，使用 reference_* 名称；不填人工 edit_ratio、内容接受性、严重错误或任务时间：

- output_chars/reference_chars 按 Unicode scalar 计数；字数比空参考保留 null/empty_reference。
- sentence_count_delta 是输出句段数减参考句段数，允许负数；按 `。！？!?；;` 和换行切分，连续分隔忽略空段，非空尾段计一段。
- tone Jaccard 使用固定语气词出现集合：嗯、哦、啊、呀、呢、吧、嘛、哈、啦、哎、唉、诶、呗、喔；空并集为 null/empty_union。
- emoji_frequency_delta 是两侧限定 emoji 标量频率差的绝对值；固定集合为 `😀😃😄😁😆😅😂🙂🙃😉😊😍😘😎🤔😢😭😡👍👎🙏🎉❤🤝💪✅❌`，不声称完整 emoji/VS/ZWJ 或字素簇识别；任一侧为空保留 null/empty_output_or_reference。
- reference_normalized_edit_distance 是相对隐藏参考的归一化 Levenshtein 距离，绝不是人工编辑比例；空双方为 null/empty_denominator，单侧超过 20000 scalar 为 input_limit，长度乘积超过 25000000 为 work_limit，不截断。
- has_pending_marker 只是固定待补标记检测，不代表人工判错或判可用。

合成测试预设的 ratings 和 cost 数值只验证算术与拒绝路径，不是人工效用或真实账单证据。隐藏参考、候选正文和真实反馈都不在本 CLI 输入或输出格式中。
