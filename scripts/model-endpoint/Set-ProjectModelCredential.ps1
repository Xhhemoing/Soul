$ErrorActionPreference = 'Stop'
# Endpoint is the only command-line value. Keeping the first statement above
# also makes unattended error handling consistent on Windows PowerShell 5.1.
if ($args.Count -ne 2 -or $args[0] -ine '-Endpoint') {
    [Console]::Error.WriteLine('USAGE: Set-ProjectModelCredential.ps1 -Endpoint <authorized endpoint>')
    exit 1
}
$endpoint = [string]$args[1]
$secret = $null
$line = $null
try {
    Import-Module (Join-Path $PSScriptRoot 'ProjectModelCredential.psm1') -Force
    # Validate before prompting, without reading any credential or environment.
    $module = Get-Module ProjectModelCredential
    $null = & $module { param($Value) Get-SoulValidatedEndpoint $Value } $endpoint
    if (-not [Console]::IsInputRedirected) {
        [Console]::Write('API key (input is hidden): ')
        $secret = New-Object Security.SecureString
        while ($true) {
            $entry = [Console]::ReadKey($true)
            if ($entry.Key -eq [ConsoleKey]::Enter) { break }
            if ($entry.Key -eq [ConsoleKey]::Backspace) {
                if ($secret.Length -gt 0) { $secret.RemoveAt($secret.Length - 1) }
            } elseif (-not [char]::IsControl($entry.KeyChar)) { $secret.AppendChar($entry.KeyChar) }
        }
        [Console]::WriteLine()
        $secret.MakeReadOnly()
    } else {
        $line = [Console]::ReadLine()
        if ([string]::IsNullOrEmpty($line)) { throw 'EMPTY_INPUT' }
        $secret = ConvertTo-SecureString $line -AsPlainText -Force
        $line = $null
    }
    $null = Set-SoulProjectModelCredential -Key $secret -Endpoint $endpoint
    Write-Output 'Credential saved to Windows Credential Manager.'
    exit 0
} catch {
    [Console]::Error.WriteLine('CREDENTIAL_SETUP_FAILED')
    exit 1
} finally {
    $line = $null
    if ($null -ne $secret) { $secret.Dispose() }
}
