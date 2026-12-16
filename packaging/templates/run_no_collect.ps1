# 수집 없이 받아 둔 DB 로 run → 관문 → 교체 → 메일(수집없이_run.bat 이 부른다).
$Pkg = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Pkg 'app'
. (Join-Path $App 'futurem_env.ps1')
Set-Location $App
& $env:FUTUREM_PYTHON -X utf8 -u -m analysis_pipeline.daily.daily_update --no-collect
Get-Content (Join-Path $App 'outputs\daily_status.json') -Encoding UTF8
