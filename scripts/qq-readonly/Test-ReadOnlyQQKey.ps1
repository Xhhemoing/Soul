$ErrorActionPreference = 'Stop'

# Only synthetic bytes are used. This constructs page authentication, not a
# SQLCipher database; an independent SQLCipher fixture must cross-check it.
$evidenceDirectory = if ($args.Count -gt 0) { [string]$args[0] } else { 'E:/SoulSyntheticLab/qq-readonly-20261024' }
New-Item -ItemType Directory -Path $evidenceDirectory -Force | Out-Null
$runName = 'passive-key-tests-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')
$results = [System.Collections.Generic.List[object]]::new()

function Assert-True([bool]$Value, [string]$Reason) {
    if (-not $Value) { throw $Reason }
}

function Test-Case([string]$Name, [scriptblock]$Body) {
    try {
        & $Body
        $results.Add([pscustomobject]@{ name = $Name; result = 'PASS' })
        Write-Output "PASS $Name"
    } catch {
        $results.Add([pscustomobject]@{ name = $Name; result = 'FAIL'; reason = $_.Exception.Message })
        Write-Output "FAIL $Name"
    }
}

function New-SyntheticPage([byte[]]$Candidate) {
    $wrapped = [byte[]]::new(5120)
    [Random]::new(91173).NextBytes($wrapped)
    $salt = [byte[]]::new(16)
    [Array]::Copy($wrapped, 1024, $salt, 0, 16)
    $aesKey = [System.Security.Cryptography.Rfc2898DeriveBytes]::Pbkdf2($Candidate, $salt, 4000, [System.Security.Cryptography.HashAlgorithmName]::SHA512, 32)
    for ($i = 0; $i -lt 16; $i++) { $salt[$i] = $salt[$i] -bxor 0x3a }
    $macKey = [System.Security.Cryptography.Rfc2898DeriveBytes]::Pbkdf2($aesKey, $salt, 2, [System.Security.Cryptography.HashAlgorithmName]::SHA512, 32)
    $authenticated = [byte[]]::new(4052)
    [Array]::Copy($wrapped, 1040, $authenticated, 0, 4048)
    $authenticated[4048] = 1
    $hmac = [System.Security.Cryptography.HMACSHA1]::new($macKey)
    try {
        $tag = $hmac.ComputeHash($authenticated)
        [Array]::Copy($tag, 0, $wrapped, 5088, 20)
    } finally {
        $hmac.Dispose()
        [Array]::Clear($aesKey)
        [Array]::Clear($macKey)
        [Array]::Clear($authenticated)
        [Array]::Clear($salt)
        if ($null -ne $tag) { [Array]::Clear($tag) }
    }
    return ,$wrapped
}

$modulePath = Join-Path $PSScriptRoot 'ReadOnlyQQKey.cs'
Test-Case 'module exists for authenticated candidate verification' {
    Assert-True (Test-Path -LiteralPath $modulePath -PathType Leaf) 'MODULE_NOT_IMPLEMENTED'
}
if (Test-Path -LiteralPath $modulePath -PathType Leaf) {
    Add-Type -TypeDefinition (Get-Content -LiteralPath $modulePath -Raw -Encoding UTF8)
    $candidate = [Text.Encoding]::ASCII.GetBytes('abcdefghijklmnop')
    $page = New-SyntheticPage $candidate
    $consumer = [Action[string]]{ throw 'UNEXPECTED_CONSUMER_CALL' }

    Test-Case 'correct all-alphanumeric candidate authenticates' {
        Assert-True ([Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($page, $candidate)) 'CORRECT_CANDIDATE_REJECTED'
    }
    Test-Case 'wrong candidate does not authenticate' {
        $wrong = [Text.Encoding]::ASCII.GetBytes('abcdefghijklmnox')
        try { Assert-True (-not [Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($page, $wrong)) 'WRONG_CANDIDATE_ACCEPTED' }
        finally { [Array]::Clear($wrong) }
    }
    Test-Case 'changed ciphertext does not authenticate' {
        $bad = [byte[]]$page.Clone()
        try {
            $bad[2500] = $bad[2500] -bxor 1
            Assert-True (-not [Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($bad, $candidate)) 'DAMAGED_PAGE_ACCEPTED'
        } finally { [Array]::Clear($bad) }
    }
    Test-Case 'changed authentication tag does not authenticate' {
        $bad = [byte[]]$page.Clone()
        try {
            $bad[5095] = $bad[5095] -bxor 1
            Assert-True (-not [Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($bad, $candidate)) 'DAMAGED_TAG_ACCEPTED'
        } finally { [Array]::Clear($bad) }
    }
    Test-Case 'changed database salt does not authenticate' {
        $bad = [byte[]]$page.Clone()
        try {
            $bad[1024] = $bad[1024] -bxor 1
            Assert-True (-not [Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($bad, $candidate)) 'DAMAGED_SALT_ACCEPTED'
        } finally { [Array]::Clear($bad) }
    }
    Test-Case 'truncated and absent pages and malformed keys reject without throwing' {
        foreach ($bad in @($null, [byte[]]::new(4096), [byte[]]::new(5119))) {
            Assert-True (-not [Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($bad, $candidate)) 'BAD_SOURCE_ACCEPTED'
        }
        foreach ($bad in @($null, [byte[]]::new(15), [byte[]]::new(17))) {
            Assert-True (-not [Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($page, $bad)) 'BAD_CANDIDATE_ACCEPTED'
        }
    }
    Test-Case 'relative or non-QQ image paths reject before process access' {
        foreach ($path in @('QQ.exe', 'C:/Synthetic/not-qq.exe', '', '\\localhost\synthetic\QQ.exe', "C:/Synthetic/`0QQ.exe")) {
            $code = [Soul.QQReadOnly.ReadOnlyQQKey]::ScanAndConsume($PID, $path, 1, 'C:/Synthetic/nt_msg.db', $consumer)
            Assert-True ($code -eq 'SOURCE_INVALID') 'UNBOUND_TARGET_ACCEPTED'
        }
    }
    Test-Case 'invalid limits reject before process access' {
        foreach ($limits in @(@(0, 1024L), @(61, 1024L), @(5, 2147483649L), @(5, 0L))) {
            $code = [Soul.QQReadOnly.ReadOnlyQQKey]::ScanAndConsume($PID, 'C:/Synthetic/QQ.exe', 1, 'C:/Synthetic/nt_msg.db', $consumer, $limits[0], $limits[1])
            Assert-True ($code -eq 'SOURCE_INVALID') 'INVALID_LIMIT_ACCEPTED'
        }
    }

    # This calls the same private byte-window scanner used after Win32 reads.
    # It does not weaken QQ.exe identity binding or perform process scanning.
    $inspect = [Soul.QQReadOnly.ReadOnlyQQKey].GetMethod('InspectBuffer', [Reflection.BindingFlags]'Static,NonPublic')
    function Invoke-SyntheticWindow([byte[]]$Buffer, [int]$Start, [int]$End, [Action[string]]$Consumer, [Func[bool]]$Identity, [int]$Candidates = 0) {
        $arguments = [object[]]@($Buffer, $Buffer.Length, [uint64]0x10000, $Start, $End, $page, $Consumer, $Identity, [Diagnostics.Stopwatch]::StartNew(), 45, $Candidates)
        $code = $inspect.Invoke($null, $arguments)
        return [pscustomobject]@{ code = $code; candidates = [int]$arguments[10] }
    }
    function New-SyntheticWindow([int]$AnchorAt, [int]$KeyAt, [int]$Length = 4096) {
        $buffer = [byte[]]::new($Length)
        $anchor = [Text.Encoding]::ASCII.GetBytes("`tHMAC_SHA1")
        [Array]::Copy($anchor, 0, $buffer, $AnchorAt, $anchor.Length)
        [Array]::Copy($candidate, 0, $buffer, $KeyAt, 16)
        return ,$buffer
    }
    Test-Case 'nearby all-alphanumeric key is consumed exactly once' {
        $buffer = New-SyntheticWindow 2047 1803
        $state = @{ count = 0; matched = $false }
        $accept = [Action[string]]{ param($value) $state.count++; $state.matched = $value -ceq 'abcdefghijklmnop' }
        try {
            $outcome = Invoke-SyntheticWindow $buffer 0 ($buffer.Length - 9) $accept ([Func[bool]]{ $true })
            Assert-True ($outcome.code -eq 'CONSUMED' -and $state.count -eq 1 -and $state.matched) 'WINDOW_KEY_NOT_CONSUMED'
        } finally { [Array]::Clear($buffer) }
    }
    Test-Case 'identity change prevents callback even after authentication' {
        $buffer = New-SyntheticWindow 2047 1803
        try {
            $outcome = Invoke-SyntheticWindow $buffer 0 4087 $consumer ([Func[bool]]{ $false })
            Assert-True ($outcome.code -eq 'TARGET_CHANGED') 'IDENTITY_CHANGE_NOT_REJECTED'
        } finally { [Array]::Clear($buffer) }
    }
    Test-Case 'consumer exception becomes fixed code' {
        $buffer = New-SyntheticWindow 2047 1803
        try {
            $outcome = Invoke-SyntheticWindow $buffer 0 4087 $consumer ([Func[bool]]{ $true })
            Assert-True ($outcome.code -eq 'CONSUMER_FAILED') 'CONSUMER_EXCEPTION_ESCAPED'
        } finally { [Array]::Clear($buffer) }
    }
    Test-Case 'candidate limit prevents authentication attempt 4097' {
        $buffer = New-SyntheticWindow 2047 1803
        try {
            $outcome = Invoke-SyntheticWindow $buffer 0 4087 $consumer ([Func[bool]]{ $true }) 4096
            Assert-True ($outcome.code -eq 'SCAN_LIMIT' -and $outcome.candidates -eq 4096) 'CANDIDATE_LIMIT_EXCEEDED'
        } finally { [Array]::Clear($buffer) }
    }
    Test-Case 'overlap permits anchor and key on opposite chunk sides' {
        # Same geometry as production: 1MiB reads, 1152-byte overlap and
        # 576-byte anchor margins. Key is before the next chunk's core.
        $full = New-SyntheticWindow (1048576 - 576) (1048576 - 1000) (1048576 + 2048)
        $next = [byte[]]::new(3200)
        [Array]::Copy($full, 1048576 - 1152, $next, 0, 3200)
        $state = @{ count = 0 }
        $accept = [Action[string]]{ param($value) if ($value -ceq 'abcdefghijklmnop') { $state.count++ } }
        try {
            $outcome = Invoke-SyntheticWindow $next 576 ($next.Length - 9) $accept ([Func[bool]]{ $true })
            Assert-True ($outcome.code -eq 'CONSUMED' -and $state.count -eq 1) 'OVERLAP_KEY_MISSED'
        } finally { [Array]::Clear($full); [Array]::Clear($next) }
    }
    Test-Case 'both extreme candidate starts in the plus-minus512 window are included' {
        # At virtual address 0x10000 + 2048, aligned center is local 2047.
        foreach ($keyAt in @(1535, 2559)) {
            $buffer = New-SyntheticWindow 2048 $keyAt
            $state = @{ count = 0 }
            $accept = [Action[string]]{ param($value) if ($value -ceq 'abcdefghijklmnop') { $state.count++ } }
            try {
                $outcome = Invoke-SyntheticWindow $buffer 0 4086 $accept ([Func[bool]]{ $true })
                Assert-True ($outcome.code -eq 'CONSUMED' -and $state.count -eq 1) 'EXTREME_CANDIDATE_MISSED'
            } finally { [Array]::Clear($buffer) }
        }
    }
    Test-Case 'expired deadline prevents authentication and callback' {
        $buffer = New-SyntheticWindow 2047 1803
        $expired = [Diagnostics.Stopwatch]::StartNew()
        # A stopped timer at zero is already expired for a zero-second private
        # window invocation; the public API separately rejects zero-second limits.
        $expired.Stop()
        try {
            $arguments = [object[]]@($buffer, $buffer.Length, [uint64]0x10000, 0, 4086, $page, $consumer, [Func[bool]]{ $true }, $expired, 0, 0)
            $code = $inspect.Invoke($null, $arguments)
            Assert-True ($code -eq 'SCAN_LIMIT' -and [int]$arguments[10] -eq 0) 'EXPIRED_SCAN_CONTINUED'
        } finally { [Array]::Clear($buffer) }
    }
    Test-Case 'only committed private readable non-guard regions are eligible' {
        $regionType = [Soul.QQReadOnly.ReadOnlyQQKey].GetNestedType('MemoryBasicInformation', [Reflection.BindingFlags]'NonPublic')
        $eligible = [Soul.QQReadOnly.ReadOnlyQQKey].GetMethod('IsEligible', [Reflection.BindingFlags]'Static,NonPublic')
        foreach ($case in @(
            @(0x1000, 0x20000, 0x04, $true),
            @(0x1000, 0x20000, 0x20, $true),
            @(0x2000, 0x20000, 0x04, $false),
            @(0x1000, 0x40000, 0x04, $false),
            @(0x1000, 0x20000, 0x104, $false),
            @(0x1000, 0x20000, 0x01, $false),
            @(0x1000, 0x20000, 0x10, $false)
        )) {
            $region = [Activator]::CreateInstance($regionType)
            $regionType.GetField('State').SetValue($region, [uint32]$case[0])
            $regionType.GetField('Type').SetValue($region, [uint32]$case[1])
            $regionType.GetField('Protect').SetValue($region, [uint32]$case[2])
            Assert-True ([bool]$eligible.Invoke($null, [object[]]@($region)) -eq $case[3]) 'REGION_FILTER_INCORRECT'
        }
    }
    [Array]::Clear($page)
    [Array]::Clear($candidate)
}

$summary = [pscustomobject]@{
    utc = [DateTime]::UtcNow.ToString('o')
    source = $modulePath
    scope = 'synthetic HMAC page and byte windows only; no real QQ or real database'
    sqlCipherCrossCheck = 'NOT_RUN: main session owns independent SQLCipher fixture'
    nativeProcessScan = 'NOT_RUN: strict QQ.exe binding retained; main session owns synthetic executable fixture'
    tests = @($results.ToArray())
}
$summary | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $evidenceDirectory ($runName + '.json')) -Encoding UTF8
if (@($results | Where-Object result -eq 'FAIL').Count -gt 0) { exit 1 }
exit 0
