---
id: EXP-010
title: 导出缺口与回复目标错配能否解释立场失败
stage: connector
status: planned
dataset: DS-009, DS-003
metrics: target_to_reference_seconds, c12_other_speakers, target_turn_span_seconds, reference_turn_span_seconds, c12_excluded_rows, target_reference_excluded_rows, position_target, c12_other, earlier_export, excluded_row, unresolved, no_quote
decision: 待定
created: 2026-10-28
---

# EXP-010 本机只计数的回放缺口诊断

## 问题与假设

检验“立场失败主要来自导出缺口和回复目标错配，而不是窗口长度”。参考指本人真实回复，位置目标指回放按位置选择的上一条对方消息。当前仅准备工具和 DS-009 合成验证，不读取 DS-003 或产生新的回复质量数据；是否与真实逐例立场交叉，留待作者明确授权与本人终端执行。

## 设计与输入边界

- 2a：作者显式提供原私有回放集与同一次导出 JSONL，只使用 id、时间、发送者及轮次成员关系，统计目标到参考秒数、C12 其他发言者数、目标轮与参考轮合并跨度，不重读 QQ。
- 2b：显式提供同一次回放/导出、可只读打开的源库、群与本人标识、原导出窗口起止秒数和原选择器的带 SQLite 类型分区值。复用仓内 `_select_rows`、`map_record` 和严格引用元数据绑定，统计 C12 内及目标到参考间删除行、固定原因、引用目标分类；不以当前时间或其他同群分区扩大读取与计数范围。缺少原分区记录时先停止，不能从全群计数猜原分母。
- 只读可读 SQLite 源是首个合成验证入口；实际加密 QQ 源的读取能力尚未验证，不取钥、不注入、不调试、不自动载入私有运行配置。仓内模块顶层如会载入仓外工具，只装载所需纯函数及常量，不能执行该顶层副作用。
- 全部输出限 case_id、联系人序号（导出内的 `c_a` 等；2026-11-10 前是会话编号的哈希，按长计划 #16 改掉）、计数与固定分类，必须写到仓库外且不覆盖已有文件。错误不回显正文、账号、源标识或凭据；不新增导出字段，不改默认导出，不出网。

## 指标、分母与对照

按 case_id 保留逐例统计与缺测，不以缺测填零。引用分类为位置目标、C12 内其他消息、更早导出消息、被删行、无法解析；无引用单独计数。删除原因沿用导出映射的固定类别。时间间隔/合并跨度单位为秒。

DS-009 手写期望与临时生成源库对照：包括 47416 引用字段、40850 宿主列、引用被删行、仅引用、仅表情、文字加表情、多 peer 非紧邻回复、目标与参考之间夹删除行。先特征化当前“被删行不可见、目标按位置”的行为，再让新测试先红后绿；每例输出与手算期望一致才可交给作者运行。

## 停止条件与决定

输入关联、窗口、源身份或引用绑定不明确则拒绝，不猜填；输出路径在仓内、已存在或源不可只读打开则停止。任何真实数据需求交作者决定。本轮不进行真实诊断、真实模型调用或显著性/因果归因；合成结果仅证明工具计数与输出边界。

独立只读评审必须覆盖读取范围、严格绑定、输出白名单和反例；未通过时不提供“已可验收”的结论。真实诊断仍为 planned，待作者在本人终端填入原窗口和明确来源后运行，不能将工具测试标为真实实验完成。

## 工具验证回执（2026-10-28，真实实验仍 planned）

任务 2 工具提交为 `d0d575379bde3d4ad7d2db8b8b52c5d43cff915b`，只新增 8 个诊断/测试/DS-009 文件。`soul_reviewer`（reviewer-diagnostic，gpt-6.1-sol/high）独立核对实际源码、必要上游、反例与说明，最终无剩余可定位缺陷；运行证据由主线程负责，评审者没有读取仓外日志或代签平台验收。

独立评审指出问题后，由实现者修复了：引用候选必须早于参考轮首条，命中原导出时核对时间/发送者/scope；显式原 typed 分区限制统计及实际读取；SQLite 类型亲和性和引用身份点查不得先读取其他分区或原窗口外正文再拒绝。最终正文 SQL 在执行前同时限定群、类型分区及原窗口；全时段 seq 唯一性只查消息 id 元数据。源边界反例实测返回正文与解码均为 0。

主例手算与完整期望一致：时间差 20 秒、C12 其他发言者 1 人、目标/参考各 2 行且各跨度 10 秒；C12 过滤 1 条 NULL，目标至参考之间过滤 2 条（media_only=1、non_text_other=1）。多 peer 非紧邻例的引用目标为更早导出消息，位置目标不随引用改变。完整逐例计数与分类见 [DS-009 期望](../../../fixtures/synthetic-qq-v2/expected.source.json)与[手算说明](../../../fixtures/synthetic-qq-v2/cases.md)。

| 主线程串行集成命令/入口 | 退出码与范围 | 本轮日志（`E:/Project/Soul-eval-review-20261028/`） |
| --- | --- | --- |
| `python -B -m unittest discover -s scripts/qq-readonly -p test_replay_gap_diagnostic.py -v` | 0；23 tests，包含逐变体子例；当前最终候选 | `stage2-diagnostic-tests.log` |
| `python -B -m unittest discover -s scripts/soul-eval -p 'test_*.py'` | 0；112 tests，复用阶段 0 构建的桥 | `stage2-python-tests.log` |
| `python -B -m unittest discover -s scripts/qq-readonly -p test_export_jsonl.py` | 0；14 tests，原 DS-001 转换回归 | `stage2-qq-export-tests.log` |
| `pwsh -NoProfile -File scripts/qq-readonly/Test-ReadOnlyQQKey.ps1 'E:/Project/Soul-eval-review-20261028/qq-key-synthetic'` | 0；17 项既有合成认证/窗口边界检查，不计入新诊断样本 | `stage2-qq-key-tests.log` |
| `node research/tools/registry.mjs --check` | 0；14 个实验 | `stage2-registry-check.log` |
| `node --test research/tools/registry.test.mjs` | 0；7 tests | `stage2-registry-tests.log` |
| `python -B research/analyses/2026-10-27-reply-eval-evidence-review.py` | 0；仅仓内证据复算 | `stage2-evidence-recompute.log` |
| `git diff --check`；任务 2 `git diff --cached --check` | 均 0，暂存仅任务 2 的 8 个文件 | 主线程执行回执 |
| 临时 DS-009 fixture → 独立 Python 子进程运行 `replay_gap_diagnostic.py replay` 与 `source`（显式原 group、integer:2、T0 至 T0+80，其他参数见说明） | 两个 CLI 均 0，完整输出与入库期望相同；临时库、export/replay/count 文件已随 TemporaryDirectory 关闭移除 | `stage2-standalone-cli.log` |

失败证据没有被覆盖：初次空入口 7 tests/13 failures（`ds009-red.log`，exit 1）；首轮实现连接未关闭导致 WinError32（`ds009-green-first.log`，exit 1，改为显式关闭）；引用时间与源身份漂移反例（`ds009-review-red.log`，exit 1，修后 15 项）；其他分区误计反例 2!=1（`ds009-partition-counterexample-red.log`，exit 1）；类型亲和性导致其他分区正文先返回反例（`ds009-payload-boundary-red.log`，exit 1，修后 22 项）；窗口前正文点查反例 [11]!=[]（`ds009-window-payload-red.log`，exit 1，修后 23 项）。对应修后日志保留为 `ds009-review-green.log`、`ds009-partition-green.log`、`ds009-payload-boundary-green.log`、`ds009-window-payload-green.log`；主线程最后独立复跑仍为 23 项全过。旧 20/22 项通过不替代最终候选验收。

README 中 `test_snapshot_source.py` 与 `test_control.mjs` 未执行：静态核对发现其顶层会加载 `E:/SoulFeedback/tools/s1-replay-intake` 私有工具链，不能在本轮不读取私有运行目录的边界下冒称无此依赖。`test_cipher_pipeline.py` 按作者指示跳过，需要私有运行时。本轮没有为消除缺检而导入私有链、读取真实数据或修改现有入口。

作者两条命令及输入限制见[诊断说明](../../../scripts/qq-readonly/replay_gap_diagnostic.md)。2a 只读显式 replay/export 的元数据；2b 还要求原起止秒数与原 typed 分区。CLI 只支持已有可读 SQLite，不能直接打开真实加密 QQ 库；已提供接受调用者既有 `query_only` 连接的纯函数，但 SQLCipher/VFS/实际 QQ 接线均未验证，没有新增取钥或配置发现路径。真实计数、立场交叉及假设检验均未进行。
