param(
  [string]$ProjectDir = "C:\Users\user\futurem_project",
  [string]$OutputDir = "C:\Users\user\futurem_project\outputs\pipeline_reproduction_20260908"
)
$Python = "C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$Node = "C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"
$NodeModules = "C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules"
$PipelineDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path -LiteralPath (Join-Path $PipelineDir "node_modules"))) {
  New-Item -ItemType Junction -Path (Join-Path $PipelineDir "node_modules") -Target $NodeModules | Out-Null
}
$Reference = Join-Path $ProjectDir "outputs\pilot_shape_linkage_20260908\shape_pilot_data.json"
$Json = Join-Path $OutputDir "reproduced_pilot.json"
$Xlsx = Join-Path $OutputDir "재사용코드_시범로트_재현검증.xlsx"
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
& $Python (Join-Path $PipelineDir "lot_feature_pipeline.py") --project-dir $ProjectDir --output-json $Json --pilot-lots 260615P0031 260106P0042 251126P0023 260106P0033 260615P0032 --reference-json $Reference
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Node (Join-Path $PipelineDir "export_workbook.mjs") "--input-json=$Json" "--output-xlsx=$Xlsx"
exit $LASTEXITCODE
