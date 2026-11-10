# 本机回放缺口诊断（EXP-010 / DS-009）

这两个入口只输出每例 `case_id`、联系人序号（导出内的 `c_a` 等，不是会话编号的哈希）和计数或固定类别。输入必须逐项给出，输出必须是仓库外已有本地目录中的新文件。没有网络、QQ进程操作、配置发现、取钥或正文日志。

`replay` 读取作者指定的既有 replay/export JSONL。它只使用消息 id、会话、时间、发送者及 scope 元数据，按原导出时间/会话/id 排序重建现有 `m_*` / `c_*` 映射；正文、参考答案和上下文文字不参与统计。位置目标是已有 context 的末轮。原导出已排除的行不可见，2a 无法推断其数量或原因。

`source` 额外读取作者明确指定的一个已有可读 SQLite 文件，以 URI `mode=ro`、`query_only` 和单一读事务运行。`--start/--end` 为原始导出窗口的 Unix 秒，闭区间固定，不使用当前时间，也不自动滚动七天。必填可重复的 `--partition integer:2` / `--partition text:2` 指定原始选择器的 SQLite 类型和值，1–32项；作者须从原导出记录确认，不能猜测全群或某个分区。重复、未知类型或范围错误会被拒绝。仅支持 group 表的已知列。当前 CLI 使用标准库 sqlite3，**不支持直接打开实际加密 QQ 源**；不可读源固定报 `SOURCE_NOT_READABLE`，不尝试取钥、解密、复制或回退。作者需要先提供已获准使用、可由该运行时直接只读查询的既有源。没有新增 SQLCipher 驱动或钥匙入口，合成通过不能证明实际加密源已可用。

2b 复用 `online_source._select_rows/_identity` 原函数和 `quote_probe.inspect_blob` 原解析函数；这些模块普通顶层导入会读取仓外适配器，因此新脚本只以严格 AST 白名单加载指定仓内函数与字面常量。它不执行原模块顶层 import 或赋值调用，也不导入 `snapshot_source`。受限 metadata 适配只提供表列名查询；实际解码仍来自仓内纯模块。

`ScopedSelector` 是该原函数的局部只读 `execute` 适配。它只接受现有固定正文投影、窗口或身份查询、表列PRAGMA，以及既有同typed分区seq元数据查询；拒绝未知SQL形状或不同群参数，固定报 `SOURCE_QUERY_REFUSED`。所有正文查询在执行前都追加参数化 `typeof([40027])`、值条件和原start/end，身份点查同样受原群、原typed partition及原窗口约束。SQLite列亲和性不能使异类型正文先返回再被过滤。全TEXT分区而作者仅选integer:2的合成反例返回正文0行、解码0行，随后因原case不存在而报 `SOURCE_CASE_CHANGED`；返回行的类型检查仍保留为额外防御。全时段seq唯一性查询只选择元数据，允许跨窗口检查歧义；窗口外引用候选的正文点查返回0行、解码0行，分类为unresolved。

已有获准源链也可显式调用 `diagnose_connection(db, export_path, replay_path, *, group, self_uin, start, end, partitions)`；例如 `partitions=(2,)` 或 `partitions=(2, '2')`，值的Python类型就是原SQLite类型，不能省略。连接由作者的既有运行时建立并设置 `PRAGMA query_only=ON`；函数不打开库、不获取密钥、不关闭调用者连接。已有事务保留，没有事务时只建立并回滚一份读事务。该入口对普通 SQLite 合成库实测；SQLCipher、现有加密 VFS 及实际 QQ 接线未运行，不能据此宣称支持已验证。

引用绑定需同时满足：宿主 `40850` 为正整数 seq；同 group、同 SQLite 类型 partition 的 seq 在全库唯一；候选早于宿主；`47416` 匹配候选 **40006**（不是本地主键40001），`47402` 匹配 seq，`47404` 匹配时间，`40020` 匹配 sender UID；可选 peer/author 不冲突。未知引用字段、多个引用元素、重复字段、缺失或冲突都归 `unresolved`。这是元数据绑定，不恢复正文、不证明作者真实意图。

分类是 `position_target`（位置目标合并轮任一成员）、`c12_other`（context中其他轮）、`earlier_export`（不在context但确在既有导出且早于参考首条）、`excluded_row`（不在导出且当前 `map_record` 排除）、`unresolved`。所有导出候选都先比对原export的时间、sender和scope，漂移时归unresolved；参考轮第二条引用首条之后的新消息也归unresolved。`no_quote` 另计无引用宿主；分母为该例参考轮的原始消息数。case_id只接受现有回放形态 `reply-` 加1–10位正整数，避免任意长输入成为输出标识。

统计语义：目标→参考秒数取目标轮末条至参考轮首条；合并跨度取各轮末条减首条。其他发言者人数排除目标发言者与 owner。C12排除行是在已有context首条至目标末条闭区间内被 `map_record` 排除的行；目标参考间排除行取两轮之间开区间。`excluded` 指导出过滤，不能解释成源数据库物理删除。context/reference锚点缺失或元数据变化会停止，不能填零；被引非context候选缺失、窗口外或元数据漂移仅归unresolved。

作者在本人终端填写路径后运行（完全本地，0外发）：

```powershell
$ErrorActionPreference = 'Stop'
python -B E:/Project/Soul/scripts/qq-readonly/replay_gap_diagnostic.py replay --replay '<既有私有replay.jsonl>' --export '<生成该replay的原export.jsonl>' --out '<仓外已有本地目录>/replay-counts.jsonl'
if ($LASTEXITCODE -ne 0) { throw '2a diagnostic failed' }
```

```powershell
$ErrorActionPreference = 'Stop'
python -B E:/Project/Soul/scripts/qq-readonly/replay_gap_diagnostic.py source --replay '<既有私有replay.jsonl>' --export '<生成该replay的原export.jsonl>' --db '<作者明确指定的已有可读SQLite文件>' --group '<原群号>' --self-uin '<本人UIN>' --start '<原窗口起点Unix秒>' --end '<原窗口终点Unix秒>' --partition '<原选择器类型和值，例如integer:2；多项则重复--partition>' --out '<仓外已有本地目录>/source-counts.jsonl'
if ($LASTEXITCODE -ne 0) { throw '2b diagnostic failed' }
```

合成测试只创建临时数据库与私有 JSONL：

```powershell
$ErrorActionPreference = 'Stop'
python -B -m unittest discover -s scripts/qq-readonly -p test_replay_gap_diagnostic.py -v
if ($LASTEXITCODE -ne 0) { throw 'DS-009 regression failed' }
```
