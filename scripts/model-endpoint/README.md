# 项目模型凭据

把作者显式输入的 key 与端点一起保存在当前 Windows 用户的 Credential Manager，目标固定为 `Soul/Xhhemoing-Soul/model-api`。模块不读取旧环境变量、不读取应用凭据文件、不探测网络。保存或启动命令本身不改变产品批准协议，也不自动调用模型。

## 保存与查询

在项目根目录运行，端点由作者显式输入；只接受 HTTPS、`api.xhh.cloudns.be`、443 端口与 `/v1` 路径，无 userinfo、query 或 fragment：

```powershell
$ErrorActionPreference = 'Stop'
$endpoint = Read-Host '本次授权的完整模型端点'
pwsh -NoProfile -File scripts/model-endpoint/Set-ProjectModelCredential.ps1 -Endpoint $endpoint
if ($LASTEXITCODE -ne 0) { throw 'Credential setup failed' }
Import-Module ./scripts/model-endpoint/ProjectModelCredential.psm1 -Force
Get-SoulProjectModelCredentialInfo
```

交互输入 key 时不回显；标准输入被重定向时只读取一行，再转为 `SecureString`。不要把 key 写入命令参数、脚本、终端历史或仓库文件。入口不提供 key 参数，不从任何既有进程、用户或机器环境变量获取旧 key。

`Set-SoulProjectModelCredential -Key <SecureString> -Endpoint <String>` 面向已经在内存中安全取得 key 的调用者。成功时仅返回 `Saved/Target/Endpoint/Source`。key 必须为 1–1280 个 ASCII bearer 字符（字母、数字及 `-._~+/=`）。新值与端点通过同一次 `CredWriteW` 保存，端点放在公开的 Credential Comment 中。

`Get-SoulProjectModelCredentialInfo` 仅返回 `Readable/Target/Endpoint/Source`。缺项会报固定的 `CREDENTIAL_NOT_FOUND` 及 Win32 数值；不会退回旧环境变量、其他 target 或文件。

## 启动已有命令

```powershell
$ErrorActionPreference = 'Stop'
Import-Module ./scripts/model-endpoint/ProjectModelCredential.psm1 -Force
$python = (Get-Command python -ErrorAction Stop).Source
$exitCode = Invoke-SoulProjectModelCommand -FilePath $python -ArgumentList @('--version')
if ($exitCode -ne 0) { throw 'Child command failed' }
```

这条示例只显示 Python 版本。运行评测时，将已经准备好的 runner 参数数组传给同一函数。runner 的显式 `--endpoint` 与 `--max-tokens`、D124 授权、脱敏、预算和停止规则仍由原入口执行。

模块只在该子进程的环境中注入：

| 变量 | 值 |
| --- | --- |
| `XHH_API_KEY` | 从本项目固定 Credential Manager target 读取的 key |
| `XHH_API_BASE` | 同一凭据记录中的端点 |
| `SOUL_CREDENTIAL_SOURCE` | `WindowsCredentialManager:Soul/Xhhemoing-Soul/model-api` |

父进程和用户/机器环境不变。子进程以 `UseShellExecute=false`、无新窗口启动；标准输出与标准错误按 UTF-8 转发到当前终端，函数返回退出码。不会把 key 自动放进参数或诊断。调用者应选择不会打印环境或 key 的程序；子进程自身输出由该程序控制。

实现使用 `SecureString/BSTR`，在原生读写后清理本机明文缓冲；启动后移除 `ProcessStartInfo` 中的 key。子进程环境必须短暂使用托管明文，.NET 托管副本及最初的重定向输入字符串不能保证立即从内存抹除。持久化范围为 `CRED_TYPE_GENERIC/PERSIST_LOCAL_MACHINE`，记录属于当前 Windows 用户、保存在当前机器；不承诺防护同用户恶意进程。

## 合成验证

```powershell
$ErrorActionPreference = 'Stop'
pwsh -NoProfile -File scripts/model-endpoint/Test-ProjectModelCredential.ps1
if ($LASTEXITCODE -ne 0) { throw 'Synthetic credential tests failed' }
```

测试只创建 `Soul/Xhhemoing-Soul/test/<新 GUID>`，通过模块私有作用域切换 target，完成后删除自己的测试项。外层只给内层进程传合成环境哨兵，既不读取正式记录，也不读取已有真实 key。验证原生同值回读、元数据无明文、子进程得到正确 key、参数转义、父进程环境不变、进度输出可见、错误端点拒绝及缺项不回退。公共模块不导出 target 选择或删除命令；原生删除辅助也只接受上述测试前缀加 GUID。

脚本采用 Windows PowerShell 5.1 兼容语法，`.ps1` 保存为带 BOM 的 UTF-8；本次实际执行由 `pwsh` 完成。正式记录的保存、读取、评测启动与真实端点调用均需主线程在本次授权范围内另行执行，合成测试不证明端点鉴权或模型效果。

## 本机跨工作树复用

本机将上述公共模块、原生包装源码和保存入口镜像到 `%LOCALAPPDATA%/SoulProjectTools/Xhhemoing-Soul/model-endpoint/`。这份镜像不含 key；所有工作树复用同一个 Windows Credential Manager 项目条目。无需为每个工作树重新输入凭据。

```powershell
$ErrorActionPreference = 'Stop'
$modulePath = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SoulProjectTools/Xhhemoing-Soul/model-endpoint/ProjectModelCredential.psm1'
Import-Module $modulePath -Force
$info = Get-SoulProjectModelCredentialInfo
$python = (Get-Command python -ErrorAction Stop).Source
# 把已授权 runner 的参数传入同一入口；端点从 $info.Endpoint 取得。
$exitCode = Invoke-SoulProjectModelCommand -FilePath $python -ArgumentList @('--version')
if ($exitCode -ne 0) { throw 'Project child command failed' }
```

每次验证模块/C#更新时使用全新 `pwsh` 进程；`Import-Module -Force` 不会替换同一进程已加载的 .NET 类型。镜像由本机维护者按项目源码更新，不自动恢复模型运行。当前项目只允许 GPT-6/GPT-6.1；凭据存储不授予新数据源、外发、发送或预算权限。