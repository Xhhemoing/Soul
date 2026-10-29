$ErrorActionPreference = 'Stop'
# Deliberately parse the small public argument set here: param must precede
# executable statements in PowerShell, while this entry requires Stop first.
function Get-AuthorOrigin([string]$Value) {
    $uri = $null
    if ([string]::IsNullOrWhiteSpace($Value) -or -not [Uri]::TryCreate($Value, [UriKind]::Absolute, [ref]$uri)) { throw 'INVALID_REAL_ORIGIN' }
    if ($uri.Scheme -ne 'https' -or -not $uri.Host -or $uri.UserInfo -or $uri.AbsolutePath -ne '/' -or $uri.Query -or $uri.Fragment -or $uri.Port -le 0) { throw 'INVALID_REAL_ORIGIN' }
    $canonical = $uri.GetLeftPart([UriPartial]::Authority)
    # Compare the original spelling too: Uri parsing alone can hide an empty
    # query, trailing slash, backslash, whitespace or a normalized path.
    if ($Value -ne $canonical -and (-not $uri.IsDefaultPort -or $Value -ne ($canonical + ':443'))) { throw 'INVALID_REAL_ORIGIN' }
    return $canonical
}
function Get-LocalHostOrigin([string]$Value) {
    $uri = $null
    if ([string]::IsNullOrWhiteSpace($Value) -or -not [Uri]::TryCreate($Value, [UriKind]::Absolute, [ref]$uri)) { throw 'INVALID_LOCAL_HOST' }
    if ($uri.Scheme -ne 'http' -or $uri.Host -ne '127.0.0.1' -or $uri.UserInfo -or $uri.AbsolutePath -ne '/' -or $uri.Query -or $uri.Fragment -or $uri.Port -le 0) { throw 'INVALID_LOCAL_HOST' }
    $canonical = "http://127.0.0.1:$($uri.Port)"
    # Preserve the old explicit positive-port rule and optional root slash;
    # reject alternative IPv4 spellings and ports with leading zeroes.
    if ($Value -ne $canonical -and $Value -ne ($canonical + '/')) { throw 'INVALID_LOCAL_HOST' }
    return $canonical
}
$options = @{ Group = ''; Requests = 1; KeyEnv = 'XHH_API_KEY'; Fake = $false }
try {
    for ($i = 0; $i -lt $args.Count; $i++) {
        $name = [string]$args[$i]
        if ($name -eq '-Fake') { $options.Fake = $true; continue }
        if ($name -notin @('-Group', '-Requests', '-KeyEnv', '-BudgetUsd', '-SourceRoot', '-Origin') -or $i + 1 -ge $args.Count) { throw 'INVALID_ARGUMENTS' }
        $options[$name.Substring(1)] = $args[++$i]
    }
    if ($options.Group -notin @('A', 'B')) { throw 'GROUP_MUST_BE_A_OR_B' }
    $requestCount = 0
    if (-not [int]::TryParse([string]$options.Requests, [ref]$requestCount) -or $requestCount -lt 1 -or $requestCount -gt 20) { throw 'REQUESTS_MUST_BE_1_TO_20' }
    if ($options.KeyEnv -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') { throw 'INVALID_KEY_ENV' }
    if ($options.Fake) {
        if ($options.ContainsKey('Origin')) { throw 'FAKE_MODE_CANNOT_CONFIGURE_REAL_ORIGIN' }
    } else {
        if (-not $options.ContainsKey('Origin')) { throw 'REAL_ORIGIN_REQUIRED' }
        $options.Origin = Get-AuthorOrigin ([string]$options.Origin)
    }
    # Check presence only. Never print, serialize, or pass the key as an argument.
    if (-not $options.Fake -and [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($options.KeyEnv))) { throw 'DESIGNATED_KEY_ENV_UNAVAILABLE' }
    $budget = 0.0
    if ($options.Group -eq 'A' -and -not $options.Fake) {
        if (-not $options.ContainsKey('BudgetUsd') -or -not [double]::TryParse([string]$options.BudgetUsd, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$budget) -or ([double]::IsNaN($budget) -or [double]::IsInfinity($budget)) -or $budget -le 0) { throw 'A_GROUP_POSITIVE_BUDGET_USD_REQUIRED' }
    }
    if ($options.Group -eq 'B' -and -not $options.Fake -and
        (-not $options.ContainsKey('SourceRoot') -or ([string]$options.SourceRoot -notmatch '^(?:[A-Za-z]:[\\/]|[\\/]{2}[^\\/]+[\\/][^\\/]+(?:[\\/]|$))') -or -not (Test-Path -LiteralPath $options.SourceRoot -PathType Container))) { throw 'B_GROUP_ABSOLUTE_SOURCE_ROOT_REQUIRED' }
} catch { Write-Output $_.Exception.Message; exit 1 }

$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$run = $null
$hostProcess = $null
$child = $null
$exitCode = 1
$failure = $null
$watch = [Diagnostics.Stopwatch]::StartNew()
function Write-NewJson([string]$Path, $Value) {
    $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $writer = [IO.StreamWriter]::new($stream, [Text.UTF8Encoding]::new($false)); $writer.WriteLine(($Value | ConvertTo-Json -Depth 12)); $writer.Dispose() } finally { $stream.Dispose() }
}
function Start-PrivateProcess([string]$File, [string[]]$Arguments, [bool]$WithKey = $false) {
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $File; $info.WorkingDirectory = $repo
    $info.UseShellExecute = $false; $info.CreateNoWindow = $true; $info.WindowStyle = 'Hidden'
    $info.RedirectStandardOutput = $true; $info.RedirectStandardError = $true
    # Do not pass unrelated credentials to Node, the source reader, or the host.
    $info.EnvironmentVariables.Clear()
    foreach ($name in @('PATH', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA')) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if ($null -ne $value) { $info.EnvironmentVariables[$name] = $value }
    }
    if ($WithKey) { $info.EnvironmentVariables[$options.KeyEnv] = [Environment]::GetEnvironmentVariable($options.KeyEnv) }
    # .NET Framework has no ArgumentList. Quote each argument for the Windows
    # native argv parser; no shell is involved and keys remain in the environment.
    $info.Arguments = (($Arguments | ForEach-Object {
        $escaped = [regex]::Replace($_, '(\\*)"', '$1$1\"')
        $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
        '"' + $escaped + '"'
    }) -join ' ')
    $process = [Diagnostics.Process]::Start($info)
    # Drain in memory; never write raw subprocess output or exceptions to disk.
    return @{ Process = $process; Out = $process.StandardOutput.ReadToEndAsync(); Err = $process.StandardError.ReadToEndAsync() }
}
function Stop-OwnProcessTree($Owned) {
    if ($Owned.Process.HasExited) { return }
    # taskkill is the Windows 5.1 equivalent of Kill(entireProcessTree: true).
    # Only the process created by this invocation and its descendants are scoped.
    $killer = Start-PrivateProcess (Join-Path $env:SystemRoot 'System32/taskkill.exe') @('/PID', [string]$Owned.Process.Id, '/T', '/F')
    if (-not $killer.Process.WaitForExit(30000)) { throw 'LOCAL_PROCESS_SETTLEMENT_UNKNOWN' }
    if ($killer.Process.ExitCode -ne 0) { throw 'LOCAL_PROCESS_SETTLEMENT_UNKNOWN' }
    if (-not $Owned.Process.WaitForExit(30000)) { throw 'LOCAL_PROCESS_SETTLEMENT_UNKNOWN' }
}
function Read-LocalFailure([string]$Url, [string]$Token) {
    # Framework HttpClient returns non-success statuses without PS7-only flags.
    # This is a single bounded loopback diagnostic, never a generation retry.
    Add-Type -AssemblyName System.Net.Http
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false; $handler.UseProxy = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(15)
    $client.MaxResponseContentBufferSize = 16384
    $response = $null
    try {
        $client.DefaultRequestHeaders.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $Token)
        $response = $client.GetAsync($Url).GetAwaiter().GetResult()
        if ([int]$response.StatusCode -eq 409) {
            $body = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
            if ($body.Length -le 16384) { return ($body | ConvertFrom-Json).explanation -eq 'the endpoint answered 401' }
        }
        return $false
    } finally {
        if ($response) { $response.Dispose() }
        $client.Dispose(); $handler.Dispose()
    }
}
function Wait-NewFile([string]$Path, $Process) {
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    while (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        if ($Process.HasExited -or [DateTime]::UtcNow -ge $deadline) { throw 'LOCAL_SERVICE_NOT_READY' }
        Start-Sleep -Milliseconds 100
    }
}
function Stop-OwnHost {
    if ($hostProcess -and -not $hostProcess.Process.HasExited) {
        $stop = Join-Path $run 'host-root/stop'
        if (-not (Test-Path -LiteralPath $stop)) { Set-Content -LiteralPath $stop -Value '' -Encoding UTF8 -NoNewline }
        if (-not $hostProcess.Process.WaitForExit(180000)) { throw 'HOST_SETTLEMENT_UNKNOWN' }
    }
    if ($hostProcess -and $hostProcess.Process.ExitCode -ne 0) { throw 'HOST_EXIT_FAILED' }
}
function Invoke-Viewer([string]$Route) {
    $uri = [Uri]$viewer.url
    if ($uri.Scheme -ne 'http' -or $uri.Host -ne '127.0.0.1' -or -not $uri.Fragment) { throw 'INVALID_VIEWER_ORIGIN' }
    $origin = $uri.GetLeftPart([UriPartial]::Authority)
    # Only existing authenticated loopback routes; never an upstream request.
    return Invoke-RestMethod -Uri ($origin + $Route) -Method Post -Headers @{ Authorization = 'Bearer ' + $uri.Fragment.Substring(1); Origin = $origin } -ContentType 'application/json' -Body '{}' -TimeoutSec 120
}
function Get-LocalSourcePaths([string]$Package, [string]$Example) {
    # Follow this repository's local workspace dependencies. A source-reader
    # build does not relink when only soul-runtime/HTTP host sources change.
    $packages = @{}
    foreach ($directory in Get-ChildItem -LiteralPath (Join-Path $repo 'crates') -Directory) {
        $manifestPath = Join-Path $directory.FullName 'Cargo.toml'
        if (-not (Test-Path -LiteralPath $manifestPath)) { continue }
        $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8
        $packageName = [regex]::Match($manifest, '(?m)^name\s*=\s*"([^"]+)"').Groups[1].Value
        $packages[$packageName] = @{ Directory = $directory.Name; Manifest = $manifest }
    }
    $pending = [Collections.Generic.Queue[string]]::new(); $pending.Enqueue($Package)
    $seen = [Collections.Generic.HashSet[string]]::new()
    $paths = [Collections.Generic.List[string]]::new()
    $paths.AddRange([string[]]@('Cargo.toml', 'Cargo.lock', 'rust-toolchain.toml', $Example))
    while ($pending.Count -gt 0) {
        $name = $pending.Dequeue()
        if (-not $seen.Add($name)) { continue }
        if (-not $packages.ContainsKey($name)) { throw 'GIT_INPUT_CHECK_FAILED' }
        $packageInfo = $packages[$name]; $prefix = 'crates/' + $packageInfo.Directory
        $paths.AddRange([string[]]@("$prefix/Cargo.toml", "$prefix/build.rs", ":(glob)$prefix/src/**"))
        # Repository assets embedded by production include_str! calls belong
        # to the same freshness check as their Rust source.
        switch ($name) {
            'soul-policy' { $paths.Add('fixtures/denylist/diagnostic_terms.txt') }
            'soul-schema' { $paths.Add(':(glob)docs/schemas/*.schema.json') }
            'soulcore' { $paths.AddRange([string[]]@('fixtures/import/soul-import-v1/three_partners.jsonl', 'fixtures/questionnaire/answers_basic.json')) }
            'soul-runtime' { $paths.Add('fixtures/import/soul-import-v1/valid_basic.jsonl') }
        }
        foreach ($dependency in [regex]::Matches($packageInfo.Manifest, '(?m)^([a-zA-Z0-9_-]+)\s*=\s*\{[^}\r\n]*workspace\s*=\s*true')) {
            $dependencyName = $dependency.Groups[1].Value
            if ($packages.ContainsKey($dependencyName)) { $pending.Enqueue($dependencyName) }
        }
    }
    return $paths.ToArray()
}
try {
    # Reuse repository output first, then this checkout's existing external target.
    $target = Join-Path $repo 'target'
    $previousTarget = 'E:/SoulSyntheticLab/project-reset-20261025/current-target'
    if (-not (Test-Path (Join-Path $target 'debug/examples/draft_http_lab.exe')) -and (Test-Path (Join-Path $previousTarget 'debug/examples/draft_http_lab.exe'))) { $target = $previousTarget }
    $hostExe = Join-Path $target 'debug/examples/draft_http_lab.exe'
    $sourceExe = Join-Path $target 'debug/examples/b_group_candidates.exe'
    $binaries = @($hostExe)
    if ($options.Group -eq 'B') { $binaries += $sourceExe }
    $build = "cargo build --locked --features local-validation --target-dir '$target' -p soul-api --example draft_http_lab -p soulcore --example b_group_candidates"
    foreach ($binary in $binaries) {
        $inputPaths = if ($binary -eq $sourceExe) { @(Get-LocalSourcePaths 'soulcore' 'crates/soulcore/examples/b_group_candidates.rs') } else { @(Get-LocalSourcePaths 'soul-api' 'crates/soul-api/examples/draft_http_lab.rs') }
        $tracked = @(& git -C $repo ls-files --cached --others --exclude-standard -- @inputPaths)
        if ($LASTEXITCODE -ne 0) { throw 'GIT_INPUT_CHECK_FAILED' }
        if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) { Write-Output $build; throw 'BINARY_MISSING_REBUILD_REQUIRED' }
        $built = (Get-Item -LiteralPath $binary).LastWriteTimeUtc
        # First compare actual source timestamps, then committed changes since build.
        foreach ($path in $tracked) {
            if (-not (Test-Path -LiteralPath (Join-Path $repo $path)) -or (Get-Item -LiteralPath (Join-Path $repo $path)).LastWriteTimeUtc -gt $built) { Write-Output $build; throw 'BINARY_STALE_REBUILD_REQUIRED' }
        }
        $commits = @(& git -C $repo log --format=%H ('--since=' + $built.ToString('o')) HEAD -- @inputPaths)
        if ($LASTEXITCODE -ne 0) { throw 'GIT_BUILD_HISTORY_CHECK_FAILED' }
        if ($commits.Count -gt 0) { Write-Output $build; throw 'BINARY_STALE_REBUILD_REQUIRED' }
    }
    $head = & git -C $repo rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'GIT_HEAD_CHECK_FAILED' }
    $parent = 'E:/SoulSyntheticLab/author-runs'
    if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Path $parent | Out-Null }
    $run = Join-Path $parent ((Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $run | Out-Null
    $hostRoot = Join-Path $run 'host-root'; $reportDir = Join-Path $run 'report'
    $metadata = Join-Path $run 'metadata.json'; $receipt = Join-Path $run 'receipt.json'
    foreach ($path in @($hostRoot, $reportDir, $metadata, $receipt)) { if (Test-Path -LiteralPath $path) { throw 'NEW_PATH_REQUIRED' } }
    $node = (Get-Command node -CommandType Application | Select-Object -First 1).Source
    if ($options.Group -eq 'A') {
        $hostArgs = @('--root', $hostRoot, '--serve-seconds', '3600')
        if (-not $options.Fake) { $hostArgs += @('--real', '--origin', $options.Origin, '--model', 'gpt-6.1-sol', '--timeout-secs', '120', '--key-env', $options.KeyEnv) }
        $hostProcess = Start-PrivateProcess $hostExe $hostArgs (-not $options.Fake)
        Wait-NewFile (Join-Path $hostRoot 'credentials.json') $hostProcess.Process
        Write-NewJson $metadata @{ group = 'A'; head = $head; mode = $(if ($options.Fake) { 'fake' } else { 'real' }); requests = $requestCount; budget_usd = $(if ($options.Fake) { $null } else { $budget }) }
        $cliArgs = @('--experimental-strip-types', (Join-Path $PSScriptRoot 'cli.ts'), '--credentials', (Join-Path $hostRoot 'credentials.json'), '--output', $reportDir, '--approve-synthetic-t3', '--max-requests', [string]$requestCount)
        if (-not $options.Fake) { $cliArgs += @('--real', '--budget-usd', $budget.ToString('R', [Globalization.CultureInfo]::InvariantCulture), '--accept-unknown-cost') }
        $child = Start-PrivateProcess $node $cliArgs
        if (-not $child.Process.WaitForExit(3500000)) { throw 'A_RUN_TIMEOUT' }
        $exitCode = $child.Process.ExitCode
        if (-not (Test-Path -LiteralPath (Join-Path $reportDir 'report.json'))) { throw 'A_REPORT_UNAVAILABLE' }
        # The existing A report contains synthetic material/drafts. Project only
        # fixed metadata into the receipt, never print those report bodies.
        $report = Get-Content -LiteralPath (Join-Path $reportDir 'report.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        $upstream401 = $false
        if ($exitCode -ne 0) {
            # The existing /result rejection preserves a fixed upstream status
            # explanation. Inspect it once, in memory, before stopping the host.
            $credentials = Get-Content -LiteralPath (Join-Path $hostRoot 'credentials.json') -Raw -Encoding UTF8 | ConvertFrom-Json
            $localOrigin = Get-LocalHostOrigin ([string]$credentials.endpoint)
            foreach ($row in $report.rows) {
                if ($row.operation.state -eq 'failed' -and $row.operation.operation_id -match '^[0-9a-f-]{36}$') {
                    try {
                        $upstream401 = Read-LocalFailure ($localOrigin + '/v1/lab/draft/operations/' + $row.operation.operation_id + '/result') $credentials.token
                    } catch { } # Preserve the original failed result, never retry generation.
                    break
                }
            }
            $credentials = $null
        }
        Stop-OwnHost
        $generated = @($report.rows | Where-Object { $_.actual_source -eq 'user_endpoint' -and -not $_.fallback -and $_.status -eq 'generated' }).Count
        $fallback = @($report.rows | Where-Object { $_.fallback -or $_.actual_source -eq 'tone_template' }).Count
        $sources = @($report.rows | Group-Object actual_source | ForEach-Object { @{ source = $(if ($_.Name) { $_.Name } else { 'unknown' }); count = $_.Count } })
        Write-NewJson $receipt @{ group = 'A'; mode = $report.run_mode; generated = $generated; fallback = $fallback; sources = $sources; usage = $report.usage_summary; elapsed_ms = $watch.ElapsedMilliseconds; exit_code = $exitCode }
        Write-Output "报告目录：$run"
        Write-Output "generated=$generated / fallback=$fallback / source=$(ConvertTo-Json -InputObject $sources -Compress)"
        Write-Output "usage已知覆盖=$($report.usage_summary.total_tokens.known_requests)/$($report.usage_summary.requests_considered) ($($report.usage_summary.total_tokens.coverage)); 耗时ms=$($watch.ElapsedMilliseconds)"
        if ($upstream401) { throw 'UPSTREAM_HTTP_401' }
        if ($exitCode -ne 0) { throw 'GENERATION_FAILED_STOPPED_NO_RETRY' }
    } else {
        New-Item -ItemType Directory -Path $reportDir | Out-Null
        $startArgs = @('--experimental-strip-types', (Join-Path $PSScriptRoot 'b-review-start.ts'), '--host-executable', $hostExe, '--host-root', $hostRoot, '--source-executable', $sourceExe, '--metadata', $metadata, '--receipt', $receipt)
        if ($options.Fake) { $startArgs += @('--fake', '--synthetic') }
        else { $startArgs += @('--real', '--source-root', $options.SourceRoot, '--origin', $options.Origin, '--model', 'gpt-6.1-sol', '--key-env', $options.KeyEnv) }
        $child = Start-PrivateProcess $node $startArgs (-not $options.Fake)
        Wait-NewFile $metadata $child.Process
        $viewer = Get-Content -LiteralPath $metadata -Raw -Encoding UTF8 | ConvertFrom-Json
        Write-Output 'B_REPLY_READY'
        Write-Output "报告目录：$run"
        if ($options.Fake) {
            # Self-test only starts synthetic review and closes using its existing API.
            $null = Invoke-Viewer '/api/close'
        } else {
            Start-Process -FilePath $viewer.url
            Write-Output '请在浏览器逐条预览、核对未知标识、单次批准并评分；完成后点关闭。运行错误会结束本次会话，请勿重新批准；模板回退仍按未生成评分。'
            $generationFailed = $false
            while (-not $child.Process.WaitForExit(500)) {
                if (Test-Path -LiteralPath $receipt) { break }
                try { $state = Invoke-Viewer '/api/generation/status' }
                catch {
                    # close writes its receipt before the viewer stops listening;
                    # host settlement can legitimately outlive that HTTP server.
                    if ((Test-Path -LiteralPath $receipt) -or $child.Process.HasExited) { break }
                    throw
                }
                if ($state.phase -eq 'error') { $generationFailed = $true; $null = Invoke-Viewer '/api/close'; break }
            }
        }
        if (-not $child.Process.WaitForExit(180000)) { throw 'REVIEW_SETTLEMENT_UNKNOWN' }
        $exitCode = $child.Process.ExitCode
        if ($exitCode -ne 0) {
            # The child emits only fixed classifications after viewer and host
            # settlement. Consume its output once; never expose arbitrary text.
            $childErrorLines = $child.Err.GetAwaiter().GetResult() -split '\r?\n'
            if ($childErrorLines -contains 'UPSTREAM_HTTP_401_WITH_SETTLEMENT_UNKNOWN') { throw 'UPSTREAM_HTTP_401_WITH_SETTLEMENT_UNKNOWN' }
            if ($childErrorLines -contains 'UPSTREAM_HTTP_401') { throw 'UPSTREAM_HTTP_401' }
            if ($childErrorLines -contains 'GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY') { throw 'GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY' }
            throw 'B_REVIEW_FAILED'
        }
        if ($generationFailed) { throw 'GENERATION_FAILED_STOPPED_NO_RETRY_STATUS_UNAVAILABLE' }
        if (-not (Test-Path -LiteralPath $receipt)) { throw 'B_RECEIPT_UNAVAILABLE' }
        $scores = Get-Content -LiteralPath $receipt -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($scores.group -ne 'B' -or $null -eq $scores.ratings -or ($options.Fake -and @($scores.ratings).Count -ne 0)) { throw 'B_RECEIPT_UNAVAILABLE' }
    }
} catch {
    $exitCode = 1
    # Only fixed local classifications escape. Never echo native/HTTP exception text.
    $allowed = @('BINARY_MISSING_REBUILD_REQUIRED', 'BINARY_STALE_REBUILD_REQUIRED', 'GIT_INPUT_CHECK_FAILED', 'GIT_BUILD_HISTORY_CHECK_FAILED', 'GIT_HEAD_CHECK_FAILED', 'NEW_PATH_REQUIRED', 'LOCAL_SERVICE_NOT_READY', 'HOST_SETTLEMENT_UNKNOWN', 'HOST_EXIT_FAILED', 'A_REPORT_UNAVAILABLE', 'A_RUN_TIMEOUT', 'INVALID_LOCAL_HOST', 'UPSTREAM_HTTP_401', 'UPSTREAM_HTTP_401_WITH_SETTLEMENT_UNKNOWN', 'GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY', 'GENERATION_FAILED_STOPPED_NO_RETRY', 'GENERATION_FAILED_STOPPED_NO_RETRY_STATUS_UNAVAILABLE', 'B_REVIEW_FAILED', 'B_RECEIPT_UNAVAILABLE', 'REVIEW_SETTLEMENT_UNKNOWN', 'INVALID_VIEWER_ORIGIN')
    $failure = if ($_.Exception.Message -in $allowed) { $_.Exception.Message } else { 'AUTHOR_RUN_FAILED' }
    Write-Output $failure
    if ($options.Fake) { Write-Output ('FAKE_FAILURE_LINE=' + $_.InvocationInfo.ScriptLineNumber + '; type=' + $_.Exception.GetType().Name) }
} finally {
    try {
        if ($options.Group -eq 'B' -and $child -and -not $child.Process.HasExited) {
            if (-not $viewer) {
                # Startup may finish just after the readiness deadline. It has
                # not published a browser or received any generation approval.
                $cleanupBy = [DateTime]::UtcNow.AddSeconds(35)
                while (-not $child.Process.HasExited -and -not (Test-Path -LiteralPath $metadata) -and [DateTime]::UtcNow -lt $cleanupBy) { Start-Sleep -Milliseconds 100 }
                if (Test-Path -LiteralPath $metadata) { $viewer = Get-Content -LiteralPath $metadata -Raw -Encoding UTF8 | ConvertFrom-Json }
            }
            if ($viewer) { try { $null = Invoke-Viewer '/api/close' } catch { } } # Already closing is normal.
            elseif (-not $child.Process.HasExited) {
                # No viewer was ever published: only terminate our own startup
                # tree, which cannot have received a draft approval.
                Stop-OwnProcessTree $child
            }
            if (-not $child.Process.WaitForExit(180000)) { throw 'REVIEW_SETTLEMENT_UNKNOWN' }
        }
        Stop-OwnHost
        if ($options.Group -eq 'A' -and $child -and -not $child.Process.HasExited -and -not $child.Process.WaitForExit(30000)) { Stop-OwnProcessTree $child; $child.Process.WaitForExit() }
    } catch { $exitCode = 1; Write-Output 'LOCAL_SETTLEMENT_FAILED_OR_UNKNOWN' }
    if ($run) {
        try { Write-NewJson (Join-Path $run 'completion.json') @{ group = $options.Group; head = $head; fake = [bool]$options.Fake; exit_code = $exitCode; failure = $failure; elapsed_ms = $watch.ElapsedMilliseconds } }
        catch { $exitCode = 1; Write-Output 'COMPLETION_RECORD_UNAVAILABLE' }
    }
}
exit $exitCode
