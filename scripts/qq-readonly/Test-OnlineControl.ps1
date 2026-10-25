$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$tokens=$null; $errors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile('E:/SoulFeedback/tools/s1-replay-intake/run-candidate-preview.ps1',[ref]$tokens,[ref]$errors)
if($errors.Count){throw 'LAUNCHER_PARSE_FAILED'}
foreach($function in $ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst]},$false)){
 . ([scriptblock]::Create($function.Extent.Text))
}
$summary=[ordered]@{kind='online_acquisition';window_rows=3;owner_rows=1;direct_text_rows=1;primary_body_missing_rows=1;undecoded_blob_rows=0;after_old_snapshot_rows=2;cached_candidate_rows=0}
function Test-SummaryObject($Value,[bool]$ShouldPass){
 $document=[Text.Json.JsonDocument]::Parse(($Value|ConvertTo-Json -Compress))
 try {
  $ok=$true
  try {Assert-Summary $document.RootElement} catch {$ok=$false}
  if($ok -ne $ShouldPass){throw 'ONLINE_SUMMARY_VALIDATION_MISMATCH'}
 } finally {$document.Dispose()}
}
Test-SummaryObject $summary $true
foreach($change in @('extra','too_many_missing','bad_type','borrowed_cache')){
 $candidate=[ordered]@{}
 foreach($entry in $summary.GetEnumerator()){$candidate[$entry.Key]=$entry.Value}
 switch($change){
  'extra' {$candidate['body']='SYNTHETIC_SENTINEL'}
  'too_many_missing' {$candidate['primary_body_missing_rows']=4}
  'bad_type' {$candidate['owner_rows']='1'}
  'borrowed_cache' {$candidate['cached_candidate_rows']=2}
 }
 Test-SummaryObject $candidate $false
}
'ONLINE_CONTROL_PASS checks=5'
