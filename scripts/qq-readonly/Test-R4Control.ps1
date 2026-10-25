$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$launcher = 'E:/SoulFeedback/tools/s1-replay-intake/run-candidate-preview.ps1'
$tokens=$null; $errors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile($launcher,[ref]$tokens,[ref]$errors)
if($errors.Count){throw 'LAUNCHER_PARSE_FAILED'}
foreach($function in $ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst]},$false)){
    . ([scriptblock]::Create($function.Extent.Text))
}
if((Get-PreviewScript 'Live' $true) -cne 'E:/Project/Soul/scripts/qq-readonly/r4_online_source.py'){throw 'R4_ROUTE_FAILED'}
if((Get-PreviewScript 'Live' $false) -cne 'E:/Project/Soul/scripts/qq-readonly/online_source.py'){throw 'ONLINE_ROUTE_CHANGED'}
if((Get-PreviewScript 'Fixture' $false) -cne 'E:/SoulFeedback/tools/s1-replay-intake/candidate_preview.py'){throw 'FIXTURE_ROUTE_CHANGED'}
foreach($mode in @('Fixture','Synthetic')){
    $rejected=$false
    try {Get-PreviewScript $mode $true | Out-Null} catch {$rejected=$true}
    if(!$rejected){throw 'NONLIVE_R4_ACCEPTED'}
    & pwsh -NoProfile -File $launcher $mode 'soul-preview-00000000000000000000000000000000' 20 R4Candidates
    if($LASTEXITCODE -ne 2){throw 'NONLIVE_R4_REACHED_LAUNCH'}
}
'R4_CONTROL_PASS checks=7'
