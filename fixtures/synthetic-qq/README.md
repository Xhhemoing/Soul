# DS-001 合成 QQ 本机库

**全部为合成数据。** 没有读取任何 QQ 客户端、账号、数据库或真实消息；UID、群号、QQ 号、时间和正文都是手写的虚构值。仓库不提交二进制库，测试时由 `make_fixture.py` 在临时目录生成普通（未加密）SQLite 文件。

| 文件 | 内容 |
| --- | --- |
| `make_fixture.py` | 生成 QQNT 形状的 `c2c_msg_table` / `group_msg_table`（列 40001/40003/40020/40021/40027/40030/40033/40050/40850/40800），40800 为合成 protobuf |
| `expected.jsonl` | `scripts/qq-readonly/export_jsonl.py --self-uin 10001 --exported-at 1761393600` 的期望输出（`soul-import-v1`） |
| `expected.summary.json` | 同次导出的计数摘要（无正文、名称、账号） |

覆盖：1:1 会话、群、本人与他人、中文与 emoji、换行/引号/反斜杠转义、引用回复、撤回（以灰条元素表示）、仅图片、NULL 正文、文本时间与 NULL 时间各一条、文字+图片混合。共 12 行源记录 → 7 条消息、2 个会话；排除 bad_time 2、null_body 1、gray_tip_or_recalled 1、media_only 1。

当前群聊支持有条件：v1 格式没有显式群聊字段，导入器只在同一会话有至少两名不同他人的消息时识别为群。转换器按最终可输出文字统计发言者，不满足此条件的整个群片段计入 `group_shape_unrepresentable` 并排除，避免被误导入为私聊；这不表示源群没有消息，也不代表通用群聊接入完成。媒体、坏时间和归属未知行不能凑发言人数。摘要只记录固定计数，外部历史完整性仍未知。

缺失/非法本人判别字段按 `missing_sender` 排除；未知结构中保留的直接文字会计入 `dropped_unknown_fields`。两个输出文件通过不覆盖目标的硬链接发布，第二步失败时只回滚属于本次的文件；这是普通错误恢复，不保证进程被强制终止时两文件同时出现。

重新生成：

```pwsh
$ErrorActionPreference = 'Stop'
python -I fixtures/synthetic-qq/make_fixture.py "$env:TEMP/ds001.db"
if ($LASTEXITCODE -ne 0) { throw 'fixture build failed' }
```

验证入口：`scripts/qq-readonly/test_export_jsonl.py`（转换逐字节一致、重复导出一致、拒绝覆盖）与 `crates/soul-import/tests/synthetic_qq_jsonl.rs`（真实 `soul-import-v1` 解析与自然键去重）。
