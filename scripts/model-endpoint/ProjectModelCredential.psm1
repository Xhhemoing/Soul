$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

$script:CredentialTarget = 'Soul/Xhhemoing-Soul/model-api'
if (-not ('SoulProjectCredential.Native' -as [type])) {
    $nativeSource = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'NativeCredential.cs') -Raw -Encoding UTF8
    Add-Type -TypeDefinition $nativeSource -Language CSharp -ErrorAction Stop
}

function Get-SoulValidatedEndpoint {
    param([string]$Endpoint)
    $uri = $null
    if (-not [Uri]::TryCreate($Endpoint, [UriKind]::Absolute, [ref]$uri) -or
        $uri.Scheme -cne 'https' -or $uri.DnsSafeHost -ine 'api.xhh.cloudns.be' -or
        $uri.Port -ne 443 -or $uri.AbsolutePath -cne '/v1' -or
        $uri.Query.Length -ne 0 -or $uri.Fragment.Length -ne 0 -or $uri.UserInfo.Length -ne 0 -or
        $Endpoint.Contains('@')) {
        throw 'INVALID_ENDPOINT'
    }
    return $uri.AbsoluteUri
}

function Get-SoulCredentialRecord {
    $record = [SoulProjectCredential.Native]::Read($script:CredentialTarget)
    try {
        $null = Get-SoulValidatedEndpoint -Endpoint $record.Endpoint
        return $record
    } catch {
        $record.Dispose()
        throw 'INVALID_STORED_ENDPOINT'
    }
}

function Set-SoulProjectModelCredential {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][Security.SecureString]$Key,
        [Parameter(Mandatory = $true)][string]$Endpoint
    )
    $canonical = Get-SoulValidatedEndpoint -Endpoint $Endpoint
    [SoulProjectCredential.Native]::Write($script:CredentialTarget, $canonical, $Key)
    [pscustomobject]@{ Saved = $true; Target = $script:CredentialTarget; Endpoint = $canonical; Source = 'WindowsCredentialManager' }
}

function Get-SoulProjectModelCredentialInfo {
    [CmdletBinding()]
    param()
    $record = Get-SoulCredentialRecord
    try {
        [pscustomobject]@{ Readable = $true; Target = $script:CredentialTarget; Endpoint = $record.Endpoint; Source = 'WindowsCredentialManager' }
    } finally { $record.Dispose() }
}

function ConvertTo-SoulWindowsArgument {
    param([AllowEmptyString()][string]$Value)
    # CommandLineToArgvW/CRT-compatible quoting for ProcessStartInfo.Arguments.
    # This works on .NET Framework too, without ProcessStartInfo.ArgumentList.
    $builder = New-Object Text.StringBuilder
    $null = $builder.Append('"')
    $slashes = 0
    foreach ($character in $Value.ToCharArray()) {
        if ($character -eq [char]92) { $slashes++; continue }
        if ($character -eq [char]34) {
            $null = $builder.Append(('\' * ($slashes * 2 + 1)))
            $null = $builder.Append('"')
        } else {
            if ($slashes) { $null = $builder.Append(('\' * $slashes)) }
            $null = $builder.Append($character)
        }
        $slashes = 0
    }
    if ($slashes) { $null = $builder.Append(('\' * ($slashes * 2))) }
    $null = $builder.Append('"')
    return $builder.ToString()
}

function Invoke-SoulProjectModelCommand {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [AllowEmptyCollection()][AllowEmptyString()][string[]]$ArgumentList = @()
    )
    $record = Get-SoulCredentialRecord
    $buffer = [IntPtr]::Zero
    $start = New-Object Diagnostics.ProcessStartInfo
    $process = New-Object Diagnostics.Process
    try {
        $start.FileName = $FilePath
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.Arguments = (($ArgumentList | ForEach-Object { ConvertTo-SoulWindowsArgument $_ }) -join ' ')
        # A ProcessStartInfo environment is a private copy; parent/user/machine
        # environments are never written. The unavoidable managed plaintext is
        # kept only until Start has copied the child environment block.
        $buffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($record.Key)
        $start.EnvironmentVariables['XHH_API_KEY'] = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($buffer)
        $start.EnvironmentVariables['XHH_API_BASE'] = $record.Endpoint
        $start.EnvironmentVariables['SOUL_CREDENTIAL_SOURCE'] = 'WindowsCredentialManager:' + $script:CredentialTarget
        $process.StartInfo = $start
        if (-not [SoulProjectCredential.Native]::StartWithOutput($process)) { throw 'CHILD_START_FAILED' }
        $start.EnvironmentVariables.Remove('XHH_API_KEY')
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($buffer)
        $buffer = [IntPtr]::Zero
        $record.Dispose()
        $process.WaitForExit()
        return $process.ExitCode
    } catch {
        # No native error prose, ProcessStartInfo dump or argument echo.
        throw 'CHILD_COMMAND_FAILED'
    } finally {
        $start.EnvironmentVariables.Remove('XHH_API_KEY')
        if ($buffer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($buffer) }
        $record.Dispose()
        $process.Dispose()
    }
}

Export-ModuleMember -Function Set-SoulProjectModelCredential, Get-SoulProjectModelCredentialInfo, Invoke-SoulProjectModelCommand
