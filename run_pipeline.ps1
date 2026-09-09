param(
  [string]$Config = "analysis_pipeline\config.json",
  [switch]$AllowSourceChange,
  [switch]$SkipExport
)
$ErrorActionPreference = "Stop"
$Python = "C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONIOENCODING = "utf-8"

$pipeArgs = @((Join-Path $Root "run_pipeline.py"), "--config", $Config)
if ($AllowSourceChange) { $pipeArgs += "--allow-source-change" }
if ($SkipExport) { $pipeArgs += "--skip-export" }

& $Python @pipeArgs
exit $LASTEXITCODE
