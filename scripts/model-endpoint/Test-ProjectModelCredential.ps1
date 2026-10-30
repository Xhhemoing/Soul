$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

function Assert-Synthetic([bool]$Condition, [string]$Code) {
    if (-not $Condition) { throw $Code }
}

if ($args.Count -eq 0) {
    $shell = (Get-Process -Id $PID).Path
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $shell
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.Arguments = '-NoProfile -NonInteractive -File "' + $PSCommandPath + '" -Inner'
    # Never read an inherited real key to compare parent state. The isolated
    # inner test sees only these synthetic stale-environment sentinels.
    $start.EnvironmentVariables['XHH_API_KEY'] = 'synthetic-old-environment-value'
    $start.EnvironmentVariables['XHH_API_BASE'] = 'synthetic-old-endpoint'
    $start.EnvironmentVariables['SOUL_CREDENTIAL_SOURCE'] = 'synthetic-old-source'
    $child = New-Object Diagnostics.Process
    $child.StartInfo = $start
    try {
        $null = $child.Start()
        $stdoutTask = $child.StandardOutput.ReadToEndAsync()
        $stderrTask = $child.StandardError.ReadToEndAsync()
        $child.WaitForExit()
        $captured = $stdoutTask.GetAwaiter().GetResult() -split '\r?\n'
        $innerError = $stderrTask.GetAwaiter().GetResult()
        if ($child.ExitCode -ne 0 -and $innerError.Contains('INVALID_ORIGIN_ACCEPTED')) { throw 'INVALID_ORIGIN_ACCEPTED' }
        Assert-Synthetic ($child.ExitCode -eq 0) 'INNER_SYNTHETIC_TEST_FAILED'
    } finally { $child.Dispose() }
    Assert-Synthetic ([bool]($captured -match '^CHILD_METADATA:')) 'CHILD_STDOUT_NOT_VISIBLE'
    $outBurst = @($captured | Where-Object { $_ -like 'SOUL_STDOUT_BURST:*' })
    $errorLines = $innerError -split '\r?\n'
    $errBurst = @($errorLines | Where-Object { $_ -like 'SOUL_STDERR_BURST:*' })
    Assert-Synthetic ($outBurst.Count -eq 256 -and $errBurst.Count -eq 256) 'DUAL_STREAM_OUTPUT_INCOMPLETE'
    Assert-Synthetic (-not [bool]($captured -match '^SOUL_STDERR_BURST:')) 'STDERR_MERGED_INTO_STDOUT'
    Assert-Synthetic (-not [bool]($errorLines -match '^SOUL_STDOUT_BURST:')) 'STDOUT_MERGED_INTO_STDERR'
    for ($index = 0; $index -lt 256; $index++) {
        Assert-Synthetic ($outBurst[$index] -ceq ('SOUL_STDOUT_BURST:' + $index.ToString('D4') + ':' + ('O' * 2048))) 'STDOUT_BURST_CORRUPTED'
        Assert-Synthetic ($errBurst[$index] -ceq ('SOUL_STDERR_BURST:' + $index.ToString('D4') + ':' + ('E' * 2048))) 'STDERR_BURST_CORRUPTED'
    }
    Write-Output 'PASS: child progress remains visible in redirected terminal output.'
    Write-Output 'PASS: concurrent stdout/stderr each exceed 512 KiB, remain separate and complete; child exit 7 preserved.'
    Write-Output ($captured | Where-Object { $_ -like 'PASS:*' })
    exit 0
}
Assert-Synthetic ($args.Count -eq 1 -and $args[0] -eq '-Inner') 'INVALID_TEST_ARGUMENTS'

$modulePath = Join-Path $PSScriptRoot 'ProjectModelCredential.psm1'
Assert-Synthetic (Test-Path -LiteralPath $modulePath) 'RED_CREDENTIAL_MODULE_MISSING'
Import-Module $modulePath -Force
$module = Get-Module ProjectModelCredential
$target = 'Soul/Xhhemoing-Soul/test/' + [Guid]::NewGuid().ToString('D')
# Private test scope only. Public commands cannot select a different target.
& $module { param($TestTarget) $script:CredentialTarget = $TestTarget } $target
$syntheticKey = 'synthetic-' + [Guid]::NewGuid().ToString('N')
$secure = ConvertTo-SecureString $syntheticKey -AsPlainText -Force
$endpoint = 'https://' + 'api.xhh.cloudns.be' + '/v1'
$created = $false
$parentBefore = @{}
foreach ($name in @('XHH_API_KEY', 'XHH_API_BASE', 'SOUL_CREDENTIAL_SOURCE')) {
    # Process state is compared only in memory; no actual values are printed.
    $parentBefore[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

try {
    $saved = @(Set-SoulProjectModelCredential -Key $secure -Endpoint $endpoint)
    $created = $true
    $info = Get-SoulProjectModelCredentialInfo
    Assert-Synthetic ($info.Readable -and $info.Endpoint -eq $endpoint) 'STORE_INFO_FAILED'
    $serialized = ConvertTo-Json -InputObject @($saved + @($info)) -Compress
    Assert-Synthetic (-not $serialized.Contains($syntheticKey)) 'METADATA_LEAKED_SECRET'

    $same = & $module {
        param($Expected)
        $item = Get-SoulCredentialRecord
        $left = [IntPtr]::Zero
        $right = [IntPtr]::Zero
        try {
            $left = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Expected)
            $right = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($item.Key)
            $size = [Runtime.InteropServices.Marshal]::ReadInt32($left, -4)
            if ($size -ne [Runtime.InteropServices.Marshal]::ReadInt32($right, -4)) { return $false }
            for ($i = 0; $i -lt $size; $i++) {
                if ([Runtime.InteropServices.Marshal]::ReadByte($left, $i) -ne [Runtime.InteropServices.Marshal]::ReadByte($right, $i)) { return $false }
            }
            return $true
        } finally {
            if ($left -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($left) }
            if ($right -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($right) }
            $item.Dispose()
        }
    } $secure
    Assert-Synthetic $same 'NATIVE_ROUNDTRIP_MISMATCH'

    $sha = [Security.Cryptography.SHA256]::Create()
    try { $digest = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($syntheticKey))).Replace('-', '') }
    finally { $sha.Dispose() }
    $currentShell = (Get-Process -Id $PID).Path
    $arguments = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
        (Join-Path $PSScriptRoot 'Test-ProjectModelChild.ps1'), '-ExpectedDigest', $digest,
        '-ExpectedEndpoint', $endpoint, '-ExpectedSource', ('WindowsCredentialManager:' + $target),
        '-ProbeArgument', 'space quote" and trailing\')
    Assert-Synthetic (-not (($arguments -join ' ').Contains($syntheticKey))) 'KEY_ENTERED_CHILD_ARGUMENTS'
    $exitCode = Invoke-SoulProjectModelCommand -FilePath $currentShell -ArgumentList $arguments
    Assert-Synthetic ($exitCode -eq 17) 'CHILD_ENVIRONMENT_MISMATCH'
    $burstExit = Invoke-SoulProjectModelCommand -FilePath $currentShell -ArgumentList ($arguments + @('-Burst', 'yes'))
    Assert-Synthetic ($burstExit -eq 7) 'BURST_CHILD_EXIT_CODE_CHANGED'
    foreach ($name in $parentBefore.Keys) {
        Assert-Synthetic ([Environment]::GetEnvironmentVariable($name, 'Process') -ceq $parentBefore[$name]) 'PARENT_ENVIRONMENT_CHANGED'
    }

    $badEndpoints = @(Get-Content -LiteralPath (Join-Path $PSScriptRoot 'fixtures/endpoint-cases.json') -Raw -Encoding UTF8 | ConvertFrom-Json)
    Assert-Synthetic ($badEndpoints.Count -eq 8) 'ENDPOINT_FIXTURE_INCOMPLETE'
    foreach ($bad in $badEndpoints) {
        $refused = $false
        try { $null = Set-SoulProjectModelCredential -Key $secure -Endpoint $bad }
        catch { $refused = $_.Exception.Message.Contains('INVALID_ENDPOINT') }
        Assert-Synthetic $refused 'INVALID_ORIGIN_ACCEPTED'
    }
    & $module { [SoulProjectCredential.Native]::DeleteSynthetic($script:CredentialTarget) }
    $created = $false
    $missing = $false
    try { $null = Invoke-SoulProjectModelCommand -FilePath $currentShell -ArgumentList @('-NoProfile', '-Command', 'exit 97') }
    catch { $missing = $_.Exception.Message.Contains('CREDENTIAL_NOT_FOUND') }
    Assert-Synthetic $missing 'MISSING_CREDENTIAL_DID_NOT_STOP'
    Write-Output 'PASS: native roundtrip, metadata privacy, child environment/arguments, parent unchanged, origin refusal, missing item.'
} finally {
    if ($created) { & $module { [SoulProjectCredential.Native]::DeleteSynthetic($script:CredentialTarget) } }
    $secure.Dispose()
    $syntheticKey = $null
    Remove-Module ProjectModelCredential
}
