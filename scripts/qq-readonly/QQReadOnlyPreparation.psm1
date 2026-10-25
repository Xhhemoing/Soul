$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Invoke-QQReadOnlyPreparation {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$QQExePath,
        [Parameter(Mandatory)][string]$EncryptedDatabasePath,
        [Parameter(Mandatory)][Action[string]]$Consumer,
        [int]$ProcessId = 0,
        [ValidateRange(1, 60)][int]$TimeoutSeconds = 45
    )
    $code = 'SCAN_FAILED'
    try {
        if (-not $IsWindows -or -not [Environment]::Is64BitProcess) { throw 'FIXED' }
        $expected = (Get-Item -LiteralPath $QQExePath -ErrorAction Stop).FullName
        if ([IO.Path]::GetFileName($expected) -ine 'QQ.exe') { throw 'FIXED' }
        $page = (Get-Item -LiteralPath $EncryptedDatabasePath -ErrorAction Stop).FullName
        # Source selection is from the existing private, single-group config;
        # never inspect login.db or discover another user's source.
        $approvedRoot = [IO.Path]::GetFullPath('E:/SoulFeedback') + [IO.Path]::DirectorySeparatorChar
        if (-not $page.StartsWith($approvedRoot, [StringComparison]::OrdinalIgnoreCase) -or
            [IO.Path]::GetFileName($page) -cne 'nt_msg.db') { $code = 'SOURCE_INVALID'; throw 'FIXED' }
        $sourceNode = Get-Item -LiteralPath $page
        if (($sourceNode.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { $code = 'SOURCE_INVALID'; throw 'FIXED' }
        $sourceNode = $sourceNode.Directory
        while ($null -ne $sourceNode -and $sourceNode.FullName.StartsWith($approvedRoot, [StringComparison]::OrdinalIgnoreCase)) {
            if (($sourceNode.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { $code = 'SOURCE_INVALID'; throw 'FIXED' }
            $sourceNode = $sourceNode.Parent
            if ($null -eq $sourceNode) { break }
        }
        # Metadata-only discovery: select the unique top-level QQ process at the
        # configured executable path. Multiple accounts/process roots refuse.
        $qqProcesses = @(Get-CimInstance Win32_Process -Filter "Name='QQ.exe'")
        $processIds = @($qqProcesses | ForEach-Object { [int]$_.ProcessId })
        $selected = @($qqProcesses | Where-Object {
            $_.ExecutablePath -and [string]::Equals([IO.Path]::GetFullPath($_.ExecutablePath), $expected, [StringComparison]::OrdinalIgnoreCase) -and
            (($ProcessId -gt 0 -and [int]$_.ProcessId -eq $ProcessId) -or
             ($ProcessId -eq 0 -and [int]$_.ParentProcessId -notin $processIds))
        })
        if ($selected.Count -eq 0) { $code = 'TARGET_NOT_RUNNING'; throw 'FIXED' }
        if ($selected.Count -ne 1) { $code = 'TARGET_AMBIGUOUS'; throw 'FIXED' }
        $process = Get-Process -Id ([int]$selected[0].ProcessId) -ErrorAction Stop
        try { $created = $process.StartTime.ToUniversalTime().ToFileTimeUtc() }
        finally { $process.Dispose() }
        if (-not ('Soul.QQReadOnly.ReadOnlyQQKey' -as [type])) {
            Add-Type -Path (Join-Path $PSScriptRoot 'ReadOnlyQQKey.cs') -ErrorAction Stop
        }
        # Preserve the old consumer boundary's stream suppression. An accidental
        # Write-Output/Console.Write in the trusted callback cannot leak a key.
        $protectedConsumer = [Action[string]] {
            param([string]$candidate)
            try { & { $Consumer.Invoke($candidate) } *> $null }
            finally { $candidate = $null }
        }.GetNewClosure()
        $consoleOut = [Console]::Out
        $consoleError = [Console]::Error
        try {
            [Console]::SetOut([IO.TextWriter]::Null)
            [Console]::SetError([IO.TextWriter]::Null)
            $code = [Soul.QQReadOnly.ReadOnlyQQKey]::ScanAndConsume(
                [int]$selected[0].ProcessId, $expected, $created, $page, $protectedConsumer, $TimeoutSeconds, 1073741824)
        } finally {
            [Console]::SetOut($consoleOut)
            [Console]::SetError($consoleError)
            $protectedConsumer = $null
        }
        if ($code -cnotin @('CONSUMED','KEY_NOT_FOUND','SCAN_LIMIT','TARGET_CHANGED','ACCESS_DENIED',
            'SOURCE_INVALID','CONSUMER_FAILED','SCAN_FAILED','READ_FAILED','QUERY_FAILED','UNSUPPORTED_PLATFORM')) { $code = 'SCAN_FAILED' }
    } catch { }
    return [pscustomobject]@{ Code = $code; Mode = 'Live'; Cleanup = 'NotStarted'; Stage = 'ReadOnlyScan'; Win32Code = 0 }
}

Export-ModuleMember -Function Invoke-QQReadOnlyPreparation
