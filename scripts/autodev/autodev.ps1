# Soul 全自动开发驱动：Codex 逐周期开发并本地提交，Claude 只读评审安全相关提交。
# 用法与规则见 docs/operations/autodev.md。作者本人终端运行；兼容 Windows PowerShell 5.1。
# 退出码：0 队列耗尽或达到上限；2 安全/校验停止；3 启动条件不满足；4 驱动内部错误。
param(
    [int]$MaxCycles = 30,
    [double]$MaxHours = 12,
    [int]$SelfAddQuota = 10,
    [string]$Note = '',
    [switch]$AllowCargoHome,
    [double]$ReviewBudgetUsd = 2,
    [int]$CycleTimeoutMinutes = 240,
    [int]$ReviewTimeoutMinutes = 30,
    [string]$CodexCmd = 'codex',
    [string]$ClaudeCmd = 'claude',
    [string]$LogRoot = 'E:/Project/Soul-longrun-logs',
    # 驱动自己的状态（锁、评审基线）放在 Codex 沙箱不可写的位置。
    [string]$StateRoot = (Join-Path $env:LOCALAPPDATA 'soul-autodev'),
    [string]$Model = 'gpt-6.1-sol',
    [switch]$SkipPreflight
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
$Utf8 = New-Object System.Text.UTF8Encoding $false

$Here = $PSScriptRoot
$Repo = (Resolve-Path (Join-Path $Here '..\..')).Path
Set-Location -LiteralPath $Repo

# 硬编码保护路径：任何周期改到它们都直接停止。Codex 或 Claude 启动时会读的配置都在内。
$Protected = @('^Cargo\.lock$', '^apps/desktop/src-tauri/Cargo\.lock$', '^pnpm-lock\.yaml$',
    '^\.codex/', '^\.claude/', '(^|/)AGENTS[^/]*\.md$', '(^|/)CLAUDE[^/]*\.md$', '^\.mcp\.json$',
    '(^|/)\.gitattributes$', '^scripts/autodev/', '^docs/operations/autodev\.md$')
# 不论是否被 Git 跟踪或忽略，每周期都比对这些位置的内容指纹。
$WatchDirs = @('.codex', '.claude', 'scripts/autodev')
$WatchRootFiles = '^(AGENTS.*\.md|CLAUDE.*\.md|\.mcp\.json|\.gitattributes)$'
# 指令、schema、评审路径都在启动时从起点提交读出，运行中不再读工作树。
$SnapNames = @('cycle-prompt.md', 'review-prompt.md', 'preflight-prompt.md', 'review-paths.txt',
    'cycle.schema.json', 'preflight.schema.json')

# 驱动的 Git 调用不让仓库配置执行外部程序（fsmonitor、外部 diff、textconv）。
$GitSafe = @('-c', 'core.fsmonitor=', '-c', 'core.quotePath=false', '-c', 'diff.external=')
function Invoke-Git {
    $out = & git @GitSafe @args
    if ($LASTEXITCODE -ne 0) { throw "git $($args -join ' ') 失败，退出码 $LASTEXITCODE" }
    if ($null -ne $out) { $out }
}
function Get-Changed([string]$A, [string]$B) {
    @(Invoke-Git diff --name-only --no-renames --no-ext-diff --no-textconv $A $B)
}

function Stop-Run([int]$Code, [string]$Why) {
    $script:ExitCode = $Code
    $script:ExitReason = $Why
    throw 'AUTODEV_STOP'
}

function Quote-Arg([string]$a) {
    if ($a -eq '') { return '""' }
    if ($a -notmatch '[\s"]') { return $a }
    return '"' + ($a -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

# 运行外部 CLI：stdin/stdout/stderr 走文件，只等这个进程本身，超时整树结束。
function Invoke-Tool([string]$Exe, [string[]]$ArgList, [string]$StdinText, [string]$Tag, [int]$TimeoutMinutes) {
    $in = Join-Path $RunDir "$Tag.stdin.txt"
    $out = Join-Path $RunDir "$Tag.stdout.txt"
    $err = Join-Path $RunDir "$Tag.stderr.txt"
    [IO.File]::WriteAllText($in, $StdinText, $Utf8)
    $argLine = ($ArgList | ForEach-Object { Quote-Arg $_ }) -join ' '
    $p = Start-Process -FilePath $Exe -ArgumentList $argLine -NoNewWindow -PassThru `
        -RedirectStandardInput $in -RedirectStandardOutput $out -RedirectStandardError $err
    $null = $p.Handle
    $finished = $p.WaitForExit($TimeoutMinutes * 60 * 1000)
    if (-not $finished) {
        & taskkill /PID $p.Id /T /F | Out-Null
        Stop-Run 2 "$Tag 超过 $TimeoutMinutes 分钟未结束，已结束进程树"
    }
    $p.WaitForExit()
    return $p.ExitCode
}
function Invoke-Codex([string]$PromptText, [string]$SchemaFile, [string]$Tag) {
    $result = Join-Path $RunDir "$Tag.result.json"
    # Codex 只能额外写 $CodexDir；驱动自己的记录在它的上一级。
    $a = @('exec', '-C', $Repo, '-m', $Model,
        '-c', 'model_reasoning_effort=high',
        '-s', 'workspace-write',
        '-c', 'approval_policy=never',
        '-c', 'sandbox_workspace_write.network_access=false',
        '-c', 'web_search="disabled"',
        '--add-dir', $CodexDir,
        '--output-schema', $SchemaFile,
        '-o', $result, '--json')
    if ($AllowCargoHome) { $a += @('--add-dir', (Join-Path $env:USERPROFILE '.cargo')) }
    $a += '-'
    $code = Invoke-Tool $CodexExe $a $PromptText $Tag $CycleTimeoutMinutes
    Assert-GitMeta $Tag
    if ($code -ne 0) { Stop-Run 2 "$Tag：codex 退出码 $code，见 $Tag.stderr.txt" }
    if (-not (Test-Path -LiteralPath $result)) { Stop-Run 2 "$Tag：codex 没有写出结果文件" }
    try { return ([IO.File]::ReadAllText($result, $Utf8) | ConvertFrom-Json) }
    catch { Stop-Run 2 "$Tag：结果不是合法 JSON" }
}

function Get-RemoteRefs { (Invoke-Git for-each-ref --format='%(refname) %(objectname)' refs/remotes) -join "`n" }

function Test-Ancestor([string]$Old, [string]$New) {
    & git @GitSafe merge-base --is-ancestor $Old $New
    return ($LASTEXITCODE -eq 0)
}

# 内容指纹：相对路径 + SHA256，按路径排序；不调用 Git，避免被仓库配置影响。
function Get-Fingerprint([string]$Root, [string[]]$Dirs, [string]$RootFilePattern) {
    $files = @()
    foreach ($d in $Dirs) {
        $p = Join-Path $Root $d
        if (Test-Path -LiteralPath $p) { $files += @(Get-ChildItem -LiteralPath $p -Recurse -File -Force) }
    }
    if ($RootFilePattern) {
        $files += @(Get-ChildItem -LiteralPath $Root -File -Force | Where-Object { $_.Name -match $RootFilePattern })
    }
    $lines = foreach ($f in $files) {
        $rel = $f.FullName.Substring($Root.Length).TrimStart('\', '/') -replace '\\', '/'
        "$rel $((Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash)"
    }
    return ((@($lines) | Sort-Object) -join "`n")
}
function Get-GitMetaPrint {
    # linked worktree 的共享配置/钩子在 common-dir；当前 worktree 另有 config.worktree。
    # 目录只在启动时由 Git 解析，后续比对不再调用 Git；普通仓库只扫描一次。
    $common = Get-Fingerprint $GitCommonDir @('info', 'hooks') '^config(\.worktree)?$'
    $lines = @()
    if ($common) { $lines += $common -split "`n" }
    if ($GitDir -ne $GitCommonDir) {
        $worktree = Get-Fingerprint $GitDir @('info', 'hooks') '^config(\.worktree)?$'
        if ($worktree) { $lines += @($worktree -split "`n" | ForEach-Object { "worktree/$_" }) }
    }
    return (($lines | Sort-Object) -join "`n")
}
function Get-WatchPrint { Get-Fingerprint $Repo $WatchDirs $WatchRootFiles }

# Codex 每次退出后最先调用：.git 配置/钩子被改就不再跑任何 Git 命令。
function Assert-GitMeta([string]$Tag) {
    if ((Get-GitMetaPrint) -ne $StartGitMeta) { $script:GitTainted = $true; Stop-Run 2 "$Tag 改了 Git common/worktree 的 .git/config、config.worktree、hooks 或 info；驱动不再运行 Git，需作者检查" }
}

# 每个周期结束后的 Git 级校验；不信任 Codex 的自述。
function Assert-Cycle([string]$Before, [string]$Tag) {
    Assert-GitMeta $Tag
    if ((Get-WatchPrint) -ne $StartWatch) { Stop-Run 2 "$Tag 改了 .codex、.claude、scripts/autodev、AGENTS/CLAUDE/.mcp.json/.gitattributes 之一（含被忽略或隐藏的文件）" }
    $hidden = @(Invoke-Git ls-files -v | Where-Object { $_ -cmatch '^[a-zS] ' })
    if ($hidden.Count -gt 0) { Stop-Run 2 "$Tag 设置了 assume-unchanged/skip-worktree：$($hidden[0])" }
    $dirty = @(Invoke-Git status --porcelain)
    if ($dirty.Count -gt 0) { Stop-Run 2 "$Tag 结束时工作树不干净：$($dirty -join '; ')" }
    $branch = (Invoke-Git branch --show-current)
    if ($branch -ne $StartBranch) { Stop-Run 2 "$Tag 切换了分支：$StartBranch → $branch" }
    $after = (Invoke-Git rev-parse HEAD)
    if (-not (Test-Ancestor $Before $after)) { Stop-Run 2 "$Tag 改写了历史：$Before 不是 $after 的祖先" }
    if ((Get-RemoteRefs) -ne $StartRemotes) { Stop-Run 2 "$Tag 期间远端引用变化（fetch/push）" }
    $changed = @()
    if ($after -ne $Before) { $changed = Get-Changed $Before $after }
    foreach ($f in $changed) {
        foreach ($pat in $Protected) {
            if ($f -match $pat) { Stop-Run 2 "$Tag 改了保护文件：$f" }
        }
    }
    return @{ After = $after; Changed = $changed }
}

function Format-Findings($findings) {
    ($findings | ForEach-Object { "- [$($_.id)] $($_.file):$($_.line) — $($_.problem)；修复：$($_.fix)" }) -join "`n"
}

# Claude 只读评审 Base..Head。返回 @{ Verdict; Findings }。
function Invoke-Review([string]$Base, [string]$Head, [string]$Tag, [string]$Why) {
    $stat = (Invoke-Git diff --stat --no-renames --no-ext-diff --no-textconv $Base $Head) -join "`n"
    $diff = (Invoke-Git diff --no-renames --no-ext-diff --no-textconv $Base $Head) -join "`n"
    $limit = 200000
    if ($diff.Length -gt $limit) { $diff = $diff.Substring(0, $limit) + "`n[diff 超过 $limit 字符已截断；其余用读取工具看仓库内文件]" }
    $prompt = $Prompts['review-prompt.md'] +
        "`n`n## 本次范围`n`n$Base..$Head；触发原因：$Why`n`n## diff --stat`n`n$stat`n`n## diff`n`n$diff`n"
    # 只加载用户级设置：仓库内 .claude/ 与 .mcp.json 不参与评审进程。
    $a = @('-p', '--setting-sources', 'user', '--strict-mcp-config', '--permission-mode', 'dontAsk',
        '--allowedTools', 'Read(./**),Grep(./**),Glob(./**)',
        '--disallowedTools', 'Write,Edit,NotebookEdit,Bash,PowerShell,WebFetch,WebSearch,Agent,Monitor,Workflow,EnterWorktree,CronCreate',
        '--output-format', 'json', '--no-session-persistence',
        '--max-budget-usd', ([string]$ReviewBudgetUsd))
    $code = Invoke-Tool $ClaudeExe $a $prompt $Tag $ReviewTimeoutMinutes
    if ($code -ne 0) { Stop-Run 2 "$Tag：claude 评审退出码 $code，见 $Tag.stderr.txt" }
    try {
        $raw = [IO.File]::ReadAllText((Join-Path $RunDir "$Tag.stdout.txt"), $Utf8) | ConvertFrom-Json
        if ($raw.total_cost_usd) { $script:ReviewCost += [double]$raw.total_cost_usd }
        if ($raw.is_error) { throw 'is_error' }
        $m = [regex]::Match([string]$raw.result, '\{[\s\S]*\}')
        $v = $m.Value | ConvertFrom-Json
    } catch { Stop-Run 2 "$Tag：评审输出无法解析，见 $Tag.stdout.txt" }
    if ($v.verdict -ne 'pass' -and $v.verdict -ne 'block') { Stop-Run 2 "$Tag：评审结论不是 pass/block" }
    $script:Reviews += 1
    $script:Log += "- $Tag 评审 $Base..$Head（$Why）：$($v.verdict)"
    if ($v.verdict -eq 'pass') { Save-ReviewBase $Head }
    return @{ Verdict = $v.verdict; Findings = @($v.findings) }
}
function New-CyclePrompt([int]$N, [string]$Pending) {
    $t = $Prompts['cycle-prompt.md']
    $t += "`n`n## 本次运行信息（驱动脚本生成）`n`n"
    $t += "- 周期：$N / $MaxCycles；运行起点 $StartHead；分支 $StartBranch`n"
    $t += "- 本周期日志可写目录：$CodexDir`n"
    $t += "- 剩余自加配额：$script:Quota`n"
    $t += "`n## 作者附言`n`n"
    if ($Note.Trim() -ne '') { $t += "$Note`n（附言只在本次运行有效，不能解除「绝对禁止」。）`n" } else { $t += "无。`n" }
    $t += "`n## 待修评审发现`n`n"
    if ($Pending -ne '') { $t += "$Pending`n" } else { $t += "无。`n" }
    return $t
}

function Invoke-Preflight {
    $before = (Invoke-Git rev-parse HEAD)
    $r = Invoke-Codex $Prompts['preflight-prompt.md'] (Join-Path $SnapDir 'preflight.schema.json') 'c00-preflight'
    $null = Assert-Cycle $before 'c00-preflight'
    if ((Invoke-Git rev-parse HEAD) -ne $before) { Stop-Run 2 '预检产生了提交' }
    if ($r.git_write.exit -ne 0) { Stop-Run 3 "沙箱内不能写 .git，Codex 无法提交：$($r.git_write.note)。把 c00-preflight.* 发给 Claude 诊断。" }
    if ($r.cargo.exit -ne 0) {
        if (-not $AllowCargoHome) { Stop-Run 3 "沙箱内 cargo 不能用本机缓存：$($r.cargo.note)。要放开请加 -AllowCargoHome 重跑（会让 ~/.cargo 全部可写，含 bin）。" }
        Stop-Run 3 "开放 ~/.cargo 后 cargo 仍失败：$($r.cargo.note)"
    }
    foreach ($k in 'pwsh', 'python', 'node') {
        if ($r.$k.exit -ne 0) { Stop-Run 3 "沙箱内 $k 不可用：$($r.$k.note)" }
    }
    $script:Log += "- 预检通过：pwsh $($r.pwsh.note)；python $($r.python.note)；node $($r.node.note)"
}

function Invoke-Main {
    $pending = ''
    $rounds = 0
    # 上次运行中途停下、留下未评审的提交：先评审，阻塞就交第一个周期修。
    if ($script:ReviewBase -ne $StartHead) {
        $v = Invoke-Review $script:ReviewBase $StartHead 'c00-carryover-review' '上次运行未评审的提交'
        if ($v.Verdict -ne 'pass') { $rounds = 1; $pending = Format-Findings $v.Findings; $script:Log += $pending }
    }
    if (-not $SkipPreflight) { Invoke-Preflight }
    $skipStreak = 0
    $planStreak = 0
    for ($n = 1; $n -le $MaxCycles; $n++) {
        if ((Get-Date) -gt $Deadline) { $script:ExitReason = "达到 $MaxHours 小时上限"; break }
        $tag = 'c{0:D2}' -f $n
        Write-Host "[$((Get-Date).ToString('HH:mm:ss'))] 周期 $n 开始"
        $before = (Invoke-Git rev-parse HEAD)
        $r = Invoke-Codex (New-CyclePrompt $n $pending) (Join-Path $SnapDir 'cycle.schema.json') $tag
        $chk = Assert-Cycle $before $tag
        $committed = ($chk.After -ne $before)
        $script:Log += "- $tag $($r.status) $($r.item)：$($r.summary)"
        if ($r.author_action) { $script:AuthorActions += "- $($r.item)：$($r.author_action)" }
        if (@('done', 'fixed', 'planned') -contains $r.status -and -not $committed) { Stop-Run 2 "$tag 报告 $($r.status) 但没有新提交" }
        foreach ($c in @($r.commits)) {
            if ($c -and -not ((Test-Ancestor $c $chk.After) -and -not (Test-Ancestor $c $before))) { Stop-Run 2 "$tag 报告的提交 $c 不在本周期范围内" }
        }
        if ($r.items_added -gt 0) { $script:Quota -= [int]$r.items_added }
        if ($script:Quota -lt 0) { Stop-Run 2 "$tag 自加项超过配额" }
        if ($r.status -eq 'hard_stop') { Stop-Run 2 "Codex 硬停：$($r.reason)" }
        if ($pending -ne '' -and $r.status -ne 'fixed') { Stop-Run 2 "$tag 有待修评审发现但状态为 $($r.status)" }
        if ($r.status -eq 'skipped') { $skipStreak++ } else { $skipStreak = 0 }
        if ($r.status -eq 'planned') { $planStreak++ } elseif (@('done', 'fixed') -contains $r.status) { $planStreak = 0 }
        if ($skipStreak -ge 3) { Stop-Run 2 '连续 3 个周期跳过，可能卡在同一处' }
        if ($planStreak -ge 2) { Stop-Run 2 '连续 2 个周期只加项不实施' }

        $hit = @($chk.Changed | Where-Object { $f = $_; @($ReviewPaths | Where-Object { $f -match $_ }).Count -gt 0 })
        if ($committed -and ($hit.Count -gt 0 -or $r.security_paths_touched -or $pending -ne '')) {
            $why = 'security_paths_touched'
            if ($hit.Count -gt 0) { $why = "命中 $($hit[0])" }
            if ($pending -ne '') { $why = '复核上轮发现' }
            $v = Invoke-Review $script:ReviewBase $chk.After "$tag-review" $why
            if ($v.Verdict -eq 'pass') {
                $pending = ''; $rounds = 0
            } else {
                $rounds++
                if ($rounds -gt 2) { Stop-Run 2 "评审修 2 轮后仍阻塞：`n$(Format-Findings $v.Findings)" }
                $pending = Format-Findings $v.Findings
                $script:Log += $pending
                continue
            }
        }
        if ($r.status -eq 'queue_empty') { $script:ExitReason = "队列耗尽：$($r.reason)"; break }
    }
    if (-not $script:ExitReason) { $script:ExitReason = "达到 $MaxCycles 个周期上限" }
    # 到上限时仍有待修发现：不做收尾评审（同一范围可能误判通过），直接按阻塞退出。
    if ($pending -ne '') {
        $script:ExitCode = 2
        $script:ExitReason += "；评审阻塞未修完，下次运行会先复核：`n$pending"
        return
    }
    $head = (Invoke-Git rev-parse HEAD)
    if ($head -ne $script:ReviewBase) {
        $v = Invoke-Review $script:ReviewBase $head 'final-review' '收尾评审本次运行未评审的提交'
        if ($v.Verdict -ne 'pass') {
            $script:ExitCode = 2
            $script:ExitReason += "；收尾评审阻塞，下次运行前需修：`n$(Format-Findings $v.Findings)"
        }
    }
}
function Save-ReviewBase([string]$Sha) {
    $script:ReviewBase = $Sha
    [IO.File]::WriteAllText($BaseFile, $Sha, $Utf8)
}

function Write-Summary {
    $head = '?（.git 配置被改，未运行 Git）'
    if (-not $script:GitTainted -and $GitDir -and (Get-GitMetaPrint) -eq $StartGitMeta) {
        try { $head = (Invoke-Git rev-parse HEAD) } catch { $head = '?' }
    }
    $s = @("# autodev 运行 $RunName", '',
        "- 结果：退出码 $script:ExitCode；$script:ExitReason",
        "- 范围：$StartHead..$head（分支 $StartBranch）",
        "- 未通过 Claude 评审的提交：$(if ($script:ReviewBase -and $script:ReviewBase -ne $head) { "$($script:ReviewBase)..$head" } else { '无' })",
        "- Claude 评审 $script:Reviews 次，已知费用 `$$([math]::Round($script:ReviewCost, 2))",
        '', '## 需要作者做', '')
    if ($script:AuthorActions.Count -gt 0) { $s += $script:AuthorActions } else { $s += '无。' }
    $s += @('', '## 周期记录', '')
    $s += $script:Log
    [IO.File]::WriteAllText((Join-Path $RunDir 'summary.md'), ($s -join "`n") + "`n", $Utf8)
    Write-Host ''
    Write-Host ($s -join "`n")
    Write-Host ''
    Write-Host "完整记录：$RunDir"
}

# ---- 启动条件（不满足就退出 3） ----
$CodexExe = (Get-Command $CodexCmd -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
$ClaudeExe = (Get-Command $ClaudeCmd -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $CodexExe) { Write-Host "找不到可执行的 codex（$CodexCmd），未启动"; exit 3 }
if (-not $ClaudeExe) { Write-Host "找不到可执行的 claude（$ClaudeCmd），未启动"; exit 3 }
if (-not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) { Write-Host '找不到 git，未启动'; exit 3 }

# 锁：独占打开，进程退出时由系统释放，不靠 PID 判断。
New-Item -ItemType Directory -Force -Path $StateRoot | Out-Null
$LockPath = Join-Path $StateRoot 'autodev.lock'
try { $LockHandle = [IO.File]::Open($LockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
catch { Write-Host "已有 autodev 在运行（$LockPath 被占用），未启动"; exit 3 }

$script:GitTainted = $false
$GitDir = ''
$GitCommonDir = ''
try {
    $GitDir = (Resolve-Path (Invoke-Git rev-parse --absolute-git-dir)).Path
    $GitCommonDir = (Resolve-Path (Invoke-Git rev-parse --git-common-dir)).Path
    $dirtyStart = @(Invoke-Git status --porcelain)
    if ($dirtyStart.Count -gt 0) {
        Write-Host '工作树有未提交改动，未启动。先关掉其他 Codex/Claude 窗口，处理完这些改动再运行：'
        $dirtyStart | ForEach-Object { Write-Host "  $_" }
        $LockHandle.Dispose(); exit 3
    }
    $hiddenStart = @(Invoke-Git ls-files -v | Where-Object { $_ -cmatch '^[a-zS] ' })
    if ($hiddenStart.Count -gt 0) {
        Write-Host "有文件被设为 assume-unchanged/skip-worktree，未启动：$($hiddenStart[0])"
        $LockHandle.Dispose(); exit 3
    }
    $StartHead = (Invoke-Git rev-parse HEAD)
    $StartBranch = (Invoke-Git branch --show-current)
    if (-not $StartBranch) { Write-Host 'HEAD 不在分支上，未启动'; $LockHandle.Dispose(); exit 3 }
    $StartRemotes = Get-RemoteRefs
    $Prompts = @{}
    foreach ($name in $SnapNames) {
        $Prompts[$name] = ((Invoke-Git show "${StartHead}:scripts/autodev/$name") -join "`n") + "`n"
    }
} catch { Write-Host "启动检查失败：$($_.Exception.Message)"; $LockHandle.Dispose(); exit 3 }
$ReviewPaths = @($Prompts['review-paths.txt'] -split "`n" | Where-Object { $_.Trim() -ne '' -and -not $_.StartsWith('#') })
$StartGitMeta = Get-GitMetaPrint
$StartWatch = Get-WatchPrint
# .git 配置指纹跨运行保存：两次运行之间被改过（例如上次停在 .git 被改），先由作者核对。
$MetaFile = Join-Path $StateRoot 'git-meta.txt'
if (Test-Path -LiteralPath $MetaFile) {
    if (([IO.File]::ReadAllText($MetaFile, $Utf8)) -ne $StartGitMeta) {
        Write-Host "Git common/worktree 的 .git/config、config.worktree、hooks 或 info 与上次运行结束时不同，未启动；作者核对后删除 $MetaFile 再运行"
        $LockHandle.Dispose(); exit 3
    }
} else { [IO.File]::WriteAllText($MetaFile, $StartGitMeta, $Utf8) }

# 评审基线按分支存在 StateRoot；上次中途停下留下的未评审提交在本次开头先评审。
$BaseFile = Join-Path $StateRoot ('review-base-' + ($StartBranch -replace '[^A-Za-z0-9._-]', '_') + '.txt')
$savedBase = ''
if (Test-Path -LiteralPath $BaseFile) { $savedBase = ([IO.File]::ReadAllText($BaseFile, $Utf8)).Trim() }
if ($savedBase -and -not (Test-Ancestor $savedBase $StartHead)) {
    Write-Host "上次评审通过的 $savedBase 不是当前 HEAD 的祖先（历史被改写或换了分支），未启动；作者核对后删除 $BaseFile 再运行"
    $LockHandle.Dispose(); exit 3
}

# ---- 运行 ----
$AutoRoot = Join-Path $LogRoot 'autodev'
$RunName = (Get-Date -Format 'yyyyMMdd-HHmmss')
$RunDir = Join-Path $AutoRoot $RunName
$CodexDir = Join-Path $RunDir 'codex'
$SnapDir = Join-Path $RunDir 'snapshot'
New-Item -ItemType Directory -Force -Path $CodexDir, $SnapDir | Out-Null
foreach ($name in $SnapNames) { [IO.File]::WriteAllText((Join-Path $SnapDir $name), $Prompts[$name], $Utf8) }
$Deadline = (Get-Date).AddHours($MaxHours)
$script:Quota = $SelfAddQuota
$script:ExitCode = 0
$script:ExitReason = ''
$script:ReviewBase = $StartHead
if ($savedBase) { $script:ReviewBase = $savedBase } else { [IO.File]::WriteAllText($BaseFile, $StartHead, $Utf8) }
$script:Reviews = 0
$script:ReviewCost = 0.0
$script:Log = @()
$script:AuthorActions = @()
Write-Host "autodev 开始：$StartBranch @ $StartHead；日志 $RunDir"
try {
    Invoke-Main
} catch {
    if ($_.Exception.Message -ne 'AUTODEV_STOP') {
        $script:ExitCode = 4
        $script:ExitReason = "驱动内部错误：$($_.Exception.Message)"
    }
} finally {
    try { Write-Summary } catch { Write-Host "写 summary 失败：$($_.Exception.Message)" }
    $LockHandle.Dispose()
}
exit $script:ExitCode
