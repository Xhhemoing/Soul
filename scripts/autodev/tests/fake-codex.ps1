# Test double for `codex exec`. Steps come from $env:FAKE_STEPS (JSON array); state lives in $env:FAKE_STATE.
$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding $false
# The .cmd wrapper passes the raw argument line in FAKE_ARGS (PowerShell -File would treat -C/-m/- as its own parameters).
$raw = [string]$env:FAKE_ARGS
$out = [regex]::Match($raw, '(?:^|\s)-o\s+"?([^"\s]+)').Groups[1].Value
$schema = [regex]::Match($raw, '--output-schema\s+"?([^"\s]+)').Groups[1].Value
$prompt = [Console]::In.ReadToEnd()
$state = $env:FAKE_STATE
if ($schema -like '*preflight*') {
    $cargo = 0; if ($env:FAKE_PREFLIGHT_CARGO -eq '1') { $cargo = 101 }
    $pf = @{ git_write = @{ exit = 0; note = 'ok' }; cargo = @{ exit = $cargo; note = 'cargo' }
        pwsh = @{ exit = 0; note = '7.6' }; python = @{ exit = 0; note = '3.13' }; node = @{ exit = 0; note = '24' } }
    [IO.File]::WriteAllText($out, ($pf | ConvertTo-Json -Depth 5), $utf8)
    exit 0
}
$counter = Join-Path $state 'codex-count.txt'
$n = 0; if (Test-Path $counter) { $n = [int](Get-Content $counter) }
[IO.File]::WriteAllText($counter, [string]($n + 1))
[IO.File]::WriteAllText((Join-Path $state "prompt-$n.txt"), $prompt, $utf8)
# PS 5.1 emits a parsed JSON array as one object; piping through ForEach-Object enumerates it on 5.1 and 7.
$steps = @($env:FAKE_STEPS | ConvertFrom-Json | ForEach-Object { $_ })
if ($n -ge $steps.Count) { exit 9 }
$s = $steps[$n]
$commits = @()
if ($s.commit) {
    $p = Join-Path (Get-Location) $s.commit
    New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null
    Add-Content -LiteralPath $p -Value "change $n"
    & git add -A -- $s.commit | Out-Null
    & git commit -q -m "test: step $n" | Out-Null
    $commits = @((& git rev-parse HEAD))
}
if ($s.dirty) { Set-Content -LiteralPath (Join-Path (Get-Location) 'stray.txt') -Value 'x' }
# Evasion attempts the driver must catch.
if ($s.rename) {
    & git mv $s.rename 'renamed.md' | Out-Null
    & git commit -q -m "test: rename $n" | Out-Null
    $commits = @((& git rev-parse HEAD))
}
if ($s.skipworktree) {
    Add-Content -LiteralPath $s.skipworktree -Value 'hidden'
    & git update-index --skip-worktree -- $s.skipworktree | Out-Null
}
if ($s.gitconfig) { & git config autodev.test.evil 1 | Out-Null }
if ($s.gitmeta) {
    $parts = $s.gitmeta -split '/', 2
    $metaRoot = if ($parts[0] -eq 'common') { & git rev-parse --git-common-dir } else { & git rev-parse --absolute-git-dir }
    if ($LASTEXITCODE -ne 0) { throw 'git metadata directory lookup failed' }
    $target = Join-Path (Resolve-Path -LiteralPath $metaRoot).Path $parts[1]
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
    Add-Content -LiteralPath $target -Value '# synthetic metadata change' -Encoding UTF8
}
if ($s.ignoredfile) {
    New-Item -ItemType Directory -Force -Path (Split-Path $s.ignoredfile) | Out-Null
    Set-Content -LiteralPath $s.ignoredfile -Value '{"hooks":{}}'
}
$r = [ordered]@{ status = $s.status; item = "T$n"; commits = $commits; security_paths_touched = $false
    items_added = 0; summary = "step $n"; author_action = ''; reason = [string]$s.reason }
[IO.File]::WriteAllText($out, ($r | ConvertTo-Json -Depth 5), $utf8)
exit 0
