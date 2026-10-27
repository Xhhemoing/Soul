# 数据集登记

合成数据集在仓库内；真实数据集只登记编号、位置与授权范围，数据本身不进仓库，每次使用需作者对该任务授权。

| 编号 | 名称 | 类型 | 位置 | 规模 | 授权与限制 |
| --- | --- | --- | --- | --- | --- |
| DS-001 | 合成 QQ 本机库 | 合成 | 待建（`fixtures/synthetic-qq/`） | — | 可直接使用 |
| DS-002 | 合成任务上下文 v1 / v2 | 合成 | [`fixtures/synthetic-task-context/`](../../fixtures/synthetic-task-context/README.md)、`fixtures/synthetic-task-context-v2/` | 各 96 case（24 family × 4 变体），input 与 gold 分离 | 可直接使用；评分器只在运行后读 gold |
| DS-003 | 作者 QQ 本机会话 | 真实 | 作者本机 QQNT 库（只读） | 按每次授权的会话与时间范围 | 每次需授权；默认不出网、不进仓库，运行记录不写正文与身份。EXP-007 按 D124 的本次明确授权，可本机导出既有指定群七天窗口，并经现有脱敏后到既定端点生成/裁判；正文仅仓库外本机运行目录 |
| DS-004 | 合成多人对话 + 事实/承诺标注 | 合成 | 待建（`fixtures/synthetic-facts/`） | 目标 ≥ 40 段对话 | 可直接使用 |
| DS-005 | 作者真实待回消息 | 真实 | 作者本机，经 Soul 导入 | 每批约 20 条 | 每批需授权；反馈字段按[战略 §4.3](../../docs/plans/2026-10-23-long-term-strategy.md#43-s1-c-反馈记录的最小定义d-s6) |
| DS-006 | 未登记标识与歧义负例 | 合成 | `fixtures/synthetic-identifiers/`；输入与 gold 分离 | 52 条（36 正 / 16 负） | 仅本机规则比较；不接入真实预览，不作为完全匿名保证 |
