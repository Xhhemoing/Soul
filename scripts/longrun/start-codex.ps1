# Soul 长时间开发：一键启动或恢复 Codex /goal 会话（作者本人终端运行）。
# 参数与 docs/plans/2026-10-28-long-run-development-plan.md 附录 B 一致；/goal 文本从附录 A 读取。
#   新会话：            start-codex.ps1
#   中断后接着做：      start-codex.ps1 -Resume
#   交回作者结果并继续：start-codex.ps1 -Resume -Message '作者已处理第 4 节 #3：……'
# param 必须是脚本第一条语句，所以 ErrorActionPreference 紧随其后。
param(
    [switch]$Resume,
    [string]$Message = ''
)
$ErrorActionPreference = 'Stop'

$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$logs = 'E:/Project/Soul-longrun-logs'
$plan = Join-Path $repo 'docs/plans/2026-10-28-long-run-development-plan.md'

if (-not (Get-Command codex -ErrorAction SilentlyContinue)) { throw '找不到 codex 命令，未启动' }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw '找不到 git 命令，未启动' }
New-Item -ItemType Directory -Force -Path $logs | Out-Null
Set-Location -LiteralPath $repo

$dirty = git status --short
if ($LASTEXITCODE -ne 0) { throw 'git status 失败，未启动' }
if ($dirty) {
    Write-Output '工作树有未提交改动（可能另一个 Codex 或 Claude 会话还在运行）：'
    $dirty | ForEach-Object { Write-Output "  $_" }
    Write-Output '两个会话同时写同一份计划会互相打断。确认没有别的会话在跑，再按回车继续；否则关闭本窗口。'
    [void][Console]::ReadLine()
}

$codexArgs = @('-s', 'workspace-write', '-a', 'on-request',
    '-c', 'sandbox_workspace_write.network_access=false',
    '--add-dir', $logs)

if ($Resume) {
    $prompt = $Message
    $all = @('resume', '--last') + $codexArgs
} else {
    $goalLine = Get-Content -LiteralPath $plan -Encoding UTF8 |
        Where-Object { $_ -match '^\s{4}/goal ' } | Select-Object -First 1
    if (-not $goalLine) { throw '计划附录 A 里找不到 /goal 文本，未启动' }
    $prompt = $goalLine.Trim()
    try { Set-Clipboard -Value $prompt } catch { Write-Output '（未能写入剪贴板）' }
    Write-Output '已把 /goal 作为首条消息发送，并复制到剪贴板。'
    Write-Output '如果会话开头没有显示目标已设定，在输入框粘贴（Ctrl+V）并回车一次。'
    $all = $codexArgs
}

if (-not [string]::IsNullOrWhiteSpace($prompt)) { $all += $prompt }
& codex @all
$codexExit = $LASTEXITCODE
Write-Output "Codex 退出码：$codexExit"
