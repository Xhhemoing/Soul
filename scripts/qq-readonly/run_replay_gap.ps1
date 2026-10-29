$ErrorActionPreference = 'Stop'
# Positional: export, replay, group, self UIN, start, end, typed partitions JSON, out.
# Run with pwsh. This reuses the existing preparation and fixed private config.
Set-StrictMode -Version Latest

function Assert-ReplayLocalPaths {
    param(
        [string[]]$Paths,
        [scriptblock]$DriveQuery = { param($root) ([IO.DriveInfo]::new($root)).DriveType },
        [scriptblock]$AttributeQuery = { param($path) [IO.File]::GetAttributes($path) }
    )
    # Validate every lexical name, then every volume, before the first probe.
    $names = @(
        foreach ($path in $Paths) {
            $name = $path.Replace('/', '\')
            if ($name -cnotmatch '^[A-Za-z]:\\') { throw 'PATH_REFUSED' }
            $parts = $name.Substring(3).Split('\')
            foreach ($part in $parts) {
                if ($part.Length -eq 0 -or $part -cin @('.', '..') -or $part.EndsWith(' ') -or $part.EndsWith('.') -or
                    $part -match '[<>:"|?*\x00-\x1f]' -or $part -match '^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$') { throw 'PATH_REFUSED' }
            }
            $name.Substring(0, 1).ToUpperInvariant() + $name.Substring(1)
        }
    )
    foreach ($root in @($names | ForEach-Object { $_.Substring(0, 3) } | Select-Object -Unique)) {
        if ([int](& $DriveQuery $root) -ne 3) { throw 'PATH_REFUSED' }
    }
    for ($index = 0; $index -lt $names.Count; $index++) {
        $name = $names[$index]
        $root = $name.Substring(0, 3)
        $parts = $name.Substring(3).Split('\')
        # Root first: never inspect a child beneath an unverified parent.
        $ancestors = @($root)
        for ($stop = 1; $stop -le $parts.Count; $stop++) {
            $ancestors += $root + ($parts[0..($stop - 1)] -join '\')
        }
        for ($position = 0; $position -lt $ancestors.Count; $position++) {
            try { $attributes = & $AttributeQuery $ancestors[$position] }
            catch [IO.FileNotFoundException] {
                if ($index -eq 2 -and $position -eq $ancestors.Count - 1) { continue }
                throw 'PATH_REFUSED'
            }
            if (([int]$attributes -band [int][IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'PATH_REFUSED' }
        }
    }
    return $names
}

$state = @{ Exit = -1; Cases = $null; Cleanup = $true }
$preparation = 'SCAN_FAILED'
try {
    if ($args.Count -ne 8) { throw 'ARGUMENTS_INVALID' }
    $exportPath, $replayPath = [string]$args[0], [string]$args[1]
    $group, $selfUin = [string]$args[2], [string]$args[3]
    $windowStart, $windowEnd = [string]$args[4], [string]$args[5]
    $partitions = ConvertFrom-Json -InputObject ([string]$args[6]) -NoEnumerate
    if ($partitions -isnot [array] -or $partitions.Count -lt 1 -or $partitions.Count -gt 32) { throw 'PARTITIONS_INVALID' }
    foreach ($partition in $partitions) {
        if ($partition -isnot [string] -or $partition -cnotmatch '^(integer:-?(0|[1-9][0-9]{0,18})|text:[0-9]{1,64})$') { throw 'PARTITIONS_INVALID' }
    }
    if ($group -cnotmatch '^[1-9][0-9]*$' -or $selfUin -cnotmatch '^[1-9][0-9]*$' -or
        $windowStart -cnotmatch '^[1-9][0-9]*$' -or $windowEnd -cnotmatch '^[1-9][0-9]*$') { throw 'ARGUMENTS_INVALID' }
    $safePaths = @(Assert-ReplayLocalPaths -Paths @($exportPath, $replayPath, [string]$args[7]))
    $exportPath, $replayPath, $outputPath = $safePaths[0], $safePaths[1], $safePaths[2]
    $projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..')) + [IO.Path]::DirectorySeparatorChar
    if ($outputPath.StartsWith($projectRoot, [StringComparison]::OrdinalIgnoreCase) -or
        (Test-Path -LiteralPath $outputPath) -or !(Test-Path -LiteralPath ([IO.Path]::GetDirectoryName($outputPath)))) { throw 'OUTPUT_SCOPE_INVALID' }
    $localRoot = 'E:/SoulFeedback/s1-replay-intake-20261024'
    $targets = Get-Content -LiteralPath (Join-Path $localRoot 'runtime-paths-local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $scope = Get-Content -LiteralPath (Join-Path $localRoot 'candidate-reader-config-01.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    Import-Module (Join-Path $PSScriptRoot 'QQReadOnlyPreparation.psm1') -Force
    $adapterPath = Join-Path $PSScriptRoot 'replay_gap_online.py'
    $consumer = [Action[string]] {
        param([string]$key)
        $child = $null
        try {
            $start = [Diagnostics.ProcessStartInfo]::new()
            $start.FileName = $targets.python_path
            $start.UseShellExecute = $false
            $start.CreateNoWindow = $true
            $start.RedirectStandardInput = $true
            $start.RedirectStandardOutput = $true
            $start.RedirectStandardError = $true
            $start.StandardInputEncoding = [Text.UTF8Encoding]::new($false)
            $start.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
            $start.StandardErrorEncoding = [Text.UTF8Encoding]::new($false)
            foreach ($argument in @('-B', $adapterPath, 'online', '--export', $exportPath, '--replay', $replayPath,
                    '--group', $group, '--self-uin', $selfUin, '--start', $windowStart, '--end', $windowEnd, '--out', $outputPath)) {
                $start.ArgumentList.Add($argument)
            }
            foreach ($partition in $partitions) {
                $start.ArgumentList.Add('--partition')
                $start.ArgumentList.Add($partition)
            }
            $child = [Diagnostics.Process]::Start($start)
            $state.Cleanup = $false
            $stdout = $child.StandardOutput.ReadToEndAsync()
            $stderr = $child.StandardError.ReadToEndAsync()
            $child.StandardInput.WriteLine((@{ key = $key } | ConvertTo-Json -Compress))
            $child.StandardInput.Close()
            $key = $null
            if (!$child.WaitForExit(180000)) { throw 'DIAGNOSTIC_TIMEOUT' }
            $state.Exit = $child.ExitCode
            $raw = $stdout.GetAwaiter().GetResult()
            $discarded = $stderr.GetAwaiter().GetResult()
            if ($state.Exit -eq 0 -and $discarded.Length -eq 0) {
                $summary = $raw | ConvertFrom-Json
                $names = @($summary.PSObject.Properties.Name | Sort-Object)
                if (($names -join ',') -cne 'cases,status' -or $summary.status -cne 'DIAGNOSTIC_OK' -or
                    ($summary.cases -isnot [long] -and $summary.cases -isnot [int]) -or
                    $summary.cases -lt 1 -or $summary.cases -gt 100000) { throw 'INVALID_SUMMARY' }
                $state.Cases = $summary.cases
            }
        } finally {
            $key = $null
            $raw = $null
            $discarded = $null
            if ($null -ne $child) {
                try {
                    if (!$child.HasExited) { $child.Kill($true) }
                    $state.Cleanup = $child.WaitForExit(5000)
                } finally { $child.Dispose() }
            }
        }
    }.GetNewClosure()
    $outcome = Invoke-QQReadOnlyPreparation -QQExePath $targets.qq_exe_path `
        -EncryptedDatabasePath (Join-Path $scope.raw_dir 'nt_msg.db') -Consumer $consumer -TimeoutSeconds 45
    $consumer = $null
    if ($outcome.Code -cin @('CONSUMED', 'KEY_NOT_FOUND', 'SCAN_LIMIT', 'TARGET_CHANGED', 'ACCESS_DENIED',
            'SOURCE_INVALID', 'CONSUMER_FAILED', 'SCAN_FAILED', 'READ_FAILED', 'QUERY_FAILED', 'UNSUPPORTED_PLATFORM',
            'TARGET_NOT_RUNNING', 'TARGET_AMBIGUOUS')) { $preparation = $outcome.Code }
} catch {
    # Never echo source/driver/child exceptions, identifiers, keys or paths.
} finally { $consumer = $null }
$success = $preparation -ceq 'CONSUMED' -and $state.Exit -eq 0 -and $state.Cleanup -and $null -ne $state.Cases
$status = 'DIAGNOSTIC_FAILED'
if ($success) { $status = 'DIAGNOSTIC_OK' }
@{ status = $status; preparation = $preparation; exit_code = $state.Exit;
    cleanup_confirmed = $state.Cleanup; cases = $state.Cases } | ConvertTo-Json -Compress
if (!$success) { exit 1 }
exit 0
