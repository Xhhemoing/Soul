import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { test } from "node:test";

// Parse the author entry as DATA. Execute only its AST-selected pure parameter
// prefix, stopping before the first credential read. Never launch the entry.
// ParseInput receives a string, so consume the file BOM as the script loader does.
const source = (await readFile(new URL("../author-real-run.ps1", import.meta.url), "utf8")).replace(/^\uFEFF/, "");
const harness = String.raw`$ErrorActionPreference = 'Stop'
$payload = [Console]::In.ReadToEnd() | ConvertFrom-Json
$tokens = $null; $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($payload.source, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw 'AUTHOR_ENTRY_PARSE_FAILED' }
$argumentTry = @($ast.EndBlock.Statements | Where-Object { $_ -is [Management.Automation.Language.TryStatementAst] })[0]
if (-not $argumentTry) { throw 'ARGUMENT_PREFLIGHT_NOT_FOUND' }
$selected = [Collections.Generic.List[string]]::new()
$foundCredentialBoundary = $false
foreach ($statement in $argumentTry.Body.Statements) {
    if ($statement.Extent.Text -match '\[Environment\]::GetEnvironmentVariable') {
        $foundCredentialBoundary = $true
        break
    }
    $selected.Add($statement.Extent.Text)
}
if (-not $foundCredentialBoundary) { throw 'CREDENTIAL_BOUNDARY_NOT_FOUND' }
$prefix = $payload.source.Substring(0, $argumentTry.Extent.StartOffset) + ($selected -join [char]10)
$prefixAst = [Management.Automation.Language.Parser]::ParseInput($prefix, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw 'PURE_PREFIX_PARSE_FAILED' }
$commands = $prefixAst.FindAll({ param($node) $node -is [Management.Automation.Language.CommandAst] }, $true)
foreach ($command in $commands) {
    if ($command.GetCommandName() -ne 'Get-AuthorOrigin') { throw 'IMPURE_PREFLIGHT_COMMAND' }
}
if ($prefix -match '\[(?:Environment|IO\.|System\.IO|Diagnostics|Net\.|System\.Net)') { throw 'IMPURE_PREFLIGHT_TYPE' }
$preflight = [ScriptBlock]::Create($prefix + [char]10 + '@{ fake = [bool]$options.Fake; group = $options.Group; origin = $options.Origin }')
if ($payload.mode -eq 'loopback') {
    $validator = @($ast.EndBlock.Statements | Where-Object { $_ -is [Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -eq 'Get-LocalHostOrigin' })
    if ($validator.Count -eq 0) { $preflight = [ScriptBlock]::Create("throw 'LOOPBACK_VALIDATOR_MISSING'") }
    else { $preflight = [ScriptBlock]::Create($validator[0].Extent.Text + [char]10 + '@{ origin = Get-LocalHostOrigin $args[0] }') }
}
$results = @(
    foreach ($case in $payload.cases) {
        try {
            $caseArgs = [string[]]$case
            $value = & $preflight @caseArgs
            @{ ok = $true; value = $value }
        } catch { @{ ok = $false; error = $_.Exception.Message } }
    }
)
ConvertTo-Json -InputObject $results -Depth 8 -Compress
`;

type Result = { ok: boolean; error?: string; value?: { fake?: boolean; group?: string; origin: string | null } };
function preflight(cases: string[][], mode = "arguments"): Result[] {
  const child = spawnSync(process.env.SOUL_TEST_PWSH ?? "pwsh",
    ["-NoProfile", "-NonInteractive", "-Command", harness], {
      input: JSON.stringify({ source, cases, mode }), encoding: "utf8", windowsHide: true, timeout: 30_000,
    });
  assert.ifError(child.error);
  assert.equal(child.status, 0, child.stderr);
  assert.equal(child.stderr, "");
  return JSON.parse(child.stdout);
}

test("real requires explicit Origin before credential or source access", () => {
  const results = preflight([["-Group", "A"], ["-Group", "B", "-SourceRoot", "E:/Synthetic/not-read"]]);
  for (const result of results) assert.deepEqual(result, { ok: false, error: "REAL_ORIGIN_REQUIRED" });
});

test("canonical HTTPS origins are accepted and ports normalized without path broadening", () => {
  const cases = [
    ["https://gateway.invalid", "https://gateway.invalid"],
    ["https://gateway.invalid:443", "https://gateway.invalid"],
    ["https://gateway.invalid:8443", "https://gateway.invalid:8443"],
    ["https://[::1]:8443", "https://[::1]:8443"],
  ];
  const results = preflight(cases.map(([origin]) => ["-Group", "A", "-Origin", origin]));
  results.forEach((result, index) => assert.deepEqual(result,
    { ok: true, value: { fake: false, group: "A", origin: cases[index][1] } }));
});

test("non-origin inputs fail with a fixed error and never echo input", () => {
  const invalid = ["", " ", "http://gateway.invalid", "//gateway.invalid", "gateway.invalid",
    "https://user:SECRET_SENTINEL@gateway.invalid", "https://gateway.invalid/",
    "https://gateway.invalid/v1", "https://gateway.invalid?SECRET_SENTINEL",
    "https://gateway.invalid#SECRET_SENTINEL", "https://gateway.invalid\\SECRET_SENTINEL",
    " https://gateway.invalid", "https://gateway.invalid\n", "https://gateway.invalid:0",
    "https://gateway.invalid:65536", "https://", "https://gateway.invalid/%2e%2e",
    "https://gateway.invalid?", "https://gateway.invalid#"];
  const results = preflight(invalid.map((origin) => ["-Group", "B", "-Origin", origin]));
  for (const result of results) assert.deepEqual(result, { ok: false, error: "INVALID_REAL_ORIGIN" });
});

test("fake remains usable without Origin and refuses real endpoint configuration", () => {
  const results = preflight([["-Fake", "-Group", "A"], ["-Fake", "-Group", "B"],
    ["-Fake", "-Group", "A", "-Origin", "https://gateway.invalid"]]);
  assert.deepEqual(results.slice(0, 2), ["A", "B"].map((group) =>
    ({ ok: true, value: { fake: true, group, origin: null } })));
  assert.deepEqual(results[2], { ok: false, error: "FAKE_MODE_CANNOT_CONFIGURE_REAL_ORIGIN" });
});

test("local failure diagnostic accepts only explicit positive-port literal loopback origins", () => {
  const accepted = ["http://127.0.0.1:12345", "http://127.0.0.1:12345/", "http://127.0.0.1:80"];
  const results = preflight(accepted.map((origin) => [origin]), "loopback");
  results.forEach((result, index) => assert.deepEqual(result,
    { ok: true, value: { origin: accepted[index].replace(/\/$/, "") } }));
});

test("local failure diagnostic rejects non-loopback and non-origin shapes with fixed errors", () => {
  const invalid = ["http://localhost:12345", "http://127.0.0.2:12345", "http://127.1:12345",
    "http://2130706433:12345", "http://[::1]:12345", "https://127.0.0.1:12345",
    "http://127.0.0.1", "http://127.0.0.1:0", "http://127.0.0.1:012345", "http://127.0.0.1:65536",
    "http://user:SECRET_SENTINEL@127.0.0.1:12345", "http://127.0.0.1:12345/path",
    "http://127.0.0.1:12345?SECRET_SENTINEL", "http://127.0.0.1:12345#SECRET_SENTINEL",
    "http://127.0.0.1:12345?", "http://127.0.0.1:12345#", "http://127.0.0.1:12345\\",
    " http://127.0.0.1:12345", "http://127.0.0.1:12345\n"];
  for (const result of preflight(invalid.map((origin) => [origin]), "loopback")) {
    assert.deepEqual(result, { ok: false, error: "INVALID_LOCAL_HOST" });
  }
});
