# DS-006：单目标合成标识发现比较

此目录是 EXP-005 / 重整计划 §19 P2d 的人工编写合成材料，不含真实聊天、账号或联系人。姓名、昵称、机构、街道与联系方式均为构造的测试字符串；邮箱使用保留的 `.invalid` 域。52 条中有 36 条正例、16 条负例，每条正例只有一个需要完整替换的目标。

- `inputs.json` 仅包含合成编号、正文，以及所有方法共享的预登记词典。算法只读 `Inputs` / `Input`，没有类别、变体或正确输出。
- `gold.json` 独立保存编号、固定类别/变体和手写的 `expected_output`。`null` 表示负例。程序先完成三种方法的全部输出，再读取 gold 交给评分器。
- 比较程序是 `crates/soul-policy/examples/identifier_discovery_compare.rs`。它只编译内嵌上述两份文件，唯一参数为 `--output`，没有外部输入、真实数据或端点模式。

三种方法在比较前写定：

1. `existing`：原样调用生产 `Redactor::scrub_identifiers`，包括既有词典及账号形状扫描。
2. `normalized`：NFKC、删除 U+200B/U+200D/U+2060/U+FEFF，保留换行边界，连续横向空白折为一个 ASCII 空格；仅当横向空白两侧紧邻汉字时移除该空白，再复用同一扫描。预登记词典应用相同归一化。不声称这种文字变换适合生产语义。
3. `contextual`：在上述归一化基础上，识别字面线索 `姓名:`、`联系人:`、`昵称:`、`机构:`、`单位:`、`地址:`；取冒号后至逗号、句号、分号、感叹号、问号或换行前的内容，trim 后 2–40 字且包含字母/汉字即作为候选标签，加入当条临时词典，再调用原扫描。没有实体模型、语义判别或针对负例的例外表；`单位：毫升` 等歧义可产生误报，未带线索的未知目标可以漏检。所有候选仅在本进程内存在。

正例严格比较 `normalize(actual) == normalize(expected_output)`，同时要求正确输出与归一化输入不同。只规范化、只遮住部分目标、删除整句或额外遮住其他内容都不算成功。负例以归一化前后是否出现额外改写计 `false_positive_cases`，归一化本身不算误报。既有词典在普通词语中误中、数字形状误中日期，以及上下文线索误中格式/计量说明均保留。报告是这一有分母的单目标合成任务结果，不能标成通用 precision/recall 或匿名化保证。

报告只序列化 EXP/DS 编号、固定类别/变体/方法键、合成 case 编号、计数和固定缺测项，不含正文、词典、候选、姓名或账号。JSON 顶层提供卡片定义的 8 个 flat metrics，另有按方法、类别和变体分层的分母/计数，以及各合成编号的固定枚举结果。`unmeasured` 明示真实召回、真实误报、作者处理时间和回复质量缺测。

从仓库根目录复现实验（父目录需已存在；路径仅为示例，首次创建后再用同一路径会拒绝覆写）：

```powershell
$ErrorActionPreference = 'Stop'
cargo run --locked -p soul-policy --example identifier_discovery_compare -- --output 'C:\Users\86080\AppData\Local\Temp\soul-exp005-identifier-discovery.json'
if ($LASTEXITCODE -ne 0) { throw 'EXP-005 failed' }
```

评分器及输出边界测试：

```powershell
$ErrorActionPreference = 'Stop'
cargo test --locked -p soul-policy --example identifier_discovery_compare
if ($LASTEXITCODE -ne 0) { throw 'EXP-005 tests failed' }
```

原始 JSON 留在仓库外。不得根据这次分数调整词表后伪称仍是同一次比较；若评分器/运行缺陷需修复，先记录失败，再重跑原命令。
