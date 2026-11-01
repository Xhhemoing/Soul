$ErrorActionPreference = 'Stop'
$values = @{}
for ($index = 0; $index -lt $args.Count; $index += 2) { $values[$args[$index]] = $args[$index + 1] }
$ExpectedDigest = $values['-ExpectedDigest']
$ExpectedEndpoint = $values['-ExpectedEndpoint']
$ExpectedSource = $values['-ExpectedSource']
$ProbeArgument = $values['-ProbeArgument']
try {
    $key = [Environment]::GetEnvironmentVariable('XHH_API_KEY', 'Process')
    if ([string]::IsNullOrEmpty($key)) { exit 21 }
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $actual = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($key))).Replace('-', '') }
    finally { $sha.Dispose() }
    if ($actual -cne $ExpectedDigest) { exit 22 }
    if ($env:XHH_API_BASE -cne $ExpectedEndpoint -or $env:SOUL_CREDENTIAL_SOURCE -cne $ExpectedSource) { exit 23 }
    if ($ProbeArgument -cne 'space quote" and trailing\') { exit 24 }
    Write-Output 'CHILD_METADATA: credential received; arguments preserved.'
    if ($values.ContainsKey('-Burst') -and $values['-Burst'] -eq 'yes') {
        Add-Type -TypeDefinition @'
using System;
using System.Threading.Tasks;
public static class SoulSyntheticDualStream
{
    public static void Write()
    {
        Task stdout = Task.Run(delegate {
            for (int i = 0; i < 256; i++)
                Console.Out.WriteLine("SOUL_STDOUT_BURST:" + i.ToString("D4") + ":" + new string('O', 2048));
            Console.Out.Flush();
        });
        Task stderr = Task.Run(delegate {
            for (int i = 0; i < 256; i++)
                Console.Error.WriteLine("SOUL_STDERR_BURST:" + i.ToString("D4") + ":" + new string('E', 2048));
            Console.Error.Flush();
        });
        Task.WaitAll(stdout, stderr);
    }
}
'@
        [SoulSyntheticDualStream]::Write()
        exit 7
    }
    exit 17
} catch { exit 25 }
