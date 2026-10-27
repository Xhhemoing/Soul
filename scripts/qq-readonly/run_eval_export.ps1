$ErrorActionPreference = 'Stop'
# Fixed source selection is the same private configuration as the existing preview.
# This entry has no account/group discovery or credential logging.
Set-StrictMode -Version Latest
if ($args.Count -ne 1) { throw 'OUTPUT_ARGUMENT_REQUIRED' }
$outputPath = [IO.Path]::GetFullPath([string]$args[0])
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..')) + [IO.Path]::DirectorySeparatorChar
if ($outputPath.StartsWith($projectRoot, [StringComparison]::OrdinalIgnoreCase) -or
    (Test-Path -LiteralPath $outputPath) -or !(Test-Path -LiteralPath ([IO.Path]::GetDirectoryName($outputPath)))) {
    throw 'OUTPUT_SCOPE_INVALID'
}
$localRoot = 'E:/SoulFeedback/s1-replay-intake-20261024'
$targets = Get-Content -LiteralPath (Join-Path $localRoot 'runtime-paths-local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$scope = Get-Content -LiteralPath (Join-Path $localRoot 'candidate-reader-config-01.json') -Raw -Encoding UTF8 | ConvertFrom-Json
Import-Module (Join-Path $PSScriptRoot 'QQReadOnlyPreparation.psm1') -Force
$state = @{ Exit = -1; Summary = $null; Cleanup = $true; Failure = $null }
$adapterPath = Join-Path $PSScriptRoot 'eval_export.py'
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
        foreach ($argument in @('-B', $adapterPath, '--out', $outputPath)) { $start.ArgumentList.Add($argument) }
        $child = [Diagnostics.Process]::Start($start)
        $state.Cleanup = $false
        $stdout = $child.StandardOutput.ReadToEndAsync()
        $stderr = $child.StandardError.ReadToEndAsync()
        $child.StandardInput.WriteLine((@{ key = $key } | ConvertTo-Json -Compress))
        $child.StandardInput.Close()
        $key = $null
        if (!$child.WaitForExit(180000)) { throw 'EXPORT_TIMEOUT' }
        $state.Exit = $child.ExitCode
        $raw = $stdout.GetAwaiter().GetResult()
        $discarded = $stderr.GetAwaiter().GetResult()
        if ($state.Exit -eq 0 -and $discarded.Length -eq 0) {
            $summary = $raw | ConvertFrom-Json
            $names = @($summary.PSObject.Properties.Name | Sort-Object)
            if (($names -join ',') -cne 'conversations,emitted,source_rows') { throw 'INVALID_SUMMARY' }
            foreach ($name in $names) {
                if ($summary.$name -isnot [long] -and $summary.$name -isnot [int]) { throw 'INVALID_SUMMARY' }
                if ($summary.$name -lt 0 -or $summary.$name -gt 100000) { throw 'INVALID_SUMMARY' }
            }
            $state.Summary = $summary
        } elseif ($state.Exit -ne 0) {
            $failure = $raw | ConvertFrom-Json
            $encoded = $failure | ConvertTo-Json -Compress
            if ($encoded -cmatch '^\{"failure":"EVAL_EXPORT_FAILED","stage":"[a-z_]{1,32}","reader_stage":"[a-z_]{1,32}","code":"[A-Z_]{1,40}"\}$') {
                $state.Failure = $failure
            }
        }
        $raw = $null
        $discarded = $null
    } finally {
        $key = $null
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
$result = @{ preparation = $outcome.Code; exit_code = $state.Exit;
    cleanup_confirmed = $state.Cleanup; counts = $state.Summary; failure = $state.Failure }
$result | ConvertTo-Json -Depth 4 -Compress
if ($outcome.Code -cne 'CONSUMED' -or $state.Exit -ne 0 -or !$state.Cleanup -or $null -eq $state.Summary) { exit 1 }
exit 0
