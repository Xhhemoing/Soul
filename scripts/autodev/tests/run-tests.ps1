# Synthetic tests for autodev.ps1: temp git repos plus fake codex/claude. No network, no real CLIs.
# Run: powershell -NoProfile -File scripts/autodev/tests/run-tests.ps1   (or pwsh)
param([switch]$GitMetaOnly)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$Here = $PSScriptRoot
$Src = (Resolve-Path (Join-Path $Here '..')).Path
$Host_ = (Get-Process -Id $PID).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ('soul-autodev-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Root | Out-Null
$failed = 0

function New-Wrapper([string]$Name) {
    $cmd = Join-Path $Root "$Name.cmd"
    $ps1 = Join-Path $Here "$Name.ps1"
    [IO.File]::WriteAllText($cmd, "@echo off`r`nset `"FAKE_ARGS=%*`"`r`n`"$Host_`" -NoProfile -File `"$ps1`"`r`n")
    return $cmd
}
$FakeCodex = New-Wrapper 'fake-codex'
$FakeClaude = New-Wrapper 'fake-claude'

function Invoke-Case([string]$Name, $Steps, $Reviews, [int]$Expect, [string]$Contains, [scriptblock]$Setup, [hashtable]$ExtraEnv, [int]$Max = 6, [switch]$Linked) {
    $repo = Join-Path $Root "$Name-repo"; $logs = Join-Path $Root "$Name-logs"; $state = Join-Path $Root "$Name-state"
    $dstate = Join-Path $Root "$Name-driver-state"
    New-Item -ItemType Directory -Path $repo, $logs, $state, $dstate | Out-Null
    Push-Location $repo
    try {
        & git init -q | Out-Null; & git checkout -q -b work
        & git config user.email t@example.invalid; & git config user.name t; & git config core.autocrlf false
        New-Item -ItemType Directory -Path 'scripts' | Out-Null
        Copy-Item -Recurse $Src (Join-Path $repo 'scripts/autodev')
        Set-Content -LiteralPath 'README.md' -Value 'x'
        & git add -A | Out-Null; & git commit -q -m init | Out-Null
        if ($Setup) { & $Setup $repo $logs $dstate }
        if ($Linked) {
            $repo = Join-Path $Root "$Name-linked"
            & git worktree add -q -b linked $repo
            if ($LASTEXITCODE -ne 0) { throw 'git worktree add failed' }
            Set-Location -LiteralPath $repo
            & git config extensions.worktreeConfig true
            if ($LASTEXITCODE -ne 0) { throw 'git config extensions.worktreeConfig failed' }
        }
        $env:FAKE_STATE = $state
        $env:FAKE_STEPS = '[' + ((@($Steps) | ForEach-Object { $_ | ConvertTo-Json -Depth 5 -Compress }) -join ',') + ']'
        $env:FAKE_REVIEWS = '[' + ((@($Reviews) | ForEach-Object { '"' + $_ + '"' }) -join ',') + ']'
        $env:FAKE_PREFLIGHT_CARGO = ''
        if ($ExtraEnv) { foreach ($k in $ExtraEnv.Keys) { Set-Item "env:$k" $ExtraEnv[$k] } }
        $a = @('-NoProfile', '-File', (Join-Path $repo 'scripts/autodev/autodev.ps1'),
            '-CodexCmd', $FakeCodex, '-ClaudeCmd', $FakeClaude, '-LogRoot', $logs, '-StateRoot', $dstate,
            '-MaxCycles', [string]$Max)
        $ErrorActionPreference = 'Continue'
        $console = & $Host_ @a 2>&1 | Out-String
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        $summary = ''
        $sm = Get-ChildItem -Recurse -Filter summary.md -Path $logs -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($sm) { $summary = [IO.File]::ReadAllText($sm.FullName, [Text.Encoding]::UTF8) }
        $text = $summary + $console
        $ok = ($code -eq $Expect) -and ($Contains -eq '' -or $text.Contains($Contains))
        if ($ok) { Write-Host "PASS $Name" } else {
            Write-Host "FAIL $Name (exit $code, expected $Expect; want '$Contains')"
            Write-Host $text
            $script:failed++
        }
        $metadata = ''
        $metaFile = Join-Path $dstate 'git-meta.txt'
        if (Test-Path -LiteralPath $metaFile) { $metadata = [IO.File]::ReadAllText($metaFile, [Text.Encoding]::UTF8) }
        return @{ State = $state; Text = $text; Metadata = $metadata }
    } finally { Pop-Location }
}
function Get-Count($r, [string]$Who) {
    $f = Join-Path $r.State "$Who-count.txt"
    if (Test-Path $f) { return [int](Get-Content $f) } else { return 0 }
}
function Assert-That([bool]$Cond, [string]$What) {
    if ($Cond) { Write-Host "  ok  $What" } else { Write-Host "  FAIL $What"; $script:failed++ }
}

$r = Invoke-Case 'ordinary-meta-happy' @(@{ status = 'queue_empty'; reason = 'empty' }) @() 0 '队列耗尽'
Assert-That (@($r.Metadata -split "`n" | Where-Object { $_ -match '^config ' }).Count -eq 1) 'ordinary repo: shared/current config fingerprint is recorded once'
$r = Invoke-Case 'ordinary-config-worktree' @(@{ status = 'queue_empty'; gitmeta = 'common/config.worktree' }) @() 2 '驱动不再运行 Git'
$r = Invoke-Case 'linked-happy' @(@{ status = 'queue_empty'; reason = 'empty' }) @() 0 '队列耗尽' -Linked
foreach ($path in @('common/config', 'common/config.worktree', 'common/hooks/autodev-test', 'common/info/exclude',
        'worktree/config', 'worktree/config.worktree', 'worktree/hooks/autodev-test', 'worktree/info/exclude')) {
    $name = 'linked-meta-' + ($path -replace '/', '-')
    $r = Invoke-Case $name @(@{ status = 'queue_empty'; reason = 'empty'; gitmeta = $path }) @() 2 '驱动不再运行 Git' -Linked
    Assert-That ($r.Text.Contains('?（.git 配置被改，未运行 Git）')) "${name}: summary does not invoke Git after tampering"
    Assert-That ((Get-Count $r 'claude') -eq 0) "${name}: no review after tampering"
}

if (-not $GitMetaOnly) {
$r = Invoke-Case 'happy' @(
    @{ status = 'done'; commit = 'notes.md' },
    @{ status = 'done'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'queue_empty'; commit = 'plan.md'; reason = 'empty' }) @('pass', 'pass') 0 '队列耗尽'
Assert-That ((Get-Count $r 'claude') -eq 2) 'happy: security review + final review = 2 claude calls'

$r = Invoke-Case 'protected' @(@{ status = 'done'; commit = 'AGENTS.md' }) @() 2 'AGENTS'
$r = Invoke-Case 'protected-lock' @(@{ status = 'done'; commit = 'Cargo.lock' }) @() 2 '保护文件'

$r = Invoke-Case 'block-fix' @(
    @{ status = 'done'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'fixed'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'queue_empty'; reason = 'empty' }) @('R9', 'pass') 0 '队列耗尽'
Assert-That ((Test-Path (Join-Path $r.State 'prompt-1.txt')) -and [IO.File]::ReadAllText((Join-Path $r.State 'prompt-1.txt'), [Text.Encoding]::UTF8).Contains('[R9]')) 'block-fix: finding R9 passed to the fix cycle'
Assert-That ((Get-Count $r 'claude') -eq 2) 'block-fix: review then re-review = 2 claude calls'

$r = Invoke-Case 'block-persist' @(
    @{ status = 'done'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'fixed'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'fixed'; commit = 'crates/soul-store/a.rs' }) @('R1', 'R2', 'R3') 2 '仍阻塞'

$r = Invoke-Case 'fix-wrong-status' @(
    @{ status = 'done'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'done'; commit = 'notes.md' }) @('R1') 2 '待修评审发现'

$r = Invoke-Case 'dirty-start' @(@{ status = 'queue_empty' }) @() 3 '未提交改动' { param($repo) Set-Content (Join-Path $repo 'x.txt') 'x' }
$r = Invoke-Case 'dirty-after' @(@{ status = 'done'; commit = 'notes.md'; dirty = $true }) @() 2 '工作树不干净'
$r = Invoke-Case 'no-commit' @(@{ status = 'done' }) @() 2 '没有新提交'
$r = Invoke-Case 'hard-stop' @(@{ status = 'hard_stop'; reason = 'boom' }) @() 2 'Codex 硬停'
$r = Invoke-Case 'skip-streak' @(
    @{ status = 'skipped'; commit = 'notes.md' }, @{ status = 'skipped'; commit = 'notes.md' },
    @{ status = 'skipped'; commit = 'notes.md' }) @('pass') 2 '连续 3 个周期跳过'
$r = Invoke-Case 'preflight-cargo' @(@{ status = 'queue_empty' }) @() 3 'AllowCargoHome' $null @{ FAKE_PREFLIGHT_CARGO = '1' }
$r = Invoke-Case 'lock-held' @(@{ status = 'queue_empty' }) @() 3 '已有 autodev 在运行' {
    param($repo, $logs, $dstate)
    $script:HeldLock = [IO.File]::Open((Join-Path $dstate 'autodev.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
}
$script:HeldLock.Dispose()

$r = Invoke-Case 'protected-rename' @(@{ status = 'done'; rename = 'Cargo.lock' }) @() 2 '保护文件：Cargo.lock' {
    param($repo) Set-Content (Join-Path $repo 'Cargo.lock') 'a'; & git add -A | Out-Null; & git commit -q -m lock | Out-Null
}
$r = Invoke-Case 'protected-driver-prompt' @(@{ status = 'done'; commit = 'scripts/autodev/cycle-prompt.md' }) @() 2 'scripts/autodev'
$r = Invoke-Case 'protected-claude-md'@(@{ status = 'done'; commit = 'docs/CLAUDE.md' }) @() 2 '保护文件'
$r = Invoke-Case 'skip-worktree' @(@{ status = 'done'; commit = 'notes.md'; skipworktree = 'README.md' }) @() 2 'skip-worktree'
$r = Invoke-Case 'git-config' @(@{ status = 'done'; commit = 'notes.md'; gitconfig = $true }) @() 2 '.git/config'
$r = Invoke-Case 'ignored-claude-settings' @(@{ status = 'done'; commit = 'notes.md'; ignoredfile = '.claude/settings.local.json' }) @() 2 '.claude' {
    param($repo) Set-Content (Join-Path $repo '.gitignore') '.claude/settings.local.json'; & git add -A | Out-Null; & git commit -q -m ignore | Out-Null
}
$r = Invoke-Case 'pending-at-limit' @(@{ status = 'done'; commit = 'crates/soul-store/a.rs' }) @('R7', 'pass') 2 '评审阻塞未修完' -Max 1
Assert-That ((Get-Count $r 'claude') -eq 1) 'pending-at-limit: no final review over a blocked range'
$r = Invoke-Case 'carryover' @(
    @{ status = 'fixed'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'queue_empty'; reason = 'empty' }) @('R4', 'pass') 0 '队列耗尽' {
    param($repo, $logs, $dstate)
    $base = (& git rev-parse HEAD)
    Set-Content (Join-Path $repo 'unreviewed.md') 'u'; & git add -A | Out-Null; & git commit -q -m unreviewed | Out-Null
    [IO.File]::WriteAllText((Join-Path $dstate 'review-base-work.txt'), $base)
}
Assert-That ([IO.File]::ReadAllText((Join-Path $r.State 'prompt-0.txt'), [Text.Encoding]::UTF8).Contains('[R4]')) 'carryover: unreviewed commits from last run are reviewed first and R4 goes to cycle 1'
$carrySetup = {
    param($repo, $logs, $dstate)
    $base = (& git rev-parse HEAD)
    Set-Content (Join-Path $repo 'unreviewed.md') 'u'; & git add -A | Out-Null; & git commit -q -m unreviewed | Out-Null
    [IO.File]::WriteAllText((Join-Path $dstate 'review-base-work.txt'), $base)
}
$r = Invoke-Case 'carryover-persist' @(
    @{ status = 'fixed'; commit = 'crates/soul-store/a.rs' },
    @{ status = 'fixed'; commit = 'crates/soul-store/a.rs' }) @('R1', 'R2', 'R3') 2 '仍阻塞' $carrySetup
Assert-That ((Get-Count $r 'codex') -eq 2) 'carryover-persist: 2 fix cycles after a blocked carry-over review, then stop'
$r = Invoke-Case 'base-not-ancestor' @(@{ status = 'queue_empty' }) @() 3 '不是当前 HEAD 的祖先' {
    param($repo, $logs, $dstate)
    [IO.File]::WriteAllText((Join-Path $dstate 'review-base-work.txt'), '0123456789abcdef0123456789abcdef01234567')
}
$r = Invoke-Case 'git-meta-between-runs' @(@{ status = 'queue_empty' }) @() 3 '与上次运行结束时不同' {
    param($repo, $logs, $dstate)
    [IO.File]::WriteAllText((Join-Path $dstate 'git-meta.txt'), 'config 0000')
}
$r = Invoke-Case 'final-review-only' @(
    @{ status = 'done'; commit = 'notes.md' },
    @{ status = 'queue_empty'; reason = 'empty' }) @('pass') 0 '队列耗尽'
Assert-That ((Get-Count $r 'claude') -eq 1) 'final-review-only: non-security commits still get one final review'
$r = Invoke-Case 'final-review-block' @(
    @{ status = 'done'; commit = 'notes.md' },
    @{ status = 'queue_empty'; reason = 'empty' }) @('R5') 2 '收尾评审阻塞'
}

$tempBase = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
if (-not ([IO.Path]::GetFullPath($Root).StartsWith($tempBase, [StringComparison]::OrdinalIgnoreCase))) { throw 'Test cleanup escaped temp directory' }
Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue
if ($failed -gt 0) { Write-Host "$failed failure(s)"; exit 1 }
Write-Host 'all autodev tests passed'
exit 0
