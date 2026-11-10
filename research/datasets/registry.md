# 数据集登记

合成数据集在仓库内；真实与公开数据集只登记编号、位置与授权或许可范围，数据本身不进仓库。真实数据每次使用需作者对该任务授权。

| 编号 | 名称 | 类型 | 位置 | 规模 | 授权与限制 |
| --- | --- | --- | --- | --- | --- |
| DS-001 | 合成 QQ 本机库 | 合成 | [`fixtures/synthetic-qq/`](../../fixtures/synthetic-qq/README.md)（库由 `make_fixture.py` 临时生成，不入库；期望输出 `expected.jsonl`） | 12 行源记录 → 7 条消息、2 个会话 | 可直接使用 |
| DS-002 | 合成任务上下文 v1 / v2 | 合成 | [`fixtures/synthetic-task-context/`](../../fixtures/synthetic-task-context/README.md)、[`fixtures/synthetic-task-context-v2/`](../../fixtures/synthetic-task-context-v2/README.md) | v1：96 case（24 family × 4 变体）；v2：72 case（12 family）；input 与 gold 分离 | 可直接使用；评分器只在运行后读 gold |
| DS-003 | 作者 QQ 本机会话 | 真实 | 作者本机 QQNT 库（只读） | 按每次授权的会话与时间范围。EXP-007/008/009 共用的 D124 快照：1 个群、7 天，6,861 条结构行、4,527 条导出文字、117 个回放点（见 EXP-007 卡片） | 每次需授权；默认不出网、不进仓库，运行记录不写正文与身份。EXP-007 按 D124 的本次明确授权，可本机导出既有指定群七天窗口，并经现有脱敏后到既定端点生成/裁判；正文仅仓库外本机运行目录 |
| DS-004 | 合成多人对话 + 事实/承诺标注 | 合成 | 待建（`fixtures/synthetic-facts/`） | 目标 ≥ 40 段对话 | 可直接使用 |
| DS-005 | 作者真实待回消息 | 真实 | 作者本机，经 Soul 导入 | 每批约 20 条 | 每批需授权；反馈字段按[战略 §4.3](../../docs/plans/2026-10-23-long-term-strategy.md#43-s1-c-反馈记录的最小定义d-s6)。D124 已取消 B 组逐条评分的前置要求，此数据集之后是否使用未定 |
| DS-006 | 未登记标识与歧义负例 | 合成 | `fixtures/synthetic-identifiers/`；输入与 gold 分离 | 52 条（36 正 / 16 负） | 仅本机规则比较；不接入真实预览，不作为完全匿名保证 |
| DS-007 | CPED 公开中文多说话人剧本对话 | 公开 | 外部仓库 `scutcyr/CPED`，运行时下载，不入库 | EXP-006 抽 3 名说话人 × 20 例（seed 7）；全集规模未核实 | 许可未核实。EXP-006 已把抽样对话原文（上下文、风格样本、检索例子和真实回复）直接发到端点，不经 soul-egress；重跑或其他外发需要作者对该任务授权（AGENTS、D123）。2026-10-30 起历史 gpt-5.6-sol 仅作事实记录，当前禁用；不据旧分数推导 QQ 效果 |
| DS-008 | 检索对照合成任务 | 合成 | `crates/soulcore/tests/research/retrieval_controls_probe/fixtures.rs`（Rust 内生成） | 6 任务 × 3 候选条件 = 18 case；必要事实每个条件 13 条，三个条件累计 39 条 | 可直接使用；HIST-001、HIST-002 使用（`evidence_stopping_probe`、`context_selection_probe` 经 `#[path]` 复用同一 fixtures） |
| DS-009 | 导出缺口与引用目标合成 QQ 库 | 合成 | `fixtures/synthetic-qq-v2/`（临时生成普通 SQLite，不入库；逐例期望 JSON 入库） | 覆盖引用绑定、删除行、表情、多发言者及按位置选目标；精确规模以生成器与期望为准 | 可直接用于本机工具测试；全部身份与文字虚构，不读取 QQ 或私有运行配置，不用于回复质量结论 |
| DS-010 | 作者指定的 QQ 单群文字导出切片（本次 M1） | 真实、限定来源 | `E:/SoulFeedback/qq-intake-20261023-225855/soul-import-v1.jsonl`；派生集在 `E:/SoulVoiceLab/20261030/reply-sets/` | 3,468行含header，3,467消息；593合格位置，候选dev/test504/89，采样240/60，涉及被回复方6/8人 | 作者D124及本会话只授权此导出，不扩展DS-003；允许现有redactor后到既定端点评测，模型仅GPT-6/GPT-6.1，单次≤3,000,000 tokens；正文只留本机运行目录，仓库仅统计/id/联系人序号（2026-11-10 起不含 uid 哈希，长计划 #16）；不读同目录其他来源、不重新导出 |
