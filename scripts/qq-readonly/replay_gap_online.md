# EXP-010 作者端计数入口（M1-4）

此入口供作者在本人终端运行。会话只开发并验证合成库与 fake reader，不运行私有链。作者待办 #5 的交接目录为 `E:/Project/Soul-longrun-logs/m1-7-input/`，其中只放此入口生成的计数 JSONL。真实计数、SQLCipher/VFS、QQ 准备链与原窗口配置的实际兼容性仍待作者回执；合成通过不代表 EXP-010 已完成。

`replay_gap_online.py replay` 复用 `metadata/replay_counts`，不导入 `online_source`，输出匿名 `reply-*` case_id 与原计数，剔除联系人序号。`online` 模式只由下面的 PowerShell 入口调用，复用既有 `QQReadOnlyPreparation` 与 `load_config/OnlineReader.connect`，密钥只经子进程 stdin 内存帧传递。不会调用 `eval_export` 或 `refresh`，不会产生正文导出、明文数据库副本、预览或日志，不引入取钥或 SQLCipher 实现，不联网。

在线模式要求作者显式给出同一次 replay/export、原群号、本人 UIN、原起止 Unix 秒和原 typed partitions。本人和完整窗口必须与固定私有配置的 `self_account_id/start_epoch_seconds/end_epoch_seconds` 完全相等；缺少窗口字段即拒绝。先按原链用 `metadata.resolve_group` 核对原 `work_dir/group_info.db` 的批准群，再核对当前 `group_info.db`，均须与显式群号一致，之后才连接 `nt_msg.db`。群名称重用不能更换群号。typed partitions 必须来自原选择记录，不可猜测；旧配置没有分区记录可用于证明其来源，因此这一项仍由作者核对。实际 SQL 由既有 `ScopedSelector` 在读正文之前施加类型、值与固定窗口限制，锚点缺失拒绝而不补零。

连接用现有只读加密链，`query_only`/内存临时存储仍由现有 reader 设置；新适配在同一显式读事务内调用 `diagnose_connection`，最后回滚，再由原 context manager 关闭，最终关闭 reader。原 group_info 沿用既有 `open_readonly`。固定配置和运行时路径与 `run_eval_export.ps1` 相同；这些文件只由作者实际运行时访问。Python 的私有链导入也是懒加载，合成测试注入 fake 替代它。

每行输出使用封闭白名单：匿名 case_id、六项原 replay 计数，以及在线模式的排除行总数/固定原因计数、六类引用计数。检查整数类型（拒绝布尔值）、范围、原因合计及引用分类合计。任何正文、联系人序号或哈希、路径、凭据、未知字段都不落盘。输出必须位于已有本地仓外目录且全新，独占创建防覆盖。脚本错误只返回固定 `DIAGNOSTIC_FAILED`；PS 吞掉子进程原始 stdout/stderr，仅返回固定状态、准备状态、真实 exit_code、cleanup_confirmed 和 cases。运行失败或 cleanup 未确认时停止，不重试、不换配置。

三个显式路径（export/replay/out）均先做新增的本地预检，之后才调用原诊断路径函数、读取 metadata 或进入准备/密钥链。仅接受 Windows 盘符绝对文件路径；UNC、设备命名空间、相对/盘符相对路径、ADS、设备名、点目录及结尾空格/点均拒绝。先检查全部路径字面形式，再检查全部卷类型（必须为本地 fixed 卷），之后才从卷根向文件逐级读取属性；发现 reparse 即停止，不向该节点下探测。输出只允许最后一个文件节点尚不存在，父目录必须存在；输入必须存在。旧 `diagnostic.local_path` 的叶到根探测不承担这项前置边界，新入口不会未经预检直接调用它。此检查不提供并发恶意替换目录的原子文件句柄保证，运行期间不得更换这些路径的目录或卷映射。

在 **pwsh** 中复制下面命令，逐项交互输入实际来源。不要在会话里粘贴原始输入文件或标识。原分区输入格式是 JSON 字符串数组，例如 `["integer:2","text:2"]`，这两种类型不相互替代。若原选择记录缺失，停止并先核对来源。

2a（只读指定 replay/export）：

```powershell
$ErrorActionPreference = 'Stop'
$python = (Get-Command python -ErrorAction Stop).Source
$exportPath = Read-Host '生成该 replay 的原 export JSONL 完整路径'
$replayPath = Read-Host '同一次原 replay JSONL 完整路径'
$inputRoot = 'E:/Project/Soul-longrun-logs/m1-7-input'
if (!(Test-Path -LiteralPath $inputRoot)) { New-Item -ItemType Directory -Path $inputRoot | Out-Null }
$runName = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N')
$replayOut = Join-Path $inputRoot ($runName + '-2a.jsonl')
& $python -B E:/Project/Soul/scripts/qq-readonly/replay_gap_online.py replay --export $exportPath --replay $replayPath --out $replayOut
if ($LASTEXITCODE -ne 0) { throw '2a failed; stop' }
```

2b（在同一终端继续；会调用现有 QQReadOnlyPreparation，作者本人执行）：

```powershell
$ErrorActionPreference = 'Stop'
Get-Command pwsh -ErrorAction Stop | Out-Null
$group = Read-Host '原批准群号'
$selfUin = Read-Host '本人 UIN'
$windowStart = Read-Host '原窗口起点 Unix 秒'
$windowEnd = Read-Host '原窗口终点 Unix 秒'
$typedPartitions = Read-Host '原 typed partitions JSON 字符串数组'
$sourceOut = Join-Path $inputRoot ($runName + '-2b.jsonl')
& pwsh -NoProfile -File E:/Project/Soul/scripts/qq-readonly/run_replay_gap.ps1 $exportPath $replayPath $group $selfUin $windowStart $windowEnd $typedPartitions $sourceOut
if ($LASTEXITCODE -ne 0) { throw '2b failed; stop' }
```

成功后仅将生成的两个计数文件路径和 PS 固定摘要交回会话。`preparation=CONSUMED`、`exit_code=0`、`cleanup_confirmed=true`、`status=DIAGNOSTIC_OK` 必须同时成立；失败摘要不证明文件可用于实验。作者需确认私有链确实只读且窗口/分区来自原选择。缺少这些回执时，M1-4 保持“本机准备完成、私有验证待补”，M1-7 不开始解释真实计数。

定向合成验证（没有真实采集、私有模块导入或外发）：

```powershell
$ErrorActionPreference = 'Stop'
python -B -m unittest discover -s E:/Project/Soul/scripts/qq-readonly -p test_replay_gap_online.py -v
if ($LASTEXITCODE -ne 0) { throw 'M1-4 synthetic regression failed' }
```

本周期测试库、fake 子进程与输入临时文件仅在 `E:/Project/Soul-longrun-logs/m1-4-r1-*` 下创建并关闭；PS 测试从 AST 提取 consumer，使用合成 Python 子进程，不加载私有配置或 QQ 准备模块。13 项定向测试覆盖同事务/回滚/关闭、原群/当前群漂移、self/window/partition 拒绝、2a 去哈希且无在线导入、输出拒绝覆盖、固定错误与摘要白名单；路径测试用 spy/注入卷类型和属性查询验证三个参数的早期拒绝、远程卷零属性探测、reparse 零后代探测，以及合成本地路径正例，不访问实际 UNC 或远程盘。完整准备流程超时和 kill 分支、真实 SQLCipher/VFS 以及原 reader 构造失败前已有资源清理语义未在这里运行，独立 D117 评审由主线程安排。
