# Test double for `claude -p --output-format json`. Verdicts come from $env:FAKE_REVIEWS (JSON array).
$ErrorActionPreference = 'Stop'
$null = [Console]::In.ReadToEnd()
$state = $env:FAKE_STATE
$counter = Join-Path $state 'claude-count.txt'
$n = 0; if (Test-Path $counter) { $n = [int](Get-Content $counter) }
[IO.File]::WriteAllText($counter, [string]($n + 1))
$reviews = @($env:FAKE_REVIEWS | ConvertFrom-Json | ForEach-Object { $_ })
if ($n -ge $reviews.Count) { exit 9 }
$v = $reviews[$n]
$findings = @()
if ($v -ne 'pass') { $findings = @(@{ id = $v; file = 'crates/x.rs'; line = 1; problem = 'p'; fix = 'f' }) ; $verdict = 'block' } else { $verdict = 'pass' }
$inner = @{ verdict = $verdict; findings = $findings } | ConvertTo-Json -Depth 5 -Compress
$outer = @{ result = $inner; total_cost_usd = 0.1; is_error = $false } | ConvertTo-Json -Depth 5 -Compress
[Console]::Out.Write($outer)
exit 0
