$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$outputRoot = if ($args.Count -eq 1) { [IO.Path]::GetFullPath([string]$args[0]) } else { 'E:/SoulSyntheticLab/qq-online-20261024/native' }
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
$vcRoot = (Get-ChildItem -LiteralPath 'C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Tools/MSVC' -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
$sdkRoot = 'C:/Program Files (x86)/Windows Kits/10'
$sdkVersion = (Get-ChildItem -LiteralPath (Join-Path $sdkRoot 'Include') -Directory | Sort-Object Name -Descending | Select-Object -First 1).Name
$headerRoot = 'C:/Users/86080/.cargo/registry/src/index.crates.io-6f17d22bba15001f/libsqlite3-sys-0.30.1/sqlcipher'
if (-not (Test-Path -LiteralPath (Join-Path $headerRoot 'sqlite3ext.h'))) { throw 'EXISTING_SQLITE_HEADERS_NOT_FOUND' }
$oldInclude=$env:INCLUDE; $oldLib=$env:LIB
try {
 $env:INCLUDE = "$vcRoot/include;$sdkRoot/Include/$sdkVersion/ucrt;$sdkRoot/Include/$sdkVersion/shared;$sdkRoot/Include/$sdkVersion/um"
 $env:LIB = "$vcRoot/lib/x64;$sdkRoot/Lib/$sdkVersion/ucrt/x64;$sdkRoot/Lib/$sdkVersion/um/x64"
 $compiler=Join-Path $vcRoot 'bin/Hostx64/x64/cl.exe'
 foreach($mode in @('prod','zero','writer')) {
  $compileArgs=@('/nologo','/LD','/O2','/W4',('/I'+$headerRoot),('/Fo'+$outputRoot+'/'+$mode+'.obj'),(Join-Path $PSScriptRoot 'qq_offset_vfs.c'))
  if($mode -eq 'zero'){$compileArgs+='/DSOULQQ_TEST_OFFSET_ZERO=1'}
  if($mode -eq 'writer'){$compileArgs+='/DSOULQQ_TEST_WRITER=1'}
  $compileArgs+=@('/link',('/OUT:'+ $outputRoot + '/' + $mode + '.dll'),('/IMPLIB:'+ $outputRoot + '/' + $mode + '.lib'))
  & $compiler @compileArgs 2>&1 | Out-File -LiteralPath (Join-Path $outputRoot "build-$mode.log") -Encoding UTF8
  if($LASTEXITCODE -ne 0){throw "NATIVE_COMPILE_FAILED_$mode"}
 }
} finally {$env:INCLUDE=$oldInclude; $env:LIB=$oldLib}
Write-Output 'VFS_BUILD_OK'
