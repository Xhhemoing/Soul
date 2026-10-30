# 数据集登记

合成数据集在仓库内；真实数据集只登记编号、位置与授权范围，数据本身不进仓库，每次使用需作者对该任务授权。

| 编号 | 名称 | 类型 | 位置 | 规模 | 授权与限制 |
| --- | --- | --- | --- | --- | --- |
| DS-001 | 合成 QQ 本机库 | 合成 | 待建（`fixtures/synthetic-qq/`） | — | 可直接使用 |
| DS-002 | 合成任务上下文 v1 / v2 | 合成 | [`fixtures/synthetic-task-context/`](../../fixtures/synthetic-task-context/README.md)、`fixtures/synthetic-task-context-v2/` | 各 96 case（24 family × 4 变体），input 与 gold 分离 | 可直接使用；评分器只在运行后读 gold |
| DS-003 | 作者 QQ 本机会话 | 真实 | 作者本机 QQNT 库（只读） | 按每次授权的会话与时间范围 | 每次需授权；不出网、不进仓库，运行记录不写正文与身份 |
| DS-004 | 合成多人对话 + 事实/承诺标注 | 合成 | 待建（`fixtures/synthetic-facts/`） | 目标 ≥ 40 段对话 | 可直接使用 |
| DS-005 | 作者真实待回消息 | 真实 | 作者本机，经 Soul 导入 | 每批约 20 条 | 每批需授权；反馈字段按[战略 §4.3](../../docs/plans/2026-10-23-long-term-strategy.md#43-s1-c-反馈记录的最小定义d-s6) |
| DS-006 | 未登记标识与歧义负例 | 合成 | `fixtures/synthetic-identifiers/`；输入与 gold 分离 | 52 条（36 正 / 16 负） | 仅本机规则比较；不接入真实预览，不作为完全匿名保证 |
| DS-007 | 作者指定的 QQ 单群文字导出切片（本次 M1） | 真实、限定来源 | `E:/SoulFeedback/qq-intake-20261023-225855/soul-import-v1.jsonl`；派生集在 `E:/SoulVoiceLab/20261030/reply-sets/` | 3,468行含header，3,467消息；593合格位置，候选dev/test504/89，采样240/60，涉及被回复方6/8人 | 作者D124及本会话只授权此导出，不扩展DS-003；允许现有redactor后到既定端点评测，模型仅GPT-6/GPT-6.1，单次≤3,000,000 tokens；正文只留本机运行目录，仓库仅统计/id/联系人哈希；不读同目录其他来源、不重新导出 |
| DS-008 | CPED 历史公开数据 pilot | 公开、仅历史汇总补录 | 原实验使用CPED；原本机数据/运行路径未记录；仓库仅保留EXP-006旧summary | 当时记录3名说话人×20例，每条件n=60 | 本轮未下载或重跑；原字段原值保留，执行SHA/CI/完整调用账本未知；历史gpt-5.6-sol仅作事实记录，当前禁用，不据旧分数推导QQ效果 |
