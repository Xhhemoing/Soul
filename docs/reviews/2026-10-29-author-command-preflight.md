# 作者命令静态预检（P-3）

2026-10-29，候选起点 `2adb82c`，包含开工时已有的长计划修改。五段 PowerShell 文档命令及一个 `.ps1` 均通过 **pwsh 7.6.5 静态解析**；未执行其中任何命令，未读取命令指向的私有文件或调用真实端点。

| 检查对象 | 内容起始行 | ParseInput 错误 | 指定的 5.1 新语法命中 |
| --- | ---: | ---: | ---: |
| `docs/plans/2026-10-28-long-run-development-plan.md` §8.1 | 243 | 0 | 0 |
| `research/analyses/2026-10-29-m1-3-author-run.md` | 28 | 0 | 0 |
| `scripts/qq-readonly/replay_gap_online.md` 2a | 20 | 0 | 0 |
| 同文件 2b | 35 | 0 | 0 |
| 同文件合成验证 | 52 | 0 | 0 |
| `scripts/qq-readonly/run_replay_gap.ps1` | 1 | 0 | 0 |

行号对应本轮预检时的文件；计划后续追加内容可能移动行号。每个对象首行均为 `$ErrorActionPreference = 'Stop'`。脚本前三字节为 `EF BB BF`，满足 `.ps1` UTF-8 BOM 要求。

检查器只把代码围栏内容或脚本源码交给 `System.Management.Automation.Language.Parser.ParseInput`，扫描解析器产生的 `AndAnd`、`OrOr`、`QuestionMark`、`QuestionQuestion`、`QuestionQuestionEquals`、`QuestionDot`、`QuestionLBracket` token；不对字符串和注释做纯文本判定。没有执行 AST，也没有 dot-source 被检脚本。

## 兼容范围

文档已经要求在 **pwsh** 中运行，2b 也显式通过 `pwsh -NoProfile -File` 启动脚本。未发现本项列出的 `&&`、`||`、三元、`??`、`?.` 等新语法，但这不证明 Windows PowerShell 5.1 或其 .NET Framework 运行时兼容。

脚本第 56 行 `ConvertFrom-Json -NoEnumerate`、第 89～93 行 `ProcessStartInfo.ArgumentList` 和第 120 行 `Process.Kill($true)` 依赖现代 PowerShell/.NET 环境。按现有 pwsh 入口运行无需修改；直接交给旧 Windows PowerShell 5.1 不受本报告支持。`::new()` 本身并非 5.1 禁用语法，不能仅据它判不兼容。

本项只写报告，未修改作者命令、`scripts/qq-readonly/` 文件或此前的安全边界。完整准备流程的超时/kill、真实 QQ/SQLCipher/VFS、环境变量和原始参数兼容性仍等作者实际运行，不能从本静态检查推导通过。

## 证据与复现

检查脚本与逐对象 JSON 在仓库外本周期日志中，执行退出码 0：

```powershell
$ErrorActionPreference = 'Stop'
pwsh -NoProfile -File 'E:/Project/Soul-longrun-logs/20261029-continuation/p3-preflight.ps1'
if ($LASTEXITCODE -ne 0) { throw 'P-3 static preflight failed' }
```

结果为 `E:/Project/Soul-longrun-logs/20261029-continuation/p3-preflight.json`。该脚本只解析上述源码文本；文档中的真实操作并未运行。
